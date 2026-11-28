"""Gemini integration (official google-genai SDK): NL -> SQL and data-grounded answers."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from ..config import get_settings
from .sql_guard import strip_fences

log = logging.getLogger("gemini")


class LLMError(Exception):
    status_code = 502


class LLMRateLimited(LLMError):
    status_code = 429


class LLMNotConfigured(LLMError):
    status_code = 503


class QuestionNotAnswerable(Exception):
    """The model decided the schema cannot answer the question."""


SQL_SYSTEM = """You are an expert SQLite analyst who converts questions into SQL.

Rules:
1. Output exactly ONE SQLite query and nothing else: no markdown fences, no commentary.
2. Only SELECT or WITH ... SELECT. Never write INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, PRAGMA or ATTACH.
3. Use ONLY the tables and columns in the schema. Never invent names. Copy identifiers exactly and wrap every table and column name in double quotes.
4. SQLite dialect: use strftime() for dates, || for concatenation, LIKE with LOWER() for case-insensitive matching (no ILIKE), and multiply by 1.0 to avoid integer division.
5. For queries that list rows, add LIMIT 100 unless the user asks for a different number. Aggregations do not need a limit.
6. Give result columns short, readable snake_case aliases. For group-by queries, put the label column first and numeric measures after it so results are easy to chart.
7. Sample values in the schema are only examples; do not assume they are the only values.
8. If the question cannot be answered from this schema, output exactly: CANNOT_ANSWER: <one short reason>
"""

ANSWER_SYSTEM = """You are a careful data analyst writing a short answer from SQL query results.

Rules:
- Use ONLY the numbers and facts in the provided rows. Never invent, estimate, or extrapolate values.
- Answer the user's question directly in 1 to 4 plain sentences, with no markdown tables or code.
- Quote figures exactly as they appear (you may add thousands separators).
- If there are no rows, say that no matching data was found.
- If the result was truncated or only part of it was shown, say the answer covers the shown rows only.
"""


def format_schema(schema: dict[str, Any]) -> str:
    """Render the live schema (tables, columns, types, sample values) for the prompt."""
    parts: list[str] = []
    for t in schema["tables"]:
        lines = [f'TABLE "{t["name"]}" ({t["row_count"]:,} rows)']
        for c in t["columns"]:
            lines.append(f'  - "{c["name"]}" {c["type"]}')
        if t["sample_rows"]:
            lines.append("  Sample rows:")
            for row in t["sample_rows"]:
                lines.append("    " + json.dumps(row, default=str, ensure_ascii=False))
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


class GeminiService:
    def __init__(self) -> None:
        self._client: genai.Client | None = None

    # ---- plumbing
    def _get_client(self) -> genai.Client:
        key = get_settings().gemini_api_key
        if not key:
            raise LLMNotConfigured(
                "GEMINI_API_KEY is not set. Add it to your .env file and restart the backend."
            )
        if self._client is None:
            self._client = genai.Client(api_key=key)
        return self._client

    @staticmethod
    def _wrap(exc: Exception | None) -> LLMError:
        if isinstance(exc, LLMError):
            return exc
        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            detail = getattr(exc, "message", None) or str(exc)
            if code == 429:
                return LLMRateLimited(
                    "Gemini free-tier rate limit reached on all configured models. "
                    "Wait about a minute and try again."
                )
            if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
                return LLMError("Gemini rejected the API key. Check GEMINI_API_KEY in your .env file.")
            if code == 404:
                return LLMError(
                    "The configured Gemini model was not found. Check GEMINI_PRIMARY_MODEL and "
                    "GEMINI_FALLBACK_MODEL in your .env file."
                )
            return LLMError(f"Gemini request failed ({code}): {detail}")
        return LLMError(f"Gemini request failed: {exc or 'no response'}")

    def _generate(self, prompt: str, system: str, temperature: float = 0.0) -> tuple[str, str]:
        """Call the primary model, falling back on rate limits / overload / unknown model."""
        settings = get_settings()
        client = self._get_client()
        models = [settings.primary_model]
        if settings.fallback_model and settings.fallback_model != settings.primary_model:
            models.append(settings.fallback_model)

        last: Exception | None = None
        for model in models:
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system, temperature=temperature
                    ),
                )
                text = (resp.text or "").strip()
                if not text:
                    last = LLMError("Gemini returned an empty response.")
                    continue
                return text, model
            except genai_errors.APIError as exc:
                last = exc
                code = getattr(exc, "code", None)
                log.warning("Gemini model %s failed with %s", model, code)
                if code in (404, 429, 500, 502, 503, 504):
                    continue  # try the fallback model
                raise self._wrap(exc)
        raise self._wrap(last)

    # ---- public API
    def generate_sql(
        self,
        question: str,
        schema_text: str,
        previous_sql: str | None = None,
        error: str | None = None,
    ) -> tuple[str, str]:
        prompt = f"DATABASE SCHEMA\n{schema_text}\n\nQUESTION\n{question}\n"
        if previous_sql and error:
            prompt += (
                "\nYour previous attempt failed.\n"
                f"PREVIOUS SQL\n{previous_sql}\n\nERROR\n{error}\n\n"
                "Write a corrected query that fixes this error.\n"
            )
        text, model = self._generate(prompt, SQL_SYSTEM)
        text = strip_fences(text)
        if re.match(r"^\s*CANNOT_ANSWER", text, re.IGNORECASE):
            reason = re.sub(r"^\s*CANNOT_ANSWER:?\s*", "", text, flags=re.IGNORECASE).strip()
            raise QuestionNotAnswerable(reason or "the schema does not contain the needed data")
        return text, model

    def generate_answer(
        self,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[list[Any]],
        row_count: int,
        truncated: bool,
        max_rows_shown: int = 50,
    ) -> str:
        shown = rows[:max_rows_shown]
        records = [dict(zip(columns, r)) for r in shown]
        note = ""
        if truncated:
            note = f"The result was truncated at {row_count} rows; more rows exist. "
        if len(shown) < len(rows):
            note += f"Only the first {len(shown)} of {len(rows)} rows are shown below."
        prompt = (
            f"QUESTION\n{question}\n\nSQL USED\n{sql}\n\n"
            f"ROW COUNT: {row_count}\n{note}\n"
            f"RESULT ROWS (JSON)\n{json.dumps(records, default=str, ensure_ascii=False)}\n"
        )
        text, _ = self._generate(prompt, ANSWER_SYSTEM, temperature=0.2)
        return text


gemini = GeminiService()

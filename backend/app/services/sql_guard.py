"""Strict read-only SQL validation.

The guard tokenises the SQL (aware of string literals, quoted identifiers and
comments), then enforces:
  * exactly one statement
  * statement starts with SELECT or WITH
  * no write / DDL / admin keywords anywhere outside quotes
Comments are stripped from the returned SQL. db_manager adds a second layer
(read-only connection + SQLite authorizer) so this is defence in depth.
"""
from __future__ import annotations

import re


class SQLGuardError(ValueError):
    """Raised when SQL is not a safe, single, read-only query."""


ALLOWED_START = {"SELECT", "WITH"}

FORBIDDEN = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE", "ATTACH", "DETACH",
    "PRAGMA", "CREATE", "REPLACE", "VACUUM", "REINDEX", "ANALYZE", "BEGIN",
    "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "LOAD_EXTENSION", "READFILE",
    "WRITEFILE",
}

_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*(.*?)\s*```$", re.DOTALL)


def strip_fences(sql: str) -> str:
    """Remove ```sql ... ``` markdown fences the LLM may add."""
    s = (sql or "").strip()
    m = _FENCE_RE.match(s)
    return m.group(1).strip() if m else s


def _scan(sql: str) -> tuple[str, list[tuple[str, int]], set[int]]:
    """Return (sql without comments, [(WORD, end_pos)], positions of ';' in code)."""
    buf: list[str] = []
    length = 0
    words: list[tuple[str, int]] = []
    semis: set[int] = set()
    i, n = 0, len(sql)

    def emit(text: str) -> None:
        nonlocal length
        buf.append(text)
        length += len(text)

    while i < n:
        c = sql[i]
        if c == "-" and sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j == -1 else j
            emit(" ")
        elif c == "/" and sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            if j == -1:
                raise SQLGuardError("Unterminated block comment.")
            i = j + 2
            emit(" ")
        elif c in ("'", '"', "`"):
            j = i + 1
            while True:
                if j >= n:
                    raise SQLGuardError("Unterminated quoted string or identifier.")
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:  # doubled quote escape
                        j += 2
                        continue
                    break
                j += 1
            emit(sql[i : j + 1])
            i = j + 1
        elif c == "[":
            j = sql.find("]", i + 1)
            if j == -1:
                raise SQLGuardError("Unterminated bracketed identifier.")
            emit(sql[i : j + 1])
            i = j + 1
        elif c == ";":
            semis.add(length)
            emit(";")
            i += 1
        elif c.isalpha() or c == "_":
            j = i
            while j < n and (sql[j].isalnum() or sql[j] in "_$"):
                j += 1
            word = sql[i:j]
            words.append((word.upper(), length + len(word)))
            emit(word)
            i = j
        else:
            emit(c)
            i += 1
    return "".join(buf), words, semis


def validate_sql(sql: str) -> str:
    """Return the cleaned SQL if it is a single read-only statement, else raise."""
    if not sql or not sql.strip():
        raise SQLGuardError("The generated SQL was empty.")

    cleaned, words, semis = _scan(strip_fences(sql))

    stripped = cleaned.rstrip()
    while stripped.endswith(";") and (len(stripped) - 1) in semis:
        semis.discard(len(stripped) - 1)
        stripped = stripped[:-1].rstrip()

    if not stripped.strip():
        raise SQLGuardError("The generated SQL was empty.")
    if any(pos < len(stripped) for pos in semis):
        raise SQLGuardError("Only a single SQL statement is allowed (found multiple statements).")

    m = re.match(r"\s*([A-Za-z]+)", stripped)
    first = m.group(1).upper() if m else ""
    if first not in ALLOWED_START:
        raise SQLGuardError("Only read-only SELECT queries (or WITH ... SELECT) are allowed.")

    for word, end in words:
        if word in FORBIDDEN:
            # replace(...) the string function is fine; REPLACE INTO is not.
            if word == "REPLACE" and stripped[end:].lstrip().startswith("("):
                continue
            raise SQLGuardError(f"Forbidden keyword '{word}' detected. Only read-only queries are allowed.")

    return stripped

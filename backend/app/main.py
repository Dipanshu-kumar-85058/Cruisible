"""FastAPI entrypoint: upload, inspect and query datasets with natural language."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .models import (
    HealthResponse,
    QueryRequest,
    QueryResponse,
    SchemaResponse,
    TablePreviewResponse,
)
from .services.db_manager import DatasetError, QueryExecutionError, db_manager
from .services.gemini_service import (
    LLMError,
    QuestionNotAnswerable,
    format_schema,
    gemini,
)
from .services.sql_guard import SQLGuardError, validate_sql

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    removed = db_manager.cleanup_expired()
    if removed:
        log.info("Removed %d expired workspace(s)", removed)
    yield


app = FastAPI(title="Crucible NL Data & SQL Analytics", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _error(status: int, message: str, sql: str | None = None) -> JSONResponse:
    detail: dict[str, Any] = {"message": message}
    if sql:
        detail["sql"] = sql
    return JSONResponse(status_code=status, content={"detail": detail})


@app.exception_handler(DatasetError)
async def dataset_error_handler(_: Request, exc: DatasetError) -> JSONResponse:
    return _error(exc.status_code, str(exc))


@app.exception_handler(LLMError)
async def llm_error_handler(_: Request, exc: LLMError) -> JSONResponse:
    return _error(exc.status_code, str(exc))


# ------------------------------------------------------------------- routes
@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        gemini_configured=bool(settings.gemini_api_key),
        primary_model=settings.primary_model,
        fallback_model=settings.fallback_model,
        max_upload_mb=settings.max_upload_mb,
        max_result_rows=settings.max_result_rows,
    )


@app.post("/api/upload", response_model=SchemaResponse)
def upload(file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        workspace_id, _filename, _kind = db_manager.ingest_upload(file)
    finally:
        file.file.close()
    return db_manager.get_schema(workspace_id)


@app.get("/api/workspaces/{workspace_id}/schema", response_model=SchemaResponse)
def schema(workspace_id: str) -> dict[str, Any]:
    return db_manager.get_schema(workspace_id)


@app.get(
    "/api/workspaces/{workspace_id}/tables/{table}/preview",
    response_model=TablePreviewResponse,
)
def table_preview(workspace_id: str, table: str, limit: int = Query(20, ge=1, le=200)) -> dict[str, Any]:
    return db_manager.get_table_preview(workspace_id, table, limit)


@app.delete("/api/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: str) -> None:
    db_manager.delete_workspace(workspace_id)


def _generate_sql(question: str, schema_text: str, **kwargs: Any) -> tuple[str, str]:
    try:
        return gemini.generate_sql(question, schema_text, **kwargs)
    except QuestionNotAnswerable as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": f"This question can't be answered from the uploaded data: {exc}."},
        )


def _fallback_answer(columns: list[str], rows: list[list[Any]], row_count: int) -> str:
    if row_count == 0:
        return "The query returned no rows."
    if row_count == 1 and len(columns) == 1:
        return f"{columns[0]}: {rows[0][0]}"
    return f"The query returned {row_count} row(s). See the table below."


@app.post("/api/query", response_model=QueryResponse)
def query(req: QueryRequest) -> QueryResponse:
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail={"message": "Please enter a question."})

    schema_data = db_manager.get_schema(req.workspace_id)
    if not schema_data["tables"]:
        raise HTTPException(status_code=422, detail={"message": "This workspace has no tables."})
    schema_text = format_schema(schema_data)

    warnings: list[str] = []
    retried = False

    raw_sql, model_used = _generate_sql(question, schema_text)
    try:
        sql = validate_sql(raw_sql)
        result = db_manager.execute_query(req.workspace_id, sql, settings.max_result_rows)
    except (SQLGuardError, QueryExecutionError) as first_error:
        # One retry, feeding the failing SQL and error back to the model.
        retried = True
        log.info("SQL failed (%s); retrying once", first_error)
        raw_sql, model_used = _generate_sql(
            question, schema_text, previous_sql=raw_sql, error=str(first_error)
        )
        try:
            sql = validate_sql(raw_sql)
            result = db_manager.execute_query(req.workspace_id, sql, settings.max_result_rows)
        except (SQLGuardError, QueryExecutionError) as second_error:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": f"Could not produce a valid query for this question: {second_error}",
                    "sql": raw_sql,
                },
            )

    if result["truncated"]:
        warnings.append(
            f"Results were limited to the first {settings.max_result_rows:,} rows. "
            "Ask a more specific question to narrow them."
        )

    try:
        answer = gemini.generate_answer(
            question, sql, result["columns"], result["rows"], result["row_count"], result["truncated"]
        )
    except LLMError as exc:
        answer = _fallback_answer(result["columns"], result["rows"], result["row_count"])
        warnings.append(f"Written answer unavailable ({exc}) Showing raw results instead.")

    return QueryResponse(
        question=question,
        sql=sql,
        answer=answer,
        columns=result["columns"],
        rows=result["rows"],
        row_count=result["row_count"],
        truncated=result["truncated"],
        model_used=model_used,
        retried=retried,
        warnings=warnings,
    )


# ------------------------------------------------- static frontend (SPA)
# Registered LAST so every /api/* route above (and FastAPI's /docs, /redoc and
# /openapi.json, which are created at app start-up) take precedence.
DIST_DIR = settings.frontend_dist
INDEX_FILE = DIST_DIR / "index.html"

if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")
else:
    log.warning("No built frontend found at %s (API-only mode). Run `npm run build` in frontend/.", DIST_DIR)


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str) -> FileResponse:
    """Serve real files from dist/, otherwise index.html so client-side routes work."""
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail={"message": "API route not found."})
    if not INDEX_FILE.is_file():
        raise HTTPException(
            status_code=404,
            detail={"message": "Frontend build not found. Run `npm run build` in frontend/ or use the Docker image."},
        )
    if full_path:
        candidate = (DIST_DIR / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(DIST_DIR):
            return FileResponse(candidate)
        if "." in Path(full_path).name:  # missing file (e.g. /favicon.ico): 404, not index.html
            raise HTTPException(status_code=404, detail={"message": "File not found."})
    return FileResponse(INDEX_FILE, headers={"Cache-Control": "no-cache"})

"""Pydantic request/response models."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ColumnInfo(BaseModel):
    name: str
    type: str


class TableInfo(BaseModel):
    name: str
    row_count: int
    columns: list[ColumnInfo]
    sample_rows: list[dict[str, Any]]


class SchemaResponse(BaseModel):
    workspace_id: str
    source_filename: str
    kind: str
    tables: list[TableInfo]


class TablePreviewResponse(BaseModel):
    table: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int


class QueryRequest(BaseModel):
    workspace_id: str = Field(min_length=32, max_length=32)
    question: str = Field(min_length=1, max_length=1000)


class QueryResponse(BaseModel):
    question: str
    sql: str
    answer: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    model_used: str
    retried: bool
    warnings: list[str] = []


class HealthResponse(BaseModel):
    status: str
    gemini_configured: bool
    primary_model: str
    fallback_model: str
    max_upload_mb: int
    max_result_rows: int

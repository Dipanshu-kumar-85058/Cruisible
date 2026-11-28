"""Workspace + SQLite management: ingestion, schema inspection, safe execution."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
import sqlite3
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import UploadFile

from ..config import get_settings


# ---------------------------------------------------------------- exceptions
class DatasetError(Exception):
    status_code = 400


class WorkspaceNotFound(DatasetError):
    status_code = 404


class FileTooLarge(DatasetError):
    status_code = 413


class QueryExecutionError(Exception):
    """SQL failed to execute (syntax error, missing column, timeout...)."""


# ----------------------------------------------------------------- constants
ALLOWED_EXT = {
    ".csv": "csv",
    ".xlsx": "excel",
    ".xls": "excel",
    ".sqlite": "sqlite",
    ".sqlite3": "sqlite",
    ".db": "sqlite",
}
SQLITE_MAGIC = b"SQLite format 3\x00"
ZIP_MAGIC = b"PK\x03\x04"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_WS_RE = re.compile(r"^[0-9a-f]{32}$")
_LIST_TABLES_SQL = (
    "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
)

RESERVED = {
    "abort", "action", "add", "after", "all", "alter", "always", "analyze", "and", "as", "asc",
    "attach", "before", "begin", "between", "by", "cascade", "case", "cast", "check", "collate",
    "column", "commit", "conflict", "constraint", "create", "cross", "current", "database",
    "default", "deferrable", "deferred", "delete", "desc", "detach", "distinct", "do", "drop",
    "each", "else", "end", "escape", "except", "exclusive", "exists", "explain", "fail", "filter",
    "first", "following", "for", "foreign", "from", "full", "generated", "glob", "group",
    "groups", "having", "if", "ignore", "immediate", "in", "index", "indexed", "initially",
    "inner", "insert", "instead", "intersect", "into", "is", "isnull", "join", "key", "last",
    "left", "like", "limit", "match", "materialized", "natural", "no", "not", "nothing",
    "notnull", "null", "nulls", "of", "offset", "on", "or", "order", "others", "outer", "over",
    "partition", "plan", "pragma", "preceding", "primary", "query", "raise", "range",
    "recursive", "references", "regexp", "reindex", "release", "rename", "replace", "restrict",
    "returning", "right", "rollback", "row", "rows", "savepoint", "select", "set", "table",
    "temp", "temporary", "then", "ties", "to", "transaction", "trigger", "unbounded", "union",
    "unique", "update", "using", "vacuum", "values", "view", "virtual", "when", "where",
    "window", "with", "without",
}

# SQLite authorizer action codes (numeric for portability across Python versions)
_AUTH_OK, _AUTH_DENY = 0, 1
_ALLOWED_ACTIONS = {
    20,  # SQLITE_READ
    21,  # SQLITE_SELECT
    31,  # SQLITE_FUNCTION
    33,  # SQLITE_RECURSIVE
}


def _authorizer(action: int, *_args: Any) -> int:
    return _AUTH_OK if action in _ALLOWED_ACTIONS else _AUTH_DENY


# ------------------------------------------------------------------- helpers
def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def to_snake(name: Any) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii").strip()
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", s)  # camelCase -> camel_Case
    return re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()


def unique_identifier(name: Any, used: set[str], kind: str) -> str:
    """Make a safe, unique snake_case SQL identifier. kind is 'tbl' or 'col'."""
    base = to_snake(name) or "unnamed"
    if base[0].isdigit() or base.startswith("sqlite_"):
        base = f"{kind}_{base}"
    if base in RESERVED:
        base = f"{base}_{kind}"
    base = base[:60]
    candidate, n = base, 2
    while candidate in used:
        candidate = f"{base}_{n}"
        n += 1
    used.add(candidate)
    return candidate


def _coerce_cell(v: Any) -> Any:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


def _json_safe(v: Any, max_len: int | None = None) -> Any:
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"<binary {len(v)} bytes>"
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, str) and max_len and len(v) > max_len:
        return v[:max_len] + "…"
    return v


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for name in names:
        if name in seen:
            seen[name] += 1
            out.append(f"{name}_{seen[name]}")
        else:
            seen[name] = 1
            out.append(name)
    return out


# ------------------------------------------------------------------- manager
class DBManager:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.root: Path = self.settings.workspace_dir
        self.root.mkdir(parents=True, exist_ok=True)

    # ---- workspace lifecycle
    def _ws_dir(self, workspace_id: str) -> Path:
        if not _WS_RE.match(workspace_id or ""):
            raise WorkspaceNotFound("Workspace not found. Upload a dataset first.")
        d = self.root / workspace_id
        if not d.is_dir() or not (d / "data.db").exists():
            raise WorkspaceNotFound("Workspace not found or expired. Upload the dataset again.")
        try:
            os.utime(d)  # touch: TTL counts from last use
        except OSError:
            pass
        return d

    def delete_workspace(self, workspace_id: str) -> None:
        if _WS_RE.match(workspace_id or ""):
            shutil.rmtree(self.root / workspace_id, ignore_errors=True)

    def cleanup_expired(self) -> int:
        ttl = self.settings.workspace_ttl_hours * 3600
        removed = 0
        for d in self.root.iterdir():
            try:
                if d.is_dir() and _WS_RE.match(d.name) and time.time() - d.stat().st_mtime > ttl:
                    shutil.rmtree(d, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
        return removed

    # ---- ingestion
    def ingest_upload(self, upload: UploadFile) -> tuple[str, str, str]:
        """Validate and load an uploaded file. Returns (workspace_id, filename, kind)."""
        filename = Path(upload.filename or "").name
        ext = Path(filename).suffix.lower()
        kind = ALLOWED_EXT.get(ext)
        if not kind:
            raise DatasetError(
                f"Unsupported file type '{ext or 'unknown'}'. Upload .csv, .xlsx, .xls, .sqlite or .db."
            )

        self.cleanup_expired()
        workspace_id = uuid.uuid4().hex
        ws = self.root / workspace_id
        ws.mkdir(parents=True)
        tmp = ws / "upload.tmp"
        db_path = ws / "data.db"
        try:
            self._stream_to_disk(upload, tmp)
            self._check_magic(tmp, kind)
            if kind == "sqlite":
                self._import_sqlite(tmp, db_path)
            else:
                frames = self._read_tabular(tmp, kind, Path(filename).stem)
                self._write_frames(frames, db_path)
            if not self._list_tables(db_path):
                raise DatasetError("The file contains no tables or data.")
            (ws / "meta.json").write_text(json.dumps({"filename": filename, "kind": kind}))
        except BaseException:
            shutil.rmtree(ws, ignore_errors=True)
            raise
        finally:
            tmp.unlink(missing_ok=True)  # always remove the temporary upload
        return workspace_id, filename, kind

    def _stream_to_disk(self, upload: UploadFile, dest: Path) -> None:
        limit = self.settings.max_upload_mb * 1024 * 1024
        size = 0
        with open(dest, "wb") as out:
            while True:
                chunk = upload.file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise FileTooLarge(f"File exceeds the {self.settings.max_upload_mb} MB upload limit.")
                out.write(chunk)
        if size == 0:
            raise DatasetError("The uploaded file is empty.")

    @staticmethod
    def _check_magic(path: Path, kind: str) -> None:
        with open(path, "rb") as f:
            head = f.read(16)
        if kind == "sqlite" and not head.startswith(SQLITE_MAGIC):
            raise DatasetError("This file is not a valid SQLite database.")
        if kind == "excel" and not (head.startswith(ZIP_MAGIC) or head.startswith(OLE_MAGIC)):
            raise DatasetError("This file is not a valid Excel workbook.")
        if kind == "csv" and b"\x00" in head:
            raise DatasetError("This CSV looks binary or UTF-16 encoded. Save it as UTF-8 and retry.")

    @staticmethod
    def _import_sqlite(src_path: Path, dest_path: Path) -> None:
        """Copy the uploaded DB into the workspace via the backup API (read-only source)."""
        src = dst = None
        try:
            src = sqlite3.connect(src_path.resolve().as_uri() + "?mode=ro", uri=True)
            src.execute("SELECT name FROM sqlite_master LIMIT 1").fetchall()
            dst = sqlite3.connect(dest_path)
            src.backup(dst)
        except sqlite3.Error as exc:
            raise DatasetError(f"Could not read the SQLite database: {exc}")
        finally:
            if dst is not None:
                dst.close()
            if src is not None:
                src.close()

    @staticmethod
    def _read_tabular(path: Path, kind: str, stem: str) -> dict[str, pd.DataFrame]:
        if kind == "csv":
            with open(path, "rb") as f:
                sample = f.read(65536).decode("utf-8", errors="replace")
            try:
                delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except csv.Error:
                delimiter = ","
            last_exc: Exception | None = None
            for enc in ("utf-8-sig", "cp1252", "latin-1"):
                try:
                    df = pd.read_csv(path, sep=delimiter, encoding=enc, low_memory=False)
                    return {stem: df}
                except UnicodeDecodeError as exc:
                    last_exc = exc
                except pd.errors.EmptyDataError:
                    raise DatasetError("The CSV file is empty.")
                except (pd.errors.ParserError, ValueError) as exc:
                    raise DatasetError(f"Could not parse the CSV file: {exc}")
            raise DatasetError(f"Could not decode the CSV file: {last_exc}")

        with open(path, "rb") as f:
            engine = "openpyxl" if f.read(4) == ZIP_MAGIC else "xlrd"
        try:
            sheets = pd.read_excel(path, sheet_name=None, engine=engine)
        except Exception as exc:  # noqa: BLE001 - library raises many types
            raise DatasetError(f"Could not read the Excel file: {exc}")
        sheets = {name: df for name, df in sheets.items() if not df.dropna(how="all").empty}
        if not sheets:
            raise DatasetError("The Excel workbook has no data.")
        if len(sheets) == 1:
            return {stem: next(iter(sheets.values()))}
        return {str(name): df for name, df in sheets.items()}

    @staticmethod
    def _prepare_frame(df: pd.DataFrame) -> pd.DataFrame:
        df = df.dropna(how="all").dropna(axis=1, how="all").copy()
        if df.empty or df.shape[1] == 0:
            raise DatasetError("A sheet or file has headers but no data rows.")
        used: set[str] = set()
        df.columns = [unique_identifier(c, used, "col") for c in df.columns]
        for col in df.columns:
            s = df[col]
            if pd.api.types.is_datetime64_any_dtype(s):
                has_time = (s.dt.hour.ne(0) | s.dt.minute.ne(0) | s.dt.second.ne(0)).any()
                df[col] = s.dt.strftime("%Y-%m-%d %H:%M:%S" if has_time else "%Y-%m-%d")
            elif pd.api.types.is_timedelta64_dtype(s):
                df[col] = s.astype(str)
            elif isinstance(s.dtype, pd.CategoricalDtype):
                df[col] = s.astype(object).map(_coerce_cell)
            elif pd.api.types.is_object_dtype(s):
                df[col] = s.map(_coerce_cell)
        return df

    def _write_frames(self, frames: dict[str, pd.DataFrame], db_path: Path) -> None:
        conn = sqlite3.connect(db_path)
        try:
            used: set[str] = set()
            for raw_name, df in frames.items():
                table = unique_identifier(raw_name, used, "tbl")
                self._prepare_frame(df).to_sql(table, conn, index=False, if_exists="fail")
            conn.commit()
        except DatasetError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise DatasetError(f"Could not load data into SQLite: {exc}")
        finally:
            conn.close()

    # ---- connections
    @staticmethod
    def _connect_ro(db_path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
        return conn

    def _list_tables(self, db_path: Path) -> list[str]:
        conn = self._connect_ro(db_path)
        try:
            return [r[0] for r in conn.execute(_LIST_TABLES_SQL).fetchall()]
        finally:
            conn.close()

    # ---- schema inspection
    def get_schema(self, workspace_id: str) -> dict[str, Any]:
        ws = self._ws_dir(workspace_id)
        meta: dict[str, str] = {}
        try:
            meta = json.loads((ws / "meta.json").read_text())
        except (OSError, ValueError):
            pass

        conn = self._connect_ro(ws / "data.db")
        tables: list[dict[str, Any]] = []
        try:
            for (name,) in conn.execute(_LIST_TABLES_SQL).fetchall():
                q = quote_ident(name)
                try:
                    cols = conn.execute(f"PRAGMA table_info({q})").fetchall()
                    row_count = conn.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
                    cur = conn.execute(f"SELECT * FROM {q} LIMIT {int(self.settings.sample_rows)}")
                    names = [d[0] for d in cur.description]
                    samples = [
                        {n: _json_safe(v, 60) for n, v in zip(names, row)} for row in cur.fetchall()
                    ]
                except sqlite3.Error:
                    continue  # skip broken views
                tables.append(
                    {
                        "name": name,
                        "row_count": row_count,
                        "columns": [
                            {"name": c[1], "type": (c[2] or "").upper() or "TEXT"} for c in cols
                        ],
                        "sample_rows": samples,
                    }
                )
        finally:
            conn.close()

        return {
            "workspace_id": workspace_id,
            "source_filename": meta.get("filename", "dataset"),
            "kind": meta.get("kind", "unknown"),
            "tables": tables,
        }

    def get_table_preview(self, workspace_id: str, table: str, limit: int = 20) -> dict[str, Any]:
        ws = self._ws_dir(workspace_id)
        names = self._list_tables(ws / "data.db")
        if table not in names:
            raise DatasetError(f"Table '{table}' does not exist.")
        limit = max(1, min(int(limit), 200))
        conn = self._connect_ro(ws / "data.db")
        try:
            q = quote_ident(table)
            cur = conn.execute(f"SELECT * FROM {q} LIMIT {limit}")
            columns = _dedupe([d[0] for d in cur.description])
            rows = [[_json_safe(v) for v in r] for r in cur.fetchall()]
            total = conn.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
        except sqlite3.Error as exc:
            raise DatasetError(f"Could not read table: {exc}")
        finally:
            conn.close()
        return {"table": table, "columns": columns, "rows": rows, "row_count": total}

    # ---- query execution
    def execute_query(self, workspace_id: str, sql: str, max_rows: int) -> dict[str, Any]:
        """Run already-validated SQL on a read-only, authorizer-restricted connection."""
        ws = self._ws_dir(workspace_id)
        timeout = self.settings.query_timeout_seconds
        deadline = time.monotonic() + timeout
        conn = self._connect_ro(ws / "data.db")
        try:
            conn.execute("PRAGMA query_only = ON")
            conn.set_authorizer(_authorizer)
            conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10000)
            cur = conn.execute(sql)
            columns = _dedupe([d[0] for d in cur.description]) if cur.description else []
            fetched = cur.fetchmany(max_rows + 1)
        except sqlite3.Error as exc:
            msg = str(exc)
            if "interrupted" in msg.lower():
                msg = f"Query took longer than {timeout} seconds and was stopped."
            elif "not authorized" in msg.lower():
                msg = "The query tried to use an operation that is not permitted (read-only mode)."
            raise QueryExecutionError(msg)
        finally:
            conn.close()

        truncated = len(fetched) > max_rows
        rows = [[_json_safe(v) for v in r] for r in fetched[:max_rows]]
        return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated}


db_manager = DBManager()

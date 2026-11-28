"""Application settings, loaded from environment variables / .env files."""
from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent

log = logging.getLogger("config")

# Root .env first, then backend/.env (neither overrides real environment variables).
load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    primary_model: str
    fallback_model: str
    max_upload_mb: int
    max_result_rows: int
    query_timeout_seconds: int
    workspace_dir: Path
    frontend_dist: Path
    workspace_ttl_hours: int
    cors_origins: list[str]
    sample_rows: int = 3


def _resolve_workspace_dir() -> Path:
    """Directory for per-session SQLite files and temporary uploads. Always writable.

    Uses SQLITE_DIR (or legacy WORKSPACE_DIR), defaulting to <system temp>/nl2sql, and
    falls back to a fresh temp directory if the chosen path cannot be created or written
    (e.g. a read-only or root-owned directory in a container).
    """
    raw = os.getenv("SQLITE_DIR") or os.getenv("WORKSPACE_DIR") or str(Path(tempfile.gettempdir()) / "nl2sql")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = BACKEND_DIR / path
    try:
        os.makedirs(path, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok")
        probe.unlink()
        return path.resolve()
    except OSError as exc:
        fallback = Path(tempfile.mkdtemp(prefix="nl2sql_"))
        log.warning("Workspace dir %s is not writable (%s); using %s", path, exc, fallback)
        return fallback.resolve()


@lru_cache
def get_settings() -> Settings:
    ws_dir = _resolve_workspace_dir()
    dist = Path(os.getenv("FRONTEND_DIST") or (ROOT_DIR / "frontend" / "dist"))
    origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000",
    )
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        primary_model=os.getenv("GEMINI_PRIMARY_MODEL", "gemini-3.8-flash").strip(),
        fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip(),
        max_upload_mb=_int("MAX_UPLOAD_MB", 25),
        max_result_rows=_int("MAX_RESULT_ROWS", 1000),
        query_timeout_seconds=_int("QUERY_TIMEOUT_SECONDS", 10),
        workspace_dir=ws_dir,
        frontend_dist=dist.resolve(),
        workspace_ttl_hours=_int("WORKSPACE_TTL_HOURS", 24),
        cors_origins=[o.strip() for o in origins.split(",") if o.strip()],
    )

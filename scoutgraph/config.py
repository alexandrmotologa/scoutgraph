"""Configuration, bounds, and structured logging for scoutgraph."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from dotenv import load_dotenv

load_dotenv()

WORKSPACE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{3,63}$")

MAX_SUBTASKS = 6
MIN_INITIAL_SUBTASKS = 3
MAX_INITIAL_SUBTASKS = 5
MAX_QUESTION_CHARS = 600
MAX_ANGLE_CHARS = 300
MAX_SOURCE_CHARS = 30_000
MAX_SOURCE_TITLE_CHARS = 160
MAX_CLAIM_CHARS = 500
MAX_QUOTE_CHARS = 240
MAX_URL_BYTES = 524_288
MAX_CHUNKS_PER_BRANCH = 6
DEFAULT_EMBEDDING_DIM = 384

VERIFIED_OVERLAP_THRESHOLD = 0.50
PARTIAL_OVERLAP_THRESHOLD = 0.28
MIN_RETRIEVAL_SCORE = 0.08


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int, minimum: int = 1, maximum: int = 10_000) -> int:
    try:
        parsed = int(value or default)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_origins(raw: str | None) -> list[str]:
    if not raw:
        return ["http://localhost:3000", "http://127.0.0.1:3000"]
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    supabase_url: str = field(default_factory=lambda: (os.getenv("SUPABASE_URL") or "").strip().rstrip("/"))
    supabase_anon_key: str = field(
        default_factory=lambda: (os.getenv("SUPABASE_ANON_KEY") or "").strip()
    )
    gemini_api_key: str = field(default_factory=lambda: (os.getenv("GEMINI_API_KEY") or "").strip())
    openai_api_key: str = field(default_factory=lambda: (os.getenv("OPENAI_API_KEY") or "").strip())
    openai_model: str = field(
        default_factory=lambda: (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip()
    )
    gemini_model: str = field(
        default_factory=lambda: (os.getenv("GEMINI_MODEL") or "gemini-2.0-flash").strip()
    )
    sqlite_path: str = field(
        default_factory=lambda: (os.getenv("SCOUTGRAPH_SQLITE_PATH") or ".scoutgraph/scoutgraph.db").strip()
    )
    cors_origins: list[str] = field(default_factory=lambda: _parse_origins(os.getenv("SCOUTGRAPH_CORS_ORIGINS")))
    rate_limit_requests: int = field(
        default_factory=lambda: _parse_int(os.getenv("SCOUTGRAPH_RATE_LIMIT_REQUESTS"), 60, 5, 1000)
    )
    rate_limit_window_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("SCOUTGRAPH_RATE_LIMIT_WINDOW_SECONDS"), 60, 10, 3600)
    )
    enable_url_ingest: bool = field(
        default_factory=lambda: _parse_bool(os.getenv("SCOUTGRAPH_ENABLE_URL_INGEST"), False)
    )
    log_level: str = field(default_factory=lambda: (os.getenv("SCOUTGRAPH_LOG_LEVEL") or "INFO").upper())

    @property
    def uses_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)

    @property
    def has_llm_key(self) -> bool:
        return bool(self.gemini_api_key or self.openai_api_key)

    @property
    def active_llm_provider(self) -> str:
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        return "deterministic"


def get_settings() -> Settings:
    return Settings()


def validate_workspace_id(raw: str | None) -> str:
    candidate = (raw or "default-desk").strip().lower()
    if WORKSPACE_RE.match(candidate):
        return candidate
    raise ValueError("Invalid workspace identifier format.")


def configure_logger(name: str = "scoutgraph") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, get_settings().log_level, logging.INFO))
    logger.propagate = False
    return logger


_logger = configure_logger()


def log_event(event: str, **fields: Any) -> None:
    """Emit structured JSON log line without secrets or full raw payloads."""
    sanitized: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(),
        "event": event,
    }
    for key, value in fields.items():
        if key.lower() in {"api_key", "authorization", "token", "secret", "content", "raw_content"}:
            continue
        sanitized[key] = value
    _logger.info(json.dumps(sanitized, default=str))

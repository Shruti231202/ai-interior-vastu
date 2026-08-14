"""Structured logging helpers."""
from __future__ import annotations

import logging
import sys
from datetime import UTC, datetime

from app.core.config import settings

RESERVED = {
    "REPLICATE_API_TOKEN",
    "OPENAI_API_KEY",
    "S3_ACCESS_KEY",
    "S3_SECRET_KEY",
    "SECRET_KEY",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        import json

        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if getattr(record, "job_id", None):
            payload["job_id"] = record.job_id
        if getattr(record, "stage", None):
            payload["stage"] = record.stage
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging(level: int | None = None) -> None:
    root = logging.getLogger()
    level = level or (logging.DEBUG if settings.DEBUG else logging.INFO)
    root.setLevel(level)

    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)

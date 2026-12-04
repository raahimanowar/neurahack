"""Structured JSON logging with PII redaction (ARCHITECTURE.md §12)."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone

from app.config import LOG_LEVEL

_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?88)?01[3-9]\d{8}(?!\d)")
_EXTRA = ("request_id", "dma_id", "snapshot_version", "as_of")


def redact(text: str) -> str:
    """Mask emails and Bangladesh mobile numbers before a line is logged."""
    return _PHONE.sub("[redacted]", _EMAIL.sub("[redacted]", text))


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log line with the required demo fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "event": getattr(record, "event", "log"),
            "message": redact(record.getMessage()),
        }
        for key in _EXTRA:
            if hasattr(record, key):
                payload[key] = redact(str(getattr(record, key)))
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str) -> logging.Logger:
    """Return a logger that writes JSON lines to stdout exactly once."""
    logger = logging.getLogger(name)
    logger.setLevel(LOG_LEVEL)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger

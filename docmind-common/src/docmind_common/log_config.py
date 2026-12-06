"""Structured JSON logging. Named log_config, not logging, to avoid shadowing the stdlib module."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

# Attributes every LogRecord has; anything else on a record came from ``extra=...``.
_STANDARD_ATTRS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}

# The current request's correlation id (set by a web service per request; see rag-service's
# middleware). A ContextVar, not a global: each request, thread or asyncio task sees its own
# value, the Python counterpart of Java's MDC.
correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


class JsonFormatter(logging.Formatter):
    """One JSON object per line, so log tooling can filter on fields such as ``document_id``
    (the correlation ID that follows a document from api-service through this worker)."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if (cid := correlation_id.get()) is not None:
            entry["correlation_id"] = cid
        # Promote fields passed via extra={"document_id": ...} to top-level keys.
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS:
                entry[key] = value
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Routes all logging to stdout as JSON. Containers log to stdout; Docker collects it."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # Libraries that are chatty at INFO (pika: every connection step; httpx: every model
    # request). Keep their warnings only; our own logs already say what happened.
    for noisy in ("pika", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

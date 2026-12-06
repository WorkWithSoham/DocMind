import json
import logging

from docmind_common.log_config import JsonFormatter


def _format(record: logging.LogRecord) -> dict:
    return json.loads(JsonFormatter().format(record))


def test_formats_record_as_json_with_core_fields():
    record = logging.makeLogRecord(
        {"name": "worker", "levelname": "INFO", "msg": "hello %s", "args": ("world",)}
    )

    entry = _format(record)

    assert entry["message"] == "hello world"
    assert entry["level"] == "INFO"
    assert entry["logger"] == "worker"
    assert "ts" in entry


def test_promotes_extra_fields_to_top_level():
    record = logging.makeLogRecord({"msg": "processing", "document_id": "abc-123"})

    assert _format(record)["document_id"] == "abc-123"


def test_includes_correlation_id_when_set():
    from docmind_common.log_config import correlation_id

    token = correlation_id.set("req-42")
    try:
        assert _format(logging.makeLogRecord({"msg": "x"}))["correlation_id"] == "req-42"
    finally:
        correlation_id.reset(token)
    assert "correlation_id" not in _format(logging.makeLogRecord({"msg": "x"}))

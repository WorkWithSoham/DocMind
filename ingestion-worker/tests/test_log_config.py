import json
import logging

from ingestion_worker.log_config import JsonFormatter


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

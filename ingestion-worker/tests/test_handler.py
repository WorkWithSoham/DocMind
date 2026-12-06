import pytest
from pydantic import ValidationError

from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.events import DocumentUploaded
from ingestion_worker.handler import handler, ingest
from ingestion_worker.settings import get_settings


def test_ingest_parses_the_uploaded_pdf(settings, make_pdf, event_for):
    event = DocumentUploaded.model_validate(event_for(make_pdf(["One.", "Two."])))

    result = ingest(event, settings)

    assert result == {"document_id": str(event.document_id), "status": "PARSED", "pages": 2}


def test_ingest_refuses_a_file_whose_hash_does_not_match(settings, make_pdf, event_for):
    raw = event_for(make_pdf(["One."])) | {"sha256": "0" * 64}

    with pytest.raises(PermanentIngestionError, match="sha256 mismatch"):
        ingest(DocumentUploaded.model_validate(raw), settings)


def test_handler_reads_settings_from_environment(monkeypatch, storage_root, make_pdf, event_for):
    monkeypatch.setenv("RABBITMQ_USER", "test")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "test")
    monkeypatch.setenv("FILE_STORAGE_PATH", str(storage_root))
    get_settings.cache_clear()
    try:
        result = handler(event_for(make_pdf(["One."])), None)
    finally:
        get_settings.cache_clear()

    assert result["status"] == "PARSED"


def test_handler_rejects_event_that_breaks_contract():
    with pytest.raises(ValidationError):
        handler({"document_id": "x"}, None)

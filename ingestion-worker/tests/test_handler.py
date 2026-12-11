import pytest
from pydantic import ValidationError

from ingestion_worker import handler as handler_module
from ingestion_worker.delivery import Delivery
from ingestion_worker.events import DocumentUploaded
from ingestion_worker.handler import handler
from ingestion_worker.settings import get_settings


def test_handler_validates_event_and_passes_env_settings_to_ingest(
    monkeypatch, uploaded_event, storage_root
):
    for name, value in {
        "RABBITMQ_USER": "u",
        "RABBITMQ_PASSWORD": "p",
        "POSTGRES_DB": "d",
        "POSTGRES_USER": "u",
        "POSTGRES_PASSWORD": "p",
        "FILE_STORAGE_PATH": str(storage_root),
    }.items():
        monkeypatch.setenv(name, value)
    seen = {}
    monkeypatch.setattr(
        handler_module,
        "ingest",
        lambda event, settings, delivery: (
            seen.update(event=event, settings=settings, delivery=delivery) or {"status": "OK"}
        ),
    )
    get_settings.cache_clear()
    try:
        assert handler(uploaded_event, Delivery(2, 4)) == {"status": "OK"}
    finally:
        get_settings.cache_clear()

    assert isinstance(seen["event"], DocumentUploaded)
    assert seen["settings"].file_storage_path == storage_root
    assert seen["delivery"] == Delivery(2, 4)


def test_handler_rejects_event_that_breaks_contract():
    with pytest.raises(ValidationError):
        handler({"document_id": "x"}, None)

import pytest
from pydantic import ValidationError

from ingestion_worker.handler import handler


def test_handler_accepts_contract_event(uploaded_event):
    result = handler(uploaded_event, None)

    assert result == {"document_id": uploaded_event["document_id"], "status": "RECEIVED"}


def test_handler_rejects_event_that_breaks_contract():
    with pytest.raises(ValidationError):
        handler({"document_id": "x"}, None)

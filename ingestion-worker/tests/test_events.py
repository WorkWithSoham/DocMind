import pytest
from pydantic import ValidationError

from ingestion_worker.events import DocumentUploaded


def test_contract_example_parses(uploaded_event):
    event = DocumentUploaded.model_validate(uploaded_event)

    assert str(event.document_id) == uploaded_event["document_id"]
    assert event.content_type == "application/pdf"


def test_unknown_fields_are_ignored_so_producers_can_add_fields(uploaded_event):
    uploaded_event["new_field"] = "added by a newer api-service"

    DocumentUploaded.model_validate(uploaded_event)


@pytest.mark.parametrize(
    "field", ["event_id", "document_id", "storage_uri", "content_type", "sha256", "occurred_at"]
)
def test_every_contract_field_is_required(uploaded_event, field):
    del uploaded_event[field]

    with pytest.raises(ValidationError):
        DocumentUploaded.model_validate(uploaded_event)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sha256", "ABC"),  # wrong length, upper case
        ("document_id", "not-a-uuid"),
        ("occurred_at", "2026-12-04T03:17:26"),  # no time zone
    ],
)
def test_invalid_values_are_rejected(uploaded_event, field, value):
    uploaded_event[field] = value

    with pytest.raises(ValidationError):
        DocumentUploaded.model_validate(uploaded_event)

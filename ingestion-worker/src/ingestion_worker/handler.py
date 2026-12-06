"""Lambda-shaped entry point: all ingestion logic lives behind ``handler(event, context)``.

Nothing here knows about RabbitMQ. The queue consumer (consumer.py) is a thin adapter that
calls this function, so the same code could run on AWS Lambda behind SQS with only a
different adapter (one that unwraps ``event["Records"][i]["body"]``).
"""

import logging
from typing import Any

from ingestion_worker.events import DocumentUploaded
from ingestion_worker.parse import parse
from ingestion_worker.settings import Settings, get_settings
from ingestion_worker.storage import resolve_local_file

log = logging.getLogger(__name__)


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Processes one ``document.uploaded`` event.

    Kept to validation plus a call into :func:`ingest`, so the pipeline itself can be tested
    with explicit settings and a typed event, without going through env vars.

    Args:
        event: the decoded JSON payload of the message.
        context: runtime context (Lambda passes one; locally it is unused).

    Returns:
        A small summary, as a Lambda would return, useful in logs and tests.

    Raises:
        pydantic.ValidationError: the event does not match the contract (a poison message).
        PermanentIngestionError: the file can never be ingested (corrupt, no text, ...).
    """
    uploaded = DocumentUploaded.model_validate(event)
    log.info(
        "Received document.uploaded",
        extra={
            "document_id": str(uploaded.document_id),
            "event_id": str(uploaded.event_id),
            "queue_lag_s": round(uploaded.age_seconds, 3),
        },
    )
    return ingest(uploaded, get_settings())


def ingest(uploaded: DocumentUploaded, settings: Settings) -> dict[str, Any]:
    """The pipeline: locate and verify the file, parse it into pages.

    Next steps extend this: chunk -> embed -> write chunks + status in one transaction.
    """
    path = resolve_local_file(uploaded.storage_uri, settings.file_storage_path, uploaded.sha256)
    pages = parse(path, uploaded.content_type)
    return {"document_id": str(uploaded.document_id), "status": "PARSED", "pages": len(pages)}

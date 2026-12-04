"""Lambda-shaped entry point: all ingestion logic lives behind ``handler(event, context)``.

Nothing here knows about RabbitMQ. The queue consumer (consumer.py) is a thin adapter that
calls this function, so the same code could run on AWS Lambda behind SQS with only a
different adapter (one that unwraps ``event["Records"][i]["body"]``).
"""

import logging
from typing import Any

from ingestion_worker.events import DocumentUploaded

log = logging.getLogger(__name__)


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Processes one ``document.uploaded`` event.

    Args:
        event: the decoded JSON payload of the message.
        context: runtime context (Lambda passes one; locally it is unused).

    Returns:
        A small summary, as a Lambda would return, useful in logs and tests.

    Raises:
        pydantic.ValidationError: the event does not match the contract. Retrying cannot fix
            that, so the consumer treats it as a poison message.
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
    # Next steps: parse -> chunk -> embed -> write chunks + status in one transaction.
    return {"document_id": str(uploaded.document_id), "status": "RECEIVED"}

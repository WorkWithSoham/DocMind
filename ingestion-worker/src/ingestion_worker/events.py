"""Typed view of incoming events. Must match docs/events/document.uploaded.json."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class DocumentUploaded(BaseModel):
    """The ``document.uploaded`` event published by api-service after a new document commits.

    ``extra="ignore"``: the producer may add fields without breaking this consumer
    (additive evolution). Frozen, because an event is a fact and is never edited.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    event_id: UUID
    document_id: UUID  # the idempotency key: re-processing the same document must be safe
    storage_uri: str  # file:///data/files/<id>.pdf today, s3://... later
    content_type: str
    sha256: Sha256Hex
    occurred_at: AwareDatetime  # aware: a timestamp without a zone is ambiguous

    @property
    def age_seconds(self) -> float:
        """How long the event waited before processing: a cheap queue-lag signal for logs."""
        return (datetime.now(self.occurred_at.tzinfo) - self.occurred_at).total_seconds()

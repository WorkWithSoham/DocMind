"""Request and response models: the API contract, validated and documented in OpenAPI."""

from uuid import UUID

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    """A question, optionally scoped to some documents."""

    question: str = Field(min_length=1, max_length=2000, examples=["Why do chunks overlap?"])
    top_k: int | None = Field(
        default=None, ge=1, le=20, description="Chunks to retrieve (default from config)."
    )
    document_ids: list[UUID] | None = Field(
        default=None, description="Search only these documents. Omit to search all."
    )


class Citation(BaseModel):
    """One retrieved passage. ``number`` matches the [n] markers in the answer."""

    number: int
    document_id: UUID
    filename: str
    chunk_id: UUID
    chunk_index: int
    page_from: int
    page_to: int
    snippet: str = Field(description="Start of the chunk text, for display.")
    score: float = Field(description="Cosine similarity to the question (higher is closer).")
    cited: bool = Field(description="Whether the answer references this passage as [n].")


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]


class ErrorResponse(BaseModel):
    """Same shape as api-service's errors: a stable machine code plus a human message."""

    code: str
    message: str

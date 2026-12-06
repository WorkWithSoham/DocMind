"""Lambda-shaped entry point: all ingestion logic lives behind ``handler(event, context)``.

Nothing here knows about RabbitMQ. The queue consumer (consumer.py) is a thin adapter that
calls this function, so the same code could run on AWS Lambda behind SQS with only a
different adapter (one that unwraps ``event["Records"][i]["body"]``).
"""

import logging
from collections.abc import Callable
from typing import Any

import psycopg
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ingestion_worker import repo
from ingestion_worker.chunk import chunk_pages
from ingestion_worker.embed import embed_chunks, get_embeddings
from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.events import DocumentUploaded
from ingestion_worker.parse import parse
from ingestion_worker.settings import Settings, get_settings
from ingestion_worker.storage import resolve_local_file

log = logging.getLogger(__name__)

Chunker = Callable[[list[Document], int, int], list[Document]]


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


def ingest(
    uploaded: DocumentUploaded,
    settings: Settings,
    *,
    chunker: Chunker = chunk_pages,
    embeddings: Embeddings | None = None,
    connect: Callable[[Settings], psycopg.Connection] = repo.connect,
) -> dict[str, Any]:
    """The pipeline: claim -> verify file -> parse -> chunk -> embed -> write, idempotently.

    Two short transactions bracket the slow work (claim, then write), so no lock is held
    while embedding. Any failure after the claim marks the document FAILED with the error,
    then re-raises so the consumer can settle the message.

    The keyword arguments exist for tests (a stand-in chunker, fake embeddings); production
    uses the defaults.
    """
    doc_id = uploaded.document_id
    log_extra = {"document_id": str(doc_id)}
    with connect(settings) as conn:
        claim = repo.start_processing(conn, doc_id)
        if claim.already_indexed:
            log.info("Already indexed, skipping", extra=log_extra)
            return {"document_id": str(doc_id), "status": "SKIPPED"}
        try:
            path = resolve_local_file(
                uploaded.storage_uri, settings.file_storage_path, uploaded.sha256
            )
            pages = parse(path, uploaded.content_type)
            chunks = chunker(pages, settings.chunk_size, settings.chunk_overlap)
            if not chunks:
                raise PermanentIngestionError("Chunker produced no chunks")
            vectors = embed_chunks(
                chunks,
                embeddings or get_embeddings(settings),
                batch_size=settings.embed_batch_size,
                expected_dim=settings.embed_dim,
            )
            repo.replace_chunks(conn, doc_id, _to_rows(chunks, vectors), claim.attempt)
        except Exception as exc:
            _mark_failed_quietly(conn, uploaded, claim.attempt, exc)
            raise
    log.info("Indexed", extra=log_extra | {"chunks": len(chunks), "attempt": claim.attempt})
    return {
        "document_id": str(doc_id),
        "status": "INDEXED",
        "pages": len(pages),
        "chunks": len(chunks),
    }


def _to_rows(chunks: list[Document], vectors: list[list[float]]) -> list[repo.ChunkRow]:
    """Pairs each chunk with its vector; the chunker's metadata becomes the row's columns."""
    return [
        repo.ChunkRow(
            chunk_index=c.metadata["chunk_index"],
            content=c.page_content,
            token_count=c.metadata["token_count"],
            page_from=c.metadata["page_from"],
            page_to=c.metadata["page_to"],
            embedding=v,
        )
        for c, v in zip(chunks, vectors, strict=True)
    ]


def _mark_failed_quietly(
    conn: psycopg.Connection, uploaded: DocumentUploaded, attempt: int, exc: Exception
) -> None:
    """Best effort: if recording the failure itself fails (e.g. the database is down), log
    that and let the ORIGINAL error propagate, since it is the one worth seeing."""
    try:
        repo.mark_failed(conn, uploaded.document_id, attempt, f"{type(exc).__name__}: {exc}")
    except Exception:
        log.exception(
            "Could not record FAILED status", extra={"document_id": str(uploaded.document_id)}
        )

"""Postgres access for ingestion: hand-written SQL over psycopg 3.

Flyway owns the schema (db/migrations); this module only reads and writes rows. Each
function runs its own short transaction, so no transaction or row lock is ever held
while the slow steps (parsing, embedding) run.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg.conninfo import make_conninfo

from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.settings import Settings

# Long tracebacks don't belong in a status table; the full error is in the logs.
_MAX_ERROR_CHARS = 2000


@dataclass(frozen=True)
class Claim:
    """Result of :func:`start_processing`: whether to proceed, and which attempt this is."""

    attempt: int
    duplicate: bool  # this event was already processed: skip it


@dataclass(frozen=True)
class ChunkRow:
    """One row of ``chunks``, ready to insert."""

    chunk_index: int
    content: str
    token_count: int
    page_from: int
    page_to: int
    embedding: Sequence[float]


def connect(settings: Settings) -> psycopg.Connection:
    """Opens a connection with the pgvector type registered, so Python vectors map to the
    ``vector`` column type. One connection per handler call: simple and Lambda-shaped; a
    long-running worker could keep a pool instead."""
    conn = psycopg.connect(
        make_conninfo(
            host=settings.postgres_host,
            port=settings.postgres_port,
            dbname=settings.postgres_db,
            user=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            application_name="ingestion-worker",  # visible in pg_stat_activity
        )
    )
    register_vector(conn)
    return conn


def start_processing(conn: psycopg.Connection, document_id: UUID, event_id: UUID) -> Claim:
    """Marks a document PROCESSING and records the attempt, unless this EVENT was already
    processed.

    Committed on its own, so the status endpoint shows progress while embedding runs.
    Deduplication is by event, not by document status: a redelivered event is skipped,
    but a new event for an INDEXED document (a re-index) is processed.

    Raises:
        PermanentIngestionError: the document row no longer exists (deleted after upload).
    """
    with conn.transaction(), conn.cursor() as cur:
        row = cur.execute(
            "SELECT status FROM documents WHERE id = %s FOR UPDATE", (document_id,)
        ).fetchone()
        if row is None:
            raise PermanentIngestionError(f"Document {document_id} does not exist")
        attempt = _next_attempt(cur, document_id)
        if _already_processed(cur, event_id):
            return Claim(attempt=attempt, duplicate=True)
        cur.execute("UPDATE documents SET status = 'PROCESSING' WHERE id = %s", (document_id,))
        _record_event(cur, document_id, "PROCESSING", attempt)
    return Claim(attempt=attempt, duplicate=False)


def replace_chunks(
    conn: psycopg.Connection,
    document_id: UUID,
    event_id: UUID,
    rows: Sequence[ChunkRow],
    attempt: int,
) -> bool:
    """Swaps in a document's chunks, marks it INDEXED and records the event as processed,
    all in one transaction. Returns False (and changes nothing) if the event was already
    processed by an overlapping delivery.

    Delete-then-insert makes the result the same whether this is the first run or a re-run:
    exactly this set of chunks, and readers never see a half-written mix (the old set stays
    visible until commit). Recording the event in the same transaction is what makes the
    effect exactly-once on top of at-least-once delivery.
    """
    with conn.transaction(), conn.cursor() as cur:
        # Lock the parent row: two overlapping deliveries write one at a time instead of
        # interleaving their deletes and inserts. The second one, once it gets the lock,
        # finds the first one's event row and backs off.
        cur.execute("SELECT 1 FROM documents WHERE id = %s FOR UPDATE", (document_id,))
        cur.execute(
            "INSERT INTO processed_events (event_id, document_id) VALUES (%s, %s) "
            "ON CONFLICT (event_id) DO NOTHING",
            (event_id, document_id),
        )
        if cur.rowcount == 0:
            return False
        cur.execute("DELETE FROM chunks WHERE document_id = %s", (document_id,))
        cur.executemany(
            """
            INSERT INTO chunks
                (document_id, chunk_index, content, token_count, page_from, page_to, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    document_id,
                    r.chunk_index,
                    r.content,
                    r.token_count,
                    r.page_from,
                    r.page_to,
                    np.asarray(r.embedding, dtype=np.float32),
                )
                for r in rows
            ],
        )
        cur.execute("UPDATE documents SET status = 'INDEXED' WHERE id = %s", (document_id,))
        _record_event(cur, document_id, "INDEXED", attempt)
    return True


def mark_failed(
    conn: psycopg.Connection, document_id: UUID, attempt: int, error: str, *, final: bool
) -> None:
    """Records a failed attempt, so the document doesn't sit in PROCESSING forever and the
    status endpoint can say why. ``final=False`` means a retry is scheduled: the status is
    RETRYING, not FAILED, so clients keep waiting. Chunks from an earlier successful run are
    left untouched."""
    status = "FAILED" if final else "RETRYING"
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("UPDATE documents SET status = %s WHERE id = %s", (status, document_id))
        if cur.rowcount:
            _record_event(cur, document_id, status, attempt, error[:_MAX_ERROR_CHARS])


def _next_attempt(cur: psycopg.Cursor, document_id: UUID) -> int:
    """Attempts are counted from the history: each PROCESSING event is one attempt started."""
    row = cur.execute(
        "SELECT count(*) FROM ingestion_events WHERE document_id = %s AND status = 'PROCESSING'",
        (document_id,),
    ).fetchone()
    return (row[0] if row else 0) + 1


def _already_processed(cur: psycopg.Cursor, event_id: UUID) -> bool:
    return (
        cur.execute("SELECT 1 FROM processed_events WHERE event_id = %s", (event_id,)).fetchone()
        is not None
    )


def _record_event(
    cur: psycopg.Cursor, document_id: UUID, status: str, attempt: int, error: str | None = None
) -> None:
    cur.execute(
        """
        INSERT INTO ingestion_events (document_id, status, attempt, error)
        VALUES (%s, %s, %s, %s)
        """,
        (document_id, status, attempt, error),
    )

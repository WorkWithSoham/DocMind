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
    already_indexed: bool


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


def start_processing(conn: psycopg.Connection, document_id: UUID) -> Claim:
    """Marks a document PROCESSING and records the attempt, unless it is already INDEXED.

    Committed on its own, so the status endpoint shows progress while embedding runs.
    An INDEXED document is skipped: the message is a redelivery or a duplicate, and
    re-embedding would only cost time. Any other status (UPLOADED, a FAILED retry, or a
    PROCESSING left behind by a crashed worker) proceeds.

    Raises:
        PermanentIngestionError: the document row no longer exists (deleted after upload).
    """
    with conn.transaction(), conn.cursor() as cur:
        row = cur.execute(
            "SELECT status FROM documents WHERE id = %s FOR UPDATE", (document_id,)
        ).fetchone()
        if row is None:
            raise PermanentIngestionError(f"Document {document_id} does not exist")
        (status,) = row
        attempt = _next_attempt(cur, document_id)
        if status == "INDEXED":
            return Claim(attempt=attempt, already_indexed=True)
        cur.execute("UPDATE documents SET status = 'PROCESSING' WHERE id = %s", (document_id,))
        _record_event(cur, document_id, "PROCESSING", attempt)
    return Claim(attempt=attempt, already_indexed=False)


def replace_chunks(
    conn: psycopg.Connection, document_id: UUID, rows: Sequence[ChunkRow], attempt: int
) -> None:
    """Swaps in a document's chunks and marks it INDEXED, all in one transaction.

    Delete-then-insert is what makes re-ingestion idempotent: whether this is the first run
    or the fifth redelivery, the document ends with exactly this set of chunks, and readers
    never see a half-written mix (the old set stays visible until commit).
    """
    with conn.transaction(), conn.cursor() as cur:
        # Lock the parent row: two overlapping attempts for one document write one at a time
        # instead of interleaving their deletes and inserts.
        cur.execute("SELECT 1 FROM documents WHERE id = %s FOR UPDATE", (document_id,))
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


def mark_failed(conn: psycopg.Connection, document_id: UUID, attempt: int, error: str) -> None:
    """Records a failed attempt, so the document doesn't sit in PROCESSING forever and the
    status endpoint can say why. Chunks from an earlier successful run are left untouched."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("UPDATE documents SET status = 'FAILED' WHERE id = %s", (document_id,))
        if cur.rowcount:
            _record_event(cur, document_id, "FAILED", attempt, error[:_MAX_ERROR_CHARS])


def _next_attempt(cur: psycopg.Cursor, document_id: UUID) -> int:
    """Attempts are counted from the history: each PROCESSING event is one attempt started."""
    row = cur.execute(
        "SELECT count(*) FROM ingestion_events WHERE document_id = %s AND status = 'PROCESSING'",
        (document_id,),
    ).fetchone()
    return (row[0] if row else 0) + 1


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

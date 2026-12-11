"""repo.py against a real Postgres with the production migrations."""

from uuid import uuid4

import numpy as np
import pytest

from ingestion_worker import repo
from ingestion_worker.errors import PermanentIngestionError


def status_of(conn, doc_id) -> str:
    return conn.execute("SELECT status FROM documents WHERE id = %s", (doc_id,)).fetchone()[0]


def events_of(conn, doc_id) -> list[tuple]:
    return conn.execute(
        "SELECT status, attempt, error FROM ingestion_events WHERE document_id = %s ORDER BY id",
        (doc_id,),
    ).fetchall()


def rows(n: int, dim: int = 768) -> list[repo.ChunkRow]:
    return [
        repo.ChunkRow(
            chunk_index=i,
            content=f"chunk {i}",
            token_count=2,
            page_from=1,
            page_to=1,
            embedding=[i / 10] * dim,
        )
        for i in range(n)
    ]


def test_start_processing_claims_an_uploaded_document(conn, insert_document):
    doc_id = insert_document()

    claim = repo.start_processing(conn, doc_id, uuid4())

    assert claim == repo.Claim(attempt=1, duplicate=False)
    assert status_of(conn, doc_id) == "PROCESSING"
    assert events_of(conn, doc_id) == [("PROCESSING", 1, None)]


def test_a_redelivery_after_a_crash_is_the_next_attempt(conn, insert_document):
    doc_id = insert_document()
    event_id = uuid4()
    repo.start_processing(conn, doc_id, event_id)  # worker crashed after this

    claim = repo.start_processing(conn, doc_id, event_id)

    assert claim == repo.Claim(attempt=2, duplicate=False)


def test_an_already_processed_event_is_a_duplicate(conn, insert_document):
    doc_id = insert_document()
    event_id = uuid4()
    repo.replace_chunks(conn, doc_id, event_id, rows(1), attempt=1)

    claim = repo.start_processing(conn, doc_id, event_id)

    assert claim.duplicate
    assert status_of(conn, doc_id) == "INDEXED"


def test_a_new_event_for_an_indexed_document_is_claimed(conn, insert_document):
    # A re-index (e.g. with a different chunk size) arrives as a new event.
    doc_id = insert_document()
    repo.replace_chunks(conn, doc_id, uuid4(), rows(1), attempt=1)

    claim = repo.start_processing(conn, doc_id, uuid4())

    assert not claim.duplicate
    assert status_of(conn, doc_id) == "PROCESSING"


def test_a_deleted_document_is_a_permanent_failure(conn):
    with pytest.raises(PermanentIngestionError, match="does not exist"):
        repo.start_processing(conn, uuid4(), uuid4())


def test_replace_chunks_writes_chunks_with_vectors_and_marks_indexed(conn, insert_document):
    doc_id = insert_document()
    claim = repo.start_processing(conn, doc_id, event_id := uuid4())

    assert repo.replace_chunks(conn, doc_id, event_id, rows(3), claim.attempt)

    stored = conn.execute(
        "SELECT chunk_index, content, embedding FROM chunks WHERE document_id = %s "
        "ORDER BY chunk_index",
        (doc_id,),
    ).fetchall()
    assert [(i, c) for i, c, _ in stored] == [(0, "chunk 0"), (1, "chunk 1"), (2, "chunk 2")]
    # pgvector round trip: a Vector object holding the stored (float32) values.
    assert np.allclose(stored[2][2].to_list(), [0.2] * 768)
    assert status_of(conn, doc_id) == "INDEXED"
    assert events_of(conn, doc_id) == [("PROCESSING", 1, None), ("INDEXED", 1, None)]
    processed = conn.execute(
        "SELECT document_id FROM processed_events WHERE event_id = %s", (event_id,)
    ).fetchone()
    assert processed == (doc_id,)


def test_replace_chunks_for_an_already_processed_event_changes_nothing(conn, insert_document):
    # Two overlapping deliveries of one event: the second must not redo the swap.
    doc_id = insert_document()
    event_id = uuid4()
    assert repo.replace_chunks(conn, doc_id, event_id, rows(3), attempt=1)

    assert not repo.replace_chunks(conn, doc_id, event_id, rows(5), attempt=2)

    count = conn.execute(
        "SELECT count(*) FROM chunks WHERE document_id = %s", (doc_id,)
    ).fetchone()[0]
    assert count == 3


def test_replace_chunks_twice_leaves_only_the_second_set(conn, insert_document):
    # The idempotency guarantee: a re-run never trips unique(document_id, chunk_index)
    # and never leaves stale chunks from a longer earlier run.
    doc_id = insert_document()
    repo.replace_chunks(conn, doc_id, uuid4(), rows(5), attempt=1)

    repo.replace_chunks(conn, doc_id, uuid4(), rows(2), attempt=2)

    count = conn.execute(
        "SELECT count(*) FROM chunks WHERE document_id = %s", (doc_id,)
    ).fetchone()[0]
    assert count == 2


def test_a_failed_insert_leaves_the_previous_chunks_intact(conn, insert_document):
    doc_id = insert_document()
    repo.replace_chunks(conn, doc_id, uuid4(), rows(3), attempt=1)

    with pytest.raises(Exception):  # noqa: B017  (any DB error: wrong vector size here)
        repo.replace_chunks(conn, doc_id, uuid4(), rows(2, dim=5), attempt=2)

    # The DELETE rolled back with the failed INSERT: readers still see the old, whole set.
    count = conn.execute(
        "SELECT count(*) FROM chunks WHERE document_id = %s", (doc_id,)
    ).fetchone()[0]
    assert count == 3
    assert status_of(conn, doc_id) == "INDEXED"


def test_mark_failed_records_status_and_error(conn, insert_document):
    doc_id = insert_document()
    claim = repo.start_processing(conn, doc_id, uuid4())

    repo.mark_failed(conn, doc_id, claim.attempt, "PermanentIngestionError: no text", final=True)

    assert status_of(conn, doc_id) == "FAILED"
    assert events_of(conn, doc_id)[-1] == ("FAILED", 1, "PermanentIngestionError: no text")


def test_a_non_final_failure_is_recorded_as_retrying(conn, insert_document):
    doc_id = insert_document()
    claim = repo.start_processing(conn, doc_id, uuid4())

    repo.mark_failed(conn, doc_id, claim.attempt, "OperationalError: db down", final=False)

    assert status_of(conn, doc_id) == "RETRYING"
    assert events_of(conn, doc_id)[-1] == ("RETRYING", 1, "OperationalError: db down")

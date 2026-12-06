"""ingest() end to end: real PDF on disk, real Postgres, fake embeddings.

Uses a stand-in chunker (one chunk per page) so these tests check the pipeline wiring
independently of chunk_pages, which has its own spec in test_chunk.py.
"""

import pytest
from langchain_core.documents import Document

from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.events import DocumentUploaded
from ingestion_worker.handler import ingest
from ingestion_worker.tokens import count_tokens


def one_chunk_per_page(pages: list[Document], size: int, overlap: int) -> list[Document]:
    return [
        Document(
            page_content=p.page_content,
            metadata={
                "chunk_index": i,
                "token_start": 0,
                "token_count": count_tokens(p.page_content),
                "page_from": p.metadata["page"],
                "page_to": p.metadata["page"],
            },
        )
        for i, p in enumerate(pages)
    ]


@pytest.fixture
def uploaded(make_pdf, event_for, insert_document):
    def _uploaded(pages: list[str]) -> DocumentUploaded:
        path = make_pdf(pages)
        doc_id = insert_document(path)
        return DocumentUploaded.model_validate(event_for(path) | {"document_id": str(doc_id)})

    return _uploaded


def test_pdf_is_parsed_chunked_embedded_and_indexed(db_settings, conn, uploaded):
    event = uploaded(["Page one text.", "", "Page three text."])

    result = ingest(event, db_settings, chunker=one_chunk_per_page)

    assert result["status"] == "INDEXED"
    assert result["chunks"] == 2
    stored = conn.execute(
        "SELECT chunk_index, page_from, content FROM chunks WHERE document_id = %s "
        "ORDER BY chunk_index",
        (event.document_id,),
    ).fetchall()
    assert [(i, p) for i, p, _ in stored] == [(0, 1), (1, 3)]
    assert "Page three text." in stored[1][2]


def test_redelivered_event_for_an_indexed_document_is_skipped(db_settings, uploaded):
    event = uploaded(["Some text."])
    ingest(event, db_settings, chunker=one_chunk_per_page)

    again = ingest(event, db_settings, chunker=one_chunk_per_page)

    assert again["status"] == "SKIPPED"


def test_permanent_failure_marks_document_failed_with_the_reason(db_settings, conn, uploaded):
    event = uploaded(["", ""])  # no text at all

    with pytest.raises(PermanentIngestionError):
        ingest(event, db_settings, chunker=one_chunk_per_page)

    status, error = conn.execute(
        "SELECT d.status, e.error FROM documents d JOIN ingestion_events e "
        "ON e.document_id = d.id WHERE d.id = %s ORDER BY e.id DESC LIMIT 1",
        (event.document_id,),
    ).fetchone()
    assert status == "FAILED"
    assert "No extractable text" in error


def test_failed_document_can_be_retried_successfully(db_settings, conn, uploaded):
    event = uploaded(["Recoverable text."])

    def broken_chunker(pages, size, overlap):
        raise RuntimeError("bug in chunker")

    with pytest.raises(RuntimeError):
        ingest(event, db_settings, chunker=broken_chunker)
    result = ingest(event, db_settings, chunker=one_chunk_per_page)

    assert result["status"] == "INDEXED"
    attempts = conn.execute(
        "SELECT status, attempt FROM ingestion_events WHERE document_id = %s ORDER BY id",
        (event.document_id,),
    ).fetchall()
    assert attempts == [("PROCESSING", 1), ("FAILED", 1), ("PROCESSING", 2), ("INDEXED", 2)]

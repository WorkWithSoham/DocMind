"""Re-chunks and re-embeds the eval corpus with different chunking, for the experiments.

    uv run python -m docmind_eval.reindex --chunk-size 200 --chunk-overlap 20

Runs the ingestion worker's real pipeline (``ingest``) in-process, with the chunk settings
overridden: same parser, chunker, embedder and write path as production, just without the
queue. Each run sends a NEW event id, which is what tells the worker this is a deliberate
re-index rather than a redelivery (its dedupe is keyed by event, not by document).

Remember to re-index back to the production setting (CHUNK_SIZE / CHUNK_OVERLAP) when done.
"""

import argparse
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
from ingestion_worker.events import DocumentUploaded
from ingestion_worker.handler import ingest
from ingestion_worker.settings import get_settings as worker_settings

from docmind_eval.corpus import document_ids, load_corpus


def reindex(chunk_size: int, chunk_overlap: int) -> None:
    """Re-ingests every corpus document with the given chunking, one after another."""
    settings = worker_settings().model_copy(
        update={"chunk_size": chunk_size, "chunk_overlap": chunk_overlap}
    )
    corpus = load_corpus()
    conninfo = psycopg.conninfo.make_conninfo(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
    )
    with psycopg.connect(conninfo) as conn:
        ids = document_ids(conn, corpus)
        rows = {
            doc_id: (uri, content_type, sha)
            for doc_id, uri, content_type, sha in conn.execute(
                "SELECT id, storage_uri, content_type, sha256 FROM documents WHERE id = ANY(%s)",
                (list(ids.values()),),
            )
        }
    for slug, doc_id in ids.items():
        uri, content_type, sha = rows[doc_id]
        event = DocumentUploaded(
            event_id=uuid4(),
            document_id=doc_id,
            storage_uri=uri,
            content_type=content_type,
            sha256=sha,
            occurred_at=datetime.now(UTC),
        )
        started = time.monotonic()
        result = ingest(event, settings)
        print(
            f"{slug:<14} {result['status']:<8} {result.get('chunks', '-'):>4} chunks "
            f"({time.monotonic() - started:.1f}s)"
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--chunk-size", type=int, required=True)
    parser.add_argument("--chunk-overlap", type=int, required=True)
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # font-decoding noise from IRS PDFs
    reindex(args.chunk_size, args.chunk_overlap)


if __name__ == "__main__":
    main()

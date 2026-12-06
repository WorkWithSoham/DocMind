"""Retriever v1: vector similarity search over ``chunks``, in our own SQL.

A custom LangChain ``BaseRetriever`` rather than LangChain's PGVector store: Flyway owns the
schema, and Week 2 turns this query into hybrid search (vector + full-text, merged with
reciprocal rank fusion), which needs full control of the SQL.
"""

from collections.abc import Sequence
from uuid import UUID

import numpy as np
from docmind_common import as_query
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# `<=>` is pgvector's cosine DISTANCE operator: 0 = same direction, 2 = opposite. Ordering by
# the raw operator expression (not by an alias) is what lets Postgres use an HNSW index on
# `embedding` once we add one in Week 3; until then this is an exact scan of every chunk.
_SEARCH_SQL = """
    SELECT c.id          AS chunk_id,
           c.document_id,
           d.filename,
           c.chunk_index,
           c.content,
           c.page_from,
           c.page_to,
           c.embedding <=> %(query)s AS distance
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE %(document_ids)s::uuid[] IS NULL OR c.document_id = ANY(%(document_ids)s)
    ORDER BY c.embedding <=> %(query)s
    LIMIT %(k)s
"""


class PgRetriever(BaseRetriever):
    """Finds the ``k`` chunks whose embeddings are closest to the question's.

    Being a ``BaseRetriever`` makes it a LangChain Runnable: it plugs into LCEL chains and
    tracing like any built-in retriever, while the retrieval logic stays ours.
    """

    pool: ConnectionPool
    embeddings: Embeddings
    k: int = 5
    # Optional scope: search only these documents ("ask about this PDF").
    document_ids: Sequence[UUID] | None = None

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        # The question gets the QUERY prefix (chunks were stored with the DOCUMENT prefix).
        vector = np.asarray(self.embeddings.embed_query(as_query(query)), dtype=np.float32)
        params = {
            "query": vector,
            "k": self.k,
            "document_ids": list(self.document_ids) if self.document_ids else None,
        }
        with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(_SEARCH_SQL, params).fetchall()
        return [_to_document(row) for row in rows]


def _to_document(row: dict) -> Document:
    """Everything a citation needs travels in metadata, so citations are built from what was
    actually retrieved, never parsed out of the model's answer."""
    return Document(
        page_content=row["content"],
        metadata={
            "chunk_id": row["chunk_id"],
            "document_id": row["document_id"],
            "filename": row["filename"],
            "chunk_index": row["chunk_index"],
            "page_from": row["page_from"],
            "page_to": row["page_to"],
            # Cosine similarity (1 - distance): higher is more similar, easier to read in logs.
            "score": 1.0 - float(row["distance"]),
        },
    )

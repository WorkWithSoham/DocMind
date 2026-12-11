"""Retrievers over ``chunks``, in our own SQL: vector, keyword (full-text) and hybrid.

Custom LangChain ``BaseRetriever``s rather than LangChain's PGVector store: Flyway owns the
schema, and hybrid search needs full control of the SQL. All three return the same
Documents with the same metadata, so the chain and the API never know which one ran.

Why hybrid: embeddings capture meaning ("leaves out" ~ "not present") but blur exact
tokens (form numbers, field names, amounts); full-text search is the opposite. Running
both and fusing their rankings gets the strengths of each.
"""

from collections.abc import Hashable, Sequence
from typing import Literal
from uuid import UUID

import numpy as np
from docmind_common import as_query
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

KeywordMatch = Literal["any", "all"]

_COLUMNS = """
    c.id AS chunk_id, c.document_id, d.filename, c.chunk_index, c.content,
    c.page_from, c.page_to,
    c.embedding <=> %(query)s AS distance
"""
_SCOPE = "(%(document_ids)s::uuid[] IS NULL OR c.document_id = ANY(%(document_ids)s))"

# `<=>` is pgvector's cosine DISTANCE operator: 0 = same direction, 2 = opposite. Ordering by
# the raw operator expression (not by an alias) is what lets Postgres use an HNSW index on
# `embedding` once we add one in Week 3; until then this is an exact scan of every chunk.
_VECTOR_SQL = f"""
    SELECT {_COLUMNS}
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE {_SCOPE}
    ORDER BY c.embedding <=> %(query)s
    LIMIT %(limit)s
"""

# websearch_to_tsquery parses free text the way a search box does (stopwords dropped, words
# stemmed, "quoted phrases" and -exclusions honoured) and never raises on odd input. It
# ANDs the words, which suits a search box but not a question: "What is the standard
# mileage rate for business use of a car in 2025?" would require all seven stems in one
# chunk. "any" turns the ANDs into ORs and lets ts_rank_cd reward chunks that match more of
# them, and closer together. Which works better is measured in docs/experiments.md.
_TSQUERY = {
    "all": "websearch_to_tsquery('english', %(text)s)",
    "any": "replace(websearch_to_tsquery('english', %(text)s)::text, ' & ', ' | ')::tsquery",
}

# ts_rank_cd = "cover density" ranking: scores matches higher when the matched words occur
# close together. The id tie-break keeps the order deterministic for equal scores.
_KEYWORD_SQL = f"""
    SELECT {_COLUMNS}
    FROM chunks c
    JOIN documents d ON d.id = c.document_id,
         (SELECT {{tsquery}} AS q) tq
    WHERE c.content_tsv @@ tq.q AND {_SCOPE}
    ORDER BY ts_rank_cd(c.content_tsv, tq.q) DESC, c.id
    LIMIT %(limit)s
"""


class _PgSearch(BaseRetriever):
    """Fields and plumbing shared by the retrievers below."""

    pool: ConnectionPool
    embeddings: Embeddings
    k: int = 5
    # Optional scope: search only these documents ("ask about this PDF").
    document_ids: Sequence[UUID] | None = None

    def _params(self, query: str, limit: int) -> dict:
        # The question gets the QUERY prefix (chunks were stored with the DOCUMENT prefix).
        vector = np.asarray(self.embeddings.embed_query(as_query(query)), dtype=np.float32)
        return {
            "query": vector,
            "text": query,
            "limit": limit,
            "document_ids": list(self.document_ids) if self.document_ids else None,
        }


class PgRetriever(_PgSearch):
    """Vector search: the ``k`` chunks whose embeddings are closest to the question's.

    Being a ``BaseRetriever`` makes it a LangChain Runnable: it plugs into LCEL chains and
    tracing like any built-in retriever, while the retrieval logic stays ours.
    """

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        with self.pool.connection() as conn:
            rows = _fetch(conn, _VECTOR_SQL, self._params(query, self.k))
        return [_to_document(row) for row in rows]


class KeywordPgRetriever(_PgSearch):
    """Full-text search only. Not used for answering; it lets the eval show what keyword
    search finds on its own, which explains what it adds to the hybrid."""

    keyword_match: KeywordMatch = "any"

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        sql = _KEYWORD_SQL.format(tsquery=_TSQUERY[self.keyword_match])
        with self.pool.connection() as conn:
            rows = _fetch(conn, sql, self._params(query, self.k))
        return [_to_document(row) for row in rows]


class HybridPgRetriever(_PgSearch):
    """Vector + keyword search, merged with Reciprocal Rank Fusion.

    Each search returns its top ``candidates``; RRF combines the two RANKINGS (not their
    scores: a cosine distance and a ts_rank_cd value are on unrelated scales and can't be
    added), and the best ``k`` are returned.
    """

    candidates: int = 20
    rrf_k: int = 60
    keyword_match: KeywordMatch = "any"

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        params = self._params(query, max(self.candidates, self.k))
        keyword_sql = _KEYWORD_SQL.format(tsquery=_TSQUERY[self.keyword_match])
        with self.pool.connection() as conn:
            vector_rows = _fetch(conn, _VECTOR_SQL, params)
            keyword_rows = _fetch(conn, keyword_sql, params)

        rows = {row["chunk_id"]: row for row in vector_rows + keyword_rows}
        vector_ids = [row["chunk_id"] for row in vector_rows]
        keyword_ids = [row["chunk_id"] for row in keyword_rows]
        fused = reciprocal_rank_fusion([vector_ids, keyword_ids], k=self.rrf_k)

        docs = []
        for chunk_id, rrf_score in fused[: self.k]:
            doc = _to_document(rows[chunk_id])
            doc.metadata |= {
                "rrf_score": rrf_score,
                "vector_rank": _rank_of(chunk_id, vector_ids),
                "keyword_rank": _rank_of(chunk_id, keyword_ids),
            }
            docs.append(doc)
        return docs


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[Hashable]], k: int = 60
) -> list[tuple[Hashable, float]]:
    """Merges ranked lists: each item scores ``sum(1 / (k + rank))`` over the lists it is in.

    Why it works: it needs only positions, so lists from incomparable scorers can be merged;
    an item near the top of BOTH lists beats one that tops only one. ``k`` (60 in the
    original paper, Cormack et al. 2009) damps the gap between ranks 1 and 2, so a single
    list's top hit can't dominate. Ties keep first-seen order, for deterministic output.
    """
    scores: dict[Hashable, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


def _fetch(conn: Connection, sql: str, params: dict) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, params).fetchall()


def _rank_of(item: Hashable, ranking: list) -> int | None:
    return ranking.index(item) + 1 if item in ranking else None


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
            # Cosine similarity (1 - distance) for every retriever, so the API's `score`
            # keeps one meaning; hybrid adds its own rrf_score and per-list ranks.
            "score": 1.0 - float(row["distance"]),
        },
    )

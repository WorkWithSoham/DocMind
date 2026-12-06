"""PgRetriever against real Postgres + pgvector, with deterministic fake embeddings."""

from docmind_common import get_embeddings

from rag_service.retriever import PgRetriever


def retriever(pool, settings, **kwargs) -> PgRetriever:
    return PgRetriever(pool=pool, embeddings=get_embeddings(settings), **kwargs)


def test_closest_chunk_comes_first_with_its_citation_metadata(pool, db_settings, seed):
    doc_id = seed(["alpha", "beta", "gamma"], near={1: "which one is beta?"}, filename="g.pdf")

    docs = retriever(pool, db_settings, k=3).invoke("which one is beta?")

    top = docs[0]
    assert top.page_content == "beta"
    assert top.metadata["document_id"] == doc_id
    assert top.metadata["filename"] == "g.pdf"
    assert (top.metadata["chunk_index"], top.metadata["page_from"]) == (1, 2)
    assert abs(top.metadata["score"] - 1.0) < 1e-5  # identical vector: cosine similarity 1


def test_results_are_ordered_by_decreasing_similarity(pool, db_settings, seed):
    seed([f"chunk {i}" for i in range(8)])

    scores = [d.metadata["score"] for d in retriever(pool, db_settings, k=8).invoke("anything")]

    assert scores == sorted(scores, reverse=True)


def test_returns_at_most_k_chunks(pool, db_settings, seed):
    seed([f"chunk {i}" for i in range(10)])

    assert len(retriever(pool, db_settings, k=4).invoke("q")) == 4


def test_document_filter_limits_search_to_those_documents(pool, db_settings, seed):
    seed(["other doc chunk"], near={0: "q"})  # would win if unfiltered
    wanted = seed(["wanted chunk"])

    docs = retriever(pool, db_settings, k=5, document_ids=[wanted]).invoke("q")

    assert [d.page_content for d in docs] == ["wanted chunk"]


def test_empty_index_returns_nothing(pool, db_settings):
    assert retriever(pool, db_settings, k=5).invoke("q") == []

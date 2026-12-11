"""Retrievers against real Postgres + pgvector (V5 full-text column included), with
deterministic fake embeddings."""

import pytest
from docmind_common import get_embeddings

from rag_service.retriever import (
    HybridPgRetriever,
    KeywordPgRetriever,
    PgRetriever,
    reciprocal_rank_fusion,
)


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


# --- Keyword and hybrid -------------------------------------------------------------------


def keyword(pool, settings, **kwargs) -> KeywordPgRetriever:
    return KeywordPgRetriever(pool=pool, embeddings=get_embeddings(settings), **kwargs)


def hybrid(pool, settings, **kwargs) -> HybridPgRetriever:
    return HybridPgRetriever(pool=pool, embeddings=get_embeddings(settings), **kwargs)


def test_keyword_search_finds_exact_terms_the_vectors_miss(pool, db_settings, seed):
    question = "Who may file Form 2106?"
    # The fake embedding puts an unrelated chunk right on top of the question.
    seed(
        ["Reservists and performing artists file Form 2106.", "cats and dogs", "weather"],
        near={1: question},
    )

    assert retriever(pool, db_settings, k=1).invoke(question)[0].page_content == "cats and dogs"
    top = keyword(pool, db_settings, k=1).invoke(question)[0]
    assert top.page_content.startswith("Reservists")


def test_keyword_any_matches_partial_overlap_all_needs_every_term(pool, db_settings, seed):
    seed(["Reservists file Form 2106."])
    # Not "reservists OR painters": websearch_to_tsquery reads a bare "or" as the OR operator.
    question = "Do reservists and painters file Form 2106?"  # nothing mentions painters

    assert len(keyword(pool, db_settings, keyword_match="any").invoke(question)) == 1
    assert keyword(pool, db_settings, keyword_match="all").invoke(question) == []


def test_keyword_ranks_chunks_matching_more_terms_higher(pool, db_settings, seed):
    seed(["mileage rate for cars", "the rate", "standard mileage rate for business cars"])

    docs = keyword(pool, db_settings, k=3).invoke("standard mileage rate for business")

    assert docs[0].page_content == "standard mileage rate for business cars"


def test_keyword_search_respects_the_document_scope(pool, db_settings, seed):
    seed(["Form 2106 elsewhere"])
    wanted = seed(["Form 2106 here"])

    docs = keyword(pool, db_settings, document_ids=[wanted]).invoke("Form 2106")

    assert [d.page_content for d in docs] == ["Form 2106 here"]


def test_question_of_only_stopwords_matches_nothing(pool, db_settings, seed):
    seed(["some content"])

    assert keyword(pool, db_settings).invoke("what is the") == []


def test_hybrid_puts_chunks_found_by_both_searches_first(pool, db_settings, seed):
    question = "standard mileage rate"
    seed(
        [
            "standard mileage rate is 70 cents",  # keyword hit AND vector-closest
            "a chunk about weather",  # vector-close only
            "mileage logs and rate tables",  # keyword hit only
        ],
        near={0: question, 1: question + "?"},
    )

    docs = hybrid(pool, db_settings, k=3, candidates=3).invoke(question)

    assert docs[0].page_content.startswith("standard mileage rate")
    meta = docs[0].metadata
    assert meta["vector_rank"] == 1 and meta["keyword_rank"] == 1
    assert meta["rrf_score"] == pytest.approx(2 / 61)
    assert 0 <= meta["score"] <= 1.0 + 1e-6  # cosine similarity, as for vector search


def test_hybrid_returns_at_most_k(pool, db_settings, seed):
    seed([f"rate chunk {i}" for i in range(10)])

    assert len(hybrid(pool, db_settings, k=4, candidates=10).invoke("rate")) == 4


def test_rrf_sums_reciprocal_ranks_across_lists():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "a"]], k=60)

    assert [item for item, _ in fused] == ["a", "c", "b"]
    assert dict(fused)["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert dict(fused)["b"] == pytest.approx(1 / 62)


def test_rrf_keeps_first_seen_order_for_ties():
    assert [i for i, _ in reciprocal_rank_fusion([["x"], ["y"]])] == ["x", "y"]


def test_rrf_of_nothing_is_empty():
    assert reciprocal_rank_fusion([[], []]) == []

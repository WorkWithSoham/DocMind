from langchain_core.documents import Document

from rag_service.rerank import RerankingRetriever
from tests.test_api import FixedRetriever


class LengthScorer:
    """Stand-in cross-encoder: longer passages are 'more relevant'."""

    def __init__(self):
        self.calls = []

    def score(self, query, passages):
        self.calls.append((query, list(passages)))
        return [float(len(p)) for p in passages]


def docs(*texts):
    return [Document(page_content=t, metadata={"chunk_id": t}) for t in texts]


def test_candidates_are_reordered_by_score_and_cut_to_k():
    scorer = LengthScorer()
    retriever = RerankingRetriever(
        base=FixedRetriever(docs=docs("a", "ccc", "bb", "dddd")), scorer=scorer, k=2
    )

    result = retriever.invoke("q")

    assert [d.page_content for d in result] == ["dddd", "ccc"]
    assert scorer.calls == [("q", ["a", "ccc", "bb", "dddd"])]  # every candidate scored once


def test_metadata_records_score_and_original_position():
    retriever = RerankingRetriever(
        base=FixedRetriever(docs=docs("a", "ccc")), scorer=LengthScorer(), k=2
    )

    top = retriever.invoke("q")[0]

    assert top.metadata["rerank_score"] == 3.0
    assert top.metadata["retrieval_rank"] == 2  # promoted from second place


def test_nothing_retrieved_means_no_scoring():
    scorer = LengthScorer()

    assert RerankingRetriever(base=FixedRetriever(docs=[]), scorer=scorer).invoke("q") == []
    assert scorer.calls == []

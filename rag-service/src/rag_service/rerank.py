"""Reranking: retrieve generously, then let a cross-encoder pick the best few.

Retrieval (bi-encoder vectors, full-text) scores question and passage SEPARATELY: each is
turned into a vector or a token set on its own, and only then compared. That is what makes
it fast enough to search every chunk, and also why it misses nuance. A cross-encoder reads
the question and one passage TOGETHER and outputs a relevance score, which is far more
accurate but costs one model run per (question, passage) pair, so it can only afford a
shortlist: retrieve ``candidates`` cheaply, rerank them, keep ``k``.

Model: ms-marco-MiniLM-L-6-v2 (trained on Bing question/passage relevance), run on CPU
through ONNX Runtime via fastembed: the same weights as the sentence-transformers version
without PyTorch, which keeps the image hundreds of MB smaller.
"""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

DEFAULT_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"


@runtime_checkable  # lets pydantic check the field with isinstance (has a .score method)
class PassageScorer(Protocol):
    """Anything that scores passages against a question (higher = more relevant)."""

    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class CrossEncoderScorer:
    """fastembed cross-encoder. Loading takes seconds, so build one per process."""

    def __init__(self, model: str = DEFAULT_MODEL, cache_dir: str | None = None) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder  # heavy import: lazy

        self._model = TextCrossEncoder(model, cache_dir=cache_dir)

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, list(passages))]


class RerankingRetriever(BaseRetriever):
    """Wraps any retriever: takes its candidates, reorders them by cross-encoder score and
    returns the top ``k``. Being a BaseRetriever itself, it drops into the chain unchanged.

    ``base`` must be configured to return the candidate count (e.g. ``k=20``); this class
    doesn't reach into it.
    """

    base: BaseRetriever
    scorer: PassageScorer
    k: int = 5

    model_config = {"arbitrary_types_allowed": True}

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        candidates = self.base.invoke(query, config={"callbacks": run_manager.get_child()})
        if not candidates:
            return []
        scores = self.scorer.score(query, [d.page_content for d in candidates])
        ranked = sorted(
            zip(candidates, scores, strict=True), key=lambda pair: pair[1], reverse=True
        )
        position = {id(doc): rank for rank, doc in enumerate(candidates, start=1)}
        docs = []
        for doc, score in ranked[: self.k]:
            # Keep the original position: "reranker promoted #14 to #1" is the evidence.
            doc.metadata |= {"rerank_score": score, "retrieval_rank": position[id(doc)]}
            docs.append(doc)
        return docs

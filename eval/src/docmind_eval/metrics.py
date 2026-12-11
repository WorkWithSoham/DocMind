"""Retrieval metrics. tests/test_metrics.py is the spec.

The vocabulary:

- A retrieved chunk is RELEVANT to a gold item when it comes from the gold document and its
  page range ``[page_from, page_to]`` includes at least one gold page.
- A question's RANK is the 1-based position of its first relevant chunk (None: no hit).
- recall@k: the fraction of answerable questions whose rank is <= k. "Did the right
  evidence make it into the k passages the LLM sees?" If not, no prompt can save the answer.
- MRR (mean reciprocal rank): the average of 1/rank (0 when there is no hit). Rewards
  putting the evidence first, not just somewhere in the top k.

Unanswerable questions have no evidence to find, so they are left out of both metrics
(they are measured later, by whether the answer says "I don't know").

Note: in RAG evals "recall@k" usually means this per-question hit rate, which is what we
use. Classic IR recall (the share of ALL relevant items retrieved) would need every
relevant chunk labelled, and our labels are pages, not chunks.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from docmind_eval.golden import GoldItem


@dataclass(frozen=True)
class RetrievedChunk:
    """What the metric needs to know about one retrieved chunk, in rank order."""

    doc: str | None  # corpus slug; None for a chunk from a document outside the corpus
    page_from: int
    page_to: int


@dataclass(frozen=True)
class QuestionResult:
    """One golden question and what the retriever returned for it, best first."""

    gold: GoldItem
    retrieved: Sequence[RetrievedChunk]


def is_relevant(chunk: RetrievedChunk, gold: GoldItem) -> bool:
    """True if the chunk is from the gold document and covers at least one gold page."""
    if not gold.answerable or chunk.doc != gold.doc:
        return False
    # Inclusive range check: a chunk cut from pages 3-5 holds text from page 4 as well.
    return any(chunk.page_from <= page <= chunk.page_to for page in gold.pages)


def first_relevant_rank(retrieved: Sequence[RetrievedChunk], gold: GoldItem) -> int | None:
    """1-based rank of the first relevant chunk, or None if no chunk is relevant."""
    for rank, chunk in enumerate(retrieved, start=1):
        if is_relevant(chunk, gold):
            return rank
    return None


def recall_at_k(results: Sequence[QuestionResult], k: int) -> float:
    """Fraction of answerable questions with a relevant chunk in the top k.

    Raises:
        ValueError: if k < 1, or there are no answerable questions (the metric is undefined;
            returning 0 or 1 would hide that).
    """
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}")
    ranks = _answerable_ranks(results)
    return sum(1 for rank in ranks if rank is not None and rank <= k) / len(ranks)


def mrr(results: Sequence[QuestionResult]) -> float:
    """Mean of 1/rank over answerable questions (0 for a question with no hit).

    Raises:
        ValueError: if there are no answerable questions.
    """
    ranks = _answerable_ranks(results)
    return sum(1 / rank for rank in ranks if rank is not None) / len(ranks)


def _answerable_ranks(results: Sequence[QuestionResult]) -> list[int | None]:
    """Ranks of the answerable questions: the shared core of both metrics. Unanswerable
    questions are dropped BEFORE averaging, so they can neither inflate nor deflate a score."""
    ranks = [first_relevant_rank(r.retrieved, r.gold) for r in results if r.gold.answerable]
    if not ranks:
        raise ValueError("no answerable questions: the metric is undefined")
    return ranks

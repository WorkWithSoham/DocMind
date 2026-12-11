"""The spec for metrics.py. ✍️ Implement the four functions until these pass:

uv run pytest tests/test_metrics.py
"""

import pytest

from docmind_eval.golden import GoldItem
from docmind_eval.metrics import (
    QuestionResult,
    RetrievedChunk,
    first_relevant_rank,
    is_relevant,
    mrr,
    recall_at_k,
)


def gold(doc: str = "irs", pages: list[int] | None = None, **kw) -> GoldItem:
    return GoldItem(
        id=kw.pop("id", "q"),
        question="What is the rate?",
        doc=doc,
        pages=pages or [5],
        answer="It is 67 cents.",
        **kw,
    )


UNANSWERABLE = GoldItem(id="u", question="Who won the 1998 World Cup?", answerable=False)


def chunk(doc: str | None = "irs", pages: tuple[int, int] = (5, 5)) -> RetrievedChunk:
    return RetrievedChunk(doc=doc, page_from=pages[0], page_to=pages[1])


MISS = chunk("other")


# --- is_relevant ----------------------------------------------------------------------


def test_chunk_on_a_gold_page_is_relevant():
    assert is_relevant(chunk(pages=(5, 5)), gold(pages=[5]))


@pytest.mark.parametrize("gold_page", [3, 4, 5])
def test_chunk_spanning_pages_covers_every_page_in_its_range(gold_page):
    # A chunk from pages 3-5 contains text from page 4 too, not just its endpoints.
    assert is_relevant(chunk(pages=(3, 5)), gold(pages=[gold_page]))


@pytest.mark.parametrize("gold_page", [2, 6])
def test_pages_just_outside_the_range_are_not_covered(gold_page):
    assert not is_relevant(chunk(pages=(3, 5)), gold(pages=[gold_page]))


def test_any_one_of_several_gold_pages_is_enough():
    assert is_relevant(chunk(pages=(9, 9)), gold(pages=[2, 9, 14]))


def test_right_page_of_the_wrong_document_is_not_relevant():
    assert not is_relevant(chunk(doc="nist", pages=(5, 5)), gold(doc="irs", pages=[5]))


def test_chunk_outside_the_corpus_is_never_relevant():
    assert not is_relevant(chunk(doc=None), gold())


def test_nothing_is_relevant_to_an_unanswerable_question():
    assert not is_relevant(chunk(), UNANSWERABLE)


# --- first_relevant_rank --------------------------------------------------------------


def test_rank_is_one_based_position_of_the_first_hit():
    assert first_relevant_rank([MISS, MISS, chunk(), chunk()], gold()) == 3


def test_hit_in_first_place_is_rank_one():
    assert first_relevant_rank([chunk(), MISS], gold()) == 1


def test_no_hit_gives_none():
    assert first_relevant_rank([MISS, MISS], gold()) is None
    assert first_relevant_rank([], gold()) is None


# --- recall_at_k ----------------------------------------------------------------------


@pytest.fixture
def results() -> list[QuestionResult]:
    # Ranks: 1, 3, none, 5  (plus one unanswerable that must be ignored)
    return [
        QuestionResult(gold(id="a"), [chunk(), MISS]),
        QuestionResult(gold(id="b"), [MISS, MISS, chunk()]),
        QuestionResult(gold(id="c"), [MISS, MISS, MISS]),
        QuestionResult(gold(id="d"), [MISS, MISS, MISS, MISS, chunk()]),
        QuestionResult(UNANSWERABLE, [chunk(), chunk()]),
    ]


@pytest.mark.parametrize(("k", "expected"), [(1, 1 / 4), (3, 2 / 4), (4, 2 / 4), (5, 3 / 4)])
def test_recall_counts_questions_with_a_hit_within_k(results, k, expected):
    assert recall_at_k(results, k) == pytest.approx(expected)


def test_recall_never_decreases_as_k_grows(results):
    values = [recall_at_k(results, k) for k in range(1, 8)]
    assert values == sorted(values)


def test_unanswerable_questions_are_left_out_of_the_denominator():
    only_hit = [QuestionResult(gold(), [chunk()]), QuestionResult(UNANSWERABLE, [MISS])]
    assert recall_at_k(only_hit, 1) == 1.0


def test_recall_needs_answerable_questions():
    with pytest.raises(ValueError):
        recall_at_k([QuestionResult(UNANSWERABLE, [chunk()])], 3)


@pytest.mark.parametrize("k", [0, -1])
def test_recall_needs_positive_k(results, k):
    with pytest.raises(ValueError):
        recall_at_k(results, k)


# --- mrr ------------------------------------------------------------------------------


def test_mrr_averages_reciprocal_ranks_with_zero_for_misses(results):
    assert mrr(results) == pytest.approx((1 + 1 / 3 + 0 + 1 / 5) / 4)


def test_mrr_needs_answerable_questions():
    with pytest.raises(ValueError):
        mrr([QuestionResult(UNANSWERABLE, [chunk()])])

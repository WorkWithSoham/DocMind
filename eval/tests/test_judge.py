import math

import pytest
from langchain_core.documents import Document
from langchain_core.language_models import FakeListChatModel

from docmind_eval.golden import GoldItem
from docmind_eval.judge import (
    JudgedAnswer,
    answer_and_judge,
    answer_scores,
    is_abstention,
    parse_verdict,
)

ITEM = GoldItem(id="q", question="What is the rate?", doc="irs", pages=[1], answer="70 cents.")
UNANSWERABLE = GoldItem(id="u", question="What is the medical rate?", answerable=False)
DOCS = [
    Document(
        "The rate is 70 cents per mile.",
        metadata={"filename": "a.pdf", "page_from": 1, "page_to": 1},
    )
]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("All claims supported.\nVERDICT: yes", "yes"),
        ("verdict: Partial", "partial"),
        ("VERDICT: **no**", "no"),
        ("Format is VERDICT: yes|no...\nActually unsupported.\nVERDICT: no", "no"),
        ("I think it's fine.", None),
    ],
)
def test_parse_verdict_takes_the_last_verdict_line(text, expected):
    assert parse_verdict(text) == expected


@pytest.mark.parametrize(
    "answer",
    [
        "I don't know.",
        "The passages do not mention a medical mileage rate.",
        "This information is not provided in the context.",
        "I cannot find that in the passages.",
    ],
)
def test_declining_answers_are_abstentions(answer):
    assert is_abstention(answer)


def test_a_real_answer_is_not_an_abstention():
    assert not is_abstention("The rate is 70 cents per mile [1].")


def test_answered_question_gets_both_verdicts():
    answerer = FakeListChatModel(responses=["The rate is 70 cents [1]."])
    judge = FakeListChatModel(responses=["Supported.\nVERDICT: yes", "Matches.\nVERDICT: partial"])

    judged = answer_and_judge(ITEM, DOCS, answerer, judge)

    assert (judged.faithfulness, judged.correctness, judged.abstained) == ("yes", "partial", False)
    assert set(judged.judge_notes) == {"faithfulness", "correctness"}


def test_declining_an_answerable_question_is_incorrect_without_asking_the_judge():
    judged = answer_and_judge(
        ITEM, DOCS, FakeListChatModel(responses=["I don't know."]), judge=None
    )

    assert judged.abstained and judged.correctness == "no" and judged.faithfulness is None


def test_unanswerable_question_is_only_checked_for_abstention():
    judged = answer_and_judge(
        UNANSWERABLE, DOCS, FakeListChatModel(responses=["I don't know."]), judge=None
    )

    assert judged.abstained and judged.correctness is None


def judged(id_, answerable=True, abstained=False, faith=None, correct=None) -> JudgedAnswer:
    return JudgedAnswer(id_, answerable, "a", abstained, faith, correct, {})


def test_scores_aggregate_each_metric_over_its_own_population():
    scores = answer_scores(
        [
            judged("a", faith="yes", correct="yes"),
            judged("b", faith="partial", correct="no"),
            judged("c", abstained=True, correct="no"),  # wrongly declined
            judged("d", faith=None, correct="yes"),  # unparsable faithfulness verdict
            judged("u1", answerable=False, abstained=True),
            judged("u2", answerable=False, abstained=False),
        ]
    )

    assert scores["faithfulness"] == pytest.approx((1 + 0.5) / 2)  # answered + parsed only
    assert scores["correctness"] == pytest.approx((1 + 0 + 0 + 1) / 4)
    assert scores["false_abstention_rate"] == pytest.approx(1 / 4)
    assert scores["abstention_rate"] == pytest.approx(1 / 2)
    assert scores["unparsed"] == 1


def test_scores_without_unanswerables_omit_abstention_rate():
    scores = answer_scores([judged("a", faith="yes", correct="yes")])

    assert "abstention_rate" not in scores
    assert not math.isnan(scores["faithfulness"])

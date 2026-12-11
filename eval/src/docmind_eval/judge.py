"""Answer quality: generate answers with the real chain, then grade them with an LLM judge.

Two separate questions, asked in separate calls so one judgment can't colour the other:

- FAITHFULNESS: is every claim in the answer supported by the retrieved passages?
  Catches hallucination. Says nothing about whether the answer is right: an answer can be
  faithful to the wrong passages.
- CORRECTNESS: does the answer convey the reference answer's key facts? Catches retrieval
  misses and misreadings. The two together tell you which stage to fix.

Plus ABSTENTION: on unanswerable questions the right answer is "I don't know".

Caveats, recorded with every run: the judge is the same small local model that wrote the
answers (it may be lenient with its own style), and judge scores are noisy, so we run
twice and report both.
"""

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal

from langchain_core.documents import Document
from langchain_core.language_models import BaseChatModel
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from rag_service.prompts import build_answer_chain, format_context

from docmind_eval.golden import GoldItem

Verdict = Literal["yes", "partial", "no"]
VERDICT_SCORE: dict[str, float] = {"yes": 1.0, "partial": 0.5, "no": 0.0}

_FORMAT = """Think briefly, then end with ONE final line, exactly one of:
VERDICT: yes
VERDICT: partial
VERDICT: no"""

FAITHFULNESS_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a strict grader. Decide whether an ANSWER is supported by the CONTEXT. "
            "Use only the CONTEXT, never your own knowledge. Ignore citation markers like [1].\n"
            "- yes: every factual claim in the answer is stated in or directly implied by "
            "the context.\n"
            "- partial: the main claim is supported but some detail is not.\n"
            "- no: the main claim is not supported by the context.\n\n" + _FORMAT,
        ),
        ("human", "CONTEXT:\n{context}\n\nANSWER:\n{answer}"),
    ]
)

CORRECTNESS_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a strict grader. Compare an ANSWER to the REFERENCE answer for a "
            "QUESTION. Wording may differ; judge the facts.\n"
            "- yes: the answer conveys the reference's key facts and contradicts none.\n"
            "- partial: some key facts are present, others missing; nothing contradicted.\n"
            "- no: the key facts are missing or contradicted, or the answer declines.\n\n"
            + _FORMAT,
        ),
        ("human", "QUESTION:\n{question}\n\nREFERENCE:\n{reference}\n\nANSWER:\n{answer}"),
    ]
)

_VERDICT = re.compile(r"VERDICT:\s*\**\s*(yes|partial|no)\b", re.IGNORECASE)

# Phrases a grounded model uses to decline. A heuristic: every judged answer is stored in
# the results file, so misclassifications can be spotted by reading them.
_ABSTAIN = re.compile(
    r"\b(?:i\s+)?(?:don't|do not|cannot|can't)\s+(?:know|find|answer|determine)"
    r"|\b(?:does not|doesn't|do not|don't)\s+(?:contain|mention|provide|include|say|specify)"
    r"|\bnot\s+(?:mentioned|provided|specified|stated|included)\b"
    r"|\bno\s+(?:information|mention)\b",
    re.IGNORECASE,
)


def parse_verdict(text: str) -> Verdict | None:
    """The LAST verdict line wins (a model may quote the format while thinking). None when
    the judge didn't follow the format: reported, never silently scored as a pass or fail."""
    matches = _VERDICT.findall(text)
    return matches[-1].lower() if matches else None  # type: ignore[return-value]


def is_abstention(answer: str) -> bool:
    """Does the answer decline ("I don't know", "the passages do not mention ...")?"""
    return bool(_ABSTAIN.search(answer))


@dataclass(frozen=True)
class JudgedAnswer:
    """One question's answer and grades. Verdicts are None when not applicable (abstained
    or unanswerable) or when the judge's output couldn't be parsed."""

    id: str
    answerable: bool
    answer: str
    abstained: bool
    faithfulness: Verdict | None
    correctness: Verdict | None
    judge_notes: dict[str, str]

    def to_dict(self) -> dict:
        return asdict(self)


def answer_and_judge(
    item: GoldItem, docs: Sequence[Document], answerer: BaseChatModel, judge: BaseChatModel
) -> JudgedAnswer:
    """Answers with the production chain (same prompt, same context format), then grades."""
    answer = build_answer_chain(answerer).invoke(
        {"context": format_context(list(docs)), "question": item.question}
    )
    abstained = is_abstention(answer)
    notes: dict[str, str] = {}
    faithfulness = correctness = None
    if item.answerable and not abstained:
        grade = FAITHFULNESS_PROMPT | judge | StrOutputParser()
        notes["faithfulness"] = grade.invoke(
            {"context": format_context(list(docs)), "answer": answer}
        )
        faithfulness = parse_verdict(notes["faithfulness"])
        grade = CORRECTNESS_PROMPT | judge | StrOutputParser()
        notes["correctness"] = grade.invoke(
            {"question": item.question, "reference": item.answer, "answer": answer}
        )
        correctness = parse_verdict(notes["correctness"])
    elif item.answerable:
        correctness = "no"  # declining an answerable question is simply wrong
    return JudgedAnswer(
        id=item.id,
        answerable=item.answerable,
        answer=answer,
        abstained=abstained,
        faithfulness=faithfulness,
        correctness=correctness,
        judge_notes=notes,
    )


def answer_scores(judged: Sequence[JudgedAnswer]) -> dict[str, float | int]:
    """Aggregates per-question grades.

    - faithfulness: mean over answerable questions the model actually answered.
    - correctness: mean over all answerable questions (declining counts as 0).
    - abstention_rate: share of UNanswerable questions correctly declined.
    - false_abstention_rate: share of answerable questions wrongly declined.
    - unparsed: judge outputs that didn't follow the format (excluded from the means).
    """
    answerable = [j for j in judged if j.answerable]
    unanswerable = [j for j in judged if not j.answerable]
    answered = [j for j in answerable if not j.abstained]

    def mean(verdicts: list[Verdict | None]) -> float:
        scored = [VERDICT_SCORE[v] for v in verdicts if v is not None]
        return round(sum(scored) / len(scored), 4) if scored else float("nan")

    scores: dict[str, float | int] = {
        "faithfulness": mean([j.faithfulness for j in answered]),
        "correctness": mean([j.correctness for j in answerable]),
        "false_abstention_rate": _share(len(answerable) - len(answered), len(answerable)),
        "unparsed": sum(j.faithfulness is None for j in answered)
        + sum(j.correctness is None for j in answered),
    }
    if unanswerable:
        scores["abstention_rate"] = _share(
            sum(j.abstained for j in unanswerable), len(unanswerable)
        )
    return scores


def _share(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else float("nan")

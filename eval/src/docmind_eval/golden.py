"""The golden set: hand-labelled questions with the pages that answer them.

One JSON object per line in eval/golden.jsonl (see eval/README.md for how to write good
rows). Validated here so a typo fails before a run, not halfway through one.

    uv run python -m docmind_eval.golden check
"""

import json
from collections import Counter
from pathlib import Path
from typing import Self

from pydantic import BaseModel, Field, ValidationError, model_validator

from docmind_eval.corpus import EVAL_DIR, load_corpus

GOLDEN_FILE = EVAL_DIR / "golden.jsonl"


class GoldItem(BaseModel):
    """One labelled question.

    Gold evidence is PAGES, not chunk ids, on purpose: chunk boundaries move every time the
    chunk size changes (a Week 2 experiment), while the page holding an answer never does.
    Labels tied to chunks would have to be redone for every experiment.
    """

    model_config = {"extra": "forbid", "frozen": True}

    id: str = Field(pattern=r"^[a-z0-9-]+$", description="Stable id, e.g. irs-03.")
    question: str = Field(min_length=5)
    answerable: bool = True
    doc: str | None = Field(default=None, description="Slug from corpus.json.")
    pages: list[int] = Field(default_factory=list, description="File page numbers (1-based).")
    answer: str = Field(default="", description="Reference answer, short.")
    tags: list[str] = Field(default_factory=list, description="e.g. exact-term, paraphrase.")

    @model_validator(mode="after")
    def _evidence_matches_answerability(self) -> Self:
        if self.answerable:
            if not (self.doc and self.pages and self.answer):
                raise ValueError("answerable items need doc, pages and answer")
            if any(p < 1 for p in self.pages):
                raise ValueError("pages are 1-based")
        elif self.doc or self.pages:
            raise ValueError("unanswerable items must not have doc or pages")
        return self


def load_golden(path: Path = GOLDEN_FILE) -> list[GoldItem]:
    """Parses and checks the file: valid rows, unique ids, docs that exist in the corpus."""
    known = {d.slug for d in load_corpus()}
    items: list[GoldItem] = []
    errors: list[str] = []
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = GoldItem.model_validate(json.loads(line))
        except (json.JSONDecodeError, ValidationError) as e:
            errors.append(f"line {number}: {e}")
            continue
        if item.doc and item.doc not in known:
            errors.append(f"line {number}: unknown doc {item.doc!r} (known: {sorted(known)})")
        items.append(item)
    duplicates = [i for i, n in Counter(item.id for item in items).items() if n > 1]
    if duplicates:
        errors.append(f"duplicate ids: {duplicates}")
    if errors:
        raise ValueError(f"{path.name} is invalid:\n" + "\n".join(errors))
    return items


def check(path: Path = GOLDEN_FILE) -> None:
    """Validates the file, checks every page exists in its PDF, and prints the set's makeup,
    so gaps (all questions on one doc, no unanswerables) are visible while writing it."""
    from docmind_eval.pages import page_texts  # needs the downloaded corpus

    items = load_golden(path)
    for item in items:
        if item.doc:
            count = len(page_texts(item.doc))
            bad = [p for p in item.pages if p > count]
            if bad:
                raise SystemExit(f"{item.id}: {item.doc} has {count} pages, not {bad}")
    answerable = [i for i in items if i.answerable]
    print(
        f"{len(items)} questions: {len(answerable)} answerable, "
        f"{len(items) - len(answerable)} unanswerable"
    )
    print("per doc:", dict(Counter(i.doc for i in answerable)))
    print("tags:   ", dict(Counter(t for i in items for t in i.tags)))


if __name__ == "__main__":
    check()

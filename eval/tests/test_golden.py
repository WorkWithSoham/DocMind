import json

import pytest
from pydantic import ValidationError

from docmind_eval.golden import GoldItem, load_golden


def row(**kw) -> dict:
    base = {
        "id": "rfc-01",
        "question": "What is the type member?",
        "doc": "rfc-9457",
        "pages": [5],
        "answer": "A URI reference.",
    }
    return base | kw


def test_answerable_item_needs_evidence_and_answer():
    with pytest.raises(ValidationError):
        GoldItem(**row(pages=[]))
    with pytest.raises(ValidationError):
        GoldItem(**row(answer=""))


def test_unanswerable_item_must_not_point_at_evidence():
    GoldItem(id="u-01", question="Who won in 1998?", answerable=False)
    with pytest.raises(ValidationError):
        GoldItem(id="u-01", question="Who won in 1998?", answerable=False, doc="rfc-9457")


def test_typoed_field_is_rejected():
    with pytest.raises(ValidationError):
        GoldItem(**row(page=[5]))


def test_load_reports_unknown_docs_and_duplicate_ids(tmp_path):
    path = tmp_path / "golden.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in [row(), row(), row(id="x", doc="nope")]))

    with pytest.raises(ValueError, match="unknown doc 'nope'") as err:
        load_golden(path)
    assert "duplicate ids: ['rfc-01']" in str(err.value)


def test_load_skips_blank_lines(tmp_path):
    path = tmp_path / "golden.jsonl"
    path.write_text(json.dumps(row()) + "\n\n")

    assert [i.id for i in load_golden(path)] == ["rfc-01"]

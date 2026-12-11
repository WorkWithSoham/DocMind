from docmind_eval.compare import table, tag_recall


def report(label, ranks):
    questions = [
        {"id": f"q{i}", "tags": tags, "gold": {"doc": "d", "pages": [1]}, "rank": rank}
        for i, (rank, tags) in enumerate(ranks)
    ]
    questions.append({"id": "u", "tags": ["unanswerable"], "gold": {"doc": None}, "rank": None})
    return {"label": label, "scores": {"mrr": 0.5}, "questions": questions}


def test_tag_recall_counts_hits_within_k_per_tag_and_skips_unanswerables():
    r = report("x", [(1, ["exact-term"]), (7, ["exact-term"]), (2, ["paraphrase"])])

    recall = tag_recall(r, k=5)

    assert recall["all"] == (2 / 3, 3)
    assert recall["exact-term"] == (0.5, 2)
    assert "unanswerable" not in recall


def test_table_has_a_column_per_run_and_a_row_per_tag():
    md = table([report("a", [(1, ["t"])]), report("b", [(None, ["t"])])], k=5)

    assert md.splitlines()[0] == "| metric | a | b |"
    assert "| recall@5 `t` (n=1) | 1.000 | 0.000 |" in md

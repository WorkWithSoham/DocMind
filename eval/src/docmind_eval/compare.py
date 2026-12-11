"""Side-by-side table of eval runs, overall and per question tag, as Markdown.

    uv run python -m docmind_eval.compare results/*-vector.json results/*-hybrid.json
    uv run python -m docmind_eval.compare --latest vector hybrid --k 5

Per-tag recall is where an experiment's story is: "hybrid +4 points" is a number,
"hybrid fixed exact-term questions and cost nothing on paraphrases" is an explanation.
Each run's file stores every question's rank, so tags are recomputed from it.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from docmind_eval.run import RESULTS_DIR


def latest(label: str) -> Path:
    """The most recent results file with this label (file names start with a timestamp)."""
    matches = sorted(RESULTS_DIR.glob(f"*-{label}.json"))
    if not matches:
        raise SystemExit(f"No results for label {label!r} in {RESULTS_DIR}")
    return matches[-1]


def tag_recall(report: dict, k: int) -> dict[str, tuple[float, int]]:
    """recall@k per tag over answerable questions: tag -> (recall, question count)."""
    hits: dict[str, list[bool]] = defaultdict(list)
    for q in report["questions"]:
        if q["gold"]["doc"] is None:
            continue
        hit = q["rank"] is not None and q["rank"] <= k
        for tag in ["all", *q["tags"]]:
            hits[tag].append(hit)
    return {tag: (sum(v) / len(v), len(v)) for tag, v in hits.items()}


def table(reports: list[dict], k: int) -> str:
    """Markdown: one column per run; scores first, then recall@k for every tag."""
    lines = [
        "| metric | " + " | ".join(r["label"] for r in reports) + " |",
        "|---|" + "---|" * len(reports),
    ]
    names = list(dict.fromkeys(name for r in reports for name in r["scores"]))
    for name in names:
        cells = [_fmt(r["scores"].get(name)) for r in reports]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    if any("latency_ms" in r for r in reports):
        cells = [_fmt(r.get("latency_ms", {}).get("mean")) for r in reports]
        lines.append("| retrieval ms (mean) | " + " | ".join(cells) + " |")
    per_run = [tag_recall(r, k) for r in reports]
    tags = sorted({t for tr in per_run for t in tr if t != "all"})
    for tag in tags:
        count = next(tr[tag][1] for tr in per_run if tag in tr)
        cells = [_fmt(tr[tag][0]) if tag in tr else "-" for tr in per_run]
        lines.append(f"| recall@{k} `{tag}` (n={count}) | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _fmt(value: float | int | None) -> str:
    if value is None:
        return "-"
    if isinstance(value, int):
        return str(value)
    return f"{value:.0f}" if value >= 10 else f"{value:.3f}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--latest", nargs="+", metavar="LABEL", default=[])
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    paths = [*args.files, *(latest(label) for label in args.latest)]
    if not paths:
        parser.error("give result files or --latest LABEL ...")
    print(table([json.loads(p.read_text()) for p in paths], args.k))


if __name__ == "__main__":
    main()

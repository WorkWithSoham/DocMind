"""Runs the golden set through a retriever and records recall@k and MRR.

    uv run python -m docmind_eval.run --label baseline              # retrieval only, seconds
    uv run python -m docmind_eval.run --label baseline --answers    # + answers and judge, minutes
    uv run python -m docmind_eval.run --label hybrid --retriever hybrid   # (Week 2.2)

Writes eval/results/<timestamp>-<label>.json with the config, the scores and every
question's retrieved pages, so a number in docs/experiments.md can always be traced back
to the exact run, and a regression can be debugged question by question.
"""

import argparse
import json
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from docmind_common import get_embeddings
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from rag_service.chat import get_chat_model
from rag_service.db import create_pool
from rag_service.rerank import CrossEncoderScorer, RerankingRetriever
from rag_service.retriever import HybridPgRetriever, KeywordPgRetriever, PgRetriever
from rag_service.settings import Settings, get_settings

from docmind_eval.corpus import EVAL_DIR, document_ids, load_corpus
from docmind_eval.golden import GOLDEN_FILE, GoldItem, load_golden
from docmind_eval.judge import JudgedAnswer, answer_and_judge, answer_scores
from docmind_eval.metrics import (
    QuestionResult,
    RetrievedChunk,
    first_relevant_rank,
    mrr,
    recall_at_k,
)

RESULTS_DIR = EVAL_DIR / "results"
LATENCIES_MS: list[float] = []  # per-question retrieval time of the current run
DEFAULT_KS = (1, 3, 5, 10)
# Answers are generated at temperature 0 with a fixed seed so that two runs differ only in
# what changed between them (and in whatever nondeterminism the server keeps anyway).
ANSWER_SEED = 42

# name -> factory(settings, pool, k, document_ids). New retrievers (hybrid, rerank) are
# added here and compared on the same golden set without touching anything else.
RetrieverFactory = Callable[[Settings, object, int, list[UUID]], BaseRetriever]


def _common(settings: Settings, pool: object, k: int, ids: list[UUID]) -> dict:
    return {"pool": pool, "embeddings": get_embeddings(settings), "k": k, "document_ids": ids}


def _hybrid(settings: Settings, pool: object, k: int, ids: list[UUID], match: str) -> BaseRetriever:
    return HybridPgRetriever(
        **_common(settings, pool, k, ids),
        candidates=settings.retrieval_candidates,
        keyword_match=match,
    )


def _reranked(base_factory: RetrieverFactory) -> RetrieverFactory:
    """Wraps a factory: the base fetches RERANK_CANDIDATES, the cross-encoder keeps k."""

    def factory(settings: Settings, pool: object, k: int, ids: list[UUID]) -> BaseRetriever:
        candidates = max(settings.rerank_candidates, k)
        scorer = CrossEncoderScorer(settings.reranker_model, settings.reranker_cache_dir)
        return RerankingRetriever(
            base=base_factory(settings, pool, candidates, ids), scorer=scorer, k=k
        )

    return factory


RETRIEVERS: dict[str, RetrieverFactory] = {
    "vector": lambda *a: PgRetriever(**_common(*a)),
    "keyword": lambda *a: KeywordPgRetriever(**_common(*a), keyword_match="any"),
    "keyword-all": lambda *a: KeywordPgRetriever(**_common(*a), keyword_match="all"),
    "hybrid": lambda *a: _hybrid(*a, match="any"),
    "hybrid-all": lambda *a: _hybrid(*a, match="all"),
}
RETRIEVERS |= {
    "vector+rerank": _reranked(RETRIEVERS["vector"]),
    "hybrid+rerank": _reranked(RETRIEVERS["hybrid"]),
}


def retrieve_all(
    retriever: BaseRetriever, golden: Sequence[GoldItem], slug_of: dict[UUID, str]
) -> tuple[list[QuestionResult], list[list[Document]]]:
    """Retrieves once per question at the largest k: recall@k for every smaller k is read
    from a prefix of the same ranked list, so one pass serves the whole table. The Documents
    are returned too, for answer generation."""
    results, all_docs = [], []
    retriever.invoke("warm-up")  # first call pays one-off costs (model load, connections)
    for item in golden:
        started = time.perf_counter()
        docs = retriever.invoke(item.question)
        LATENCIES_MS.append((time.perf_counter() - started) * 1000)
        retrieved = [
            RetrievedChunk(
                doc=slug_of.get(UUID(str(d.metadata["document_id"]))),
                page_from=d.metadata["page_from"],
                page_to=d.metadata["page_to"],
            )
            for d in docs
        ]
        results.append(QuestionResult(gold=item, retrieved=retrieved))
        all_docs.append(docs)
    return results, all_docs


def judge_all(
    settings: Settings, golden: Sequence[GoldItem], all_docs: Sequence[list[Document]], k: int
) -> list[JudgedAnswer]:
    """Answers every question from its top-k passages (what /ask would send the model),
    then grades the answers. The judge is the same factory's model, also at temperature 0."""
    frozen = settings.model_copy(update={"llm_temperature": 0.0, "llm_seed": ANSWER_SEED})
    model = get_chat_model(frozen)
    judged = []
    for number, (item, docs) in enumerate(zip(golden, all_docs, strict=True), start=1):
        print(f"  answering {number}/{len(golden)} {item.id}", file=sys.stderr)
        judged.append(answer_and_judge(item, docs[:k], answerer=model, judge=model))
    return judged


def chunk_stats(pool: object, ids: list[UUID]) -> dict[str, float]:
    """What the worker actually produced (chunk count, mean tokens), recorded with every
    run: the chunking experiments change this, and the results must say which it was."""
    with pool.connection() as conn:  # type: ignore[attr-defined]
        count, mean_tokens = conn.execute(
            "SELECT count(*), avg(token_count) FROM chunks WHERE document_id = ANY(%s)", (ids,)
        ).fetchone()
    return {"chunks": count, "mean_tokens": round(float(mean_tokens or 0), 1)}


def git_commit() -> str:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, cwd=EVAL_DIR, check=False
        ).stdout.strip()

    return git("rev-parse", "--short", "HEAD") + ("-dirty" if git("status", "--porcelain") else "")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--label", required=True, help="short name for this run, e.g. baseline")
    parser.add_argument("--retriever", choices=sorted(RETRIEVERS), default="vector")
    parser.add_argument("--k", type=int, nargs="+", default=list(DEFAULT_KS))
    parser.add_argument("--golden", type=Path, default=GOLDEN_FILE)
    parser.add_argument(
        "--answers", action="store_true", help="also generate answers and grade them (slow)"
    )
    args = parser.parse_args()

    golden = load_golden(args.golden)
    settings = get_settings()
    pool = create_pool(settings)
    pool.open(wait=True, timeout=10)
    try:
        with pool.connection() as conn:
            ids = document_ids(conn, load_corpus())
        slug_of = {doc_id: slug for slug, doc_id in ids.items()}
        retriever = RETRIEVERS[args.retriever](settings, pool, max(args.k), list(ids.values()))
        results, all_docs = retrieve_all(retriever, golden, slug_of)
        stats = chunk_stats(pool, list(ids.values()))
    finally:
        pool.close()
    answer_k = settings.retrieval_top_k
    judged = judge_all(settings, golden, all_docs, answer_k) if args.answers else []

    try:
        scores = {f"recall@{k}": recall_at_k(results, k) for k in sorted(args.k)}
        scores["mrr"] = mrr(results)
    except NotImplementedError:
        sys.exit("metrics.py isn't implemented yet: make tests/test_metrics.py pass first.")
    if judged:
        scores |= answer_scores(judged)

    report = {
        "label": args.label,
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "git": git_commit(),
        "config": {
            "retriever": args.retriever,
            "embed_model": settings.embed_model,
            "llm_model": settings.llm_model if judged else None,
            "answer_top_k": answer_k if judged else None,
            "golden_size": len(golden),
            "answerable": sum(i.answerable for i in golden),
            **stats,
        },
        "latency_ms": {
            "mean": round(statistics.fmean(LATENCIES_MS), 1),
            "p95": round(statistics.quantiles(LATENCIES_MS, n=20)[-1], 1),
        },
        "scores": {name: round(value, 4) for name, value in scores.items()},
        "answers": [j.to_dict() for j in judged],
        "questions": [
            {
                "id": r.gold.id,
                "tags": r.gold.tags,
                "gold": {"doc": r.gold.doc, "pages": r.gold.pages},
                "rank": first_relevant_rank(r.retrieved, r.gold) if r.gold.answerable else None,
                "retrieved": [[c.doc, c.page_from, c.page_to] for c in r.retrieved],
            }
            for r in results
        ],
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = RESULTS_DIR / f"{stamp}-{args.label}.json"
    out.write_text(json.dumps(report, indent=2))

    print(
        f"\n{args.label}  ({args.retriever}, {stats['chunks']} chunks, "
        f"mean {stats['mean_tokens']} tokens, git {report['git']})"
    )
    for name, value in report["scores"].items():
        print(f"  {name:<22} {value:.3f}")
    print(
        f"  retrieval latency      mean {report['latency_ms']['mean']} ms, "
        f"p95 {report['latency_ms']['p95']} ms"
    )
    misses = [q["id"] for q in report["questions"] if q["gold"]["doc"] and q["rank"] is None]
    print(f"  missed at k={max(args.k)}: {', '.join(misses) or 'none'}")
    print(f"\nwrote {out.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()

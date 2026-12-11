#!/usr/bin/env bash
# Week 2.4 chunking experiments, reproducibly: re-index the corpus per configuration, then
# measure retrieval with both retrievers. Results land in eval/results/ with labels like
# chunk200-o20-hybrid; compare them with `python -m docmind_eval.compare`.
#
#   eval/experiments/chunking.sh            # full grid below (~20 min with LM Studio)
#
# Ends by re-indexing at the production setting, so the dev database is left as it was.
set -euo pipefail
cd "$(dirname "$0")/.."

PROD_SIZE="${CHUNK_SIZE:-500}"
PROD_OVERLAP="${CHUNK_OVERLAP:-50}"
KS="1 2 3 5 10 12"   # 12x200 ~ 5x500 ~ 2-3x1000 tokens: compare at equal context budget too

run() {  # run SIZE OVERLAP
  echo "=== chunk size $1, overlap $2 ==="
  uv run -q python -m docmind_eval.reindex --chunk-size "$1" --chunk-overlap "$2"
  for retriever in vector hybrid; do
    uv run -q python -m docmind_eval.run --label "chunk$1-o$2-$retriever" \
      --retriever "$retriever" --k $KS | sed -n '/recall@5\|mrr/p'
  done
}

# Chunk size at ~10% overlap...
run 200 20
run 500 50
run 1000 100
# ...then overlap at the production size.
run 500 0
run 500 100

echo "=== restoring production chunking ($PROD_SIZE/$PROD_OVERLAP) ==="
uv run -q python -m docmind_eval.reindex --chunk-size "$PROD_SIZE" --chunk-overlap "$PROD_OVERLAP"

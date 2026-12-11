#!/usr/bin/env bash
# Replays dead-lettered ingestion messages (see ingestion_worker/replay_dlq.py).
# Look first, then replay:
#   scripts/replay-dlq.sh --dry-run
#   scripts/replay-dlq.sh --limit 1
#   scripts/replay-dlq.sh
# Runs inside the worker container, so it uses the stack's own settings and network.
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose exec -T ingestion-worker python -m ingestion_worker.replay_dlq "$@"

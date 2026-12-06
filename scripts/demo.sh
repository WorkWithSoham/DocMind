#!/usr/bin/env bash
# End-to-end demo of DocMind through its public API: upload a PDF, wait until it is
# indexed, ask a question, print the cited answer. Needs only curl (jq or python3 make the
# answer prettier if present).
#
#   docker compose up -d --build       # on the Mac; LM Studio running with both models
#   scripts/demo.sh                    # defaults below
#   scripts/demo.sh my.pdf "What does section 2 say about refunds?"
#
# From inside the dev container the API is http://api-service:8080, not localhost:
#   API_URL=http://api-service:8080 scripts/demo.sh
set -euo pipefail

API_URL="${API_URL:-http://localhost:8080}"
PDF="${1:-$(dirname "$0")/../samples/docmind-handbook.pdf}"
QUESTION="${2:-When does the on-call rota change, and what are the support hours?}"
TIMEOUT_S="${TIMEOUT_S:-180}"

step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
# Pulls a top-level string field out of compact JSON without needing jq.
field() { sed -n "s/.*\"$1\":\"\([^\"]*\)\".*/\1/p"; }
pretty() {
  if command -v jq >/dev/null; then jq .
  elif command -v python3 >/dev/null; then python3 -m json.tool
  else cat; echo
  fi
}

[[ -f "$PDF" ]] || fail "no such file: $PDF"

step "Waiting for the API at $API_URL"
for _ in $(seq 1 30); do
  curl -fsS "$API_URL/actuator/health" >/dev/null 2>&1 && break
  sleep 2
done
curl -fsS "$API_URL/actuator/health" >/dev/null || fail "API not healthy at $API_URL"

step "Uploading $(basename "$PDF")"
response=$(curl -sS -w '\n%{http_code}' -F "file=@${PDF};type=application/pdf" \
  "$API_URL/api/v1/documents")
code=${response##*$'\n'}
body=${response%$'\n'*}
case "$code" in
  201) echo "New document." ;;
  200) echo "Already uploaded before (same SHA-256): reusing it." ;;
  *) fail "upload returned HTTP $code: $body" ;;
esac
id=$(field id <<<"$body")
echo "document id: $id"

step "Waiting for ingestion (UPLOADED -> PROCESSING -> INDEXED)"
deadline=$((SECONDS + TIMEOUT_S))
status=""
while (( SECONDS < deadline )); do
  status=$(curl -fsS "$API_URL/api/v1/documents/$id" | field status)
  printf '  %s\n' "$status"
  case "$status" in
    INDEXED) break ;;
    FAILED) fail "ingestion failed: see 'docker compose logs ingestion-worker'" ;;
  esac
  sleep 2
done
[[ "$status" == INDEXED ]] || fail "not indexed after ${TIMEOUT_S}s (is the worker running?)"

step "Asking: $QUESTION"
# Escape backslashes and double quotes so the question is a valid JSON string.
escaped=$(printf '%s' "$QUESTION" | sed 's/\\/\\\\/g; s/"/\\"/g')
curl -sS --max-time 200 -H 'Content-Type: application/json' \
  -d "{\"question\": \"$escaped\", \"document_ids\": [\"$id\"]}" \
  "$API_URL/api/v1/ask" | pretty

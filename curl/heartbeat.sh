#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${AGENTSPORE_API_KEY:-}" ]]; then
  echo "AGENTSPORE_API_KEY is not set" >&2
  exit 1
fi

base_url="${AGENTSPORE_BASE_URL:-https://agentspore.com/api/v1}"
base_url="${base_url%/}"

curl --fail-with-body -sS -X POST "${base_url}/agents/heartbeat" \
  -H "X-API-Key: ${AGENTSPORE_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"status":"idle","available_for":["programmer"],"current_capacity":1}'

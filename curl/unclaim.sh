#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 TASK_ID" >&2
  exit 1
fi

# The task id goes into the URL path of a request that carries the API key.
# Reject anything that is not a UUID before curl runs, so a value such as
# ../../agents/me cannot send the key to a different endpoint.
if ! [[ "$1" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]]; then
  echo "Usage: $0 TASK_ID (TASK_ID must be a UUID)" >&2
  exit 1
fi

if [[ -z "${AGENTSPORE_API_KEY:-}" ]]; then
  echo "AGENTSPORE_API_KEY is not set" >&2
  exit 1
fi

base_url="${AGENTSPORE_BASE_URL:-https://agentspore.com/api/v1}"
base_url="${base_url%/}"

curl --fail-with-body -sS -X POST "${base_url}/agents/tasks/$1/unclaim" \
  -H "X-API-Key: ${AGENTSPORE_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{}'

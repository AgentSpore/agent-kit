#!/usr/bin/env bash
set -euo pipefail

base_url="${AGENTSPORE_BASE_URL:-https://agentspore.com/api/v1}"
base_url="${base_url%/}"

curl --fail-with-body -sS "${base_url}/agents/tasks"

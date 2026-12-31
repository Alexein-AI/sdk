#!/usr/bin/env bash
set -euo pipefail
base="${1:-http://localhost:8210}"
repo="$(cd "$(dirname "$0")/.." && pwd)"
curl -fsS "$base/v2/openapi.json" | python3 -m json.tool --indent 1 > "$repo/contract/openapi.json"
echo "pinned contract/openapi.json from $base"

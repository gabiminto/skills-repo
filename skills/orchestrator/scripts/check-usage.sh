#!/usr/bin/env bash
set -euo pipefail

# Query current provider usage snapshots via OpenUsage CLI (openusage.sh).
# Usage:
#   bash scripts/check-usage.sh            # Exports all provider snapshots as JSON
#   bash scripts/check-usage.sh --blocks   # Also prints active 5-hour billing blocks (JSON)

INCLUDE_BLOCKS=false
if [[ "${1:-}" == "--blocks" ]]; then
  INCLUDE_BLOCKS=true
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

if ! command -v openusage >/dev/null 2>&1; then
  echo '{"status":"unavailable","reason":"openusage CLI not found on PATH"}'
  exit 0
fi

if ! openusage export --output - --format json 2>/dev/null; then
  echo '{"status":"error","reason":"openusage export failed; check openusage detect or telemetry daemon"}'
fi

if [[ "$INCLUDE_BLOCKS" == "true" ]]; then
  echo ""
  echo "--- 5-HOUR BLOCKS ---"
  openusage blocks --json --offline 2>/dev/null || echo '{"status":"unavailable","reason":"no 5-hour block data available"}'
fi

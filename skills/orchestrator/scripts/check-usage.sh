#!/usr/bin/env bash
set -euo pipefail

# Query live provider usage & quotas for the orchestrator.
# - Antigravity: queries `agy -p /usage --output-format json` directly (authoritative, no model call).
# - Other providers: queries `openusage export --output - --format json --source direct` (fresh poll, falls back to auto).
#
# Usage:
#   bash scripts/check-usage.sh            # Antigravity live quota + OpenUsage export
#   bash scripts/check-usage.sh --blocks   # Also prints active 5-hour billing blocks (JSON)

INCLUDE_BLOCKS=false
if [[ "${1:-}" == "--blocks" ]]; then
  INCLUDE_BLOCKS=true
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

echo "=== QUOTA INTERPRETATION NOTE ==="
echo "Check field semantics carefully before acting:"
echo "- Antigravity (/usage): reports REMAINING quota (100% = full/unused, 0% = exhausted)."
echo "- OpenUsage (export): check whether each metric is used/utilization vs remaining/limit."
echo ""

echo "=== ANTIGRAVITY LIVE QUOTA (agy -p /usage) ==="
if command -v agy >/dev/null 2>&1; then
  AGY_JSON="$(agy -p /usage --output-format json --print-timeout 20s 2>/dev/null || true)"
  if [[ -n "$AGY_JSON" ]]; then
    if command -v jq >/dev/null 2>&1; then
      printf '%s\n' "$AGY_JSON" | jq '.command.data.groups // .command.data // .' 2>/dev/null || printf '%s\n' "$AGY_JSON"
    else
      printf '%s\n' "$AGY_JSON"
    fi
  else
    echo '{"status":"error","reason":"agy -p /usage returned empty output; check agy login"}'
  fi
else
  echo '{"status":"unavailable","reason":"agy CLI not found on PATH"}'
fi

echo ""
echo "=== OPENUSAGE SNAPSHOTS (openusage export) ==="
if command -v openusage >/dev/null 2>&1; then
  if ! openusage export --output - --format json --source direct 2>/dev/null; then
    openusage export --output - --format json --source auto 2>/dev/null \
      || echo '{"status":"error","reason":"openusage export failed; check openusage detect or telemetry daemon"}'
  fi

  if [[ "$INCLUDE_BLOCKS" == "true" ]]; then
    echo ""
    echo "=== 5-HOUR BILLING BLOCKS (openusage blocks) ==="
    openusage blocks --json --offline 2>/dev/null || echo '{"status":"unavailable","reason":"no 5-hour block data available"}'
  fi
else
  echo '{"status":"unavailable","reason":"openusage CLI not found on PATH"}'
fi

#!/usr/bin/env bash
set -euo pipefail

# Query live provider usage & quotas for the orchestrator.
# - Antigravity: queries `agy -p /usage --output-format json` directly (authoritative, no model call).
# - Other providers: queries `codexbar usage --format json --pretty` live on each run (no stale daemon).
#
# Usage:
#   bash scripts/check-usage.sh            # Antigravity live quota + CodexBar live JSON
#   bash scripts/check-usage.sh --cards    # Render CodexBar terminal card grid
#   bash scripts/check-usage.sh --cost     # Also print CodexBar local token cost summary (JSON)

MODE="json"
case "${1:-}" in
  --cards) MODE="cards" ;;
  --cost)  MODE="cost" ;;
  ""|--json) MODE="json" ;;
  -h|--help)
    sed -n '4,11p' "$0"
    exit 0
    ;;
  *)
    echo "Unknown option: $1 (expected --cards, --cost, or --json)" >&2
    exit 2
    ;;
esac

export PATH="/opt/homebrew/bin:/usr/local/bin:/home/linuxbrew/.linuxbrew/bin:$HOME/.local/bin:$PATH"
export CODEXBAR_DISABLE_KEYCHAIN_ACCESS="${CODEXBAR_DISABLE_KEYCHAIN_ACCESS:-1}"
CODEXBAR_PROVIDER="${CODEXBAR_PROVIDER:-codex}"

if [[ "$MODE" == "cards" ]]; then
  if command -v codexbar >/dev/null 2>&1; then
    exec codexbar cards --provider "$CODEXBAR_PROVIDER"
  else
    echo "codexbar CLI not found on PATH" >&2
    exit 127
  fi
fi

echo "=== QUOTA INTERPRETATION NOTE ==="
echo "Check field semantics carefully before acting:"
echo "- Antigravity (/usage): reports REMAINING fraction (1.0 / 100% = full, 0% = exhausted)."
echo "- CodexBar (usage --format json): reports usedPercent (0 = unused / 100% remaining, 100 = exhausted)."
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
echo "=== CODEXBAR LIVE QUOTA (codexbar usage --provider ${CODEXBAR_PROVIDER} --format json) ==="
if command -v codexbar >/dev/null 2>&1; then
  codexbar usage --provider "$CODEXBAR_PROVIDER" --format json --pretty 2>/dev/null \
    || echo '{"status":"error","reason":"codexbar usage failed; check codexbar config providers"}'

  if [[ "$MODE" == "cost" ]]; then
    echo ""
    echo "=== CODEXBAR LOCAL COST SUMMARY (codexbar cost --provider ${CODEXBAR_PROVIDER} --format json) ==="
    codexbar cost --provider "$CODEXBAR_PROVIDER" --format json 2>/dev/null \
      || echo '{"status":"unavailable","reason":"no local cost data available"}'
  fi
else
  echo '{"status":"unavailable","reason":"codexbar CLI not found on PATH"}'
fi

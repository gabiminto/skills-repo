#!/usr/bin/env bash
set -euo pipefail

# Headless wrapper for Google Antigravity CLI (agy) targeting Gemini 4 Hydrogen.
# Usage:
#   bash scripts/run-agy.sh --brief path/to/task-01.md [--model gemini-4-hydrogen-high] [--timeout 15m] [--conversation <id>]
#   bash scripts/run-agy.sh --prompt "Your prompt" [--model gemini-4-hydrogen-high]

MODEL="gemini-4-hydrogen-high"
TIMEOUT="15m"
BRIEF_FILE=""
PROMPT=""
CONVERSATION_ID=""
EXTRA_FLAGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --model)
      MODEL="$2"
      shift 2
      ;;
    --timeout)
      TIMEOUT="$2"
      shift 2
      ;;
    --brief)
      BRIEF_FILE="$2"
      shift 2
      ;;
    --prompt|-p)
      PROMPT="$2"
      shift 2
      ;;
    --conversation)
      CONVERSATION_ID="$2"
      shift 2
      ;;
    --dangerously-skip-permissions)
      EXTRA_FLAGS+=("--dangerously-skip-permissions")
      shift
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

# Guardrail: Gemini 4 Neon is disabled until available in the user's agy CLI.
if [[ "$MODEL" == *"neon"* ]]; then
  echo "Error: Gemini 4 Neon ($MODEL) is currently disabled. Use a gemini-4-hydrogen-* slug instead." >&2
  exit 2
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

if ! command -v agy >/dev/null 2>&1; then
  echo "Error: agy CLI not found on PATH." >&2
  exit 127
fi

if [[ -n "$BRIEF_FILE" ]]; then
  if [[ ! -f "$BRIEF_FILE" ]]; then
    echo "Error: brief file not found: $BRIEF_FILE" >&2
    exit 2
  fi
  PROMPT="Read and execute the task brief at $BRIEF_FILE. Follow every instruction in it, including reading and updating message-board.md and writing your full report to the report path specified in the brief. Do not spawn subagents."
fi

if [[ -z "$PROMPT" ]]; then
  echo "Error: provide --brief <file> or --prompt <text>." >&2
  exit 2
fi

CMD=(agy -p "$PROMPT" --model "$MODEL" --output-format json --print-timeout "$TIMEOUT")
if [[ -n "$CONVERSATION_ID" ]]; then
  CMD+=(--conversation "$CONVERSATION_ID")
fi
if [[ ${#EXTRA_FLAGS[@]} -gt 0 ]]; then
  CMD+=("${EXTRA_FLAGS[@]}")
fi

RESULT="$("${CMD[@]}")"
echo "$RESULT"

# Validate terminal status if jq is installed
if command -v jq >/dev/null 2>&1; then
  STATUS="$(printf '%s' "$RESULT" | jq -r '.status // "UNKNOWN"')"
  if [[ "$STATUS" != "SUCCESS" ]]; then
    ERR="$(printf '%s' "$RESULT" | jq -r '.error // "unknown error"')"
    echo "agy run did not succeed (status=$STATUS): $ERR" >&2
    exit 1
  fi
fi

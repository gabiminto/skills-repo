#!/usr/bin/env bash
set -euo pipefail

# Headless wrapper for Google Antigravity CLI (agy) targeting Gemini 4 Hydrogen.
# Auto-opens a visible, labeled Rex pane when running inside a Rex session
# (REX_SESSION set), streaming live output in the pane while returning the
# terminal JSON result to the caller.
#
# Usage:
#   bash scripts/run-agy.sh --brief path/to/task-01.md [--model gemini-4-hydrogen-high] [--label "Antigravity: hydrogen (T1)"] [--timeout 15m] [--no-rex]
#   bash scripts/run-agy.sh --prompt "Your prompt" [--model gemini-4-hydrogen-high]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MODEL="gemini-4-hydrogen-high"
TIMEOUT="15m"
BRIEF_FILE=""
PROMPT=""
CONVERSATION_ID=""
LABEL=""
LOG_FILE=""
REX_FLAG=""
PRIORITY="high"
CATEGORY=""
DEPTH="1"
RUN_DIR=""
EXTRA_FLAGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --model)        MODEL="$2"; shift 2 ;;
    --timeout)      TIMEOUT="$2"; shift 2 ;;
    --brief)        BRIEF_FILE="$2"; shift 2 ;;
    --prompt|-p)    PROMPT="$2"; shift 2 ;;
    --conversation) CONVERSATION_ID="$2"; shift 2 ;;
    --label)        LABEL="$2"; shift 2 ;;
    --log)          LOG_FILE="$2"; shift 2 ;;
    --priority)     PRIORITY="$2"; shift 2 ;;
    --category)     CATEGORY="$2"; shift 2 ;;
    --depth)        DEPTH="$2"; shift 2 ;;
    --run-dir)      RUN_DIR="$2"; shift 2 ;;
    --rex)          REX_FLAG="--rex"; shift ;;
    --no-rex)       REX_FLAG="--no-rex"; shift ;;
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

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.opencode/bin:$PATH"

if ! command -v agy >/dev/null 2>&1; then
  echo "Error: agy CLI not found on PATH." >&2
  exit 127
fi

# Auto-use Gemini 4 Neon whenever `agy models` exposes it; fall back cleanly to Hydrogen until then.
if [[ "$MODEL" == "auto" || "$MODEL" == *"neon"* ]]; then
  AGY_MODELS="$(agy models 2>/dev/null || true)"
  if [[ "$MODEL" == "auto" ]]; then
    NEON_MATCH="$(printf '%s\n' "$AGY_MODELS" | grep -Eo 'gemini-4-neon[a-z0-9-]*' | head -n 1 || true)"
    if [[ -n "$NEON_MATCH" ]]; then
      MODEL="$NEON_MATCH"
    else
      MODEL="gemini-4-hydrogen-high"
    fi
  elif ! printf '%s\n' "$AGY_MODELS" | grep -Fq "$MODEL"; then
    echo "Note: $MODEL is not listed in 'agy models' yet; falling back to gemini-4-hydrogen-high." >&2
    MODEL="gemini-4-hydrogen-high"
  fi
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

if [[ -z "$LABEL" ]]; then
  LABEL="Antigravity: ${MODEL}"
fi

TMP_LOG=""
if [[ -z "$LOG_FILE" ]]; then
  TMP_LOG="$(mktemp -t agy-wave.XXXXXX.log)"
  LOG_FILE="$TMP_LOG"
  trap 'rm -f "$TMP_LOG"' EXIT
fi

CMD=(agy -p "$PROMPT" --model "$MODEL" --mode auto --output-format stream-json --print-timeout "$TIMEOUT")
if [[ -n "$CONVERSATION_ID" ]]; then
  CMD+=(--conversation "$CONVERSATION_ID")
fi
if [[ ${#EXTRA_FLAGS[@]} -gt 0 ]]; then
  CMD+=("${EXTRA_FLAGS[@]}")
fi

REX_ARGS=(--label "$LABEL" --cwd "$PWD" --log "$LOG_FILE" --depth "$DEPTH")
[[ -n "$PRIORITY" ]] && REX_ARGS+=(--priority "$PRIORITY")
[[ -n "$CATEGORY" ]] && REX_ARGS+=(--category "$CATEGORY")
[[ -n "$RUN_DIR" ]]  && REX_ARGS+=(--run-dir "$RUN_DIR")
if [[ -n "$REX_FLAG" ]]; then
  REX_ARGS+=("$REX_FLAG")
fi

# Run via Rex pane (if inside Rex) so live progress is visible; suppress duplicate stdout here
# and emit only the clean terminal JSON result envelope below.
bash "${SCRIPT_DIR}/run-in-rex.sh" "${REX_ARGS[@]}" -- "${CMD[@]}" >/dev/null

if command -v jq >/dev/null 2>&1; then
  RESULT="$(jq -c 'select(.event=="result") | .result' "$LOG_FILE" 2>/dev/null | tail -n 1 || true)"
  if [[ -n "$RESULT" ]]; then
    echo "$RESULT"
    STATUS="$(printf '%s' "$RESULT" | jq -r '.status // "UNKNOWN"')"
    if [[ "$STATUS" != "SUCCESS" ]]; then
      ERR="$(printf '%s' "$RESULT" | jq -r '.error // "unknown error"')"
      echo "agy run did not succeed (status=$STATUS): $ERR" >&2
      exit 1
    fi
  else
    tail -n 20 "$LOG_FILE"
  fi
else
  tail -n 20 "$LOG_FILE"
fi

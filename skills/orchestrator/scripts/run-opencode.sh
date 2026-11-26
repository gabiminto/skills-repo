#!/usr/bin/env bash
set -euo pipefail

# Headless wrapper for OpenCode CLI (opencode run) for GPT/Anthropic agents.
# Auto-opens a visible, labeled Rex pane when running inside a Rex session
# (REX_SESSION set), or pass --rex / --no-rex explicitly.
#
# Usage:
#   bash scripts/run-opencode.sh --agent orch-sol --brief path/to/task-01.md [--label "OpenCode: sol (T1)"] [--log path/to/wave.log] [--no-rex]
#   bash scripts/run-opencode.sh --model openai/gpt-6.2-sol --prompt "Your prompt"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

AGENT=""
MODEL=""
BRIEF_FILE=""
PROMPT=""
SESSION_ID=""
LABEL=""
LOG_FILE=""
REX_FLAG=""
PRIORITY=""
CATEGORY=""
DEPTH="1"
RUN_DIR=""
AUTO_APPROVE=true

while [[ $# -gt 0 ]]; do
  case "$1" in
    --agent)      AGENT="$2"; shift 2 ;;
    --model|-m)   MODEL="$2"; shift 2 ;;
    --brief)      BRIEF_FILE="$2"; shift 2 ;;
    --prompt|-p)  PROMPT="$2"; shift 2 ;;
    --session|-s) SESSION_ID="$2"; shift 2 ;;
    --label)      LABEL="$2"; shift 2 ;;
    --log)        LOG_FILE="$2"; shift 2 ;;
    --priority)   PRIORITY="$2"; shift 2 ;;
    --category)   CATEGORY="$2"; shift 2 ;;
    --depth)      DEPTH="$2"; shift 2 ;;
    --run-dir)    RUN_DIR="$2"; shift 2 ;;
    --rex)        REX_FLAG="--rex"; shift ;;
    --no-rex)     REX_FLAG="--no-rex"; shift ;;
    --no-auto)    AUTO_APPROVE=false; shift ;;
    *)            echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

if ! command -v opencode >/dev/null 2>&1; then
  echo "Error: opencode CLI not found on PATH." >&2
  exit 127
fi

if [[ -n "$BRIEF_FILE" ]]; then
  if [[ ! -f "$BRIEF_FILE" ]]; then
    echo "Error: brief file not found: $BRIEF_FILE" >&2
    exit 2
  fi
  PROMPT="Read and execute the task brief at $BRIEF_FILE. Follow every instruction in it, including challenging the contract if anything looks wrong, reading and appending to message-board.md, and writing your full report to the report path specified in the brief. Do not spawn subagents."
fi

if [[ -z "$PROMPT" ]]; then
  echo "Error: provide --brief <file> or --prompt <text>." >&2
  exit 2
fi

if [[ -z "$LABEL" ]]; then
  TARGET_NAME="${AGENT:-${MODEL:-opencode}}"
  LABEL="OpenCode: ${TARGET_NAME}"
fi

CMD=(opencode run --archived)
if [[ "$AUTO_APPROVE" == "true" ]]; then
  CMD+=(--auto)
fi
if [[ -n "$AGENT" ]]; then
  CMD+=(--agent "$AGENT")
fi
if [[ -n "$MODEL" ]]; then
  CMD+=(--model "$MODEL")
fi
if [[ -n "$SESSION_ID" ]]; then
  CMD+=(--session "$SESSION_ID")
fi
CMD+=("$PROMPT")

if [[ -z "$PRIORITY" && -z "$CATEGORY" ]]; then
  case "$AGENT" in
    orch-astra)    PRIORITY="critical" ;;
    orch-sonnet)   PRIORITY="high" ;;
    orch-reviewer) PRIORITY="normal" ;;
    orch-sol)      PRIORITY="low" ;;
    *)             PRIORITY="normal" ;;
  esac
fi

REX_ARGS=(--label "$LABEL" --cwd "$PWD" --depth "$DEPTH")
[[ -n "$PRIORITY" ]] && REX_ARGS+=(--priority "$PRIORITY")
[[ -n "$CATEGORY" ]] && REX_ARGS+=(--category "$CATEGORY")
[[ -n "$RUN_DIR" ]]  && REX_ARGS+=(--run-dir "$RUN_DIR")
if [[ -n "$LOG_FILE" ]]; then
  REX_ARGS+=(--log "$LOG_FILE")
fi
if [[ -n "$REX_FLAG" ]]; then
  REX_ARGS+=("$REX_FLAG")
fi

bash "${SCRIPT_DIR}/run-in-rex.sh" "${REX_ARGS[@]}" -- "${CMD[@]}"

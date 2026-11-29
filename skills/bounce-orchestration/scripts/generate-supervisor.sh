#!/usr/bin/env bash
set -euo pipefail

# Generate a bounce-orchestration supervisor (run.py) + auto-recovery watchdog
# (watchdog.py) in a run directory from standalone Python templates.
# Launches each wave in a visible Rex pane when running inside Rex (OpenCode
# for GPT/Sol waves, Antigravity CLI for Google/Gemini waves), plus a dedicated
# Rex pane for the live Progress Update Server (usage limits, activation timers,
# progress report, and live cutoff adjustment).
#
# Usage:
#   bash scripts/generate-supervisor.sh \
#     --run-dir .opencode-orch/my-run \
#     --cutoff "2026-11-26 10:00:00" \
#     --project-root /path/to/project \
#     [--gemini-model gemini-4-hydrogen-xhigh] \
#     [--sol-model openai/gpt-6.2-sol] \
#     [--wave-minutes 24] \
#     [--min-quota-pct 5] \
#     [--review-every 3] \
#     [--no-progress-limit 3] \
#     [--notify] \
#     [--no-rex] \
#     [--wait-for-sol-80]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="${SCRIPT_DIR}/templates"

RUN_DIR=""
CUTOFF=""
PROJECT_ROOT=""
GEMINI_MODEL="gemini-4-hydrogen-xhigh"
SOL_MODEL="openai/gpt-6.2-sol"
WAVE_MINUTES=24
MIN_QUOTA_PCT=5
REVIEW_EVERY=3
NO_PROGRESS_LIMIT=3
NOTIFY="0"
USE_REX="auto"
WAIT_FLAG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run-dir)           RUN_DIR="$2"; shift 2 ;;
    --cutoff)            CUTOFF="$2"; shift 2 ;;
    --project-root)      PROJECT_ROOT="$2"; shift 2 ;;
    --gemini-model)      GEMINI_MODEL="$2"; shift 2 ;;
    --sol-model)         SOL_MODEL="$2"; shift 2 ;;
    --wave-minutes)      WAVE_MINUTES="$2"; shift 2 ;;
    --min-quota-pct)     MIN_QUOTA_PCT="$2"; shift 2 ;;
    --review-every)      REVIEW_EVERY="$2"; shift 2 ;;
    --no-progress-limit) NO_PROGRESS_LIMIT="$2"; shift 2 ;;
    --notify)            NOTIFY="1"; shift ;;
    --rex)               USE_REX="true"; shift ;;
    --no-rex)            USE_REX="false"; shift ;;
    --wait-for-sol-80)   WAIT_FLAG="--wait-for-sol-80"; shift ;;
    -h|--help)           sed -n '4,24p' "$0"; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$RUN_DIR" || -z "$CUTOFF" || -z "$PROJECT_ROOT" ]]; then
  echo "Error: --run-dir, --cutoff, and --project-root are required." >&2
  exit 2
fi

if [[ ! -f "${TEMPLATE_DIR}/run.py" || ! -f "${TEMPLATE_DIR}/watchdog.py" ]]; then
  echo "Error: missing supervisor templates in ${TEMPLATE_DIR}." >&2
  exit 1
fi

# Validate cutoff format up front
python3 - "$CUTOFF" << 'PY_CHECK'
import datetime as dt, sys
try:
    dt.datetime.fromisoformat(sys.argv[1])
except ValueError:
    print(f"Error: invalid --cutoff '{sys.argv[1]}'. Use ISO format like '2026-11-26 10:00:00'.", file=sys.stderr)
    sys.exit(2)
PY_CHECK

mkdir -p "$RUN_DIR/briefs" "$RUN_DIR/reports"

# Write the cutoff file
echo "$CUTOFF" > "$RUN_DIR/cutoff"

# Copy standalone supervisor & watchdog templates
cp "${TEMPLATE_DIR}/run.py" "$RUN_DIR/run.py"
cp "${TEMPLATE_DIR}/watchdog.py" "$RUN_DIR/watchdog.py"
chmod +x "$RUN_DIR/run.py" "$RUN_DIR/watchdog.py"

# Inject environment-based configuration (including REX_SESSION if present)
cat > "$RUN_DIR/.env" << EOF
BOUNCE_PROJECT_ROOT=$PROJECT_ROOT
BOUNCE_WAVE_SECONDS=$((WAVE_MINUTES * 60))
BOUNCE_MIN_QUOTA_PCT=$MIN_QUOTA_PCT
BOUNCE_REVIEW_EVERY=$REVIEW_EVERY
BOUNCE_NO_PROGRESS_LIMIT=$NO_PROGRESS_LIMIT
BOUNCE_NOTIFY=$NOTIFY
BOUNCE_USE_REX=$USE_REX
BOUNCE_GEMINI_MODEL=$GEMINI_MODEL
BOUNCE_SOL_MODEL=$SOL_MODEL
EOF

if [[ -n "${REX_SESSION:-}" ]]; then
  echo "REX_SESSION=$REX_SESSION" >> "$RUN_DIR/.env"
fi

# Create scaffold files if they don't exist
if [[ ! -f "$RUN_DIR/ledger.md" ]]; then
  SLUG="$(basename "$RUN_DIR")"
  SHA="$(cd "$PROJECT_ROOT" && git rev-parse --short HEAD 2>/dev/null || echo "unknown")"
  BRANCH="$(cd "$PROJECT_ROOT" && git branch --show-current 2>/dev/null || echo "unknown")"
  cat > "$RUN_DIR/ledger.md" << EOF
# Orchestration Ledger

- **Run ID:** $SLUG
- **Goal:** (fill in)
- **Base Commit:** $SHA
- **Branch:** $BRANCH
- **Started:** $(date "+%Y-%m-%d %H:%M")

## Tasks

| ID | Task | Mode | Category / Agent | Status | Evidence | Commit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |

## Rulings & Decisions

EOF
fi

if [[ ! -f "$RUN_DIR/message-board.md" ]]; then
  cat > "$RUN_DIR/message-board.md" << 'EOF'
# Agent Message Board

Rules:
- Read all entries before editing code.
- Append new entries at the bottom with timestamp, agent name, and task ID.
- Keep entries factual and brief (paths, signatures, gotchas, blockers).
- Never delete, reorder, or reformat previous entries.

---

## Entries

EOF
fi

if [[ ! -f "$RUN_DIR/handoff.md" ]]; then
  cat > "$RUN_DIR/handoff.md" << EOF
# Bounce Orchestration Handoff

- **Project:** $PROJECT_ROOT
- **Branch:** $(cd "$PROJECT_ROOT" && git branch --show-current 2>/dev/null || echo "unknown")
- **Base Commit:** $(cd "$PROJECT_ROOT" && git rev-parse --short HEAD 2>/dev/null || echo "unknown")
- **Cutoff:** $CUTOFF

## Approved Scope

(Fill in: what the agent is allowed to do, constraints, no-go areas)

## Current Checkpoint

(Fill in: what should happen in the next wave)

## Verification Commands

(Fill in: how to verify the project is healthy, e.g., test, typecheck, build)

EOF
fi

echo "Supervisor generated at $RUN_DIR/run.py + auto-recovery $RUN_DIR/watchdog.py (cutoff: $CUTOFF, rex: $USE_REX)"
echo "Edit $RUN_DIR/handoff.md with the initial scope, then launch with auto-recovery:"
if [[ -n "$WAIT_FLAG" ]]; then
  echo "  python3 $RUN_DIR/watchdog.py --wait-for-sol-80"
else
  echo "  python3 $RUN_DIR/watchdog.py"
fi

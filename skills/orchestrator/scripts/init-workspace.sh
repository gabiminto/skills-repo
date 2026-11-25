#!/usr/bin/env bash
set -euo pipefail

# Initialize an isolated orchestration workspace under .opencode-orch/<run-id>/
# Usage: bash scripts/init-workspace.sh "<short-slug>"

RAW_SLUG="${1:-run}"
SLUG="$(printf '%s' "$RAW_SLUG" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+|-+$//g')"
SLUG="${SLUG:-run}"

STAMP="$(date +%Y%m%d-%H%M%S)"
RUN_ID="${STAMP}-${SLUG}"
RUN_DIR=".opencode-orch/${RUN_ID}"

mkdir -p "${RUN_DIR}/briefs" "${RUN_DIR}/reports"

BASE_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo 'no-git')"
BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo 'no-git')"
NOW="$(date '+%Y-%m-%d %H:%M')"

cat > "${RUN_DIR}/ledger.md" <<EOF
# Orchestration Ledger

- **Run ID:** ${RUN_ID}
- **Goal:** <fill in approved goal>
- **Base Commit:** ${BASE_SHA}
- **Branch:** ${BRANCH}
- **Started:** ${NOW}

## Tasks

| ID | Task | Mode | Category / Agent | Status | Evidence | Commit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |

## Rulings & Decisions

EOF

cat > "${RUN_DIR}/message-board.md" <<EOF
# Agent Message Board

Rules:
- Read all entries before editing code.
- Append new entries at the bottom with timestamp, agent name, and task ID.
- Keep entries factual and brief (paths, signatures, gotchas, blockers).
- Never delete, reorder, or reformat previous entries.

---

## Entries

### [${NOW}] lead (Init)
- Workspace initialized at \`${RUN_DIR}\` on branch \`${BRANCH}\` (${BASE_SHA}).
EOF

echo "${RUN_DIR}"

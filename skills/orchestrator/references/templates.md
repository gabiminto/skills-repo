# Workspace File Templates

Keep every file concise and structured so both fresh subagents and post-compaction leads can scan it in seconds.

## 1. `ledger.md`

Valid statuses: `pending`, `in-progress`, `ready-for-review`, `done` (set only after verification + review pass), `deferred`, `blocked`.

```markdown
# Orchestration Ledger

- **Run ID:** <run-id>
- **Goal:** <1-2 sentence goal>
- **Base Commit:** <short-sha>
- **Branch:** <branch-name>
- **Started:** <YYYY-MM-DD HH:MM>

## Tasks

| ID | Task | Mode | Category / Agent | Status | Evidence | Commit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | <short title> | parallel | visual-engineering / orch-hydrogen | pending | - | - | - |
| T2 | <short title> | parallel | standard / orch-sonnet | pending | - | - | - |
| T3 | <short title> | sequential (after T1,T2) | quick / orch-sol | pending | - | - | - |

## Rulings & Decisions

- <YYYY-MM-DD HH:MM> Ruling: <decision> - <why>
```

## 2. `message-board.md`

Shared append-only coordination log that every subagent reads before starting and appends to when discovering shared interfaces, edge cases, or blockers.

```markdown
# Agent Message Board

Rules:
- Read all entries before editing code.
- Append new entries at the bottom with timestamp, agent name, and task ID.
- Keep entries factual and brief (paths, signatures, gotchas, blockers).
- Never delete, reorder, or reformat previous entries.

---

## Entries

### [YYYY-MM-DD HH:MM] lead (Init)
- Shared conventions: <coding style, test command, key files>
- Active constraints: <any user constraints or off-limits files>
```

## 3. Task Brief (`briefs/task-NN.md`)

```markdown
# Task NN: <Title>

## Context
<1-2 lines explaining how this task fits into the overall goal.>

## Mode
- **Phase:** `design-only` (write design note citing exact files/lines and STOP without editing code) OR `implement`

## Scope
- **Files to read:** `<path1>`, `<path2>`
- **Allowed paths (may modify/create):** `<path3>`, `<path4>`
- **Forbidden paths (do NOT touch):** `<other-files-owned-by-parallel-agents>`
- **Append-only shared files (if any):** `<path>` (append at bottom only; never reorder or reformat)

## Requirements
1. <Exact requirement with concrete names, types, or behavior>
2. <Exact requirement>

## Verification & Evidence
Run and capture real output before reporting done:
- `<exact test/lint/build command>`

Label your evidence honestly:
- `direct`: observed in the real target runtime/API/environment
- `proxy`: staging, screenshot, or mock intermediary
- `local`: unit test, local build, typecheck, or lint
- `blocked`: cannot verify (needs credentials, external service, or human action)

Do NOT upgrade evidence levels (e.g., never label a local unit test as `direct`).

## Rules & Output
1. **Challenge this contract before editing.** If any path, requirement, or premise looks wrong, risky, or redundant, stop and report the issue instead of guessing.
2. Read `<run-dir>/message-board.md` before starting; append any interface changes, caveats, or warnings at the bottom.
3. Write your full report to `<run-dir>/reports/task-NN-report.md`.
4. **Keep your chat reply under 30 lines:** return only status (`DONE`, `DONE_WITH_CONCERNS`, or `BLOCKED`), files changed, verification command + evidence level, and a 1-line summary.
5. Never spawn subagents.
```

## 4. Worker Report (`reports/task-NN-report.md`)

```markdown
# Report: Task NN

- **Agent:** <agent-name / model>
- **Status:** DONE | DONE_WITH_CONCERNS | BLOCKED
- **Files Changed:** `<list>`
- **Evidence Level:** direct | proxy | local | blocked
- **Verification:** `<command>` -> `<pass/fail + exact key output>`

## Summary
<3-5 bullets of what was implemented and why.>

## Concerns / Follow-ups
- <None, or concrete items for reviewer/lead>
```

## 5. Wave Status Update (In Chat)

Lead with user-visible capability rather than raw line or commit counts.

```markdown
### Wave <N> Complete
- **Delivered:** <what the user can now do that they could not before this wave>
- **Verified Tasks:** T1 (`<sha>`, evidence: `local`, review: `APPROVED`), T2 (`<sha>`, evidence: `local`, review: `APPROVED`)
- **Next:** <next wave or stop/handoff reason>
```

## 6. Decision Brief (When Blocked and Asking the User)

Never pause with a vague question. Always give a decision-ready brief:

```markdown
### Decision Needed: <Short Title>
- **Blocked Task:** <Task ID & summary>
- **Why Now:** <why execution cannot safely guess or defer this>
- **What We Verified:** <concrete files/evidence already checked>
- **Options:**
  1. **<Option A>:** <trade-off>
  2. **<Option B>:** <trade-off>
- **Recommendation:** <which option and why>
```

## 7. Handoff File (`handoff.md`)

See `references/wind-down.md` for when to trigger this.

```markdown
# Orchestration Handoff

- **Run ID:** <run-id>
- **Branch & HEAD Commit:** `<branch>` @ `<short-sha>`
- **Working Tree State:** clean | <describe any stashed/untracked state>
- **Reason for Stopping:** <e.g., 5-hour quota window nearing limit on OpenAI/Anthropic>
- **Verification Status:** `<command>` passing as of `<short-sha>` (evidence: `local`)

## Completed & Verified Work
- **T1 (<title>):** Committed in `<sha>` (review: `APPROVED`). <1-line summary>

## Remaining Work (In Priority Order)
1. **T3 (<title>):** Not started. Brief ready at `<run-dir>/briefs/task-03.md`. Recommended category/agent: `<category> / <agent>`.
2. **T4 (<title>):** Blocked on T3. <1-line summary>

## Key Message-Board Notes & Decisions
- <Critical interface decisions, gotchas, or constraints the next session must know>

## How to Resume
1. Start a new OpenCode session (or switch subscription/provider).
2. Run `@orchestrator Resume from <run-dir>/handoff.md and <run-dir>/ledger.md`.
```

# Workspace File Templates

Keep every file concise and structured so both fresh subagents and post-compaction leads can scan it in seconds.

## 1. `ledger.md`

```markdown
# Orchestration Ledger

- **Run ID:** <run-id>
- **Goal:** <1-2 sentence goal>
- **Base Commit:** <short-sha>
- **Branch:** <branch-name>
- **Started:** <YYYY-MM-DD HH:MM>

## Tasks

| ID | Task | Mode | Agent | Status | Commit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | <short title> | parallel | orch-hydrogen | pending | - | - |
| T2 | <short title> | parallel | orch-sonnet | pending | - | - |
| T3 | <short title> | sequential (after T1,T2) | orch-sol | pending | - | - |

## Rulings & Decisions

- <YYYY-MM-DD HH:MM> Ruling: <decision> - <why>
```

## 2. `message-board.md`

Shared coordination log that every subagent reads before starting and appends to when discovering shared interfaces, edge cases, or blockers.

```markdown
# Agent Message Board

Rules:
- Read all entries before editing code.
- Append new entries at the bottom with timestamp, agent name, and task ID.
- Keep entries factual and brief (paths, signatures, gotchas, blockers).
- Do not delete previous entries.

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

## Scope
- **Files to read:** `<path1>`, `<path2>`
- **Files you may modify/create:** `<path3>`, `<path4>`
- **Do NOT touch:** `<other-files-owned-by-parallel-agents>`

## Requirements
1. <Exact requirement with concrete names, types, or behavior>
2. <Exact requirement>

## Verification
Run and verify before reporting done:
- `<exact test/lint/build command>`

## Coordination & Output
1. Read `<run-dir>/message-board.md` before starting.
2. Append any interface changes, assumptions, or warnings for other agents to `<run-dir>/message-board.md`.
3. Write your full report to `<run-dir>/reports/task-NN-report.md` using the report format below.
4. Return only: status (`DONE`, `DONE_WITH_CONCERNS`, or `BLOCKED`), files changed, verification result, and a 1-line summary.
5. Do NOT spawn subagents.
```

## 4. Worker Report (`reports/task-NN-report.md`)

```markdown
# Report: Task NN

- **Agent:** <agent-name / model>
- **Status:** DONE | DONE_WITH_CONCERNS | BLOCKED
- **Files Changed:** `<list>`
- **Verification:** `<command>` -> `<pass/fail + brief output>`

## Summary
<3-5 bullets of what was implemented and why.>

## Concerns / Follow-ups
- <None, or concrete items for reviewer/lead>
```

## 5. Handoff File (`handoff.md`)

See `references/wind-down.md` for when to trigger this.

```markdown
# Orchestration Handoff

- **Run ID:** <run-id>
- **Branch & HEAD Commit:** `<branch>` @ `<short-sha>`
- **Working Tree State:** clean | <describe any stashed/untracked state>
- **Reason for Stopping:** <e.g., 5-hour quota window nearing limit on OpenAI/Anthropic>
- **Verification Status:** `<command>` passing as of `<short-sha>`

## Completed Work
- **T1 (<title>):** Committed in `<sha>`. <1-line summary>

## Remaining Work (In Priority Order)
1. **T3 (<title>):** Not started. Brief ready at `<run-dir>/briefs/task-03.md`. Recommended agent: `<agent>`.
2. **T4 (<title>):** Blocked on T3. <1-line summary>

## Key Message-Board Notes & Decisions
- <Critical interface decisions, gotchas, or constraints the next session must know>

## How to Resume
1. Start a new OpenCode session (or switch subscription/provider).
2. Run `@orchestrator Resume from <run-dir>/handoff.md and <run-dir>/ledger.md`.
```

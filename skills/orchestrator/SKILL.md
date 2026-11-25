---
name: orchestrator
description: Lean hybrid multi-agent orchestrator for OpenCode. Plans multi-step tasks, checks live usage limits via openusage, delegates independent or sequential work across specialized subagents (GPT-6.2 Sol, GPT-6.2 Astra, Claude Sonnet 5.5, and Gemini 4 Hydrogen via agy CLI) using briefs, a ledger, and a shared message board, and winds down cleanly with a handoff file before hitting quota limits.
metadata:
  opencode/autoinvoke: false
---

# Orchestrator

Coordinate complex, multi-step coding work from a single lead session (typically GPT-6.2 Sol) without polluting your context window or leaving half-finished code when usage limits tighten.

## Core Principles

- **Plan first, then execute.** Present a concise plan with model assignments and wait for user approval before dispatching workers or editing code.
- **Keep the lead lean.** Hand requirements, diffs, and reports through files in `.opencode-orch/<run-id>/` instead of pasting large outputs into chat.
- **Hybrid dispatch.** Run independent tasks (separate files or subsystems) in parallel; run dependent or overlapping-file tasks sequentially.
- **Never leave broken code.** You may use up to the full 5-hour usage window, provided you reserve enough headroom to finish in-flight tasks, verify tests/builds, commit clean state, and write `handoff.md`.
- **Ask only when genuinely needed.** Stop and ask the user for plan approval, destructive/external actions (pushes, merges, deletes), or real spec ambiguities that cannot be resolved from the repo.

## Workspace Layout

Every orchestration run gets an isolated scratch directory created by `scripts/init-workspace.sh`:

```text
.opencode-orch/<run-id>/
├── ledger.md          # Durable progress & commit log (survives compaction)
├── message-board.md   # Shared notes, interface contracts, and blockers between agents
├── briefs/            # Self-contained per-task briefs (task-01.md, ...)
├── reports/           # Per-task worker reports (task-01-report.md, ...)
└── handoff.md         # Written during wind-down if work remains unfinished
```

Ensure `.opencode-orch/` is git-ignored (or excluded from commits) unless the user explicitly asks to commit run artifacts.

## Workflow

### Step 1: Scope, Check Usage, and Plan

1. Read the user's goal and inspect the relevant files (or dispatch `explore` for read-only discovery).
2. Check current provider usage and quota state before choosing models:

   ```bash
   bash scripts/check-usage.sh
   ```

3. Read `references/model-routing.md` and match each planned task to the best available subagent (`orch-sol`, `orch-astra`, `orch-sonnet`, `orch-hydrogen`, `orch-reviewer`), factoring in remaining usage headroom.
4. Present a concise plan to the user containing:
   - Numbered tasks, dependencies, and which tasks will run in parallel vs. sequentially.
   - Assigned subagent/model for each task and why.
   - Current usage snapshot (if `openusage` returned data) and any fallback plan.
5. **Wait for user approval** before initializing execution or spawning workers.

### Step 2: Initialize the Run Workspace

After approval, initialize the run directory:

```bash
bash scripts/init-workspace.sh "<short-slug>"
```

Read `references/templates.md` for the exact formats of `ledger.md`, `message-board.md`, and task briefs. Populate `ledger.md` with the approved task list and current git base SHA (`git rev-parse --short HEAD`).

### Step 3: Dispatch Workers (Hybrid Loop)

For each ready wave of tasks:

1. **Write a self-contained brief** to `.opencode-orch/<run-id>/briefs/task-NN.md` containing:
   - Exact scope, target files, and non-goals (files NOT to touch).
   - Required interfaces, constraints, and acceptance checks (exact test/build commands).
   - Paths to `message-board.md` (read before starting; append interface changes, caveats, or discoveries) and `reports/task-NN-report.md` (write full report there).
2. **Dispatch subagents:**
   - For **independent tasks** (disjoint files, no shared state), launch multiple subagents in the same turn so OpenCode runs them concurrently.
   - For **dependent tasks** or shared files, run one writer at a time.
   - To use **Gemini 4 Hydrogen**, dispatch the `orch-hydrogen` subagent (which invokes `scripts/run-agy.sh` headlessly in the background so it does not block parallel waves).
   - Keep each dispatch prompt short: point the worker to its brief file, `message-board.md`, and report path rather than pasting session history.
   - Instruct workers never to spawn their own subagents.
3. **Collect results & update the ledger:**
   - Read each worker's `reports/task-NN-report.md` and any new entries on `message-board.md`.
   - Record completed tasks, commit SHAs, and rulings in `ledger.md`.
   - After compaction, trust `ledger.md`, `message-board.md`, and `git log` over memory.

### Step 4: Review & Verify

- For non-trivial changes, dispatch `orch-reviewer` (read-only) with the task brief, report path, and git diff range (`BASE..HEAD`). Prefer a different model family than the implementer when quota allows.
- If the reviewer finds real spec gaps or bugs, send a scoped fix pass back to the implementer (cap at 2 fix rounds before escalating to a stronger model or asking the user).
- Run the project's test/build command after integrating each parallel wave to catch cross-task conflicts early.
- Commit clean, passing checkpoints per task or wave so git history stays recoverable.

### Step 5: Quota Monitoring, Wind-Down, and Handoff

Re-run `bash scripts/check-usage.sh` between waves (or whenever a provider returns rate-limit warnings).

- If one provider pool is getting tight, shift eligible upcoming tasks to a healthy provider pool (for example, offload parallel coding, frontend, or research tasks to `orch-hydrogen` via `agy`, or shift routine work between OpenAI and Anthropic).
- If overall remaining capacity in the 5-hour window is no longer enough to safely finish AND verify the next wave, **immediately enter wind-down mode** instead of starting a task you cannot finish cleanly.
- Read `references/wind-down.md` and follow it to:
  1. Finish or cleanly revert any in-progress edits so the working tree builds and passes tests.
  2. Commit all verified work and update `ledger.md`.
  3. Write `.opencode-orch/<run-id>/handoff.md` with completed commits, remaining tasks, exact next steps, and message-board highlights so the user can resume later or on another subscription.

## Gotchas

- **Never parallelize two writers on the same file.** Split by module/file boundary, or sequence them.
- **Never skip `ledger.md` updates.** Compaction erases conversation memory; the ledger prevents re-running finished tasks.
- **Do not use Gemini 4 Neon yet.** It is currently unavailable in the user's `agy` CLI; stick to `gemini-4-hydrogen-*` until enabled in `references/model-routing.md`.
- **Handle missing `openusage` gracefully.** If `openusage` is unavailable or returns stale/empty data, tell the user briefly and continue using the default routing table.

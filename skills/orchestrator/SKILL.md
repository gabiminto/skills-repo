---
name: orchestrator
description: Lean hybrid multi-agent orchestrator for OpenCode and Antigravity. Plans multi-step tasks, checks live usage limits via codexbar and agy, routes work by intent category across specialized subagents (GPT-6.2 Sol, GPT-6.2 Astra, Claude Sonnet 5.5, and Gemini 4 Hydrogen) in visible Rex panes, launches a live Progress Update Server pane, enforces clean-context review and evidence discipline, and winds down cleanly with a handoff file before hitting quota limits.
disable-model-invocation: true
metadata:
  opencode/autoinvoke: false
---

# Orchestrator

Coordinate complex, multi-step coding work from a single lead session (typically GPT-6.2 Sol in OpenCode, or Gemini 4 Hydrogen in Antigravity) without polluting your context window or leaving half-finished code when usage limits tighten.

## Core Principles

- **Plan first, then execute.** Present a concise plan with task categories and wait for user approval before dispatching workers or editing code.
- **Keep the lead lean.** Hand requirements, diffs, and reports through files in `.opencode-orch/<run-id>/` and cap worker chat replies at ~30 lines.
- **Show agents in Rex panes.** Whenever Rex Server is reachable, launch the Progress Update Server (`scripts/start-progress-server.sh`) and route subagents into the `Subagents` tab via `scripts/run-opencode.sh` / `scripts/run-agy.sh` (which use `scripts/rex-pane-manager.py` with 10m auto-close).
- **Hand off between phases instead of compacting.** When switching phases (research -> implementation -> review) or branching a parallel track, write a crisp `handoff.md` or fork a fresh session rather than letting one thread compact mid-task.
- **Hybrid dispatch with strict boundaries.** Run 2-3 genuinely disjoint modules in parallel; serialize shared contracts, glue files, and dependent steps.
- **Verify, never trust self-reports.** Require honest evidence tags (`direct`, `proxy`, `local`, `blocked`) and check real `git status` and command output yourself.
- **Never leave broken code.** You may use up to the full 5-hour usage window, provided you reserve enough headroom to finish in-flight tasks, verify tests/builds, commit clean state, and write `handoff.md`.
- **Ask with decision briefs.** Stop and ask the user only for plan approval, destructive/external actions (pushes, merges, deletes), or real spec ambiguities - always using the Decision Brief format in `references/templates.md`.
- **Prune dead rules.** Treat this skill as a living runbook: remove any gate that never catches real issues so instructions stay short and high-signal.

## Workspace Layout

Every orchestration run gets an isolated scratch directory created by `scripts/init-workspace.sh`:

```text
.opencode-orch/<run-id>/
├── ledger.md          # Durable progress & commit log (survives compaction)
├── message-board.md   # Shared append-only notes, interface contracts, and blockers
├── briefs/            # Self-contained per-task briefs (task-01.md, ...)
├── reports/           # Per-task worker reports (task-01-report.md, ...)
├── progress-url.txt   # Local URL of the live Progress Update Server
└── handoff.md         # Written during wind-down if work remains unfinished
```

Ensure `.opencode-orch/` is git-ignored (or excluded from commits) unless the user explicitly asks to commit run artifacts.

The Progress Update Server displays timestamps in U.S. Pacific time (PST/PDT)
with AM/PM. Events within four hours of now use relative labels; the hard
cutoff stays a Pacific clock time and its countdown stays a duration.

## Workflow

### Step 1: Scope, Check Usage, and Plan

1. Read the user's goal and inspect the relevant files (or dispatch read-only discovery).
2. Check current provider usage and quota state before selecting routes:

   ```bash
   bash scripts/check-usage.sh
   ```

3. Read `references/model-routing.md` and assign each task an **intent category** (`quick`, `visual-engineering`, `standard`, `deep`, `review`), which resolves through its ordered subagent fallback chain based on live headroom.
4. **Optional Plan Gap-Check (large or risky brownfield plans):** Before showing the plan to the user, dispatch one read-only pass to `orch-astra` (or `orch-opencode` targeting `orch-astra` when running in Antigravity) to verify that referenced files exist, no two tasks contradict each other, and no critical edge cases are missing.
5. Present a concise plan to the user containing:
   - Numbered tasks, dependencies, and which tasks run in parallel vs. sequentially (noting any shared contracts serialized first).
   - Assigned category and resolved subagent/model for each task, plus any Design-First Gate tasks.
   - Current usage snapshot (if `codexbar` / `agy` returned data) and fallback plan.
6. **Wait for user approval** before initializing execution or spawning workers.

### Step 2: Initialize the Run Workspace & Progress Server Pane (Always Use Rex When Available)

After approval, initialize the run directory and **always** launch the live **Progress Update Server** in its own Rex pane whenever `rex` is installed or reachable (do not silently run it in the background when Rex is available):

```bash
RUN_DIR="$(bash scripts/init-workspace.sh "<short-slug>")"
bash scripts/start-progress-server.sh --run-dir "$RUN_DIR"
```

`start-progress-server.sh` automatically detects a reachable Rex Server (even when `REX_SESSION` isn't exported in a subshell), pops up a labeled Rex pane streaming live CLI telemetry, serves the auto dark/light dashboard with rendered Markdown message boards, exposes private Tailscale Serve HTTPS when connected, and prints the `rex forward open` command for Rex port forwarding. Pass `--rex` to force Rex or `--no-rex` only if Rex isn't installed.

Read `references/templates.md` for the exact formats of `ledger.md`, `message-board.md`, task briefs, wave updates, and decision briefs. Populate `ledger.md` with the approved task list and current git base SHA (`git rev-parse --short HEAD`), and share the URLs from `$RUN_DIR/progress-url.txt` with the user.

### Step 3: Dispatch Workers (Hybrid Loop in Visible Rex Panes)

Apply these concurrency rules before every wave:

- **Cap parallel waves at 2-3 truly disjoint modules** (for example, backend API + frontend UI + tests).
- **Serialize shared glue files** (routers, DI/config, shared types, schemas, `package.json`). Land shared contracts first, or run overlapping tasks sequentially.
- **Enforce append-only** whenever parallel agents must add entries to a shared file (`message-board.md`, route lists, registries): never reorder or reformat existing lines.
- **Acknowledge Delayed Requests immediately (`pending-user-requests.md`):** Whenever `$RUN_DIR/pending-user-requests.md` exists (whether running interactively or in a wave), read it first, **immediately run its `mark-read` curl command** (`POST /api/requests/mark-read` with your agent/model name, e.g. `orch-astra`) so the dashboard updates the read receipt before you start working, execute the request, and then run its `resolve` curl command.

For each ready wave:

1. **Design-First Gate (high-risk tasks only):** If a task touches database migrations, auth/permissions, shared API schemas, billing/money, or concurrency, dispatch a read-only design pass first. The worker writes a short design/root-cause note citing exact files and line numbers and stops without editing code. Open and verify the cited lines yourself before releasing implementation.
2. **Write a self-contained brief** to `.opencode-orch/<run-id>/briefs/task-NN.md` containing:
   - Exact scope, allowed files, and forbidden files.
   - The **challenge-contract rule**: instruct the worker to challenge the brief and stop before editing if any path, requirement, or premise looks wrong.
   - Verification commands and required evidence level (`direct`, `proxy`, `local`, or `blocked`).
   - Paths to `message-board.md` (read first; append-only updates) and `reports/task-NN-report.md` (full report goes there; chat reply capped at ~30 lines).
3. **Dispatch subagents into the `Subagents` Rex tab (priority-weighted, non-uniform layout):**
   - Launch independent tasks in the same turn so they run concurrently; run dependent or overlapping-file tasks one writer at a time.
   - **3-Tab Rex Workspace (`scripts/rex-workspace.sh`):**
     - Tab 1 (`Orchestrator`): active lead left (54%), secondary orchestrator top-right, empty shell bottom-right. Run `bash scripts/rex-workspace.sh swap-lead` when lead switches between OpenCode and Antigravity.
     - Tab 2 (`<Project> Audit`): supervisor/watchdog left, Progress Update Server top-right, `codexbar cards` (60s refresh) bottom-right.
     - Tab 3+ (`Subagents`, max 10 panes/tab before spilling to `Subagents 2`): managed automatically by `scripts/rex-pane-manager.py` via `run-opencode.sh` / `run-agy.sh` / `run-in-rex.sh`. Pass `--category <deep|standard|visual-engineering|review|quick>` (or `--priority critical|high|normal|low`), `--depth 1` (subagent) or `--depth 2` (sub-subagent, routed to the dedicated compact zone), and `--run-dir "$RUN_DIR"`. Finished panes auto-close after 10 minutes (`Enter` closes early, `Ctrl+C` keeps open).
   - **Visible Rex panes (auto-detected whenever Rex Server is reachable):**
     - Spawn **GPT / Anthropic agents through OpenCode** via `bash scripts/run-opencode.sh --agent <orch-sol|orch-astra|orch-sonnet|orch-reviewer> --category <cat> --depth 1 --run-dir "$RUN_DIR" --brief "<brief-path>" --label "OpenCode: <agent> (T<N>)"`.
     - Spawn **Google Gemini agents through Antigravity CLI (`agy`)** via `bash scripts/run-agy.sh --brief "<brief-path>" --model gemini-4-hydrogen-high --category <cat> --depth 1 --run-dir "$RUN_DIR" --label "Antigravity: hydrogen (T<N>)"`.
   - **Outside Rex (or with `--no-rex`):** both wrappers fall back seamlessly to direct headless execution, or use native OpenCode / Antigravity subagents (`orch-sol`, `orch-astra`, `orch-sonnet`, `orch-reviewer`, `orch-hydrogen`).
   - Keep dispatch prompts short: point to the brief, `message-board.md`, and report path instead of pasting session history.
   - Instruct workers never to spawn subagents.
4. **Verify worker output (no blind trust):**
   - Check `git status --short` and `git diff --name-status` to confirm only allowed paths changed.
   - Read `reports/task-NN-report.md` and `message-board.md`; verify actual command output supports every claimed check and that evidence levels were not upgraded (a unit test is `local`, not `proxy` or `direct`).
   - Move the task to `ready-for-review` in `ledger.md` (never `done` yet).

### Step 4: Clean-Context Review, Verification, and Closure

- **Clean-context review:** For non-trivial changes, dispatch `orch-reviewer` (read-only) with **only** the task brief, report path, and git diff range (`BASE..HEAD`) - **never paste your own reasoning or assumptions** so the reviewer stays independent. Prefer a different model family than the implementer when quota allows.
- **Anti-ping-pong fix loop:** If the reviewer flags real spec gaps or bugs, send a scoped fix pass back to the implementer (cap at 2 rounds before escalating to `deep` or asking the user). If 2+ rounds uncover defects in the same subsystem, stop patching one line at a time: write out the full invariant, fix every face at once, and run one review.
- **Post-wave integration check:** Run the project's test/build command after integrating each parallel wave to catch cross-task conflicts early.
- **Visual verification for UI work:** For `visual-engineering` tasks, require workers and `orch-reviewer` to render the page/component and visually inspect actual desktop and mobile screenshots before closing the task.
- **Reviewer-only closure:** Flip a task from `ready-for-review` to `done` in `ledger.md` (with its commit SHA) **only** after verification passes and (for non-trivial tasks) `orch-reviewer` returns `APPROVED`.
- **Capability-first wave update:** When reporting progress to the user, lead with what the user can now do (delivered capability) rather than raw commit or line counts.
- After compaction, trust `ledger.md`, `message-board.md`, and `git log` over memory.

### Step 5: Quota Monitoring, Wind-Down, and Handoff

Re-run `bash scripts/check-usage.sh` between waves (or whenever a provider returns rate-limit warnings).

- If a provider pool gets tight, step down each task category's fallback chain in `references/model-routing.md` to a healthy provider pool.
- If overall remaining capacity in the 5-hour window is no longer enough to safely finish, verify, and commit the next wave, **immediately enter wind-down mode** instead of starting a task you cannot finish cleanly.
- Read `references/wind-down.md` and follow it to finish or revert in-flight edits, verify green tests, commit verified checkpoints, update `ledger.md`, and write `.opencode-orch/<run-id>/handoff.md`.

## Gotchas

- **Never parallelize two writers on the same file or shared glue.** Serialize shared contracts first.
- **Never skip `ledger.md` updates.** Compaction erases conversation memory; the ledger prevents re-running finished tasks.
- **Auto-detect Gemini 4 Neon:** `scripts/run-agy.sh --model auto` (or any `neon` slug) automatically uses `gemini-4-neon-*` as soon as `agy models` exposes it, falling back cleanly to `gemini-4-hydrogen-high` until then.
- **Handle missing `codexbar` gracefully.** If `codexbar` is unavailable or returns empty data, tell the user briefly and continue using the default category chains.
- **Never invert `remaining` vs. `used` quota.** Antigravity (`agy -p /usage`) reports **remaining** quota (`100%` = full/unused, `0%` = exhausted). Always read the field name and `check-usage.sh` header before deciding to wind down.

---
name: bounce-orchestration
description: >-
  Autonomous multi-provider bounce loop that keeps work running until an
  explicit end time (cutoff) by alternating between Antigravity (Gemini 4
  Neon/Hydrogen) and OpenCode (GPT-6.2 Sol) in visible Rex panes, wrapped by an
  auto-recovery watchdog and live Progress Update Server.
disable-model-invocation: true
metadata:
  opencode/autoinvoke: false
---

# Bounce Orchestration

Run an unattended multi-provider loop that bounces between Antigravity (`agy`)
and OpenCode (`opencode run`) based on live quota until a user-confirmed hard
`cutoff`. Each wave runs in a fresh session (avoiding mid-task compaction) and
coordinates through `handoff.md`, `ledger.md`, and `message-board.md`.

Invoke explicitly (`@bounce-orchestration` in OpenCode, `/bounce-orchestration`
in Antigravity) for overnight or multi-hour autonomous runs.

## Step 1: Confirm End Time and Scope

Always confirm three items with the user before generating or launching:
1. **End time (`cutoff`):** Get an explicit stop time and echo back the resolved
   local `YYYY-MM-DD HH:MM:SS` timestamp (editable live later in the dashboard).
2. **Approved scope & limits:** What is in scope and what is off-limits (pushes,
   merges to `main`, releases, destructive resets).
3. **Start mode & notifications:** Immediate start vs. `--wait-for-sol-80`, and
   whether to pass `--notify`.

## Step 2: Generate Supervisor + Watchdog

Run `scripts/generate-supervisor.sh` (pass `--help` or inspect the script header
for all tuning flags like `--wave-minutes`, `--review-every`, `--min-quota-pct`,
`--no-progress-limit`, and `--wait-for-sol-80`):

```bash
bash scripts/generate-supervisor.sh \
  --run-dir .opencode-orch/<run-id> \
  --cutoff "2026-11-26 10:00:00" \
  --project-root /path/to/project
```

This creates `run.py` (single-instance `fcntl`-locked supervisor), `watchdog.py`
(outer auto-recovery wrapper that restarts `run.py` if it exits prematurely
before cutoff), `.env`, `cutoff`, and initial `handoff.md` / `ledger.md` /
`message-board.md`. Fill in `handoff.md` using `references/handoff-template.md`.

## Step 3: Launch with Auto-Recovery & Rex Workspace

Launch via **`watchdog.py`** (not bare `run.py`) so premature crashes or
quota-read hiccups auto-recover until cutoff:

```bash
# Optional: open the full 3-tab Rex layout (Orchestrator, <Project> Audit, Subagents)
bash ~/.agents/skills/orchestrator/scripts/rex-workspace.sh init \
  --dir /path/to/project --run-dir .opencode-orch/<run-id>

# Or start watchdog directly (add --wait-for-sol-80 if an interactive lead runs first)
python3 .opencode-orch/<run-id>/watchdog.py
```

When Rex Server is reachable (automatically detected even without `REX_SESSION`),
`run.py` launches:
- A dedicated **Progress Update Server** Rex pane (live quotas, countdown,
  rendered Markdown message board, auto dark/light theme, watchdog status,
  private Tailscale Serve HTTPS, and `rex forward open` port forwarding).
- Each wave inside the **`Subagents`** Rex tab via `rex-pane-manager.py`
  (dynamic priority-weighted splits, 10-minute auto-close after finish).

## Step 4: Monitor & Control Live

- **Dashboard:** Open the local, Rex-forwarded, or Tailscale URL in
  `<run-dir>/progress-url.txt` to inspect live waves, watchdog status, and shift
  `cutoff` without restarting.
- **State files:** `status.json`, `watchdog.json`, `metrics.jsonl`,
  `supervisor.log`.
- **Early handoff / stop:** Touch `resume-now` (or click **Hand off now** in the
  dashboard) to exit `--wait-for-sol-80` early; create `complete` when all work
  is verified done; touch `stop-watchdog` to stop auto-restarts cleanly.
- **Safety rollback:** `git reset --hard bounce-backup/<run-id>` (created before
  wave 1).

## Key Gotchas

- **Quota semantics:** `agy -p /usage` reports **remaining** fraction
  (`100%` = full); `codexbar usage --format json` reports **`usedPercent`**
  (`0` = unused, `100` = exhausted, so remaining = `100 - usedPercent`). Set
  `CODEXBAR_DISABLE_KEYCHAIN_ACCESS=1` on macOS for unattended runs. See
  `references/provider-config.md` for provider details.
- **Self-contained waves:** Every wave starts with zero chat history. Keep
  `handoff.md` concise (< 2 pages) with exact paths, verified decisions, and
  verification commands (including screenshot inspection for UI work).
- **Project conventions:** Each wave reads the repo's `AGENTS.md` if present; do
  not duplicate repo rules inside the supervisor prompt.

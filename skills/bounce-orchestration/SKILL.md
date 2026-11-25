---
name: bounce-orchestration
description: >-
  Autonomous multi-provider bounce loop that keeps an orchestrator running
  overnight (or for any set duration) by alternating between Antigravity
  (Gemini 4 Hydrogen) and OpenCode (GPT-6.2 Sol) based on live quota
  availability. When one provider's 5-hour window runs out, the supervisor
  automatically switches to the other. A Python supervisor process polls
  quotas, enforces a hard time cutoff, and dispatches bounded waves with
  per-wave deadlines. Each wave reads a shared handoff file so context
  survives provider switches without losing progress.
disable-model-invocation: true
metadata:
  opencode/autoinvoke: false
---

# Bounce Orchestration

Run an unattended multi-provider orchestration loop that "bounces" between
Antigravity (`agy` with Gemini 4 Hydrogen) and OpenCode (GPT-6.2 Sol) based
on live quota. When one provider's 5-hour window runs dry, the supervisor
sleeps and retries until the other becomes available - keeping work going
continuously until a hard time cutoff.

## When to Use

Invoke explicitly (`@bounce-orchestration` in OpenCode, `/bounce-orchestration`
in Antigravity) when:
- You want overnight or long-running autonomous work.
- You want to maximize uptime across multiple provider quotas.

## How It Works

```text
┌─────────────────────────────────────┐
│          Python Supervisor          │
│  (single-instance via file lock)    │
├─────────────────────────────────────┤
│  Loop until cutoff:                 │
│    1. Poll Gemini quota (agy)       │
│    2. Poll Sol quota (openusage)    │
│    3. Dispatch a bounded wave to    │
│       whichever provider has quota  │
│    4. On wave finish, re-poll       │
│    5. If neither has quota, sleep   │
│       3 min and retry               │
│    6. Back off 5 min on failure     │
└─────────────────────────────────────┘
         ↕ Shared State ↕
   handoff.md · ledger.md · message-board.md
```

Each wave is a single `agy -p` or `opencode run` invocation with:
- A **per-wave deadline** (default 24 minutes).
- A prompt pointing at `handoff.md`, `ledger.md`, and `message-board.md`.
- Instructions to complete one bounded chunk of work, update handoff, and exit.

## Prerequisites

- `agy` CLI on `PATH` (Antigravity, for Gemini quota + waves).
- `opencode` CLI on `PATH` (OpenCode, for Sol waves).
- `openusage` CLI on `PATH` with daemon mode (`--source daemon`) for Sol quota
  checks without macOS Keychain popups.
- The orchestrator skill's `scripts/check-usage.sh` for manual quota inspection.

## Step 1: Confirm End Time and Scope

**Always ask the user for an explicit end time (cutoff) before generating or
launching the supervisor.** Never guess or assume a default cutoff.

Confirm three things up front:
1. **End time (`cutoff`):** Ask when the loop should stop (for example,
   "tomorrow at 8:00 AM" or "in 6 hours") and state the resolved local
   `YYYY-MM-DD HH:MM:SS` timestamp back to the user.
2. **Approved scope & guardrails:** What work is in scope, and what is
   off-limits (pushes, merges to `main`, releases, destructive resets).
3. **Start mode:** Immediate supervisor takeover, or `--wait-for-sol-80` if an
   interactive lead session is running first.

## Step 2: Prepare the Run Directory

Create a run directory under `.opencode-orch/` (or any project-local scratch
path). The supervisor and all waves share this directory:

```text
.opencode-orch/<run-id>/
├── run.py              # The supervisor script (generated from template)
├── .env                # Persisted generator configuration (loaded by run.py)
├── cutoff              # Single line: ISO datetime for hard stop
├── handoff.md          # Cross-provider resume state
├── ledger.md           # Task progress log
├── message-board.md    # Shared append-only coordination log
├── briefs/             # Per-task briefs (optional)
├── reports/            # Per-task evidence and logs
├── supervisor.log      # Timestamped supervisor activity
├── supervisor.lock     # File lock (prevents duplicate supervisors)
└── wave-*.log          # Raw output from each provider wave
```

## Step 3: Write the Handoff File

The handoff file is the **cross-provider resume point**. Every wave reads it on
start and updates it before exiting. Write the initial handoff with:

- The project root and branch.
- What's approved (scope, constraints, no-go areas, and confirmed cutoff).
- The first task to execute.
- Verification commands and evidence rules.

See `references/handoff-template.md` for the full template.

## Step 4: Configure and Launch the Supervisor

### Option A: Generate and run from an agent

Use `scripts/generate-supervisor.sh` with the user-confirmed `--cutoff` to
create a configured `run.py`:

```bash
bash scripts/generate-supervisor.sh \
  --run-dir .opencode-orch/<run-id> \
  --cutoff "2026-11-26 10:00:00" \
  --project-root /path/to/project \
  --gemini-model gemini-4-hydrogen-xhigh \
  --sol-model openai/gpt-6.2-sol \
  --wave-minutes 24 \
  --min-quota-pct 5
```

Then launch it in a Rex pane or background terminal:

```bash
rex run -s "$REX_SESSION" --label "Bounce Supervisor" \
  --focus=false -c "$project_dir" --keep-open -- \
  python3 .opencode-orch/<run-id>/run.py
```

### Option B: Launch from a Rex pane with an interactive lead

If an interactive agent session is already running and should lead first:

```bash
python3 .opencode-orch/<run-id>/run.py --wait-for-sol-80
```

This mode pauses the supervisor while the interactive lead works. When the
lead's OpenAI 5-hour quota hits 80% used, the supervisor touches
`handoff-requested`, gives the interactive lead 10 minutes to finish cleanly,
and then takes over automatically. The lead can also trigger handoff early by
touching a `resume-now` file.

## Step 5: Monitor

- **Supervisor log**: `tail -f .opencode-orch/<run-id>/supervisor.log`
- **Quota dashboard**: The `openusage` TUI or `bash scripts/check-usage.sh`
- **Wave logs**: Each wave writes to `wave-<timestamp>-<provider>.log`
- **Completion**: A wave that finds all work done creates a `complete` file,
  which stops the supervisor cleanly.

## Supervisor Behavior Reference

### Quota Polling

| Provider | Source | Method | Threshold |
| :--- | :--- | :--- | :--- |
| Gemini | `agy -p /usage` | `remaining_fraction` on 5h + weekly buckets | >= 5% on both |
| Sol | `openusage export --source daemon` | `rate_limit_primary.remaining` + `rate_limit_secondary.remaining` | >= 5% on both |

### Wave Lifecycle

1. **Start**: Subprocess in a new process group, stdout/stderr to wave log.
2. **Deadline**: `min(wave_minutes, cutoff - 20s)`. Wave killed on timeout.
3. **Exit check**: exit code 0 + no provider error JSON in tail -> success.
4. **Backoff**: Failed or very short (< 25s) waves trigger a 5-minute retry
   cooldown for that provider.
5. **Rotation**: After each wave, re-poll all providers in priority order.

### Provider Priority

The supervisor tries providers in order: **Gemini first, then Sol**. This is
configurable in the generated `run.py`. Gemini is preferred because:
- It runs on a separate quota pool from the interactive OpenCode session.
- Hydrogen xhigh provides strong reasoning at the cost of Gemini quota only.

### Graceful Shutdown

- **Hard cutoff**: 4 minutes before the cutoff time, the supervisor stops
  dispatching and exits.
- **SIGTERM/SIGINT**: Caught and converted to `KeyboardInterrupt`; the
  supervisor logs the stop and exits cleanly.
- **File lock**: Prevents duplicate supervisors on the same run directory.

## Customization

### Adding providers

Add a new entry to the `routes` list in `run.py` with:
1. A name string.
2. A quota-check function returning `(available: bool, detail: str)`.
3. The CLI command list for that provider.

### Changing wave duration

Pass `--wave-minutes` to `generate-supervisor.sh` or edit `BOUNCE_WAVE_SECONDS`
in `.opencode-orch/<run-id>/.env`.

### Interactive lead handoff

The `--wait-for-sol-80` mode creates a `handoff-requested` sentinel when the
threshold is hit, waits 10 minutes for the lead to finish gracefully (unless
`resume-now` is touched sooner), then takes over. The lead should watch for
`handoff-requested` and wrap up.

## Gotchas

- **Always confirm the end time first.** Never launch an unattended loop without
  an explicit user-approved cutoff timestamp.
- **Use `--source daemon` for openusage.** Direct source polls hit macOS
  Keychain and trigger security popups in unattended mode.
- **Never invert remaining vs. used.** `agy -p /usage` reports **remaining**
  fraction (100% = full). `openusage` Codex metrics report **used** and
  **remaining** as separate fields. Always read the field name.
- **Don't run two supervisors.** The file lock prevents it, and the lock is
  released automatically on process exit.
- **Wave prompts must be self-contained.** Each wave starts a fresh agent
  session with no memory of previous waves. Everything must come from the
  shared files (handoff, ledger, message board).
- **Respect the project's AGENTS.md.** The wave prompt should tell the agent
  to read it. Don't override project rules in the supervisor.

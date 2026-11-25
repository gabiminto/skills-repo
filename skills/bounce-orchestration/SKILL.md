---
name: bounce-orchestration
description: >-
  Autonomous multi-provider bounce loop that keeps an orchestrator running
  overnight (or for any set duration) by alternating between Antigravity
  (Gemini 4 Hydrogen) and OpenCode (GPT-6.2 Sol) in visible Rex panes based
  on live quota availability. Automatically opens a dedicated Progress Update
  Server Rex pane showing live usage limits, activation timers, progress
  reports, and interactive end-time (cutoff) adjustment controls.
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
┌──────────────────────────────────────────┐
│            Python Supervisor             │
│     (single-instance via file lock)      │
├──────────────────────────────────────────┤
│  On start:                               │
│    - Open Progress Server Rex pane       │
│      (usage, timers, live cutoff editor) │
│    - Create git bounce-backup ref        │
│  Loop until live cutoff (re-read dynamic)│
│    1. Poll Gemini (agy) & Sol (openusage)│
│    2. Every Nth build wave, schedule a   │
│       cross-provider QA/review wave      │
│    3. Launch wave in labeled Rex pane:   │
│       - Antigravity CLI for Gemini waves │
│       - OpenCode for GPT/Sol waves       │
│    4. Log metrics.jsonl + status.json    │
│    5. Exponential backoff on failures    │
│       (5m -> 10m -> 20m -> 30m cap)      │
│    6. Trip HALF_OPEN circuit breaker     │
│       after 3 consecutive no-progress    │
│       waves (30m cooldown, auto-recovers)│
└──────────────────────────────────────────┘
             ↕ Shared State ↕
   handoff.md · ledger.md · message-board.md
```

Each wave is a fresh `agy -p` or `opencode run` session (context reset per wave
to avoid context rot) with:
- A **per-wave deadline** (default 24 minutes).
- A prompt pointing at `handoff.md`, `ledger.md`, and `message-board.md`.
- Instructions to complete one bounded chunk of work, verify, commit, update
  handoff, and exit.

## Prerequisites

- `agy` CLI on `PATH` (Antigravity, for Gemini quota + waves).
- `opencode` CLI on `PATH` (OpenCode, for Sol waves).
- `openusage` CLI on `PATH` with daemon mode (`--source daemon`) for Sol quota
  checks without macOS Keychain popups.
- Rex terminal (optional; when `REX_SESSION` is set, wave panes and the
  Progress Update Server pane open automatically).

## Step 1: Confirm End Time and Scope

**Always ask the user for an explicit end time (cutoff) before generating or
launching the supervisor.** Never guess or assume a default cutoff.

Confirm three things up front:
1. **End time (`cutoff`):** Ask when the loop should stop (for example,
   "tomorrow at 8:00 AM" or "in 6 hours") and state the resolved local
   `YYYY-MM-DD HH:MM:SS` timestamp back to the user. (Remind the user they can
   also adjust the end time live later in the Progress Server dashboard.)
2. **Approved scope & guardrails:** What work is in scope, and what is
   off-limits (pushes, merges to `main`, releases, destructive resets).
3. **Start mode & notifications:** Immediate takeover vs. `--wait-for-sol-80`,
   and whether to enable `--notify` (macOS desktop notifications on finish or
   circuit-breaker trip).

## Step 2: Prepare the Run Directory

Create a run directory under `.opencode-orch/` (or any project-local scratch
path). The supervisor and all waves share this directory:

```text
.opencode-orch/<run-id>/
├── run.py              # The supervisor script (generated from template)
├── .env                # Persisted generator configuration (loaded by run.py)
├── cutoff              # Single line: ISO datetime for hard stop (editable live)
├── progress-url.txt    # Local URL of the Progress Update Server dashboard
├── handoff.md          # Cross-provider resume state
├── ledger.md           # Task progress log
├── message-board.md    # Shared append-only coordination log
├── status.json         # Live supervisor state snapshot (inspectable anytime)
├── metrics.jsonl       # Append-only per-wave telemetry (duration, progress, head)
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
  --min-quota-pct 5 \
  --review-every 3 \
  --no-progress-limit 3 \
  --notify
```

Then launch it in a Rex pane or background terminal:

```bash
rex run -s "$REX_SESSION" --label "Bounce Supervisor" \
  --focus=false -c "$project_dir" --keep-open -- \
  python3 .opencode-orch/<run-id>/run.py
```

When running inside Rex (`REX_SESSION` set), `run.py` automatically:
- Opens a dedicated **Progress Server** Rex pane (`Progress Server: <run-id>`)
  serving live usage limits, activation timers, progress reports, and interactive
  end-time (`cutoff`) adjustment controls (`-30m`, `+30m`, `+1h`, `+2h`, or exact
  time picker - applied live without restarting the supervisor).
- Launches each **Google Gemini** wave in a labeled **Antigravity CLI (`agy`)**
  Rex pane and each **GPT/Sol** wave in a labeled **OpenCode (`opencode run`)**
  Rex pane (`--focus=false --keep-open --wait`), teeing output to `wave-*.log`.
  Pass `--no-rex` to run headlessly without opening Rex panes.

### Option B: Launch from a Rex pane with an interactive lead

If an interactive agent session is already running and should lead first:

```bash
python3 .opencode-orch/<run-id>/run.py --wait-for-sol-80
```

This mode pauses the supervisor while the interactive lead works. When the
lead's OpenAI 5-hour quota hits 80% used, the supervisor touches
`handoff-requested`, gives the interactive lead 10 minutes to finish cleanly,
and then takes over automatically. You can also trigger handoff early from the
Progress Server dashboard (**Hand Off Now**) or by touching `resume-now`.

## Step 5: Monitor & Adjust Live

- **Progress Update Server (Rex pane + browser):** open the URL in
  `<run-dir>/progress-url.txt` (default port `8765`) for live usage bars,
  countdown to cutoff / next activation, recent waves, `handoff.md` / `ledger.md`
  / `message-board.md`, and live end-time adjustment.
- **Live status snapshot**: `cat .opencode-orch/<run-id>/status.json`
- **Per-wave metrics**: `cat .opencode-orch/<run-id>/metrics.jsonl`
- **Supervisor log**: `tail -f .opencode-orch/<run-id>/supervisor.log`
- **Safety rollback**: `git reset --hard bounce-backup/<run-id>` (created automatically at start)
- **Completion**: A wave that finds all work done creates a `complete` file,
  which stops the supervisor cleanly.

## Supervisor Behavior Reference

### Quota Polling

| Provider | Source | Method | Threshold |
| :--- | :--- | :--- | :--- |
| Gemini | `agy -p /usage` | `remaining_fraction` on 5h + weekly buckets | >= 5% on both |
| Sol | `openusage export --source daemon` | `rate_limit_primary.remaining` + `rate_limit_secondary.remaining` | >= 5% on both |

### Built-In Safeguards

1. **Cross-provider review waves (`--review-every 3`):** After every 3
   successful build waves, schedules an independent QA/review wave preferring
   the opposite provider family (Gemini builds -> Sol reviews, and vice versa)
   to catch stubbed features and blind spots. Set `--review-every 0` to disable.
2. **No-progress circuit breaker (`--no-progress-limit 3`):** Compares `git`
   state and `handoff.md` mtime before/after each wave. After 3 consecutive
   waves with zero progress, opens the circuit for a 30-minute cooldown, then
   enters `HALF_OPEN` for a single probe wave instead of permanently halting.
3. **Exponential failure backoff:** Failed or short (< 25s) waves back off
   `5m -> 10m -> 20m -> 30m` (resets on the next successful wave).
4. **Safety backup branch:** Forces a local `bounce-backup/<run-id>` ref at
   `HEAD` before wave 1 so an unattended run is always trivially reversible.
5. **Dynamic cutoff & graceful shutdown:** Re-reads `cutoff` live every cycle
   (so Progress Server edits apply immediately), stops dispatching 4 minutes
   before `cutoff`, catches `SIGTERM`/`SIGINT`, and prevents duplicate
   supervisors with an `fcntl` lock.

## Gotchas

- **Always confirm the end time first.** Never launch an unattended loop without
  an explicit user-approved cutoff timestamp.
- **Use `--source daemon` for openusage.** Direct source polls hit macOS
  Keychain and trigger security popups in unattended mode.
- **Never invert remaining vs. used.** `agy -p /usage` reports **remaining**
  fraction (100% = full). `openusage` Codex metrics report **used** and
  **remaining** as separate fields. Always read the field name.
- **Wave prompts must be self-contained.** Each wave starts a fresh agent
  session with no memory of previous waves. Everything must come from the
  shared files (handoff, ledger, message board).
- **Respect the project's AGENTS.md.** The wave prompt tells the agent to read
  it. Don't override project rules in the supervisor.

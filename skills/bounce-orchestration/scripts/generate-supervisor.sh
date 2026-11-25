#!/usr/bin/env bash
set -euo pipefail

# Generate a bounce-orchestration supervisor (run.py) in a run directory.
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
#     [--wait-for-sol-80]

RUN_DIR=""
CUTOFF=""
PROJECT_ROOT=""
GEMINI_MODEL="gemini-4-hydrogen-xhigh"
SOL_MODEL="openai/gpt-6.2-sol"
WAVE_MINUTES=24
MIN_QUOTA_PCT=5
WAIT_FLAG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run-dir)       RUN_DIR="$2"; shift 2 ;;
    --cutoff)        CUTOFF="$2"; shift 2 ;;
    --project-root)  PROJECT_ROOT="$2"; shift 2 ;;
    --gemini-model)  GEMINI_MODEL="$2"; shift 2 ;;
    --sol-model)     SOL_MODEL="$2"; shift 2 ;;
    --wave-minutes)  WAVE_MINUTES="$2"; shift 2 ;;
    --min-quota-pct) MIN_QUOTA_PCT="$2"; shift 2 ;;
    --wait-for-sol-80) WAIT_FLAG="--wait-for-sol-80"; shift ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$RUN_DIR" || -z "$CUTOFF" || -z "$PROJECT_ROOT" ]]; then
  echo "Error: --run-dir, --cutoff, and --project-root are required." >&2
  exit 2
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

# Generate the supervisor script
cat > "$RUN_DIR/run.py" << 'PYTHON_EOF'
"""Bounce orchestration supervisor: alternate between providers based on quota."""

import datetime as dt
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

RUN = Path(__file__).resolve().parent


def load_dotenv(env_path: Path) -> None:
    """Load key=value pairs from .env without overriding explicit process env."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


load_dotenv(RUN / ".env")

# --- Configuration (loaded from .env or environment overrides) ---
ROOT = Path(os.environ.get("BOUNCE_PROJECT_ROOT", str(RUN.parent.parent)))
WAVE_SECONDS = int(os.environ.get("BOUNCE_WAVE_SECONDS", "1440"))
MIN_QUOTA_PCT = int(os.environ.get("BOUNCE_MIN_QUOTA_PCT", "5"))

GEMINI_MODEL = os.environ.get("BOUNCE_GEMINI_MODEL", "gemini-4-hydrogen-xhigh")
GEMINI_EFFORT = os.environ.get("BOUNCE_GEMINI_EFFORT", "").strip()
SOL_MODEL = os.environ.get("BOUNCE_SOL_MODEL", "openai/gpt-6.2-sol")

GEMINI = ["agy", "--model", GEMINI_MODEL]
if GEMINI_EFFORT:
    GEMINI += ["--effort", GEMINI_EFFORT]
GEMINI += ["--mode", "auto", "--output-format", "stream-json", "-p"]

SOL = ["opencode", "run", "--auto", "--archived", "--model", SOL_MODEL,
       "--format", "json", "--title", "Bounce orchestration wave"]
os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{Path.home()}/.local/bin:{os.environ['PATH']}"


def log(message):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {message}"
    print(line, flush=True)
    with (RUN / "supervisor.log").open("a") as file:
        print(line, file=file)


def query(*args):
    return subprocess.check_output(args, cwd=ROOT, stderr=subprocess.DEVNULL,
                                   text=True, timeout=20)


def gemini_quota():
    """Check Gemini quota via agy. Returns (available, detail_string)."""
    raw = query("agy", "-p", "/usage", "--output-format", "json",
                "--print-timeout", "15s")
    data = json.loads(raw)
    groups = data if isinstance(data, list) else data.get("command", {}).get("data", {}).get("groups", data)
    gemini_group = None
    for group in (groups if isinstance(groups, list) else [groups]):
        if "gemini" in group.get("name", "").lower() or "gemini" in group.get("description", "").lower():
            gemini_group = group
            break
    if not gemini_group:
        rows = [row.split("\t") for row in raw.splitlines()]
        buckets = [row for row in rows if len(row) == 4 and "gemini" in row[0].lower()]
        if len(buckets) < 2:
            raise ValueError("cannot find Gemini buckets in agy output")
        usable = all(float(row[2].rstrip("%")) >= MIN_QUOTA_PCT for row in buckets)
        return usable, ", ".join(f"{row[2]} (reset {row[3]})" for row in buckets)

    buckets = gemini_group.get("buckets", [])
    if len(buckets) < 2:
        raise ValueError("expected Gemini five-hour and weekly buckets")
    usable = all(b.get("remaining_fraction", 0) * 100 >= MIN_QUOTA_PCT for b in buckets)
    detail = ", ".join(
        f"{int(b['remaining_fraction'] * 100)}% (reset {b.get('reset_time', '?')})"
        for b in buckets
    )
    return usable, detail


def sol_quota():
    """Check Sol/OpenAI quota via openusage daemon. Returns (available, detail_string)."""
    data = json.loads(query("openusage", "export", "--output", "-",
                            "--format", "json", "--source", "daemon"))
    snapshot = next(item for item in data["snapshots"] if item["provider_id"] == "codex")
    timestamp = dt.datetime.fromisoformat(snapshot["timestamp"].replace("Z", "+00:00"))
    age = (dt.datetime.now(dt.timezone.utc) - timestamp).total_seconds()
    if not -60 <= age <= 900:
        raise ValueError(f"stale Codex quota snapshot ({age:.0f}s old)")
    metrics = snapshot["metrics"]
    left = [metrics[key]["remaining"] for key in ("rate_limit_primary", "rate_limit_secondary")]
    return min(left) >= MIN_QUOTA_PCT, f"5h {left[0]}%, 7d {left[1]}%"


def check_quota(name, check_fn):
    """Wrapper that logs and catches errors."""
    try:
        available, detail = check_fn()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError,
            StopIteration, json.JSONDecodeError) as error:
        log(f"{name} quota unavailable ({type(error).__name__}); will retry")
        return False
    log(f"{name}: {detail}")
    return available


def terminate(process):
    """Terminate a process group gracefully, then forcefully."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            pass


def build_wave_prompt(deadline_time):
    """Build the prompt sent to each wave agent."""
    return (
        f"You are an autonomous orchestrator. Work in {ROOT}. "
        f"Read {RUN / 'handoff.md'}, {RUN / 'ledger.md'}, {RUN / 'message-board.md'} "
        f"and the project's AGENTS.md (if present). Lead ONE bounded wave of work; "
        f"finish and update handoff.md by {deadline_time:%H:%M:%S} local. "
        "Write the next actionable checkpoint before starting edits, update it as you go, "
        "and return promptly once the wave is complete. Do not start any new supervisor or "
        "loop script. If all approved work is exhausted, write a file named 'complete' in "
        "the run directory."
    )


def wave(name, command, cutoff):
    """Run one bounded agent wave. Returns True if it succeeded."""
    end = min(time.time() + WAVE_SECONDS, cutoff - 20)
    deadline = dt.datetime.fromtimestamp(end - 60)
    prompt = build_wave_prompt(deadline)

    log(f"Starting {name}; wave deadline {dt.datetime.fromtimestamp(end):%H:%M:%S}")
    trace = RUN / f"wave-{time.time_ns()}-{name}.log"

    with trace.open("xb") as output:
        process = subprocess.Popen(
            command + [prompt], cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT,
            start_new_session=True
        )
        try:
            status = process.wait(timeout=max(1, end - time.time()))
        except subprocess.TimeoutExpired:
            terminate(process)
            log(f"{name} timed out; killed. {trace.name}")
            return False
        finally:
            terminate(process)

    tail = trace.read_bytes()[-32000:].lower()
    if name == "gemini":
        failed = b'"status":"error"' in tail or b'"status": "error"' in tail
    else:
        failed = b'"type":"error"' in tail or b'"type": "error"' in tail

    log(f"{name} finished: exit {status}, provider error={failed}; {trace.name}")
    return status == 0 and not failed


def main():
    local_deadline = (RUN / "cutoff").read_text().strip()
    cutoff = dt.datetime.fromisoformat(local_deadline).timestamp()

    if "--wait-for-sol-80" in sys.argv and not wait_for_sol_handoff(cutoff):
        return

    retry = {}
    log(f"Supervisor started; hard cutoff {dt.datetime.fromtimestamp(cutoff):%F %T}")

    while time.time() < cutoff - 240 and not (RUN / "complete").exists():
        routes = [
            ("gemini", gemini_quota, GEMINI),
            ("sol", sol_quota, SOL),
        ]
        launched = False
        for name, check_fn, command in routes:
            if time.time() < retry.get(name, 0):
                continue
            if not check_quota(name, check_fn):
                continue
            if time.time() >= cutoff - 240:
                break

            started = time.monotonic()
            success = wave(name, command, cutoff)

            if not success or time.monotonic() - started < 25:
                retry[name] = time.time() + 300
                log(f"{name}: backing off five minutes after a failed or short wave")

            launched = True
            break

        if not launched:
            sleep_time = max(0, min(180, cutoff - 240 - time.time()))
            if sleep_time > 0:
                time.sleep(sleep_time)

    log("Supervisor finished; see handoff.md and wave logs")


def wait_for_sol_handoff(cutoff):
    """Block until the interactive Sol lead hits 80% 5h usage, then give a 10m grace window."""
    log("Workers paused while interactive lead runs (resume at 80% of OpenAI 5h quota used)")
    handoff_flag = RUN / "handoff-requested"
    grace_seconds = 600

    while time.time() < cutoff - 240:
        if (RUN / "resume-now").exists():
            log("Resuming: resume-now file detected")
            return True

        if handoff_flag.exists():
            elapsed = time.time() - handoff_flag.stat().st_mtime
            if elapsed >= grace_seconds:
                log("Resuming: 10-minute interactive lead handoff grace window elapsed")
                return True
            time.sleep(30)
            continue

        try:
            snapshot = json.loads(query("openusage", "export", "--output", "-",
                                        "--format", "json", "--source", "daemon"))
            codex = next(item for item in snapshot["snapshots"]
                         if item["provider_id"] == "codex")
            stamp = dt.datetime.fromisoformat(
                codex["timestamp"].replace("Z", "+00:00"))
            age = (dt.datetime.now(dt.timezone.utc) - stamp).total_seconds()
            used = codex["metrics"]["rate_limit_primary"]["used"]
            if -60 <= age <= 900 and used >= 80:
                handoff_flag.touch()
                log(f"OpenAI quota reached {used}% used; created handoff-requested and waiting 10m (touch resume-now to hand off immediately)")
        except (OSError, subprocess.SubprocessError, ValueError, KeyError,
                StopIteration, json.JSONDecodeError):
            pass
        time.sleep(60)
    log("Handoff window closed before the 80% trigger")
    return False


def stop(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    with (RUN / "supervisor.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another supervisor is already running on this run directory.", file=sys.stderr)
            sys.exit(1)
        try:
            main()
        except KeyboardInterrupt:
            log("Supervisor stopped manually")
PYTHON_EOF

# Inject environment-based configuration
cat > "$RUN_DIR/.env" << EOF
BOUNCE_PROJECT_ROOT=$PROJECT_ROOT
BOUNCE_WAVE_SECONDS=$((WAVE_MINUTES * 60))
BOUNCE_MIN_QUOTA_PCT=$MIN_QUOTA_PCT
BOUNCE_GEMINI_MODEL=$GEMINI_MODEL
BOUNCE_SOL_MODEL=$SOL_MODEL
EOF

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

echo "Supervisor generated at $RUN_DIR/run.py (cutoff: $CUTOFF)"
echo "Edit $RUN_DIR/handoff.md with the initial scope, then launch:"
if [[ -n "$WAIT_FLAG" ]]; then
  echo "  python3 $RUN_DIR/run.py --wait-for-sol-80"
else
  echo "  python3 $RUN_DIR/run.py"
fi

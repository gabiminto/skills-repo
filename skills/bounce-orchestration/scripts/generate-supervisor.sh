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
#     [--review-every 3] \
#     [--no-progress-limit 3] \
#     [--notify] \
#     [--wait-for-sol-80]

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
    --wait-for-sol-80)   WAIT_FLAG="--wait-for-sol-80"; shift ;;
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
REVIEW_EVERY = int(os.environ.get("BOUNCE_REVIEW_EVERY", "3"))
NO_PROGRESS_LIMIT = int(os.environ.get("BOUNCE_NO_PROGRESS_LIMIT", "3"))
CB_COOLDOWN_SECONDS = int(os.environ.get("BOUNCE_CB_COOLDOWN_SECONDS", "1800"))
NOTIFY_ENABLED = os.environ.get("BOUNCE_NOTIFY", "0") == "1"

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


def log(message: str) -> None:
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {message}"
    print(line, flush=True)
    with (RUN / "supervisor.log").open("a") as file:
        print(line, file=file)


def notify(title: str, message: str) -> None:
    """Send an optional macOS notification without failing the loop."""
    if not NOTIFY_ENABLED:
        return
    safe_title = title.replace('"', '\\"')
    safe_msg = message.replace('"', '\\"')
    try:
        subprocess.run(
            ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        pass


def query(*args) -> str:
    return subprocess.check_output(args, cwd=ROOT, stderr=subprocess.DEVNULL,
                                   text=True, timeout=20)


def git_state() -> tuple[str, str]:
    """Return (HEAD sha, working-tree porcelain status) for progress detection."""
    try:
        head = query("git", "rev-parse", "--short", "HEAD").strip()
        dirty = query("git", "status", "--porcelain").strip()
        return head, dirty
    except (OSError, subprocess.SubprocessError):
        return "no-git", ""


def create_backup_branch() -> None:
    """Create a lightweight local backup ref before the first wave."""
    branch_name = f"bounce-backup/{RUN.name}"
    try:
        subprocess.run(
            ["git", "branch", "-f", branch_name, "HEAD"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=True, timeout=10
        )
        log(f"Created safety backup ref: {branch_name}")
    except (OSError, subprocess.SubprocessError):
        log("Skipped git backup ref (not a git repo or HEAD missing)")


def write_status(state: str, **extra) -> None:
    head, _ = git_state()
    payload = {
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "state": state,
        "head": head,
        **extra,
    }
    (RUN / "status.json").write_text(json.dumps(payload, indent=2) + "\n")


def append_metric(record: dict) -> None:
    with (RUN / "metrics.jsonl").open("a") as file:
        file.write(json.dumps(record) + "\n")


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


def build_wave_prompt(deadline_time, mode: str) -> str:
    """Build the prompt sent to each wave agent (build or cross-provider review)."""
    if mode == "review":
        return (
            f"You are an independent QA and code reviewer running in {ROOT}. "
            f"Read {RUN / 'handoff.md'}, {RUN / 'ledger.md'}, {RUN / 'message-board.md'}, "
            "and recent git commits/diffs. Do NOT trust prior self-reports: run the "
            "verification commands yourself, inspect edge cases and stubbed features, "
            "and record concrete findings (severity + file:line) in message-board.md "
            f"and handoff.md by {deadline_time:%H:%M:%S} local. Only edit code for tiny "
            "critical fixes if clearly broken; otherwise queue fixes for the next build wave. "
            "Do not start any supervisor or loop script."
        )
    return (
        f"You are an autonomous orchestrator. Work in {ROOT}. "
        f"Read {RUN / 'handoff.md'}, {RUN / 'ledger.md'}, {RUN / 'message-board.md'} "
        f"and the project's AGENTS.md (if present). Lead ONE bounded wave of work; "
        f"finish, verify tests/builds, commit clean changes, and update handoff.md by "
        f"{deadline_time:%H:%M:%S} local. Keep handoff.md concise (under 2 pages). "
        "Do not start any new supervisor or loop script. If all approved work is "
        "exhausted and verified, write a file named 'complete' in the run directory."
    )


def wave(name: str, command: list[str], cutoff: float, mode: str) -> tuple[bool, float, bool, str]:
    """Run one bounded agent wave. Returns (success, duration_s, made_progress, log_name)."""
    end = min(time.time() + WAVE_SECONDS, cutoff - 20)
    deadline = dt.datetime.fromtimestamp(end - 60)
    prompt = build_wave_prompt(deadline, mode)

    before_git = git_state()
    handoff_path = RUN / "handoff.md"
    before_handoff = handoff_path.stat().st_mtime if handoff_path.exists() else 0.0

    log(f"Starting {name} ({mode}); wave deadline {dt.datetime.fromtimestamp(end):%H:%M:%S}")
    trace = RUN / f"wave-{time.time_ns()}-{name}-{mode}.log"
    started = time.monotonic()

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
            duration = round(time.monotonic() - started, 1)
            log(f"{name} ({mode}) timed out after {duration}s; killed. {trace.name}")
            return False, duration, False, trace.name
        finally:
            terminate(process)

    duration = round(time.monotonic() - started, 1)
    tail = trace.read_bytes()[-32000:].lower()
    if name == "gemini":
        failed = b'"status":"error"' in tail or b'"status": "error"' in tail
    else:
        failed = b'"type":"error"' in tail or b'"type": "error"' in tail

    after_git = git_state()
    after_handoff = handoff_path.stat().st_mtime if handoff_path.exists() else 0.0
    made_progress = (after_git != before_git) or (after_handoff != before_handoff) or (RUN / "complete").exists()

    log(f"{name} ({mode}) finished: exit {status}, error={failed}, progress={made_progress}, {duration}s; {trace.name}")
    return (status == 0 and not failed), duration, made_progress, trace.name


def main():
    local_deadline = (RUN / "cutoff").read_text().strip()
    cutoff = dt.datetime.fromisoformat(local_deadline).timestamp()

    if "--wait-for-sol-80" in sys.argv and not wait_for_sol_handoff(cutoff):
        write_status("stopped", reason="handoff_window_closed")
        return

    create_backup_branch()

    retry_until: dict[str, float] = {}
    fail_streak: dict[str, int] = {}
    wave_count = 0
    builds_since_review = 0
    last_build_provider: str | None = None
    no_progress_streak = 0

    log(f"Supervisor started; hard cutoff {dt.datetime.fromtimestamp(cutoff):%F %T}")
    write_status("running", cutoff=local_deadline, waves=0)

    while time.time() < cutoff - 240 and not (RUN / "complete").exists():
        # Decide whether this wave should be a cross-provider review pass
        mode = "review" if (REVIEW_EVERY > 0 and builds_since_review >= REVIEW_EVERY) else "build"

        routes = [
            ("gemini", gemini_quota, GEMINI),
            ("sol", sol_quota, SOL),
        ]
        # Prefer the opposite provider family for review waves when possible
        if mode == "review" and last_build_provider == "gemini":
            routes = [routes[1], routes[0]]

        launched = False
        for name, check_fn, command in routes:
            if time.time() < retry_until.get(name, 0):
                continue
            if not check_quota(name, check_fn):
                continue
            if time.time() >= cutoff - 240:
                break

            write_status("running_wave", provider=name, mode=mode, waves=wave_count)
            success, duration, made_progress, log_name = wave(name, command, cutoff, mode)
            wave_count += 1

            append_metric({
                "ts": dt.datetime.now().isoformat(timespec="seconds"),
                "wave": wave_count,
                "provider": name,
                "mode": mode,
                "success": success,
                "duration_s": duration,
                "progress": made_progress,
                "head": git_state()[0],
                "log": log_name,
            })

            if not success or duration < 25:
                streak = fail_streak.get(name, 0) + 1
                fail_streak[name] = streak
                backoff = min(1800, 300 * (2 ** (streak - 1)))
                retry_until[name] = time.time() + backoff
                log(f"{name}: exponential backoff {backoff // 60}m after failure/short wave (streak={streak})")
            else:
                fail_streak[name] = 0
                if mode == "review":
                    builds_since_review = 0
                else:
                    builds_since_review += 1
                    last_build_provider = name

            if made_progress:
                no_progress_streak = 0
            else:
                no_progress_streak += 1
                log(f"No git/handoff progress detected (streak={no_progress_streak}/{NO_PROGRESS_LIMIT})")

            if NO_PROGRESS_LIMIT > 0 and no_progress_streak >= NO_PROGRESS_LIMIT:
                cooldown = max(0, min(CB_COOLDOWN_SECONDS, cutoff - 240 - time.time()))
                log(f"Circuit breaker OPEN after {no_progress_streak} no-progress waves; cooling down {int(cooldown // 60)}m before HALF_OPEN retry")
                write_status("circuit_open", waves=wave_count, no_progress_streak=no_progress_streak)
                notify("Bounce Orchestration", f"Circuit breaker opened after {no_progress_streak} no-progress waves.")
                if cooldown > 0:
                    time.sleep(cooldown)
                no_progress_streak = max(0, NO_PROGRESS_LIMIT - 1)  # HALF_OPEN: 1 probe wave

            launched = True
            break

        if not launched:
            sleep_time = max(0, min(180, cutoff - 240 - time.time()))
            write_status("sleeping", waves=wave_count, sleep_s=int(sleep_time))
            if sleep_time > 0:
                time.sleep(sleep_time)

    final_state = "complete" if (RUN / "complete").exists() else "cutoff_reached"
    write_status(final_state, waves=wave_count, cutoff=local_deadline)
    log(f"Supervisor finished ({final_state}, {wave_count} waves); see handoff.md and metrics.jsonl")
    notify("Bounce Orchestration", f"Finished ({final_state}) after {wave_count} waves.")


def wait_for_sol_handoff(cutoff):
    """Block until the interactive Sol lead hits 80% 5h usage, then give a 10m grace window."""
    log("Workers paused while interactive lead runs (resume at 80% of OpenAI 5h quota used)")
    write_status("waiting_for_sol_80")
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
            write_status("stopped_manually")
            log("Supervisor stopped manually")
PYTHON_EOF

# Inject environment-based configuration
cat > "$RUN_DIR/.env" << EOF
BOUNCE_PROJECT_ROOT=$PROJECT_ROOT
BOUNCE_WAVE_SECONDS=$((WAVE_MINUTES * 60))
BOUNCE_MIN_QUOTA_PCT=$MIN_QUOTA_PCT
BOUNCE_REVIEW_EVERY=$REVIEW_EVERY
BOUNCE_NO_PROGRESS_LIMIT=$NO_PROGRESS_LIMIT
BOUNCE_NOTIFY=$NOTIFY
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

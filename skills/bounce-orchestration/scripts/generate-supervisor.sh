#!/usr/bin/env bash
set -euo pipefail

# Generate a bounce-orchestration supervisor (run.py) in a run directory.
# Launches each wave in a visible Rex pane when running inside Rex (OpenCode
# for GPT/Sol waves, Antigravity CLI for Google/Gemini waves), plus a dedicated
# Rex pane for the live Progress Update Server (usage limits, activation timers,
# progress report, and live cutoff adjustment).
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
#     [--no-rex] \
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
USE_REX="auto"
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
    --rex)               USE_REX="true"; shift ;;
    --no-rex)            USE_REX="false"; shift ;;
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

from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import shlex
import shutil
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
USE_REX = os.environ.get("BOUNCE_USE_REX", "auto").strip().lower()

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


def find_rex() -> str | None:
    """Locate the Rex CLI on PATH or standard macOS app paths."""
    found = shutil.which("rex")
    if found:
        return found
    candidates = [
        Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex",
        Path("/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"),
        Path("/Applications/Rex Beta.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"),
    ]
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def rex_enabled() -> tuple[bool, str | None]:
    """Return (use_rex, rex_bin_path) whenever Rex Server is reachable (even without REX_SESSION)."""
    if USE_REX == "false":
        return False, None
    rex_bin = find_rex()
    if not rex_bin:
        return False, None
    if USE_REX == "true" or os.environ.get("REX_SESSION"):
        return True, rex_bin
    for probe in ([rex_bin, "list"], [rex_bin, "session", "list"]):
        try:
            res = subprocess.run(probe, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
            if res.returncode == 0:
                return True, rex_bin
        except (OSError, subprocess.SubprocessError):
            continue
    return False, None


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
        "pid": os.getpid(),
        "state": state,
        "head": head,
        **extra,
    }
    (RUN / "status.json").write_text(json.dumps(payload, indent=2) + "\n")


def append_metric(record: dict) -> None:
    with (RUN / "metrics.jsonl").open("a") as file:
        file.write(json.dumps(record) + "\n")


def current_cutoff(fallback: float) -> float:
    """Re-read cutoff file dynamically so live edits from the progress server take effect."""
    try:
        raw = (RUN / "cutoff").read_text().strip()
        return dt.datetime.fromisoformat(raw).timestamp()
    except (OSError, ValueError):
        return fallback


def start_progress_pane() -> None:
    """Launch the Progress Update Server in its own Rex pane when available."""
    if os.environ.get("BOUNCE_PROGRESS_SERVER", "1") == "0":
        return
    if (RUN / "progress-url.txt").exists():
        return
    candidates = [
        Path.home() / ".agents/skills/orchestrator/scripts/start-progress-server.sh",
        Path.home() / ".config/opencode/skills/orchestrator/scripts/start-progress-server.sh",
        Path.home() / ".gemini/config/skills/orchestrator/scripts/start-progress-server.sh",
    ]
    for script in candidates:
        if script.is_file():
            try:
                out = subprocess.check_output(
                    ["bash", str(script), "--run-dir", str(RUN)],
                    cwd=ROOT, stderr=subprocess.DEVNULL, text=True, timeout=10
                ).strip()
                if out:
                    log(f"Progress server pane started: {out}")
            except (OSError, subprocess.SubprocessError):
                log("Could not auto-start progress server pane")
            return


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


def wave_pane_label(name: str, mode: str, wave_num: int) -> str:
    """Human-readable Rex pane label showing CLI host + model + wave."""
    if name == "gemini":
        return f"Antigravity ({GEMINI_MODEL}) W{wave_num} [{mode}]"
    return f"OpenCode ({SOL_MODEL}) W{wave_num} [{mode}]"


def wave(name: str, command: list[str], cutoff: float, mode: str, wave_num: int) -> tuple[bool, float, bool, str]:
    """Run one bounded agent wave (in a visible Rex pane when available)."""
    end = min(time.time() + WAVE_SECONDS, cutoff - 20)
    deadline = dt.datetime.fromtimestamp(end - 60)
    prompt = build_wave_prompt(deadline, mode)

    before_git = git_state()
    handoff_path = RUN / "handoff.md"
    before_handoff = handoff_path.stat().st_mtime if handoff_path.exists() else 0.0

    use_rex, rex_bin = rex_enabled()
    label = wave_pane_label(name, mode, wave_num)
    trace = RUN / f"wave-{time.time_ns()}-{name}-{mode}.log"
    trace.touch()

    log(f"Starting {name} ({mode}, rex={use_rex}); wave deadline {dt.datetime.fromtimestamp(end):%H:%M:%S}")
    started = time.monotonic()

    if use_rex and rex_bin:
        pane_mgr = next(
            (
                p for p in (
                    Path.home() / ".agents/skills/orchestrator/scripts/rex-pane-manager.py",
                    Path.home() / ".config/opencode/skills/orchestrator/scripts/rex-pane-manager.py",
                    Path.home() / ".gemini/config/skills/orchestrator/scripts/rex-pane-manager.py",
                )
                if p.is_file()
            ),
            None,
        )
        if pane_mgr is not None:
            prio = "normal" if mode == "review" else "high"
            mgr_cmd = [
                sys.executable, str(pane_mgr), "spawn",
                "--label", label,
                "--cwd", str(ROOT),
                "--priority", prio,
                "--depth", "1",
                "--run-dir", str(RUN),
                "--log", str(trace),
                "--close-after", "600",
                "--wait",
                "--",
                *(command + [prompt]),
            ]
            process = subprocess.Popen(
                mgr_cmd, cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True
            )
        else:
            inner_cmd = " ".join(shlex.quote(arg) for arg in (command + [prompt]))
            shell_cmd = (
                f"set -o pipefail; "
                f"printf '=== %s ===\\n' {shlex.quote(label)}; "
                f"{inner_cmd} 2>&1 | tee {shlex.quote(str(trace))}"
            )
            rex_cmd = [rex_bin, "run"]
            session_id = os.environ.get("REX_SESSION", "").strip()
            if session_id:
                rex_cmd += ["-s", session_id]
            rex_cmd += [
                "--label", label,
                "--focus=false",
                "-c", str(ROOT),
                "--keep-open",
                "--wait",
                "--",
                "bash", "-lc", shell_cmd,
            ]
            process = subprocess.Popen(
                rex_cmd, cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True
            )
    else:
        output_file = trace.open("wb")
        process = subprocess.Popen(
            command + [prompt], cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=output_file, stderr=subprocess.STDOUT,
            start_new_session=True
        )
        output_file.close()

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

    start_progress_pane()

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

    use_rex, _ = rex_enabled()
    log(f"Supervisor started (rex_panes={use_rex}); hard cutoff {dt.datetime.fromtimestamp(cutoff):%F %T}")
    write_status("running", cutoff=local_deadline, waves=0, rex_panes=use_rex)

    while True:
        cutoff = current_cutoff(cutoff)
        local_deadline = dt.datetime.fromtimestamp(cutoff).strftime("%Y-%m-%d %H:%M:%S")
        if time.time() >= cutoff - 240 or (RUN / "complete").exists():
            break

        mode = "review" if (REVIEW_EVERY > 0 and builds_since_review >= REVIEW_EVERY) else "build"

        routes = [
            ("gemini", gemini_quota, GEMINI),
            ("sol", sol_quota, SOL),
        ]
        if mode == "review" and last_build_provider == "gemini":
            routes = [routes[1], routes[0]]

        launched = False
        for name, check_fn, command in routes:
            if time.time() < retry_until.get(name, 0):
                continue
            if not check_quota(name, check_fn):
                continue
            cutoff = current_cutoff(cutoff)
            if time.time() >= cutoff - 240:
                break

            next_wave = wave_count + 1
            write_status("running_wave", provider=name, mode=mode, waves=wave_count, cutoff=local_deadline)
            success, duration, made_progress, log_name = wave(name, command, cutoff, mode, next_wave)
            wave_count = next_wave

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
                cutoff = current_cutoff(cutoff)
                cooldown = max(0, min(CB_COOLDOWN_SECONDS, cutoff - 240 - time.time()))
                log(f"Circuit breaker OPEN after {no_progress_streak} no-progress waves; cooling down {int(cooldown // 60)}m before HALF_OPEN retry")
                write_status("circuit_open", waves=wave_count, no_progress_streak=no_progress_streak, cutoff=local_deadline)
                notify("Bounce Orchestration", f"Circuit breaker opened after {no_progress_streak} no-progress waves.")
                if cooldown > 0:
                    time.sleep(cooldown)
                no_progress_streak = max(0, NO_PROGRESS_LIMIT - 1)

            launched = True
            break

        if not launched:
            cutoff = current_cutoff(cutoff)
            sleep_time = max(0, min(180, cutoff - 240 - time.time()))
            active_backoffs = {
                k: dt.datetime.fromtimestamp(v).strftime("%Y-%m-%d %H:%M:%S")
                for k, v in retry_until.items()
                if v > time.time()
            }
            write_status(
                "sleeping",
                waves=wave_count,
                sleep_s=int(sleep_time),
                cutoff=local_deadline,
                retry_until=active_backoffs,
            )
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

    while True:
        cutoff = current_cutoff(cutoff)
        if time.time() >= cutoff - 240:
            break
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

# Generate the outer auto-recovery watchdog (restarts run.py if it drops out before cutoff)
cat > "$RUN_DIR/watchdog.py" << 'WATCHDOG_EOF'
"""Outer watchdog that restarts run.py if it stops prematurely before cutoff."""

from __future__ import annotations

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
STOP_REQUESTED = False


def handle_stop(_signum, _frame):
    global STOP_REQUESTED
    STOP_REQUESTED = True


def log(message: str) -> None:
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} [watchdog] {message}"
    print(line, flush=True)
    with (RUN / "supervisor.log").open("a") as f:
        print(line, file=f)


def current_cutoff() -> float | None:
    try:
        raw = (RUN / "cutoff").read_text().strip()
        return dt.datetime.fromisoformat(raw).timestamp()
    except (OSError, ValueError):
        return None


def write_watchdog_state(state: str, **extra) -> None:
    payload = {
        "active": state in ("monitoring", "restarting"),
        "pid": os.getpid(),
        "state": state,
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
        **extra,
    }
    (RUN / "watchdog.json").write_text(json.dumps(payload, indent=2) + "\n")


def main() -> int:
    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)

    pass_args = [a for a in sys.argv[1:] if a != "--no-wait"]
    restarts = 0
    last_restart_at: str | None = None
    last_exit_code: int | None = None
    cooldowns = [30, 60, 120, 300]

    log("Watchdog armed: will restart run.py automatically if it exits before cutoff.")

    while not STOP_REQUESTED:
        cutoff = current_cutoff()
        if (RUN / "complete").exists():
            write_watchdog_state("stopped_complete", restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Run marked complete; watchdog exiting cleanly.")
            return 0
        if (RUN / "stop-watchdog").exists():
            write_watchdog_state("stopped_manual", restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("stop-watchdog file detected; watchdog exiting.")
            return 0
        if cutoff is not None and time.time() >= cutoff - 240:
            write_watchdog_state("stopped_cutoff", restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Hard cutoff reached; watchdog exiting cleanly.")
            return 0

        cmd = [sys.executable, str(RUN / "run.py"), *pass_args]
        proc = subprocess.Popen(cmd, cwd=str(RUN))
        write_watchdog_state(
            "monitoring",
            supervisor_pid=proc.pid,
            restarts=restarts,
            last_restart_at=last_restart_at,
            last_exit_code=last_exit_code,
            next_restart_at=None,
        )

        while proc.poll() is None:
            if STOP_REQUESTED:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                write_watchdog_state("stopped_manual", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=proc.returncode)
                log("Watchdog stopped manually.")
                return 0
            time.sleep(2)

        last_exit_code = proc.returncode
        # Check if supervisor stopped cleanly because work finished, cutoff arrived, or user stopped it
        try:
            st = json.loads((RUN / "status.json").read_text()).get("state")
        except (OSError, json.JSONDecodeError):
            st = None

        cutoff = current_cutoff()
        if (RUN / "complete").exists() or st == "complete":
            write_watchdog_state("stopped_complete", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Supervisor finished (complete); watchdog exiting.")
            return 0
        if st == "stopped_manually" or (RUN / "stop-watchdog").exists():
            write_watchdog_state("stopped_manual", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Supervisor stopped manually; watchdog exiting.")
            return 0
        if cutoff is not None and time.time() >= cutoff - 240:
            write_watchdog_state("stopped_cutoff", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Supervisor exited at cutoff; watchdog exiting.")
            return 0

        # Premature exit before cutoff! Schedule automatic restart.
        wait_s = cooldowns[min(restarts, len(cooldowns) - 1)]
        next_at = dt.datetime.fromtimestamp(time.time() + wait_s).strftime("%Y-%m-%d %H:%M:%S")
        restarts += 1
        last_restart_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log(f"Supervisor exited prematurely (code={last_exit_code}, state={st}); restarting in {wait_s}s (attempt #{restarts}).")
        write_watchdog_state(
            "restarting",
            supervisor_pid=None,
            restarts=restarts,
            last_restart_at=last_restart_at,
            last_exit_code=last_exit_code,
            next_restart_at=next_at,
        )
        # Drop --wait-for-sol-80 on subsequent restarts if handoff already happened
        if (RUN / "handoff-requested").exists() or (RUN / "resume-now").exists():
            pass_args = [a for a in pass_args if a != "--wait-for-sol-80"]

        end_wait = time.time() + wait_s
        while time.time() < end_wait and not STOP_REQUESTED:
            if (RUN / "complete").exists() or (RUN / "stop-watchdog").exists():
                break
            time.sleep(2)

    write_watchdog_state("stopped_manual", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
    return 0


if __name__ == "__main__":
    with (RUN / "watchdog.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another watchdog is already running on this run directory.", file=sys.stderr)
            sys.exit(1)
        raise SystemExit(main())
WATCHDOG_EOF

# Inject environment-based configuration (including REX_SESSION if present)
cat > "$RUN_DIR/.env" << EOF
BOUNCE_PROJECT_ROOT=$PROJECT_ROOT
BOUNCE_WAVE_SECONDS=$((WAVE_MINUTES * 60))
BOUNCE_MIN_QUOTA_PCT=$MIN_QUOTA_PCT
BOUNCE_REVIEW_EVERY=$REVIEW_EVERY
BOUNCE_NO_PROGRESS_LIMIT=$NO_PROGRESS_LIMIT
BOUNCE_NOTIFY=$NOTIFY
BOUNCE_USE_REX=$USE_REX
BOUNCE_GEMINI_MODEL=$GEMINI_MODEL
BOUNCE_SOL_MODEL=$SOL_MODEL
EOF

if [[ -n "${REX_SESSION:-}" ]]; then
  echo "REX_SESSION=$REX_SESSION" >> "$RUN_DIR/.env"
fi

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

echo "Supervisor generated at $RUN_DIR/run.py + auto-recovery $RUN_DIR/watchdog.py (cutoff: $CUTOFF, rex: $USE_REX)"
echo "Edit $RUN_DIR/handoff.md with the initial scope, then launch with auto-recovery:"
if [[ -n "$WAIT_FLAG" ]]; then
  echo "  python3 $RUN_DIR/watchdog.py --wait-for-sol-80"
else
  echo "  python3 $RUN_DIR/watchdog.py"
fi

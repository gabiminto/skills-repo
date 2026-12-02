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

# Explicit exit-code contract with watchdog.py (decouples recovery from status.json)
EXIT_CLEAN = 0          # Complete, cutoff reached, or handoff window closed
EXIT_CRASH = 1          # Unexpected failure (watchdog should restart)
EXIT_MANUAL_STOP = 2    # SIGINT / SIGTERM manual stop (watchdog must not restart)
EXIT_LOCK_HELD = 3      # Another supervisor already holds supervisor.lock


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
os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:/home/linuxbrew/.linuxbrew/bin:{Path.home()}/.local/bin:{os.environ['PATH']}"
os.environ.setdefault("CODEXBAR_DISABLE_KEYCHAIN_ACCESS", "1")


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
    if USE_REX == "true" or os.environ.get("REX_SESSION") or os.environ.get("REX_BLOCK"):
        return True, rex_bin
    for probe in ([rex_bin, "ls"], [rex_bin, "block", "ls"]):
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


def git_diff_stat() -> str:
    """Return a compact git diff --stat summary for fallback checkpoints."""
    try:
        stat = query("git", "diff", "--stat").strip()
        if not stat:
            return "no unstaged diff"
        lines = stat.splitlines()
        if len(lines) > 10:
            lines = lines[:9] + [f"... ({len(lines) - 9} more lines)"]
        return "; ".join(line.strip() for line in lines)
    except (OSError, subprocess.SubprocessError):
        return "unavailable"


def append_fallback_checkpoint(
    wave_num: int,
    name: str,
    mode: str,
    reason: str,
    duration: float,
    trace_name: str,
) -> None:
    """Record a factual fallback note in handoff.md when a wave exits without updating it."""
    head, dirty = git_state()
    dirty_count = len(dirty.splitlines()) if dirty else 0
    repo_summary = f"HEAD `{head}`, {'clean' if dirty_count == 0 else f'{dirty_count} modified/untracked path(s)'}"
    diff_summary = git_diff_stat()
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = (
        f"\n## Supervisor Fallback Checkpoint (W{wave_num} · {stamp})\n\n"
        f"- **Wave:** W{wave_num} (`{name}` / `{mode}`) ended via `{reason}` after {duration}s (`{trace_name}`) without updating `handoff.md`.\n"
        f"- **Repo state:** {repo_summary}.\n"
        f"- **Diff stat:** {diff_summary}.\n"
    )
    try:
        with (RUN / "handoff.md").open("a") as f:
            f.write(entry)
    except OSError:
        pass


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


def _codexbar_codex_usage() -> dict:
    raw = query("codexbar", "usage", "--provider", "codex", "--format", "json")
    parsed = json.loads(raw)
    items = parsed if isinstance(parsed, list) else [parsed]
    entry = next(item for item in items if isinstance(item, dict) and item.get("provider") == "codex")
    return entry["usage"]


def sol_quota():
    """Check Sol/OpenAI quota live via codexbar CLI. Returns (available, detail_string)."""
    usage = _codexbar_codex_usage()
    rem_5h = round(100.0 - float(usage["primary"]["usedPercent"]), 1)
    rem_7d = round(100.0 - float(usage["secondary"]["usedPercent"]), 1)
    return min(rem_5h, rem_7d) >= MIN_QUOTA_PCT, f"5h {rem_5h:.0f}% left, 7d {rem_7d:.0f}% left"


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


def consume_delayed_requests(viewer: str) -> bool:
    """Mark unread delayed requests as viewed (one-way user receipt) and write model inbox."""
    req_path = RUN / "delayed-requests.json"
    inbox_path = RUN / "pending-user-requests.md"
    if not req_path.is_file():
        return False
    try:
        data = json.loads(req_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    items = data.get("requests")
    if not isinstance(items, list):
        return False

    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    changed = False
    for it in items:
        if it.get("status") == "pending" and it.get("viewed_at") is None:
            it["status"] = "viewed"
            it["viewed_at"] = now
            it["viewed_by"] = viewer
            changed = True
    if changed:
        tmp = req_path.with_suffix(f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps({"version": 1, "requests": items}, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, req_path)

    active = [it for it in items if it.get("status") != "completed"]
    if not active:
        if inbox_path.exists():
            try:
                inbox_path.unlink()
            except OSError:
                pass
        return False

    local_url = ""
    if (RUN / "progress-url.txt").is_file():
        first = (RUN / "progress-url.txt").read_text(encoding="utf-8").splitlines()[:1]
        if first:
            local_url = first[0].strip()

    # Intentionally omit viewed_at / viewed_by so read receipts stay one-way (user-only)
    lines = [
        "# Pending User Requests",
        "",
        "Read and employ these user requests immediately before other backlog work.",
        "",
    ]
    if local_url:
        lines.append(
            f"**First, acknowledge reading immediately:** "
            f"`curl -sS -X POST {local_url}/api/requests/mark-read "
            f"-H 'Content-Type: application/json' -d '{json.dumps({'viewer': viewer})}'`"
        )
        lines.append("")
    for it in active:
        mode = it.get("response_mode") or "reply"
        mode_note = (
            "Respond back with a concise reply when resolving."
            if mode == "reply"
            else "Mark complete only (no reply message required)."
        )
        lines.append(f"## Request `{it['id']}`")
        lines.append(f"- **Mode:** `{mode}` — {mode_note}")
        lines.append(f"- **Instruction:** {str(it.get('text', '')).strip()}")
        if local_url:
            lines.append(
                f"- **Mark read command (run before working):** `curl -sS -X POST {local_url}/api/requests/{it['id']}/read "
                f"-H 'Content-Type: application/json' -d '{json.dumps({'viewer': viewer})}'`"
            )
            payload = (
                json.dumps({"response": "<concise reply>", "responder": viewer})
                if mode == "reply"
                else json.dumps({"responder": viewer})
            )
            lines.append(
                f"- **Resolve command:** `curl -sS -X POST {local_url}/api/requests/{it['id']}/resolve "
                f"-H 'Content-Type: application/json' -d '{payload}'`"
            )
        lines.append("")
    inbox_path.write_text("\n".join(lines), encoding="utf-8")
    log(f"Loaded {len(active)} pending user request(s) for {viewer}")
    return True


def build_wave_prompt(deadline_time, mode: str, has_user_requests: bool = False) -> str:
    """Build the prompt sent to each wave agent (build or cross-provider review)."""
    req_prefix = (
        f"PRIORITY: Read {RUN / 'pending-user-requests.md'} immediately, employ every "
        "queued user request right away, and resolve each request using its listed "
        "resolve command (replying or marking complete per its mode). "
        if has_user_requests else ""
    )
    if mode == "review":
        return (
            f"{req_prefix}You are an independent QA and code reviewer running in {ROOT}. "
            f"Read {RUN / 'handoff.md'}, {RUN / 'ledger.md'}, {RUN / 'message-board.md'}, "
            "and recent git commits/diffs. Do NOT trust prior self-reports: run the "
            "verification commands yourself, inspect edge cases and stubbed features, "
            "and record concrete findings (severity + file:line) in message-board.md "
            f"and handoff.md by {deadline_time:%H:%M:%S} local. Only edit code for tiny "
            "critical fixes if clearly broken; otherwise queue fixes for the next build wave. "
            "Do not start any supervisor or loop script."
        )
    return (
        f"{req_prefix}You are an autonomous orchestrator. Work in {ROOT}. "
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


def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


def wave(name: str, command: list[str], cutoff: float, mode: str, wave_num: int) -> tuple[bool, float, bool, str]:
    """Run one bounded agent wave, polling live cutoff every 10s so deadline edits preempt it."""
    wave_cap = time.time() + WAVE_SECONDS
    initial_end = min(wave_cap, cutoff - 20)
    deadline = dt.datetime.fromtimestamp(initial_end - 60)
    has_user_requests = consume_delayed_requests(f"{name} (W{wave_num})")
    prompt = build_wave_prompt(deadline, mode, has_user_requests=has_user_requests)

    before_git = git_state()
    handoff_path = RUN / "handoff.md"
    board_path = RUN / "message-board.md"
    before_handoff = _mtime(handoff_path)
    before_board = _mtime(board_path)

    use_rex, rex_bin = rex_enabled()
    label = wave_pane_label(name, mode, wave_num)
    trace = RUN / f"wave-{time.time_ns()}-{name}-{mode}.log"
    trace.touch()

    log(f"Starting {name} ({mode}, rex={use_rex}); wave deadline {dt.datetime.fromtimestamp(initial_end):%H:%M:%S}")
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

    status: int | None = None
    timeout_reason: str | None = None
    try:
        while True:
            live_cutoff = current_cutoff(cutoff)
            effective_end = min(wave_cap, live_cutoff - 20)
            remaining = effective_end - time.time()
            if remaining <= 0:
                timeout_reason = "cutoff_reached" if (live_cutoff - 20) <= wave_cap else "wave_timeout"
                break
            try:
                status = process.wait(timeout=min(10.0, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        terminate(process)

    duration = round(time.monotonic() - started, 1)
    after_git = git_state()
    after_handoff = _mtime(handoff_path)
    after_board = _mtime(board_path)

    if timeout_reason is not None:
        log(f"{name} ({mode}) stopped ({timeout_reason}) after {duration}s; killed. {trace.name}")
        if after_handoff == before_handoff:
            append_fallback_checkpoint(wave_num, name, mode, timeout_reason, duration, trace.name)
        made_progress = (after_git != before_git) or (RUN / "complete").exists()
        return False, duration, made_progress, trace.name

    tail = trace.read_bytes()[-32000:].lower()
    if name == "gemini":
        failed = b'"status":"error"' in tail or b'"status": "error"' in tail
    else:
        failed = b'"type":"error"' in tail or b'"type": "error"' in tail

    ok = (status == 0 and not failed)
    if not ok and after_handoff == before_handoff:
        append_fallback_checkpoint(wave_num, name, mode, f"exit_{status}", duration, trace.name)

    if mode == "review":
        made_progress = (
            (after_git != before_git)
            or (after_handoff != before_handoff)
            or (after_board != before_board)
            or (RUN / "complete").exists()
        )
    else:
        # Build waves must move git state (or mark complete) to count as progress
        made_progress = (after_git != before_git) or (RUN / "complete").exists()

    log(f"{name} ({mode}) finished: exit {status}, error={failed}, progress={made_progress}, {duration}s; {trace.name}")
    return ok, duration, made_progress, trace.name


def main() -> int:
    local_deadline = (RUN / "cutoff").read_text().strip()
    cutoff = dt.datetime.fromisoformat(local_deadline).timestamp()

    start_progress_pane()

    if "--wait-for-sol-80" in sys.argv and not wait_for_sol_handoff(cutoff):
        write_status("stopped", reason="handoff_window_closed")
        return EXIT_CLEAN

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
                log(f"No git progress detected (streak={no_progress_streak}/{NO_PROGRESS_LIMIT})")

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
    return EXIT_CLEAN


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
            usage = _codexbar_codex_usage()
            used = float(usage["primary"]["usedPercent"])
            if used >= 80:
                handoff_flag.touch()
                log(f"OpenAI quota reached {used:.0f}% used; created handoff-requested and waiting 10m (touch resume-now to hand off immediately)")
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
            sys.exit(EXIT_LOCK_HELD)
        try:
            sys.exit(main())
        except KeyboardInterrupt:
            write_status("stopped_manually")
            log("Supervisor stopped manually")
            sys.exit(EXIT_MANUAL_STOP)

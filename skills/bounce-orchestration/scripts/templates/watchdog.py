"""Outer watchdog that restarts run.py if it stops prematurely before cutoff.

Uses run.py's POSIX exit-code contract instead of reading status.json:
  0 = clean finish (complete, cutoff reached, or handoff window closed)
  2 = manual stop (SIGINT / SIGTERM)
  3 = lock already held by another supervisor
  other = crash -> schedule automatic restart
"""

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

EXIT_CLEAN = 0
EXIT_MANUAL_STOP = 2
EXIT_LOCK_HELD = 3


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
        cutoff = current_cutoff()

        if last_exit_code == EXIT_CLEAN or (RUN / "complete").exists():
            final_state = "stopped_complete" if (RUN / "complete").exists() else "stopped_cutoff"
            write_watchdog_state(final_state, supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log(f"Supervisor finished cleanly (exit={last_exit_code}, state={final_state}); watchdog exiting.")
            return 0
        if last_exit_code == EXIT_MANUAL_STOP or (RUN / "stop-watchdog").exists():
            write_watchdog_state("stopped_manual", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log(f"Supervisor stopped manually (exit={last_exit_code}); watchdog exiting.")
            return 0
        if last_exit_code == EXIT_LOCK_HELD:
            write_watchdog_state("stopped_lock_conflict", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Another supervisor already holds supervisor.lock; watchdog exiting.")
            return 1
        if cutoff is not None and time.time() >= cutoff - 240:
            write_watchdog_state("stopped_cutoff", supervisor_pid=None, restarts=restarts, last_restart_at=last_restart_at, last_exit_code=last_exit_code)
            log("Supervisor exited at cutoff; watchdog exiting.")
            return 0

        # Premature exit before cutoff -> schedule automatic restart
        wait_s = cooldowns[min(restarts, len(cooldowns) - 1)]
        next_at = dt.datetime.fromtimestamp(time.time() + wait_s).strftime("%Y-%m-%d %H:%M:%S")
        restarts += 1
        last_restart_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log(f"Supervisor exited prematurely (code={last_exit_code}); restarting in {wait_s}s (attempt #{restarts}).")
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
            live_cutoff = current_cutoff()
            if live_cutoff is not None and time.time() >= live_cutoff - 240:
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

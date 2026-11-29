#!/usr/bin/env python3
"""Zero-dependency Progress Update Server for Orchestrator & Bounce Orchestration.

Serves a live auto-refreshing dashboard + JSON API with:
- Automatic OS dark/light theme sync (plus Auto / Light / Dark toggle)
- Live provider usage limits (Antigravity `agy -p /usage` & CodexBar CLI)
- Activation timers, hard cutoff countdown, and live end-time editor
- Auto-recovery / Watchdog status view (watchdog.json + live PID liveness + provider retry backoffs)
- Proper Markdown rendering for message-board.md, handoff.md, and ledger.md
- Verbose, timestamped CLI telemetry output for Rex panes
- Private Tailscale Serve HTTPS proxy + Rex port forwarding support

Usage:
  python3 progress-server.py --run-dir .opencode-orch/<run-id> [--host 127.0.0.1] [--port 8765]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:/home/linuxbrew/.linuxbrew/bin:{Path.home()}/.local/bin:{Path.home()}/.opencode/bin:{os.environ.get('PATH', '')}"
os.environ.setdefault("CODEXBAR_DISABLE_KEYCHAIN_ACCESS", "1")

USAGE_CACHE: dict = {
    "updated_at": None,
    "antigravity": {"status": "loading"},
    "codexbar": {"status": "loading"},
}
USAGE_LOCK = threading.Lock()
SERVER_META: dict = {
    "local_url": None,
    "localhost_url": None,
    "tailscale_url": None,
    "rex_forward_cmd": None,
    "verbose": True,
    "log_http": False,
}


def cli_log(tag: str, message: str) -> None:
    """Print a timestamped telemetry line to the CLI/Rex pane."""
    if not SERVER_META.get("verbose", True):
        return
    ts = dt.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{tag:<6}] {message}", flush=True)


def fmt_duration_short(sec: int | None) -> str:
    if sec is None:
        return "n/a"
    sign = "-" if sec < 0 else ""
    sec = abs(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{sign}{h}h {m:02d}m {s:02d}s" if h else f"{sign}{m}m {s:02d}s"


def project_root(run_dir: Path) -> Path:
    # Bounce runs can live outside the checkout. Read only the project path.
    for line in read_text_safe(run_dir / ".env").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "BOUNCE_PROJECT_ROOT" and value.strip():
            return Path(value.strip().strip("\"'")).expanduser()
    return run_dir.parent.parent


@lru_cache(maxsize=256)
def git_commit_subject(root: Path, head: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{4,64}", head):
        return ""
    try:
        result = subprocess.run(
            ["git", "show", "-s", "--format=%s", "--end-of-options", head],
            cwd=root, capture_output=True, text=True, errors="replace", timeout=1,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return clean_subject(result.stdout) if result.returncode == 0 else ""


def clean_subject(subject: str) -> str:
    return "".join(char for char in subject if char.isprintable()).strip()[:500]


def timestamp_iso(value: object) -> str:
    if not isinstance(value, str):
        return ""
    try:
        return dt.datetime.fromisoformat(value).astimezone(dt.timezone.utc).isoformat(timespec="milliseconds")
    except (ValueError, OverflowError, OSError):
        return ""


def wave_metrics(run_dir: Path, limit: int, *, newest_first: bool = False) -> list[dict]:
    root = project_root(run_dir)
    records = read_jsonl_safe(run_dir / "metrics.jsonl", limit=None if newest_first else limit)
    if newest_first:
        for wave in records:
            wave["ts_iso"] = timestamp_iso(wave.get("ts"))
        # Ties keep the last appended record first, even across run restarts.
        records = sorted(
            reversed(records), key=lambda wave: wave["ts_iso"], reverse=True,
        )[:limit]
    for wave in records:
        subject = clean_subject(str(wave.get("commit_subject") or ""))
        wave["commit_subject"] = subject or git_commit_subject(root, str(wave.get("head") or ""))
    return records


def wave_key(wave: dict) -> tuple:
    return tuple(str(wave.get(field, "")) for field in ("ts", "log", "wave"))


def supervisor_log(run_dir: Path, metrics: list[dict]) -> str:
    log = read_text_safe(run_dir / "supervisor.log", 12000)
    summaries = {
        str(wave["log"]): f"{wave.get('head', '')} {wave['commit_subject']}".strip()
        for wave in metrics if wave.get("log") and wave["commit_subject"]
    }

    def annotate(match: re.Match) -> str:
        line, trace = match.groups()
        return f"{line} — {summaries[trace]}" if trace in summaries else line

    return re.sub(r"(?m)^([^\r\n]*;[ \t]+(wave-[\w.-]+\.log))$", annotate, log)


LOG_TIMESTAMP = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?"
)
LOG_DEADLINE = re.compile(r"(wave deadline )(\d{2}:\d{2}:\d{2})\b")


def normalize_log_times(log: str) -> str:
    def normalize_line(line: str) -> str:
        prefix = LOG_TIMESTAMP.match(line)
        if prefix:
            try:
                started = dt.datetime.fromisoformat(prefix[0])
                line = LOG_DEADLINE.sub(lambda match: log_deadline(started, match), line)
            except ValueError:
                pass
        return LOG_TIMESTAMP.sub(lambda match: timestamp_iso(match[0]) or match[0], line)

    return "\n".join(map(normalize_line, log.split("\n")))


def log_deadline(started: dt.datetime, match: re.Match) -> str:
    target = dt.datetime.combine(started.date(), dt.time.fromisoformat(match[2]), started.tzinfo)
    if target < started:
        target += dt.timedelta(days=1)
    return match[1] + target.isoformat()


def pid_alive(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def summarize_usage(agy_data: dict, cb_data: dict) -> str:
    parts: list[str] = []
    if agy_data.get("status") == "ok" and isinstance(agy_data.get("groups"), list):
        buckets = []
        for g in agy_data["groups"]:
            gname = g.get("name") or "pool"
            for b in g.get("buckets", []):
                pct = int(round((b.get("remaining_fraction") or 0) * 100))
                win = b.get("window") or b.get("label") or "bucket"
                rst = f" reset {b['reset_time']}" if b.get("reset_time") else ""
                buckets.append(f"{gname}/{win}={pct}%{rst}")
        parts.append("Antigravity: " + (", ".join(buckets) if buckets else "ok (no buckets)"))
    else:
        reason = f" ({agy_data['reason']})" if agy_data.get("reason") else ""
        parts.append(f"Antigravity: {agy_data.get('status', 'n/a')}{reason}")

    if cb_data.get("status") == "ok" and isinstance(cb_data.get("providers"), list):
        snaps = []
        for p in cb_data["providers"]:
            p_rem = (p.get("primary") or {}).get("remaining")
            s_rem = (p.get("secondary") or {}).get("remaining")
            if p_rem is not None or s_rem is not None:
                snaps.append(f"{p.get('provider', 'provider')} 5h={p_rem if p_rem is not None else '?'}% 7d={s_rem if s_rem is not None else '?'}%")
        parts.append("CodexBar: " + (", ".join(snaps) if snaps else "ok (no limits)"))
    else:
        reason = f" ({cb_data['reason']})" if cb_data.get("reason") else ""
        parts.append(f"CodexBar: {cb_data.get('status', 'n/a')}{reason}")

    return " | ".join(parts)


def read_text_safe(path: Path, max_bytes: int = 32000) -> str:
    if not path.exists():
        return ""
    try:
        data = path.read_bytes()
        if len(data) > max_bytes:
            return "... (truncated)\n" + data[-max_bytes:].decode("utf-8", errors="replace")
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def read_json_safe(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def read_jsonl_safe(path: Path, limit: int | None = 30) -> list[dict]:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    if limit is not None:
        lines = lines[-limit:]
    rows = []
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def _parse_codexbar_window(win: dict | None) -> dict | None:
    if not isinstance(win, dict) or win.get("usedPercent") is None:
        return None
    used = float(win["usedPercent"])
    return {
        "remaining": max(0, min(100, round(100.0 - used))),
        "used": round(used, 1),
        "resets_at": win.get("resetsAt") or "",
        "window_minutes": win.get("windowMinutes"),
    }


def poll_usage_once() -> None:
    """Refresh Antigravity and CodexBar live quota snapshots without blocking HTTP."""
    agy_data: dict = {"status": "unavailable"}
    try:
        raw = subprocess.check_output(
            ["agy", "-p", "/usage", "--output-format", "json", "--print-timeout", "18s"],
            stderr=subprocess.DEVNULL, text=True, timeout=22
        )
        parsed = json.loads(raw)
        groups = parsed if isinstance(parsed, list) else parsed.get("command", {}).get("data", {}).get("groups", parsed)
        agy_data = {"status": "ok", "groups": groups}
    except FileNotFoundError:
        agy_data = {"status": "unavailable", "reason": "agy not on PATH"}
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError) as exc:
        agy_data = {"status": "error", "reason": type(exc).__name__}

    cb_data: dict = {"status": "unavailable"}
    try:
        raw = subprocess.check_output(
            ["codexbar", "usage", "--format", "json"],
            stderr=subprocess.DEVNULL, text=True, timeout=25
        )
        parsed = json.loads(raw)
        items = parsed if isinstance(parsed, list) else [parsed]
        providers = []
        for item in items:
            if not isinstance(item, dict):
                continue
            usage = item.get("usage") or {}
            primary = _parse_codexbar_window(usage.get("primary"))
            secondary = _parse_codexbar_window(usage.get("secondary"))
            if primary is not None or secondary is not None:
                providers.append({
                    "provider": item.get("provider") or "provider",
                    "source": item.get("source") or "",
                    "primary": primary,
                    "secondary": secondary,
                    "updated_at": usage.get("updatedAt") or "",
                })
        cb_data = {"status": "ok", "providers": providers}
    except FileNotFoundError:
        cb_data = {"status": "unavailable", "reason": "codexbar not on PATH"}
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError, ValueError) as exc:
        cb_data = {"status": "error", "reason": type(exc).__name__}

    with USAGE_LOCK:
        USAGE_CACHE["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
        USAGE_CACHE["antigravity"] = agy_data
        USAGE_CACHE["codexbar"] = cb_data

    cli_log("usage", summarize_usage(agy_data, cb_data))


def usage_poller_loop(interval_s: int = 60) -> None:
    while True:
        poll_usage_once()
        time.sleep(interval_s)


def get_watchdog_info(run_dir: Path, status: dict) -> dict:
    raw = read_json_safe(run_dir / "watchdog.json")
    has_script = (run_dir / "watchdog.py").is_file()
    wd_pid = raw.get("pid")
    sup_pid = raw.get("supervisor_pid") or status.get("pid")
    wd_alive = pid_alive(wd_pid)
    sup_alive = pid_alive(sup_pid)
    return {
        "script_present": has_script,
        "armed": bool(raw.get("active")) and wd_alive,
        "watchdog_alive": wd_alive,
        "supervisor_alive": sup_alive,
        "state": raw.get("state") or ("armed" if wd_alive else "inactive"),
        "restarts": raw.get("restarts", 0),
        "last_restart_at": raw.get("last_restart_at"),
        "next_restart_at": raw.get("next_restart_at"),
        "last_exit_code": raw.get("last_exit_code"),
        "retry_until": status.get("retry_until") or {},
    }


def state_watcher_loop(run_dir: Path, interval_s: int = 5) -> None:
    """Watch status.json, watchdog.json, metrics.jsonl, and run flags for CLI logs."""
    last_state_sig: tuple | None = None
    last_wd_sig: tuple | None = None
    seen_waves = {wave_key(w) for w in read_jsonl_safe(run_dir / "metrics.jsonl", limit=200)}
    last_flags: tuple[bool, bool, bool] | None = None

    while True:
        status = read_json_safe(run_dir / "status.json")
        cutoff = get_cutoff_info(run_dir)
        state_sig = (
            status.get("state"),
            status.get("provider"),
            status.get("mode"),
            status.get("waves"),
            status.get("sleep_s"),
            status.get("no_progress_streak"),
            status.get("head"),
        )
        if state_sig != last_state_sig:
            if any(v is not None for v in state_sig):
                st = status.get("state") or "unknown"
                prov = f" provider={status['provider']}" if status.get("provider") else ""
                mode = f" mode={status['mode']}" if status.get("mode") else ""
                waves = f" waves={status['waves']}" if status.get("waves") is not None else ""
                sleep_s = f" next_poll={fmt_duration_short(status['sleep_s'])}" if status.get("sleep_s") else ""
                head = f" head={status['head']}" if status.get("head") else ""
                rem = f" cutoff_left={fmt_duration_short(cutoff['remaining_seconds'])}" if cutoff.get("exists") else ""
                cli_log("state", f"{st}{prov}{mode}{waves}{sleep_s}{head}{rem}")
            last_state_sig = state_sig

        wd = get_watchdog_info(run_dir, status)
        wd_sig = (wd["armed"], wd["state"], wd["restarts"], wd["next_restart_at"])
        if wd_sig != last_wd_sig and (wd["armed"] or wd["restarts"] > 0):
            nxt = f" next_restart={wd['next_restart_at']}" if wd["next_restart_at"] else ""
            cli_log("watch", f"state={wd['state']} armed={wd['armed']} restarts={wd['restarts']}{nxt}")
        last_wd_sig = wd_sig

        metrics = wave_metrics(run_dir, limit=200)
        for w in metrics:
            if wave_key(w) in seen_waves:
                continue
            outcome = "OK" if w.get("success") else "FAIL"
            prog = "yes" if w.get("progress") else "no"
            cli_log(
                "wave",
                f"#{w.get('wave')} {w.get('provider')} [{w.get('mode')}] "
                f"result={outcome} progress={prog} duration={w.get('duration_s')}s "
                f"head={w.get('head', 'n/a')} {w['commit_subject']}".rstrip()
            )
        if metrics:
            seen_waves = {wave_key(w) for w in metrics}

        flags = (
            (run_dir / "complete").exists(),
            (run_dir / "handoff-requested").exists(),
            (run_dir / "resume-now").exists(),
        )
        if last_flags is not None and flags != last_flags:
            if flags[0] and not last_flags[0]:
                cli_log("flag", "Run marked complete (complete file detected).")
            if flags[1] and not last_flags[1]:
                cli_log("flag", "Handoff requested (handoff-requested file detected).")
            if flags[2] and not last_flags[2]:
                cli_log("flag", "Immediate handoff signaled (resume-now file detected).")
        last_flags = flags

        time.sleep(interval_s)


def get_cutoff_info(run_dir: Path) -> dict:
    cutoff_path = run_dir / "cutoff"
    if not cutoff_path.exists():
        return {"exists": False, "cutoff": None, "remaining_seconds": None}
    raw = cutoff_path.read_text().strip()
    try:
        target = dt.datetime.fromisoformat(raw)
        rem = int(target.timestamp() - dt.datetime.now().timestamp())
        return {
            "exists": True,
            "cutoff": target.strftime("%Y-%m-%d %H:%M:%S"),
            "cutoff_iso": timestamp_iso(raw),
            "remaining_seconds": rem,
        }
    except ValueError:
        return {"exists": True, "cutoff": raw, "remaining_seconds": None}


def update_cutoff(run_dir: Path, new_cutoff_iso: str | None = None, delta_minutes: int | None = None) -> dict:
    cutoff_path = run_dir / "cutoff"
    now = dt.datetime.now()
    if new_cutoff_iso:
        cleaned = new_cutoff_iso.strip().replace("T", " ")
        if len(cleaned) == 16:
            cleaned += ":00"
        target = dt.datetime.fromisoformat(cleaned)
        if target.tzinfo is not None:
            target = target.astimezone().replace(tzinfo=None)
    elif delta_minutes is not None:
        base = now
        if cutoff_path.exists():
            try:
                base = dt.datetime.fromisoformat(cutoff_path.read_text().strip())
            except ValueError:
                base = now
        target = base + dt.timedelta(minutes=delta_minutes)
    else:
        raise ValueError("Provide cutoff or delta_minutes")

    formatted = target.strftime("%Y-%m-%d %H:%M:%S")
    cutoff_path.write_text(formatted + "\n")

    log_path = run_dir / "supervisor.log"
    try:
        with log_path.open("a") as f:
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} Cutoff updated via progress server -> {formatted}\n")
    except OSError:
        pass

    return get_cutoff_info(run_dir)


def build_state_payload(run_dir: Path) -> dict:
    with USAGE_LOCK:
        usage_copy = json.loads(json.dumps(USAGE_CACHE))
    usage_copy["updated_at"] = timestamp_iso(usage_copy.get("updated_at"))
    status = read_json_safe(run_dir / "status.json")
    status["updated_at_iso"] = timestamp_iso(status.get("updated_at"))
    metrics = wave_metrics(run_dir, limit=30, newest_first=True)
    watchdog = get_watchdog_info(run_dir, status)
    for key in ("next_restart_at", "last_restart_at"):
        watchdog[key] = timestamp_iso(watchdog.get(key))
    watchdog["retry_until"] = {
        name: timestamp_iso(value) for name, value in watchdog["retry_until"].items()
    }
    return {
        "now": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "localhost_url": SERVER_META.get("localhost_url"),
        "tailscale_url": SERVER_META.get("tailscale_url"),
        "rex_forward_cmd": SERVER_META.get("rex_forward_cmd"),
        "cutoff": get_cutoff_info(run_dir),
        "status": status,
        "watchdog": watchdog,
        "metrics": metrics,
        "usage": usage_copy,
        "complete": (run_dir / "complete").exists(),
        "handoff_requested": (run_dir / "handoff-requested").exists(),
        "resume_now": (run_dir / "resume-now").exists(),
        "ledger": read_text_safe(run_dir / "ledger.md", 16000),
        "handoff": read_text_safe(run_dir / "handoff.md", 16000),
        "message_board": read_text_safe(run_dir / "message-board.md", 16000),
        "supervisor_log": normalize_log_times(supervisor_log(run_dir, metrics)),
    }


DASHBOARD_HTML = r"""<!doctype html>
<html lang="en" data-theme="auto">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<meta name="theme-color" content="#f6f7f9" media="(prefers-color-scheme: light)" />
<meta name="theme-color" content="#0b0f14" media="(prefers-color-scheme: dark)" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="default" />
<title>Orchestrator Progress</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet" />
<style>
  :root {
    color-scheme: light dark;
    --bg: #f6f7f9;
    --surface: #ffffff;
    --surface-inset: #eef1f5;
    --border: rgba(15, 23, 42, 0.11);
    --border-strong: rgba(15, 23, 42, 0.22);
    --text: #111827;
    --muted: #526071;
    --accent: #1d4ed8;
    --accent-soft: rgba(29, 78, 216, 0.09);
    --ok: #047857;
    --ok-soft: rgba(4, 120, 87, 0.10);
    --warn: #b45309;
    --warn-soft: rgba(180, 83, 9, 0.11);
    --err: #b91c1c;
    --err-soft: rgba(185, 28, 28, 0.10);

    --font-sans: 'Plus Jakarta Sans', ui-sans-serif, system-ui, -apple-system, sans-serif;
    --font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;

    --text-heading: 1.0625rem;
    --text-body: 0.9375rem;
    --text-sm: 0.8125rem;
  }

  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #0b0f14;
      --surface: #121821;
      --surface-inset: #0e131b;
      --border: rgba(226, 232, 240, 0.11);
      --border-strong: rgba(226, 232, 240, 0.24);
      --text: #eef2f6;
      --muted: #93a1b5;
      --accent: #60a5fa;
      --accent-soft: rgba(96, 165, 250, 0.14);
      --ok: #34d399;
      --ok-soft: rgba(52, 211, 153, 0.14);
      --warn: #fbbf24;
      --warn-soft: rgba(251, 191, 36, 0.14);
      --err: #f87171;
      --err-soft: rgba(248, 113, 113, 0.14);
    }
  }

  :root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #0b0f14;
    --surface: #121821;
    --surface-inset: #0e131b;
    --border: rgba(226, 232, 240, 0.11);
    --border-strong: rgba(226, 232, 240, 0.24);
    --text: #eef2f6;
    --muted: #93a1b5;
    --accent: #60a5fa;
    --accent-soft: rgba(96, 165, 250, 0.14);
    --ok: #34d399;
    --ok-soft: rgba(52, 211, 153, 0.14);
    --warn: #fbbf24;
    --warn-soft: rgba(251, 191, 36, 0.14);
    --err: #f87171;
    --err-soft: rgba(248, 113, 113, 0.14);
  }

  :root[data-theme="light"] {
    color-scheme: light;
  }

  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; min-height: 100%; -webkit-text-size-adjust: 100%; overflow-x: clip; }
  button, input, a { -webkit-tap-highlight-color: transparent; touch-action: manipulation; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: var(--font-sans);
    font-size: var(--text-body);
    line-height: 1.55;
    font-variant-numeric: tabular-nums;
    -webkit-font-smoothing: antialiased;
    transition: background-color 180ms cubic-bezier(0.22, 1, 0.36, 1), color 180ms cubic-bezier(0.22, 1, 0.36, 1);
  }

  .wrap {
    max-width: 1360px;
    margin: 0 auto;
    padding: 0 max(24px, env(safe-area-inset-right)) max(56px, env(safe-area-inset-bottom)) max(24px, env(safe-area-inset-left));
  }

  .topbar {
    position: sticky;
    top: 0;
    z-index: 20;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    padding: 18px 0;
    margin-bottom: 24px;
    background: var(--bg);
    border-bottom: 1px solid var(--border);
  }
  .brand-block {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 14px;
  }
  h1 {
    margin: 0;
    font-size: clamp(1.375rem, 2.2vw, 1.75rem);
    font-weight: 700;
    letter-spacing: -0.025em;
    line-height: 1.15;
  }
  .run-meta {
    font-size: var(--text-sm);
    color: var(--muted);
  }
  .nav-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }
  .ext-link {
    font-size: var(--text-sm);
    color: var(--accent);
    text-decoration: none;
    font-weight: 500;
  }
  .ext-link:hover { text-decoration: underline; }

  .segmented {
    display: inline-flex;
    align-items: center;
    background: var(--surface-inset);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 2px;
  }
  .segmented button {
    appearance: none;
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: var(--font-sans);
    font-size: var(--text-sm);
    font-weight: 500;
    padding: 5px 11px;
    border-radius: 5px;
    cursor: pointer;
    transition: background-color 160ms cubic-bezier(0.22, 1, 0.36, 1), color 160ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  .segmented button:hover { color: var(--text); }
  .segmented button.active {
    background: var(--surface);
    color: var(--text);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
  }

  .btn {
    appearance: none;
    font-family: var(--font-sans);
    font-size: var(--text-sm);
    font-weight: 600;
    padding: 7px 14px;
    border-radius: 7px;
    border: 1px solid var(--border-strong);
    background: var(--surface);
    color: var(--text);
    cursor: pointer;
    transition: background-color 160ms cubic-bezier(0.22, 1, 0.36, 1), border-color 160ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  .btn:hover { border-color: var(--accent); }
  .btn-primary {
    background: var(--accent);
    border-color: var(--accent);
    color: #ffffff;
  }
  :root[data-theme="dark"] .btn-primary { color: #08101c; }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) .btn-primary { color: #08101c; }
  }
  .btn-primary:hover { opacity: 0.92; }

  .grid {
    display: grid;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    gap: 20px;
  }
  .span-7 { grid-column: span 7; }
  .span-5 { grid-column: span 5; }
  .span-6 { grid-column: span 6; }
  .span-12 { grid-column: span 12; }
  @media (max-width: 960px) {
    .span-7, .span-5, .span-6 { grid-column: span 12; }
  }

  .section {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 20px 22px;
  }
  .section-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 16px;
  }
  h2 {
    margin: 0;
    font-size: var(--text-heading);
    font-weight: 600;
    letter-spacing: -0.015em;
  }
  .muted { color: var(--muted); font-size: var(--text-sm); }

  .countdown-row {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: baseline;
    gap: 16px;
    padding-bottom: 16px;
    margin-bottom: 16px;
    border-bottom: 1px solid var(--border);
  }
  .countdown-num {
    font-size: clamp(1.75rem, 3vw, 2.35rem);
    font-weight: 700;
    letter-spacing: -0.03em;
    line-height: 1.1;
  }
  .countdown-num.expired { color: var(--err); }

  .meta-strip {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 14px 20px;
    padding-bottom: 18px;
    margin-bottom: 18px;
    border-bottom: 1px solid var(--border);
  }
  .meta-label { font-size: var(--text-sm); color: var(--muted); }
  .meta-val { font-size: var(--text-body); font-weight: 600; margin-top: 2px; }
  .mono { font-family: var(--font-mono); font-size: var(--text-sm); }

  .control-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }
  input[type=datetime-local] {
    font-family: var(--font-sans);
    font-size: var(--text-sm);
    background: var(--surface-inset);
    color: var(--text);
    border: 1px solid var(--border-strong);
    border-radius: 7px;
    padding: 6px 10px;
  }
  .feedback {
    margin-top: 10px;
    font-size: var(--text-sm);
    color: var(--ok);
    min-height: 20px;
  }

  .quota-item { margin-bottom: 15px; }
  .quota-item:last-child { margin-bottom: 0; }
  .quota-line {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
    margin-bottom: 6px;
    font-size: var(--text-sm);
  }
  .quota-val { font-weight: 600; }
  .quota-val.ok { color: var(--ok); }
  .quota-val.warn { color: var(--warn); }
  .quota-val.err { color: var(--err); }
  .track {
    height: 7px;
    border-radius: 999px;
    background: var(--surface-inset);
    overflow: hidden;
  }
  .fill {
    height: 100%;
    border-radius: 999px;
    transition: width 220ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  .fill.ok { background: var(--ok); }
  .fill.warn { background: var(--warn); }
  .fill.err { background: var(--err); }

  .recovery-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 14px 22px;
  }
  .state-text { font-weight: 600; }
  .state-text.ok { color: var(--ok); }
  .state-text.warn { color: var(--warn); }
  .state-text.err { color: var(--err); }

  .backoff-list {
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
    font-size: var(--text-sm);
    color: var(--muted);
  }

  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
  th, td {
    text-align: left;
    padding: 9px 10px;
    border-bottom: 1px solid var(--border);
  }
  th { color: var(--muted); font-weight: 600; }
  tbody tr:last-child td { border-bottom: none; }
  .cell-status {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 5px;
    font-weight: 600;
    font-size: var(--text-sm);
  }
  .cell-status.ok { background: var(--ok-soft); color: var(--ok); }
  .cell-status.err { background: var(--err-soft); color: var(--err); }
  .cell-status.neutral { background: var(--surface-inset); color: var(--muted); }
  .waves-table td { overflow-wrap: anywhere; }
  .waves-table td:nth-child(4), .waves-table td:nth-child(7) { white-space: nowrap; }
  .wave-list { display: none; }

  @media (max-width: 760px) {
    .waves-desktop { display: none; }
    .wave-list { display: block; margin: 0; padding: 0; list-style: none; }
    .wave-list li + li { border-top: 1px solid var(--border); }
    .wave-list li { padding: 12px 0; overflow-wrap: anywhere; }
    .wave-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
    .wave-heading time { color: var(--muted); font-size: var(--text-sm); }
    .wave-details {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px 12px;
      margin: 8px 0 0;
      font-size: var(--text-sm);
    }
    .wave-details dt { color: var(--muted); }
    .wave-details dd { margin: 0; }
    .wave-details .wave-commit { grid-column: 1 / -1; }
  }

  .doc-viewer {
    background: var(--surface-inset);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px 18px;
    max-height: 420px;
    overflow: auto;
    font-size: var(--text-body);
    line-height: 1.6;
  }
  .doc-viewer > :first-child { margin-top: 0; }
  .doc-viewer > :last-child { margin-bottom: 0; }
  .doc-viewer h1, .doc-viewer h2, .doc-viewer h3, .doc-viewer h4 {
    margin: 1.1em 0 0.45em;
    font-size: var(--text-heading);
    font-weight: 600;
    letter-spacing: -0.015em;
  }
  .doc-viewer p { margin: 0 0 0.75em; max-width: 65ch; }
  .doc-viewer ul, .doc-viewer ol { margin: 0 0 0.8em; padding-left: 1.35em; max-width: 65ch; }
  .doc-viewer li { margin: 0.25em 0; }
  .doc-viewer blockquote {
    margin: 0.8em 0;
    padding: 4px 0 4px 14px;
    border-left: 3px solid var(--border-strong);
    color: var(--muted);
  }
  .doc-viewer hr { border: none; border-top: 1px solid var(--border); margin: 1em 0; }
  .doc-viewer code {
    font-family: var(--font-mono);
    font-size: var(--text-sm);
    background: var(--surface);
    border: 1px solid var(--border);
    padding: 1px 5px;
    border-radius: 4px;
  }
  .doc-viewer pre {
    margin: 0.8em 0;
    padding: 12px 14px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 6px;
    overflow-x: auto;
  }
  .doc-viewer pre code {
    background: transparent;
    border: none;
    padding: 0;
  }
  .doc-viewer table {
    margin: 0.8em 0;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 6px;
  }
  .doc-viewer a { color: var(--accent); text-decoration: none; }
  .doc-viewer a:hover { text-decoration: underline; }

  pre.log-viewer {
    margin: 0;
    background: var(--surface-inset);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
    max-height: 420px;
    overflow: auto;
    -webkit-overflow-scrolling: touch;
    font-family: var(--font-mono);
    font-size: var(--text-sm);
    line-height: 1.5;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  /* Mobile layout tuned for iPhone 15 Pro (393px) on Safari & Lens */
  @media (max-width: 640px) {
    .wrap {
      padding: 0 max(14px, env(safe-area-inset-right)) max(40px, env(safe-area-inset-bottom)) max(14px, env(safe-area-inset-left));
    }
    .topbar {
      padding: max(12px, env(safe-area-inset-top)) 0 12px;
      margin-bottom: 16px;
      gap: 10px;
    }
    .brand-block {
      width: 100%;
      gap: 4px 10px;
    }
    .run-meta {
      width: 100%;
      overflow-wrap: anywhere;
    }
    .nav-controls {
      width: 100%;
      justify-content: space-between;
      gap: 8px;
    }
    .grid { gap: 14px; }
    .section { padding: 16px; border-radius: 10px; }
    .section-head { margin-bottom: 12px; }
    .countdown-row {
      flex-direction: column;
      align-items: flex-start;
      gap: 10px;
    }
    .countdown-row > div:last-child { text-align: left !important; }
    .meta-strip, .recovery-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px 14px;
    }
    .control-bar {
      flex-direction: column;
      align-items: stretch;
      gap: 10px;
    }
    .control-bar .segmented, #leftTabs {
      width: 100%;
      display: grid;
      grid-auto-flow: column;
      grid-auto-columns: 1fr;
    }
    .segmented button {
      min-height: 40px;
      padding: 8px 6px;
      text-align: center;
    }
    .btn {
      min-height: 44px;
      padding: 10px 14px;
    }
    input[type=datetime-local] {
      width: 100%;
      font-size: 16px;
      min-height: 44px;
      padding: 8px 12px;
    }
    .doc-viewer, pre.log-viewer {
      max-height: 58dvh;
      padding: 14px;
      -webkit-overflow-scrolling: touch;
      overflow-wrap: anywhere;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition: none !important; animation: none !important; }
  }
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand-block">
      <h1 id="title">Orchestrator progress</h1>
      <span class="run-meta" id="subtitle">Connecting</span>
      <a id="tsLink" class="ext-link" style="display:none;" target="_blank" rel="noopener">Tailscale HTTPS</a>
    </div>
    <div class="nav-controls">
      <div class="segmented" role="group" aria-label="Color theme">
        <button id="theme-auto" class="active" onclick="setTheme('auto')">Auto</button>
        <button id="theme-light" onclick="setTheme('light')">Light</button>
        <button id="theme-dark" onclick="setTheme('dark')">Dark</button>
      </div>
      <button class="btn" onclick="refreshUsage()">Refresh quotas</button>
    </div>
  </header>

  <main class="grid">
    <section class="section span-7">
      <div class="section-head">
        <h2>Schedule and end time</h2>
        <span class="muted" id="runStateLabel">Loading</span>
      </div>

      <div class="countdown-row">
        <div>
          <div class="meta-label">Time remaining until cutoff</div>
          <div class="countdown-num" id="countdownVal">--</div>
        </div>
        <div style="text-align:right;">
          <div class="meta-label">Hard cutoff</div>
          <div class="meta-val" id="cutoffTarget">Not set</div>
        </div>
      </div>

      <div class="meta-strip" id="metaStrip"></div>

      <div class="control-bar">
        <div class="segmented" role="group" aria-label="Adjust end time">
          <button onclick="bumpCutoff(-30)">-30m</button>
          <button onclick="bumpCutoff(30)">+30m</button>
          <button onclick="bumpCutoff(60)">+1h</button>
          <button onclick="bumpCutoff(120)">+2h</button>
        </div>
        <input type="datetime-local" id="exactCutoff" aria-label="Set exact end time in your device time zone" />
        <button class="btn btn-primary" onclick="setExactCutoff()">Set end time</button>
        <button class="btn" id="resumeNowBtn" style="display:none;" onclick="triggerResumeNow()">Hand off now</button>
      </div>
      <div class="feedback" id="cutoffMsg"></div>
    </section>

    <section class="section span-5">
      <div class="section-head">
        <h2>Provider quota remaining</h2>
        <span class="muted" id="usageMeta">Polling</span>
      </div>
      <div id="usageBox"></div>
    </section>

    <section class="section span-12">
      <div class="section-head">
        <h2>Auto-recovery and backup restart</h2>
        <span class="muted" id="wdSummary">Checking watchdog status</span>
      </div>
      <div class="recovery-grid" id="watchdogGrid"></div>
      <div class="backoff-list" id="backoffBox" style="display:none;"></div>
    </section>

    <section class="section span-12">
      <div class="section-head">
        <h2>Recent waves</h2>
        <span class="muted" id="waveCount">0 recorded</span>
      </div>
      <div class="table-wrap waves-desktop">
        <table class="waves-table">
          <thead>
            <tr>
              <th>Wave</th>
              <th>Time (Pacific)</th>
              <th>Provider</th>
              <th>Mode</th>
              <th>Outcome</th>
              <th>Progress</th>
              <th>Duration</th>
              <th>Commit</th>
            </tr>
          </thead>
          <tbody id="wavesBody">
            <tr><td colspan="8" class="muted">No waves recorded yet.</td></tr>
          </tbody>
        </table>
      </div>
      <ul class="wave-list" id="wavesList" role="list">
        <li class="muted">No waves recorded yet.</li>
      </ul>
    </section>

    <section class="section span-6">
      <div class="section-head">
        <h2>Message board and notes</h2>
        <div class="segmented" id="leftTabs">
          <button class="active" onclick="selectLeftTab('message_board', this)">Message board</button>
          <button onclick="selectLeftTab('handoff', this)">Handoff</button>
          <button onclick="selectLeftTab('ledger', this)">Ledger</button>
        </div>
      </div>
      <div class="doc-viewer" id="leftDoc"></div>
    </section>

    <section class="section span-6">
      <div class="section-head">
        <h2>Supervisor log</h2>
        <span class="muted" id="syncStamp">Waiting for sync</span>
      </div>
      <pre class="log-viewer" id="logPre">(no supervisor.log yet)</pre>
    </section>
  </main>
</div>

<script>
let LAST_DATA = null;
let LEFT_TAB = 'message_board';

function setTheme(mode) {
  document.documentElement.setAttribute('data-theme', mode);
  try { localStorage.setItem('orch_theme', mode); } catch (_) {}
  ['auto', 'light', 'dark'].forEach(m => {
    const el = document.getElementById('theme-' + m);
    if (el) el.classList.toggle('active', m === mode);
  });
}
(function initTheme() {
  let saved = 'auto';
  try { saved = localStorage.getItem('orch_theme') || 'auto'; } catch (_) {}
  if (!['auto', 'light', 'dark'].includes(saved)) saved = 'auto';
  setTheme(saved);
})();

function esc(str) {
  return String(str ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function fmtInline(text) {
  let s = esc(text);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[^*])\*([^*]+)\*(?!\*)/g, '$1<em>$2</em>');
  return s;
}

function renderMarkdown(md) {
  if (!md || !md.trim()) return '<p class="muted">No entries yet.</p>';
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  let html = '';
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (/^```/.test(line.trim())) {
      const codeLines = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i].trim())) {
        codeLines.push(lines[i]);
        i++;
      }
      i++;
      html += `<pre><code>${esc(codeLines.join('\n'))}</code></pre>`;
      continue;
    }

    if (!line.trim()) { i++; continue; }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(line.trim())) {
      html += '<hr />';
      i++;
      continue;
    }

    const hMatch = line.match(/^(#{1,4})\s+(.*)$/);
    if (hMatch) {
      const lvl = hMatch[1].length;
      html += `<h${lvl}>${fmtInline(hMatch[2])}</h${lvl}>`;
      i++;
      continue;
    }

    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])) {
      const splitRow = r => r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
      const headers = splitRow(line);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        bodyRows.push(splitRow(lines[i]));
        i++;
      }
      html += '<div class="table-wrap"><table><thead><tr>' +
        headers.map(h => `<th>${fmtInline(h)}</th>`).join('') +
        '</tr></thead><tbody>' +
        bodyRows.map(r => '<tr>' + r.map(c => `<td>${fmtInline(c)}</td>`).join('') + '</tr>').join('') +
        '</tbody></table></div>';
      continue;
    }

    if (/^>\s?/.test(line)) {
      const qLines = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) {
        qLines.push(lines[i].replace(/^>\s?/, ''));
        i++;
      }
      html += `<blockquote><p>${qLines.map(fmtInline).join('<br />')}</p></blockquote>`;
      continue;
    }

    if (/^\s*[-*+]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*+]\s+/, ''));
        i++;
      }
      html += '<ul>' + items.map(it => `<li>${fmtInline(it)}</li>`).join('') + '</ul>';
      continue;
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ''));
        i++;
      }
      html += '<ol>' + items.map(it => `<li>${fmtInline(it)}</li>`).join('') + '</ol>';
      continue;
    }

    const pLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,4}\s|```|>\s?|\s*[-*+]\s+|\s*\d+\.\s+|(-{3,}|\*{3,}|_{3,})$)/.test(lines[i])
    ) {
      pLines.push(lines[i]);
      i++;
    }
    html += `<p>${pLines.map(fmtInline).join('<br />')}</p>`;
  }

  return html;
}

function fmtDuration(sec) {
  if (sec === null || sec === undefined) return 'n/a';
  const sign = sec < 0 ? '-' : '';
  sec = Math.abs(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return sign + String(h).padStart(2, '0') + 'h ' + String(m).padStart(2, '0') + 'm ' + String(s).padStart(2, '0') + 's';
}
function tierClass(pct) { return pct <= 15 ? 'err' : pct <= 40 ? 'warn' : 'ok'; }

function renderMeter(label, pct, detail) {
  const clamped = Math.max(0, Math.min(100, Math.round(pct)));
  const cls = tierClass(clamped);
  return `
    <div class="quota-item">
      <div class="quota-line">
        <span>${esc(label)}</span>
        <span class="quota-val ${cls}">${clamped}%${detail ? ' (' + esc(detail) + ')' : ''}</span>
      </div>
      <div class="track"><div class="fill ${cls}" style="width:${clamped}%"></div></div>
    </div>`;
}

function selectLeftTab(key, btn) {
  LEFT_TAB = key;
  document.querySelectorAll('#leftTabs button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderDocs();
}

function renderDocs() {
  if (!LAST_DATA) return;
  document.getElementById('leftDoc').innerHTML = renderMarkdown(LAST_DATA[LEFT_TAB] || '');
  document.getElementById('logPre').textContent =
    formatLogTimes(LAST_DATA.supervisor_log, LAST_DATA.now) || '(no supervisor.log yet)';
}

const pacificTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/Los_Angeles', hour12: true,
  year: 'numeric', month: 'short', day: 'numeric',
  hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
});
const relativeTime = new Intl.RelativeTimeFormat('en-US', { numeric: 'always' });

function formatTime(value, now) {
  if (!value) return '';
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return '';
  const seconds = (date.getTime() - Date.parse(now)) / 1000;
  const elapsed = Math.abs(seconds);
  if (elapsed <= 4 * 3600) {
    if (elapsed < 5) return 'just now';
    const [scale, unit] = elapsed >= 3600 ? [3600, 'hour']
      : elapsed >= 60 ? [60, 'minute'] : [1, 'second'];
    return relativeTime.format(Math.sign(seconds) * Math.floor(elapsed / scale), unit);
  }
  return pacificTime.format(date);
}

function resetLabel(value, now) {
  const time = formatTime(value, now);
  return time ? 'Reset: ' + time : '';
}

function formatLogTimes(log, now) {
  if (!log) return '';
  return log.replace(/\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?/g,
    (stamp, offset, source) => {
      const linePrefix = source.slice(source.lastIndexOf('\n', offset - 1) + 1, offset);
      const reference = /(?:hard cutoff|cutoff updated via progress server ->)\s*$/i.test(linePrefix)
        ? undefined : now;
      return formatTime(stamp.replace(' ', 'T'), reference) || stamp;
    });
}

function renderWaves(waves, now) {
  document.getElementById('waveCount').textContent = waves.length + ' recorded';
  const table = document.getElementById('wavesBody');
  const list = document.getElementById('wavesList');
  const rows = [], cards = [];
  for (const w of waves) {
    const timestamp = formatTime(w.ts_iso, now);
    const title = esc(formatTime(w.ts_iso));
    const time = timestamp
      ? `<time datetime="${esc(w.ts_iso)}" title="${title}">${esc(timestamp)}</time>` : 'Unknown time';
    const outcome = `<span class="cell-status ${w.success ? 'ok' : 'err'}">${w.success ? 'OK' : 'Failed'}</span>`;
    const progress = w.progress ? 'Yes' : 'No';
    const duration = w.duration_s == null ? 'Unknown' : `${esc(w.duration_s)}s`;
    const commit = [
      w.head && `<span class="mono">${esc(w.head)}</span>`,
      w.commit_subject && esc(w.commit_subject),
    ].filter(Boolean).join(' · ') || 'None';
    rows.push(`<tr>
      <td>#${esc(w.wave)}</td><td>${time}</td><td>${esc(w.provider)}</td><td>${esc(w.mode)}</td>
      <td>${outcome}</td><td>${progress}</td><td>${duration}</td><td>${commit}</td>
    </tr>`);
    cards.push(`<li>
      <div class="wave-heading"><strong>Wave #${esc(w.wave)}</strong>${outcome}${time}</div>
      <dl class="wave-details">
        <div><dt>Provider</dt><dd>${esc(w.provider)}</dd></div>
        <div><dt>Mode</dt><dd>${esc(w.mode)}</dd></div>
        <div><dt>Progress</dt><dd>${progress}</dd></div>
        <div><dt>Duration</dt><dd>${duration}</dd></div>
        <div class="wave-commit"><dt>Commit</dt><dd>${commit}</dd></div>
      </dl>
    </li>`);
  }
  table.innerHTML = rows.join('') || '<tr><td colspan="8" class="muted">No waves recorded yet.</td></tr>';
  list.innerHTML = cards.join('') || '<li class="muted">No waves recorded yet.</li>';
}

async function fetchState() {
  const res = await fetch('/api/state');
  const d = await res.json();
  LAST_DATA = d;

  document.getElementById('title').textContent = d.run_id;
  document.getElementById('subtitle').textContent = d.run_dir;
  document.getElementById('syncStamp').textContent = 'Synced ' + formatTime(d.now, d.now);
  document.getElementById('syncStamp').title = formatTime(d.now);

  const tsLink = document.getElementById('tsLink');
  if (d.tailscale_url) {
    tsLink.href = d.tailscale_url;
    tsLink.textContent = 'Tailscale: ' + d.tailscale_url.replace(/^https?:\/\//, '');
    tsLink.style.display = 'inline';
  } else {
    tsLink.style.display = 'none';
  }

  const st = d.status.state || (d.complete ? 'complete' : 'interactive');
  document.getElementById('runStateLabel').textContent = 'State: ' + st.replace(/_/g, ' ');

  const c = d.cutoff;
  const cdEl = document.getElementById('countdownVal');
  if (c.exists) {
    cdEl.textContent = fmtDuration(c.remaining_seconds);
    cdEl.className = 'countdown-num' + ((c.remaining_seconds ?? 0) <= 0 ? ' expired' : '');
    document.getElementById('cutoffTarget').textContent = formatTime(c.cutoff_iso) || 'Unknown cutoff';
  } else {
    cdEl.textContent = 'Not set';
    cdEl.className = 'countdown-num';
    document.getElementById('cutoffTarget').textContent = 'Set an end time below';
  }

  const nextPollAt = Date.parse(d.status.updated_at_iso) + d.status.sleep_s * 1000;
  const nextPoll = d.status.sleep_s && Number.isFinite(nextPollAt)
    ? formatTime(nextPollAt, d.now) : 'On schedule';
  const strip = [
    ['Active provider', d.status.provider ? `${d.status.provider} (${d.status.mode || 'build'})` : 'Idle'],
    ['Next quota poll', nextPoll],
    ['No-progress streak', String(d.status.no_progress_streak ?? 0)],
    ['Current commit', d.status.head || 'n/a'],
  ];
  document.getElementById('metaStrip').innerHTML = strip.map(([k, v]) => `
    <div><div class="meta-label">${esc(k)}</div><div class="meta-val ${k === 'Current commit' ? 'mono' : ''}">${esc(v)}</div></div>
  `).join('');

  document.getElementById('resumeNowBtn').style.display = (st === 'waiting_for_sol_80' && !d.resume_now) ? 'inline-block' : 'none';

  document.getElementById('usageMeta').textContent =
    d.usage.updated_at ? 'Updated ' + formatTime(d.usage.updated_at, d.now) : 'Polling';
  document.getElementById('usageMeta').title = formatTime(d.usage.updated_at);
  let uHtml = '';
  const agy = d.usage.antigravity || {};
  if (agy.status === 'ok' && Array.isArray(agy.groups)) {
    for (const g of agy.groups) {
      for (const b of (g.buckets || [])) {
        const pct = (b.remaining_fraction ?? 0) * 100;
        uHtml += renderMeter(`Antigravity ${g.name || 'pool'} (${b.window || b.label || 'bucket'})`,
          pct, resetLabel(b.reset_time, d.now));
      }
    }
  } else {
    uHtml += `<p class="muted">Antigravity: ${esc(agy.status || 'n/a')}${agy.reason ? ' (' + esc(agy.reason) + ')' : ''}</p>`;
  }
  const cb = d.usage.codexbar || {};
  if (cb.status === 'ok' && Array.isArray(cb.providers)) {
    for (const p of cb.providers) {
      if (agy.status === 'ok' && String(p.provider || '').toLowerCase() === 'antigravity') continue;
      if (p.primary && p.primary.remaining !== undefined) {
        uHtml += renderMeter(`${p.provider} 5h window`, p.primary.remaining, resetLabel(p.primary.resets_at, d.now));
      }
      if (p.secondary && p.secondary.remaining !== undefined) {
        uHtml += renderMeter(`${p.provider} 7d window`, p.secondary.remaining, resetLabel(p.secondary.resets_at, d.now));
      }
    }
  } else {
    uHtml += `<p class="muted">CodexBar: ${esc(cb.status || 'n/a')}${cb.reason ? ' (' + esc(cb.reason) + ')' : ''}</p>`;
  }
  document.getElementById('usageBox').innerHTML = uHtml || '<p class="muted">No quota data yet.</p>';

  const wd = d.watchdog || {};
  const nextRestart = formatTime(wd.next_restart_at, d.now);
  const lastRestart = formatTime(wd.last_restart_at, d.now);
  let wdLabel = 'Backup watchdog inactive';
  let wdClass = 'warn';
  if (wd.armed) {
    wdLabel = wd.state === 'restarting'
      ? 'Supervisor dropped out; restart: ' + (nextRestart || 'soon')
      : 'Armed: will auto-restart run.py if models or supervisor stop before cutoff';
    wdClass = wd.state === 'restarting' ? 'warn' : 'ok';
  } else if (wd.state === 'stopped_complete' || wd.state === 'stopped_cutoff') {
    wdLabel = 'Finished cleanly (' + wd.state.replace(/_/g, ' ') + ')';
    wdClass = 'ok';
  } else if (wd.script_present) {
    wdLabel = 'Watchdog script ready (launch watchdog.py instead of run.py to enable auto-restart)';
  }
  document.getElementById('wdSummary').textContent = wdLabel;

  const wdItems = [
    ['Watchdog status', wd.armed ? 'Armed and monitoring' : (wd.state || 'Inactive'), wdClass],
    ['Supervisor process', wd.supervisor_alive ? 'Running' : 'Not running', wd.supervisor_alive ? 'ok' : 'warn'],
    ['Auto-restarts', String(wd.restarts ?? 0), (wd.restarts ?? 0) > 0 ? 'warn' : 'ok'],
    ['Next recovery', nextRestart || (lastRestart ? 'Last: ' + lastRestart : 'Standby'), ''],
  ];
  document.getElementById('watchdogGrid').innerHTML = wdItems.map(([k, v, cls]) => `
    <div>
      <div class="meta-label">${esc(k)}</div>
      <div class="meta-val state-text ${cls}">${esc(v)}</div>
    </div>
  `).join('');

  const backoffs = wd.retry_until || {};
  const backoffKeys = Object.keys(backoffs);
  const backoffBox = document.getElementById('backoffBox');
  if (backoffKeys.length) {
    backoffBox.style.display = 'block';
    backoffBox.innerHTML = 'Model backoff timers (will automatically retry): ' +
      backoffKeys.map(k => `<strong>${esc(k)}</strong>: ${esc(formatTime(backoffs[k], d.now) || 'Unknown')}`).join(', ');
  } else {
    backoffBox.style.display = 'none';
  }

  renderWaves(d.metrics || [], d.now);

  renderDocs();
}

async function bumpCutoff(mins) {
  const res = await fetch('/api/cutoff', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ delta_minutes: mins }),
  });
  const d = await res.json();
  document.getElementById('cutoffMsg').textContent =
    d.cutoff_iso ? 'Updated cutoff to ' + formatTime(d.cutoff_iso) : (d.error || 'Failed');
  fetchState();
}
async function setExactCutoff() {
  const val = document.getElementById('exactCutoff').value;
  const cutoff = new Date(val);
  if (!Number.isFinite(cutoff.getTime())) return;
  const res = await fetch('/api/cutoff', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cutoff: cutoff.toISOString() }),
  });
  const d = await res.json();
  document.getElementById('cutoffMsg').textContent =
    d.cutoff_iso ? 'Locked cutoff to ' + formatTime(d.cutoff_iso) : (d.error || 'Failed');
  fetchState();
}
async function triggerResumeNow() {
  await fetch('/api/resume-now', { method: 'POST' });
  document.getElementById('cutoffMsg').textContent = 'Signaled immediate handoff.';
  fetchState();
}
async function refreshUsage() {
  document.getElementById('usageMeta').textContent = 'Polling';
  await fetch('/api/refresh-usage', { method: 'POST' });
  fetchState();
}

fetchState();
setInterval(fetchState, 5000);
</script>
</body>
</html>
"""


def make_handler(run_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if SERVER_META.get("log_http"):
                cli_log("http", f"{self.address_string()} - {fmt % args}")

        def _send(self, code: int, body: bytes, content_type: str):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                cli_log("http", f"Dashboard opened by {self.address_string()}")
                self._send(200, DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/state":
                payload = json.dumps(build_state_payload(run_dir)).encode("utf-8")
                self._send(200, payload, "application/json")
            else:
                self._send(404, b'{"error":"not found"}', "application/json")

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._send(400, b'{"error":"invalid json"}', "application/json")
                return

            if path == "/api/cutoff":
                try:
                    info = update_cutoff(
                        run_dir,
                        new_cutoff_iso=body.get("cutoff"),
                        delta_minutes=body.get("delta_minutes"),
                    )
                    cli_log("cutoff", f"Updated -> {info.get('cutoff')} (remaining {fmt_duration_short(info.get('remaining_seconds'))})")
                    self._send(200, json.dumps(info).encode("utf-8"), "application/json")
                except (ValueError, OSError) as exc:
                    cli_log("cutoff", f"Update rejected: {exc}")
                    self._send(400, json.dumps({"error": str(exc)}).encode("utf-8"), "application/json")
            elif path == "/api/resume-now":
                (run_dir / "resume-now").touch()
                cli_log("action", f"resume-now triggered by {self.address_string()}")
                self._send(200, b'{"ok":true}', "application/json")
            elif path == "/api/refresh-usage":
                cli_log("action", f"Manual quota refresh requested by {self.address_string()}")
                threading.Thread(target=poll_usage_once, daemon=True).start()
                self._send(202, b'{"ok":true}', "application/json")
            else:
                self._send(404, b'{"error":"not found"}', "application/json")

    return Handler


def pick_port(host: str, preferred: int) -> int:
    for port in ([preferred] if preferred else []) + list(range(8765, 8795)) + [0]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return s.getsockname()[1]
            except OSError:
                continue
    return 0


def find_tailscale() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    mac_cli = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    if mac_cli.is_file() and os.access(mac_cli, os.X_OK):
        return str(mac_cli)
    return None


def find_rex() -> str | None:
    found = shutil.which("rex")
    if found:
        return found
    candidates = [
        Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex",
        Path("/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"),
        Path("/Applications/Rex Beta.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"),
    ]
    for p in candidates:
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def start_tailscale_serve(port: int, mode: str) -> tuple[str | None, str | None]:
    if mode == "off":
        return None, None
    ts_bin = find_tailscale()
    if not ts_bin:
        if mode == "on":
            cli_log("tailsc", "CLI not found; serving locally only.")
        return None, None

    try:
        status_raw = subprocess.check_output(
            [ts_bin, "status", "--json"],
            stderr=subprocess.DEVNULL, text=True, timeout=5
        )
        status_data = json.loads(status_raw)
        if status_data.get("BackendState") != "Running":
            if mode == "on":
                cli_log("tailsc", "Tailscale is not connected; serving locally only.")
            return None, None
        dns_name = (status_data.get("Self", {}).get("DNSName") or "").rstrip(".")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None, None

    local_target = "http://" + "127.0.0.1" + f":{port}"
    try:
        subprocess.run(
            [ts_bin, "serve", "--bg", "--yes", f"--https={port}", local_target],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            check=True, timeout=10
        )
        ts_url = f"https://{dns_name}:{port}" if dns_name else f"https://<tailnet-host>:{port}"
        return ts_url, ts_bin
    except (OSError, subprocess.SubprocessError) as exc:
        err_text = getattr(exc, "stderr", "") or str(exc)
        cli_log(
            "tailsc",
            f"Tailscale Serve unavailable ({err_text.strip() or type(exc).__name__}); "
            "enable HTTPS Certificates in Tailscale DNS settings, or run with --no-tailscale."
        )
        return None, None


def stop_tailscale_serve(ts_bin: str | None, port: int) -> None:
    if not ts_bin:
        return
    try:
        subprocess.run(
            [ts_bin, "serve", f"--https={port}", "off"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        pass


def main() -> None:
    import atexit
    import signal

    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--watch-seconds", type=int, default=5)
    parser.add_argument("--tailscale", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--rex-forward", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--quiet", action="store_true", help="Suppress periodic CLI telemetry logs")
    parser.add_argument("--log-http", action="store_true", help="Also log every HTTP request including /api/state")
    args = parser.parse_args()

    SERVER_META["verbose"] = not args.quiet
    SERVER_META["log_http"] = args.log_http

    run_dir = Path(args.run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    port = pick_port(args.host, args.port)

    server = ThreadingHTTPServer((args.host, port), make_handler(run_dir))
    local_url = f"http://{args.host}:{port}"
    localhost_url = "http://" + "localhost" + f":{port}"

    ts_url, ts_bin = (None, None)
    if args.host in ("127.0.0.1", "localhost"):
        ts_url, ts_bin = start_tailscale_serve(port, args.tailscale)
        if ts_bin:
            atexit.register(stop_tailscale_serve, ts_bin, port)

    rex_cmd: str | None = None
    if args.rex_forward != "off" and (args.rex_forward == "on" or find_rex() is not None or os.environ.get("REX_SESSION")):
        rex_cmd = f"rex forward open {localhost_url}"

    SERVER_META["local_url"] = local_url
    SERVER_META["localhost_url"] = localhost_url
    SERVER_META["tailscale_url"] = ts_url
    SERVER_META["rex_forward_cmd"] = rex_cmd

    def handle_sigterm(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_sigterm)

    url_lines = [localhost_url, local_url]
    if ts_url:
        url_lines.append(ts_url)
    (run_dir / "progress-url.txt").write_text("\n".join(url_lines) + "\n")

    cutoff_info = get_cutoff_info(run_dir)
    cutoff_str = (
        f"{cutoff_info['cutoff']} ({fmt_duration_short(cutoff_info['remaining_seconds'])} left)"
        if cutoff_info.get("exists") else "not set"
    )

    print("=== Orchestrator Progress Server ===", flush=True)
    print(f"Run ID      : {run_dir.name}", flush=True)
    print(f"Run Dir     : {run_dir}", flush=True)
    print(f"Local URL   : {localhost_url} ({local_url})", flush=True)
    if rex_cmd:
        print(f"Rex Forward : {rex_cmd}", flush=True)
    if ts_url:
        print(f"Tailscale   : {ts_url} (private tailnet HTTPS)", flush=True)
    else:
        print(f"Tailscale   : inactive (mode={args.tailscale})", flush=True)
    print(f"Cutoff      : {cutoff_str}", flush=True)
    print(f"Polling     : quotas every {args.poll_seconds}s | state/watchdog every {args.watch_seconds}s", flush=True)
    print("Press Ctrl+C to stop.\n", flush=True)

    threading.Thread(target=usage_poller_loop, args=(args.poll_seconds,), daemon=True).start()
    threading.Thread(target=state_watcher_loop, args=(run_dir, args.watch_seconds), daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        cli_log("server", "Shutting down progress server...")
    finally:
        server.server_close()
        stop_tailscale_serve(ts_bin, port)
        cli_log("server", "Stopped cleanly.")


if __name__ == "__main__":
    main()

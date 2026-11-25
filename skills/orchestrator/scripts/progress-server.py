#!/usr/bin/env python3
"""Zero-dependency local Progress Update Server for Orchestrator & Bounce Orchestration.

Serves a live auto-refreshing telemetry dashboard + JSON API showing:
- Live provider usage limits (Antigravity `agy -p /usage` & OpenUsage daemon)
- Activation timers (hard cutoff countdown, next sleep/retry/review, provider resets)
- Progress report (status.json, metrics.jsonl, ledger.md, handoff.md, message-board.md, supervisor.log)
- Interactive controls to adjust the bounce orchestration end time (cutoff) live
- Private Tailscale Serve HTTPS proxy when available

Usage:
  python3 progress-server.py --run-dir .opencode-orch/<run-id> [--host 127.0.0.1] [--port 8765]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{Path.home()}/.local/bin:{os.environ.get('PATH', '')}"

USAGE_CACHE: dict = {
    "updated_at": None,
    "antigravity": {"status": "loading"},
    "openusage": {"status": "loading"},
}
USAGE_LOCK = threading.Lock()
SERVER_META: dict = {
    "local_url": None,
    "tailscale_url": None,
    "verbose": True,
    "log_http": False,
}


def cli_log(tag: str, message: str) -> None:
    """Print a clean, timestamped telemetry line to the CLI/Rex pane."""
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


def summarize_usage(agy_data: dict, ou_data: dict) -> str:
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

    if ou_data.get("status") == "ok" and isinstance(ou_data.get("snapshots"), list):
        snaps = []
        for s in ou_data["snapshots"]:
            m = s.get("metrics") or {}
            p = m.get("rate_limit_primary", {}).get("remaining")
            sec = m.get("rate_limit_secondary", {}).get("remaining")
            if p is not None or sec is not None:
                snaps.append(f"{s.get('provider_id', 'provider')} 5h={p if p is not None else '?'}% 7d={sec if sec is not None else '?'}%")
        parts.append("OpenUsage: " + (", ".join(snaps) if snaps else "ok (no limits)"))
    else:
        reason = f" ({ou_data['reason']})" if ou_data.get("reason") else ""
        parts.append(f"OpenUsage: {ou_data.get('status', 'n/a')}{reason}")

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


def read_jsonl_safe(path: Path, limit: int = 30) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    try:
        for line in path.read_text().splitlines()[-limit:]:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    except (OSError, json.JSONDecodeError):
        pass
    return rows


def poll_usage_once() -> None:
    """Refresh Antigravity and OpenUsage quota snapshots without blocking HTTP."""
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

    ou_data: dict = {"status": "unavailable"}
    try:
        raw = subprocess.check_output(
            ["openusage", "export", "--output", "-", "--format", "json", "--source", "daemon"],
            stderr=subprocess.DEVNULL, text=True, timeout=15
        )
        parsed = json.loads(raw)
        ou_data = {"status": "ok", "snapshots": parsed.get("snapshots", [])}
    except FileNotFoundError:
        ou_data = {"status": "unavailable", "reason": "openusage not on PATH"}
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError) as exc:
        ou_data = {"status": "error", "reason": type(exc).__name__}

    with USAGE_LOCK:
        USAGE_CACHE["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
        USAGE_CACHE["antigravity"] = agy_data
        USAGE_CACHE["openusage"] = ou_data

    cli_log("usage", summarize_usage(agy_data, ou_data))


def usage_poller_loop(interval_s: int = 60) -> None:
    while True:
        poll_usage_once()
        time.sleep(interval_s)


def state_watcher_loop(run_dir: Path, interval_s: int = 5) -> None:
    """Watch status.json, metrics.jsonl, and run flags and emit live CLI telemetry on changes."""
    last_state_sig: tuple | None = None
    last_wave_count = len(read_jsonl_safe(run_dir / "metrics.jsonl", limit=200))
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

        metrics = read_jsonl_safe(run_dir / "metrics.jsonl", limit=200)
        if len(metrics) > last_wave_count:
            for w in metrics[last_wave_count:]:
                outcome = "OK" if w.get("success") else "FAIL"
                prog = "yes" if w.get("progress") else "no"
                cli_log(
                    "wave",
                    f"#{w.get('wave')} {w.get('provider')} [{w.get('mode')}] "
                    f"result={outcome} progress={prog} duration={w.get('duration_s')}s head={w.get('head', 'n/a')}"
                )
            last_wave_count = len(metrics)

        flags = (
            (run_dir / "complete").exists(),
            (run_dir / "handoff-requested").exists(),
            (run_dir / "resume-now").exists(),
        )
        if last_flags is not None and flags != last_flags:
            if flags[0] and not last_flags[0]:
                cli_log("flag", "Run marked COMPLETE (complete file detected).")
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
        rem = int((target - dt.datetime.now()).total_seconds())
        return {"exists": True, "cutoff": target.strftime("%Y-%m-%d %H:%M:%S"), "remaining_seconds": rem}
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
    return {
        "now": dt.datetime.now().isoformat(timespec="seconds"),
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "tailscale_url": SERVER_META.get("tailscale_url"),
        "cutoff": get_cutoff_info(run_dir),
        "status": read_json_safe(run_dir / "status.json"),
        "metrics": read_jsonl_safe(run_dir / "metrics.jsonl", limit=30),
        "usage": usage_copy,
        "complete": (run_dir / "complete").exists(),
        "handoff_requested": (run_dir / "handoff-requested").exists(),
        "resume_now": (run_dir / "resume-now").exists(),
        "ledger": read_text_safe(run_dir / "ledger.md", 16000),
        "handoff": read_text_safe(run_dir / "handoff.md", 16000),
        "message_board": read_text_safe(run_dir / "message-board.md", 16000),
        "supervisor_log": read_text_safe(run_dir / "supervisor.log", 12000),
    }


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Telemetry · Orchestrator Mission Control</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Syne:wght@600;700;800&display=swap" rel="stylesheet" />
<style>
  :root {
    --bg: #070a0f;
    --bg-elevated: #0e131c;
    --bg-inset: #090d14;
    --border: rgba(148, 163, 184, 0.16);
    --border-bright: rgba(148, 163, 184, 0.34);
    --text: #eef2f7;
    --muted: #7c8aa0;
    --amber: #f59e0b;
    --amber-dim: rgba(245, 158, 11, 0.14);
    --emerald: #10b981;
    --emerald-dim: rgba(16, 185, 129, 0.14);
    --cyan: #22d3ee;
    --cyan-dim: rgba(34, 211, 238, 0.12);
    --crimson: #ef4444;
    --crimson-dim: rgba(239, 68, 68, 0.15);
    --font-display: 'Syne', ui-sans-serif, system-ui, sans-serif;
    --font-mono: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  }

  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; min-height: 100%; }

  body {
    background-color: var(--bg);
    background-image:
      radial-gradient(ellipse 75% 45% at 15% -5%, rgba(245, 158, 11, 0.10), transparent 65%),
      radial-gradient(ellipse 65% 40% at 88% 0%, rgba(34, 211, 238, 0.08), transparent 60%),
      linear-gradient(rgba(148, 163, 184, 0.04) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148, 163, 184, 0.04) 1px, transparent 1px);
    background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
    color: var(--text);
    font-family: var(--font-mono);
    font-size: 13px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }

  .shell {
    max-width: 1440px;
    margin: 0 auto;
    padding: 24px 24px 48px;
  }

  @keyframes riseIn {
    from { opacity: 0; transform: translateY(10px); }
    to   { opacity: 1; transform: translateY(0); }
  }
  @keyframes pulseBeacon {
    0%, 100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.55); opacity: 1; }
    60%      { box-shadow: 0 0 0 8px rgba(16, 185, 129, 0); opacity: 0.75; }
  }

  /* Header */
  .topbar {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-end;
    gap: 16px;
    padding-bottom: 18px;
    margin-bottom: 20px;
    border-bottom: 1px solid var(--border);
    animation: riseIn 0.35s ease both;
  }
  .eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 11px;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: var(--amber);
    margin-bottom: 6px;
  }
  .beacon {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--emerald);
    animation: pulseBeacon 2.2s infinite;
  }
  .beacon.warn { background: var(--amber); }
  .beacon.err  { background: var(--crimson); }

  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-size: clamp(24px, 3vw, 34px);
    font-weight: 800;
    letter-spacing: -0.02em;
    line-height: 1.08;
    color: var(--text);
  }
  .subline {
    margin-top: 6px;
    color: var(--muted);
    font-size: 12px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }
  .ts-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 2px 9px;
    border-radius: 4px;
    background: var(--cyan-dim);
    border: 1px solid rgba(34, 211, 238, 0.35);
    color: var(--cyan);
    text-decoration: none;
    font-size: 11px;
  }
  .ts-pill:hover { background: rgba(34, 211, 238, 0.22); }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  .status-chip {
    padding: 6px 12px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    border: 1px solid var(--border-bright);
    background: var(--bg-elevated);
  }
  .status-chip.ok   { color: var(--emerald); border-color: rgba(16, 185, 129, 0.45); background: var(--emerald-dim); }
  .status-chip.warn { color: var(--amber);   border-color: rgba(245, 158, 11, 0.45); background: var(--amber-dim); }
  .status-chip.err  { color: var(--crimson); border-color: rgba(239, 68, 68, 0.5);   background: var(--crimson-dim); }

  button {
    font-family: var(--font-mono);
    font-size: 12px;
    font-weight: 500;
    color: var(--text);
    background: var(--bg-elevated);
    border: 1px solid var(--border-bright);
    border-radius: 4px;
    padding: 7px 12px;
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s, transform 0.1s;
  }
  button:hover { border-color: var(--amber); background: #141b27; }
  button:active { transform: translateY(1px); }
  button.primary {
    background: var(--amber);
    color: #090d14;
    border-color: var(--amber);
    font-weight: 600;
  }
  button.primary:hover { background: #fbbf24; border-color: #fbbf24; }
  button.cyan-btn {
    background: var(--cyan-dim);
    color: var(--cyan);
    border-color: rgba(34, 211, 238, 0.45);
  }
  button.cyan-btn:hover { background: rgba(34, 211, 238, 0.22); }

  /* Bento Telemetry Grid */
  .bento {
    display: grid;
    grid-template-columns: repeat(12, 1fr);
    gap: 16px;
    margin-bottom: 16px;
  }
  .span-7 { grid-column: span 7; }
  .span-5 { grid-column: span 5; }
  .span-12 { grid-column: span 12; }
  .span-6 { grid-column: span 6; }

  @media (max-width: 960px) {
    .span-7, .span-5, .span-6 { grid-column: span 12; }
  }

  .panel {
    position: relative;
    background: linear-gradient(180deg, rgba(16, 22, 33, 0.94), rgba(10, 14, 21, 0.96));
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 18px;
    animation: riseIn 0.42s ease both;
  }
  .panel::before {
    content: "";
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: linear-gradient(90deg, var(--amber), transparent 65%);
    opacity: 0.55;
    border-radius: 6px 6px 0 0;
  }
  .panel.cyan-top::before { background: linear-gradient(90deg, var(--cyan), transparent 65%); }
  .panel.emerald-top::before { background: linear-gradient(90deg, var(--emerald), transparent 65%); }

  .panel-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 10px;
    margin-bottom: 14px;
  }
  .panel-title {
    margin: 0;
    font-family: var(--font-display);
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--text);
  }
  .muted { color: var(--muted); font-size: 11.5px; }

  /* Countdown Hero */
  .countdown-hero {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
    padding: 14px 16px;
    border-radius: 5px;
    background: var(--bg-inset);
    border: 1px solid var(--border);
    margin-bottom: 14px;
  }
  .countdown-val {
    font-size: clamp(26px, 3.2vw, 38px);
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
    color: var(--amber);
    line-height: 1.1;
  }
  .countdown-val.expired { color: var(--crimson); }
  .countdown-meta {
    text-align: right;
    font-size: 12px;
    color: var(--muted);
  }
  .countdown-meta strong { color: var(--text); font-weight: 600; display: block; }

  .kv-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 10px;
    margin-bottom: 14px;
  }
  .kv {
    padding: 9px 11px;
    background: var(--bg-inset);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .kv-label {
    font-size: 10px;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 3px;
  }
  .kv-value {
    font-size: 13px;
    font-weight: 600;
    color: var(--text);
    word-break: break-all;
  }

  .controls {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    margin-top: 10px;
  }
  input[type=datetime-local] {
    font-family: var(--font-mono);
    font-size: 12px;
    background: var(--bg-inset);
    color: var(--text);
    border: 1px solid var(--border-bright);
    border-radius: 4px;
    padding: 6px 10px;
    color-scheme: dark;
  }
  .toast {
    margin-top: 8px;
    font-size: 12px;
    color: var(--emerald);
    min-height: 18px;
  }

  /* Segmented Quota Bars */
  .quota-row { margin-bottom: 14px; }
  .quota-row:last-child { margin-bottom: 0; }
  .quota-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 10px;
    margin-bottom: 5px;
    font-size: 12px;
  }
  .quota-pct { font-variant-numeric: tabular-nums; font-weight: 600; }
  .quota-pct.high { color: var(--emerald); }
  .quota-pct.mid  { color: var(--amber); }
  .quota-pct.low  { color: var(--crimson); }
  .meter {
    position: relative;
    height: 10px;
    background: var(--bg-inset);
    border: 1px solid var(--border);
    border-radius: 2px;
    overflow: hidden;
  }
  .meter-fill {
    height: 100%;
    transition: width 0.4s cubic-bezier(0.22, 1, 0.36, 1);
    background-image: repeating-linear-gradient(
      90deg,
      currentColor 0px,
      currentColor 10px,
      rgba(7, 10, 15, 0.45) 10px,
      rgba(7, 10, 15, 0.45) 12px
    );
  }
  .meter-fill.high { color: var(--emerald); }
  .meter-fill.mid  { color: var(--amber); }
  .meter-fill.low  { color: var(--crimson); }

  /* Waves Table */
  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); font-variant-numeric: tabular-nums; }
  th {
    font-size: 10.5px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--muted);
    font-weight: 500;
  }
  tbody tr:hover { background: rgba(148, 163, 184, 0.05); }
  .pill {
    display: inline-block;
    padding: 1px 7px;
    border-radius: 3px;
    font-size: 11px;
    font-weight: 600;
  }
  .pill.ok  { background: var(--emerald-dim); color: var(--emerald); }
  .pill.err { background: var(--crimson-dim); color: var(--crimson); }
  .pill.dim { background: rgba(148, 163, 184, 0.12); color: var(--muted); }

  /* Log & State Viewers */
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 12px;
  }
  .tab {
    padding: 5px 11px;
    font-size: 11.5px;
    border-radius: 4px;
    background: var(--bg-inset);
    border: 1px solid var(--border);
    color: var(--muted);
    cursor: pointer;
  }
  .tab.active {
    color: var(--amber);
    border-color: rgba(245, 158, 11, 0.55);
    background: var(--amber-dim);
  }
  pre {
    margin: 0;
    padding: 14px;
    background: var(--bg-inset);
    border: 1px solid var(--border);
    border-radius: 4px;
    overflow: auto;
    max-height: 360px;
    font-family: var(--font-mono);
    font-size: 12px;
    line-height: 1.5;
    white-space: pre-wrap;
    color: #d6dfec;
  }
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div>
      <div class="eyebrow"><span class="beacon" id="beacon"></span>ORCHESTRATOR TELEMETRY</div>
      <h1 id="title">Initializing Run…</h1>
      <div class="subline">
        <span id="subtitle">Connecting to local state</span>
        <a id="tsLink" class="ts-pill" style="display:none;" target="_blank" rel="noopener">Tailscale HTTPS</a>
      </div>
    </div>
    <div class="actions">
      <span class="status-chip" id="stateBadge">loading</span>
      <button onclick="refreshUsage()">Poll Quotas</button>
      <button onclick="fetchState()">Sync Now</button>
    </div>
  </header>

  <section class="bento">
    <!-- Left: Schedule & Cutoff Console -->
    <div class="panel span-7" style="animation-delay:0.05s">
      <div class="panel-head">
        <h2 class="panel-title">Schedule &amp; Activation</h2>
        <span class="muted" id="clockStamp">--:--:--</span>
      </div>

      <div class="countdown-hero">
        <div>
          <div class="kv-label">Hard Cutoff Countdown</div>
          <div class="countdown-val" id="countdownVal">--:--:--</div>
        </div>
        <div class="countdown-meta">
          <span class="kv-label">Target End Time</span>
          <strong id="cutoffTarget">Not configured</strong>
        </div>
      </div>

      <div class="kv-grid" id="kvGrid"></div>

      <div class="controls">
        <button onclick="bumpCutoff(-30)">-30m</button>
        <button onclick="bumpCutoff(30)">+30m</button>
        <button onclick="bumpCutoff(60)">+1h</button>
        <button onclick="bumpCutoff(120)">+2h</button>
        <input type="datetime-local" id="exactCutoff" aria-label="Exact end time" />
        <button class="primary" onclick="setExactCutoff()">Set End Time</button>
        <button class="cyan-btn" id="resumeNowBtn" style="display:none;" onclick="triggerResumeNow()">Hand Off Now</button>
      </div>
      <div class="toast" id="cutoffMsg"></div>
    </div>

    <!-- Right: Usage Quotas -->
    <div class="panel cyan-top span-5" style="animation-delay:0.10s">
      <div class="panel-head">
        <h2 class="panel-title">Quota Remaining</h2>
        <span class="muted" id="usageMeta">Polling…</span>
      </div>
      <div id="usageBox"></div>
    </div>

    <!-- Full width: Recent Waves -->
    <div class="panel emerald-top span-12" style="animation-delay:0.15s">
      <div class="panel-head">
        <h2 class="panel-title">Execution Waves</h2>
        <span class="muted" id="waveCount">0 recorded</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Wave</th><th>Timestamp</th><th>Provider</th><th>Mode</th>
              <th>Outcome</th><th>Progress</th><th>Duration</th><th>HEAD</th>
            </tr>
          </thead>
          <tbody id="wavesBody">
            <tr><td colspan="8" class="muted">No waves recorded yet.</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Split: Live State Files -->
    <div class="panel span-6" style="animation-delay:0.20s">
      <div class="panel-head">
        <h2 class="panel-title">Mission State</h2>
        <div class="tabs" id="leftTabs">
          <button class="tab active" onclick="selectLeftTab('handoff', this)">handoff.md</button>
          <button class="tab" onclick="selectLeftTab('ledger', this)">ledger.md</button>
        </div>
      </div>
      <pre id="leftPre">(loading)</pre>
    </div>

    <div class="panel cyan-top span-6" style="animation-delay:0.24s">
      <div class="panel-head">
        <h2 class="panel-title">Comms &amp; Supervisor</h2>
        <div class="tabs" id="rightTabs">
          <button class="tab active" onclick="selectRightTab('supervisor_log', this)">supervisor.log</button>
          <button class="tab" onclick="selectRightTab('message_board', this)">message-board.md</button>
        </div>
      </div>
      <pre id="rightPre">(loading)</pre>
    </div>
  </section>
</div>

<script>
let LAST_DATA = null;
let LEFT_TAB = 'handoff';
let RIGHT_TAB = 'supervisor_log';

function esc(str) {
  return String(str ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}
function fmtDuration(sec) {
  if (sec === null || sec === undefined) return 'n/a';
  const sign = sec < 0 ? '-' : '';
  sec = Math.abs(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return sign + String(h).padStart(2,'0') + 'h ' + String(m).padStart(2,'0') + 'm ' + String(s).padStart(2,'0') + 's';
}
function tierClass(pct) { return pct <= 15 ? 'low' : pct <= 40 ? 'mid' : 'high'; }
function renderMeter(label, pct, detail) {
  const clamped = Math.max(0, Math.min(100, Math.round(pct)));
  const cls = tierClass(clamped);
  return `
    <div class="quota-row">
      <div class="quota-head">
        <span>${esc(label)}</span>
        <span class="quota-pct ${cls}">${clamped}% <span class="muted">${detail ? '· ' + esc(detail) : ''}</span></span>
      </div>
      <div class="meter"><div class="meter-fill ${cls}" style="width:${clamped}%"></div></div>
    </div>`;
}

function selectLeftTab(key, btn) {
  LEFT_TAB = key;
  document.querySelectorAll('#leftTabs .tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderDocs();
}
function selectRightTab(key, btn) {
  RIGHT_TAB = key;
  document.querySelectorAll('#rightTabs .tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderDocs();
}
function renderDocs() {
  if (!LAST_DATA) return;
  document.getElementById('leftPre').textContent = LAST_DATA[LEFT_TAB] || '(empty)';
  document.getElementById('rightPre').textContent = LAST_DATA[RIGHT_TAB] || '(empty)';
}

async function fetchState() {
  const res = await fetch('/api/state');
  const d = await res.json();
  LAST_DATA = d;

  document.getElementById('title').textContent = d.run_id;
  document.getElementById('subtitle').textContent = d.run_dir;
  document.getElementById('clockStamp').textContent = 'SYNC ' + d.now;

  const tsLink = document.getElementById('tsLink');
  if (d.tailscale_url) {
    tsLink.href = d.tailscale_url;
    tsLink.textContent = 'TAILSCALE · ' + d.tailscale_url.replace(/^https?:\\/\\//, '');
    tsLink.style.display = 'inline-flex';
  } else {
    tsLink.style.display = 'none';
  }

  const st = d.status.state || (d.complete ? 'complete' : 'interactive');
  const mood = (st === 'complete' || st === 'running_wave' || st === 'running') ? 'ok' : (st === 'circuit_open' ? 'err' : 'warn');
  const badge = document.getElementById('stateBadge');
  badge.textContent = st.replace(/_/g, ' ');
  badge.className = 'status-chip ' + mood;
  document.getElementById('beacon').className = 'beacon ' + (mood === 'ok' ? '' : mood);

  // Cutoff hero
  const c = d.cutoff;
  const cdEl = document.getElementById('countdownVal');
  if (c.exists) {
    cdEl.textContent = fmtDuration(c.remaining_seconds);
    cdEl.className = 'countdown-val' + ((c.remaining_seconds ?? 0) <= 0 ? ' expired' : '');
    document.getElementById('cutoffTarget').textContent = c.cutoff;
  } else {
    cdEl.textContent = 'UNSET';
    cdEl.className = 'countdown-val';
    document.getElementById('cutoffTarget').textContent = 'Set end time below';
  }

  const kvs = [
    ['Active Provider', d.status.provider ? `${d.status.provider} (${d.status.mode || 'build'})` : 'Idle'],
    ['Next Quota Poll', d.status.sleep_s ? 'in ~' + fmtDuration(d.status.sleep_s) : 'On schedule'],
    ['No-Progress Streak', String(d.status.no_progress_streak ?? 0)],
    ['Git HEAD', d.status.head || 'n/a'],
  ];
  document.getElementById('kvGrid').innerHTML = kvs.map(([k, v]) => `
    <div class="kv"><div class="kv-label">${esc(k)}</div><div class="kv-value">${esc(v)}</div></div>
  `).join('');

  document.getElementById('resumeNowBtn').style.display = (st === 'waiting_for_sol_80' && !d.resume_now) ? 'inline-block' : 'none';

  // Usage meters
  document.getElementById('usageMeta').textContent = d.usage.updated_at ? 'Updated ' + d.usage.updated_at : 'Polling…';
  let uHtml = '';
  const agy = d.usage.antigravity || {};
  if (agy.status === 'ok' && Array.isArray(agy.groups)) {
    for (const g of agy.groups) {
      for (const b of (g.buckets || [])) {
        const pct = (b.remaining_fraction ?? 0) * 100;
        uHtml += renderMeter(`Antigravity · ${g.name || 'pool'} (${b.window || b.label || 'bucket'})`, pct, b.reset_time ? 'resets ' + b.reset_time : '');
      }
    }
  } else {
    uHtml += `<div class="muted" style="margin-bottom:8px;">Antigravity: ${esc(agy.status || 'n/a')} ${agy.reason ? '(' + esc(agy.reason) + ')' : ''}</div>`;
  }
  const ou = d.usage.openusage || {};
  if (ou.status === 'ok' && Array.isArray(ou.snapshots)) {
    for (const s of ou.snapshots) {
      const m = s.metrics || {};
      if (m.rate_limit_primary && m.rate_limit_primary.remaining !== undefined) {
        uHtml += renderMeter(`${s.provider_id} · 5h window`, m.rate_limit_primary.remaining, m.rate_limit_primary.reset_at || '');
      }
      if (m.rate_limit_secondary && m.rate_limit_secondary.remaining !== undefined) {
        uHtml += renderMeter(`${s.provider_id} · 7d window`, m.rate_limit_secondary.remaining, m.rate_limit_secondary.reset_at || '');
      }
    }
  } else {
    uHtml += `<div class="muted">OpenUsage: ${esc(ou.status || 'n/a')} ${ou.reason ? '(' + esc(ou.reason) + ')' : ''}</div>`;
  }
  document.getElementById('usageBox').innerHTML = uHtml || '<div class="muted">No quota telemetry yet.</div>';

  // Waves table
  const tbody = document.getElementById('wavesBody');
  const metrics = d.metrics || [];
  document.getElementById('waveCount').textContent = metrics.length + ' recorded';
  if (metrics.length) {
    tbody.innerHTML = metrics.slice().reverse().map(w => `
      <tr>
        <td>#${esc(w.wave)}</td>
        <td>${esc(w.ts)}</td>
        <td>${esc(w.provider)}</td>
        <td>${esc(w.mode)}</td>
        <td><span class="pill ${w.success ? 'ok' : 'err'}">${w.success ? 'OK' : 'FAIL'}</span></td>
        <td><span class="pill ${w.progress ? 'ok' : 'dim'}">${w.progress ? 'YES' : 'NO'}</span></td>
        <td>${esc(w.duration_s)}s</td>
        <td><code>${esc(w.head || '')}</code></td>
      </tr>`).join('');
  } else {
    tbody.innerHTML = '<tr><td colspan="8" class="muted">No waves recorded yet.</td></tr>';
  }

  renderDocs();
}

async function bumpCutoff(mins) {
  const res = await fetch('/api/cutoff', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ delta_minutes: mins }),
  });
  const d = await res.json();
  document.getElementById('cutoffMsg').textContent = d.cutoff ? 'Cutoff shifted -> ' + d.cutoff : (d.error || 'Failed');
  fetchState();
}
async function setExactCutoff() {
  const val = document.getElementById('exactCutoff').value;
  if (!val) return;
  const res = await fetch('/api/cutoff', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cutoff: val }),
  });
  const d = await res.json();
  document.getElementById('cutoffMsg').textContent = d.cutoff ? 'Cutoff locked -> ' + d.cutoff : (d.error || 'Failed');
  fetchState();
}
async function triggerResumeNow() {
  await fetch('/api/resume-now', { method: 'POST' });
  document.getElementById('cutoffMsg').textContent = 'Signaled resume-now — supervisor will hand off shortly.';
  fetchState();
}
async function refreshUsage() {
  document.getElementById('usageMeta').textContent = 'Polling…';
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
    """Locate the Tailscale CLI on PATH or the macOS Tailscale app bundle."""
    found = shutil.which("tailscale")
    if found:
        return found
    mac_cli = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    if mac_cli.is_file() and os.access(mac_cli, os.X_OK):
        return str(mac_cli)
    return None


def start_tailscale_serve(port: int, mode: str) -> tuple[str | None, str | None]:
    """Start private Tailscale Serve HTTPS proxy on <port> -> http://127.0.0.1:<port>."""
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

    try:
        subprocess.run(
            [ts_bin, "serve", "--bg", "--yes", f"--https={port}", f"http://127.0.0.1:{port}"],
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
    """Cleanly tear down the Tailscale Serve route on exit."""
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

    ts_url, ts_bin = (None, None)
    if args.host in ("127.0.0.1", "localhost"):
        ts_url, ts_bin = start_tailscale_serve(port, args.tailscale)
        if ts_bin:
            atexit.register(stop_tailscale_serve, ts_bin, port)

    SERVER_META["local_url"] = local_url
    SERVER_META["tailscale_url"] = ts_url

    def handle_sigterm(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_sigterm)

    url_lines = [local_url]
    if ts_url:
        url_lines.append(ts_url)
    (run_dir / "progress-url.txt").write_text("\n".join(url_lines) + "\n")

    cutoff_info = get_cutoff_info(run_dir)
    cutoff_str = (
        f"{cutoff_info['cutoff']} ({fmt_duration_short(cutoff_info['remaining_seconds'])} left)"
        if cutoff_info.get("exists") else "not set"
    )

    print("=== Orchestrator Progress Server ===", flush=True)
    print(f"Run ID    : {run_dir.name}", flush=True)
    print(f"Run Dir   : {run_dir}", flush=True)
    print(f"Local URL : {local_url}", flush=True)
    if ts_url:
        print(f"Tailscale : {ts_url} (private tailnet HTTPS)", flush=True)
    else:
        print(f"Tailscale : inactive (mode={args.tailscale})", flush=True)
    print(f"Cutoff    : {cutoff_str}", flush=True)
    print(f"Polling   : quotas every {args.poll_seconds}s | state/waves every {args.watch_seconds}s", flush=True)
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

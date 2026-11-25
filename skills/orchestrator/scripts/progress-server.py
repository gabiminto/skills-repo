#!/usr/bin/env python3
"""Zero-dependency local Progress Update Server for Orchestrator & Bounce Orchestration.

Serves a live auto-refreshing web dashboard + JSON API showing:
- Live provider usage limits (Antigravity `agy -p /usage` & OpenUsage daemon)
- Activation timers (hard cutoff countdown, next sleep/retry/review, provider resets)
- Progress report (status.json, metrics.jsonl, ledger.md, handoff.md, message-board.md, supervisor.log)
- Interactive controls to adjust the bounce orchestration end time (cutoff) live

Usage:
  python3 progress-server.py --run-dir .opencode-orch/<run-id> [--host 127.0.0.1] [--port 8765]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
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


def usage_poller_loop(interval_s: int = 60) -> None:
    while True:
        poll_usage_once()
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
        # Accept HTML datetime-local ("YYYY-MM-DDTHH:MM") or full ISO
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

    # Log adjustment so supervisor.log reflects live user edits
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
<title>Orchestrator Progress Server</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --accent:#58a6ff; --green:#3fb950; --yellow:#d29922; --red:#f85149; }
  * { box-sizing:border-box; }
  body { margin:0; padding:20px; font-family:ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); }
  h1,h2,h3 { margin:0 0 10px; font-weight:600; }
  .top { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; margin-bottom:18px; }
  .badge { display:inline-block; padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600; background:#21262d; border:1px solid var(--border); }
  .badge.ok { color:var(--green); border-color:var(--green); }
  .badge.warn { color:var(--yellow); border-color:var(--yellow); }
  .badge.err { color:var(--red); border-color:var(--red); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:14px; margin-bottom:14px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:14px; }
  .muted { color:var(--muted); font-size:12px; }
  .row { display:flex; justify-content:space-between; align-items:center; gap:8px; margin:6px 0; }
  .bar { height:8px; border-radius:4px; background:#21262d; overflow:hidden; margin:4px 0 10px; }
  .bar > div { height:100%; background:var(--accent); transition:width .3s; }
  .bar > div.low { background:var(--red); }
  .bar > div.mid { background:var(--yellow); }
  .bar > div.high { background:var(--green); }
  button { background:#21262d; color:var(--text); border:1px solid var(--border); border-radius:6px; padding:6px 10px; cursor:pointer; font-size:12px; }
  button:hover { border-color:var(--accent); }
  button.primary { background:#1f6feb; border-color:#388bfd; }
  input[type=datetime-local] { background:#0d1117; color:var(--text); border:1px solid var(--border); border-radius:6px; padding:5px 8px; font-size:12px; }
  pre { background:#0d1117; border:1px solid var(--border); border-radius:8px; padding:10px; overflow:auto; max-height:280px; font-size:12px; line-height:1.45; white-space:pre-wrap; margin:8px 0 0; }
  table { width:100%; border-collapse:collapse; font-size:12px; }
  th,td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--border); }
  th { color:var(--muted); font-weight:500; }
  .controls { display:flex; flex-wrap:wrap; gap:6px; align-items:center; margin-top:8px; }
</style>
</head>
<body>
<div class="top">
  <div>
    <h1 id="title">Orchestrator Progress</h1>
    <div class="muted" id="subtitle">Loading...</div>
  </div>
  <div style="display:flex;gap:8px;align-items:center;">
    <span class="badge" id="stateBadge">loading</span>
    <button onclick="refreshUsage()">Refresh Usage</button>
    <button onclick="fetchState()">Refresh Now</button>
  </div>
</div>

<div class="grid">
  <div class="card">
    <h3>Schedule &amp; Activation</h3>
    <div id="scheduleBox" class="muted">Loading...</div>
    <div class="controls" id="cutoffControls">
      <button onclick="bumpCutoff(-30)">-30m</button>
      <button onclick="bumpCutoff(30)">+30m</button>
      <button onclick="bumpCutoff(60)">+1h</button>
      <button onclick="bumpCutoff(120)">+2h</button>
    </div>
    <div class="controls">
      <input type="datetime-local" id="exactCutoff" />
      <button class="primary" onclick="setExactCutoff()">Set End Time</button>
      <button id="resumeNowBtn" style="display:none;" onclick="triggerResumeNow()">Hand Off Now</button>
    </div>
    <div class="muted" id="cutoffMsg" style="margin-top:6px;"></div>
  </div>

  <div class="card">
    <h3>Usage Limits (Remaining)</h3>
    <div class="muted" id="usageMeta">Polling...</div>
    <div id="usageBox" style="margin-top:8px;"></div>
  </div>
</div>

<div class="card" style="margin-bottom:14px;">
  <h3>Recent Waves</h3>
  <table>
    <thead><tr><th>#</th><th>Time</th><th>Provider</th><th>Mode</th><th>Result</th><th>Progress</th><th>Duration</th><th>HEAD</th></tr></thead>
    <tbody id="wavesBody"><tr><td colspan="8" class="muted">No waves yet</td></tr></tbody>
  </table>
</div>

<div class="grid">
  <div class="card"><h3>Current Handoff (handoff.md)</h3><pre id="handoffPre"></pre></div>
  <div class="card"><h3>Task Ledger (ledger.md)</h3><pre id="ledgerPre"></pre></div>
</div>

<div class="grid">
  <div class="card"><h3>Message Board (message-board.md)</h3><pre id="boardPre"></pre></div>
  <div class="card"><h3>Supervisor Log (supervisor.log)</h3><pre id="logPre"></pre></div>
</div>

<script>
function fmtDuration(sec) {
  if (sec === null || sec === undefined) return 'n/a';
  const sign = sec < 0 ? '-' : '';
  sec = Math.abs(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return sign + (h ? h + 'h ' : '') + m + 'm ' + s + 's';
}
function barClass(pct) { return pct <= 15 ? 'low' : pct <= 40 ? 'mid' : 'high'; }
function renderBar(label, pct, detail) {
  const clamped = Math.max(0, Math.min(100, Math.round(pct)));
  return `<div class="row"><span>${label}</span><span class="muted">${clamped}% left ${detail ? '· ' + detail : ''}</span></div>
          <div class="bar"><div class="${barClass(clamped)}" style="width:${clamped}%"></div></div>`;
}
async function fetchState() {
  const res = await fetch('/api/state');
  const d = await res.json();
  document.getElementById('title').textContent = 'Progress: ' + d.run_id;
  document.getElementById('subtitle').textContent = `${d.run_dir} · updated ${d.now}`;

  const st = d.status.state || (d.complete ? 'complete' : 'interactive');
  const badge = document.getElementById('stateBadge');
  badge.textContent = st;
  badge.className = 'badge ' + (st === 'complete' || st === 'running_wave' || st === 'running' ? 'ok' : (st === 'circuit_open' ? 'err' : 'warn'));

  // Schedule & activation
  const c = d.cutoff;
  let sched = [];
  if (c.exists) {
    sched.push(`<div class="row"><span>Hard Cutoff</span><strong>${c.cutoff}</strong></div>`);
    sched.push(`<div class="row"><span>Time Remaining</span><span>${fmtDuration(c.remaining_seconds)}</span></div>`);
  } else {
    sched.push(`<div class="muted">No bounce cutoff file yet. Set an end time below to create one.</div>`);
  }
  if (d.status.provider) sched.push(`<div class="row"><span>Active Wave</span><span>${d.status.provider} (${d.status.mode || 'build'})</span></div>`);
  if (d.status.sleep_s) sched.push(`<div class="row"><span>Next Quota Poll</span><span>in ~${fmtDuration(d.status.sleep_s)}</span></div>`);
  if (d.status.no_progress_streak) sched.push(`<div class="row"><span>No-Progress Streak</span><span>${d.status.no_progress_streak}</span></div>`);
  if (d.status.head) sched.push(`<div class="row"><span>Git HEAD</span><code>${d.status.head}</code></div>`);
  document.getElementById('scheduleBox').innerHTML = sched.join('');
  document.getElementById('resumeNowBtn').style.display = (st === 'waiting_for_sol_80' && !d.resume_now) ? 'inline-block' : 'none';

  // Usage
  document.getElementById('usageMeta').textContent = 'Last polled: ' + (d.usage.updated_at || 'pending...');
  let uHtml = '';
  const agy = d.usage.antigravity || {};
  if (agy.status === 'ok' && Array.isArray(agy.groups)) {
    for (const g of agy.groups) {
      for (const b of (g.buckets || [])) {
        const pct = (b.remaining_fraction ?? 0) * 100;
        uHtml += renderBar(`Antigravity · ${g.name || 'pool'} (${b.window || b.label || 'bucket'})`, pct, b.reset_time ? 'resets ' + b.reset_time : '');
      }
    }
  } else {
    uHtml += `<div class="muted">Antigravity: ${agy.status || 'n/a'} ${agy.reason ? '(' + agy.reason + ')' : ''}</div>`;
  }
  const ou = d.usage.openusage || {};
  if (ou.status === 'ok' && Array.isArray(ou.snapshots)) {
    for (const s of ou.snapshots) {
      const m = s.metrics || {};
      if (m.rate_limit_primary && m.rate_limit_primary.remaining !== undefined) {
        uHtml += renderBar(`${s.provider_id} · 5h window`, m.rate_limit_primary.remaining, m.rate_limit_primary.reset_at || '');
      }
      if (m.rate_limit_secondary && m.rate_limit_secondary.remaining !== undefined) {
        uHtml += renderBar(`${s.provider_id} · 7d window`, m.rate_limit_secondary.remaining, m.rate_limit_secondary.reset_at || '');
      }
    }
  } else {
    uHtml += `<div class="muted">OpenUsage: ${ou.status || 'n/a'} ${ou.reason ? '(' + ou.reason + ')' : ''}</div>`;
  }
  document.getElementById('usageBox').innerHTML = uHtml || '<div class="muted">No quota metrics available yet.</div>';

  // Waves
  const tbody = document.getElementById('wavesBody');
  if (d.metrics && d.metrics.length) {
    tbody.innerHTML = d.metrics.slice().reverse().map(w => `
      <tr>
        <td>${w.wave}</td><td>${w.ts}</td><td>${w.provider}</td><td>${w.mode}</td>
        <td>${w.success ? 'ok' : 'fail'}</td><td>${w.progress ? 'yes' : 'no'}</td>
        <td>${w.duration_s}s</td><td><code>${w.head || ''}</code></td>
      </tr>`).join('');
  }

  document.getElementById('handoffPre').textContent = d.handoff || '(empty)';
  document.getElementById('ledgerPre').textContent = d.ledger || '(empty)';
  document.getElementById('boardPre').textContent = d.message_board || '(empty)';
  document.getElementById('logPre').textContent = d.supervisor_log || '(no supervisor.log yet)';
}
async function bumpCutoff(mins) {
  const res = await fetch('/api/cutoff', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({delta_minutes: mins}) });
  const d = await res.json();
  document.getElementById('cutoffMsg').textContent = d.cutoff ? 'Updated end time to ' + d.cutoff : (d.error || 'Failed');
  fetchState();
}
async function setExactCutoff() {
  const val = document.getElementById('exactCutoff').value;
  if (!val) return;
  const res = await fetch('/api/cutoff', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({cutoff: val}) });
  const d = await res.json();
  document.getElementById('cutoffMsg').textContent = d.cutoff ? 'Updated end time to ' + d.cutoff : (d.error || 'Failed');
  fetchState();
}
async function triggerResumeNow() {
  await fetch('/api/resume-now', { method:'POST' });
  document.getElementById('cutoffMsg').textContent = 'Touched resume-now; supervisor will take over shortly.';
  fetchState();
}
async function refreshUsage() {
  document.getElementById('usageMeta').textContent = 'Refreshing...';
  await fetch('/api/refresh-usage', { method:'POST' });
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
            return  # Keep the Rex pane clean

        def _send(self, code: int, body: bytes, content_type: str):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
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
                    self._send(200, json.dumps(info).encode("utf-8"), "application/json")
                except (ValueError, OSError) as exc:
                    self._send(400, json.dumps({"error": str(exc)}).encode("utf-8"), "application/json")
            elif path == "/api/resume-now":
                (run_dir / "resume-now").touch()
                self._send(200, b'{"ok":true}', "application/json")
            elif path == "/api/refresh-usage":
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
    import shutil
    found = shutil.which("tailscale")
    if found:
        return found
    mac_cli = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    if mac_cli.is_file() and os.access(mac_cli, os.X_OK):
        return str(mac_cli)
    return None


def start_tailscale_serve(port: int, mode: str) -> tuple[str | None, str | None]:
    """Start private Tailscale Serve HTTPS proxy on <port> -> http://127.0.0.1:<port>.

    Returns (tailscale_https_url, tailscale_bin_used_for_cleanup).
    """
    if mode == "off":
        return None, None
    ts_bin = find_tailscale()
    if not ts_bin:
        if mode == "on":
            print("Tailscale: CLI not found; serving locally only.", flush=True)
        return None, None

    try:
        status_raw = subprocess.check_output(
            [ts_bin, "status", "--json"],
            stderr=subprocess.DEVNULL, text=True, timeout=5
        )
        status_data = json.loads(status_raw)
        if status_data.get("BackendState") != "Running":
            if mode == "on":
                print("Tailscale: not connected; serving locally only.", flush=True)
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
        print(
            f"Tailscale Serve unavailable ({err_text.strip() or type(exc).__name__}); "
            "enable HTTPS Certificates in Tailscale DNS settings, or run with --no-tailscale.",
            flush=True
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
    parser.add_argument("--tailscale", choices=("auto", "on", "off"), default="auto")
    args = parser.parse_args()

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

    def handle_sigterm(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_sigterm)

    url_lines = [local_url]
    if ts_url:
        url_lines.append(ts_url)
    (run_dir / "progress-url.txt").write_text("\n".join(url_lines) + "\n")

    threading.Thread(target=usage_poller_loop, args=(args.poll_seconds,), daemon=True).start()

    print("=== Orchestrator Progress Server ===", flush=True)
    print(f"Run Dir   : {run_dir}", flush=True)
    print(f"Local URL : {local_url}", flush=True)
    if ts_url:
        print(f"Tailscale : {ts_url} (private tailnet HTTPS)", flush=True)
    print("Features  : live usage limits, activation timers, progress report, live cutoff editor", flush=True)
    print("Press Ctrl+C to stop.", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nProgress server stopped.", flush=True)
    finally:
        server.server_close()
        stop_tailscale_serve(ts_bin, port)


if __name__ == "__main__":
    main()

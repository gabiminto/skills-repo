#!/usr/bin/env python3
"""Zero-dependency Progress Update Server for Orchestrator & Bounce Orchestration.

Serves a live auto-refreshing minimal two-tone schematic dashboard + JSON API with:
- Automatic OS dark/light theme sync (Auto / Light / Dark) + bundled SIL OFL fonts
- Live provider usage limits (Antigravity `agy -p /usage` & CodexBar CLI)
- Hard cutoff countdown, quick bumps, exact end-time editor, and `resume-now` trigger
- Delayed Requests (sleep-mode inbox): queue instructions while orchestrators sleep,
  choose `Respond back` or `Mark complete only`, edit/delete unread requests, and
  view one-way read receipts (visible to user only, never exposed to the model)
- Auto-recovery / Watchdog status view (watchdog.json + live PID liveness + backoffs)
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
import uuid
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

os.environ["PATH"] = (
    f"/opt/homebrew/bin:/usr/local/bin:/home/linuxbrew/.linuxbrew/bin:"
    f"{Path.home()}/.local/bin:{Path.home()}/.opencode/bin:{os.environ.get('PATH', '')}"
)
os.environ.setdefault("CODEXBAR_DISABLE_KEYCHAIN_ACCESS", "1")

REPO_FONTS_DIR = Path(__file__).resolve().parents[3] / "fonts"
FONT_MIME_TYPES = {
    ".otf": "font/otf",
    ".ttf": "font/ttf",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
}

USAGE_CACHE: dict = {
    "updated_at": None,
    "antigravity": {"status": "loading"},
    "codexbar": {"status": "loading"},
}
USAGE_LOCK = threading.Lock()
REQUESTS_LOCK = threading.Lock()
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


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fmt_duration_short(sec: int | None) -> str:
    if sec is None:
        return "n/a"
    sign = "-" if sec < 0 else ""
    sec = abs(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{sign}{h}h {m:02d}m {s:02d}s" if h else f"{sign}{m}m {s:02d}s"


def project_root(run_dir: Path) -> Path:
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
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        return dt.datetime.fromisoformat(normalized).astimezone(dt.timezone.utc).isoformat(timespec="milliseconds")
    except (ValueError, OverflowError, OSError):
        return ""


def wave_metrics(run_dir: Path, limit: int, *, newest_first: bool = False) -> list[dict]:
    root = project_root(run_dir)
    records = read_jsonl_safe(run_dir / "metrics.jsonl", limit=None if newest_first else limit)
    if newest_first:
        for wave in records:
            wave["ts_iso"] = timestamp_iso(wave.get("ts"))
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
                raw_prefix = prefix[0][:-1] + "+00:00" if prefix[0].endswith("Z") else prefix[0]
                started = dt.datetime.fromisoformat(raw_prefix)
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
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def read_jsonl_safe(path: Path, limit: int | None = 30) -> list[dict]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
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


# ---------------------------------------------------------------------------
# Delayed Requests / Sleep-Mode Inbox (with one-way read receipts)
# ---------------------------------------------------------------------------

def _requests_path(run_dir: Path) -> Path:
    return run_dir / "delayed-requests.json"


def _write_json_atomic(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(f".tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_delayed_requests(run_dir: Path) -> list[dict]:
    with REQUESTS_LOCK:
        data = read_json_safe(_requests_path(run_dir))
        items = data.get("requests")
        return list(items) if isinstance(items, list) else []


def _save_delayed_requests_unlocked(run_dir: Path, items: list[dict]) -> None:
    _write_json_atomic(_requests_path(run_dir), {"version": 1, "requests": items})


def render_model_inbox_markdown(items: list[dict], local_url: str | None = None) -> str:
    """Render ONLY active uncompleted requests for the model — NEVER expose read receipts."""
    active = [it for it in items if it.get("status") != "completed"]
    if not active:
        return ""
    lines = [
        "# Pending User Requests",
        "",
        "Handle these user requests immediately before other backlog work.",
        "",
    ]
    if local_url:
        lines.append(
            f"**First, acknowledge reading immediately:** "
            f"`curl -sS -X POST {local_url}/api/requests/mark-read "
            f"-H 'Content-Type: application/json' -d '{{\"viewer\":\"<your-agent-or-model>\"}}'`"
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
        lines.append(f"- **Instruction:** {it.get('text', '').strip()}")
        if local_url:
            lines.append(
                f"- **Mark read command (run before working):** `curl -sS -X POST {local_url}/api/requests/{it['id']}/read "
                f"-H 'Content-Type: application/json' -d '{{\"viewer\":\"<your-agent-or-model>\"}}'`"
            )
            if mode == "reply":
                lines.append(
                    f"- **Resolve command:** `curl -sS -X POST {local_url}/api/requests/{it['id']}/resolve "
                    f"-H 'Content-Type: application/json' -d '{{\"response\":\"<your concise reply>\",\"responder\":\"<your-agent-or-model>\"}}'`"
                )
            else:
                lines.append(
                    f"- **Resolve command:** `curl -sS -X POST {local_url}/api/requests/{it['id']}/resolve "
                    f"-H 'Content-Type: application/json' -d '{{\"responder\":\"<your-agent-or-model>\"}}'`"
                )
        lines.append("")
    return "\n".join(lines)


def _sync_model_inbox_file_unlocked(run_dir: Path, items: list[dict]) -> None:
    inbox_path = run_dir / "pending-user-requests.md"
    local_url = SERVER_META.get("localhost_url")
    if not local_url and (run_dir / "progress-url.txt").is_file():
        first_line = read_text_safe(run_dir / "progress-url.txt").splitlines()[:1]
        if first_line:
            local_url = first_line[0].strip()
    md = render_model_inbox_markdown(items, local_url=local_url)
    if md:
        inbox_path.write_text(md, encoding="utf-8")
    elif inbox_path.exists():
        try:
            inbox_path.unlink()
        except OSError:
            pass


def create_delayed_request(run_dir: Path, text: str, response_mode: str = "reply") -> dict:
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Request text cannot be empty")
    if response_mode not in ("reply", "complete_only"):
        raise ValueError("response_mode must be 'reply' or 'complete_only'")
    now = utc_now_iso()
    item = {
        "id": f"req_{uuid.uuid4().hex[:8]}",
        "text": cleaned[:4000],
        "response_mode": response_mode,
        "status": "pending",
        "created_at": now,
        "updated_at": now,
        "viewed_at": None,
        "viewed_by": None,
        "completed_at": None,
        "completed_by": None,
        "response": None,
    }
    with REQUESTS_LOCK:
        data = read_json_safe(_requests_path(run_dir))
        items = list(data.get("requests") or [])
        items.insert(0, item)
        _save_delayed_requests_unlocked(run_dir, items)
        _sync_model_inbox_file_unlocked(run_dir, items)
    return item


def edit_delayed_request(
    run_dir: Path,
    req_id: str,
    text: str | None = None,
    response_mode: str | None = None,
) -> dict:
    with REQUESTS_LOCK:
        data = read_json_safe(_requests_path(run_dir))
        items = list(data.get("requests") or [])
        target = next((it for it in items if it.get("id") == req_id), None)
        if target is None:
            raise KeyError(f"Unknown request id: {req_id}")
        if target.get("status") != "pending" or target.get("viewed_at") is not None:
            raise PermissionError("Cannot edit a request after it has been viewed by the orchestrator")
        if text is not None:
            cleaned = text.strip()
            if not cleaned:
                raise ValueError("Request text cannot be empty")
            target["text"] = cleaned[:4000]
        if response_mode is not None:
            if response_mode not in ("reply", "complete_only"):
                raise ValueError("response_mode must be 'reply' or 'complete_only'")
            target["response_mode"] = response_mode
        target["updated_at"] = utc_now_iso()
        _save_delayed_requests_unlocked(run_dir, items)
        _sync_model_inbox_file_unlocked(run_dir, items)
        return dict(target)


def delete_delayed_request(run_dir: Path, req_id: str) -> dict:
    with REQUESTS_LOCK:
        data = read_json_safe(_requests_path(run_dir))
        items = list(data.get("requests") or [])
        idx = next((i for i, it in enumerate(items) if it.get("id") == req_id), None)
        if idx is None:
            raise KeyError(f"Unknown request id: {req_id}")
        target = items[idx]
        if target.get("status") != "pending" or target.get("viewed_at") is not None:
            raise PermissionError("Cannot delete a request after it has been viewed by the orchestrator")
        removed = items.pop(idx)
        _save_delayed_requests_unlocked(run_dir, items)
        _sync_model_inbox_file_unlocked(run_dir, items)
        return removed


def mark_requests_viewed(
    run_dir: Path,
    viewer: str,
    req_ids: list[str] | None = None,
) -> int:
    """Record one-way read receipts for pending requests (all or specific IDs)."""
    now = utc_now_iso()
    clean_viewer = (viewer or "orchestrator").strip()[:120] or "orchestrator"
    target_ids = set(req_ids) if req_ids else None
    marked = 0
    with REQUESTS_LOCK:
        data = read_json_safe(_requests_path(run_dir))
        items = list(data.get("requests") or [])
        for it in items:
            if target_ids is not None and it.get("id") not in target_ids:
                continue
            if it.get("status") == "pending" and it.get("viewed_at") is None:
                it["status"] = "viewed"
                it["viewed_at"] = now
                it["viewed_by"] = clean_viewer
                it["updated_at"] = now
                marked += 1
        if marked:
            _save_delayed_requests_unlocked(run_dir, items)
        _sync_model_inbox_file_unlocked(run_dir, items)
    return marked


def resolve_delayed_request(
    run_dir: Path,
    req_id: str,
    response: str | None = None,
    responder: str | None = None,
) -> dict:
    now = utc_now_iso()
    with REQUESTS_LOCK:
        data = read_json_safe(_requests_path(run_dir))
        items = list(data.get("requests") or [])
        target = next((it for it in items if it.get("id") == req_id), None)
        if target is None:
            raise KeyError(f"Unknown request id: {req_id}")
        if target.get("viewed_at") is None:
            target["viewed_at"] = now
            target["viewed_by"] = responder or "orchestrator"
        target["status"] = "completed"
        target["completed_at"] = now
        target["completed_by"] = responder or target.get("viewed_by") or "orchestrator"
        if target.get("response_mode") == "reply":
            target["response"] = (response or "").strip()[:4000] or "Completed."
        else:
            target["response"] = None
        target["updated_at"] = now
        _save_delayed_requests_unlocked(run_dir, items)
        _sync_model_inbox_file_unlocked(run_dir, items)
        return dict(target)


# ---------------------------------------------------------------------------
# Quota Polling & Watchdog State
# ---------------------------------------------------------------------------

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
                snaps.append(
                    f"{p.get('provider', 'provider')} 5h={p_rem if p_rem is not None else '?'}% "
                    f"7d={s_rem if s_rem is not None else '?'}%"
                )
        parts.append("CodexBar: " + (", ".join(snaps) if snaps else "ok (no limits)"))
    else:
        reason = f" ({cb_data['reason']})" if cb_data.get("reason") else ""
        parts.append(f"CodexBar: {cb_data.get('status', 'n/a')}{reason}")

    return " | ".join(parts)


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
    agy_data: dict = {"status": "unavailable"}
    try:
        raw = subprocess.check_output(
            ["agy", "-p", "/usage", "--output-format", "json", "--print-timeout", "18s"],
            stderr=subprocess.DEVNULL, text=True, timeout=22,
        )
        parsed = json.loads(raw)
        groups = parsed if isinstance(parsed, list) else parsed.get("command", {}).get("data", {}).get("groups", parsed)
        agy_data = {"status": "ok", "groups": groups}
    except FileNotFoundError:
        agy_data = {"status": "unavailable", "reason": "agy not on PATH"}
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError) as exc:
        agy_data = {"status": "error", "reason": type(exc).__name__}

    cb_data: dict = {"status": "unavailable"}
    cb_provider = os.environ.get("CODEXBAR_PROVIDER", "codex").strip() or "codex"
    try:
        raw = subprocess.check_output(
            ["codexbar", "usage", "--provider", cb_provider, "--format", "json"],
            stderr=subprocess.DEVNULL, text=True, timeout=25,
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
                f"head={w.get('head', 'n/a')} {w['commit_subject']}".rstrip(),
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
    raw = cutoff_path.read_text(encoding="utf-8").strip()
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
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        if len(cleaned) == 16:
            cleaned += ":00"
        target = dt.datetime.fromisoformat(cleaned)
        if target.tzinfo is not None:
            target = target.astimezone().replace(tzinfo=None)
    elif delta_minutes is not None:
        base = now
        if cutoff_path.exists():
            try:
                base = dt.datetime.fromisoformat(cutoff_path.read_text(encoding="utf-8").strip())
            except ValueError:
                base = now
        target = base + dt.timedelta(minutes=delta_minutes)
    else:
        raise ValueError("Provide cutoff or delta_minutes")

    formatted = target.strftime("%Y-%m-%d %H:%M:%S")
    cutoff_path.write_text(formatted + "\n", encoding="utf-8")

    log_path = run_dir / "supervisor.log"
    try:
        with log_path.open("a", encoding="utf-8") as f:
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
        "now": utc_now_iso(),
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
        "delayed_requests": load_delayed_requests(run_dir),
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
<meta name="theme-color" content="#f2ede4" media="(prefers-color-scheme: light)" />
<meta name="theme-color" content="#101214" media="(prefers-color-scheme: dark)" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<title>Orchestrator Progress</title>
<style>
  @font-face { font-family: 'Funnel Display'; src: url('/fonts/funnel-display/FunnelDisplay[wght].ttf') format('truetype'); font-weight: 300 800; font-display: swap; }
  @font-face { font-family: 'Redaction 0'; src: url('/fonts/redaction/Redaction-Regular.otf') format('opentype'); font-weight: 400; font-display: swap; }
  @font-face { font-family: 'Redaction 10'; src: url('/fonts/redaction/Redaction10-Regular.otf') format('opentype'); font-weight: 400; font-display: swap; }
  @font-face { font-family: 'Redaction 20'; src: url('/fonts/redaction/Redaction20-Regular.otf') format('opentype'); font-weight: 400; font-display: swap; }
  @font-face { font-family: 'Redaction 35'; src: url('/fonts/redaction/Redaction35-Regular.otf') format('opentype'); font-weight: 400; font-display: swap; }
  @font-face { font-family: 'Redaction 50'; src: url('/fonts/redaction/Redaction50-Regular.otf') format('opentype'); font-weight: 400; font-display: swap; }
  @font-face { font-family: 'Departure Mono'; src: url('/fonts/departure-mono/DepartureMono-Regular.woff2') format('woff2'), url('/fonts/departure-mono/DepartureMono-Regular.otf') format('opentype'); font-weight: 400; font-display: swap; }
  @font-face { font-family: 'Geist Mono'; src: url('/fonts/geist-mono/GeistMono[wght].ttf') format('truetype'); font-weight: 100 900; font-display: swap; }
  @font-face { font-family: 'Inter'; src: url('/fonts/inter/Inter[opsz,wght].ttf') format('truetype'); font-weight: 100 900; font-display: swap; }

  :root {
    color-scheme: light dark;
    /* Calm tonal two-tone light surface (Paper) — no harsh borders */
    --bg: #f2ede4;
    --surface: #faf7f0;
    --surface-sub: #ebe5d9;
    --dither-ink: #16181a;
    --dither-paper: #f2ede4;
    --seam: rgba(22, 24, 26, 0.08);
    --ink: #16181a;
    --muted: rgba(22, 24, 26, 0.54);
    --accent: #c93b1d;
    --accent-soft: rgba(201, 59, 29, 0.10);
    --ok: #1d6f4e;
    --ok-soft: rgba(29, 111, 78, 0.11);
    --warn: #a65b00;
    --warn-soft: rgba(166, 91, 0, 0.11);
    --err: #b42318;
    --err-soft: rgba(180, 35, 24, 0.11);

    --font-display: 'Funnel Display', -apple-system, sans-serif;
    --display-track: -0.07em;
    --font-body: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    --font-pixel: 'Departure Mono', 'Geist Mono', monospace;
    --font-mono: 'Geist Mono', ui-monospace, monospace;
  }

  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #101214;
      --surface: #171a1e;
      --surface-sub: #20242a;
      --dither-ink: #ece7dc;
      --dither-paper: #101214;
      --seam: rgba(236, 231, 220, 0.08);
      --ink: #ece7dc;
      --muted: rgba(236, 231, 220, 0.54);
      --accent: #e86a2c;
      --accent-soft: rgba(232, 106, 44, 0.14);
      --ok: #5ec99a;
      --ok-soft: rgba(94, 201, 154, 0.13);
      --warn: #e9b44c;
      --warn-soft: rgba(233, 180, 76, 0.14);
      --err: #ee6c62;
      --err-soft: rgba(238, 108, 98, 0.14);
    }
  }

  :root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #101214;
    --surface: #171a1e;
    --surface-sub: #20242a;
    --dither-ink: #ece7dc;
    --dither-paper: #101214;
    --seam: rgba(236, 231, 220, 0.08);
    --ink: #ece7dc;
    --muted: rgba(236, 231, 220, 0.54);
    --accent: #e86a2c;
    --accent-soft: rgba(232, 106, 44, 0.14);
    --ok: #5ec99a;
    --ok-soft: rgba(94, 201, 154, 0.13);
    --warn: #e9b44c;
    --warn-soft: rgba(233, 180, 76, 0.14);
    --err: #ee6c62;
    --err-soft: rgba(238, 108, 98, 0.14);
  }

  :root[data-theme="light"] { color-scheme: light; }

  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; min-height: 100%; -webkit-text-size-adjust: 100%; overflow-x: clip; }
  button, input, textarea, a { -webkit-tap-highlight-color: transparent; touch-action: manipulation; }

  body {
    background: var(--bg);
    color: var(--ink);
    font-family: var(--font-body);
    font-size: 14px;
    line-height: 1.55;
    font-variant-numeric: tabular-nums;
    -webkit-font-smoothing: antialiased;
    transition: background-color 180ms ease, color 180ms ease;
  }

  .grain {
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 60;
    opacity: 0.032;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='180' height='180' filter='url(%23n)'/%3E%3C/svg%3E");
  }

  #bgDither {
    position: fixed;
    inset: 0;
    width: 100vw;
    height: 100vh;
    z-index: 0;
    pointer-events: none;
    image-rendering: pixelated;
  }

  .wrap {
    position: relative;
    z-index: 1;
    max-width: 1240px;
    margin: 0 auto;
    padding: 0 max(24px, env(safe-area-inset-right)) max(64px, env(safe-area-inset-bottom)) max(24px, env(safe-area-inset-left));
  }

  .mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
  .pixel { font-family: var(--font-pixel); font-variant-numeric: tabular-nums; }
  .muted { color: var(--muted); }

  /* Clean Header */
  .topbar {
    position: sticky;
    top: 0;
    z-index: 30;
    background: var(--bg);
    padding: 18px 0 16px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
  }
  .brand-col { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .brand-row { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
  h1 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: 600;
    font-size: clamp(1.5rem, 2.4vw, 2rem);
    letter-spacing: var(--display-track);
    line-height: 1.05;
  }
  .run-path {
    font-family: var(--font-mono);
    font-size: 11.5px;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .ext-link {
    font-family: var(--font-pixel);
    font-size: 11px;
    color: var(--accent);
    text-decoration: none;
  }
  .ext-link:hover { text-decoration: underline; }

  .nav-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }

  /* Modern Tonal Segmented ToggleGroup (no harsh borders) */
  .seg {
    display: inline-flex;
    background: var(--surface-sub);
    border-radius: 10px;
    padding: 3px;
    gap: 2px;
  }
  .seg button {
    appearance: none;
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: var(--font-body);
    font-size: 12.5px;
    font-weight: 500;
    padding: 6px 12px;
    border-radius: 7px;
    cursor: pointer;
    min-height: 32px;
    transition: background-color 150ms ease, color 150ms ease;
  }
  .seg button:hover { color: var(--ink); }
  .seg button.active {
    background: var(--surface);
    color: var(--ink);
  }

  .btn {
    appearance: none;
    border: none;
    background: var(--surface-sub);
    color: var(--ink);
    font-family: var(--font-body);
    font-size: 13px;
    font-weight: 500;
    padding: 8px 14px;
    border-radius: 9px;
    cursor: pointer;
    min-height: 38px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    transition: opacity 150ms ease, background-color 150ms ease;
  }
  .btn:hover { opacity: 0.86; }
  .btn-primary {
    position: relative;
    overflow: hidden;
    background: var(--ink);
    color: var(--bg);
    transition: transform 140ms ease, background-color 150ms ease;
  }
  .btn-primary::before {
    content: '';
    position: absolute;
    inset: 0;
    pointer-events: none;
    background-color: var(--bg);
    opacity: 0.16;
    -webkit-mask-image:
      url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='4' height='4'%3E%3Crect x='0' y='0' width='1.5' height='1.5' fill='%23000'/%3E%3Crect x='2' y='2' width='1.5' height='1.5' fill='%23000'/%3E%3C/svg%3E"),
      linear-gradient(to top, #000 0%, rgba(0, 0, 0, 0.35) 36%, transparent 68%);
    -webkit-mask-size: 4px 4px, 100% 100%;
    -webkit-mask-composite: source-in;
    mask-image:
      url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='4' height='4'%3E%3Crect x='0' y='0' width='1.5' height='1.5' fill='%23000'/%3E%3Crect x='2' y='2' width='1.5' height='1.5' fill='%23000'/%3E%3C/svg%3E"),
      linear-gradient(to top, #000 0%, rgba(0, 0, 0, 0.35) 36%, transparent 68%);
    mask-size: 4px 4px, 100% 100%;
    mask-composite: intersect;
    transition: opacity 180ms ease;
  }
  .btn-primary:hover { opacity: 1; }
  .btn-primary:hover::before { opacity: 0.34; }
  .btn-primary:active { transform: translateY(0.5px); }
  .btn-danger {
    background: var(--err-soft);
    color: var(--err);
  }
  .btn-sm {
    min-height: 30px;
    padding: 5px 10px;
    font-size: 12px;
    border-radius: 7px;
  }

  /* Soft Tonal Pills (no bordered rectangles, no rainbow clutter) */
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 9px;
    border-radius: 999px;
    background: var(--surface-sub);
    color: var(--muted);
    font-family: var(--font-pixel);
    font-size: 10.5px;
    letter-spacing: 0.03em;
  }
  .pill.ok { background: var(--ok-soft); color: var(--ok); }
  .pill.warn { background: var(--warn-soft); color: var(--warn); }
  .pill.err { background: var(--err-soft); color: var(--err); }
  .pill.accent { background: var(--accent-soft); color: var(--accent); }

  .pip {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
    display: inline-block;
    flex-shrink: 0;
  }

  /* Spacious 8px-grid Layout — Tonal Surfaces Without Heavy Borders */
  .grid {
    display: grid;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    gap: 20px;
    margin-top: 8px;
  }
  .span-7 { grid-column: span 7; }
  .span-5 { grid-column: span 5; }
  .span-6 { grid-column: span 6; }
  .span-12 { grid-column: span 12; }
  @media (max-width: 960px) {
    .span-7, .span-5, .span-6 { grid-column: span 12; }
  }

  .card {
    background: var(--surface);
    border-radius: 16px;
    padding: 22px 24px;
  }
  .card-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 18px;
  }
  h2 {
    margin: 0;
    font-family: var(--font-display);
    font-weight: 500;
    font-size: 1.35rem;
    letter-spacing: var(--display-track);
    line-height: 1.1;
  }
  .meta-caption {
    font-family: var(--font-pixel);
    font-size: 10.5px;
    color: var(--muted);
  }


  .hero-metrics {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: baseline;
    gap: 16px;
    padding-bottom: 18px;
    margin-bottom: 18px;
    border-bottom: 1px solid var(--seam);
  }
  .countdown-val {
    font-family: var(--font-mono);
    font-size: clamp(1.85rem, 3vw, 2.4rem);
    font-weight: 600;
    letter-spacing: -0.03em;
    line-height: 1.05;
  }
  .countdown-val.expired { color: var(--err); }
  .state-readout {
    font-family: 'Redaction 0', serif;
    font-size: 1.3rem;
    line-height: 1.15;
    color: var(--ink);
  }

  .kv-row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 14px 20px;
    margin-bottom: 20px;
  }
  .kv-k {
    font-size: 12px;
    color: var(--muted);
  }
  .kv-v {
    font-family: var(--font-mono);
    font-size: 13.5px;
    font-weight: 500;
    margin-top: 2px;
    overflow-wrap: anywhere;
  }
  .kv-v.ok { color: var(--ok); }
  .kv-v.warn { color: var(--warn); }
  .kv-v.err { color: var(--err); }

  .control-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }
  input[type=datetime-local] {
    font-family: var(--font-mono);
    font-size: 12.5px;
    background: var(--surface-sub);
    color: var(--ink);
    border: none;
    border-radius: 9px;
    padding: 8px 12px;
    min-height: 38px;
  }
  input[type=datetime-local]:focus, textarea:focus {
    outline: 2px solid var(--accent);
    outline-offset: -1px;
  }

  /* Quota Meters */
  .quota-group + .quota-group {
    margin-top: 18px;
    padding-top: 16px;
    border-top: 1px solid var(--seam);
  }
  .quota-group-label {
    font-family: var(--font-pixel);
    font-size: 10px;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 12px;
  }
  .quota-item { margin-bottom: 14px; }
  .quota-item:last-child { margin-bottom: 0; }
  .quota-item.exhausted { opacity: 0.42; }
  .quota-line {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    font-size: 13px;
    margin-bottom: 7px;
  }
  .quota-name {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
  }
  .agent-icons {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    color: var(--muted);
    flex-shrink: 0;
  }
  .agent-icon { width: 13px; height: 13px; display: block; }
  .quota-val { font-family: var(--font-mono); font-size: 12px; font-weight: 500; white-space: nowrap; flex-shrink: 0; }
  .quota-val.ok { color: var(--ok); }
  .quota-val.warn { color: var(--warn); }
  .quota-val.err { color: var(--err); }
  .quota-item.exhausted .quota-val { color: var(--muted); }
  .track {
    height: 6px;
    border-radius: 999px;
    background: var(--surface-sub);
    overflow: hidden;
  }
  .fill { height: 100%; border-radius: 999px; transition: width 220ms ease; }
  .fill.ok { background: var(--ok); }
  .fill.warn { background: var(--warn); }
  .fill.err { background: var(--err); }
  .quota-item.exhausted .fill { background: var(--muted); }

  /* Delayed Requests / Sleep-Mode Inbox */
  .inbox-grid {
    display: grid;
    grid-template-columns: 1fr 1.35fr;
    gap: 28px;
    align-items: start;
  }
  @media (max-width: 960px) { .inbox-grid { grid-template-columns: 1fr; } }
  .composer { display: grid; gap: 12px; }
  .composer textarea, .edit-textarea {
    width: 100%;
    min-height: 104px;
    resize: vertical;
    background: var(--surface-sub);
    color: var(--ink);
    border: none;
    border-radius: 12px;
    padding: 13px 14px;
    font-family: var(--font-body);
    font-size: 14px;
    line-height: 1.5;
  }
  .composer-bar {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }

  .req-list { display: grid; }
  .req-item {
    padding: 14px 0;
    border-top: 1px solid var(--seam);
    display: grid;
    gap: 8px;
  }
  .req-item:first-child { border-top: none; padding-top: 0; }
  .req-top {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }
  .req-tags { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .req-body {
    font-size: 14px;
    line-height: 1.55;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .req-reply {
    background: var(--surface-sub);
    border-radius: 10px;
    padding: 10px 13px;
    font-size: 13px;
    line-height: 1.5;
  }
  .req-reply-head {
    font-family: var(--font-pixel);
    font-size: 10px;
    color: var(--ok);
    margin-bottom: 4px;
  }
  .req-actions { display: flex; flex-wrap: wrap; gap: 8px; }

  /* Tables & Wave List (sticky header, right-aligned numbers, whisper seams) */
  .table-wrap { overflow-x: auto; max-height: 400px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th {
    position: sticky;
    top: 0;
    background: var(--surface);
    text-align: left;
    font-size: 11.5px;
    font-weight: 500;
    color: var(--muted);
    padding: 10px 10px;
    border-bottom: 1px solid var(--seam);
  }
  td {
    padding: 11px 10px;
    border-bottom: 1px solid var(--seam);
    vertical-align: top;
  }
  th.num, td.num { text-align: right; font-family: var(--font-mono); }
  tbody tr:last-child td { border-bottom: none; }
  .waves-table td { overflow-wrap: anywhere; }
  .waves-table td:nth-child(4), .waves-table td:nth-child(7) { white-space: nowrap; }
  .wave-list { display: none; }

  @media (max-width: 760px) {
    .waves-desktop { display: none; }
    .wave-list { display: block; margin: 0; padding: 0; list-style: none; }
    .wave-list li + li { border-top: 1px solid var(--seam); }
    .wave-list li { padding: 12px 0; overflow-wrap: anywhere; }
    .wave-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; font-size: 13px; }
    .wave-heading time { color: var(--muted); font-size: 12px; }
    .wave-details {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px 12px;
      margin: 8px 0 0;
      font-size: 12.5px;
    }
    .wave-details dt { color: var(--muted); font-size: 11px; }
    .wave-details dd { margin: 0; font-family: var(--font-mono); }
    .wave-details .wave-commit { grid-column: 1 / -1; }
  }

  /* Markdown & Log Viewers */
  .doc-viewer {
    background: var(--bg);
    border-radius: 12px;
    padding: 16px 18px;
    max-height: 420px;
    overflow: auto;
    font-size: 13.5px;
    line-height: 1.6;
  }
  .doc-viewer > :first-child { margin-top: 0; }
  .doc-viewer > :last-child { margin-bottom: 0; }
  .doc-viewer h1, .doc-viewer h2, .doc-viewer h3, .doc-viewer h4 {
    font-family: var(--font-display);
    letter-spacing: -0.04em;
    margin: 1.1em 0 0.45em;
    font-size: 1.1rem;
    font-weight: 600;
  }
  .doc-viewer p { margin: 0 0 0.75em; max-width: 66ch; }
  .doc-viewer ul, .doc-viewer ol { margin: 0 0 0.8em; padding-left: 1.35em; max-width: 66ch; }
  .doc-viewer li { margin: 0.25em 0; }
  .doc-viewer blockquote {
    margin: 0.8em 0;
    padding: 4px 0 4px 14px;
    border-left: 2px solid var(--seam);
    color: var(--muted);
  }
  .doc-viewer hr { border: none; border-top: 1px solid var(--seam); margin: 1em 0; }
  .doc-viewer code {
    font-family: var(--font-mono);
    font-size: 12px;
    background: var(--surface-sub);
    padding: 2px 5px;
    border-radius: 5px;
  }
  .doc-viewer pre {
    margin: 0.8em 0;
    padding: 12px 14px;
    background: var(--surface-sub);
    border-radius: 9px;
    overflow-x: auto;
  }
  .doc-viewer pre code { background: transparent; padding: 0; }
  .doc-viewer a { color: var(--accent); text-decoration: none; }
  .doc-viewer a:hover { text-decoration: underline; }

  pre.log-viewer {
    margin: 0;
    background: var(--bg);
    border-radius: 12px;
    padding: 15px 16px;
    max-height: 420px;
    overflow: auto;
    -webkit-overflow-scrolling: touch;
    font-family: var(--font-mono);
    font-size: 12px;
    line-height: 1.55;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .backoff-box {
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--seam);
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--muted);
  }

  /* Quiet Sonner-style Toast */
  .toast-host {
    position: fixed;
    right: max(20px, env(safe-area-inset-right));
    bottom: max(20px, env(safe-area-inset-bottom));
    z-index: 70;
    display: grid;
    gap: 8px;
    max-width: 340px;
  }
  .toast {
    background: var(--ink);
    color: var(--bg);
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 500;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
  }

  @media (max-width: 640px) {
    .wrap {
      padding: 0 max(14px, env(safe-area-inset-right)) max(40px, env(safe-area-inset-bottom)) max(14px, env(safe-area-inset-left));
    }
    .topbar { padding: max(12px, env(safe-area-inset-top)) 0 12px; }
    .grid { gap: 14px; }
    .card { padding: 18px 16px; border-radius: 14px; }
    .control-bar { flex-direction: column; align-items: stretch; }
    .control-bar .seg, #leftTabs { width: 100%; display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; }
    .seg button, .btn { min-height: 44px; }
    input[type=datetime-local], .composer textarea, .edit-textarea { font-size: 16px; width: 100%; min-height: 44px; }
    .doc-viewer, pre.log-viewer { max-height: 58dvh; }
  }

  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition: none !important; animation: none !important; }
  }
</style>
</head>
<body>
<canvas id="bgDither" aria-hidden="true"></canvas>
<div class="grain" aria-hidden="true"></div>
<div class="toast-host" id="toastHost" aria-live="polite"></div>

<div class="wrap">
  <header class="topbar">
    <div class="brand-col">
      <div class="brand-row">
        <h1 id="title">Orchestrator progress</h1>
        <a id="tsLink" class="ext-link" style="display:none;" target="_blank" rel="noopener">Tailscale HTTPS</a>
      </div>
      <span class="run-path" id="subtitle">Connecting...</span>
    </div>
    <div class="nav-controls">
      <div class="seg" role="group" aria-label="Color theme">
        <button id="theme-auto" class="active" onclick="setTheme('auto')">Auto</button>
        <button id="theme-light" onclick="setTheme('light')">Paper</button>
        <button id="theme-dark" onclick="setTheme('dark')">Ash</button>
      </div>
      <button class="btn" onclick="refreshUsage()">Refresh quotas</button>
    </div>
  </header>

  <main class="grid">
    <!-- SCHEDULE & CUTOFF -->
    <section class="card span-7">
      <div class="card-head">
        <h2>Schedule and end time</h2>
        <span class="meta-caption" id="syncStamp">Syncing...</span>
      </div>


      <div class="hero-metrics">
        <div>
          <div class="kv-k">Remaining until cutoff</div>
          <div class="countdown-val" id="countdownVal">--</div>
        </div>
        <div style="text-align:right;">
          <div class="kv-k">Run status</div>
          <div class="state-readout" id="runStateLabel">Loading</div>
        </div>
      </div>

      <div class="kv-row" id="metaStrip"></div>

      <div class="control-bar">
        <div class="seg" role="group" aria-label="Adjust end time">
          <button onclick="bumpCutoff(-30)">-30m</button>
          <button onclick="bumpCutoff(30)">+30m</button>
          <button onclick="bumpCutoff(60)">+1h</button>
          <button onclick="bumpCutoff(120)">+2h</button>
        </div>
        <input type="datetime-local" id="exactCutoff" aria-label="Set exact end time in your device time zone" />
        <button class="btn btn-primary" onclick="setExactCutoff()">Set end time</button>
        <button class="btn" id="resumeNowBtn" style="display:none;" onclick="triggerResumeNow()">Hand off now</button>
      </div>
    </section>

    <!-- PROVIDER QUOTAS -->
    <section class="card span-5">
      <div class="card-head">
        <h2>Provider quotas</h2>
        <span class="meta-caption" id="usageMeta">Polling</span>
      </div>
      <div id="usageBox"></div>
    </section>

    <!-- DELAYED REQUESTS (SLEEP-MODE INBOX) -->
    <section class="card span-12">
      <div class="card-head">
        <h2>Delayed requests</h2>
        <span class="pill" id="sleepHint"><span class="pip"></span>Ready for next wake</span>
      </div>

      <div class="inbox-grid">
        <form class="composer" id="reqForm" onsubmit="submitRequest(event)">
          <textarea id="reqText" placeholder="Queue an instruction for the orchestrator to read and employ immediately when it wakes up..." aria-label="Delayed request message"></textarea>
          <div class="composer-bar">
            <div class="seg" role="group" aria-label="Model resolution mode">
              <button type="button" id="mode-reply" class="active" onclick="setComposerMode('reply')">Respond back</button>
              <button type="button" id="mode-complete" onclick="setComposerMode('complete_only')">Mark complete only</button>
            </div>
            <button type="submit" class="btn btn-primary">Queue request</button>
          </div>
        </form>

        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap;">
            <span class="meta-caption" id="reqCounts">0 unread · 0 read · 0 completed</span>
            <span class="meta-caption">One-way read receipts</span>
          </div>
          <div class="req-list" id="reqList">
            <div class="req-item"><span class="muted">No delayed requests queued yet.</span></div>
          </div>
        </div>
      </div>
    </section>

    <!-- AUTO-RECOVERY & WATCHDOG -->
    <section class="card span-12">
      <div class="card-head">
        <h2>Auto-recovery and watchdog</h2>
        <span class="meta-caption" id="wdSummary">Checking</span>
      </div>
      <div class="kv-row" id="watchdogGrid" style="margin-bottom:0;"></div>
      <div class="backoff-box" id="backoffBox" style="display:none;"></div>
    </section>

    <!-- RECENT WAVES -->
    <section class="card span-12">
      <div class="card-head">
        <h2>Recent waves</h2>
        <span class="meta-caption" id="waveCount">0 recorded</span>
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
              <th class="num">Duration</th>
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

    <!-- MESSAGE BOARD / HANDOFF / LEDGER -->
    <section class="card span-6">
      <div class="card-head">
        <h2>Notes and handoff</h2>
        <div class="seg" id="leftTabs">
          <button class="active" onclick="selectLeftTab('message_board', this)">Board</button>
          <button onclick="selectLeftTab('handoff', this)">Handoff</button>
          <button onclick="selectLeftTab('ledger', this)">Ledger</button>
        </div>
      </div>
      <div class="doc-viewer" id="leftDoc"></div>
    </section>

    <!-- SUPERVISOR LOG -->
    <section class="card span-6">
      <div class="card-head">
        <h2>Supervisor log</h2>
        <span class="meta-caption">Live tail</span>
      </div>
      <pre class="log-viewer" id="logPre">(no supervisor.log yet)</pre>
    </section>
  </main>
</div>

<script>
let LAST_DATA = null;
let LEFT_TAB = 'message_board';
let COMPOSER_MODE = 'reply';
let EDITING_ID = null;
let DITHER_PHASE = 0;

const BAYER4 = [
  [0/16,  8/16,  2/16, 10/16],
  [12/16, 4/16, 14/16,  6/16],
  [3/16, 11/16,  1/16,  9/16],
  [15/16, 7/16, 13/16,  5/16],
];
function hexToRgb(hex) {
  const c = (hex || '').trim().replace('#', '');
  if (c.length < 6) return [128, 128, 128];
  return [parseInt(c.slice(0,2),16), parseInt(c.slice(2,4),16), parseInt(c.slice(4,6),16)];
}

function toast(msg) {
  const host = document.getElementById('toastHost');
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = msg;
  host.appendChild(el);
  while (host.children.length > 3) host.removeChild(host.firstChild);
  setTimeout(() => el.remove(), 4200);
}

function setTheme(mode) {
  document.documentElement.setAttribute('data-theme', mode);
  try { localStorage.setItem('orch_theme', mode); } catch (_) {}
  ['auto', 'light', 'dark'].forEach(m => {
    const el = document.getElementById('theme-' + m);
    if (el) el.classList.toggle('active', m === mode);
  });
  drawBgDither();
}
(function initTheme() {
  let saved = 'auto';
  try { saved = localStorage.getItem('orch_theme') || 'auto'; } catch (_) {}
  if (!['auto', 'light', 'dark'].includes(saved)) saved = 'auto';
  setTheme(saved);
})();

function setComposerMode(mode) {
  COMPOSER_MODE = mode;
  document.getElementById('mode-reply').classList.toggle('active', mode === 'reply');
  document.getElementById('mode-complete').classList.toggle('active', mode === 'complete_only');
}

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
      while (i < lines.length && !/^```/.test(lines[i].trim())) { codeLines.push(lines[i]); i++; }
      i++;
      html += `<pre><code>${esc(codeLines.join('\n'))}</code></pre>`;
      continue;
    }
    if (!line.trim()) { i++; continue; }
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(line.trim())) { html += '<hr />'; i++; continue; }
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
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) { bodyRows.push(splitRow(lines[i])); i++; }
      html += '<div class="table-wrap"><table><thead><tr>' +
        headers.map(h => `<th>${fmtInline(h)}</th>`).join('') +
        '</tr></thead><tbody>' +
        bodyRows.map(r => '<tr>' + r.map(c => `<td>${fmtInline(c)}</td>`).join('') + '</tr>').join('') +
        '</tbody></table></div>';
      continue;
    }
    if (/^>\s?/.test(line)) {
      const qLines = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) { qLines.push(lines[i].replace(/^>\s?/, '')); i++; }
      html += `<blockquote><p>${qLines.map(fmtInline).join('<br />')}</p></blockquote>`;
      continue;
    }
    if (/^\s*[-*+]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*[-*+]\s+/, '')); i++; }
      html += '<ul>' + items.map(it => `<li>${fmtInline(it)}</li>`).join('') + '</ul>';
      continue;
    }
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*\d+\.\s+/, '')); i++; }
      html += '<ol>' + items.map(it => `<li>${fmtInline(it)}</li>`).join('') + '</ol>';
      continue;
    }
    const pLines = [];
    while (
      i < lines.length && lines[i].trim() &&
      !/^(#{1,4}\s|```|>\s?|\s*[-*+]\s+|\s*\d+\.\s+|(-{3,}|\*{3,}|_{3,})$)/.test(lines[i])
    ) { pLines.push(lines[i]); i++; }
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

// Diegetic Redaction grade for Run Status (capped at Redaction 50 for legibility)
function healthFontFamily(state, streak, cutoffExpired) {
  if (state === 'complete' || state === 'running_wave') return "'Redaction 0', serif";
  if (state === 'running' || state === 'interactive') return "'Redaction 10', serif";
  if (state === 'sleeping' || state === 'waiting_for_sol_80') return "'Redaction 20', serif";
  if (streak >= 2 || state === 'stopped_manually') return "'Redaction 35', serif";
  if (state === 'circuit_open' || cutoffExpired) return "'Redaction 50', serif";
  return "'Redaction 20', serif";
}

// Subtle 4x4 Ordered Bayer-Dithered Bottom-Corner Blobs (compact 3-lobe metaballs, gently drifting)
function drawBgDither() {
  const canvas = document.getElementById('bgDither');
  if (!canvas) return;
  const cell = 2;
  const w = Math.max(160, Math.ceil(window.innerWidth / cell));
  const h = Math.max(120, Math.ceil(window.innerHeight / cell));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  const img = ctx.createImageData(w, h);
  const data = img.data;
  const s = getComputedStyle(document.documentElement);
  const paper = hexToRgb(s.getPropertyValue('--dither-paper'));
  const ink = hexToRgb(s.getPropertyValue('--dither-ink'));

  // Whisper-soft dot ink blended gently into the matte paper background
  const dotR = Math.round(paper[0] + (ink[0] - paper[0]) * 0.15);
  const dotG = Math.round(paper[1] + (ink[1] - paper[1]) * 0.15);
  const dotB = Math.round(paper[2] + (ink[2] - paper[2]) * 0.15);

  // Generous bounding box so the smaller drifting metaball lobes hit 0 well inside (zero square clipping)
  const rx = Math.min(w * 0.22, 145);
  const ry = Math.min(h * 0.24, 135);
  const p = DITHER_PHASE;
  const halfW = w * 0.5;

  for (let y = 0; y < h; y++) {
    const dy = h - 1 - y;
    const rowOff = y * w * 4;
    if (dy >= ry) {
      for (let x = 0; x < w; x++) {
        const idx = rowOff + x * 4;
        data[idx] = paper[0]; data[idx + 1] = paper[1]; data[idx + 2] = paper[2]; data[idx + 3] = 255;
      }
      continue;
    }
    const by = BAYER4[y & 3];
    for (let x = 0; x < w; x++) {
      const idx = rowOff + x * 4;
      const dx = Math.min(x, w - 1 - x);
      if (dx < rx) {
        const ph = x < halfW ? p * 0.85 : p * 0.85 + 1.8;
        // 3 compact drifting Gaussian lobes form an organic pooling blob
        const x1 = (dx - rx * (0.04 + 0.03 * Math.sin(ph))) / (rx * 0.34);
        const y1 = (dy - ry * (0.04 + 0.03 * Math.cos(ph * 0.8))) / (ry * 0.32);
        const x2 = (dx - rx * (0.24 + 0.06 * Math.cos(ph * 0.7))) / (rx * 0.28);
        const y2 = (dy - ry * (0.03 + 0.04 * Math.sin(ph * 1.1))) / (ry * 0.20);
        const x3 = (dx - rx * (0.03 + 0.04 * Math.sin(ph * 1.2))) / (rx * 0.20);
        const y3 = (dy - ry * (0.22 + 0.06 * Math.sin(ph * 0.65))) / (ry * 0.26);
        const field = Math.exp(-(x1 * x1 + y1 * y1) * 2.1) * 0.85
                    + Math.exp(-(x2 * x2 + y2 * y2) * 2.4) * 0.55
                    + Math.exp(-(x3 * x3 + y3 * y3) * 2.4) * 0.50;
        // Cutoff floor ensures blob hits literal 0 well before rx/ry; +0.03125 avoids BAYER4[0][0]===0 grid
        const blob = Math.max(0, field - 0.18);
        const tone = Math.min(0.32, blob * 0.34);
        if (tone > by[x & 3] + 0.03125) {
          data[idx] = dotR; data[idx + 1] = dotG; data[idx + 2] = dotB; data[idx + 3] = 255;
          continue;
        }
      }
      data[idx] = paper[0]; data[idx + 1] = paper[1]; data[idx + 2] = paper[2]; data[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}

const AGENT_SVGS = {
  gemini: '<svg class="agent-icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10z"/></svg>',
  claude: '<svg class="agent-icon" viewBox="0 0 24 24" aria-hidden="true"><g stroke="currentColor" stroke-width="2.1" stroke-linecap="round"><line x1="12" y1="3" x2="12" y2="21"/><line x1="3.4" y1="9.2" x2="20.6" y2="14.8"/><line x1="6.7" y1="19.3" x2="17.3" y2="4.7"/><line x1="17.3" y1="19.3" x2="6.7" y2="4.7"/><line x1="20.6" y1="9.2" x2="3.4" y2="14.8"/></g></svg>',
  openai: '<svg class="agent-icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M22.28 9.82a5.98 5.98 0 0 0-.52-4.91 6.05 6.05 0 0 0-6.51-2.9A6.07 6.07 0 0 0 4.98 4.18a5.98 5.98 0 0 0-4 2.9 6.05 6.05 0 0 0 .74 7.1 5.98 5.98 0 0 0 .51 4.91 6.05 6.05 0 0 0 6.51 2.9A5.98 5.98 0 0 0 13.26 24a6.06 6.06 0 0 0 5.77-4.21 5.99 5.99 0 0 0 4-2.9 6.06 6.06 0 0 0-.75-7.07zm-9.02 12.61a4.48 4.48 0 0 1-2.88-1.04l.14-.08 4.78-2.76a.8.8 0 0 0 .39-.68v-6.74l2.02 1.17a.07.07 0 0 1 .04.05v5.58a4.5 4.5 0 0 1-4.49 4.5zm-9.66-4.13a4.47 4.47 0 0 1-.53-3.01l.14.09 4.78 2.75a.77.77 0 0 0 .78 0l5.84-3.37v2.33a.08.08 0 0 1-.03.06l-4.84 2.79a4.5 4.5 0 0 1-6.14-1.64zM2.34 7.9a4.49 4.49 0 0 1 2.37-1.97V11.6a.77.77 0 0 0 .39.68l5.81 3.35-2.02 1.17a.08.08 0 0 1-.07 0l-4.83-2.79A4.5 4.5 0 0 1 2.34 7.9zm16.6 3.85-5.84-3.38 2.02-1.16a.08.08 0 0 1 .07 0l4.83 2.79a4.49 4.49 0 0 1-.68 8.1v-5.67a.79.79 0 0 0-.4-.68zm2.01-3.02-.14-.09-4.77-2.78a.78.78 0 0 0-.79 0L9.41 9.23V6.9a.07.07 0 0 1 .03-.06l4.83-2.79a4.5 4.5 0 0 1 6.68 4.66zM8.31 12.86l-2.02-1.16a.08.08 0 0 1-.04-.06V6.07a4.5 4.5 0 0 1 7.38-3.45l-.14.08-4.78 2.76a.8.8 0 0 0-.39.68zm1.1-2.37 2.6-1.5 2.6 1.5v3l-2.6 1.5-2.6-1.5z"/></svg>',
};

function agentIconsHtml(name) {
  const s = String(name || '').toLowerCase();
  const icons = [];
  if (s.includes('gemini')) icons.push(AGENT_SVGS.gemini);
  if (s.includes('claude')) icons.push(AGENT_SVGS.claude);
  if (s.includes('gpt') || s.includes('codex') || s.includes('openai')) icons.push(AGENT_SVGS.openai);
  return icons.length ? `<span class="agent-icons">${icons.join('')}</span>` : '';
}

function formatAgyPoolLabel(rawName) {
  let name = String(rawName || 'Pool').trim();
  name = name.replace(/^antigravity\s+/i, '').replace(/\s+models?$/i, '').replace(/\s+and\s+/i, ' & ').trim();
  return `${name} (agy)`;
}

function formatProviderLabel(rawName) {
  const s = String(rawName || 'Provider').trim();
  if (/^codex$/i.test(s)) return 'Codex';
  if (/^claude$/i.test(s)) return 'Claude';
  if (/^gemini$/i.test(s)) return 'Gemini';
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function renderMeter(label, pct, detail, opts) {
  const clamped = Math.max(0, Math.min(100, Math.round(pct)));
  const cls = tierClass(clamped);
  const exhausted = Boolean(opts && opts.exhausted);
  const icons = agentIconsHtml(label);
  const titleAttr = exhausted ? ' title="Weekly quota exhausted"' : '';
  return `
    <div class="quota-item${exhausted ? ' exhausted' : ''}"${titleAttr}>
      <div class="quota-line">
        <span class="quota-name">${icons}<span>${esc(label)}</span></span>
        <span class="quota-val ${cls}">${clamped}%${detail ? ' · ' + esc(detail) : ''}</span>
      </div>
      <div class="track" role="meter" aria-label="${esc(label)}" aria-valuenow="${clamped}" aria-valuemin="0" aria-valuemax="100">
        <div class="fill ${cls}" style="width:${clamped}%"></div>
      </div>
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

const pacificDayKey = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit',
});
const pacificTimeOnly = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/Los_Angeles', hour12: true,
  hour: 'numeric', minute: '2-digit',
});
const pacificDateTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/Los_Angeles', hour12: true,
  month: 'short', day: 'numeric',
  hour: 'numeric', minute: '2-digit',
});
const relativeTime = new Intl.RelativeTimeFormat('en-US', { numeric: 'always' });

function formatTime(value, now) {
  if (!value) return '';
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return '';
  const nowMs = now ? Date.parse(now) : NaN;
  if (Number.isFinite(nowMs)) {
    const seconds = (date.getTime() - nowMs) / 1000;
    const elapsed = Math.abs(seconds);
    if (elapsed <= 4 * 3600) {
      if (elapsed < 5) return 'just now';
      const [scale, unit] = elapsed >= 3600 ? [3600, 'hour']
        : elapsed >= 60 ? [60, 'minute'] : [1, 'second'];
      return relativeTime.format(Math.sign(seconds) * Math.floor(elapsed / scale), unit);
    }
  }
  const refDate = Number.isFinite(nowMs) ? new Date(nowMs) : new Date();
  if (pacificDayKey.format(date) === pacificDayKey.format(refDate)) {
    return pacificTimeOnly.format(date);
  }
  return pacificDateTime.format(date);
}

function renderRequests(items, runState) {
  const sleepStates = new Set(['sleeping', 'waiting_for_sol_80', 'circuit_open']);
  const hint = document.getElementById('sleepHint');
  if (sleepStates.has(runState)) {
    hint.className = 'pill warn';
    hint.innerHTML = `<span class="pip"></span>Sleeping · reads immediately on wake`;
  } else {
    hint.className = 'pill ok';
    hint.innerHTML = `<span class="pip"></span>Active · queued for next wave`;
  }

  const pending = items.filter(i => i.status === 'pending').length;
  const viewed = items.filter(i => i.status === 'viewed').length;
  const done = items.filter(i => i.status === 'completed').length;
  document.getElementById('reqCounts').textContent = `${pending} unread · ${viewed} read · ${done} completed`;

  const box = document.getElementById('reqList');
  if (!items.length) {
    box.innerHTML = '<div class="req-item"><span class="muted">No delayed requests queued yet.</span></div>';
    return;
  }
  if (EDITING_ID && items.some(i => i.id === EDITING_ID && i.status === 'pending')) return;
  if (EDITING_ID) EDITING_ID = null;

  box.innerHTML = items.map(it => {
    const unread = it.status === 'pending' && !it.viewed_at;
    const modePill = it.response_mode === 'reply'
      ? '<span class="pill accent">Respond back</span>'
      : '<span class="pill">Complete only</span>';

    let receiptPill = '';
    if (it.status === 'completed') {
      const doneAt = formatTime(it.completed_at);
      receiptPill = `<span class="pill ok"><span class="pip"></span>Completed${it.completed_by ? ' · ' + esc(it.completed_by) : ''}${doneAt ? ' · ' + esc(doneAt) : ''}</span>`;
    } else if (it.viewed_at) {
      const readAt = formatTime(it.viewed_at);
      receiptPill = `<span class="pill warn"><span class="pip"></span>Read${it.viewed_by ? ' by ' + esc(it.viewed_by) : ''}${readAt ? ' · ' + esc(readAt) : ''}</span>`;
    } else {
      receiptPill = `<span class="pill">Unread</span>`;
    }

    const replyBlock = (it.status === 'completed' && it.response_mode === 'reply' && it.response)
      ? `<div class="req-reply"><div class="req-reply-head">MODEL RESPONSE</div><div>${esc(it.response)}</div></div>`
      : (it.status === 'completed' && it.response_mode === 'complete_only'
        ? `<div class="meta-caption">Marked complete without reply.</div>` : '');

    const actions = unread
      ? `<div class="req-actions">
           <button type="button" class="btn btn-sm" onclick="startEditRequest('${esc(it.id)}')">Edit</button>
           <button type="button" class="btn btn-sm btn-danger" onclick="deleteRequest('${esc(it.id)}')">Delete</button>
         </div>`
      : '';

    return `
      <div class="req-item" data-req-id="${esc(it.id)}">
        <div class="req-top">
          <div class="req-tags">${modePill}${receiptPill}</div>
          <span class="meta-caption">${esc(formatTime(it.created_at))}</span>
        </div>
        <div class="req-body">${esc(it.text)}</div>
        ${replyBlock}
        ${actions}
      </div>`;
  }).join('');
}

function startEditRequest(id) {
  if (!LAST_DATA) return;
  const item = (LAST_DATA.delayed_requests || []).find(i => i.id === id);
  if (!item || item.status !== 'pending' || item.viewed_at) return;
  EDITING_ID = id;
  const el = document.querySelector(`.req-item[data-req-id="${id}"]`);
  if (!el) return;
  el.innerHTML = `
    <span class="meta-caption">Editing unread request</span>
    <textarea class="edit-textarea" id="editText-${esc(id)}">${esc(item.text)}</textarea>
    <div class="composer-bar">
      <div class="seg">
        <button type="button" id="em-reply-${esc(id)}" class="${item.response_mode === 'reply' ? 'active' : ''}" onclick="toggleEditMode('${esc(id)}','reply')">Respond back</button>
        <button type="button" id="em-comp-${esc(id)}" class="${item.response_mode === 'complete_only' ? 'active' : ''}" onclick="toggleEditMode('${esc(id)}','complete_only')">Mark complete only</button>
      </div>
      <div class="req-actions">
        <button type="button" class="btn btn-sm" onclick="cancelEditRequest()">Cancel</button>
        <button type="button" class="btn btn-sm btn-primary" onclick="saveEditRequest('${esc(id)}')">Save changes</button>
      </div>
    </div>`;
  el.dataset.editMode = item.response_mode;
}

function toggleEditMode(id, mode) {
  const el = document.querySelector(`.req-item[data-req-id="${id}"]`);
  if (!el) return;
  el.dataset.editMode = mode;
  document.getElementById(`em-reply-${id}`).classList.toggle('active', mode === 'reply');
  document.getElementById(`em-comp-${id}`).classList.toggle('active', mode === 'complete_only');
}

function cancelEditRequest() {
  EDITING_ID = null;
  if (LAST_DATA) renderRequests(LAST_DATA.delayed_requests || [], LAST_DATA.status?.state || 'interactive');
}

async function saveEditRequest(id) {
  const el = document.querySelector(`.req-item[data-req-id="${id}"]`);
  const ta = document.getElementById(`editText-${id}`);
  if (!el || !ta) return;
  const res = await fetch(`/api/requests/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: ta.value, response_mode: el.dataset.editMode || 'reply' }),
  });
  const data = await res.json();
  EDITING_ID = null;
  toast(res.ok ? 'Updated unread request' : (data.error || 'Could not update'));
  fetchState();
}

async function deleteRequest(id) {
  const res = await fetch(`/api/requests/${encodeURIComponent(id)}`, { method: 'DELETE' });
  const data = await res.json();
  toast(res.ok ? 'Deleted unread request' : (data.error || 'Could not delete'));
  fetchState();
}

async function submitRequest(ev) {
  ev.preventDefault();
  const ta = document.getElementById('reqText');
  const text = ta.value.trim();
  if (!text) return;
  const res = await fetch('/api/requests', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, response_mode: COMPOSER_MODE }),
  });
  const data = await res.json();
  if (res.ok) {
    ta.value = '';
    toast(COMPOSER_MODE === 'reply' ? 'Request queued (respond back)' : 'Request queued (complete only)');
    fetchState();
  } else {
    toast(data.error || 'Failed to queue request');
  }
}

function resetLabel(value, now) {
  return formatTime(value, now);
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
      ? `<time datetime="${esc(w.ts_iso)}" title="${title}">${esc(timestamp)}</time>` : 'Unknown';
    const outcome = `<span class="pill ${w.success ? 'ok' : 'err'}">${w.success ? 'OK' : 'Failed'}</span>`;
    const progress = w.progress ? 'Yes' : 'No';
    const duration = w.duration_s == null ? 'n/a' : `${esc(w.duration_s)}s`;
    const commit = [w.head && `<span class="mono">${esc(w.head)}</span>`, w.commit_subject && esc(w.commit_subject)].filter(Boolean).join(' · ') || 'None';
    rows.push(`<tr>
      <td class="mono">#${esc(w.wave)}</td><td>${time}</td><td>${esc(w.provider)}</td><td>${esc(w.mode)}</td>
      <td>${outcome}</td><td>${progress}</td><td class="num">${duration}</td><td>${commit}</td>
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
    tsLink.textContent = 'Tailscale · ' + d.tailscale_url.replace(/^https?:\/\//, '');
    tsLink.style.display = 'inline';
  } else {
    tsLink.style.display = 'none';
  }

  const st = d.status.state || (d.complete ? 'complete' : 'interactive');
  const c = d.cutoff;
  const expired = Boolean(c.exists && (c.remaining_seconds ?? 0) <= 0);
  const stateEl = document.getElementById('runStateLabel');
  stateEl.textContent = st.replace(/_/g, ' ');
  stateEl.style.fontFamily = healthFontFamily(st, d.status.no_progress_streak || 0, expired);

  const cdEl = document.getElementById('countdownVal');
  if (c.exists) {
    cdEl.textContent = fmtDuration(c.remaining_seconds);
    cdEl.className = 'countdown-val' + (expired ? ' expired' : '');
  } else {
    cdEl.textContent = 'Not set';
    cdEl.className = 'countdown-val';
  }

  const nextPollAt = Date.parse(d.status.updated_at_iso) + d.status.sleep_s * 1000;
  const nextPoll = d.status.sleep_s && Number.isFinite(nextPollAt)
    ? formatTime(nextPollAt, d.now) : 'On schedule';
  const strip = [
    ['Hard cutoff', c.exists ? (formatTime(c.cutoff_iso) || c.cutoff) : 'Not set'],
    ['Active provider', d.status.provider ? `${d.status.provider} (${d.status.mode || 'build'})` : 'Idle'],
    ['Next quota poll', nextPoll],
    ['No-progress streak', String(d.status.no_progress_streak ?? 0)],
    ['Current commit', d.status.head || 'n/a'],
  ];
  document.getElementById('metaStrip').innerHTML = strip.map(([k, v]) => `
    <div><div class="kv-k">${esc(k)}</div><div class="kv-v">${esc(v)}</div></div>
  `).join('');

  document.getElementById('resumeNowBtn').style.display = (st === 'waiting_for_sol_80' && !d.resume_now) ? 'inline-flex' : 'none';

  document.getElementById('usageMeta').textContent =
    d.usage.updated_at ? 'Updated ' + formatTime(d.usage.updated_at, d.now) : 'Polling';
  document.getElementById('usageMeta').title = formatTime(d.usage.updated_at);
  const weeklyMeters = [];
  const shortMeters = [];
  const otherMeters = [];
  const statusNotes = [];
  const weeklyExhausted = new Set();

  const agy = d.usage.antigravity || {};
  if (agy.status === 'ok' && Array.isArray(agy.groups)) {
    for (const g of agy.groups) {
      const label = formatAgyPoolLabel(g.name || 'Pool');
      const poolKey = 'agy:' + label.toLowerCase();
      for (const b of (g.buckets || [])) {
        const pct = (b.remaining_fraction ?? 0) * 100;
        const win = String(b.window || b.label || '').toLowerCase();
        const detail = resetLabel(b.reset_time, d.now);
        if (/week|7d/.test(win)) {
          if (Math.round(pct) <= 0) weeklyExhausted.add(poolKey);
          weeklyMeters.push({ poolKey, label, pct, detail });
        } else if (/5h|hour|short/.test(win)) {
          shortMeters.push({ poolKey, label, pct, detail });
        } else {
          otherMeters.push({ poolKey, label: win ? `${label} (${win})` : label, pct, detail });
        }
      }
    }
  } else {
    statusNotes.push(`<p class="muted mono" style="font-size:12px;">Antigravity: ${esc(agy.status || 'n/a')}${agy.reason ? ' (' + esc(agy.reason) + ')' : ''}</p>`);
  }
  const cb = d.usage.codexbar || {};
  if (cb.status === 'ok' && Array.isArray(cb.providers)) {
    for (const p of cb.providers) {
      if (agy.status === 'ok' && String(p.provider || '').toLowerCase() === 'antigravity') continue;
      const label = formatProviderLabel(p.provider || 'Provider');
      const poolKey = 'cb:' + label.toLowerCase();
      if (p.secondary && p.secondary.remaining !== undefined) {
        if (Math.round(p.secondary.remaining) <= 0) weeklyExhausted.add(poolKey);
        weeklyMeters.push({ poolKey, label, pct: p.secondary.remaining, detail: resetLabel(p.secondary.resets_at, d.now) });
      }
      if (p.primary && p.primary.remaining !== undefined) {
        shortMeters.push({ poolKey, label, pct: p.primary.remaining, detail: resetLabel(p.primary.resets_at, d.now) });
      }
    }
  } else {
    statusNotes.push(`<p class="muted mono" style="font-size:12px;">CodexBar: ${esc(cb.status || 'n/a')}${cb.reason ? ' (' + esc(cb.reason) + ')' : ''}</p>`);
  }

  let uHtml = '';
  if (weeklyMeters.length) {
    uHtml += `<div class="quota-group"><div class="quota-group-label">Weekly</div>` +
      weeklyMeters.map(m => renderMeter(m.label, m.pct, m.detail)).join('') + `</div>`;
  }
  if (shortMeters.length) {
    uHtml += `<div class="quota-group"><div class="quota-group-label">5-hour</div>` +
      shortMeters.map(m => renderMeter(m.label, m.pct, m.detail, { exhausted: weeklyExhausted.has(m.poolKey) })).join('') + `</div>`;
  }
  if (otherMeters.length) {
    uHtml += `<div class="quota-group">` +
      otherMeters.map(m => renderMeter(m.label, m.pct, m.detail)).join('') + `</div>`;
  }
  uHtml += statusNotes.join('');
  document.getElementById('usageBox').innerHTML = uHtml || '<p class="muted">No quota data yet.</p>';

  renderRequests(d.delayed_requests || [], st);

  const wd = d.watchdog || {};
  const nextRestart = formatTime(wd.next_restart_at, d.now);
  const lastRestart = formatTime(wd.last_restart_at, d.now);
  let wdLabel = 'Backup watchdog inactive';
  let wdClass = 'warn';
  if (wd.armed) {
    wdLabel = wd.state === 'restarting'
      ? 'Restarting at ' + (nextRestart || 'soon')
      : 'Armed · auto-restarts run.py before cutoff';
    wdClass = wd.state === 'restarting' ? 'warn' : 'ok';
  } else if (wd.state === 'stopped_complete' || wd.state === 'stopped_cutoff') {
    wdLabel = 'Finished cleanly (' + wd.state.replace(/_/g, ' ') + ')';
    wdClass = 'ok';
  } else if (wd.script_present) {
    wdLabel = 'Watchdog ready (launch watchdog.py to arm)';
  }
  document.getElementById('wdSummary').textContent = wdLabel;

  const wdItems = [
    ['Watchdog', wd.armed ? 'Armed' : (wd.state || 'Inactive'), wdClass],
    ['Supervisor', wd.supervisor_alive ? 'Running' : 'Stopped', wd.supervisor_alive ? 'ok' : 'warn'],
    ['Auto-restarts', String(wd.restarts ?? 0), (wd.restarts ?? 0) > 0 ? 'warn' : 'ok'],
    ['Next recovery', nextRestart || (lastRestart ? 'Last: ' + lastRestart : 'Standby'), ''],
  ];
  document.getElementById('watchdogGrid').innerHTML = wdItems.map(([k, v, cls]) => `
    <div><div class="kv-k">${esc(k)}</div><div class="kv-v ${cls}">${esc(v)}</div></div>
  `).join('');

  const backoffs = wd.retry_until || {};
  const backoffKeys = Object.keys(backoffs);
  const backoffBox = document.getElementById('backoffBox');
  if (backoffKeys.length) {
    backoffBox.style.display = 'block';
    backoffBox.innerHTML = 'Model backoffs: ' +
      backoffKeys.map(k => `<strong>${esc(k)}</strong>: ${esc(formatTime(backoffs[k], d.now) || 'Unknown')}`).join(' · ');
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
  toast(d.cutoff_iso ? 'Updated cutoff to ' + formatTime(d.cutoff_iso) : (d.error || 'Failed'));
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
  toast(d.cutoff_iso ? 'Cutoff set to ' + formatTime(d.cutoff_iso) : (d.error || 'Failed'));
  fetchState();
}
async function triggerResumeNow() {
  await fetch('/api/resume-now', { method: 'POST' });
  toast('Signaled immediate handoff');
  fetchState();
}
async function refreshUsage() {
  document.getElementById('usageMeta').textContent = 'Polling...';
  await fetch('/api/refresh-usage', { method: 'POST' });
  toast('Refreshing provider quotas');
  fetchState();
}

const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
let lastDitherTick = 0;
function tickDither(ts) {
  if (!prefersReduced) {
    if (ts - lastDitherTick >= 65) {
      lastDitherTick = ts;
      DITHER_PHASE += 0.045;
      drawBgDither();
    }
    requestAnimationFrame(tickDither);
  }
}

window.addEventListener('resize', drawBgDither);
drawBgDither();
fetchState();
setInterval(fetchState, 5000);
if (!prefersReduced) requestAnimationFrame(tickDither);
</script>
</body>
</html>
"""


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict | None:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return None


def make_handler(run_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if SERVER_META.get("log_http"):
                cli_log("http", f"{self.address_string()} - {fmt % args}")

        def _send(self, code: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, obj: dict):
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                cli_log("http", f"Dashboard opened by {self.address_string()}")
                self._send(200, DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/state":
                self._send_json(200, build_state_payload(run_dir))
            elif path == "/api/requests":
                from urllib.parse import parse_qs
                viewer_vals = parse_qs(parsed.query).get("viewer")
                if viewer_vals and viewer_vals[0].strip():
                    viewer = viewer_vals[0].strip()
                    marked = mark_requests_viewed(run_dir, viewer)
                    if marked:
                        cli_log("inbox", f"Marked {marked} request(s) read by {viewer}")
                self._send_json(200, {"requests": load_delayed_requests(run_dir)})
            elif path.startswith("/fonts/"):
                rel = unquote(path[len("/fonts/"):]).lstrip("/")
                try:
                    candidate = (REPO_FONTS_DIR / rel).resolve()
                    base = REPO_FONTS_DIR.resolve()
                    if not str(candidate).startswith(str(base) + os.sep) or not candidate.is_file():
                        self._send_json(404, {"error": "font not found"})
                        return
                    mime = FONT_MIME_TYPES.get(candidate.suffix.lower())
                    if not mime:
                        self._send_json(404, {"error": "unsupported font format"})
                        return
                    self._send(200, candidate.read_bytes(), mime, {"Cache-Control": "public, max-age=86400"})
                except OSError:
                    self._send_json(404, {"error": "font not found"})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            body = _read_json_body(self)
            if body is None:
                self._send_json(400, {"error": "invalid json"})
                return

            if path == "/api/cutoff":
                try:
                    info = update_cutoff(
                        run_dir,
                        new_cutoff_iso=body.get("cutoff"),
                        delta_minutes=body.get("delta_minutes"),
                    )
                    cli_log("cutoff", f"Updated -> {info.get('cutoff')} (remaining {fmt_duration_short(info.get('remaining_seconds'))})")
                    self._send_json(200, info)
                except (ValueError, OSError) as exc:
                    cli_log("cutoff", f"Update rejected: {exc}")
                    self._send_json(400, {"error": str(exc)})
            elif path == "/api/resume-now":
                (run_dir / "resume-now").touch()
                cli_log("action", f"resume-now triggered by {self.address_string()}")
                self._send_json(200, {"ok": True})
            elif path == "/api/refresh-usage":
                cli_log("action", f"Manual quota refresh requested by {self.address_string()}")
                threading.Thread(target=poll_usage_once, daemon=True).start()
                self._send_json(202, {"ok": True})
            elif path == "/api/requests":
                try:
                    item = create_delayed_request(
                        run_dir,
                        text=str(body.get("text") or ""),
                        response_mode=str(body.get("response_mode") or "reply"),
                    )
                    cli_log("inbox", f"Queued {item['id']} ({item['response_mode']}): {item['text'][:80]}")
                    self._send_json(201, item)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
            elif path == "/api/requests/mark-read":
                viewer = str(body.get("viewer") or body.get("responder") or "orchestrator")
                raw_ids = body.get("ids")
                req_ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else None
                marked = mark_requests_viewed(run_dir, viewer, req_ids=req_ids)
                if marked:
                    cli_log("inbox", f"Marked {marked} request(s) read by {viewer}")
                self._send_json(200, {"ok": True, "marked": marked})
            elif re.fullmatch(r"/api/requests/[^/]+/(read|view)", path):
                req_id = unquote(path.split("/")[3])
                viewer = str(body.get("viewer") or body.get("responder") or "orchestrator")
                marked = mark_requests_viewed(run_dir, viewer, req_ids=[req_id])
                if marked:
                    cli_log("inbox", f"Marked {req_id} read by {viewer}")
                self._send_json(200, {"ok": True, "marked": marked})
            elif re.fullmatch(r"/api/requests/[^/]+/resolve", path):
                req_id = unquote(path.split("/")[3])
                try:
                    item = resolve_delayed_request(
                        run_dir,
                        req_id=req_id,
                        response=body.get("response"),
                        responder=body.get("responder"),
                    )
                    cli_log("inbox", f"Resolved {req_id} ({item['response_mode']}) by {item.get('completed_by')}")
                    self._send_json(200, item)
                except KeyError as exc:
                    self._send_json(404, {"error": str(exc)})
            elif re.fullmatch(r"/api/requests/[^/]+/edit", path):
                req_id = unquote(path.split("/")[3])
                self._handle_edit_request(req_id, body)
            elif re.fullmatch(r"/api/requests/[^/]+/delete", path):
                req_id = unquote(path.split("/")[3])
                self._handle_delete_request(req_id)
            else:
                self._send_json(404, {"error": "not found"})

        def do_PATCH(self):
            path = urlparse(self.path).path
            if not re.fullmatch(r"/api/requests/[^/]+", path):
                self._send_json(404, {"error": "not found"})
                return
            body = _read_json_body(self)
            if body is None:
                self._send_json(400, {"error": "invalid json"})
                return
            req_id = unquote(path.split("/")[3])
            self._handle_edit_request(req_id, body)

        def do_DELETE(self):
            path = urlparse(self.path).path
            if not re.fullmatch(r"/api/requests/[^/]+", path):
                self._send_json(404, {"error": "not found"})
                return
            req_id = unquote(path.split("/")[3])
            self._handle_delete_request(req_id)

        def _handle_edit_request(self, req_id: str, body: dict):
            try:
                item = edit_delayed_request(
                    run_dir,
                    req_id=req_id,
                    text=body.get("text"),
                    response_mode=body.get("response_mode"),
                )
                cli_log("inbox", f"Edited unread {req_id}")
                self._send_json(200, item)
            except KeyError as exc:
                self._send_json(404, {"error": str(exc)})
            except PermissionError as exc:
                self._send_json(409, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})

        def _handle_delete_request(self, req_id: str):
            try:
                removed = delete_delayed_request(run_dir, req_id=req_id)
                cli_log("inbox", f"Deleted unread {req_id}")
                self._send_json(200, {"deleted": removed["id"]})
            except KeyError as exc:
                self._send_json(404, {"error": str(exc)})
            except PermissionError as exc:
                self._send_json(409, {"error": str(exc)})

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
            stderr=subprocess.DEVNULL, text=True, timeout=5,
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
            check=True, timeout=10,
        )
        ts_url = f"https://{dns_name}:{port}" if dns_name else f"https://<tailnet-host>:{port}"
        return ts_url, ts_bin
    except (OSError, subprocess.SubprocessError) as exc:
        err_text = getattr(exc, "stderr", "") or str(exc)
        cli_log(
            "tailsc",
            f"Tailscale Serve unavailable ({err_text.strip() or type(exc).__name__}); "
            "enable HTTPS Certificates in Tailscale DNS settings, or run with --no-tailscale.",
        )
        return None, None


def stop_tailscale_serve(ts_bin: str | None, port: int) -> None:
    if not ts_bin:
        return
    try:
        subprocess.run(
            [ts_bin, "serve", f"--https={port}", "off"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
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
    (run_dir / "progress-url.txt").write_text("\n".join(url_lines) + "\n", encoding="utf-8")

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

#!/usr/bin/env python3
"""Dynamic priority-weighted Rex pane manager for Orchestrator subagents.

Manages dedicated `Subagents` tabs in Rex (max 10 panes per tab, spilling into
`Subagents 2`, `Subagents 3`, ...) with:
- Dynamic growth: starts large (100% -> split -> ...) and subdivides as agents arrive
- Finished-pane deprioritization: when an agent ends, its pane is relabeled
  (`✓` / `✗`), shrunk via Rex Lua API, dropped to score -10, and chosen FIRST
  as the split anchor for the next active agent (which claims ~72% of its space)
- Non-uniform geometry: staggered asymmetric split ratios (42-62%) for active panes
- Priority + depth weighting: direct subagents (depth=1) outrank sub-subagents (depth>=2)
- Dedicated compact zone: sub-subagents (depth>=2) route to a compact lower zone
- Native Rex Program Status Protocol (OSC 7501): emits working / done / error states
- Readable live output: formats raw OpenCode/Antigravity NDJSON streams into clean,
  scannable terminal output while preserving raw logs in `--log` for parsers
- Zero-token 10-minute auto-close: finished panes stay open 10m (Enter=close now,
  Ctrl+C=keep open in interactive shell) while returning immediately to --wait callers

Zero third-party dependencies — Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PRIORITY_WEIGHTS = {
    "critical": 4.0,
    "high": 3.0,
    "normal": 2.0,
    "low": 1.0,
}

CATEGORY_TO_PRIORITY = {
    "deep": "critical",
    "standard": "high",
    "visual-engineering": "high",
    "review": "normal",
    "quick": "low",
}

MAX_PANES_PER_TAB = 10
FINISHED_STATUSES = ("ok", "failed")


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


def current_session_target() -> str:
    """Return REX_SESSION or REX_BLOCK (Rex accepts a block ID anywhere -s takes a session)."""
    return (os.environ.get("REX_SESSION") or os.environ.get("REX_BLOCK") or "").strip()


def rex_reachable(rex_bin: str) -> bool:
    if current_session_target():
        return True
    for probe in ([rex_bin, "ls"], [rex_bin, "block", "ls"]):
        try:
            res = subprocess.run(probe, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
            if res.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def compute_score(priority: str, depth: int) -> float:
    base = PRIORITY_WEIGHTS.get(priority, 2.0)
    return round(base - max(0, depth - 1) * 2.5, 2)


def default_state_path(run_dir: str | None, rex_bin: str | None = None) -> Path:
    if run_dir:
        p = Path(run_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p / "rex-panes.json"
    sess = os.environ.get("REX_SESSION", "").strip()
    if not sess and rex_bin and current_session_target():
        try:
            out = subprocess.check_output(
                [rex_bin, "session", "inspect", current_session_target(), "--json"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
            )
            parsed = json.loads(out)
            if isinstance(parsed, dict):
                sess = str(parsed.get("id") or parsed.get("session_id") or "").strip()
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass
    sess = (sess or "default").replace("/", "_").replace(":", "_")
    return Path(tempfile.gettempdir()) / f"rex-subagents-{sess}.json"


def load_state(state_path: Path) -> dict:
    if not state_path.is_file():
        return {"tabs": []}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("tabs"), list):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"tabs": []}


def save_state(state_path: Path, data: dict) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def live_rex_blocks(rex_bin: str) -> set[str] | None:
    """Query Rex for currently open block IDs, or return None if unavailable."""
    session = current_session_target()
    cmds = [
        [rex_bin, "block", "ls", "--json"],
        [rex_bin, "block", "ls", "-A", "--json"],
    ]
    if session:
        cmds = [[rex_bin, "block", "ls", "-s", session, "--json"], *cmds]
    for cmd in cmds:
        try:
            out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True, timeout=4)
            parsed = json.loads(out)
            ids: set[str] = set()

            def walk(obj):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if k in ("id", "block_id") and isinstance(v, str):
                            if v.startswith(("session:", "window:", "split:", "client:")):
                                continue
                            if v.startswith("block:") or len(v) >= 8:
                                ids.add(v)
                        walk(v)
                elif isinstance(obj, list):
                    for item in obj:
                        walk(item)

            walk(parsed)
            if ids:
                return ids
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            continue
    return None


def prune_tabs(state: dict, rex_bin: str | None) -> None:
    """Remove blocks that have already closed or passed their auto-close expiry."""
    now = time.time()
    live_ids = live_rex_blocks(rex_bin) if rex_bin else None

    cleaned_tabs = []
    for tab in state.get("tabs", []):
        kept_blocks = []
        for blk in tab.get("blocks", []):
            bid = blk.get("block_id", "")
            expires_at = blk.get("expires_at")
            if expires_at and now >= expires_at:
                continue
            if live_ids is not None and bid and bid not in live_ids:
                continue
            kept_blocks.append(blk)
        if kept_blocks:
            tab["blocks"] = kept_blocks
            cleaned_tabs.append(tab)
    state["tabs"] = cleaned_tabs


def is_finished(blk: dict) -> bool:
    return blk.get("status") in FINISHED_STATUSES


def choose_split_plan(tab: dict, score: float, depth: int) -> tuple[str, str, int, str]:
    """Choose (anchor_block_id, direction, pct, zone) with finished-pane deprioritization.

    - Finished/deactivated panes are ALWAYS split first, giving the new active agent
      68-74% of that pane's area so active work stays large and finished panes shrink.
    - Sub-subagents (depth >= 2) route to the dedicated `compact` zone.
    - Active direct subagents (depth == 1) subdivide the `main` zone with staggered
      non-uniform ratios weighted by priority.
    """
    blocks = tab["blocks"]
    count = len(blocks)
    zone = "compact" if depth >= 2 else "main"

    # 1. Always reclaim space from finished/deactivated panes first
    finished = [b for b in blocks if is_finished(b)]
    if finished:
        anchor = min(
            finished,
            key=lambda b: (b.get("splits", 0), b.get("finished_at", b.get("created_at", 0))),
        )
        direction = "right" if (anchor.get("splits", 0) % 2 == 0) else "below"
        reclaim_ratios = [72, 68, 74, 70]
        pct = reclaim_ratios[count % len(reclaim_ratios)]
        if depth >= 2:
            pct = max(56, pct - 12)
        return anchor["block_id"], direction, pct, zone

    compact_blocks = [b for b in blocks if b.get("zone") == "compact"]
    main_blocks = [b for b in blocks if b.get("zone") != "compact"] or blocks

    # 2. Dedicated compact zone for sub-subagents (depth >= 2)
    if depth >= 2:
        if not compact_blocks:
            anchor = min(main_blocks, key=lambda b: (b.get("score", 2.0), -b.get("splits", 0)))
            return anchor["block_id"], "below", 34, "compact"
        anchor = min(compact_blocks, key=lambda b: (b.get("splits", 0), b.get("created_at", 0)))
        direction = "right" if (anchor.get("splits", 0) % 2 == 0) else "below"
        staggered = [46, 53, 44, 56, 48]
        pct = staggered[len(compact_blocks) % len(staggered)]
        return anchor["block_id"], direction, pct, "compact"

    # 3. Active main zone for direct subagents (depth == 1)
    if count == 1:
        anchor = main_blocks[0]
        delta = score - anchor.get("score", 2.0)
        if delta > 0:
            pct = 58
        elif delta < 0:
            pct = 42
        else:
            pct = 46
        return anchor["block_id"], "right", pct, "main"

    anchor = min(main_blocks, key=lambda b: (b.get("splits", 0), b.get("score", 2.0)))
    splits = anchor.get("splits", 0)
    direction = "below" if (splits % 2 == 0) else "right"

    delta = score - anchor.get("score", 2.0)
    base_ratios = [44, 54, 41, 48, 57, 43]
    pct = base_ratios[count % len(base_ratios)]
    if delta >= 1.5:
        pct = min(62, pct + 10)
    elif delta <= -1.5:
        pct = max(34, pct - 8)

    return anchor["block_id"], direction, pct, "main"


def _shorten(val: object, limit: int = 120) -> str:
    text = " ".join(str(val or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _extract_tool_summary(obj: dict) -> str:
    for key in ("command", "cmd", "path", "file_path", "filePath", "pattern", "query", "url", "description"):
        if obj.get(key):
            return _shorten(obj[key], 96)
    if obj:
        pairs = [f"{k}={_shorten(v, 36)}" for k, v in list(obj.items())[:2]]
        return ", ".join(pairs)
    return ""


def _format_json_event(obj: dict) -> list[str]:
    """Turn one OpenCode / Antigravity NDJSON event into clean readable terminal lines."""
    DIM = "\033[2m"
    BOLD = "\033[1m"
    CYAN = "\033[36m"
    GREEN = "\033[32m"
    RED = "\033[31m"
    YELLOW = "\033[33m"
    RST = "\033[0m"

    etype = str(obj.get("type") or obj.get("event") or "").lower()

    # OpenCode `--format json` events
    if etype == "text":
        part = obj.get("part") if isinstance(obj.get("part"), dict) else {}
        text = part.get("text") or obj.get("text") or ""
        return [str(text)] if str(text).strip() else []

    if etype == "reasoning":
        part = obj.get("part") if isinstance(obj.get("part"), dict) else {}
        text = str(part.get("text") or obj.get("text") or "").strip()
        if not text:
            return []
        first = _shorten(text, 110)
        return [f"{DIM}… {first}{RST}"]

    if etype in ("tool_use", "tool_call", "function_call"):
        part = obj.get("part") if isinstance(obj.get("part"), dict) else obj
        tool = part.get("tool") or part.get("name") or obj.get("name") or "tool"
        state = part.get("state") if isinstance(part.get("state"), dict) else {}
        inp = state.get("input") or part.get("input") or part.get("args") or obj.get("arguments") or {}
        if isinstance(inp, str):
            try:
                inp = json.loads(inp)
            except json.JSONDecodeError:
                inp = {"arg": inp}
        summary = _extract_tool_summary(inp) if isinstance(inp, dict) else _shorten(inp, 96)
        status = str(state.get("status") or "").lower()
        out = [f"{CYAN}{BOLD}▸ {tool}{RST}" + (f" {DIM}{summary}{RST}" if summary else "")]
        if status == "error":
            err = _shorten(state.get("error") or state.get("output") or "failed", 140)
            out.append(f"  {RED}✗ {err}{RST}")
        return out

    if etype in ("tool_result", "function_response"):
        tool = obj.get("name") or obj.get("tool") or "tool"
        is_err = bool(obj.get("is_error") or obj.get("error"))
        if is_err:
            err = _shorten(obj.get("error") or obj.get("content") or "failed", 140)
            return [f"  {RED}✗ {tool}: {err}{RST}"]
        return []

    if etype == "step_finish":
        part = obj.get("part") if isinstance(obj.get("part"), dict) else {}
        reason = part.get("reason") or obj.get("reason") or ""
        tokens = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
        if tokens:
            tin = tokens.get("input") or 0
            tout = tokens.get("output") or 0
            return [f"{DIM}· step {reason} (in={tin} out={tout}){RST}".strip()]
        return []

    if etype in ("step_start", "session", "init", "ping", "heartbeat", "metadata"):
        return []

    if etype == "error":
        err = obj.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or err.get("data") or json.dumps(err)
        else:
            msg = err or obj.get("message") or "unknown error"
        return [f"{RED}{BOLD}✗ Error:{RST} {RED}{_shorten(msg, 220)}{RST}"]

    # Antigravity `agy --output-format stream-json` events
    if etype == "result":
        res = obj.get("result") if isinstance(obj.get("result"), dict) else obj
        status = str(res.get("status") or "DONE").upper()
        color = GREEN if status in ("SUCCESS", "OK", "DONE") else RED
        icon = "✓" if color == GREEN else "✗"
        lines = [f"\n{color}{BOLD}{icon} {status}{RST}"]
        summary = res.get("summary") or res.get("text") or res.get("output") or res.get("error")
        if isinstance(summary, str) and summary.strip():
            lines.append(summary.strip())
        return lines

    if etype in ("message", "assistant", "delta", "content", "output"):
        for key in ("delta", "text", "content", "message"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return [val.rstrip("\n")]
            if isinstance(val, dict):
                inner = val.get("text") or val.get("content")
                if isinstance(inner, str) and inner.strip():
                    return [inner.rstrip("\n")]
        return []

    # Fallback for unrecognized JSON: show human-readable fields if present, hide noisy telemetry
    for key in ("error", "message", "text", "content"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            prefix = f"{YELLOW}• {RST}" if key != "error" else f"{RED}✗ {RST}"
            return [f"{prefix}{val.strip()}"]
    return []


def cmd_format_stream(args: argparse.Namespace) -> int:
    """Read stdin line-by-line, teeing raw lines to --log while printing clean output to stdout."""
    log_fh = None
    if args.log:
        log_path = Path(args.log)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_fh = log_path.open("w", encoding="utf-8")

    try:
        for raw_line in sys.stdin:
            if log_fh is not None:
                log_fh.write(raw_line)
                log_fh.flush()
            stripped = raw_line.strip()
            if stripped.startswith("{") and stripped.endswith("}"):
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, dict):
                        rendered = _format_json_event(parsed)
                        for line in rendered:
                            sys.stdout.write(line + "\n")
                        if rendered:
                            sys.stdout.flush()
                        continue
                except json.JSONDecodeError:
                    pass
            sys.stdout.write(raw_line)
            sys.stdout.flush()
    except KeyboardInterrupt:
        return 130
    finally:
        if log_fh is not None:
            log_fh.close()
    return 0


def build_wrapper_command(
    cmd: list[str],
    label: str,
    priority: str,
    depth: int,
    log_file: str | None,
    sentinel_file: Path | None,
    state_path: Path,
    close_after: int,
) -> list[str]:
    """Wrap the agent command with OSC 7501 status, readable stream formatting, and 10m auto-close."""
    mgr_py = str(Path(__file__).resolve())
    inner = " ".join(shlex.quote(c) for c in cmd)
    log_q = shlex.quote(log_file or "")
    sent_q = shlex.quote(str(sentinel_file) if sentinel_file else "")
    state_q = shlex.quote(str(state_path))
    mgr_q = shlex.quote(mgr_py)
    label_q = shlex.quote(label)
    prio_q = shlex.quote(priority)

    script = f"""
set -o pipefail
printf '\\033]7501;state=working\\033\\\\'
printf '\\033[1m%s\\033[0m  \\033[2m[%s · depth %d]\\033[0m\\n' {label_q} {prio_q} {depth}
printf '\\033[2m────────────────────────────────────────\\033[0m\\n'
LOG_FILE={log_q}
if [[ -n "$LOG_FILE" ]]; then
  {inner} 2>&1 | python3 -u {mgr_q} format-stream --log "$LOG_FILE"
  rc=${{PIPESTATUS[0]}}
else
  {inner} 2>&1 | python3 -u {mgr_q} format-stream
  rc=${{PIPESTATUS[0]}}
fi
if [[ "$rc" -eq 0 ]]; then
  printf '\\033]7501;state=done\\033\\\\'
else
  printf '\\033]7501;state=error\\033\\\\'
fi
if [[ -n {sent_q} ]]; then
  printf '%s\\n' "$rc" > {sent_q}
fi
python3 {mgr_q} mark-done --state {state_q} --block "${{REX_BLOCK:-}}" --exit-code "$rc" --close-after {close_after} 2>/dev/null || true
mins=$(( ({close_after} + 59) / 60 ))
if [[ "$rc" -eq 0 ]]; then
  printf '\\n\\033[32m✓ Done (exit 0)\\033[0m \\033[2m— closing in %dm (Enter=close, Ctrl+C=keep)\\033[0m\\n' "$mins"
else
  printf '\\n\\033[31m✗ Failed (exit %d)\\033[0m \\033[2m— closing in %dm (Enter=close, Ctrl+C=keep)\\033[0m\\n' "$rc" "$mins"
fi
trap 'printf "\\nKeeping pane open.\\n"; exec "${{SHELL:-/bin/bash}}"' INT
if [[ -r /dev/tty ]]; then
  read -r -t {close_after} _ </dev/tty || true
else
  sleep {close_after}
fi
exit "$rc"
""".strip()

    return ["bash", "-lc", script]


def parse_creation_ids(stdout: str) -> tuple[str, str]:
    """Return (block_id, window_id) from rex run/split --json output."""
    try:
        parsed = json.loads(stdout)
        if isinstance(parsed, dict):
            bids = parsed.get("block_ids") or []
            block_id = str(bids[0]) if bids else str(parsed.get("block_id") or parsed.get("id") or "")
            window_id = str(parsed.get("window_id") or "")
            if block_id:
                return block_id, window_id
    except json.JSONDecodeError:
        pass
    return f"unknown-{time.time_ns()}", ""


def run_rex_lua(rex_bin: str, lua: str, session: str = "") -> bool:
    cmd = [rex_bin, "do"]
    target = session or current_session_target()
    if target:
        cmd += ["-s", target]
    cmd += ["-e", lua]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def set_window_label(rex_bin: str, window_id: str, label: str) -> None:
    """Best-effort label the Rex tab (window) e.g. 'Subagents' or 'Subagents 2'."""
    if not window_id or not label:
        return
    session = current_session_target()
    rename_cmd = [rex_bin, "window", "rename"]
    if session:
        rename_cmd += ["-s", session]
    rename_cmd += [window_id, label]
    try:
        res = subprocess.run(rename_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        if res.returncode == 0:
            return
    except (OSError, subprocess.SubprocessError):
        pass
    lua = (
        f'rex.session.set_window_label{{ window_id = {json.dumps(window_id)}, '
        f'label = {json.dumps(label)} }}'
    )
    run_rex_lua(rex_bin, lua, session)


def deprioritize_finished_pane(rex_bin: str, block_id: str, label: str, exit_code: int) -> None:
    """Relabel a finished pane (`✓`/`✗`) and nudge its split smaller so active panes dominate."""
    if not rex_bin or not block_id:
        return
    prefix = "✓" if exit_code == 0 else "✗"
    clean_label = label.lstrip("✓✗ ").strip()
    new_label = f"{prefix} {clean_label}" if clean_label else prefix
    lua_label = (
        f'rex.session.set_block_label{{ block_id = {json.dumps(block_id)}, '
        f'label = {json.dumps(new_label)} }}'
    )
    run_rex_lua(rex_bin, lua_label)
    # Best-effort shrink via Rex Lua API (no-op if solo pane or unsupported signature)
    for direction in ("left", "up"):
        lua_resize = (
            f'rex.session.resize_pane{{ block_id = {json.dumps(block_id)}, '
            f'direction = {json.dumps(direction)}, amount = 12 }}'
        )
        if run_rex_lua(rex_bin, lua_resize):
            break


def cmd_spawn(args: argparse.Namespace) -> int:
    rex_bin = find_rex()
    if not rex_bin or not rex_reachable(rex_bin):
        print("Error: Rex Server is not reachable.", file=sys.stderr)
        return 125

    priority = args.priority
    if not priority and args.category:
        priority = CATEGORY_TO_PRIORITY.get(args.category, "normal")
    priority = priority or "normal"
    depth = max(1, args.depth)
    score = compute_score(priority, depth)

    state_path = default_state_path(args.run_dir, rex_bin)
    lock_path = state_path.with_suffix(".lock")
    sentinel_file: Path | None = None
    if args.wait:
        fd, spath = tempfile.mkstemp(prefix="rex-pane-done-", suffix=".rc")
        os.close(fd)
        os.unlink(spath)
        sentinel_file = Path(spath)

    wrapped = build_wrapper_command(
        cmd=args.command,
        label=args.label,
        priority=priority,
        depth=depth,
        log_file=args.log,
        sentinel_file=sentinel_file,
        state_path=state_path,
        close_after=args.close_after,
    )

    session = current_session_target()
    block_id = ""

    with lock_path.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        state = load_state(state_path)
        prune_tabs(state, rex_bin)

        target_tab = None
        for tab in state["tabs"]:
            if len(tab.get("blocks", [])) < MAX_PANES_PER_TAB:
                target_tab = tab
                break

        if target_tab is None:
            tab_num = len(state["tabs"]) + 1
            tab_name = "Subagents" if tab_num == 1 else f"Subagents {tab_num}"
            rex_cmd = [rex_bin, "run"]
            if session:
                rex_cmd += ["-s", session]
            rex_cmd += [
                "--label", args.label,
                "--focus=false",
                "-c", args.cwd,
                "--json",
                "--",
                *wrapped,
            ]
            res = subprocess.run(rex_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0:
                print(f"Warning: rex run failed ({res.stderr.strip()}); falling back.", file=sys.stderr)
                return 125
            block_id, window_id = parse_creation_ids(res.stdout)
            set_window_label(rex_bin, window_id, tab_name)
            new_tab = {
                "name": tab_name,
                "window_id": window_id,
                "blocks": [{
                    "block_id": block_id,
                    "label": args.label,
                    "priority": priority,
                    "depth": depth,
                    "score": score,
                    "zone": "compact" if depth >= 2 else "main",
                    "splits": 0,
                    "status": "running",
                    "created_at": time.time(),
                }],
            }
            state["tabs"].append(new_tab)
            save_state(state_path, state)
        else:
            anchor_id, direction, pct, zone = choose_split_plan(target_tab, score, depth)
            rex_cmd = [rex_bin, "split"]
            if session:
                rex_cmd += ["-s", session]
            rex_cmd += [
                "-b", anchor_id,
                "--split", direction,
                "--ratio", str(pct),
                "--label", args.label,
                "--focus=false",
                "-c", args.cwd,
                "--json",
                "--",
                *wrapped,
            ]
            res = subprocess.run(rex_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0:
                retry_cmd = [c for i, c in enumerate(rex_cmd) if c != "--ratio" and (i == 0 or rex_cmd[i - 1] != "--ratio")]
                res_retry = subprocess.run(retry_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if res_retry.returncode == 0:
                    res = res_retry
            if res.returncode != 0:
                print(f"Warning: rex split failed ({res.stderr.strip()}); opening new Subagents tab.", file=sys.stderr)
                tab_num = len(state["tabs"]) + 1
                tab_name = "Subagents" if tab_num == 1 else f"Subagents {tab_num}"
                fb_cmd = [rex_bin, "run"]
                if session:
                    fb_cmd += ["-s", session]
                fb_cmd += ["--label", args.label, "--focus=false", "-c", args.cwd, "--json", "--", *wrapped]
                res = subprocess.run(fb_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if res.returncode != 0:
                    print(f"Warning: rex split/run failed ({res.stderr.strip()}).", file=sys.stderr)
                    return 125
                block_id, window_id = parse_creation_ids(res.stdout)
                set_window_label(rex_bin, window_id, tab_name)
                state["tabs"].append({
                    "name": tab_name,
                    "window_id": window_id,
                    "blocks": [{
                        "block_id": block_id,
                        "label": args.label,
                        "priority": priority,
                        "depth": depth,
                        "score": score,
                        "zone": zone,
                        "splits": 0,
                        "status": "running",
                        "created_at": time.time(),
                    }],
                })
            else:
                block_id, _wid = parse_creation_ids(res.stdout)
                for b in target_tab["blocks"]:
                    if b["block_id"] == anchor_id:
                        b["splits"] = b.get("splits", 0) + 1
                        break
                target_tab["blocks"].append({
                    "block_id": block_id,
                    "label": args.label,
                    "priority": priority,
                    "depth": depth,
                    "score": score,
                    "zone": zone,
                    "splits": 0,
                    "status": "running",
                    "created_at": time.time(),
                })
            save_state(state_path, state)

    if not args.wait:
        print(block_id)
        return 0

    assert sentinel_file is not None
    try:
        while not sentinel_file.exists():
            time.sleep(0.5)
        rc_text = sentinel_file.read_text(encoding="utf-8").strip()
        return int(rc_text) if rc_text.lstrip("-").isdigit() else 0
    except KeyboardInterrupt:
        return 130
    finally:
        try:
            sentinel_file.unlink(missing_ok=True)
        except OSError:
            pass


def cmd_mark_done(args: argparse.Namespace) -> int:
    state_path = Path(args.state)
    if not state_path.is_file() or not args.block:
        return 0
    lock_path = state_path.with_suffix(".lock")
    finished_label = ""
    with lock_path.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        state = load_state(state_path)
        now = time.time()
        for tab in state.get("tabs", []):
            for blk in tab.get("blocks", []):
                if blk.get("block_id") == args.block:
                    blk["status"] = "ok" if args.exit_code == 0 else "failed"
                    blk["exit_code"] = args.exit_code
                    blk["score"] = -10.0
                    blk["finished_at"] = now
                    blk["expires_at"] = now + args.close_after
                    finished_label = str(blk.get("label") or "")
        save_state(state_path, state)
    rex_bin = find_rex()
    if rex_bin:
        deprioritize_finished_pane(rex_bin, args.block, finished_label, args.exit_code)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    rex_bin = find_rex()
    state_path = default_state_path(args.run_dir, rex_bin)
    state = load_state(state_path)
    prune_tabs(state, rex_bin)
    save_state(state_path, state)
    print(json.dumps(state, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Priority-weighted Rex Subagents pane manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sp = sub.add_parser("spawn")
    p_sp.add_argument("--label", required=True)
    p_sp.add_argument("--cwd", default=os.getcwd())
    p_sp.add_argument("--priority", choices=("critical", "high", "normal", "low"), default="")
    p_sp.add_argument("--category", default="")
    p_sp.add_argument("--depth", type=int, default=1)
    p_sp.add_argument("--run-dir", default="")
    p_sp.add_argument("--log", default="")
    p_sp.add_argument("--close-after", type=int, default=600)
    p_sp.add_argument("--wait", action="store_true")
    p_sp.add_argument("command", nargs=argparse.REMAINDER)

    p_md = sub.add_parser("mark-done")
    p_md.add_argument("--state", required=True)
    p_md.add_argument("--block", required=True)
    p_md.add_argument("--exit-code", type=int, default=0)
    p_md.add_argument("--close-after", type=int, default=600)

    p_fs = sub.add_parser("format-stream")
    p_fs.add_argument("--log", default="")

    p_st = sub.add_parser("status")
    p_st.add_argument("--run-dir", default="")

    args = parser.parse_args()
    if args.cmd == "spawn":
        if args.command and args.command[0] == "--":
            args.command = args.command[1:]
        if not args.command:
            print("Error: provide a command after '--'.", file=sys.stderr)
            return 2
        return cmd_spawn(args)
    if args.cmd == "mark-done":
        return cmd_mark_done(args)
    if args.cmd == "format-stream":
        return cmd_format_stream(args)
    return cmd_status(args)


if __name__ == "__main__":
    raise SystemExit(main())

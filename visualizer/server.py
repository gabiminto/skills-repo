#!/usr/bin/env python3
"""Standalone Architecture Visualizer Server for skills-repo.

Human-facing local web app (not a skill, never linked by install.sh).
Serves an interactive Cytoscape.js + ELK + Mermaid architecture explorer
and dynamically scans skills/, skills.json, agents/, and configs/ via
GET /api/repo-map so the Skills Hub diagram never goes stale.

Usage:
  python3 visualizer/server.py [--host 127.0.0.1] [--port 8787] [--open]
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

VIZ_DIR = Path(__file__).resolve().parent
REPO_ROOT = VIZ_DIR.parent

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


def _git_info() -> dict:
    info = {"branch": "unknown", "head": "unknown"}
    try:
        info["branch"] = subprocess.check_output(
            ["git", "branch", "--show-current"],
            cwd=REPO_ROOT, stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip() or "detached"
        info["head"] = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT, stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        pass
    return info


def _parse_frontmatter(md_path: Path) -> dict:
    meta: dict = {}
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return meta
    if not text.startswith("---"):
        return meta
    parts = text.split("---", 2)
    if len(parts) < 3:
        return meta
    fm = parts[1]
    for key in ("name", "description", "disable-model-invocation", "model"):
        m = re.search(rf"^{re.escape(key)}:\s*(.+)$", fm, re.MULTILINE)
        if m:
            val = m.group(1).strip().strip('"').strip("'")
            if val in (">-", ">", "|"):
                # Grab indented continuation lines
                lines = fm[m.end():].splitlines()
                collected = []
                for ln in lines:
                    if ln.startswith((" ", "\t")):
                        collected.append(ln.strip())
                    elif ln.strip():
                        break
                val = " ".join(collected)
            meta[key] = val
    return meta


def scan_repo_map() -> dict:
    """Scan live repository metadata for the interactive visualizer."""
    manifest_path = REPO_ROOT / "skills.json"
    manifest: dict = {"dependencies": [], "external_skills": []}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass

    custom_skills = []
    skills_dir = REPO_ROOT / "skills"
    if skills_dir.is_dir():
        for d in sorted(skills_dir.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            skill_md = d / "SKILL.md"
            fm = _parse_frontmatter(skill_md) if skill_md.is_file() else {}
            scripts_dir = d / "scripts"
            scripts = (
                sorted(p.name for p in scripts_dir.iterdir() if not p.name.startswith("."))
                if scripts_dir.is_dir() else []
            )
            custom_skills.append({
                "name": fm.get("name") or d.name,
                "dir": f"skills/{d.name}",
                "description": fm.get("description") or "",
                "explicit_only": str(fm.get("disable-model-invocation", "")).lower() == "true",
                "scripts": scripts,
            })

    def _scan_agents(folder: str) -> list[dict]:
        out = []
        adir = REPO_ROOT / folder
        if adir.is_dir():
            for p in sorted(adir.glob("*.md")):
                fm = _parse_frontmatter(p)
                out.append({
                    "name": fm.get("name") or p.stem,
                    "file": f"{folder}/{p.name}",
                    "model": fm.get("model") or "",
                    "description": fm.get("description") or "",
                })
        return out

    configs = []
    cfg_dir = REPO_ROOT / "configs"
    if cfg_dir.is_dir():
        for d in sorted(cfg_dir.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                files = sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())
                configs.append({"name": d.name, "dir": f"configs/{d.name}", "files": files})

    return {
        "repo_name": REPO_ROOT.name,
        "repo_root": str(REPO_ROOT),
        "git": _git_info(),
        "custom_skills": custom_skills,
        "external_skills": manifest.get("external_skills", []),
        "dependencies": manifest.get("dependencies", []),
        "opencode_agents": _scan_agents("agents"),
        "antigravity_agents": _scan_agents("agents-antigravity"),
        "configs": configs,
    }


def pick_port(host: str, preferred: int) -> int:
    for port in ([preferred] if preferred else []) + list(range(8787, 8815)) + [0]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return s.getsockname()[1]
            except OSError:
                continue
    return 0


class VisualizerHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/repo-map":
            payload = json.dumps(scan_repo_map(), indent=2).encode("utf-8")
            self._send(200, payload, "application/json; charset=utf-8")
            return

        rel = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        target = (VIZ_DIR / rel).resolve()
        if not str(target).startswith(str(VIZ_DIR)) or not target.is_file():
            self._send(404, b'{"error":"not found"}', "application/json")
            return
        mime = MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self._send(200, target.read_bytes(), mime)


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive skills-repo architecture visualizer")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--open", action="store_true", help="Open the visualizer in your default browser")
    args = parser.parse_args()

    port = pick_port(args.host, args.port)
    server = ThreadingHTTPServer((args.host, port), VisualizerHandler)
    scheme = "http://"
    display_host = "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host
    url = f"{scheme}{display_host}:{port}"

    print("=== skills-repo Architecture Visualizer ===", flush=True)
    print(f"Repo : {REPO_ROOT}", flush=True)
    print(f"URL  : {url}", flush=True)
    print("Note : Human-facing local viewer only (not loaded by any skill).", flush=True)
    print("Press Ctrl+C to stop.", flush=True)

    if args.open:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped cleanly.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

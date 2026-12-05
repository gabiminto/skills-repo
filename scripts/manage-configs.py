#!/usr/bin/env python3
"""Cross-platform config manager for OpenCode and OpenUsage (macOS + Linux).

Tracks safe, non-secret config files under configs/opencode/ and configs/openusage/,
symlinks them into ${XDG_CONFIG_HOME:-~/.config}/{opencode,openusage}/ with automatic
backups of pre-existing local files, and scans for accidental hardcoded secrets
during import.

Zero third-party dependencies — Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

BLOCKED_FILENAMES = {
    ".gitkeep",
    ".DS_Store",
    "auth.json",
    "credentials.json",
    ".env",
}

BLOCKED_SUBSTRINGS = ("auth", "token", "secret", "credential")

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI/API key (sk-...)", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("Firecrawl API key", re.compile(r"\bfc-[A-Za-z0-9]{16,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b")),
    (
        "Hardcoded api_key/token value",
        re.compile(r'"(?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret)"\s*:\s*"(?!\{env:|\$|YOUR_|REPLACE_)[^"]{12,}"', re.IGNORECASE),
    ),
]


def xdg_config_home() -> Path:
    val = os.environ.get("XDG_CONFIG_HOME")
    return Path(val) if val else (Path.home() / ".config")


def config_targets() -> dict[str, dict]:
    cfg = xdg_config_home()
    return {
        "opencode": {
            "repo_subdir": Path("configs") / "opencode",
            "target_dir": cfg / "opencode",
            "import_files": ["opencode.json", "opencode.jsonc", "tui.json", "tui.jsonc"],
            "import_globs": [],
        },
        "openusage": {
            "repo_subdir": Path("configs") / "openusage",
            "target_dir": cfg / "openusage",
            "import_files": ["settings.json"],
            "import_globs": ["themes/*.json"],
            "copy_files": {"settings.json"},
        },
    }


def is_blocked_name(rel: Path) -> bool:
    name = rel.name
    if name in BLOCKED_FILENAMES or name.endswith(".key") or name.startswith(".env"):
        return True
    lower = name.lower()
    return any(sub in lower for sub in BLOCKED_SUBSTRINGS)


def scan_for_secrets(text: str) -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for label, pat in SECRET_PATTERNS:
            if pat.search(line):
                findings.append((lineno, label))
                break
    return findings


def repo_config_files(repo_root: Path, app: str) -> list[Path]:
    spec = config_targets()[app]
    base = repo_root / spec["repo_subdir"]
    if not base.is_dir():
        return []
    found: list[Path] = []
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(base)
        if is_blocked_name(rel):
            continue
        found.append(rel)
    return found


def prune_stale_links(target_dir: Path, repo_app_dir: Path, keep_rels: set[Path], quiet: bool) -> int:
    if not target_dir.is_dir():
        return 0
    removed = 0
    prefix = str(repo_app_dir.resolve()) + os.sep
    for p in list(target_dir.rglob("*")):
        if not p.is_symlink():
            continue
        try:
            dest = os.readlink(p)
        except OSError:
            continue
        if dest.startswith(prefix):
            rel = p.relative_to(target_dir)
            if rel not in keep_rels:
                p.unlink()
                removed += 1
                if not quiet:
                    print(f"[rm]   Pruned stale config symlink: {p}")
    return removed


def cmd_link(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    targets = config_targets()

    for app, spec in targets.items():
        repo_app_dir = (repo_root / spec["repo_subdir"]).resolve()
        target_dir = spec["target_dir"]
        rels = repo_config_files(repo_root, app)
        keep = set(rels)

        prune_stale_links(target_dir, repo_app_dir, keep, args.quiet)
        if not rels:
            continue

        copy_files = spec.get("copy_files", set())
        for rel in rels:
            src = repo_app_dir / rel
            dst = target_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)

            # Stateful files like openusage/settings.json are copied once so runtime
            # auto-detection never writes local paths back into the git repo.
            if str(rel) in copy_files:
                if dst.is_symlink() and os.readlink(dst) == str(src):
                    dst.unlink()
                    shutil.copy2(src, dst)
                elif not dst.exists():
                    shutil.copy2(src, dst)
                continue

            if args.copy:
                if dst.is_symlink():
                    dst.unlink()
                elif dst.exists():
                    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                    backup = dst.with_name(f"{dst.name}.bak.{stamp}")
                    shutil.move(str(dst), str(backup))
                    if not args.quiet:
                        print(f"[bak]  Backed up existing {dst} -> {backup}")
                shutil.copy2(src, dst)
            else:
                if dst.is_symlink() and os.readlink(dst) == str(src):
                    continue
                if dst.is_symlink():
                    dst.unlink()
                elif dst.exists():
                    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                    backup = dst.with_name(f"{dst.name}.bak.{stamp}")
                    shutil.move(str(dst), str(backup))
                    if not args.quiet:
                        print(f"[bak]  Backed up existing {dst} -> {backup}")
                dst.symlink_to(src)

        if not args.quiet:
            mode = "copy" if args.copy else "symlink"
            print(f"Linked {len(rels)} {app} config(s) ({mode}) -> {target_dir}")

    return 0


def cmd_unlink(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    for app, spec in config_targets().items():
        repo_app_dir = (repo_root / spec["repo_subdir"]).resolve()
        removed = prune_stale_links(spec["target_dir"], repo_app_dir, set(), args.quiet)
        if removed and not args.quiet:
            print(f"Removed {removed} hub-managed {app} config link(s) from {spec['target_dir']}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    targets = config_targets()
    apps = list(targets.keys()) if args.app == "all" else [args.app]

    imported = 0
    blocked_by_secret = False

    for app in apps:
        spec = targets[app]
        src_root: Path = spec["target_dir"]
        dst_root: Path = (repo_root / spec["repo_subdir"]).resolve()
        dst_root.mkdir(parents=True, exist_ok=True)

        candidates: list[Path] = []
        for fname in spec["import_files"]:
            p = src_root / fname
            if p.is_file():
                candidates.append(p)
        for pattern in spec["import_globs"]:
            for p in sorted(src_root.glob(pattern)):
                if p.is_file():
                    candidates.append(p)

        if not candidates:
            print(f"[info] No {app} config files found in {src_root}.")
            continue

        for src in candidates:
            rel = src.relative_to(src_root)
            if is_blocked_name(rel):
                print(f"[skip] Refusing to import sensitive filename: {src}", file=sys.stderr)
                continue

            dst = dst_root / rel
            if src.is_symlink() and src.resolve() == dst.resolve():
                print(f"[ok]   {app}/{rel} is already tracked and symlinked.")
                continue

            content = src.read_text(encoding="utf-8", errors="replace")
            findings = scan_for_secrets(content)
            if findings and not args.allow_secrets:
                blocked_by_secret = True
                print(f"[WARN] Potential secret(s) detected in {src}:", file=sys.stderr)
                for lineno, label in findings:
                    print(f"       line {lineno}: {label}", file=sys.stderr)
                print(
                    "       Replace hardcoded keys with env vars (e.g. {env:OPENAI_API_KEY}), "
                    "or re-run with --allow-secrets if this is a false positive.",
                    file=sys.stderr,
                )
                continue

            dst.parent.mkdir(parents=True, exist_ok=True)
            if app == "openusage" and rel.name == "settings.json":
                try:
                    parsed = json.loads(content)
                    if isinstance(parsed, dict):
                        for k in ("auto_detected_accounts", "integrations", "accounts"):
                            parsed.pop(k, None)
                        dst.write_text(json.dumps(parsed, indent=2) + "\n", encoding="utf-8")
                    else:
                        shutil.copy2(src.resolve(), dst)
                except json.JSONDecodeError:
                    shutil.copy2(src.resolve(), dst)
            else:
                shutil.copy2(src.resolve(), dst)
            imported += 1
            print(f"[ok]   Imported {src} -> {dst.relative_to(repo_root)}")

    if imported > 0:
        link_ns = argparse.Namespace(repo_root=str(repo_root), copy=False, quiet=False)
        cmd_link(link_ns)
        print("\nNext: review `git diff configs/`, then commit and push to sync across machines.")

    return 2 if blocked_by_secret else 0


def cmd_list(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    print("Tracked configs (configs/):")
    for app, spec in config_targets().items():
        rels = repo_config_files(repo_root, app)
        repo_app_dir = (repo_root / spec["repo_subdir"]).resolve()
        target_dir = spec["target_dir"]
        if not rels:
            print(f"  - {app}: (none tracked yet — run `./skills-ctl.sh import-config {app}`)")
            continue
        for rel in rels:
            src = repo_app_dir / rel
            dst = target_dir / rel
            if dst.is_symlink() and os.readlink(dst) == str(src):
                st = "linked"
            elif dst.exists():
                st = "local file differs (run ./install.sh to link)"
            else:
                st = "not linked"
            print(f"  - {app}/{rel} -> {dst} [{st}]")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OpenCode & OpenUsage config sync manager")
    parser.add_argument("--repo-root", required=True)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_link = sub.add_parser("link")
    p_link.add_argument("--copy", action="store_true")
    p_link.add_argument("--quiet", action="store_true")

    p_unlink = sub.add_parser("unlink")
    p_unlink.add_argument("--quiet", action="store_true")

    p_imp = sub.add_parser("import")
    p_imp.add_argument("app", choices=("opencode", "openusage", "all"))
    p_imp.add_argument("--allow-secrets", action="store_true")

    sub.add_parser("list")

    args = parser.parse_args()
    return {
        "link": cmd_link,
        "unlink": cmd_unlink,
        "import": cmd_import,
        "list": cmd_list,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Cross-platform external skill fetcher and manifest helper (macOS + Linux).

Reads skills.json, clones/updates upstream git repos into .external-skills/repos/,
materializes resolved skill directories into .external-skills/resolved/<skill-name>,
and runs CLI-based skill installers (such as `rex skill setup`) with graceful warnings
if the required CLI binary is missing.

Zero third-party dependencies — Python 3.9+ stdlib + git only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


def repo_slug(url: str) -> str:
    clean = re.sub(r"\.git$", "", url.rstrip("/"))
    parts = [p for p in re.split(r"[/:]", clean) if p]
    tail = "-".join(parts[-2:]) if len(parts) >= 2 else (parts[-1] if parts else "repo")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", tail)
    short_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
    return f"{safe}-{short_hash}"


def run_git(args: list[str], cwd: Path | None = None, timeout: int = 90) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        env=env,
    )


def get_head(repo_dir: Path) -> str:
    res = run_git(["rev-parse", "HEAD"], cwd=repo_dir, timeout=15)
    return res.stdout.strip() if res.returncode == 0 else ""


def sync_git_repo(url: str, ref: str, repos_dir: Path, offline_ok: bool = False) -> tuple[Path | None, bool, str | None]:
    """Clone or shallow-update a git repository. Returns (repo_dir, changed, error)."""
    target = repos_dir / repo_slug(url)
    if not (target / ".git").exists():
        if target.exists():
            shutil.rmtree(target)
        args = ["clone", "--depth", "1", "--single-branch"]
        if ref:
            args.extend(["--branch", ref])
        args.extend([url, str(target)])
        res = run_git(args)
        if res.returncode != 0 and ref:
            # Fallback to default branch if specified ref doesn't exist
            res = run_git(["clone", "--depth", "1", url, str(target)])
        if res.returncode != 0:
            err = (res.stderr or res.stdout).strip().splitlines()[-1:] or ["git clone failed"]
            return None, False, err[0]
        return target, True, None

    before = get_head(target)
    fetch_args = ["fetch", "--depth", "1", "origin"]
    if ref:
        fetch_args.append(ref)
    res = run_git(fetch_args, cwd=target)
    if res.returncode != 0 and ref:
        res = run_git(["fetch", "--depth", "1", "origin"], cwd=target)
    if res.returncode != 0:
        if offline_ok:
            return target, False, None
        err = (res.stderr or res.stdout).strip().splitlines()[-1:] or ["git fetch failed"]
        return target, False, err[0]

    reset_res = run_git(["reset", "--hard", "FETCH_HEAD"], cwd=target, timeout=30)
    if reset_res.returncode != 0:
        return target, False, (reset_res.stderr or "git reset failed").strip()

    after = get_head(target)
    return target, (before != after), None


def discover_skills(base_path: Path, entry_name: str, mode: str) -> list[tuple[str, Path]]:
    """Return list of (skill_name, skill_dir) found at base_path."""
    if not base_path.exists():
        return []

    if mode == "single":
        if (base_path / "SKILL.md").is_file():
            return [(entry_name, base_path)]
        return []

    # Collection mode: find every directory containing a SKILL.md under base_path
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for skill_md in sorted(base_path.rglob("SKILL.md")):
        if ".git" in skill_md.parts:
            continue
        skill_dir = skill_md.parent
        name = skill_dir.name if skill_dir != base_path else entry_name
        if name not in seen:
            seen.add(name)
            found.append((name, skill_dir))
    return found


def run_command_skill(entry: dict, quiet: bool = False) -> tuple[bool, str]:
    name = entry.get("name", "unknown")
    check_cmd = entry.get("check_cmd")
    install_cmd = entry.get("install_cmd", "")
    missing_msg = entry.get(
        "missing_message",
        f"Skill '{name}' was not installed because '{check_cmd}' is not installed on this machine.",
    )

    if check_cmd and shutil.which(check_cmd) is None:
        if not quiet:
            print(f"[warn] {missing_msg}", file=sys.stderr)
        return False, "missing_cli"

    if not install_cmd:
        return False, "no_command"

    try:
        res = subprocess.run(
            shlex.split(install_cmd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
    except FileNotFoundError:
        if not quiet:
            print(f"[warn] {missing_msg}", file=sys.stderr)
        return False, "missing_cli"
    except subprocess.SubprocessError as exc:
        if not quiet:
            print(f"[warn] Skill '{name}' setup failed ({exc}); skipping.", file=sys.stderr)
        return False, "error"

    if res.returncode != 0:
        detail = (res.stderr or res.stdout).strip().splitlines()[:1]
        detail_str = f" ({detail[0]})" if detail else ""
        if not quiet:
            print(f"[warn] Skill '{name}' command `{install_cmd}` exited {res.returncode}{detail_str}; skipping.", file=sys.stderr)
        return False, "error"

    if not quiet:
        print(f"[ok]   Ran `{install_cmd}` for skill '{name}'")
    return True, "ok"


def cmd_sync(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    manifest_path = repo_root / "skills.json"
    if not manifest_path.is_file():
        print(f"Manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = data.get("external_skills", [])

    cache_root = repo_root / ".external-skills"
    repos_dir = cache_root / "repos"
    resolved_dir = cache_root / "resolved"
    repos_dir.mkdir(parents=True, exist_ok=True)
    resolved_dir.mkdir(parents=True, exist_ok=True)

    # Deduplicate git fetches when multiple entries share the same repo + ref
    fetched_cache: dict[tuple[str, str], tuple[Path | None, bool, str | None]] = {}
    desired_links: dict[str, Path] = {}
    any_changed = False
    warnings = 0

    for entry in entries:
        etype = entry.get("type", "git")
        name = entry.get("name", "")
        if etype == "git":
            url = entry["repo"]
            ref = entry.get("ref", "main")
            subpath = entry.get("subpath", ".")
            mode = entry.get("mode", "single")

            key = (url, ref)
            if key not in fetched_cache:
                if args.skip_fetch:
                    existing = repos_dir / repo_slug(url)
                    fetched_cache[key] = (existing if (existing / ".git").exists() else None, False, None)
                else:
                    fetched_cache[key] = sync_git_repo(url, ref, repos_dir, offline_ok=args.offline_ok)

            repo_dir, changed, err = fetched_cache[key]
            if err:
                warnings += 1
                if not args.quiet:
                    print(f"[warn] Could not sync '{name}' from {url}: {err}", file=sys.stderr)
            if repo_dir is None:
                continue
            if changed:
                any_changed = True

            target_path = (repo_dir / subpath).resolve() if subpath not in ("", ".") else repo_dir
            skills = discover_skills(target_path, name, mode)
            if not skills:
                warnings += 1
                if not args.quiet:
                    print(f"[warn] No SKILL.md found for '{name}' at {subpath} in {url}", file=sys.stderr)
                continue

            for skill_name, skill_dir in skills:
                desired_links[skill_name] = skill_dir
            if not args.quiet:
                status_tag = "updated" if changed else "up-to-date"
                count_note = f" ({len(skills)} skills)" if mode == "collection" else ""
                print(f"[ok]   {name}: {status_tag}{count_note}")

        elif etype == "command":
            if not args.skip_commands:
                ok, _status = run_command_skill(entry, quiet=args.quiet)
                if not ok:
                    warnings += 1

    # Sync .external-skills/resolved/<skill-name> symlinks to match desired_links
    existing_names = {p.name for p in resolved_dir.iterdir()} if resolved_dir.exists() else set()
    for stale in existing_names - set(desired_links.keys()):
        stale_path = resolved_dir / stale
        if stale_path.is_symlink() or stale_path.is_file():
            stale_path.unlink()
        elif stale_path.is_dir():
            shutil.rmtree(stale_path)
        any_changed = True

    for skill_name, target_dir in sorted(desired_links.items()):
        link_path = resolved_dir / skill_name
        if link_path.is_symlink() and os.readlink(link_path) == str(target_dir):
            continue
        if link_path.is_symlink() or link_path.is_file():
            link_path.unlink()
        elif link_path.is_dir():
            shutil.rmtree(link_path)
        link_path.symlink_to(target_dir)
        any_changed = True

    # Prune unreferenced repos from .external-skills/repos/
    active_slugs = {
        repo_slug(e["repo"])
        for e in entries
        if e.get("type", "git") == "git" and e.get("repo")
    }
    for existing_repo in repos_dir.iterdir():
        if existing_repo.name not in active_slugs:
            shutil.rmtree(existing_repo, ignore_errors=True)
            any_changed = True

    if args.json:
        print(json.dumps({
            "changed": any_changed,
            "resolved_count": len(desired_links),
            "warnings": warnings,
        }))
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    manifest_path = repo_root / "skills.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {"version": 1, "external_skills": []}
    entries: list[dict] = data.setdefault("external_skills", [])

    if args.action == "list":
        custom_dir = repo_root / "skills"
        custom_skills = sorted(
            p.name for p in custom_dir.iterdir()
            if p.is_dir() and (p / "SKILL.md").is_file()
        ) if custom_dir.is_dir() else []

        print("Custom / Local skills (committed in skills/):")
        for s in custom_skills:
            print(f"  - {s}")
        print("\nExternal skills (pulled from upstream via skills.json):")
        for e in entries:
            if e.get("type", "git") == "git":
                sub = e.get("subpath", ".")
                mode = e.get("mode", "single")
                print(f"  - {e['name']}  [{mode}]  {e['repo']} (ref={e.get('ref', 'main')}, path={sub})")
            else:
                print(f"  - {e['name']}  [command]  `{e.get('install_cmd', '')}` (requires `{e.get('check_cmd', '')}`)")
        return 0

    if args.action == "add-git":
        entries = [e for e in entries if e.get("name") != args.name]
        entries.append({
            "name": args.name,
            "type": "git",
            "repo": args.repo,
            "ref": args.ref,
            "subpath": args.subpath,
            "mode": "collection" if args.collection else "single",
        })
        data["external_skills"] = entries
        manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Added external git skill '{args.name}' -> {args.repo} ({args.subpath})")
        return 0

    if args.action == "add-cmd":
        entries = [e for e in entries if e.get("name") != args.name]
        entries.append({
            "name": args.name,
            "type": "command",
            "check_cmd": args.check_cmd,
            "install_cmd": args.install_cmd,
            "missing_message": f"Skill '{args.name}' was not installed because the '{args.check_cmd}' CLI is not installed on this machine.",
        })
        data["external_skills"] = entries
        manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Added command skill '{args.name}' -> `{args.install_cmd}`")
        return 0

    if args.action == "remove":
        before = len(entries)
        entries = [e for e in entries if e.get("name") != args.name]
        if len(entries) == before:
            print(f"Skill '{args.name}' not found in skills.json.", file=sys.stderr)
            return 1
        data["external_skills"] = entries
        manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Removed '{args.name}' from skills.json.")
        return 0

    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="External skills sync & manifest helper")
    parser.add_argument("--repo-root", required=True)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sync = sub.add_parser("sync")
    p_sync.add_argument("--skip-fetch", action="store_true")
    p_sync.add_argument("--skip-commands", action="store_true")
    p_sync.add_argument("--offline-ok", action="store_true")
    p_sync.add_argument("--quiet", action="store_true")
    p_sync.add_argument("--json", action="store_true")

    p_man = sub.add_parser("manifest")
    p_man.add_argument("action", choices=("list", "add-git", "add-cmd", "remove"))
    p_man.add_argument("--name", default="")
    p_man.add_argument("--repo", default="")
    p_man.add_argument("--ref", default="main")
    p_man.add_argument("--subpath", default=".")
    p_man.add_argument("--collection", action="store_true")
    p_man.add_argument("--check-cmd", default="")
    p_man.add_argument("--install-cmd", default="")

    args = parser.parse_args()
    if args.cmd == "sync":
        return cmd_sync(args)
    return cmd_manifest(args)


if __name__ == "__main__":
    raise SystemExit(main())

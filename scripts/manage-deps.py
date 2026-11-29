#!/usr/bin/env python3
"""Cross-platform dependency manager for Global Skills Hub (macOS + Linux).

Reads `dependencies` from skills.json and tracks local state in
${XDG_STATE_HOME:-~/.local/state}/skills-hub/deps-state.json.

Modes:
  ensure       Check each dependency before installing; install only missing ones
               and remove any hub-installed dependencies dropped from skills.json.
  sync-delta   Ultra-low-power delta check for 5-hour sync: ONLY processes newly
               added or removed dependencies in skills.json without reverifying
               already-tracked dependencies.
  upgrade-all  Weekly full upgrade of all currently installed tracked dependencies.
  list         Show tracked dependencies, installation status, and hub tracking.
  add          Add/update a dependency entry in skills.json.
  remove       Remove a dependency entry from skills.json.

Zero third-party dependencies — Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{Path.home()}/.local/bin:{Path.home()}/.opencode/bin:{os.environ.get('PATH', '')}"


def state_file_path() -> Path:
    xdg_state = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg_state) if xdg_state else (Path.home() / ".local" / "state")
    return base / "skills-hub" / "deps-state.json"


def load_manifest(repo_root: Path) -> dict:
    p = repo_root / "skills.json"
    if not p.is_file():
        return {"version": 1, "dependencies": [], "external_skills": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_manifest(repo_root: Path, data: dict) -> None:
    (repo_root / "skills.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_state() -> dict:
    sf = state_file_path()
    if not sf.is_file():
        return {"managed": {}}
    try:
        return json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"managed": {}}


def save_state(state: dict) -> None:
    sf = state_file_path()
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def current_os() -> str:
    sys_name = platform.system().lower()
    if sys_name == "darwin":
        return "macos"
    return "linux"


def pick_command(cmd_map: dict, preferred_method: str | None = None) -> tuple[str | None, str | None]:
    """Select the best available command for this OS & installed package managers."""
    if not isinstance(cmd_map, dict):
        return None, None

    has_brew = shutil.which("brew") is not None
    has_pacman = shutil.which("pacman") is not None
    has_npm = shutil.which("npm") is not None
    os_key = current_os()

    order: list[str] = []
    if preferred_method and preferred_method in cmd_map:
        order.append(preferred_method)
    if os_key == "macos" and has_brew and "brew" in cmd_map:
        order.append("brew")
    if os_key == "linux" and has_pacman and "pacman" in cmd_map:
        order.append("pacman")
    if has_npm and "npm" in cmd_map:
        order.append("npm")
    if os_key in cmd_map:
        order.append(os_key)
    if has_brew and "brew" in cmd_map:
        order.append("brew")
    if "common" in cmd_map:
        order.append("common")

    seen: set[str] = set()
    for method in order:
        if method in seen:
            continue
        seen.add(method)
        if method == "brew" and not has_brew:
            continue
        if method == "pacman" and not has_pacman:
            continue
        if method == "npm" and not has_npm:
            continue
        cmd = cmd_map.get(method)
        if cmd:
            return method, cmd
    return None, None


def run_shell(cmd: str, timeout: int = 300) -> tuple[bool, str]:
    try:
        res = subprocess.run(
            ["/bin/bash", "-lc", cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        if res.returncode == 0:
            return True, ""
        tail = (res.stderr or res.stdout).strip().splitlines()[-1:] or [f"exit {res.returncode}"]
        return False, tail[0]
    except subprocess.SubprocessError as exc:
        return False, str(exc)


def is_dep_present(dep: dict) -> tuple[bool, str]:
    """Check whether a dependency is installed via `check_glob` (fonts/assets) or `check_cmd` (CLI)."""
    globs = dep.get("check_glob")
    if globs:
        if isinstance(globs, str):
            globs = [globs]
        for pat in globs:
            if glob.glob(os.path.expanduser(pat)):
                return True, "font"
        return False, "font"
    check_cmd = dep.get("check_cmd", dep["name"])
    return shutil.which(check_cmd) is not None, check_cmd


def install_one(dep: dict, state: dict, quiet: bool = False) -> tuple[str, bool]:
    """Check before installing a single dependency. Returns (status, warning_occurred)."""
    name = dep["name"]
    present, check_label = is_dep_present(dep)
    managed = state.setdefault("managed", {})

    if present:
        prev = managed.get(name, {})
        managed[name] = {
            "installed_by_hub": bool(prev.get("installed_by_hub", False)),
            "method": prev.get("method", "existing"),
            "check_cmd": check_label,
            "uninstall": dep.get("uninstall", {}),
        }
        if not quiet:
            print(f"[ok]   dep '{name}' ({check_label}): already installed")
        return "already_installed", False

    method, cmd = pick_command(dep.get("install", {}))
    if not cmd:
        if not quiet:
            print(f"[warn] dep '{name}' ({check_label}) is missing and no compatible installer is available on this machine; skipping.", file=sys.stderr)
        managed[name] = {
            "installed_by_hub": False,
            "method": "missing",
            "check_cmd": check_label,
            "uninstall": dep.get("uninstall", {}),
        }
        return "no_installer", True

    if not quiet:
        print(f"[inst] Installing dep '{name}' via {method}: {cmd}")
    ok, err = run_shell(cmd)
    if not ok:
        if not quiet:
            print(f"[warn] Failed to install dep '{name}' ({err}); continuing.", file=sys.stderr)
        return "install_failed", True

    managed[name] = {
        "installed_by_hub": True,
        "method": method,
        "check_cmd": check_label,
        "uninstall": dep.get("uninstall", {}),
    }
    if not quiet:
        print(f"[ok]   Installed dep '{name}' via {method}")
    return "installed", False


def remove_one(name: str, state: dict, quiet: bool = False) -> tuple[str, bool]:
    """Remove a dependency no longer listed in skills.json (uninstalls only if hub-installed)."""
    managed = state.setdefault("managed", {})
    record = managed.get(name)
    if not record:
        return "not_tracked", False

    if record.get("installed_by_hub"):
        method, cmd = pick_command(record.get("uninstall", {}), preferred_method=record.get("method"))
        if cmd:
            if not quiet:
                print(f"[rm]   Removing unused hub-installed dep '{name}' via {method}: {cmd}")
            ok, err = run_shell(cmd)
            if not ok and not quiet:
                print(f"[warn] Could not uninstall '{name}' ({err}); removing from hub state anyway.", file=sys.stderr)
            managed.pop(name, None)
            return ("uninstalled" if ok else "uninstall_failed"), (not ok)

    managed.pop(name, None)
    if not quiet:
        print(f"[ok]   Stopped tracking removed dep '{name}' (kept on system since it was pre-installed).")
    return "untracked", False


def cmd_ensure(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    manifest = load_manifest(repo_root)
    deps = manifest.get("dependencies", [])
    state = load_state()
    desired_names = {d["name"] for d in deps}

    warnings = 0
    for dep in deps:
        _st, warn = install_one(dep, state, quiet=args.quiet)
        if warn:
            warnings += 1

    # Clean up any previously tracked dependencies removed from skills.json
    removed_names = sorted(set(state.get("managed", {}).keys()) - desired_names)
    for rname in removed_names:
        _st, warn = remove_one(rname, state, quiet=args.quiet)
        if warn:
            warnings += 1

    save_state(state)
    if args.json:
        print(json.dumps({"checked": len(deps), "removed": removed_names, "warnings": warnings}))
    return 0


def cmd_sync_delta(args: argparse.Namespace) -> int:
    """Low-power 5-hour delta check: ONLY handle newly added or removed deps."""
    repo_root = Path(args.repo_root).resolve()
    manifest = load_manifest(repo_root)
    deps = manifest.get("dependencies", [])
    by_name = {d["name"]: d for d in deps}

    state = load_state()
    managed = state.setdefault("managed", {})
    desired_names = set(by_name.keys())
    tracked_names = set(managed.keys())

    added_names = sorted(desired_names - tracked_names)
    removed_names = sorted(tracked_names - desired_names)

    warnings = 0
    for name in added_names:
        _st, warn = install_one(by_name[name], state, quiet=args.quiet)
        if warn:
            warnings += 1

    for name in removed_names:
        _st, warn = remove_one(name, state, quiet=args.quiet)
        if warn:
            warnings += 1

    if added_names or removed_names:
        save_state(state)

    if args.json:
        print(json.dumps({
            "added": added_names,
            "removed": removed_names,
            "changed": bool(added_names or removed_names),
            "warnings": warnings,
        }))
    return 0


def is_brew_installed(upgrade_cmd: str) -> bool:
    """Return True if any formula/cask referenced in a brew upgrade command is installed via brew."""
    if shutil.which("brew") is None:
        return False
    is_cask = "--cask" in upgrade_cmd
    tokens = [
        t for t in upgrade_cmd.replace("||", " ").split()
        if not t.startswith("-") and t not in ("brew", "upgrade")
    ]
    for pkg in tokens:
        short = pkg.split("/")[-1]
        check = ["brew", "list", "--cask", "--versions", short] if is_cask else ["brew", "list", "--versions", short]
        res = subprocess.run(check, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        if res.returncode == 0:
            return True
    return False


def cmd_upgrade_all(args: argparse.Namespace) -> int:
    """Weekly full upgrade of all installed dependencies."""
    repo_root = Path(args.repo_root).resolve()
    manifest = load_manifest(repo_root)
    deps = manifest.get("dependencies", [])
    state = load_state()
    managed = state.setdefault("managed", {})

    upgraded: list[str] = []
    skipped: list[str] = []
    warnings = 0

    # Refresh Homebrew index once if brew is available and any dep uses brew
    if shutil.which("brew") is not None and any("brew" in d.get("upgrade", {}) for d in deps):
        run_shell("brew update --quiet || true", timeout=120)

    for dep in deps:
        name = dep["name"]
        present, check_label = is_dep_present(dep)
        if not present:
            skipped.append(name)
            if not args.quiet:
                print(f"[skip] dep '{name}' ({check_label}) not installed; skipping upgrade.")
            continue

        upgrade_map = dict(dep.get("upgrade", {}))
        # Avoid calling `brew upgrade` for tools originally installed via curl/manual installer
        if "brew" in upgrade_map and len(upgrade_map) > 1 and not is_brew_installed(upgrade_map["brew"]):
            upgrade_map.pop("brew", None)

        prev_method = managed.get(name, {}).get("method")
        if prev_method in ("existing", "missing"):
            prev_method = None
        method, cmd = pick_command(upgrade_map, preferred_method=prev_method)
        if not cmd:
            skipped.append(name)
            continue

        if not args.quiet:
            print(f"[up]   Upgrading dep '{name}' via {method}: {cmd}")
        ok, err = run_shell(cmd)
        if ok:
            upgraded.append(name)
        else:
            warnings += 1
            if not args.quiet:
                print(f"[warn] Upgrade failed for '{name}' ({err}); continuing.", file=sys.stderr)

    if args.json:
        print(json.dumps({"upgraded": upgraded, "skipped": skipped, "warnings": warnings}))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    manifest = load_manifest(repo_root)
    deps = manifest.get("dependencies", [])
    state = load_state().get("managed", {})

    print("Tracked dependencies (skills.json -> dependencies):")
    for d in deps:
        name = d["name"]
        present, check_label = is_dep_present(d)
        rec = state.get(name, {})
        origin = "hub-installed" if rec.get("installed_by_hub") else ("tracked" if name in state else "untracked")
        status = f"installed ({origin})" if present else "missing"
        req = ", ".join(d.get("required_by", []))
        print(f"  - {name} (`{check_label}`): {status}" + (f"  [for: {req}]" if req else ""))
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    manifest = load_manifest(repo_root)
    deps: list[dict] = manifest.setdefault("dependencies", [])
    deps = [d for d in deps if d.get("name") != args.name]

    install_map: dict[str, str] = {}
    upgrade_map: dict[str, str] = {}
    uninstall_map: dict[str, str] = {}
    if args.brew:
        install_map["brew"] = f"brew install {args.brew}"
        upgrade_map["brew"] = f"brew upgrade {args.brew}"
        uninstall_map["brew"] = f"brew uninstall {args.brew}"
    if args.pacman:
        install_map["pacman"] = f"sudo pacman -S --needed --noconfirm {args.pacman}"
        upgrade_map["pacman"] = f"sudo pacman -S --needed --noconfirm {args.pacman}"
        uninstall_map["pacman"] = f"sudo pacman -R --noconfirm {args.pacman}"
    if args.npm:
        install_map["npm"] = f"npm install -g {args.npm}"
        upgrade_map["npm"] = f"npm install -g {args.npm}@latest"
        uninstall_map["npm"] = f"npm uninstall -g {args.npm}"
    if args.install_cmd:
        install_map["common"] = args.install_cmd
    if args.upgrade_cmd:
        upgrade_map["common"] = args.upgrade_cmd
    if args.uninstall_cmd:
        uninstall_map["common"] = args.uninstall_cmd

    deps.append({
        "name": args.name,
        "check_cmd": args.check_cmd or args.name,
        "description": args.description or f"Dependency {args.name}",
        "required_by": [s.strip() for s in args.required_by.split(",") if s.strip()] if args.required_by else [],
        "install": install_map,
        "upgrade": upgrade_map,
        "uninstall": uninstall_map,
    })
    manifest["dependencies"] = deps
    save_manifest(repo_root, manifest)
    print(f"Added dependency '{args.name}' to skills.json.")
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    manifest = load_manifest(repo_root)
    deps: list[dict] = manifest.get("dependencies", [])
    new_deps = [d for d in deps if d.get("name") != args.name]
    if len(new_deps) == len(deps):
        print(f"Dependency '{args.name}' not found in skills.json.", file=sys.stderr)
        return 1
    manifest["dependencies"] = new_deps
    save_manifest(repo_root, manifest)
    print(f"Removed dependency '{args.name}' from skills.json.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Global Skills Hub dependency manager")
    parser.add_argument("--repo-root", required=True)
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("ensure", "sync-delta", "upgrade-all"):
        p = sub.add_parser(name)
        p.add_argument("--quiet", action="store_true")
        p.add_argument("--json", action="store_true")

    sub.add_parser("list")

    p_add = sub.add_parser("add")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--check-cmd", default="")
    p_add.add_argument("--description", default="")
    p_add.add_argument("--required-by", default="")
    p_add.add_argument("--brew", default="")
    p_add.add_argument("--pacman", default="")
    p_add.add_argument("--npm", default="")
    p_add.add_argument("--install-cmd", default="")
    p_add.add_argument("--upgrade-cmd", default="")
    p_add.add_argument("--uninstall-cmd", default="")

    p_rm = sub.add_parser("remove")
    p_rm.add_argument("--name", required=True)

    args = parser.parse_args()
    return {
        "ensure": cmd_ensure,
        "sync-delta": cmd_sync_delta,
        "upgrade-all": cmd_upgrade_all,
        "list": cmd_list,
        "add": cmd_add,
        "remove": cmd_remove,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())

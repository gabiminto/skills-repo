#!/usr/bin/env python3
"""Cross-platform bundled font installer for Global Skills Hub (macOS + Linux).

Links or copies all font files (.otf, .ttf, .woff2) bundled under `fonts/`
into the user's OS font directory:
  - macOS: ~/Library/Fonts/skills-hub/
  - Linux: ~/.local/share/fonts/skills-hub/ (+ fc-cache -f if available)

Zero third-party dependencies — Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
from pathlib import Path

FONT_EXTS = {".otf", ".ttf"}


def target_fonts_dir() -> Path:
    if platform.system().lower() == "darwin":
        return Path.home() / "Library" / "Fonts" / "skills-hub"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")
    return base / "fonts" / "skills-hub"


def collect_repo_fonts(repo_root: Path) -> list[Path]:
    fonts_root = repo_root / "fonts"
    if not fonts_root.is_dir():
        return []
    found: list[Path] = []
    for p in sorted(fonts_root.rglob("*")):
        if p.is_file() and p.suffix.lower() in FONT_EXTS:
            found.append(p)
    return found


def refresh_linux_font_cache(quiet: bool) -> None:
    if platform.system().lower() == "darwin":
        return
    if shutil.which("fc-cache"):
        subprocess.run(
            ["fc-cache", "-f", str(target_fonts_dir().parent)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if not quiet:
            print("[ok]   Refreshed fontconfig cache (fc-cache)")


def cmd_install(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    dst_dir = target_fonts_dir()
    fonts = collect_repo_fonts(repo_root)

    if not fonts:
        if not args.quiet:
            print("[ok]   No bundled fonts found in fonts/; nothing to install.")
        return 0

    dst_dir.mkdir(parents=True, exist_ok=True)
    desired_names: set[str] = set()
    installed = 0

    for src in fonts:
        dst = dst_dir / src.name
        desired_names.add(src.name)
        if args.copy:
            if not dst.exists() or dst.is_symlink() or dst.stat().st_size != src.stat().st_size:
                if dst.exists() or dst.is_symlink():
                    dst.unlink()
                shutil.copy2(src, dst)
                installed += 1
        else:
            if dst.is_symlink() and os.readlink(dst) == str(src):
                continue
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            dst.symlink_to(src)
            installed += 1

    # Prune stale font files in skills-hub/ no longer present in repo fonts/
    pruned = 0
    for entry in dst_dir.iterdir():
        if entry.name not in desired_names and entry.suffix.lower() in FONT_EXTS:
            entry.unlink()
            pruned += 1

    if installed or pruned:
        refresh_linux_font_cache(args.quiet)

    if not args.quiet:
        mode = "copied" if args.copy else "linked"
        print(f"[ok]   Synced {len(fonts)} bundled font files ({mode}, {installed} updated, {pruned} pruned) -> {dst_dir}")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    dst_dir = target_fonts_dir()
    if dst_dir.is_dir():
        shutil.rmtree(dst_dir)
        refresh_linux_font_cache(args.quiet)
        if not args.quiet:
            print(f"[ok]   Removed hub-managed fonts directory {dst_dir}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    dst_dir = target_fonts_dir()
    fonts = collect_repo_fonts(repo_root)
    by_family: dict[str, list[Path]] = {}
    for f in fonts:
        fam = f.relative_to(repo_root / "fonts").parts[0]
        by_family.setdefault(fam, []).append(f)

    print(f"Bundled fonts in fonts/ ({len(fonts)} files across {len(by_family)} families):")
    for fam, files in sorted(by_family.items()):
        present = sum(1 for f in files if (dst_dir / f.name).exists())
        status = f"installed ({present}/{len(files)})" if present else "not linked yet"
        print(f"  - {fam}: {len(files)} file(s) [{status}]")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Global Skills Hub bundled font sync")
    parser.add_argument("--repo-root", required=True)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_inst = sub.add_parser("install")
    p_inst.add_argument("--copy", action="store_true")
    p_inst.add_argument("--quiet", action="store_true")

    p_un = sub.add_parser("uninstall")
    p_un.add_argument("--quiet", action="store_true")

    sub.add_parser("list")

    args = parser.parse_args()
    return {
        "install": cmd_install,
        "uninstall": cmd_uninstall,
        "list": cmd_list,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())

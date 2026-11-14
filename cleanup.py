from __future__ import annotations

import os
import re
from pathlib import Path
from typing import NamedTuple

from .bundle import UNLOCK_SUFFIX
from .installer import BUNDLE_DIR, BUNDLE_SUFFIXES, PARTIAL_SUFFIX, SEED_STEM, resolve_child, logger

# Exactly the installer's per-seed names, case included: a similarly named file is never touched.
SEED_FILE = re.compile(re.escape(SEED_STEM) + r"(?P<hash>[0-9A-F]{8})"
                       + "(?:" + "|".join(re.escape(s) for s in (*BUNDLE_SUFFIXES, UNLOCK_SUFFIX)) + ")"
                       + f"(?:{re.escape(PARTIAL_SUFFIX)})?")

SAVE_ROOT_KEY = "customuserfilesdirectoryingamedir"
DEFAULT_SAVE_DIR = "SAVE"


class Seed(NamedTuple):
    hash: str
    files: list[Path]
    saves: list[Path]

    @property
    def size(self) -> int:
        return sum(_size(path) for path in self.files)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def megabytes(size: int) -> str:
    return f"{size / (1024 * 1024):.1f} MB"


def seed_files(game_dir: Path) -> dict[str, list[Path]]:
    folder = resolve_child(game_dir, BUNDLE_DIR)
    if folder is None or not folder.is_dir():
        return {}
    found: dict[str, list[Path]] = {}
    for child in sorted(folder.iterdir()):
        match = SEED_FILE.fullmatch(child.name)
        if match and child.is_file():
            found.setdefault(match["hash"], []).append(child)
    return found


def _widescreenfix_roots(game_dir: Path) -> list[Path]:
    roots = []
    for where in (game_dir, resolve_child(game_dir, "scripts")):
        if where is None or not where.is_dir():
            continue
        for ini in sorted(where.iterdir()):
            name = ini.name.lower()
            if not (name.endswith(".ini") and "widescreenfix" in name
                    and ini.is_file()):
                continue
            try:
                text = ini.read_text(encoding="utf-8", errors="replace")
            except OSError as error:
                logger.warning("Could not read %s: %s", ini, error)
                continue
            for line in text.splitlines():
                key, sep, value = line.partition("=")
                if not sep or key.strip().lower() != SAVE_ROOT_KEY:
                    continue
                value = value.split(";", 1)[0].strip().strip('"')
                if value and value != "0":
                    roots.append(game_dir / value)
    return roots


# The engine saves under LOCALAPPDATA unless WidescreenFix moved it, and which applied to a save is unknowable.
def save_roots(game_dir: Path) -> list[Path]:
    roots = [*_widescreenfix_roots(game_dir), game_dir / DEFAULT_SAVE_DIR]
    if local := os.environ.get("LOCALAPPDATA"):
        roots.append(Path(local))
    unique: list[Path] = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return unique


def survey(game_dir: Path) -> list[Seed]:
    folders: list[Path] = []
    for root in save_roots(game_dir):
        try:
            folders += [child for child in root.iterdir() if child.is_dir()]
        except OSError:
            continue  # absent, or not readable: nothing there to protect
    seeds = []
    for seed_hash, files in sorted(seed_files(game_dir).items()):
        needle = seed_hash.lower()
        saves = [f for f in folders if needle in f.name.lower()]
        seeds.append(Seed(seed_hash, files, saves))
    return seeds


def remove(seeds: list[Seed]) -> tuple[list[Path], list[str]]:
    removed, failed = [], []
    for seed in seeds:
        for path in seed.files:
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            except OSError as error:
                logger.warning("Could not remove %s: %s", path, error)
                failed.append(f"{path.name}: {error}")
                continue
            removed.append(path)
            logger.info("Removed %s (seed %s).", path, seed.hash)
    return removed, failed


def describe(seeds: list[Seed]) -> str:
    doomed = [s for s in seeds if not s.saves]
    kept = [s for s in seeds if s.saves]
    lines = ["These seeds have no save folder, so their files can be removed:"]
    lines += [f"    {s.hash}  {len(s.files)} file(s), {megabytes(s.size)}"
              for s in doomed]
    if kept:
        lines += ["", "Kept, because a save folder names them:"]
        lines += [f"    {s.hash}  ({s.saves[0].name})" for s in kept]
    total = sum(s.size for s in doomed)
    count = sum(len(s.files) for s in doomed)
    lines += ["", "Applying a seed's patch again rebuilds its files.", "",
              f"Delete {count} file(s), {megabytes(total)}?"]
    return "\n".join(lines)

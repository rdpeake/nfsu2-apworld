#!/usr/bin/env python3
"""Build the offline randomiser as a standalone tool, with no Archipelago.

    python3 tools/build_offline.py            # build/nfsu2-offline.pyz
    python3 tools/build_offline.py --stage D  # the same tree, unzipped, in D
    python3 tools/build_offline.py --exe      # dist/nfsu2-offline.exe (PyInstaller)

`nfsu2-offline.pyz` is a stdlib zipapp: any Python 3.10 or later runs it.
Without arguments it opens the window (`offline_ui.py`); with them it is the
command line, `python nfsu2-offline.pyz apply --game "C:\\Games\\NFSU2"`, with
the same commands as `offline.py`. `README-OFFLINE.txt`, the player's
instructions, is written beside it. It holds only what the offline path needs,
under the neutral package name `nfsu2_offline` with a stub `__init__.py`:

- `offline.py`, `offline_ui.py` and what they import - `bundle.py`,
  `installer.py` (its file helpers), `gamedata.py`, `ids.py` and the
  AP-free planner `career/`;
- the `data/*.json` those modules load, which is `build_apworld.INCLUDE_DATA`
  less `mod_manifest.json` (the Archipelago mod's download pin, read by the
  installer's Archipelago path only).
- the repository's `LICENSE`, at the archive root.

The world's own `__init__.py`, which imports Archipelago, is never packaged, so
it cannot run. Every module's imports are checked here (`ast`): each must be
the standard library or this package, or the build is refused.

`--exe` is what `.github/workflows/offline-exe.yml` and
`tools/build_offline_exe.bat` both run, so the two cannot drift: it stages the
tree in `build/offline-src` and freezes its entry script with PyInstaller
(`--onefile --windowed`: no console on a double-click; `offline_ui` attaches
to a terminal's console when given arguments), which must already be
installed, and writes `README-OFFLINE.txt` beside the exe. It is UNTESTED here - this
environment cannot run a Windows executable.

Archive entries carry a fixed timestamp, so the same sources build the same
bytes.
"""

from __future__ import annotations

import argparse
import ast
import io
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_apworld  # noqa: E402  (the apworld packager's data list)

PACKAGE = "nfsu2_offline"
OUT = ROOT / "build" / "nfsu2-offline.pyz"
STAGE = ROOT / "build" / "offline-src"
DIST = ROOT / "dist"
ENTRY = "nfsu2_offline_main.py"
STAMP = (2026, 1, 1, 0, 0, 0)

MODULES = ["offline.py", "offline_ui.py", "bundle.py", "installer.py",
           "gamedata.py", "ids.py",
           *sorted(f"career/{p.name}" for p in (ROOT / "career").glob("*.py"))]
DATA = [f for f in build_apworld.INCLUDE_DATA if f != "mod_manifest.json"]

INIT = '''"""The NFSU2 offline randomiser, packaged without Archipelago.

Built by the apworld's `tools/build_offline.py`; see `offline.py`.
"""
'''
MAIN = f'''import sys

if sys.version_info < (3, 10):
    sys.exit("The NFSU2 offline randomiser needs Python 3.10 or later; this is "
             + sys.version.split()[0] + ".")

from {PACKAGE}.offline_ui import main

raise SystemExit(main())
'''

README = """NFSU2 Offline Randomizer
========================

Randomises the career of your own copy of Need for Speed Underground 2, with
the same planner as the Archipelago world. No server, no client mod: apply a
seed, start the game, start a NEW career profile.

THE WINDOW
  nfsu2-offline.exe   double-click it (Windows; nothing else to install).
  nfsu2-offline.pyz   double-click it, or run `py nfsu2-offline.pyz`
                      (needs Python 3.10 or later from python.org).

  Both are assets of the nfsu2-apworld release on GitHub. The exe is built
  there by the "Offline randomiser exe" workflow (PyInstaller).

  1. Browse... to your game folder (the one holding SPEED2.EXE).
  2. Keep the random seed or type one; choose the options.
  3. Apply. The status pane says what was written, or why nothing was.
  4. Open spoiler shows what the seed did. Restore original puts the game's
     own file back.

  The folder and options are remembered in
  %APPDATA%\\nfsu2-offline\\settings.json.

THE COMMAND LINE (same commands for the .pyz and the .exe)
  py nfsu2-offline.pyz --help
  py nfsu2-offline.pyz options
  py nfsu2-offline.pyz apply --game "C:\\Games\\NFSU2" --seed 12345 --option race_order=full
  py nfsu2-offline.pyz restore --game "C:\\Games\\NFSU2"

  nfsu2-offline.exe apply --game "C:\\Games\\NFSU2"
  The exe is a windowed program: it prints into the terminal it was started
  from, but cmd does not wait for it, so the prompt can come back before the
  output. `start /wait nfsu2-offline.exe ...` waits and sets the exit code.
  A leading --cli is accepted and ignored (`--cli` alone prints the usage).

WHAT IT WRITES (in the game's GLOBAL folder)
  GlobalB.lzc                       the randomised career (GLOBALB.BUN when
                                    there is no GlobalB.lzc)
  GlobalB.lzc.orig                  your original, copied once, never
                                    overwritten
  GlobalB.lzc.offline-spoiler.txt   the spoiler log
  GlobalB.lzc.offline.json          which seed is applied

NOTES
  - Restart the game after applying or restoring, and start a new career
    profile for each seed.
  - HD texture packs are fine (install them BEFORE randomising). A mod that
    changes the career tables is refused, naming the table.
  - If the Archipelago mod (scripts\\nfsu2_ap.asi) is installed, choose
    "Play unmodified" in its login window, or remove it.

Full guide: https://github.com/rdpeake/nfsu2-apworld/blob/main/docs/offline_en.md
"""


def check_imports(name: str, source: str) -> list[str]:
    """Absolute imports in `source` that are neither stdlib nor this package."""
    bad = []
    for node in ast.walk(ast.parse(source, name)):
        if isinstance(node, ast.Import):
            roots = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            roots = [(node.module or "").split(".")[0]]
        else:
            continue
        bad += [r for r in roots if r not in sys.stdlib_module_names and r != "__future__"]
    return [f"{name}: imports {r}" for r in bad]


def files() -> dict[str, bytes]:
    """Archive path -> bytes, for everything the offline tool carries."""
    out = {"LICENSE": (ROOT / "LICENSE").read_bytes(),
           f"{PACKAGE}/__init__.py": INIT.encode(),
           f"{PACKAGE}/career/__init__.py": (ROOT / "career" / "__init__.py").read_bytes()}
    problems = []
    for rel in MODULES:
        data = (ROOT / rel).read_bytes()
        problems += check_imports(rel, data.decode("utf-8"))
        out[f"{PACKAGE}/{rel}"] = data
    for name in DATA:
        out[f"{PACKAGE}/data/{name}"] = (ROOT / "data" / name).read_bytes()
    if problems:
        raise SystemExit("REFUSED: the offline tool would import outside the "
                         "standard library:\n  " + "\n  ".join(problems))
    return out


def build_pyz(path: Path) -> None:
    payload = {"__main__.py": MAIN.encode(), **files()}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(payload):
                info = zipfile.ZipInfo(name, STAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, payload[name])
    print(f"{path}  ({path.stat().st_size / 1024:.0f} KB, {len(payload)} files)")
    print(write_readme(path.parent))


def write_readme(folder: Path) -> Path:
    """README-OFFLINE.txt, the player's instructions, into `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    readme = folder / "README-OFFLINE.txt"
    readme.write_bytes(README.replace("\n", "\r\n").encode("utf-8"))
    return readme


def stage(folder: Path) -> Path:
    """The package unzipped in `folder`, beside the entry script; the entry."""
    if folder.exists():
        shutil.rmtree(folder)
    for name, data in files().items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    entry = folder / ENTRY
    entry.write_text(MAIN, encoding="utf-8")
    return entry


def build_exe() -> None:
    try:
        import PyInstaller.__main__ as pyinstaller
    except ImportError:
        raise SystemExit("--exe needs PyInstaller: pip install pyinstaller "
                         "(tools/build_offline_exe.bat does this in a venv).")
    entry = stage(STAGE)
    work = ROOT / "build" / "pyinstaller"
    pyinstaller.run([
        "--onefile", "--noconfirm", "--clean", "--windowed",
        "--name", "nfsu2-offline",
        "--distpath", str(DIST), "--workpath", str(work), "--specpath", str(work),
        "--paths", str(STAGE),
        "--hidden-import", f"{PACKAGE}.offline",
        "--hidden-import", f"{PACKAGE}.offline_ui",
        "--hidden-import", "tkinter",
        "--add-data", f"{STAGE / PACKAGE / 'data'}{os.pathsep}{PACKAGE}/data",
        str(entry)])
    exe = DIST / ("nfsu2-offline.exe" if os.name == "nt" else "nfsu2-offline")
    print(f"{exe}  (UNTESTED by the build: run it with --help, then options)")
    print(write_readme(DIST))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_offline",
        description="Build the standalone NFSU2 offline randomiser "
                    "(no Archipelago): a Python 3.10+ zipapp by default.")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--out", type=Path, default=OUT,
                      help=f"where to write the .pyz (default {OUT.relative_to(ROOT)})")
    what.add_argument("--stage", type=Path, metavar="DIR",
                      help="write the unzipped tree and entry script to DIR")
    what.add_argument("--exe", action="store_true",
                      help="freeze it with PyInstaller into dist/ (PyInstaller "
                           "must be installed)")
    args = parser.parse_args(argv)
    if args.exe:
        build_exe()
    elif args.stage:
        print(stage(args.stage))
    else:
        build_pyz(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

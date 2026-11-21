#!/usr/bin/env python3
# An .apworld is a zip whose one top-level folder is named after the zip.
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACKAGE = "nfsu2"
OUT = ROOT / "build" / f"{PACKAGE}.apworld"

# Archipelago refuses a zipped apworld whose manifest lacks the container format fields.
CONTAINER_VERSION = 7
COMPATIBLE_VERSION = 7

INCLUDE_FILES = [
    "__init__.py", "options.py", "items.py", "locations.py", "regions.py",
    "rules.py", "output.py", "gamedata.py", "ids.py",
    "components.py", "installer.py", "cleanup.py", "bundle.py", "descriptions.py",
    # the offline randomiser (Launcher entry "NFSU2 Offline Randomizer")
    "offline.py", "offline_ui.py",
    # the career planner, which imports nothing from Archipelago
    "career/__init__.py", "career/model.py", "career/planner.py", "career/writes.py",
    "archipelago.json", "LICENSE",
]
# pkgutil in a zipped apworld sees only what is packaged.
INCLUDE_DATA = ["career_events.json", "career_stages.json", "ids.json",
                "mod_manifest.json", "regions.json", "part_unlocks.json",
                "perf_groups.json", "money_pickups.json", "items.json",
                "sponsors.json", "career_shops.json", "showcase_offers.json",
                "showcases.json", "visual_rating_bands.json",
                # read by the PopTracker pack's sync, not by generation
                "neighbourhoods.json"]


def main() -> int:
    missing = [f for f in INCLUDE_FILES if not (ROOT / f).exists()]
    missing += [f"{src.relative_to(ROOT).as_posix()} (not in INCLUDE_FILES)"
                for src in ROOT.glob("career/*.py")
                if src.relative_to(ROOT).as_posix() not in INCLUDE_FILES]
    missing += [f"data/{f}" for f in INCLUDE_DATA if not (ROOT / "data" / f).exists()]
    if missing:
        print("missing:", ", ".join(missing))
        return 1

    import re
    NOT_PACKAGED: dict[str, str] = {}
    wanted = set()
    for src in [*ROOT.glob("*.py"), *ROOT.glob("career/*.py")]:
        text = src.read_text(encoding="utf-8")
        wanted |= {m + ".json" for m in re.findall(r'load_json\("([A-Za-z0-9_]+)"\)', text)}
        wanted |= set(re.findall(r'read_data\("data/([A-Za-z0-9_.]+)"\)', text))
    missing = sorted(wanted - set(INCLUDE_DATA) - set(NOT_PACKAGED))
    if missing:
        print("REFUSED: the source loads data files the package would not ship: "
              + ", ".join(missing) + ". Add them to INCLUDE_DATA (or, if truly "
              "unreachable, to NOT_PACKAGED with the reason).")
        return 1

    docs = sorted((ROOT / "docs").glob("*.md"))
    if not docs:
        print("missing: docs/*.md (the game info page and setup guide)")
        return 1

    OUT.parent.mkdir(exist_ok=True)
    manifest = json.loads((ROOT / "archipelago.json").read_text(encoding="utf-8"))
    manifest["version"] = CONTAINER_VERSION
    manifest["compatible_version"] = COMPATIBLE_VERSION

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name in INCLUDE_FILES:
            if name == "archipelago.json":
                z.writestr(f"{PACKAGE}/archipelago.json",
                           json.dumps(manifest, indent=1) + "\n")
                continue
            z.write(ROOT / name, f"{PACKAGE}/{name}")
        for name in INCLUDE_DATA:
            z.write(ROOT / "data" / name, f"{PACKAGE}/data/{name}")
        # The website reads the WebWorld's tutorial pages from the package's docs folder.
        for doc in docs:
            z.write(doc, f"{PACKAGE}/docs/{doc.name}")

    size = OUT.stat().st_size
    count = len(INCLUDE_FILES) + len(INCLUDE_DATA) + len(docs)
    print(f"{OUT}  ({size/1024:.0f} KB, {count} files)")
    print("install it with the Archipelago Launcher's `Install APWorld`, which")
    print("resolves the right folder itself (it differs between a source clone")
    print("and an installed build)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

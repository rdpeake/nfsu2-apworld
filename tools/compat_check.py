#!/usr/bin/env python3
"""Apply a seed's patch to a real bundle and print what it produces.

    python3 tools/compat_check.py SEED.apnfsu2 GLOBALB.BUN
    python3 tools/compat_check.py SEED.apnfsu2 GLOBALB.BUN --expect SHA256
    python3 tools/compat_check.py AP_<seed>.zip GLOBALB.BUN

Prints the sha256 of `bundle.apply_patch`'s output (the bundle the installer
writes) and of `bundle.unlock_file_bytes` (the `.APUNLOCK` beside it), one
line per patch. Given an Archipelago output zip, it checks every `.apnfsu2`
inside. `--expect` takes the bundle hash for a single patch and exits 1 when
the output differs.

The point is the comparison across a change to the world: generate seeds with
the old code, record their hashes, change the code, regenerate the same seeds
and compare. Equal hashes mean the player's files are byte-for-byte the same.
The bundle is read only, and is the player's own file; nothing here ships it.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bundle import NO_LOCATION, apply_patch, unlock_file_bytes  # noqa: E402


def patches(path: Path) -> list[tuple[str, dict]]:
    """(name, payload) for the patch at `path`, or every patch in an
    Archipelago output zip."""
    with zipfile.ZipFile(path) as z:
        if "patch.json" in z.namelist():
            return [(path.name, json.loads(z.read("patch.json")))]
        out = []
        for name in sorted(n for n in z.namelist() if n.endswith(".apnfsu2")):
            with zipfile.ZipFile(io.BytesIO(z.read(name))) as inner:
                out.append((name, json.loads(inner.read("patch.json"))))
        return out


def unlock_bytes(table: dict) -> bytes:
    """The `.APUNLOCK` the installer writes for this table."""
    return unlock_file_bytes(
        [tuple(row) for row in table["rows"]],
        [(int(o), str(i), str(p or "")) for o, i, p in table.get("labels") or []],
        [(int(r), NO_LOCATION if o is None else int(o), str(n)) for r, o, n in table.get("races") or []],
        [(int(r), int(o), str(n)) for r, o, n in table.get("ungated") or []])


def main(argv: list[str]) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__)
        return 0
    expect = None
    if "--expect" in argv:
        i = argv.index("--expect")
        if i + 1 >= len(argv):
            print("--expect needs a sha256", file=sys.stderr)
            return 2
        expect = argv[i + 1].lower()
        argv = argv[:i] + argv[i + 2:]
    unknown = [a for a in argv if a.startswith("-")]
    if unknown or len(argv) != 2:
        print(f"usage: compat_check.py PATCH BUNDLE [--expect SHA256]"
              f"{'  (unknown: ' + ' '.join(unknown) + ')' if unknown else ''}",
              file=sys.stderr)
        return 2
    found = patches(Path(argv[0]))
    if not found:
        print(f"{argv[0]}: no patch inside", file=sys.stderr)
        return 2
    if expect is not None and len(found) != 1:
        print("--expect needs a single patch", file=sys.stderr)
        return 2
    source = Path(argv[1]).read_bytes()
    ok = True
    for name, payload in found:
        out, _ = apply_patch(source, payload, name=Path(argv[1]).name)
        bundle_sha = hashlib.sha256(out).hexdigest()
        unlock_sha = hashlib.sha256(unlock_bytes(payload["unlock_table"])).hexdigest()
        print(f"{bundle_sha}  bundle    {name}")
        print(f"{unlock_sha}  apunlock  {name}")
        if expect is not None and bundle_sha != expect:
            print(f"MISMATCH: expected {expect}")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

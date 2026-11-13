#!/usr/bin/env python3
"""Verify, append to or prune `data/ids.json`, the frozen id table.

An id never changes once a seed exists: a name keeps its id forever, new
names are appended, nothing is re-ordered. A name the world no longer spells
is removed with --prune, which changes the scheme hash, so the client's
AP_ID_SCHEME_HASH must be re-synced. If --verify fails, the derivation
changed: make it carry the exception, never rewrite ids.json.

Ids are `base + offset` (`offset` below), so an id reads in a log without
the table. Every name comes from `ids.vocabulary`.

Usage:  make_ids.py --verify     # report drift; never changes the file
        make_ids.py --append     # add new names only
        make_ids.py --prune      # drop names the vocabulary no longer spells
        make_ids.py --write      # first time only; refuses if ids.json exists
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_selftest import ROOT, load_package  # noqa: E402

load_package()
dt = importlib.import_module("nfsu2.gamedata")
ids = importlib.import_module("nfsu2.ids")

IDS_PATH = ROOT / "data" / "ids.json"
ITEM_BASE = 20040000
LOCATION_BASE = 20050000
#: race-group kind codes by position; "STREETX" sits after them all
GROUP_KINDS = dt.game_data().races.types + (ids.SPONSOR_KIND,)


def offset(term, items: bool) -> int:
    """`id - base` for one vocabulary entry."""
    stage = term.stage or 0
    if term.kind in ("race", "finale", "grand_final"):
        code = 0 if term.kind != "race" else ids.RACE_KINDS.index(term.word) + 1
        n = 1 if term.kind == "grand_final" else term.n
        return 20000 + stage * 1000 + code * 100 + n
    if term.kind == "sponsor_slot":
        return (5000 if items else 2000) + stage * 10 + term.n
    if term.kind == "win":
        return 8000 + stage * 100 + ids.WIN_COUNTERS.index(term.word) * 50 + term.n
    if term.kind == "group":
        if term.word == "STREETX":
            return 1000 + stage * 10 + len(GROUP_KINDS)
        return 1000 + stage * 10 + GROUP_KINDS.index(term.word)
    if term.kind == "filler":
        return 9000
    if not items:
        if term.slot is None:
            return 5000 + term.part.id
        return 6000 + term.slot * 100 + term.part.id
    if term.slot is None:
        if term.progressive:
            return 7100 + term.part.category
        return 7000 + term.part.id
    if term.progressive:
        return 8000 + term.slot * 100 + 80 + term.part.category
    return 8000 + term.slot * 100 + term.part.id


def derive() -> dict[str, dict[str, int]]:
    return {"items": {e.name: ITEM_BASE + offset(e, True)
                      for e in ids.vocabulary(items=True)},
            "locations": {e.name: LOCATION_BASE + offset(e, False)
                          for e in ids.vocabulary(items=False)}}


def check_unique(table: dict[str, dict[str, int]]) -> list[str]:
    problems = []
    for kind, mapping in table.items():
        seen: dict[int, str] = {}
        for name, ident in mapping.items():
            if ident in seen:
                problems.append(f"{kind}: id {ident} used by {seen[ident]!r} and {name!r}")
            seen[ident] = name
        if any(i <= 0 for i in mapping.values()):
            problems.append(f"{kind}: an id is <= 0, which AP reserves")
    return problems


def main(argv: list[str]) -> int:
    derived = derive()
    problems = check_unique(derived)
    if problems:
        print("DERIVATION IS BROKEN - not writing anything:")
        for p in problems:
            print("  " + p)
        return 2

    if "--write" in argv:
        if IDS_PATH.exists():
            print(f"{IDS_PATH} already exists. It is frozen; use --verify.")
            return 2
        # FROZEN once written: never re-ordered, never shrunk, append only
        # (--append); see the module docstring for why.
        payload = {
            "item_base": ITEM_BASE,
            "location_base": LOCATION_BASE,
            "counts": {k: len(v) for k, v in derived.items()},
            **derived,
        }
        IDS_PATH.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {IDS_PATH}")
        for k, v in derived.items():
            print(f"  {k}: {len(v)}")
        return 0

    frozen = json.loads(IDS_PATH.read_text(encoding="utf-8"))
    bad = 0
    stale: list[tuple[str, str]] = []
    for kind, mapping in derived.items():
        old = frozen[kind]
        for name, ident in old.items():
            if name not in mapping:
                stale.append((kind, name))
                if "--prune" not in argv:
                    print(f"REMOVED from the derivation: {kind} {name!r} (frozen id {ident}) - "
                          f"run --prune if the world no longer spells it")
                    bad += 1
            elif mapping[name] != ident:
                print(f"MOVED: {kind} {name!r} frozen {ident} -> derived {mapping[name]}")
                bad += 1
        for name, ident in mapping.items():
            if name not in old:
                print(f"new (append to ids.json): {kind} {name!r} = {ident}")
    if bad:
        print(f"\n{bad} frozen id(s) disagree with the derivation. "
              "Fix the derivation, do NOT rewrite ids.json.")
        return 1

    # --prune drops names the derivation no longer produces; every kept id
    # stays. The scheme hash changes with the table, so the client must be
    # re-synced afterwards.
    if "--prune" in argv:
        if not stale:
            print("nothing to prune; ids.json spells only what the derivation does")
            return 0
        for kind, name in stale:
            del frozen[kind][name]
        frozen["counts"] = {k: len(frozen[k]) for k in derived}
        IDS_PATH.write_text(json.dumps(frozen, indent=1) + "\n", encoding="utf-8")
        print(f"pruned {len(stale)} name(s) from {IDS_PATH}; re-sync the client's "
              "AP_ID_SCHEME_HASH.")
        return 0

    # --append only grows the table: anything that would move or remove a
    # frozen id has already returned 1 above.
    if "--append" in argv:
        added = 0
        for kind, mapping in derived.items():
            for name, ident in mapping.items():
                if name not in frozen[kind]:
                    frozen[kind][name] = ident
                    added += 1
        if not added:
            print("nothing to append; ids.json already covers the derivation")
            return 0
        frozen["counts"] = {k: len(frozen[k]) for k in derived}
        IDS_PATH.write_text(json.dumps(frozen, indent=1) + "\n", encoding="utf-8")
        print(f"appended {added} id(s) to {IDS_PATH}")
        print("Re-sync the client's AP_ID_SCHEME_HASH to ids.scheme()'s hash.")
        return 0

    print(f"ids.json verified: "
          + ", ".join(f"{k} {len(v)}" for k, v in derived.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

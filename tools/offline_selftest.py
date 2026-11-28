#!/usr/bin/env python3
"""Check the offline randomiser (`offline.py`) without Archipelago.

    python3 tools/offline_selftest.py GAME_FOLDER   # exits 0 when every case holds
    NFSU2_GAME=GAME_FOLDER python3 tools/offline_selftest.py
    python3 tools/offline_selftest.py               # no game folder: its cases skip

GAME_FOLDER is a Need for Speed: Underground 2 install: its
`GLOBAL/GLOBALB.BUN` must be the retail file.

Every Archipelago import is refused (`plan_selftest.RefuseArchipelago`). The
cases:

- options: every `CareerOptions` field has a spec, the Archipelago-only ones
  change no byte of the bundle, an unknown option and an out-of-range value
  are refused, the CLI rejects unknown flags and answers --help;
- a bundle built from the data tables (`plan_selftest.bundle_from_tables`):
  refused as not stock, then - with the career pin pointed at it - applied,
  re-applied without a write, given a second seed, and restored to the exact
  original;
- the game folder's `GLOBALB.BUN`: the same round trip under the
  `.lzc` name both expanded and JDLZ-compressed (the folder's `GlobalB.lzc`
  when it is the stock file, else a literal-only JDLZ stream built here), the
  patched stages checked against the plan, a changed target refused;
- synthetic texture packs made from it - a chunk appended, a non-career chunk
  enlarged (moving every section after it), a non-career chunk's bytes
  changed - each applied and restored byte-exact; a changed career table
  refused, naming it; a texture pack updated over our output refused until its
  old backup is deleted, after which it is the new original;
- the game folder's `GlobalB.lzc`, when it is not the stock file (a texture
  pack's repack): the same round trip;
- the spoiler against the bundle it describes: with every shuffle on, each
  car's unlock races, each performance and cosmetic part level's condition and
  each outrun reward are read back from the WRITTEN bundle and compared with
  the spoiler's sentences (the synthetic bundle, and the game's when found);
- the window (`offline_ui`): seed parsing, settings, refusals and defects as
  text, the entry point's CLI path; and, when tkinter and a display are
  present (`xvfb-run`), the real window driven through its button callbacks -
  Apply, Open spoiler, Restore, remembered settings, a refusal and a defect
  shown in the status pane.

Everything is written under a temporary directory; the inputs are only read.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import os
import random
import struct
import sys
import tempfile
from dataclasses import fields
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import plan_selftest  # noqa: E402

GAME_FOLDER_ENV = "NFSU2_GAME"


def jdlz_literal(data: bytes) -> bytes:
    """A valid JDLZ v2 stream holding `data` as literals only."""
    body = bytearray(b"\0\0")                # flag A, flag B
    for at in range(0, len(data), 8):
        chunk = data[at:at + 8]
        body += chunk
        if len(chunk) == 8:
            body.append(0)                   # the next flag-A byte
    return (b"JDLZ" + bytes([2, 0x10, 0, 0])
            + struct.pack("<II", len(data), 0x10 + len(body)) + bytes(body))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def game_dir(base: Path, name: str, files: dict[str, bytes]) -> Path:
    root = base / name
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


STOCK_BUN_SHA256 = "07e1c37a2e5ba4b3e6a17b257e653409c31d5f0b3f9df3464aec36adbbced9d0"
"""The retail `GLOBALB.BUN`, from which `offline.STOCK_CAREER` was measured."""


def leaf(b, data: bytes, *, career: bool):
    """The largest top-level, non-nested section; a career one or not."""
    tops = [s for s in b.walk(data) if s.depth == 0 and not s.magic & b.NESTED
            and s.size]
    if career:
        tops = [s for s in b.walk(data) if 0x34A11 <= s.magic <= 0x34A1F
                and s.size]
    return max(tops, key=lambda s: s.size)


def texture_packs(b, stock: bytes) -> dict[str, bytes]:
    """Stock with changes outside the career tables, as a texture pack makes."""
    extra = struct.pack("<II", 0x00030299, 0x10000) + bytes(range(256)) * 256
    first = min((s for s in b.walk(stock) if s.depth == 0
                 and not s.magic & b.NESTED and s.size), key=lambda s: s.offset)
    end = first.offset + 8 + first.size
    enlarged = (stock[:first.offset] + struct.pack("<II", first.magic, first.size + 4096)
                + stock[first.offset + 8:end] + b"\xAB" * 4096 + stock[end:])
    big = leaf(b, stock, career=False)
    edited = bytearray(stock)
    middle = big.offset + 8 + big.size // 2
    edited[middle:middle + 64] = bytes(255 - x for x in edited[middle:middle + 64])
    return {"chunk appended": stock + extra,
            "chunk enlarged": enlarged,
            "chunk changed": bytes(edited)}


def round_trip(off, b, checks, root: Path, label: str, original: bytes,
               target_name: str) -> None:
    """apply, re-apply, another seed, a changed target, restore."""
    target = root / "GLOBAL" / target_name
    backup = target.with_name(target.name + off.BACKUP_SUFFIX)
    first = off.apply(root, 11, {"race_order": "full"})
    patched = target.read_bytes()
    checks.ok(first.wrote and backup.read_bytes() == original
              and patched != original and b.codec(patched) is None,
              f"{label}: applied; original backed up, target written expanded")
    options, _ = off.career_options({"race_order": "full"})
    plan, _ = off.plan_seed(options, 11)
    bundle = b.CareerBundle(patched, name=label)
    checks.ok(all(bundle.race_stage(i) == t for i, t in plan.placement.stage_by_index.items()),
              f"{label}: {len(plan.placement.stage_by_index)} races at their planned stages")
    spoiler = target.with_name(target.name + off.SPOILER_SUFFIX)
    checks.ok(spoiler.exists() and "seed 11" in spoiler.read_text(),
              f"{label}: spoiler log written")
    again = off.apply(root, 11, {"race_order": "full"})
    checks.ok(not again.wrote and target.read_bytes() == patched,
              f"{label}: the same seed again writes nothing")
    other = off.apply(root, 12, {"race_order": "full", "url_races": "shuffled"})
    checks.ok(other.wrote and target.read_bytes() not in (patched, original)
              and backup.read_bytes() == original,
              f"{label}: a second seed starts from the backup, which is kept")
    current = target.read_bytes()
    target.write_bytes(b"another mod" + current[11:])
    try:
        off.apply(root, 13)
        checks.ok(False, f"{label}: a target changed by someone else is refused")
    except off.OfflineRefused:
        checks.ok(target.read_bytes()[:11] == b"another mod"
                  and backup.read_bytes() == original,
                  f"{label}: a target changed by someone else is refused, "
                  "nothing written")
    restored = off.restore(root)
    checks.ok(restored.wrote and target.read_bytes() == original
              and sha(target.read_bytes()) == sha(original),
              f"{label}: restore gives back the exact original bytes")
    checks.ok(not off.restore(root).wrote and backup.read_bytes() == original,
              f"{label}: restoring twice writes nothing; backup kept")
    again = off.apply(root, 11, {"race_order": "full"})
    checks.ok(target.read_bytes() == patched,
              f"{label}: re-applying after a restore gives the same bundle")
    off.restore(root)


SHUFFLED = {"race_order": "full", "url_races": "shuffled",
            "hidden_races": "unhidden", "car_shuffle": "on",
            "perf_part_shuffle": "on", "cosmetic_shuffle": "on"}
"""Every option the spoiler's unlock sections describe, on."""


def spoiler_matches_bundle(off, b, gd, checks, root: Path, label: str,
                           seed: int = 893377045) -> None:
    """Apply a seed with every shuffle on, then read the car unlocks, part
    conditions and outrun rewards back out of the WRITTEN bundle and check the
    spoiler's sentences against them - the spoiler says what the game does,
    not what the plan meant."""
    off.apply(root, seed, SHUFFLED)
    paths = off.locate(root)
    data = b.expand(paths.target.read_bytes())
    bundle = b.CareerBundle(data, name=label)
    text = paths.spoiler.read_text(encoding="utf-8")
    options, _ = off.career_options(SHUFFLED)
    plan, _ = off.plan_seed(options, seed)
    stage = {bundle.race_name(i): bundle.race_stage(i)
             for i in range(bundle.race_count)}
    game = gd.game_data()
    name_of = {e.id: e.name for e in game.career_events.values()}
    car_of = {c.hash: c.key for c in game.cars.unlocks}

    read = {}
    for base, rows in bundle.tables(b.CAR_UNLOCK_SECTION, b.CAR_UNLOCK_STRIDE,
                                    "car unlock"):
        for r in range(rows):
            car, us, other = struct.unpack_from("<III", data,
                                                base + r * b.CAR_UNLOCK_STRIDE)
            read[car_of[car]] = tuple(name_of.get(x) for x in (us, other))
    checks.ok(read == off.car_unlock_races(plan.context.data, plan.leagues, plan.shuffles.car_by_unlock),
              f"{label}: every car's unlock races in the spoiler are the "
              "written table's")
    wrong = []
    for car, (us, other) in read.items():
        if us == other:
            want = f"  {car:<12} " + (f"{us} (stage {stage[us]})" if us else
                                      "in the lot from the start")
        else:
            def where(race):
                return (f"{race} (stage {stage[race]})" if race else
                        "in the lot from the start")
            want = f"  {car:<12} US: {where(us)}; other regions: {where(other)}"
        if want not in text.splitlines():
            wrong.append(car)
    lot = [f"{c} (US)" for c, (u, o) in read.items() if u is None and o]
    lot += [f"{c} (other regions)" for c, (u, o) in read.items() if o is None and u]
    lot_line = next((l for l in text.splitlines()
                     if l.startswith("in the car lot from the start")), "")
    checks.ok(not wrong and all(x in lot_line for x in lot),
              f"{label}: the spoiler names each car's race and stage, and the "
              f"cars in the lot from the start ({', '.join(lot) or 'none'})"
              + (f"; wrong: {wrong}" if wrong else ""))
    checks.ok("MIATA's" not in text and "car unlocks (car:" not in text,
              f"{label}: no original-row view of the car table")

    types = {2: "count_regular_wins", 3: "count_url_wins", 4: "count_sponsor_wins"}
    shop_names = {l.value: l.shop_name
                  for r in game.shop.unlocks.values() for l in r.levels.values()
                  if l.cond == "shop_open"}
    part_levels = [(c.unlock.number, lv) for c in game.shop.perf.categories.values() for lv in c.levels]
    part_levels += [s for pool in off.cosmetic_pools(off.game_data()).values() for s in pool]
    bad = []
    tables = list(bundle.tables(b.PART_UNLOCK_SECTION, b.PART_UNLOCK_STRIDE,
                                "part unlock"))
    for base, _ in tables:
        for part, level in part_levels:
            at = base + part * b.PART_UNLOCK_STRIDE
            kind = data[at + b.PART_TYPE_OFFSETS[level]]
            value = struct.unpack_from("<I", data, at + b.PART_VALUE_OFFSETS[level])[0]
            written = gd.PartLevel(level, kind, "shop_open" if kind == 1 else types.get(kind, "always"),
                                   value, value >> 16, value & 0xFFFF, shop_names.get(value), 0, True)
            said = off.condition_text(written, value & 0xFFFF)
            if said != off.part_outcome(plan, part, level)[0]:
                bad.append((part, level, said))
    checks.ok(not bad, f"{label}: all {len(part_levels)} performance and cosmetic "
              f"part levels unlock as the spoiler says ({len(tables)} table(s))" + (f"; {bad[:3]}" if bad else ""))
    for heading in ("performance parts (", "outrun performance categories", "cosmetics (",
                    "vinyl groups (", "body paint types (", "part paint colours (",
                    "other cosmetic parts (", "visual-rating points"):
        if heading not in text:
            checks.ok(False, f"{label}: the spoiler has a '{heading}' section")
    display = {c.unlock.id: c.display for c in game.shop.perf.categories.values()}
    missing = []
    for obase, _ in bundle.tables(b.OFFER_SECTION, b.OFFER_STRIDE, "offer"):
        for offer in game.showcase_offers.values():
            if offer.reward_kind != 2:
                continue
            ids = [data[obase + offer.index * b.OFFER_STRIDE + o]
                   for o in b.OFFER_REWARD_IDS]
            names = ", ".join(display[i] for i in ids if i != 0xFF)
            if ids != list(offer.reward_ids) and \
                    f"outrun win(s)): {names} (was" not in text:
                missing.append(offer.name)
    checks.ok(not missing, f"{label}: each changed outrun offer's categories are listed as "
              "written" + (f"; missing {missing}" if missing else ""))
    applied = text.split("\napplied:\n", 1)[-1]
    lines = [l.strip() for l in applied.splitlines() if " unlock on " in l]
    contradicted = [l for l in lines
                    for car in l.split(" unlock on ")[0].split(", ")
                    if l.split(" unlock on ")[1] not in read.get(car, ())]
    checks.ok(lines and not contradicted,
              f"{label}: the applied lines name the cars that unlock on each "
              "retargeted race" + (f"; {contradicted[:2]}" if contradicted else ""))
    off.restore(root)


def ui_checks(checks, base: Path) -> None:
    """The window's pieces, and - when tkinter and a display are here - the
    window itself, driven through its callbacks without a main loop."""
    ui = importlib.import_module("nfsu2.offline_ui")
    off = importlib.import_module("nfsu2.offline")
    checks.ok(ui.parse_seed(" 42 ") == 42 and ui.parse_seed("") is None,
              "a seed is a whole number, or empty for a random one")
    for bad in ("12a", "-3", "\u00b2"):
        try:
            ui.parse_seed(bad)
            checks.ok(False, f"the seed {bad!r} is refused")
        except off.OfflineRefused:
            checks.ok(True, f"the seed {bad!r} is refused")
    settings = base / "cfg" / "settings.json"
    checks.ok(ui.load_settings(settings) == {} and not ui.save_settings(
        {"game_folder": "X"}, settings) and ui.load_settings(settings)
        == {"game_folder": "X"}, "settings round-trip; a missing file is empty")
    checks.ok(ui.folder_report("").error is False
              and ui.folder_report(base / "nowhere").error,
              "an empty folder asks for one; a folder with no GLOBAL is an error")
    off.logger.disabled = True
    report = ui.run_action("restore", base / "nowhere")
    off.logger.disabled = False
    checks.ok(report.error and report.text.startswith("Refused: ")
              and "GLOBAL" in report.text, "a refusal comes back as text")
    real = off.restore
    off.restore = lambda _d: 1 / 0
    off.logger.disabled = True              # the traceback is expected
    try:
        report = ui.run_action("restore", base)
    finally:
        off.restore = real
        off.logger.disabled = False
    checks.ok(report.error and "This is a bug" in report.text
              and "ZeroDivisionError" in report.text,
              "an unexpected exception comes back as a bug, with its traceback")
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        codes = [ui.main(["--cli", "options"]), ui.main(["options"])]
        try:
            codes.append(ui.main(["--cli", "--help"]))
        except SystemExit as stop:
            codes.append(("raised", stop.code))
    checks.ok(codes == [0, 0, 0] and "race_order" in out.getvalue(),
              "with arguments the entry point is the command line, --cli or not")

    try:
        import tkinter
        root = tkinter.Tk()
    except Exception as error:  # noqa: BLE001 - no tkinter, or no display
        print(f"  (the window itself is not tested here: {type(error).__name__}"
              f": {error}; run under xvfb-run with a Python that has tkinter)")
        return
    root.withdraw()
    return root


def window_checks(off, b, checks, root_tk, game: Path, base: Path,
                  original: bytes) -> None:
    """Drive the real window: Apply, Apply again, Open spoiler, Restore, and
    the refusals, all through its button callbacks."""
    ui = importlib.import_module("nfsu2.offline_ui")
    opened = []
    settings = base / "ui" / "settings.json"
    window = ui.OfflineWindow(root_tk, None, settings_path=settings,
                              opener=opened.append, synchronous=True)
    groups = [g for g, _ in off.grouped_specs()]
    checks.ok(set(window.variables) == {n for n, s in off.option_specs().items()
                                        if s.offline}
              and groups[:2] == ["Races", "Goal"] and "Shops" not in groups,
              f"every offline option is in the window, grouped {groups}; the "
              "Archipelago-only ones are not")
    window.apply()
    checks.ok(window.last.error and "game folder" in window.status_text(),
              "Apply with no folder says to choose one")
    window.folder_var.set(str(game))
    window._folder_changed()
    checks.ok("No seed applied" in window.status_text()
              and "Play unmodified" in window.status_text(),
              "choosing a folder describes it, and warns of the Archipelago mod")
    window.seed_var.set("x1")
    window.apply()
    checks.ok(window.last.error and "not a whole number" in window.status_text(),
              "a bad seed is refused in the window")
    window.seed_var.set("4242")
    window.variables["race_order"].set("full")
    window.variables["car_shuffle"].set("on")
    window.apply()
    target = off.locate(game).target
    checks.ok(not window.last.error and "Seed 4242 applied" in window.status_text()
              and target.read_bytes() != original,
              "Apply writes the seed and shows what was written")
    checks.ok(ui.load_settings(settings).get("game_folder") == str(game)
              and ui.load_settings(settings)["options"]["car_shuffle"] == "on",
              "the folder and options are remembered")
    window.open_spoiler()
    checks.ok(opened == [off.locate(game).spoiler],
              "Open spoiler opens this seed's spoiler log")
    again = ui.OfflineWindow(type(root_tk)(), None, settings_path=settings,
                             synchronous=True)
    checks.ok(again.folder_var.get() == str(game)
              and again.variables["race_order"].get() == "full"
              and "Seed 4242 was applied" in again.status_text(),
              "a new window starts from the remembered folder and options")
    again.close()
    window.restore()
    checks.ok(not window.last.error and target.read_bytes() == original,
              "Restore original puts the exact original back")
    window.open_spoiler()
    checks.ok(len(opened) == 2, "the spoiler stays openable after a restore")
    target.write_bytes(b"another mod" + original[11:])
    window.apply()
    checks.ok(window.last.error and window.status_text().startswith("Refused:")
              and target.read_bytes()[:11] == b"another mod",
              "a refusal (a bundle this tool cannot use) is shown, nothing written")
    target.write_bytes(original)
    real = off.apply
    off.apply = lambda *a, **k: [][1]
    off.logger.disabled = True
    try:
        window.apply()
    finally:
        off.apply = real
        off.logger.disabled = False
    checks.ok(window.last.error and "IndexError" in window.status_text(),
              "a defect shows in the window as a bug, not a console trace")
    off.logger.disabled = True
    window._callback_error(ValueError, ValueError("boom"), None)
    off.logger.disabled = False
    checks.ok("boom" in window.status_text() and window.job is None,
              "an exception in a Tk callback lands in the status pane")
    window.close()


def game_folder(argv: list[str]) -> Path | None:
    """The game folder named on the command line or in NFSU2_GAME, if any."""
    named = argv[0] if argv else os.environ.get(GAME_FOLDER_ENV)
    return Path(named) if named else None


def main(argv: list[str]) -> int:
    game = game_folder(argv)
    if game is not None and not (game / "GLOBAL" / "GLOBALB.BUN").is_file():
        print(f"offline_selftest: no GLOBAL/GLOBALB.BUN in the game folder {game}")
        return 2
    sys.meta_path.insert(0, plan_selftest.RefuseArchipelago())
    plan_selftest.load_package()
    off = importlib.import_module("nfsu2.offline")
    career = importlib.import_module("nfsu2.career")
    gd = importlib.import_module("nfsu2.gamedata")
    b = importlib.import_module("nfsu2.bundle")
    checks = plan_selftest.Checks()

    print("imports")
    loaded = sorted(n for n in sys.modules
                    if n.split(".")[0] in plan_selftest.ARCHIPELAGO)
    checks.ok(not loaded, f"no Archipelago module loaded {loaded or ''}")

    print("\noptions")
    specs = off.option_specs()
    names = [f.name for f in fields(career.CareerOptions)]
    checks.ok(list(specs) == names, f"a spec for each of {len(names)} options")
    checks.ok(set(off.AP_ONLY) <= set(names),
              "every Archipelago-only option is a planner option")
    default = career.bundle_edits(career.build_plan(
        career.CareerOptions(race_order="full"), random.Random(5)))
    for name in off.AP_ONLY:
        spec = specs[name]
        alternatives = ([v for v in spec.values if v != spec.default]
                        if spec.kind == "choice" else
                        [not spec.default] if spec.kind == "toggle" else
                        [v for v in spec.values if v != spec.default][:2])
        same = all(career.bundle_edits(career.build_plan(
            career.CareerOptions(race_order="full", **{name: v}),
            random.Random(5))) == default for v in alternatives)
        checks.ok(same, f"{name} changes no byte of the bundle")
    hidden = [career.bundle_edits(career.build_plan(
        off.career_options({"hidden_races": key})[0], random.Random(5)))
        for key in ("not_ap", "vanilla")]
    checks.ok(specs["hidden_races"].values == ("not_ap", "vanilla", "unhidden")
              and hidden[0] == hidden[1],
              "hidden_races not_ap and vanilla write the same bundle offline")
    opts, ignored = off.career_options({"perf_sanity": "per_car",
                                        "race_order": "full"})
    checks.ok(opts.perf_sanity == specs["perf_sanity"].default
              and opts.race_order == "full" and len(ignored) == 1,
              "an Archipelago-only value is held at its default and noted")
    opts, notes = off.career_options({"drag_part_requirement": "0"})
    listed = off.options_text().split("Archipelago only")[0]
    checks.ok(not specs["drag_part_requirement"].offline
              and opts.drag_part_requirement == specs["drag_part_requirement"].default
              and len(notes) == 1 and "drag_part_requirement" not in listed,
              "drag_part_requirement is Archipelago only: not listed offline, a value is held and noted")
    opts, notes = off.career_options({"pin_order_safe": "false"})
    checks.ok(opts.pin_order_safe is True and len(notes) == 1
              and not specs["pin_order_safe"].offline,
              "pin_order_safe is fixed on offline and not a player choice")
    for bad in ({"no_such_option": "1"}, {"race_order": "sideways"},
                {"race_payout_multiplier": "11"}, {"hidden_races": ""}):
        try:
            off.career_options(bad)
            checks.ok(False, f"{bad} is refused")
        except off.OfflineRefused:
            checks.ok(True, f"{bad} is refused")
    _, notes = off.career_options({"required_stages": "4"}, strict=False)
    checks.ok(len(notes) == 1, "a non-planner key is noted when not strict")

    print("\ncommand line")
    for argv, want in ((["--help"], 0), (["apply", "--help"], 0),
                       (["apply", "--game", ".", "--bogus"], 2),
                       (["frobnicate"], 2), ([], 2)):
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                code = off.main(argv)
            except SystemExit as stop:
                code = stop.code
        checks.ok(code == want, f"{argv or '(none)'} exits {want}")
    lines: list[str] = []
    checks.ok(off.main(["options"], out=lines.append) == 0
              and all(n in lines[0] for n in specs if specs[n].offline),
              "'options' lists every offline option")

    print("\nplans")
    for label, values in {
            "defaults": {},
            "full": dict(race_order="full",
                         url_races="shuffled", hidden_races="unhidden",
                         stage_requirement="match_seed",
                         stage_advance_races="50",
                         race_payout_multiplier="4"),
            "vanilla": dict(race_order="vanilla", sponsor_races="all_plain",
                            suv_races="vanilla")}.items():
        options, _ = off.career_options(values)
        edits = [off.plan_seed(options, s)[1] for s in (1, 2, 1)]
        checks.ok(edits[0] == edits[2], f"{label}: a seed plans the same edits twice")

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        print("\nsynthetic bundle")
        synthetic = plan_selftest.bundle_from_tables(gd.game_data(), b)
        root = game_dir(base, "synthetic", {"GLOBAL/GLOBALB.BUN": synthetic,
                                            "scripts/nfsu2_ap.asi": b"x"})
        try:
            off.apply(root, 1)
            checks.ok(False, "a bundle that is not stock is refused")
        except off.OfflineRefused:
            checks.ok(sorted(p.name for p in (root / "GLOBAL").iterdir())
                      == ["GLOBALB.BUN"],
                      "a bundle that is not stock is refused, nothing written")
        try:
            off.apply(base / "nowhere", 1)
            checks.ok(False, "a folder with no GLOBAL is refused")
        except off.OfflineRefused:
            checks.ok(True, "a folder with no GLOBAL is refused")
        pin = off.STOCK_CAREER
        off.STOCK_CAREER = off.career_fingerprint(synthetic)
        try:
            result = off.apply(root, 3)
            checks.ok(any("Play unmodified" in m for m in result.messages),
                      "the installed Archipelago mod is pointed out")
            off.restore(root)
            round_trip(off, b, checks, root, "synthetic", synthetic,
                       "GLOBALB.BUN")
            print("\nspoiler against the written bundle (synthetic)")
            spoiler_matches_bundle(off, b, gd, checks, root, "synthetic")
            print("\nthe window")
            root_tk = ui_checks(checks, base)
            if root_tk is not None:
                window_checks(off, b, checks, root_tk, root, base, synthetic)
        finally:
            off.STOCK_CAREER = pin

        if game is None:
            print("\n(no game folder: pass GAME_FOLDER or set "
                  f"{GAME_FOLDER_ENV} to test the game's bundle)")
        else:
            stock_path = game / "GLOBAL" / "GLOBALB.BUN"
            stock = stock_path.read_bytes()
            print(f"\nthe game's bundle ({stock_path})")
            checks.ok(sha(stock) == STOCK_BUN_SHA256
                      and off.career_fingerprint(stock) == off.STOCK_CAREER,
                      "the game's bundle is the retail one, and its career "
                      "tables match STOCK_CAREER")
            real = stock_path.with_name("GlobalB.lzc")
            real_data = real.read_bytes() if real.is_file() else None
            real_is_stock = (real_data is not None
                             and sha(b.expand(real_data)) == STOCK_BUN_SHA256)
            real_compressed = real_is_stock and b.codec(real_data) == "JDLZ"
            compressed = real_data if real_compressed else jdlz_literal(stock)
            checks.ok(b.codec(compressed) == "JDLZ"
                      and sha(b.expand(compressed)) == STOCK_BUN_SHA256,
                      "the JDLZ form expands to the stock bundle"
                      + (" (the real GlobalB.lzc)" if real_compressed else
                         " (built here, literals only)"))
            for label, data in (("expanded .lzc", stock),
                                ("compressed .lzc", compressed)):
                root = game_dir(base, label.replace(" ", "_").replace(".", ""),
                                {"GLOBAL/GlobalB.lzc": data,
                                 "GLOBAL/GLOBALB.BUN": stock})
                round_trip(off, b, checks, root, label, data, "GlobalB.lzc")
                checks.ok((root / "GLOBAL" / "GLOBALB.BUN").read_bytes() == stock,
                          f"{label}: GLOBALB.BUN beside it is left alone")
            root = game_dir(base, "bun_only", {"GLOBAL/GLOBALB.BUN": stock})
            round_trip(off, b, checks, root, "GLOBALB.BUN only", stock,
                       "GLOBALB.BUN")
            print("\nspoiler against the written bundle (the game's)")
            spoiler_matches_bundle(off, b, gd, checks, root, "GLOBALB.BUN only")

            print("\ntexture packs (synthetic, from the game's bundle)")
            packs = texture_packs(b, stock)
            for label, data in packs.items():
                checks.ok(data != stock and b.coverage(data, list(b.walk(data))) == 1.0
                          and off.career_fingerprint(data) == off.STOCK_CAREER,
                          f"{label}: {len(data):,} bytes, whole file walked, "
                          "career tables stock")
                root = game_dir(base, label.replace(" ", "_"),
                                {"GLOBAL/GlobalB.lzc": data})
                round_trip(off, b, checks, root, label, data, "GlobalB.lzc")
            packed = jdlz_literal(packs["chunk enlarged"])
            root = game_dir(base, "jdlz_pack", {"GLOBAL/GlobalB.lzc": packed})
            round_trip(off, b, checks, root, "chunk enlarged, JDLZ", packed,
                       "GlobalB.lzc")

            for magic in (0x34A12, 0x34A11):
                at = [s for s in b.walk(stock) if s.magic == magic and s.size][-1]
                modded = bytearray(packs["chunk appended"])
                modded[at.offset + 8 + 3] ^= 0x5A
                root = game_dir(base, f"career_{magic:x}",
                                {"GLOBAL/GlobalB.lzc": bytes(modded)})
                try:
                    off.apply(root, 1)
                    checks.ok(False, f"a changed career table 0x{magic:X} is refused")
                except off.OfflineRefused as error:
                    checks.ok(f"0x{magic:X}" in str(error)
                              and sorted(p.name for p in (root / "GLOBAL").iterdir())
                              == ["GlobalB.lzc"],
                              f"a changed career table 0x{magic:X} is refused, "
                              "named, nothing written")

            old, new = packs["chunk appended"], packs["chunk changed"]
            root = game_dir(base, "pack_update", {"GLOBAL/GlobalB.lzc": old})
            target = root / "GLOBAL" / "GlobalB.lzc"
            backup = target.with_name(target.name + off.BACKUP_SUFFIX)
            off.apply(root, 21)
            target.write_bytes(new)                  # the player updates the pack
            try:
                off.apply(root, 21)
                checks.ok(False, "a texture pack updated over our output is refused")
            except off.OfflineRefused as error:
                checks.ok(backup.name in str(error) and target.read_bytes() == new
                          and backup.read_bytes() == old,
                          "a texture pack updated over our output is refused, "
                          "naming the backup to delete; nothing written")
            backup.unlink()
            off.apply(root, 21)
            checks.ok(backup.read_bytes() == new and target.read_bytes() != new,
                      "with the old backup deleted, the updated pack is the new "
                      "original")
            off.restore(root)
            checks.ok(target.read_bytes() == new,
                      "restore gives back the updated pack exactly")

            if real_data is not None and not real_is_stock:
                print(f"\nthe game folder's repacked bundle ({real})")
                root = game_dir(base, "real_repack",
                                {"GLOBAL/GlobalB.lzc": real_data})
                round_trip(off, b, checks, root, "repacked GlobalB.lzc",
                           real_data, "GlobalB.lzc")

    print(f"\n{'FAILED: ' + str(checks.failed) if checks.failed else 'all ok'}")
    return 1 if checks.failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

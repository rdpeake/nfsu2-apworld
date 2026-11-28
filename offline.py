from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Callable

if not __package__:
    # Run as a script: this folder is the nfsu2 package, without its __init__.
    if "nfsu2" not in sys.modules:
        _root = Path(__file__).resolve().parent
        _spec = importlib.util.spec_from_file_location("nfsu2", _root / "__init__.py",
                                                       submodule_search_locations=[str(_root)])
        sys.modules["nfsu2"] = importlib.util.module_from_spec(_spec)
    __package__ = "nfsu2"

from .bundle import (CAR_UNLOCK_SECTION, CAREER_SECTION, OFF_RACE_IS_HIDDEN, OFF_RACE_IS_SUV, OFF_RACE_REWARD_TYPE,
                     OFF_RACE_STAGE, OFFER_EMPTY, OFFER_SECTION, PART_UNLOCK_SECTION, POOL_SECTION,
                     REWARD_DDAY, REWARD_REGULAR, REWARD_SPONSOR, REWARD_URL, SPONSOR_SECTION, STAGE_SECTION,
                     CareerBundle, PatchRefused, apply_patch, expand, walk)
from .career import CHOICES, OPTION_GROUPS, RANGES, CareerOptions, PlanError, build_plan, bundle_edits
from .career.planner import car_unlock_races, cosmetic_pools, part_threshold
from .career.writes import patched_records
from .gamedata import PartLevel, WinCounter, game_data
from .installer import ASI_NAME, BUNDLE_DIR, SCRIPTS_DIR, logger, resolve_child, sha256_hex, write_file

# Every table the planner reads or the patch writes; a texture pack touches none of them.
CAREER_TABLES: dict[int, str] = {
    CAREER_SECTION: "career races",
    0x34A12: "career shops",
    0x34A15: "performance parts",
    0x34A16: "showcases",
    STAGE_SECTION: "career stages",
    SPONSOR_SECTION: "sponsors",
    OFFER_SECTION: "showcase offers",
    PART_UNLOCK_SECTION: "part unlocks",
    POOL_SECTION: "career names",
    0x34A1E: "money pickups",
    CAR_UNLOCK_SECTION: "car unlocks",
}

# Per table of the retail bundle, the SHA-256 of each non-empty copy's body, sorted.
STOCK_CAREER: dict[int, tuple[str, ...]] = {
    0x34A11: ("f872a3caf3813db6583f165ea9a6916746ebf05dab3c38aa858cc705169082da", "fd1e5408897608c3072241f7ea4c4d59665444cc524b03e44065a414e128c49f"),
    0x34A12: ("523bc8cfcaab432c01257dd7623dc6bf2370c7b5e8db3584323d4437b14a19dd", "6bf508dad2eafe77f320096a060bc604c8a2d95d039b02e95299acd47082daf6"),
    0x34A15: ("6ad3ca9c3f5f199b22f230a13908d019913c64f8901e695d43ae30b1e57196ab", "6ad3ca9c3f5f199b22f230a13908d019913c64f8901e695d43ae30b1e57196ab"),
    0x34A16: ("fb91a836d9818e5c4da18ac0f47c3b7bc81363c9a3a345cc32f23bc0ab97db43",),
    0x34A18: ("615184c01a625f7a3529ce8875fb9ac0e82f60bdb985b6b58eccd2301662c989", "daed379ce3a46f0646a8716d3ef2cf001e2da582cd4012331cfb1952337776c3"),
    0x34A19: ("423d9ac7f1862c845fc1ffb1d9b5b8adab05681ccab2820b46e93ee4d516b918",),
    0x34A1B: ("b4cfc2e81f7faba703929ad0ea3f4c0206a1c5ce6cd40cea724f7aa4ac9fab0d",),
    0x34A1C: ("c4a2880ab5d648cabdf8b2cf25cf3558c8170763b9ce436a1e38b98a43d8d90e", "c4a2880ab5d648cabdf8b2cf25cf3558c8170763b9ce436a1e38b98a43d8d90e"),
    0x34A1D: ("470655c90706b5730478b0fd05d61b76896d0468499e93a9c2653afe1fb1a484", "574484ec6c0eef43d3bd390a94aab816d10814580c9886109aefd874e5d58764"),
    0x34A1E: ("fa7fd7814ba83ccfa0020c04aed73cb366c43ca285344e05bfd25708dfb8db57",),
    0x34A1F: ("20c490863eb2e63e95a3875c9a78c6fc0bf5471b54b2e938c799b788e38d8b38",),
}

# The engine opens the .lzc name first and expands it only when its first bytes carry a codec tag.
TARGETS = ("GlobalB.lzc", "GLOBALB.BUN")

BACKUP_SUFFIX = ".orig"
STATE_SUFFIX = ".offline.json"
SPOILER_SUFFIX = ".offline-spoiler.txt"

# Options that shape only the Archipelago layer: none changes a byte of the bundle.
AP_ONLY: dict[str, str] = {
    "stage_exit_checks": "decides when race checks are sent",
    "race_sanity": "names the unlock items and checks",
    "per_race_checks": "adds a check per race",
    "perf_sanity": "turns performance parts into checks and items",
    "perf_progressive": "makes the part items progressive",
    "starting_races": "chooses the race unlocks held at the start",
    "drag_part_requirement": "sets the part items logic expects before a drag race",
}

# The game starts the lowest-index race on a shared map pin, and offline there is no chooser.
OFFLINE_FIXED: dict[str, Any] = {"pin_order_safe": True}


def grouped_specs() -> list[tuple[str, list["OptionSpec"]]]:
    specs = {n: s for n, s in option_specs().items() if s.offline}
    out = [(group, [specs.pop(n) for n in names if n in specs])
           for group, names in OPTION_GROUPS.items()]
    out.append(("Other", list(specs.values())))
    return [(group, members) for group, members in out if members]


class OfflineRefused(Exception):
    pass


@dataclass(frozen=True)
class OptionSpec:
    name: str
    kind: str                    # choice / range / toggle / number / text
    default: Any
    values: tuple[Any, ...] = ()  # choice keys, or (lowest, highest)
    offline: bool = True
    note: str = ""

    def describe(self) -> str:
        if self.kind == "choice":
            return ", ".join(self.values)
        if self.kind == "range":
            return f"{self.values[0]}..{self.values[1]}"
        if self.kind == "toggle":
            return "true, false"
        return self.kind

    def menu(self) -> tuple[str, ...]:
        if self.kind == "choice":
            return tuple(self.values)
        if self.kind == "toggle":
            return ("true", "false")
        return ()

    def default_text(self) -> str:
        return str(self.default).lower() if self.kind == "toggle" else str(self.default)

    def parse(self, text: Any) -> Any:
        raw = str(text).strip()
        if self.kind == "choice":
            if raw in self.values:
                return raw
        elif self.kind == "toggle":
            folded = raw.lower()
            if folded in ("true", "on", "yes", "1"):
                return True
            if folded in ("false", "off", "no", "0"):
                return False
        elif self.kind in ("range", "number"):
            try:
                number = int(raw)
            except ValueError:
                number = None
            if number is not None and (self.kind == "number" or
                                       self.values[0] <= number <= self.values[1]):
                return number
        else:
            return raw
        raise OfflineRefused(f"{self.name} is {raw!r}; it takes "
                             f"{self.describe()}.")


def option_specs() -> dict[str, OptionSpec]:
    specs = {}
    for f in fields(CareerOptions):
        default = f.default
        if f.name in CHOICES:
            kind, values = "choice", tuple(CHOICES[f.name])
        elif f.name in RANGES:
            kind, values = "range", tuple(RANGES[f.name])
        elif isinstance(default, bool):
            kind, values = "toggle", ()
        elif isinstance(default, int):
            kind, values = "number", ()
        else:
            kind, values = "text", ()
        offline = f.name not in AP_ONLY and f.name not in OFFLINE_FIXED
        note = (f"Archipelago only: {AP_ONLY[f.name]}" if f.name in AP_ONLY
                else f"fixed offline at {OFFLINE_FIXED[f.name]!r}"
                if f.name in OFFLINE_FIXED else "")
        specs[f.name] = OptionSpec(f.name, kind, OFFLINE_FIXED.get(f.name, default),
                                   values, offline, note)
    return specs


def career_options(values: dict[str, Any] | None = None, *,
                   strict: bool = True) -> tuple[CareerOptions, list[str]]:
    specs = option_specs()
    chosen: dict[str, Any] = {}
    ignored: list[str] = []
    for name, value in (values or {}).items():
        spec = specs.get(name)
        if spec is None:
            if strict:
                raise OfflineRefused(
                    f"There is no option {name!r}. Options: "
                    + ", ".join(n for n, s in specs.items() if s.offline) + ".")
            ignored.append(f"{name}: not a career option")
            continue
        parsed = spec.parse(value)
        if not spec.offline:
            if parsed != spec.default:
                ignored.append(f"{name}: {spec.note or 'fixed offline'}; "
                               f"kept at {spec.default!r}")
            continue
        chosen[name] = parsed
    chosen.update(OFFLINE_FIXED)
    try:
        return CareerOptions(**chosen), ignored
    except PlanError as error:
        raise OfflineRefused(str(error)) from error


def plan_seed(options: CareerOptions, seed: int):
    try:
        plan = build_plan(options, random.Random(seed))
    except PlanError as error:
        raise OfflineRefused(
            f"These options give no finishable career: {error}") from error
    return plan, bundle_edits(plan)


def random_seed() -> int:
    return random.SystemRandom().randrange(1, 2**31)


_REWARD = {REWARD_DDAY: "intro", REWARD_SPONSOR: "sponsor", REWARD_URL: "URL", REWARD_REGULAR: "regular"}


def spoiler_text(seed: int, options: CareerOptions, ignored: list[str], plan, report: list[str]) -> str:
    specs = option_specs()
    lines = ["NFSU2 offline randomiser - spoiler log", "",
             f"seed {seed}", "", "options:"]
    for name, spec in specs.items():
        value = getattr(options, name)
        lines.append(f"  {name}: {value}"
                     + ("" if spec.offline else "   (fixed offline)"
                        if name in OFFLINE_FIXED else
                        "   (Archipelago only; no effect offline)"))
    lines += [f"  note: {n}" for n in ignored]

    records = patched_records(plan)
    table = {r.index: {"index": r.index, "name": r.name, "type": r.type_name, "was": r.stage,
                       "stage": records[r.index][OFF_RACE_STAGE], "reward": records[r.index][OFF_RACE_REWARD_TYPE],
                       "hidden": records[r.index][OFF_RACE_IS_HIDDEN], "suv": records[r.index][OFF_RACE_IS_SUV]}
             for r in game_data().career_events.values()}
    stage_end = {stage: race.index for stage, race in plan.stage_end_by_stage.items()}
    league_last_before_end = {plan.leagues[stage].last.index for stage in stage_end
                              if plan.leagues[stage] and plan.leagues[stage].last.index != stage_end[stage]}

    lines += ["", "stages (each race at the stage it is played in; "
              "* = moved from another stage):",
              "shared map pins: where races share a pin the game starts the "
              "one listed first in the career table; win it and the next "
              "appears there. A race that ends a stage or a league is always the last on its pin."]
    for stage, end in stage_end.items():
        target = plan.requirements[stage].targets
        lines.append("")
        head = f"stage {stage} - ends on {table[end]['name']}"
        if any(target.values()):
            head += (f"; its league's last race opens after {target.get(WinCounter.REGULAR, 0)} "
                     f"regular, {target.get(WinCounter.SPONSOR, 0)} sponsor and "
                     f"{target.get(WinCounter.URL, 0)} URL win(s)")
        lines.append(head)
        here = sorted((r for r in table.values() if r["stage"] == stage),
                      key=lambda r: (r["reward"] != REWARD_REGULAR, r["reward"], r["name"]))
        for race in here:
            tags = [_REWARD.get(race["reward"], str(race["reward"]))]
            if race["hidden"]:
                tags.append("hidden")
            if race["suv"]:
                tags.append("SUV only")
            if race["index"] == end:
                tags.append("STAGE END")
            elif race["index"] in league_last_before_end:
                tags.append("LEAGUE'S LAST RACE, offers the grand final")
            moved = "*" if race["stage"] != race["was"] else " "
            was = f" (was stage {race['was']})" if moved == "*" else ""
            lines.append(f"  {moved} {race['name']:<22} {race['type']:<9} "
                         f"{', '.join(tags)}{was}")

    lines += car_unlock_lines(plan, table)
    lines += part_unlock_lines(plan, options)
    lines += ["", "applied:"] + [f"  {line.strip()}" for line in report]
    return "\n".join(lines) + "\n"


def car_unlock_lines(plan, table: dict[int, dict[str, Any]]) -> list[str]:
    stage = {r["name"]: r["stage"] for r in table.values()}

    def where(race: str | None) -> str:
        return (f"{race} (stage {stage[race]})" if race in stage else
                race or "in the lot from the start")

    out = ["", "cars (win the race and the car is in the car lot; the US "
           "release of the game and every other release read different "
           "columns):"]
    in_lot = []
    races_by_car = car_unlock_races(plan.context.data, plan.leagues, plan.shuffles.car_by_unlock)
    for car, (us, other) in sorted(races_by_car.items()):
        if us == other:
            out.append(f"  {car:<12} {where(us)}")
        else:
            out.append(f"  {car:<12} US: {where(us)}; other regions: {where(other)}")
        if us is None and other is None:
            in_lot.append(f"{car} (every region)")
        elif us is None:
            in_lot.append(f"{car} (US)")
        elif other is None:
            in_lot.append(f"{car} (other regions)")
    out.append("in the car lot from the start, besides the usual starter "
               f"cars: {', '.join(in_lot) or 'none of these'}")
    return out


_COUNTER_WORDS = {WinCounter.REGULAR: "regular", WinCounter.URL: "URL",
                  WinCounter.SPONSOR: "sponsor"}
_COSMETIC_POOLS = (("vinyl", "vinyl groups"), ("body paint", "body paint types"),
                   ("paint colour", "part paint colours"),
                   ("part", "other cosmetic parts"))


def condition_text(level: PartLevel, threshold: int | None) -> str:
    if level.cond == "shop_open":
        name = level.shop_name or f"0x{level.value:08X}"
        opens = game_data().shop.stage_by_hash.get(level.value)
        return f"when shop {name} opens" + (
            f" at stage {opens}" if opens is not None else "")
    if level.counter is not None:
        return (f"at stage {level.stage} after {threshold} "
                f"{_COUNTER_WORDS[level.counter]} win(s)")
    return "from the start"   # every other condition type


def part_outcome(plan, part: int, level: int) -> tuple[str, str]:
    now = plan.shuffles.part_condition(plan.context.data, part, level)
    vanilla = game_data().shop.unlocks[part].levels[level]
    return (condition_text(now, part_threshold(plan.context, plan.requirements, now)
                           if now.counter is not None else None),
            condition_text(vanilla, vanilla.threshold))


def _pretty(name: str) -> str:
    return name.replace("_", " ").capitalize()


def part_unlock_lines(plan, options: CareerOptions) -> list[str]:
    data = game_data()
    out = []
    perf = []
    categories = data.shop.perf.categories
    for cat in categories.values():
        for level in cat.levels:
            now, was = part_outcome(plan, cat.unlock.number, level)
            if now != was:
                perf.append(f"  {cat.display} level {level}: unlocks {now} "
                            f"(was {was})")
    out += ["", f"performance parts ({len(perf)} of "
            f"{sum(len(cat.levels) for cat in categories.values())} levels changed):"]
    out += perf or ["  as in the stock game"]

    now = plan.shuffles.outrun_categories_by_offer
    if now:
        display = {c.unlock.id: c.display for c in categories.values()}
        out += ["", "outrun performance categories (the performance categories "
                "an outrun offer lists):"]
        for offer in data.showcase_offers.values():
            if offer.index not in now:
                continue
            def listed(ids):
                return ", ".join(display.get(i, f"category {i}") for i in ids
                                 if i != OFFER_EMPTY)
            out.append(f"  {offer.name} (stage {offer.stage}, after "
                       f"{offer.threshold} outrun win(s)): "
                       f"{listed(now[offer.index])} "
                       f"(was {listed(offer.reward_ids)})")

    pools = cosmetic_pools(data)
    sections = []
    total = 0
    for pool, title in _COSMETIC_POOLS:
        changed = []
        for part, level in sorted(pools[pool]):
            now, was = part_outcome(plan, part, level)
            if now != was:
                name = _pretty(data.shop.unlocks[part].name)
                changed.append(f"    {name} level {level}: unlocks {now} "
                               f"(was {was})")
        total += len(changed)
        sections += [f"  {title} ({len(changed)} of {len(pools[pool])} "
                     "changed):"] + changed
    out += ["", f"cosmetics ({total} part level(s) changed):"]
    if options.cosmetics_shuffled:
        out.append("  every stage keeps enough visual-rating points within "
                   "reach for its required DVD shoots.")
    out += sections if total else ["  as in the stock game"]
    return out


@dataclass
class Paths:
    folder: Path
    target: Path

    @property
    def backup(self) -> Path:
        return self.target.with_name(self.target.name + BACKUP_SUFFIX)

    @property
    def state(self) -> Path:
        return self.target.with_name(self.target.name + STATE_SUFFIX)

    @property
    def spoiler(self) -> Path:
        return self.target.with_name(self.target.name + SPOILER_SUFFIX)


def locate(game_dir: Path) -> Paths:
    game_dir = Path(game_dir)
    folder = resolve_child(game_dir, BUNDLE_DIR)
    if folder is None or not folder.is_dir():
        raise OfflineRefused(
            f"No {BUNDLE_DIR} folder in {game_dir}. Point this at the folder "
            "that holds SPEED2.EXE. Nothing was written.")
    for name in TARGETS:
        target = resolve_child(folder, name)
        if target is not None and target.is_file():
            return Paths(folder, target)
    raise OfflineRefused(
        f"Neither {' nor '.join(TARGETS)} is in {folder}. Nothing was written.")


def career_fingerprint(plain: bytes) -> dict[int, tuple[str, ...]]:
    found: dict[int, list[str]] = {magic: [] for magic in CAREER_TABLES}
    for section in walk(plain):
        if section.magic in found and section.size:
            body = plain[section.offset + 8:section.offset + 8 + section.size]
            found[section.magic].append(sha256_hex(body))
    return {magic: tuple(sorted(digests)) for magic, digests in found.items()}


def check_base(data: bytes, name: str) -> tuple[bytes | None, str]:
    try:
        plain = expand(data, name=name)
        CareerBundle(plain, name=name)
    except PatchRefused as error:
        return None, str(error)
    found = career_fingerprint(plain)
    differ = [magic for magic in CAREER_TABLES
              if found.get(magic) != STOCK_CAREER.get(magic)]
    if differ:
        return None, (
            f"{name} does not carry the stock career: "
            + ", ".join(f"section 0x{m:X} ({CAREER_TABLES[m]})" for m in differ)
            + (" differs" if len(differ) == 1 else " differ")
            + " from the game's own. Another career mod has changed it, and "
            "this randomiser plans from the stock career tables, so nothing "
            "was written. Texture packs and other changes outside the career "
            "tables are fine; remove the career mod (or put back the bundle "
            "it replaced) and apply again.")
    return plain, ""


def _read_state(paths: Paths) -> dict[str, Any]:
    try:
        return json.loads(paths.state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ap_mod_installed(game_dir: Path) -> Path | None:
    scripts = resolve_child(Path(game_dir), SCRIPTS_DIR)
    return resolve_child(scripts, ASI_NAME) if scripts is not None else None


@dataclass
class Result:
    wrote: bool
    seed: int | None
    paths: Paths
    messages: list[str] = field(default_factory=list)


def apply(game_dir: Path, seed: int | None = None,
          values: dict[str, Any] | None = None, *, strict: bool = True) -> Result:
    seed = random_seed() if seed is None else int(seed)
    options, ignored = career_options(values, strict=strict)
    paths = locate(game_dir)
    current = paths.target.read_bytes()
    state = _read_state(paths)

    if paths.backup.exists():
        original = paths.backup.read_bytes()
        source, problem = check_base(original, paths.backup.name)
        if source is None:
            raise OfflineRefused(problem)
        if sha256_hex(current) != state.get("written_sha256") and current != original:
            if check_base(current, paths.target.name)[0] is not None:
                raise OfflineRefused(
                    f"{paths.target} has been replaced since this tool last "
                    "wrote it (an updated texture pack, or a game repair?), and "
                    f"{paths.backup.name} holds the file from before. "
                    "Randomising from that backup would undo the change, so "
                    "nothing was written. If the current file is the one to "
                    f"keep, delete {paths.backup.name} and apply again: the "
                    "current file becomes the new original. To go back to the "
                    "backup instead, run restore.")
            raise OfflineRefused(
                f"{paths.target} has changed since this tool last wrote it "
                "(another mod, or a game update?), so it was left alone. Run "
                "restore to put the original back, or remove "
                f"{paths.backup.name} if the current file is the one to keep. "
                "Nothing was written.")
    else:
        original = current
        source, problem = check_base(original, paths.target.name)
        if source is None:
            if state:
                raise OfflineRefused(
                    f"{paths.target} was written by this tool, but its backup "
                    f"{paths.backup.name} is missing, so the original cannot "
                    "be recovered from here. Restore the game's own file "
                    "(verify or reinstall the game) and apply again. Nothing "
                    "was written.")
            raise OfflineRefused(problem)

    plan, edits = plan_seed(options, seed)
    try:
        patched, report = apply_patch(source, edits, name=paths.target.name)
    except PatchRefused as error:
        raise OfflineRefused(str(error)) from error

    result = Result(False, seed, paths)
    if not paths.backup.exists():
        with paths.backup.open("xb") as handle:      # never overwritten
            handle.write(original)
            handle.flush()
            os.fsync(handle.fileno())
        logger.info("Backed up %s to %s.", paths.target.name, paths.backup.name)
        result.wrote = True
    if write_file(paths.target, patched, keep_existing=False):
        logger.info("Wrote the randomised career to %s.", paths.target)
        result.wrote = True
    else:
        logger.info("%s already holds this seed.", paths.target)
    spoiler = spoiler_text(seed, options, ignored, plan, report)
    result.wrote |= write_file(paths.spoiler, spoiler.encode("utf-8"),
                               keep_existing=False)
    chosen = {f.name: getattr(options, f.name) for f in fields(options)}
    written_state = {"tool": "nfsu2 offline", "seed": seed, "options": chosen,
              "target": paths.target.name, "written_sha256": sha256_hex(patched),
              "original_sha256": sha256_hex(original)}
    write_file(paths.state, (json.dumps(written_state, indent=1) + "\n").encode("utf-8"),
           keep_existing=False)
    logger.info("Offline seed %d applied to %s; spoiler log in %s.", seed,
                paths.target.name, paths.spoiler.name)

    result.messages += [f"note: {n}" for n in ignored]
    result.messages += [
        f"Seed {seed} applied to {paths.target}.",
        f"Spoiler log: {paths.spoiler}",
        f"The original is kept as {paths.backup.name}; 'restore' puts it back.",
        "Start a NEW career profile for this seed, and restart the game if it "
        "is running: the career tables are read when the game starts.",
    ]
    if (mod := ap_mod_installed(game_dir)) is not None:
        result.messages.append(
            f"The Archipelago mod is installed ({mod}). It opens a login window "
            "when the game starts: choose 'Play unmodified' for offline play, "
            "or remove the mod.")
    return result


def restore(game_dir: Path) -> Result:
    paths = locate(game_dir)
    result = Result(False, None, paths)
    if not paths.backup.exists():
        current = paths.target.read_bytes()
        if check_base(current, paths.target.name)[0] is not None:
            result.messages.append(f"{paths.target} is already the original; "
                                   "nothing to restore.")
            return result
        raise OfflineRefused(
            f"There is no {paths.backup.name} beside {paths.target}, so there "
            "is nothing to restore from. Verify or reinstall the game to get "
            "its own file back.")
    original = paths.backup.read_bytes()
    if write_file(paths.target, original, keep_existing=False):
        result.wrote = True
        logger.info("Restored %s from %s.", paths.target, paths.backup.name)
    paths.state.unlink(missing_ok=True)
    result.messages.append(
        f"{paths.target} is the original again (kept {paths.backup.name}). "
        "Career profiles made on a randomised seed may not play correctly on "
        "the original career.")
    return result


def _parser(prog: str = "offline") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        description="NFSU2 offline randomiser: randomise the career in your "
                    "own game files, with no Archipelago server or mod.",
        epilog="Needs Python 3.10 or later. Works over texture packs; refuses "
               "a bundle whose career tables another mod has changed.")
    commands = parser.add_subparsers(dest="command", required=True)
    apply_cmd = commands.add_parser(
        "apply", help="randomise the career (backs the original up first)")
    apply_cmd.add_argument("--game", required=True, type=Path,
                           help="the game folder (holding SPEED2.EXE)")
    apply_cmd.add_argument("--seed", type=int,
                           help="the seed (default: a random one)")
    apply_cmd.add_argument("--option", action="append", default=[],
                           metavar="KEY=VALUE",
                           help="an option; repeatable (see 'options')")
    restore_cmd = commands.add_parser("restore",
                                      help="put the original career back")
    restore_cmd.add_argument("--game", required=True, type=Path,
                             help="the game folder (holding SPEED2.EXE)")
    commands.add_parser("options", help="list the options and their values")
    return parser


def options_text() -> str:
    lines = ["Options (KEY=VALUE for --option; default in brackets):", ""]
    specs = option_specs()
    for spec in specs.values():
        if spec.offline:
            lines.append(f"  {spec.name:<24} {spec.describe()}  [{spec.default}]")
    lines += ["", "Archipelago only (no effect offline, held at the default):"]
    for spec in specs.values():
        if not spec.offline and spec.name in AP_ONLY:
            lines.append(f"  {spec.name:<24} {spec.note}")
    lines += ["", "Fixed offline:"]
    for spec in specs.values():
        if spec.name in OFFLINE_FIXED:
            lines.append(f"  {spec.name:<24} {spec.note}")
    return "\n".join(lines)


def main(argv: list[str] | None = None,
         out: Callable[[str], None] = print, *, prog: str = "offline") -> int:
    args = _parser(prog).parse_args(argv)
    try:
        if args.command == "options":
            out(options_text())
            return 0
        if args.command == "restore":
            result = restore(args.game)
        else:
            values = {}
            for item in args.option:
                if "=" not in item:
                    raise OfflineRefused(f"--option {item!r} is not KEY=VALUE.")
                key, value = item.split("=", 1)
                values[key.strip()] = value.strip()
            result = apply(args.game, args.seed, values)
    except OfflineRefused as error:
        out(f"refused: {error}")
        return 1
    for message in result.messages:
        out(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

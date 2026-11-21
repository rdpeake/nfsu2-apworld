#!/usr/bin/env python3
"""Check that the career planner runs without Archipelago, and that its bundle
edits apply.

    python3 tools/plan_selftest.py        # exits 0 when every case holds
    python3 tools/plan_selftest.py GLOBALB.BUN   # also apply to a real bundle,
                                                 # read only, and read it back
    python3 tools/plan_selftest.py --sample-seed 7 --sample-size 60
                                          # another random sample of option sets

It loads this directory as the package `nfsu2` WITHOUT running its
`__init__.py` (which registers the Archipelago world), refuses every import
of an Archipelago module, then plans careers for several option sets and
seeds and applies `career.bundle_edits` to a bundle built here from the
shipped data tables. That bundle holds only the facts `data/` already ships
(record names, hashes, stages, opponent counts, the part and car unlock
rows), laid out as the game lays them out; it is not the game's file.

`load_package` is also how an offline tool imports the planner.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib
import importlib.abc
import importlib.util
import json
import random
import re
import struct
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent

#: the Archipelago core's top-level modules; the planner may import none
ARCHIPELAGO = frozenset({"BaseClasses", "Options", "worlds", "Utils", "settings",
                         "NetUtils", "Fill", "Generate", "Main", "entrance_rando"})


class RefuseArchipelago(importlib.abc.MetaPathFinder):
    """Fails any import of an Archipelago module, wherever it is on disk."""

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ARCHIPELAGO:
            raise ImportError(f"the career planner imported {name!r}, which is "
                              f"Archipelago's")
        return None


def load_package(root: Path = ROOT, name: str = "nfsu2") -> ModuleType:
    """Register the apworld directory as package `name` without executing its
    `__init__.py`, so `name.career` and the modules it uses import alone."""
    spec = importlib.util.spec_from_file_location(
        name, root / "__init__.py", submodule_search_locations=[str(root)])
    package = importlib.util.module_from_spec(spec)
    sys.modules[name] = package
    return package


def section(magic: int, body: bytes) -> bytes:
    return struct.pack("<II", magic, len(body)) + body


def bundle_from_tables(data, b) -> bytes:
    """A bundle carrying the career tables the patch edits, filled from the
    data tables."""
    pool = bytearray(b"\0")
    records = bytearray()
    for event in data.career_events.values():
        record = bytearray(b.CAREER_STRIDE)
        struct.pack_into("<H", record, b.OFF_RACE_NAME, len(pool))
        pool += event.name.encode("ascii") + b"\0"
        struct.pack_into("<I", record, b.OFF_RACE_HASH, event.id)
        struct.pack_into("<b", record, b.OFF_RACE_STAGE, event.stage)
        record[b.OFF_RACE_COND_TYPE] = event.cond_type
        struct.pack_into("<I", record, b.OFF_RACE_COND_VALUE, event.cond_value)
        record[b.OFF_RACE_IS_SUV] = event.is_suv
        record[b.OFF_RACE_REWARD_TYPE] = event.reward
        record[b.OFF_RACE_IS_HIDDEN] = event.is_hidden
        for leg, laps in enumerate(event.laps):
            record[b.OFF_RACE_LAPS[leg]] = laps
        struct.pack_into("<i", record, b.OFF_RACE_PAYOUT, 1000)
        record[b.OPPONENT_COUNT] = len(event.opponent_multipliers)
        for opponent, multiplier in enumerate(event.opponent_multipliers):
            at = b.OPPONENT_BASE + opponent * b.OPPONENT_STRIDE
            record[at + b.OFF_STATS_MULTIPLIER] = multiplier
        records += record

    stages = bytearray(b.STAGE_STRIDE * (max(s.row for s in data.career.stages) + 1))

    parts = bytearray()
    for part in data.shop.unlocks.values():
        entry = bytearray(b.PART_UNLOCK_STRIDE)
        struct.pack_into("<I", entry, 0, part.id)
        for number, level in part.levels.items():
            at = b.PART_VALUE_OFFSETS[number]
            struct.pack_into("<I", entry, at - 4, (number << 8) | level.cond_type)
            struct.pack_into("<I", entry, at, level.value)
        parts += entry

    by_name = data.races.by_name
    cars = b"".join(struct.pack("<3I", c.hash, *(by_name[name].id if name else 0 for name in c.unlock_races))
                    for c in data.cars.unlocks)
    sponsors = b"".join(struct.pack("<HH12x", 0, 900) for _ in range(8))
    offers = bytearray()
    for offer in data.showcase_offers.values():
        entry = bytearray(b.OFFER_STRIDE)
        entry[b.OFFER_REWARD_KIND] = offer.reward_kind
        ids = list(offer.reward_ids) + [0xFF] * 3
        entry[b.OFFER_REWARD_IDS[0]:b.OFFER_REWARD_IDS[-1] + 1] = bytes(ids[:3])
        offers += entry

    return (section(b.NESTED | 0x1234, section(b.CAREER_SECTION, bytes(records))
                    + section(b.POOL_SECTION, bytes(pool)))
            + section(b.STAGE_SECTION, bytes(stages))
            + section(b.PART_UNLOCK_SECTION, bytes(parts))
            + section(b.CAR_UNLOCK_SECTION, cars)
            + section(b.SPONSOR_SECTION, sponsors)
            + section(b.OFFER_SECTION, bytes(offers)))


OPTION_SETS = {
    "defaults": {},
    "full shuffle": dict(race_order="full", hidden_races="unhidden",
                         perf_sanity="per_car",
                         url_races="shuffled", stage_requirement="match_seed",
                         stage_advance_races=60),
    "league, offline": dict(url_races="shuffled", hidden_races="vanilla",
                            sponsor_races="all_plain", pin_order_safe=True),
    "every shuffle": dict(car_shuffle="on", perf_part_shuffle="on",
                          cosmetic_shuffle="on", suv_races="vanilla",
                          url_races="shuffled", stage_requirement="match_seed"),
    "shuffles, any car": dict(car_shuffle="on", perf_part_shuffle="on",
                              cosmetic_shuffle="on", race_order="full",
                              stage_advance_races=50),
    "vanilla order": dict(race_order="vanilla", sponsor_races="all_plain",
                          suv_races="vanilla", perf_sanity="off",
                          race_sanity="full", stage_exit_checks="missable",
                          race_payout_multiplier=3),
}
SEEDS = (1, 2, 3)

#: the random sample of option sets the invariants are checked over; each set
#: is planned with every SAMPLE_SEEDS seed
SAMPLE_SEED = 1
SAMPLE_SIZE = 30
SAMPLE_SEEDS = (11, 12)

#: every check `invariant_problems` makes, in the order it reports them
INVARIANTS = ("stage ends offered", "shared pins", "sponsor slots 1..k",
              "sponsor races at sponsor stages", "URL leagues", "grand final ungated",
              "targets enforced", "part thresholds", "perf parts",
              "car unlocks on league races", "SUV races", "SUVs ownable",
              "required DVDs", "win targets")


#: (OPTION_SETS label, seed) -> the digest of that plan (`plan_digest`). The
#: planner draws in a fixed order, so any change to what or when it draws
#: changes these; a FAIL line prints the new digest to pin once the change
#: is meant.
PLAN_DIGESTS = {
    ("defaults", 1): "b035e58aeab4fe3b",
    ("full shuffle", 1): "98f347efba494eab",
    ("full shuffle", 2): "2d8c01dc4be22ee2",
    ("league, offline", 1): "56bfc809fbd6de61",
    ("every shuffle", 1): "7e3abcb1f66b8041",
    ("shuffles, any car", 1): "b1541f7cb30dd8d8",
    ("vanilla order", 1): "f34968e7616c7ab9",
}


class Checks:
    def __init__(self) -> None:
        self.failed = 0

    def ok(self, condition: bool, what: str) -> None:
        print(("  ok   " if condition else "  FAIL ") + what)
        self.failed += not condition


def table_rows(b, data: bytes, magic: int, stride: int) -> list[bytes]:
    """The rows of the largest copy of a table."""
    bundle = b.CareerBundle(data, name="check")
    base, rows = max(bundle.tables(magic, stride, "table"), key=lambda t: t[1])
    return [data[base + r * stride:base + (r + 1) * stride] for r in range(rows)]


def check_shuffles(data, b, plan, edits, out: bytes, checks: Checks,
                   seed: int) -> None:
    """Read the shuffles back out of the patched bundle: every car-unlock row
    names the car the plan put there, every part level carries the type and
    value the plan gave it, the outrun performance categories are a reordering, and with a
    shuffle off its table is untouched."""
    import importlib
    parts_module = importlib.import_module("nfsu2.career.planner")
    moves = importlib.import_module("nfsu2.career.writes").part_unlock_writes(plan)[1]
    shuffles = plan.shuffles
    cars = table_rows(b, out, b.CAR_UNLOCK_SECTION, b.CAR_UNLOCK_STRIDE)
    hashes = {c.key: c.hash for c in data.cars.unlocks}
    names = [struct.unpack_from("<I", row, b.CAR_UNLOCK_NAME_OFFSET)[0]
             for row in cars]
    want = [hashes[k] for k in shuffles.car_by_unlock]
    moved = sum(k != c.key for k, c in zip(shuffles.car_by_unlock, data.cars.unlocks))
    if plan.context.options.cars_shuffled or moved:
        checks.ok(names == want and sorted(names) == sorted(hashes.values())
                  and moved > 0,
                  f"seed {seed}: {moved} cars on new car-unlock rows, read back")
    parts = table_rows(b, out, b.PART_UNLOCK_SECTION, b.PART_UNLOCK_STRIDE)
    bad = []
    for part_number, part in data.shop.unlocks.items():
        for level in (1, 2, 3):
            cond = shuffles.part_condition(data, part_number, level)
            kind = parts[part_number][b.PART_TYPE_OFFSETS[level]]
            value = struct.unpack_from("<I", parts[part_number], b.PART_VALUE_OFFSETS[level])[0]
            expect = cond.value
            if cond.cond_type in b.PART_COUNTER_TYPES:
                expect &= 0xFFFF0000
                value &= 0xFFFF0000
            if (kind, value) != (cond.cond_type, expect) \
                    or parts[part_number][b.PART_TYPE_OFFSETS[level] + 1] != level:
                bad.append((part.id, level))
    if shuffles.condition_source_by_level:
        checks.ok(not bad and moves,
                  f"seed {seed}: {len(moves)} part conditions "
                  f"moved, every level read back {bad[:3] or ''}")
    else:
        checks.ok(not bad, f"seed {seed}: no part condition moved")
    offers = table_rows(b, out, b.OFFER_SECTION, b.OFFER_STRIDE)
    perf = sorted(i for row in offers if row[b.OFFER_REWARD_KIND] == 2
                  for i in row[0x15:0x18] if i != 0xFF)
    order = [list(row[0x15:0x18]) for row in offers]
    vanilla = [(list(o.reward_ids) + [0xFF] * 3)[:3]
               for o in data.showcase_offers.values()]
    if plan.context.options.perf_conditions_shuffled:
        checks.ok(perf == list(range(1, 10)) and order != vanilla,
                  f"seed {seed}: the outrun performance categories are reordered")
    if plan.context.options.cosmetics_shuffled:
        layout = (plan.context, plan.requirements, shuffles.cosmetic_condition_source_by_level)
        checks.ok(not parts_module.stages_short_of_visual_rating(*layout),
                  f"seed {seed}: every stage's required DVDs stay reachable "
                  f"({[data.visual_rating.stars(parts_module.visual_points(*layout, s)) for s in (2, 3, 4, 5)]})")
    if not plan.context.options.shuffles_on:
        extra = {"car_names", "name_offset"} & set(edits["car_unlocks"]) \
            or "conditions" in edits["part_unlocks"] or "showcase_offers" in edits
        checks.ok(not extra and order == vanilla,
                  f"seed {seed}: no shuffle block in the edits, offers untouched")


def check_league(data, b, plan, out: bytes, checks: Checks, seed: int) -> None:
    """Read the URL leagues back out of the patched bundle: per stage the
    rungs (URL-class, kind 3, at the stage, vanilla count) and the final
    (URL-class, kind 4, at the stage, url_wins = the rungs), and the grand
    final's +0x10 naming the stage-5 final. Under `url_races: vanilla` the
    vanilla league is left as it is."""
    patched = b.CareerBundle(out, name="check")

    def field(index: int, offset: int, size: int = 1) -> int:
        at = patched._record(index) + offset
        return int.from_bytes(out[at:at + size], "little", signed=offset == 0x37)

    ending = data.career.grand_final
    prereq = field(ending.index, 0x10, 4)
    if not plan.context.options.url_shuffled:
        checks.ok(prereq == ending.cond_value
                  and all(field(r.index, 0x34) == 2 for r in data.races.url),
                  f"seed {seed}: the vanilla URL league, unchanged")
        return
    bad = []
    for stage in data.career.league_stages:
        vanilla = data.career.stages[stage].league.rungs
        rungs = plan.leagues[stage].rungs
        last = plan.leagues[stage].last
        if len(rungs) != len(vanilla):
            bad.append(f"stage {stage}: {len(rungs)} rungs")
        for race, _ in rungs:
            if (field(race.index, 0x34), field(race.index, 0x0C),
                    field(race.index, 0x37)) != (2, 3, stage):
                bad.append(race.name)
        i = last.index
        if (field(i, 0x34), field(i, 0x0C), field(i, 0x37)) != (2, 4, stage) \
                or field(i, 0x10, 4) >> 24 != len(rungs):
            bad.append(last.name)
    vanilla_ok = all(field(r.index, 0x34) in (1, 3)
                     or r.index in plan.leagues.stage_by_drawn_league_last for r in data.races.url)
    checks.ok(not bad and vanilla_ok and prereq == plan.leagues[5].last.id,
              f"seed {seed}: the URL leagues read back, S5_CIRCUIT_36 waits for "
              f"{plan.leagues[5].last.name} {bad[:3] or ''}")


def league_replay_problems(data, plan) -> list[str]:
    """Each stage's URL league as the planned writes leave the bundle: the
    vanilla number of rungs, all URL-class kind 3 at the stage and opening by
    the regular_wins target; one URL-capable final on top, URL-class kind 4
    waiting for exactly the rungs; no other URL-class record there; no league
    race hidden, SUV-only or a sponsor race. Stages 2-4 end on their final,
    S5_CIRCUIT_36 waits for stage 5's, and under a drawn league every vanilla
    URL race but a seed URL final is ordinary."""
    from nfsu2.bundle import (OFF_RACE_COND_TYPE, OFF_RACE_COND_VALUE,
                              OFF_RACE_IS_HIDDEN, OFF_RACE_IS_SUV,
                              OFF_RACE_REWARD_TYPE, OFF_RACE_STAGE)
    from nfsu2.career.writes import patched_records
    from nfsu2.gamedata import WinCounter
    problems: list[str] = []
    rec = patched_records(plan)
    n_stages = len(data.career.stages)
    for stage in range(1, n_stages):
        league = plan.leagues[stage]
        ladder = [*league.rungs, (league.last, None)]
        rungs = [race for race, rung in ladder if rung is not None]
        tops = [race for race, rung in ladder if rung is None]
        want = len(data.career.stages[stage].league.rungs)
        if len(rungs) != want:
            problems.append(f"stage {stage}'s league has {len(rungs)} rungs; "
                            f"the vanilla ladder has {want}")
        if len(tops) != 1:
            problems.append(f"stage {stage}'s league has {len(tops)} finals")
            continue
        final = tops[0]
        f = rec[final.index]
        if not final.url_capable:
            problems.append(f"stage {stage}'s final {final.name} cannot "
                            f"complete in URL mode")
        if f[OFF_RACE_REWARD_TYPE] != 2 or f[OFF_RACE_COND_TYPE] != 4:
            problems.append(f"stage {stage}'s final {final.name} is reward "
                            f"{f[OFF_RACE_REWARD_TYPE]} kind "
                            f"{f[OFF_RACE_COND_TYPE]}, not URL-class kind 4")
        if f[OFF_RACE_STAGE] != stage:
            problems.append(f"stage {stage}'s final {final.name} is at "
                            f"stage {f[OFF_RACE_STAGE]}")
        target = plan.requirements[stage].targets
        packed_url = (f[OFF_RACE_COND_VALUE] >> 24) & 0xFF
        if not target[WinCounter.URL] == packed_url == len(rungs):
            problems.append(f"stage {stage}'s final {final.name} waits for "
                            f"{packed_url} URL wins (target "
                            f"{target[WinCounter.URL]}) and the stage has "
                            f"{len(rungs)} rungs below it")
        if final.index in {r.index for r in rungs}:
            problems.append(f"stage {stage}'s final {final.name} is one of "
                            f"its own rungs")
        for race in rungs:
            r = rec[race.index]
            if (r[OFF_RACE_REWARD_TYPE] != 2 or r[OFF_RACE_COND_TYPE] != 3
                    or r[OFF_RACE_STAGE] != stage):
                problems.append(f"stage {stage}'s rung {race.name} is "
                                f"reward {r[OFF_RACE_REWARD_TYPE]} kind "
                                f"{r[OFF_RACE_COND_TYPE]} at stage "
                                f"{r[OFF_RACE_STAGE]}")
            if not race.url_capable:
                problems.append(f"stage {stage}'s rung {race.name} is not "
                                f"URL-capable")
            if (r[OFF_RACE_COND_VALUE] >> 16) & 0xFFFF > target[WinCounter.REGULAR]:
                problems.append(f"stage {stage}'s rung {race.name} opens "
                                f"after the regular_wins target")
        for race in [*rungs, final]:
            r = rec[race.index]
            if r[OFF_RACE_IS_HIDDEN] or r[OFF_RACE_IS_SUV]:
                problems.append(f"stage {stage}'s league race {race.name} "
                                f"is hidden or SUV-only")
            if race.index in plan.placement.sponsor_slots:
                problems.append(f"stage {stage}'s league race {race.name} "
                                f"is a sponsor race")
        url_here = {i for i, r in rec.items()
                    if r[OFF_RACE_STAGE] == stage and r[OFF_RACE_REWARD_TYPE] == 2}
        league = {race.index for race, _ in ladder}
        if url_here != league:
            names = sorted(e.name for e in data.career_events.values()
                           if e.index in url_here ^ league)
            problems.append(f"stage {stage}'s URL-class records differ from "
                            f"its league: {names[:4]}")
        if 2 <= stage < n_stages - 1:
            end = plan.changed_stage_ends.get(stage, data.career.stages[stage].league.last)
            if end is None or end.index != final.index:
                problems.append(f"stage {stage} does not end on its final "
                                f"{final.name}")
        if stage == n_stages - 1:
            e = rec[data.career.grand_final.index]
            if e[OFF_RACE_COND_TYPE] != 0 or e[OFF_RACE_COND_VALUE] != final.id:
                problems.append(f"S5_CIRCUIT_36 waits for kind "
                                f"{e[OFF_RACE_COND_TYPE]} value "
                                f"0x{e[OFF_RACE_COND_VALUE]:08X}, not stage 5's "
                                f"final {final.name}")
            if (e[OFF_RACE_STAGE] != stage or e[OFF_RACE_REWARD_TYPE] != 3
                    or e[OFF_RACE_IS_HIDDEN]):
                problems.append("S5_CIRCUIT_36 is moved, re-classed or hidden")
    if plan.context.options.url_shuffled:
        for race in data.races.url:
            r = rec[race.index]
            if race.index in plan.leagues.stage_by_drawn_league_last:
                continue
            if r[OFF_RACE_REWARD_TYPE] not in (1, 3) or r[OFF_RACE_COND_TYPE] == 3:
                problems.append(f"vanilla URL race {race.name} is still "
                                f"URL-class")
    return problems


def sponsor_slot_shortfalls(data, plan) -> list[tuple[int, str, int]]:
    """Holding sponsor slots 1..k leaves every sponsor at least k of its own
    races, whichever one the player signs: (stage, sponsor, k) where not."""
    sponsor_slots = plan.placement.sponsor_slots
    short = []
    for stage, spon in ((s.number, s.sponsors) for s in data.career.stages if s.sponsors):
        chosen: dict[int, list] = {}
        for index in sorted(sponsor_slots):
            if plan.placement.stage_by_index[index] == stage:
                race = plan.item_race_by_index[index]
                chosen.setdefault(race.sponsor_category, []).append(race)
        if not chosen:
            continue
        for s in spon:
            seen: dict[int, int] = {}
            mine = []
            for cat in s.offers_categories:
                k = seen.get(cat, 0)
                seen[cat] = k + 1
                if cat in chosen and k < len(chosen[cat]):
                    mine.append(chosen[cat][k].index)
            for k in range(data.career.sponsor_race_slots):
                opened = sum(1 for i in mine
                             if i in sponsor_slots and sponsor_slots[i].slot <= k)
                if opened < k + 1:
                    short.append((stage, s.name, k + 1))
    return short


def invariant_problems(data, plan) -> dict[str, list[str]]:
    """The soft-lock and crash invariants a generated plan must hold, each
    named, with what breaks it. Generation does not re-check them; this
    selftest does, over the fixed option sets and a seeded random sample."""
    from nfsu2 import ids
    from nfsu2.bundle import (COND_KIND_TARGETS, OFF_RACE_COND_TYPE, OFF_RACE_COND_VALUE,
                              OFF_RACE_IS_HIDDEN, OFF_RACE_STAGE)
    from nfsu2.gamedata import COUNTER_CAP, WinCounter
    planner = importlib.import_module("nfsu2.career.planner")
    writes = importlib.import_module("nfsu2.career.writes")
    career = data.career
    terms = plan.context.terms
    options = plan.context.options
    stage_of = plan.placement.stage_by_index
    sponsor_slots = plan.placement.sponsor_slots
    records = writes.patched_records(plan)
    found: dict[str, list[str]] = {}

    def problem(check: str, what: str) -> None:
        found.setdefault(check, []).append(what)

    ends_by_stage = {stage.number: planner.stage_ends(career, stage.number, plan.leagues[stage.number].last)
                     for stage in career.stages}
    for stage, ends in ends_by_stage.items():
        for end in ends:
            record = records[end.index]
            if record[OFF_RACE_STAGE] != stage or record[OFF_RACE_IS_HIDDEN] or end.index in sponsor_slots:
                problem("stage ends offered", f"stage {stage}'s end {end.name} is at stage {record[OFF_RACE_STAGE]}, "
                                              f"hidden {record[OFF_RACE_IS_HIDDEN]}, sponsor {end.index in sponsor_slots}")

    if options.pin_order_safe:
        top = pin_top(data, plan)
        for stage, ends in ends_by_stage.items():
            for end in ends:
                if top[(stage, end.marker)] != end.index:
                    problem("shared pins", f"stage {stage}'s end {end.name} waits behind record "
                                           f"{top[(stage, end.marker)]} on its pin")

    for stage, sponsor, k in sponsor_slot_shortfalls(data, plan):
        problem("sponsor slots 1..k", f"stage {stage}: slots 1..{k} open fewer than {k} of {sponsor}'s races")
    for index, slot in sponsor_slots.items():
        if not career.stages[slot.stage].sponsors:
            problem("sponsor races at sponsor stages", f"record {index} is a sponsor race at sponsorless stage {slot.stage}")

    for line in league_replay_problems(data, plan):
        problem("URL leagues", line)

    grand_final = career.grand_final
    stage_writes = {w["record"] for w in plan.career_writes if w["offset"] == OFF_RACE_STAGE}
    if grand_final.index in plan.item_race_by_index or grand_final.index in stage_writes \
            or grand_final.index in dict(plan.race_unlock_items):
        problem("grand final ungated", f"{grand_final.name} has an unlock item or a stage write")
    if options.per_race_checks and grand_final.index not in plan.unlocks.checks_without_item:
        problem("grand final ungated", f"{grand_final.name} has no check of its own")

    for stage in career.stages[1:]:
        number = stage.number
        targets = plan.requirements[number].targets
        last = plan.leagues[number].last
        record = records[last.index]
        if record[OFF_RACE_COND_TYPE] != COND_KIND_TARGETS \
                or record[OFF_RACE_COND_VALUE] != writes.targets_value(number, targets):
            problem("targets enforced", f"stage {number}'s {last.name} does not wait for its targets {targets}")
        sponsor_target = targets[WinCounter.SPONSOR]
        slot_names = {ids.sponsor_slot_name(number, k) for k in range(career.sponsor_race_slots)}
        held = plan.stage_required_items[number] & slot_names
        want = {ids.sponsor_slot_name(number, k) for k in range(sponsor_target)}
        if sponsor_target > career.sponsor_race_slots or held != want:
            problem("targets enforced", f"stage {number} requires sponsor slot items {sorted(held)} for "
                                        f"{sponsor_target} sponsor wins")

    part_values, part_conditions = writes.part_unlock_writes(plan)
    for write in part_values:
        level = data.shop.unlocks[write["row"]].levels[write["level"]]
        if level.stage and write["value"] & 0xFFFF > plan.requirements[level.stage].targets[level.counter]:
            problem("part thresholds", f"part {write['id']} level {write['level']} waits beyond stage "
                                       f"{level.stage}'s target")
    for write in part_conditions:
        source = plan.shuffles.part_condition(data, write["row"], write["level"])
        if source.counter is not None and source.stage \
                and write["value"] & 0xFFFF > plan.requirements[source.stage].targets[source.counter]:
            problem("part thresholds", f"moved part {write['id']} level {write['level']} waits beyond stage "
                                       f"{source.stage}'s target")
    for part in plan.perf.parts:
        cond = plan.shuffles.perf_condition(data, part.category, part.level)
        if cond.counter is None or part.id in plan.perf.missable:
            continue
        target = plan.requirements[cond.stage].targets[cond.counter]
        if planner.part_threshold(plan.context, plan.requirements, cond) > target:
            problem("perf parts", f"perf part {part.text} is not missable and waits beyond stage {cond.stage}'s target")

    league_names = {race.name for league in plan.leagues.by_stage.values() for race, _ in league}
    for car, races in planner.car_unlock_races(data, plan.leagues, plan.shuffles.car_by_unlock).items():
        for name in races:
            if name is not None and name not in league_names:
                problem("car unlocks on league races", f"car {car} unlocks on {name}, no league race this seed")

    for race in plan.item_races:
        if terms[race.index].needs_suv and (stage_of[race.index] < data.cars.suv_stage
                                            or race.index in plan.leagues.stage_by_league_last):
            problem("SUV races", f"SUV race {race.name} is at stage {stage_of[race.index]} or ends a stage")
    if sorted(plan.shuffles.car_by_unlock) != sorted(c.key for c in data.cars.unlocks):
        problem("SUVs ownable", "the car unlocks do not name each gated car once")
    if not options.suv_any_car:
        for unlock, key in enumerate(plan.shuffles.car_by_unlock):
            if key in data.cars.suv_keys and unlock not in data.cars.suv_stage_unlocks:
                problem("SUVs ownable", f"SUV {key} is on car unlock {unlock}, not won by the SUV stage")

    for stage, have, need in planner.stages_short_of_visual_rating(plan.context, plan.requirements,
                                                                  plan.shuffles.cosmetic_condition_source_by_level):
        problem("required DVDs", f"stage {stage}'s required DVDs need {need:g} stars and get {have:.2f}")

    caps = {**COUNTER_CAP, WinCounter.SPONSOR: career.sponsor_race_slots}
    for stage, requirements in plan.requirements.items():
        rungs = plan.leagues[stage].rungs
        over = [counter.value for counter, n in requirements.targets.items() if not 0 <= n <= min(caps[counter], 0xFF)]
        if over or requirements.targets[WinCounter.REGULAR] > requirements.regular_win_checks:
            problem("win targets", f"stage {stage}: targets {over or requirements.targets} exceed the supply or the cap")
        if stage and requirements.targets[WinCounter.URL] != len(rungs):
            problem("win targets", f"stage {stage}: url target {requirements.targets[WinCounter.URL]} for {len(rungs)} rungs")
        if any(n > requirements.targets[WinCounter.REGULAR] for n in requirements.rung_thresholds.values()):
            problem("win targets", f"stage {stage}: a URL rung opens beyond the regular target")
    return found


def sampled_option_sets(career, sample_seed: int, size: int) -> list[dict]:
    """`size` option sets, each option drawn at random from what it takes."""
    rng = random.Random(sample_seed)
    sets = []
    for _ in range(size):
        values = {}
        for option in dataclasses.fields(career.CareerOptions):
            if option.name in career.CHOICES:
                values[option.name] = rng.choice(career.CHOICES[option.name])
            elif option.name in career.RANGES:
                values[option.name] = rng.randint(*career.RANGES[option.name])
            elif isinstance(option.default, bool):
                values[option.name] = rng.random() < 0.5
        sets.append(values)
    return sets


def random_sample(career, data, checks: Checks, sample_seed: int, size: int) -> None:
    print(f"\nrandom sample: {size} option sets x seeds {SAMPLE_SEEDS}, sample seed {sample_seed}")
    broken: dict[str, list[str]] = {}
    planned = 0
    refused = []
    for values in sampled_option_sets(career, sample_seed, size):
        for seed in SAMPLE_SEEDS:
            try:
                plan = career.build_plan(career.CareerOptions(**values), random.Random(seed))
            except career.PlanError as error:
                refused.append(f"{values} seed {seed}: {error}")
                continue
            planned += 1
            for check, problems in invariant_problems(data, plan).items():
                broken.setdefault(check, []).append(f"{values} seed {seed}: {problems[0]}")
    for check in INVARIANTS:
        checks.ok(check not in broken, f"{check}: holds in {planned} plans {broken.get(check, [''])[0]}")
    unknown = sorted(set(broken) - set(INVARIANTS))
    checks.ok(not unknown, f"every check is reported {unknown or ''}")
    bugs = [line for line in refused if "bug" in line]
    checks.ok(planned and not bugs, f"{len(refused)} option sets refused, none as a world bug {bugs[:1] or ''}")


def shared_pins(career, data, checks: Checks) -> None:
    """`pin_order_safe`: the vanilla layout satisfies it, so turning it on
    leaves a vanilla-order plan as it was; on shuffled layouts every stage's
    stage-ending races are the top of their stage on their pin."""
    print("\nshared pins (pin_order_safe)")
    planner = importlib.import_module("nfsu2.career.planner")
    for values in (dict(race_order="vanilla"),
                   dict(race_order="vanilla", hidden_races="vanilla",
                        suv_races="vanilla"),
                   dict(race_order="vanilla", sponsor_races="all_plain",
                        hidden_races="unhidden", url_races="shuffled")):
        same = all(
            career.bundle_edits(career.build_plan(
                career.CareerOptions(**values), random.Random(seed)))
            == career.bundle_edits(career.build_plan(
                career.CareerOptions(pin_order_safe=True, **values),
                random.Random(seed)))
            for seed in SEEDS)
        checks.ok(same, f"{values}: the flag changes nothing")
    for order in ("shuffled", "full"):
        held = True
        for seed in range(12):
            plan = career.build_plan(career.CareerOptions(
                race_order=order, url_races="shuffled", pin_order_safe=True),
                random.Random(seed))
            top = pin_top(data, plan)
            for stage, league in plan.leagues.by_stage.items():
                for c in planner.stage_ends(data.career, stage, league.last):
                    held &= top[(stage, c.marker)] == c.index
        checks.ok(held, f"{order}: 12 seeds, every stage-ending race tops its pin")


def shuffles_apart(career, checks: Checks) -> None:
    """The shuffles draw from their own generators: a seed's car and outrun
    category shuffles stay put whatever the race options draw before them."""
    print("\nshuffles draw apart")
    for values in (OPTION_SETS["every shuffle"], OPTION_SETS["shuffles, any car"]):
        same = True
        for seed in SEEDS:
            shuffles = []
            for race_order, url_races in (("shuffled", "vanilla"), ("full", "shuffled")):
                options = career.CareerOptions(**{**values, "race_order": race_order, "url_races": url_races})
                shuffles.append(career.build_plan(options, random.Random(seed)).shuffles)
            same &= len({(s.car_by_unlock, tuple(sorted(s.outrun_categories_by_offer.items()))) for s in shuffles}) == 1
        checks.ok(same, f"{values}: the same car and outrun category shuffles under any race order")


def pin_top(data, plan) -> dict[tuple[int, int], int]:
    """(stage, marker) -> the highest record index played there in this
    seed: an item race at its dealt stage, a URL rung at its league stage,
    any other record at its vanilla stage."""
    rung_stage = {race.index: stage for stage, league in plan.leagues.drawn.items() for race, _ in league.rungs}
    top: dict[tuple[int, int], int] = {}
    for race in data.career_events.values():
        index = race.index
        stage = plan.placement.stage_by_index.get(index, rung_stage.get(index, race.stage))
        key = (stage, race.marker)
        top[key] = max(top.get(key, -1), index)
    return top


def plan_digest(career, tracker, options, seed: int) -> str:
    """A digest of what a plan writes: every race's stage, the bundle edits
    and the tracker block."""
    plan = career.build_plan(options, random.Random(seed))
    written = {"stage_of": plan.placement.stage_by_index,
               "edits": career.bundle_edits(plan),
               "tracker": tracker.tracker_block(plan)}
    text = json.dumps(written, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def pinned_plans(career, tracker, checks: Checks) -> None:
    print("\npinned plans")
    for (label, seed), want in PLAN_DIGESTS.items():
        options = career.CareerOptions(**OPTION_SETS[label])
        got = plan_digest(career, tracker, options, seed)
        checks.ok(got == want, f"{label}, seed {seed}: plan {got}, pinned {want}")


def real_bundle(career, b, path: Path, checks: Checks) -> None:
    """Apply every option set to a real GLOBALB (read only) and read the
    shuffles and the URL leagues back."""
    data = importlib.import_module("nfsu2.gamedata").game_data()
    source = b.expand(path.read_bytes(), name=path.name)
    print(f"\nreal bundle {path}")
    for label, values in OPTION_SETS.items():
        plan = career.build_plan(career.CareerOptions(**values), random.Random(7))
        edits = career.bundle_edits(plan)
        try:
            out, _ = b.apply_patch(source, {"patch_version": 1, **edits},
                                   name=path.name)
        except b.PatchRefused as error:
            checks.ok(False, f"{label}: applies ({error})")
            continue
        checks.ok(len(out) == len(source), f"{label}: applies")
        check_shuffles(data, b, plan, edits, out, checks, 7)
        check_league(data, b, plan, out, checks, 7)


# Fitted points (part_unlocks.json visual_rating_points) and the stars the game showed for them.
STAR_OBSERVATIONS = (
    (0, 0.0),        # no visual part fitted
    (50, 0.10),      # Underglow Neon RED alone
    (275, 0.55),     # HUD, underglow, nitrous purge, trunk audio level 1
    (500, 1.00),     # the stage-2 set: HUD, tint, underglow, lights, exhaust, rim, skirt, gloss, decal
    (1940, 3.88),    # the stage-5 set before graphics, bought one by one from none
)


def visual_rating_observations(data, checks: Checks) -> None:
    for points, shown in STAR_OBSERVATIONS:
        got = data.visual_rating.stars(points)
        checks.ok(abs(got - shown) < 0.005, f"{points} visual points: {got:.2f} stars, the game showed {shown:.2f}")
    top_stars, top_points = data.visual_rating.bands[-1]
    checks.ok(data.visual_rating.stars(top_points + 10000) == top_stars, f"past {top_points} points: {top_stars} stars")


def main() -> int:
    args = sys.argv[1:]
    sample_seed = SAMPLE_SEED
    sample_size = SAMPLE_SIZE
    bundles = []
    while args:
        arg = args.pop(0)
        if arg == "--sample-seed":
            sample_seed = int(args.pop(0))
        elif arg == "--sample-size":
            sample_size = int(args.pop(0))
        else:
            bundles.append(Path(arg))
    sys.meta_path.insert(0, RefuseArchipelago())
    load_package()
    career = importlib.import_module("nfsu2.career")
    data = importlib.import_module("nfsu2.gamedata").game_data()
    b = importlib.import_module("nfsu2.bundle")
    tracker = importlib.import_module("nfsu2.career.writes")
    from nfsu2.career.writes import CRC_COLUMNS, patched_columns

    checks = Checks()
    print("imports")
    loaded = sorted(n for n in sys.modules if n.split(".")[0] in ARCHIPELAGO)
    checks.ok(not loaded, f"no Archipelago module loaded {loaded or ''}")

    print("\nvisual rating")
    visual_rating_observations(data, checks)
    print("\noptions")
    try:
        career.CareerOptions(race_order="sideways")
    except career.PlanError:
        checks.ok(True, "an unknown choice is refused")
    else:
        checks.ok(False, "an unknown choice is refused")

    source = bundle_from_tables(data, b)
    for label, values in OPTION_SETS.items():
        options = career.CareerOptions(**values)
        print(f"\n{label}")
        outputs = set()
        for seed in SEEDS:
            plan = career.build_plan(options, random.Random(seed))
            again = career.build_plan(options, random.Random(seed))
            edits = career.bundle_edits(plan)
            checks.ok(edits == career.bundle_edits(again),
                      f"seed {seed}: the same seed plans the same edits")
            block = tracker.tracker_block(plan)
            checks.ok(block == tracker.tracker_block(again)
                      and json.loads(json.dumps(block)) == block,
                      f"seed {seed}: the same seed plans the same tracker block, "
                      f"{len(json.dumps(block, separators=(',', ':')))} bytes of JSON")
            payload = {"patch_version": 1, **edits}
            try:
                out, _ = b.apply_patch(source, payload, name="from-tables")
            except b.PatchRefused as error:
                checks.ok(False, f"seed {seed}: applies ({error})")
                continue
            outputs.add(out)
            patched = b.CareerBundle(out, name="from-tables")
            stages = all(patched.race_stage(i) == t for i, t in plan.placement.stage_by_index.items())
            columns = patched_columns(plan)
            crc = all(bytes(out[patched._record(i) + offset]
                            for offset in CRC_COLUMNS) == want
                      for i, want in columns.items())
            checks.ok(stages and crc and len(out) == len(source),
                      f"seed {seed}: applies; {len(plan.item_races)} item "
                      f"races at their stages, the CRC columns as planned")
            check_shuffles(data, b, plan, edits, out, checks, seed)
            check_league(data, b, plan, out, checks, seed)
            problems = invariant_problems(data, plan)
            checks.ok(not problems, f"seed {seed}: every invariant holds "
                                    f"{next(iter(problems.items()), '')}")
        if not options.vanilla_order:
            checks.ok(len(outputs) == len(SEEDS),
                      f"{len(SEEDS)} seeds give {len(outputs)} different bundles")

    print("\nhidden races")
    for seed in SEEDS:
        plans = {key: career.build_plan(career.CareerOptions(hidden_races=key),
                                        random.Random(seed))
                 for key in ("not_ap", "vanilla")}
        checks.ok(career.bundle_edits(plans["not_ap"])
                  == career.bundle_edits(plans["vanilla"])
                  and set(plans["not_ap"].unlocks.checks_without_item) == {data.career.grand_final.index}
                  and len(plans["vanilla"].unlocks.checks_without_item)
                  == len(data.races.hidden) + 1,
                  f"seed {seed}: not_ap and vanilla write the same bundle; "
                  f"only vanilla has hidden checks")

    shared_pins(career, data, checks)
    shuffles_apart(career, checks)
    random_sample(career, data, checks, sample_seed, sample_size)
    pinned_plans(career, tracker, checks)

    for path in bundles:
        real_bundle(career, b, path, checks)

    print(f"\n{'FAILED: ' + str(checks.failed) if checks.failed else 'all ok'}")
    return 1 if checks.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

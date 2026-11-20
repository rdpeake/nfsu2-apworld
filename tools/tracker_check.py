#!/usr/bin/env python3
"""Check that Universal Tracker's yaml-less regeneration rebuilds the room's
career from slot data alone.

    python3 tools/tracker_check.py --ap-core DIR   # exits 0 when every case holds

Per option set and seed it generates one slot (the steps through `pre_fill`)
and takes its `fill_slot_data` through JSON, as the server sends it. It then
generates again the way Universal Tracker does: default options, another
multiworld seed, `generation_is_fake`, the slot data as `re_gen_passthrough`,
the steps through `generate_basic`. The regenerated world must give the same
`tracker` block and the same slot data, must treat the items the room lists
as not progression (`tracker.not_progression`) as such, and must refuse a
tracker block that differs from the one it plans, or slot data without one.
Each stage's league and the sponsors' offers in the block are the plan's, and
`explain_rule` answers a finale, a URL win and a sponsor race slot by name.
Universal Tracker's out-of-logic item ("Drag Parts Waived") must be in no
seed, and held, must lift a stage short of only drag parts into reach.

Core: --ap-core DIR, else NFSU2_AP_CORE, is an Archipelago checkout whose
worlds/nfsu2 resolves to THIS apworld (the directory above this file);
--ap-pylibs DIR, else NFSU2_AP_PYLIBS, optional, holds the core's
requirements (golden.py's options).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path

import golden

ROOT = Path(__file__).resolve().parent.parent

GAME = "Need for Speed Underground 2"
REAL_STEPS = ("generate_early", "create_regions", "create_items", "set_rules",
              "connect_entrances", "generate_basic", "pre_fill")
TRACKER_STEPS = ("generate_early", "create_regions", "create_items", "set_rules",
                 "connect_entrances", "generate_basic")

OPTION_SETS = {
    "defaults": {},
    "every shuffle": dict(car_shuffle="on", perf_part_shuffle="on",
                          cosmetic_shuffle="on", suv_races="vanilla",
                          url_races="shuffled", stage_requirement="match_seed"),
    "shuffles, per car, full order": dict(car_shuffle="on", perf_part_shuffle="on",
                                          cosmetic_shuffle="on", race_order="full",
                                          perf_sanity="per_car", url_races="shuffled",
                                          hidden_races="unhidden",
                                          stage_advance_races=60),
    "vanilla order, missable": dict(race_order="vanilla", sponsor_races="all_plain",
                                    suv_races="vanilla", perf_sanity="off",
                                    race_sanity="full", stage_exit_checks="missable"),
    "hidden checks, missable": dict(hidden_races="vanilla", url_races="shuffled",
                                    stage_exit_checks="missable"),
}
SEEDS = (1, 2)


def load_core(core: Path, pylibs: str):
    if not (core / "worlds" / "nfsu2").resolve() == ROOT:
        raise SystemExit(f"{core}/worlds/nfsu2 does not resolve to {ROOT}; point "
                         f"--ap-core at a core whose worlds/nfsu2 is this checkout.")
    sys.path[:0] = [str(core)] + ([pylibs] if pylibs else [])
    os.chdir(core)
    from Options import OptionError
    from test.general import setup_multiworld
    from worlds import AutoWorld
    return setup_multiworld, OptionError, AutoWorld


def generate(core, options: dict, seed: int, steps: tuple[str, ...],
             room: dict | None = None):
    """A one-player multiworld of this game through `steps`."""
    setup_multiworld, _, AutoWorld = core
    multiworld = setup_multiworld(AutoWorld.AutoWorldRegister.world_types[GAME], (), seed, options)
    if room is not None:
        multiworld.generation_is_fake = True
        multiworld.re_gen_passthrough = {GAME: room}
    from worlds.generic.Rules import exclusion_rules
    for step in steps:
        AutoWorld.call_all(multiworld, step)
        if step == "set_rules":
            exclusion_rules(multiworld, 1, multiworld.worlds[1].options.exclude_locations.value)
    return multiworld.worlds[1]


def refused(core, room: dict) -> str | None:
    """The sentence a regeneration from `room` is refused with, or None."""
    OptionError = core[1]
    try:
        generate(core, {}, 99, ("generate_early",), room)
    except OptionError as error:
        return str(error)
    return None


def league_and_offers(world, room: dict, seed: int, ok) -> None:
    """The tracker block's leagues and sponsor offers are the plan's, and survive JSON."""
    plan = world.plan
    tracker = room["tracker"]
    url_wins = sys.modules[f"{type(world).__module__}.gamedata"].WinCounter.URL
    ok(json.loads(json.dumps(world.tracker)) == world.tracker,
       f"seed {seed}: the tracker block is the same after a JSON round trip")
    leagues_right = True
    for stage, tracked in tracker["stages"].items():
        league = plan.leagues[int(stage)]
        requirements = plan.requirements[int(stage)]
        thresholds = [threshold for _, threshold in tracked["league"]]
        leagues_right &= ({race_index for race_index, _ in tracked["league"]} == {race.index for race, _ in league}
                          and tracked["league"][-1] == [league.last.index, None]
                          and len(tracked["league"]) - 1 == requirements.targets[url_wins]
                          and thresholds[:-1] == list(requirements.url_rung_thresholds)
                          and all(requirements.rung_thresholds[race_index] == threshold
                                  for race_index, threshold in tracked["league"][:-1]))
    ok(leagues_right, f"seed {seed}: every stage's league lists its races by the wins they open at, the last race last, "
                      f"one entry per URL win the stage requires before it")
    offers = tracker.get("sponsor_offers", {})
    lowest: dict[int, tuple[int, int]] = {}
    for stage, stage_offers in offers.items():
        for offer in stage_offers:
            for slot, race_index in enumerate(offer["races"]):
                seen = lowest.get(race_index, (int(stage), slot))
                lowest[race_index] = (int(stage), min(slot, seen[1]))
    signed = {offer["hash"] for stage_offers in offers.values() for offer in stage_offers}
    sponsors = {sponsor.hash for stage in plan.context.data.career.stages if int(stage.number) in map(int, offers)
                for sponsor in stage.sponsors}
    ok(lowest == {race_index: (slot.stage, slot.slot) for race_index, slot in plan.placement.sponsor_slots.items()}
       and signed == sponsors
       and ("sponsor_offers" in tracker) == (not plan.context.options.sponsor_all_plain),
       f"seed {seed}: every sponsor's offers list each sponsor race at its stage, its lowest slot the plan's "
       f"({len(signed)} sponsors)")


def explained(world, ok, seed: int) -> None:
    """explain_rule answers a finale, a URL win and a sponsor race slot by name, in any case."""
    from BaseClasses import CollectionState
    state = CollectionState(world.multiworld)
    names = [location.name for location in world.multiworld.get_locations(1) if location.address is not None]
    wanted = [next((n for n in names if n.endswith("Finale")), None),
              next((n for n in names if " URL Win " in n), None),
              next((n for n in names if n.startswith("Sponsor Race ")), None)]
    answers = {n: world.explain_rule(n.upper(), state) for n in wanted if n is not None}
    ok(len(answers) > 0 and all(parts and parts[0]["text"] == f"{n} needs:" for n, parts in answers.items()),
       f"seed {seed}: explain_rule answers {', '.join(answers)}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    golden.add_core_arguments(parser)
    core = load_core(*golden.core_paths(parser.parse_args(argv)))
    failed = 0

    def ok(condition: bool, what: str) -> None:
        nonlocal failed
        print(("  ok   " if condition else "  FAIL ") + what)
        failed += not condition

    for label, options in OPTION_SETS.items():
        print(f"\n{label}")
        for seed in SEEDS:
            world = generate(core, options, seed, REAL_STEPS)
            room = json.loads(json.dumps(world.fill_slot_data()))
            size = len(json.dumps({k: room[k] for k in ("plan_seed", "options", "tracker")},
                                  separators=(",", ":")))
            again = generate(core, {}, seed + 1000, TRACKER_STEPS, room)
            ok(json.loads(json.dumps(again.tracker)) == room["tracker"],
               f"seed {seed}: the regenerated tracker block is the room's "
               f"({size} bytes of tracker keys)")
            ok(json.loads(json.dumps(again.fill_slot_data())) == room,
               f"seed {seed}: the regenerated slot data is the room's")
            url_wins = {location.address for location in again.multiworld.get_locations(1) if " URL Win " in location.name}
            ok(again.location_id_to_alias.keys() == {int(k) for k in room["tracker"]["races"]} | url_wins,
               f"seed {seed}: every race check and every URL win check has an alias")
            league_and_offers(world, room, seed, ok)
            explained(again, ok, seed)

    room = json.loads(json.dumps(generate(core, {}, 1, ("generate_early",)).fill_slot_data()))
    print("\nthe room's item classifications")
    world = generate(core, {}, 1, ("generate_early",))
    name = next(n for n in dict.fromkeys(world.plan.unlocks.item_by_index.values())
                if world.create_item(n).advancement)
    demoted = copy.deepcopy(room)
    demoted["tracker"]["not_progression"] = [world.item_name_to_id[name]]
    again = generate(core, {}, 1001, TRACKER_STEPS, demoted)
    ok(not again.create_item(name).advancement
       and again.tracker["not_progression"] == demoted["tracker"]["not_progression"]
       and json.loads(json.dumps(again.fill_slot_data())) == demoted,
       f"{name}, not progression in the room, is not progression in the regenerated world")
    missable = generate(core, OPTION_SETS["vanilla order, missable"], 1, REAL_STEPS)
    codes = missable.tracker.get("not_progression", [])
    ok(len(codes) > 0 and codes == sys.modules[f"{type(missable).__module__}.items"].not_progression(missable),
       f"vanilla order, missable: {len(codes)} items not progression, every one listed")

    print("\nout of logic: drag parts waived")
    world = generate(core, dict(drag_part_requirement=100), 1, REAL_STEPS)
    multiworld = world.multiworld
    waived = world.glitches_item_name
    placed = [item.name for item in multiworld.itempool + multiworld.precollected_items[1]]
    ok(waived not in world.item_name_to_id and waived not in placed,
       f"{waived} has no id and is neither in the item pool nor starting inventory")
    from BaseClasses import CollectionState
    drag = set(world.plan.perf.drag_counted_items)
    events = [location for location in multiworld.get_locations(1) if location.address is None]
    checks = [location for location in multiworld.get_locations(1) if location.address is not None]
    strict = CollectionState(multiworld)
    for item in multiworld.itempool:
        if item.name not in drag:
            strict.collect(item, True)
    strict.sweep_for_advancements(locations=events)
    ids = sys.modules[f"{type(world).__module__}.ids"]
    stage_region = sys.modules[f"{type(world).__module__}.regions"].stage_region
    stage = next(stage for stage in range(1, 6) if not world.get_location(ids.cleared_event(stage)).can_reach(strict))
    short = world.get_location(ids.cleared_event(stage))
    glitched = strict.copy()
    glitched.collect(world.create_item(waived), True)
    glitched.sweep_for_advancements(locations=events)
    beyond = [location.name for location in checks
              if location.parent_region is world.get_region(stage_region(stage + 1))
              and location.can_reach(glitched) and not location.can_reach(strict)]
    ok(short.can_reach(glitched) and len(beyond) > 0,
       f"every item but the drag parts: {short.name} is out of logic, not in it, and so are "
       f"{len(beyond)} Stage {stage + 1} checks")
    full = strict.copy()
    for item in multiworld.itempool:
        if item.name in drag:
            full.collect(item, True)
    full.sweep_for_advancements(locations=events)
    ok(short.can_reach(full), f"with the drag parts too, {short.name} is in logic")

    print("\nrefusals")
    tampered = copy.deepcopy(room)
    tampered["tracker"]["stages"]["1"]["regular"][0] += 1
    sentence = refused(core, tampered)
    ok(sentence is not None and "different career" in sentence,
       f"a tracker block the apworld does not plan: {sentence}")
    tampered = copy.deepcopy(room)
    tampered["tracker"]["stages"]["2"]["league"].reverse()
    sentence = refused(core, tampered)
    ok(sentence is not None and "different career" in sentence,
       f"a league the apworld does not plan: {sentence}")
    stale = {k: v for k, v in room.items() if k not in ("plan_seed", "options", "tracker")}
    sentence = refused(core, stale)
    ok(sentence is not None and "without tracker support" in sentence,
       f"slot data without a tracker block: {sentence}")
    unlisted = json.loads(json.dumps(missable.fill_slot_data()))
    del unlisted["tracker"]["not_progression"]
    sentence = refused(core, unlisted)
    ok(sentence is not None and "different career" in sentence,
       f"a room that lists fewer non-progression items than the apworld makes: {sentence}")

    print(f"\n{'FAILED: ' + str(failed) if failed else 'all ok'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

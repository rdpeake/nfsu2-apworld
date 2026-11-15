from __future__ import annotations

import hashlib
import json
import os
import zipfile
from typing import TYPE_CHECKING, Any

from Options import Choice, OptionError
from worlds.Files import APPatch

from . import ids
from .bundle import PARK_STAGE, UNLOCK_TABLE_VERSION, unlock_content_crc
from .gamedata import WinCounter, game_data
from .career.writes import bundle_edits, free_check_name_rows, patched_columns, race_name_rows, outrun_category_writes
from .installer import BUNDLE_STEM, SEED_STEM
from .items import not_progression
from .options import NFSU2Options

if TYPE_CHECKING:
    from . import NFSU2World

# The game side refuses any other value.
SLOT_DATA_VERSION = 3
PATCH_VERSION = 1


class NFSU2Patch(APPatch):
    game = ids.GAME
    patch_file_ending = ".apnfsu2"
    procedure = "custom"

    def __init__(self, *args: Any, payload: dict[str, Any] | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.payload = payload or {}

    def write_contents(self, opened_zipfile: zipfile.ZipFile) -> None:
        super().write_contents(opened_zipfile)
        opened_zipfile.writestr("patch.json", json.dumps(self.payload, indent=1), compress_type=zipfile.ZIP_DEFLATED)


def seed_hash(world: NFSU2World) -> str:
    plan = world.plan
    facts = {**seed_facts(world),
             "stage_advance_races": world.options.stage_advance_races.value,
             "race_tiers": {str(r.index): plan.placement.stage_by_index[r.index] for r in plan.item_races}}
    if plan.context.options.shuffles_on:
        facts["shuffles"] = {
            "cars": list(plan.shuffles.car_by_unlock),
            "parts": sorted([*dest, *src] for dest, src in plan.shuffles.condition_source_by_level.items()),
            "outruns": [[w["row"], w["offset"], w["value"]] for w in outrun_category_writes(plan)],
        }
    one_lap = [[w["record"], w["offset"]] for w in plan.career_writes if w.get("role") == "one_lap"]
    if one_lap:
        facts["one_lap"] = one_lap
    return hashlib.sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def save_leaf(world: NFSU2World) -> str:
    safe = "".join(c if c.isalnum() else "_" for c in world.player_name)[:24]
    return f"{safe}_{seed_hash(world)[:8]}"


def seed_facts(world: NFSU2World) -> dict[str, Any]:
    options = world.options
    return {
        "version": SLOT_DATA_VERSION,
        "race_order": options.race_order.current_key,
        "race_sanity": options.race_sanity.current_key,
        "required_stages": options.required_stages.value,
        "perf_sanity": options.perf_sanity.current_key,
        "per_race_checks": int(options.per_race_checks.value),
        "perf_progressive": int(options.perf_progressive.value),
        "hidden_races": options.hidden_races.current_key,
        "cash_item_amount": game_data().cash_pickup_unit * options.cash_filler_multiplier.value,
        "race_payout_multiplier": options.race_payout_multiplier.value,
        "park_tier": PARK_STAGE,
        "stage_goals": {str(s): r.index for s, r in sorted(world.plan.changed_stage_ends.items())},
    }


def fill_slot_data(world: NFSU2World) -> dict[str, Any]:
    options = {}
    for name in NFSU2Options.__annotations__:
        option = getattr(world.options, name)
        options[name] = option.current_key if isinstance(option, Choice) else option.value
    return {
        **seed_facts(world),
        "seed_hash": seed_hash(world),
        "save_leaf": save_leaf(world),
        "content_crc": unlock_content_crc(world.plan.race_unlock_items, patched_columns(world.plan)),
        "id_scheme": ids.scheme(),
        "stage_exit_checks": world.options.stage_exit_checks.current_key,
        "plan_seed": world.plan_seed,
        "options": options,
        "tracker": world.tracker,
    }


def perf_location_labels(world: NFSU2World) -> list[tuple[int, str, str]]:
    plan = world.plan
    if not plan.perf.parts:
        return []
    base = ids.scheme()["location_base"]
    names = [name for part in plan.perf.parts
             for name in [ids.part_location_name(part, slot) for slot in ids.part_slots(plan.perf.garage_slots)]]
    out = []
    for name in names:
        try:
            location = world.multiworld.get_location(name, world.player)
        except KeyError:
            continue
        item = location.item
        if item is None or location.address is None:
            continue
        player = "" if item.player == world.player else world.multiworld.player_name[item.player]
        out.append((location.address - base, item.name, player))
    return sorted(out)


def patch_payload(world: NFSU2World) -> dict[str, Any]:
    plan = world.plan
    edits = bundle_edits(plan)
    leaf_hash = seed_hash(world)
    return {
        "patch_version": PATCH_VERSION,
        "game": NFSU2Patch.game,
        "seed_hash": leaf_hash,
        "save_leaf": save_leaf(world),
        "race_sanity": world.options.race_sanity.current_key,
        "bundle": {
            "logical_name": BUNDLE_STEM,
            "output_name": f"{SEED_STEM}{leaf_hash[:8].upper()}",
        },
        "career": edits["career"],
        "unlock_table": {
            "version": UNLOCK_TABLE_VERSION,
            "item_base": ids.item_base(),
            "rows": [list(race_unlock) for race_unlock in plan.race_unlock_items],
            "names": {str(offset): name for offset, name in sorted(
                {ids.item_name_to_id()[name] - ids.item_base(): name
                 for name in plan.unlocks.item_by_index.values()}.items())},
            "labels": [list(label) for label in perf_location_labels(world)],
            "races": [list(race_name) for race_name in race_name_rows(plan)],
            "ungated": [list(free_check) for free_check in free_check_name_rows(plan)],
        },
        "stage_settings": edits["stage_settings"],
        "car_unlocks": edits["car_unlocks"],
        "payouts": edits["payouts"],
        "part_unlocks": edits["part_unlocks"],
        "opponents": edits["opponents"],
        **({"showcase_offers": edits["showcase_offers"]} if "showcase_offers" in edits else {}),
    }


def generate_output(world: NFSU2World, output_directory: str) -> None:
    name = f"{world.multiworld.get_out_file_name_base(world.player)}{NFSU2Patch.patch_file_ending}"
    container = NFSU2Patch(path=os.path.join(output_directory, name), player=world.player,
                           player_name=world.player_name, payload=patch_payload(world))
    container.write()


def room_slot_data(world: NFSU2World) -> dict[str, Any] | None:
    return getattr(world.multiworld, "re_gen_passthrough", {}).get(world.game)


def take_room_options(world: NFSU2World, room: dict[str, Any]) -> None:
    if "plan_seed" not in room or "tracker" not in room:
        raise OptionError(
            "NFSU2: this room was generated by a Need for Speed Underground 2 "
            "apworld without tracker support, so its career cannot be "
            "rebuilt from slot data.")
    world.plan_seed = int(room["plan_seed"])
    for key, value in room["options"].items():
        option = getattr(world.options, key, None)
        if option is not None:
            setattr(world.options, key, option.from_any(value))


def check_room_tracker(world: NFSU2World, room: dict[str, Any]) -> None:
    planned = {key: value for key, value in room["tracker"].items() if key != "not_progression"}
    room_codes = room["tracker"].get("not_progression", [])
    # Universal Tracker never runs pre_fill, which finalises not_progression: the room's may only be larger.
    if json.loads(json.dumps(world.tracker)) != planned or not set(not_progression(world)) <= set(room_codes):
        raise OptionError(
            "NFSU2: this Need for Speed Underground 2 apworld plans a "
            "different career from the room's; install the apworld "
            "version the room was generated with.")
    for code in room_codes:
        name = world.item_id_to_name[code]
        if world.create_item(name).advancement:
            world.demoted_items[name] = "demoted in the room"
    if room_codes:
        world.tracker["not_progression"] = list(room_codes)


# Each race check's race and where it is; each URL win check's league race, the n-th by the wins it opens at.
def location_aliases(world: NFSU2World) -> dict[int, str]:
    data = game_data()
    location_ids = ids.location_name_to_id()

    def place(race_index: int) -> str:
        race = data.career_events[race_index]
        return f"{race.name} in {race.region.name}" if race.region is not None else race.name

    out = {int(location): place(race_index) for location, race_index in world.tracker["races"].items()}
    for stage, tracked in world.tracker["stages"].items():
        for n, (race_index, threshold) in enumerate(tracked["league"][:world.plan.leagues[int(stage)].url_win_checks], 1):
            opens = "the league's last race" if threshold is None else f"opens at {threshold} race wins"
            out[location_ids[ids.win_name(int(stage), WinCounter.URL, n)]] = f"{place(race_index)}, {opens}"
    return out

from __future__ import annotations

from typing import Any

from .. import ids
from ..bundle import (CAR_UNLOCK_NAME_OFFSET, CAR_UNLOCK_RACE_OFFSETS, CAR_UNLOCK_SECTION, CAR_UNLOCK_STRIDE,
                      CAREER_SECTION, CAREER_STRIDE, COND_KIND_COUNTER, COND_KIND_NONE, COND_KIND_TARGETS,
                      OFF_RACE_COND_TYPE, OFF_RACE_COND_VALUE, OFF_RACE_IS_HIDDEN, OFF_RACE_IS_SUV, OFF_RACE_LAPS,
                      OFF_RACE_PAYOUT, OFF_RACE_REWARD_TYPE, OFF_RACE_STAGE, OFF_SPONSOR_PAYOUT, OFF_STAGE_GOAL,
                      OFF_STATS_MULTIPLIER, OFFER_REWARD_IDS, OFFER_REWARD_KIND, OFFER_REWARD_PERF, OFFER_SECTION,
                      OFFER_STRIDE, OPPONENT_BASE, OPPONENT_STRIDE, PART_TYPE_OFFSETS, PART_UNLOCK_SECTION,
                      PART_UNLOCK_STRIDE, PART_VALUE_OFFSETS, REWARD_REGULAR, REWARD_SPONSOR, REWARD_URL,
                      SPONSOR_SECTION, SPONSOR_STRIDE, STAGE_SECTION, STAGE_STRIDE)
from ..gamedata import Race, WinCounter
from .model import CareerPlan
from .planner import part_threshold

CRC_COLUMNS = (OFF_RACE_STAGE, OFF_RACE_REWARD_TYPE, OFF_RACE_IS_SUV, OFF_RACE_IS_HIDDEN)


def counter_value(stage: int, regular_wins: int) -> int:
    return ((regular_wins & 0xFFFF) << 16) | (stage & 0xFF)


def targets_value(stage: int, targets: dict[WinCounter, int]) -> int:
    return (((targets[WinCounter.URL] & 0xFF) << 24) | ((targets[WinCounter.SPONSOR] & 0xFF) << 16)
            | ((targets[WinCounter.REGULAR] & 0xFF) << 8) | (stage & 0xFF))


def record_write(race: Race, offset: int, value: int, role: str | None = None, size: int | None = None,
                 **extra: Any) -> dict[str, Any]:
    write: dict[str, Any] = {"record": race.index, "offset": offset, "value": value}
    if size is not None:
        write["size"] = size
    write["name"] = race.name
    if role is not None:
        write["role"] = role
    write.update(extra)
    return write


def vanilla_record(race: Race) -> dict[int, int]:
    return {OFF_RACE_STAGE: race.stage,
            OFF_RACE_REWARD_TYPE: race.reward,
            OFF_RACE_COND_TYPE: race.cond_type,
            OFF_RACE_COND_VALUE: race.cond_value,
            OFF_RACE_IS_SUV: race.is_suv,
            OFF_RACE_IS_HIDDEN: race.is_hidden,
            **{OFF_RACE_LAPS[leg]: laps for leg, laps in enumerate(race.laps)}}


def career_writes(plan: CareerPlan) -> list[dict[str, Any]]:
    data = plan.context.data
    options = plan.context.options
    terms = plan.context.terms
    stage_of = plan.placement.stage_by_index
    writes = [record_write(r, OFF_RACE_STAGE, stage_of[r.index], "assigned_tier") for r in plan.item_races]
    writes += [record_write(r, OFF_RACE_IS_SUV, 0) for r in data.races.all if r.is_suv and not terms[r.index].needs_suv]
    writes += [record_write(r, OFF_RACE_IS_HIDDEN, 0, "unhidden") for r in data.races.hidden
               if not terms[r.index].stays_hidden]
    if options.url_shuffled:
        for race in data.races.url:
            writes.append(record_write(race, OFF_RACE_REWARD_TYPE, REWARD_REGULAR, "url_retail"))
            writes.append(record_write(race, OFF_RACE_COND_TYPE, COND_KIND_NONE, "url_retail"))
        for stage, league in plan.leagues.drawn.items():
            for race, _ in league.rungs:
                rung = plan.requirements[stage].rung_thresholds[race.index]
                writes.append(record_write(race, OFF_RACE_STAGE, stage, "url_rung"))
                writes.append(record_write(race, OFF_RACE_REWARD_TYPE, REWARD_URL, "url_rung"))
                writes.append(record_write(race, OFF_RACE_COND_TYPE, COND_KIND_COUNTER, "url_rung"))
                writes.append(record_write(race, OFF_RACE_COND_VALUE, counter_value(stage, rung), "url_rung",
                                           size=4, ladder_rung=rung))
    else:
        for stage in data.career.league_stages:
            league = data.career.stages[stage].league
            for race, _ in league.rungs:
                rung = plan.requirements[stage].rung_thresholds[race.index]
                writes.append(record_write(race, OFF_RACE_COND_VALUE, counter_value(stage, rung),
                                           size=4, cond_kind=COND_KIND_COUNTER))
            targets = plan.requirements[stage].targets
            writes.append(record_write(league.last, OFF_RACE_COND_VALUE, targets_value(stage, targets),
                                       size=4, cond_kind=COND_KIND_TARGETS))
    sponsor_slots = plan.placement.sponsor_slots
    writes += [record_write(plan.item_race_by_index[i], OFF_RACE_REWARD_TYPE, REWARD_SPONSOR, "sponsor_class",
                            stage=stage_of[i], slot=sponsor_slots[i].slot)
               for i in sorted(sponsor_slots)]
    writes += [record_write(r, OFF_RACE_REWARD_TYPE, REWARD_REGULAR, "sponsor_declassed", stage=stage_of[r.index])
               for r in sorted(plan.item_races, key=lambda r: r.index)
               if r.reward == REWARD_SPONSOR and r.index not in sponsor_slots]
    for stage, league in plan.leagues.drawn.items():
        race = league.last
        targets = plan.requirements[stage].targets
        writes.append(record_write(race, OFF_RACE_REWARD_TYPE, REWARD_URL, "goal"))
        writes.append(record_write(race, OFF_RACE_COND_TYPE, COND_KIND_TARGETS, "goal"))
        writes.append(record_write(race, OFF_RACE_COND_VALUE, targets_value(stage, targets), "goal",
                                   size=4, stage=stage, thresholds={c.value: n for c, n in targets.items()}))
    if options.url_shuffled:
        grand_final = data.career.grand_final
        last = plan.leagues[grand_final.stage].last
        writes.append(record_write(grand_final, OFF_RACE_COND_VALUE, last.id, "s5_prerequisite",
                                   size=4, prerequisite=last.name))
    # Every leg of each race the lap options shorten, one write per leg not already one lap.
    url_races = {r.index for r in data.races.url}
    for race in data.races.all:
        if race.index in url_races:
            shortened = options.url_races_one_lap
        else:
            shortened = options.circuit_races_one_lap and race.type_name == "CIRCUIT"
        if shortened:
            writes += [record_write(race, OFF_RACE_LAPS[leg], 1, "one_lap", leg=leg + 1)
                       for leg, laps in enumerate(race.laps) if laps != 1]

    current = {r.index: vanilla_record(r) for r in data.career_events.values()}
    changing = []
    for write in writes:
        field = current[write["record"]]
        if field[write["offset"]] != write["value"]:
            field[write["offset"]] = write["value"]
            changing.append(write)
    return changing


def patched_records(plan: CareerPlan) -> dict[int, dict[int, int]]:
    out = {r.index: vanilla_record(r) for r in plan.context.data.career_events.values()}
    for write in plan.career_writes:
        out[write["record"]][write["offset"]] = int(write["value"])
    return out


def patched_columns(plan: CareerPlan) -> dict[int, bytes]:
    records = patched_records(plan)
    return {r.index: bytes(records[r.index][offset] & 0xFF for offset in CRC_COLUMNS) for r in plan.item_races}


def part_unlock_writes(plan: CareerPlan) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    data = plan.context.data
    part_unlocks = data.shop.unlocks
    values = []
    conditions = []
    for row, part in part_unlocks.items():
        for number, level in part.levels.items():
            source = plan.shuffles.condition_source_by_level.get((row, number))
            if source is not None:
                src = plan.shuffles.part_condition(data, row, number)
                value = src.value
                if src.counter is not None:
                    value = src.with_threshold(part_threshold(plan.context, plan.requirements, src))
                if (src.cond_type, value) != (level.cond_type, level.value):
                    conditions.append({"row": row, "id": part.id, "level": number,
                                       "type_offset": PART_TYPE_OFFSETS[number],
                                       "offset": PART_VALUE_OFFSETS[number],
                                       "was_type": level.cond_type, "was": level.value,
                                       "type": src.cond_type, "value": value, "kind": part.kind,
                                       "from": [part_unlocks[source[0]].id, source[1]]})
                continue
            if level.counter is None:
                continue
            new = level.with_threshold(part_threshold(plan.context, plan.requirements, level))
            if new != level.value:
                values.append({"row": row, "id": part.id, "level": number,
                               "offset": PART_VALUE_OFFSETS[number], "was": level.value, "value": new,
                               "kind": part.kind})
    return values, conditions


def opponent_writes(plan: CareerPlan) -> list[dict[str, Any]]:
    stages = plan.context.data.career.stages
    placed = [(r, plan.placement.stage_by_index[r.index]) for r in plan.item_races]
    placed += [(r, stage) for stage, league in plan.leagues.drawn.items() for r, _ in league.rungs]
    writes = []
    for race, stage in placed:
        want = stages[stage].stats_multiplier_suv if race.is_suv else stages[stage].stats_multiplier
        for slot, was in enumerate(race.opponent_multipliers):
            if was != want:
                writes.append({"record": race.index, "slot": slot, "offset": OFF_STATS_MULTIPLIER,
                               "value": want, "was": was, "name": race.name, "stage": stage})
    return writes


def car_unlock_block(plan: CareerPlan) -> dict[str, Any]:
    data = plan.context.data
    by_name = data.races.by_name
    cars_by_vanilla: dict[int, list[str]] = {}
    pairs = {vanilla.id: (league, vanilla) for league, vanilla in plan.leagues.pairs}
    for car in data.cars.unlocks:
        for name in car.unlock_races:
            for league, vanilla in pairs.values():
                if name == vanilla.name:
                    cars_by_vanilla.setdefault(vanilla.id, []).append(car.key)
    block: dict[str, Any] = {
        "section": f"0x{CAR_UNLOCK_SECTION:X}", "stride": CAR_UNLOCK_STRIDE,
        "race_offsets": list(CAR_UNLOCK_RACE_OFFSETS),
        "retargets": [{"from": vanilla.id, "to": league.id, "from_name": vanilla.name,
                       "to_name": league.name, "count": len(cars_by_vanilla[vanilla.id]),
                       "cars": sorted(set(cars_by_vanilla[vanilla.id]))}
                      for _, (league, vanilla) in sorted(pairs.items()) if cars_by_vanilla.get(vanilla.id)]}
    hashes = {c.key: c.hash for c in data.cars.unlocks}
    names = [{"from": unlock.hash, "to": hashes[key], "from_key": unlock.key, "to_key": key,
              "races": [by_name[name].id if name else 0 for name in unlock.unlock_races]}
             for unlock, key in zip(data.cars.unlocks, plan.shuffles.car_by_unlock) if key != unlock.key]
    if names:
        block["name_offset"] = CAR_UNLOCK_NAME_OFFSET
        block["car_names"] = names
    return block


def outrun_category_writes(plan: CareerPlan) -> list[dict[str, Any]]:
    offers = plan.context.data.showcase_offers
    return [{"row": index, "offset": OFFER_REWARD_IDS[k], "was": was, "value": new, "name": offers[index].name}
            for index, categories in plan.shuffles.outrun_categories_by_offer.items()
            for k, (was, new) in enumerate(zip(offers[index].reward_ids, categories))
            if new != was]


def bundle_edits(plan: CareerPlan) -> dict[str, dict[str, Any]]:
    part_values, part_conditions = part_unlock_writes(plan)
    edits: dict[str, dict[str, Any]] = {
        "career": {"section": f"0x{CAREER_SECTION:X}", "stride": CAREER_STRIDE, "writes": list(plan.career_writes)},
        "stage_settings": {"section": f"0x{STAGE_SECTION:X}", "stride": STAGE_STRIDE,
                           "writes": [{"row": plan.context.data.career.stages[stage].row, "offset": OFF_STAGE_GOAL,
                                       "value": race.id, "goal_race": race.name, "stage": stage}
                                      for stage, race in sorted(plan.changed_stage_ends.items())]},
        "car_unlocks": car_unlock_block(plan),
        "payouts": {"multiplier": int(plan.context.options.race_payout_multiplier),
                    "race_section": f"0x{CAREER_SECTION:X}", "race_stride": CAREER_STRIDE,
                    "race_offset": OFF_RACE_PAYOUT, "sponsor_section": f"0x{SPONSOR_SECTION:X}",
                    "sponsor_stride": SPONSOR_STRIDE, "sponsor_offset": OFF_SPONSOR_PAYOUT},
        "part_unlocks": {"section": f"0x{PART_UNLOCK_SECTION:X}", "stride": PART_UNLOCK_STRIDE,
                         "writes": part_values},
        "opponents": {"section": f"0x{CAREER_SECTION:X}", "stride": CAREER_STRIDE, "slot_base": OPPONENT_BASE,
                      "slot_stride": OPPONENT_STRIDE, "writes": opponent_writes(plan)},
    }
    if part_conditions:
        edits["part_unlocks"]["conditions"] = part_conditions
    outrun_writes = outrun_category_writes(plan)
    if outrun_writes:
        edits["showcase_offers"] = {"section": f"0x{OFFER_SECTION:X}", "stride": OFFER_STRIDE,
                                    "reward_kind_offset": OFFER_REWARD_KIND, "reward_kind": OFFER_REWARD_PERF,
                                    "writes": outrun_writes}
    return edits


def race_name_rows(plan: CareerPlan) -> list[tuple[int, int | None, str]]:
    table = ids.location_name_to_id()
    base = ids.location_base()
    names = plan.unlocks.race_name_by_index
    out = []
    for record, _ in plan.race_unlock_items:
        name = names.get(record) if plan.context.options.per_race_checks else None
        offset = table[name] - base if name else None
        out.append((record, offset, names.get(record) or plan.unlocks.item_by_index[record]))
    return out


def free_check_name_rows(plan: CareerPlan) -> list[tuple[int, int, str]]:
    table = ids.location_name_to_id()
    base = ids.location_base()
    return [(record, table[name] - base, name)
            for record, (name, _) in sorted(plan.unlocks.checks_without_item.items())]


# The stage's league races as [race index, regular wins it opens at], by those wins; the last race last, opening at null.
def league_order(plan: CareerPlan, stage: int) -> list[list[int | None]]:
    league = plan.leagues[stage]
    thresholds = plan.requirements[stage].rung_thresholds
    rungs = sorted((race for race, _ in league.rungs), key=lambda race: thresholds[race.index])
    return [[race.index, thresholds[race.index]] for race in rungs] + [[league.last.index, None]]


def tracker_block(plan: CareerPlan) -> dict[str, Any]:
    location_ids = ids.location_name_to_id()
    races = {location_ids[name]: race_index for race_index, name in plan.unlocks.race_name_by_index.items()}
    for race_index, (name, _) in plan.unlocks.checks_without_item.items():
        races[location_ids[name]] = race_index
    stages = {}
    for stage in plan.context.data.career.win_stages:
        requirements = plan.requirements[stage]
        stages[str(stage)] = {"regular": [requirements.targets[WinCounter.REGULAR], requirements.regular_win_checks,
                                          requirements.hidden_feeds],
                              "visible": sorted(requirements.regular_feeds),
                              "league": league_order(plan, stage),
                              "sponsor_slots": requirements.targets[WinCounter.SPONSOR],
                              "drag_parts": plan.perf.drag_parts_by_stage.get(stage, 0)}
    block: dict[str, Any] = {"races": {str(i): races[i] for i in sorted(races)}, "stages": stages}
    if plan.placement.sponsor_offers:
        block["sponsor_offers"] = {str(stage): [{"sponsor": offer.sponsor.name, "hash": offer.sponsor.hash,
                                                 "races": [race.index for race in offer.races]}
                                                for offer in offers]
                                   for stage, offers in sorted(plan.placement.sponsor_offers.items())}
    if plan.suv_wins is not None:
        block["suv_rung"] = plan.suv_wins
    if plan.perf.drag_parts_by_stage:
        block["drag_items"] = [ids.item_name_to_id()[name] for name in plan.perf.drag_counted_items]
    if plan.perf.parts:
        block["parts"] = {}
        for part in plan.perf.parts:
            floor = plan.perf.check_stage_by_part[part.id]
            cond = plan.shuffles.perf_condition(plan.context.data, part.category, part.level)
            block["parts"][str(part.id)] = ([floor] if cond.counter is None else
                                            [floor, cond.counter.value, cond.stage,
                                             part_threshold(plan.context, plan.requirements, cond)])
    if plan.perf.missable:
        block["missable"] = sorted(plan.perf.missable)
    return block

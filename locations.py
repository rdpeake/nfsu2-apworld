from __future__ import annotations

from dataclasses import dataclass

from BaseClasses import Location

from . import ids
from . import rules
from .career import CareerPlan
from .gamedata import WinCounter, game_data
from .rules import Rule


class NFSU2Location(Location):
    game = ids.GAME


@dataclass(frozen=True)
class SeedLocation:
    name: str
    stage: int
    rule: Rule | None = None
    missable: bool = False
    event: str | None = None


def race_locations(plan: CareerPlan, player: int) -> list[SeedLocation]:
    suv = rules.suv_owned(plan, player)
    out = []
    for stage, races in plan.races_by_stage.items():
        for race in races:
            index = race.index
            if index in plan.placement.sponsor_slots:
                continue
            forced = (index in plan.leagues.stage_by_drawn_league_last
                      or (stage in plan.context.data.career.win_stages
                          and plan.placement.counter_by_index[index] == WinCounter.REGULAR
                          and plan.requirements[stage].every_regular_race_needed))
            out.append(SeedLocation(plan.unlocks.race_name_by_index[index], stage,
                                   rules.race_rule(plan, race, stage, suv, player),
                                   missable=not plan.context.options.auto_send and not forced))
    return out


def free_check_locations(plan: CareerPlan, player: int) -> list[SeedLocation]:
    grand_final = game_data().career.grand_final.index
    out = []
    for race_index, (name, stage) in plan.unlocks.checks_without_item.items():
        out.append(SeedLocation(name, stage, rules.free_check_rule(plan, race_index, stage, player),
                                missable=race_index != grand_final and not plan.context.options.auto_send))
    return out


def win_locations(plan: CareerPlan, player: int) -> list[SeedLocation]:
    auto_send = plan.context.options.auto_send
    out = []
    for stage in plan.context.data.career.win_stages:
        requirements = plan.requirements[stage]
        for n in range(1, requirements.regular_win_checks + 1):
            out.append(SeedLocation(ids.win_name(stage, WinCounter.REGULAR, n), stage,
                                   rules.race_win_rule(plan, stage, n, player),
                                   missable=not auto_send and n > requirements.targets[WinCounter.REGULAR]))
        for n in range(1, plan.leagues[stage].url_win_checks + 1):
            out.append(SeedLocation(ids.win_name(stage, WinCounter.URL, n), stage,
                                   rules.url_win_rule(plan, stage, n, player),
                                   missable=not auto_send and n > requirements.targets[WinCounter.URL]))
    return out


def sponsor_race_locations(plan: CareerPlan, player: int) -> list[SeedLocation]:
    if plan.context.options.sponsor_all_plain:
        return []
    out = []
    career = game_data().career
    for stage in career.sponsor_stages:
        target = plan.requirements[stage].targets[WinCounter.SPONSOR]
        for k in range(career.sponsor_race_slots):
            out.append(SeedLocation(ids.sponsor_slot_name(stage, k), stage,
                                   rules.sponsor_race_rule(plan, stage, k, player),
                                   missable=not plan.context.options.auto_send and k >= target))
    return out


def part_locations(plan: CareerPlan, player: int) -> list[SeedLocation]:
    garage_slot_stages = game_data().career.garage_slot_stages
    perf = plan.perf
    out = []
    for part in perf.parts:
        floor = perf.check_stage_by_part[part.id]
        missable = part.id in perf.missable
        for garage_slot in ids.part_slots(perf.garage_slots):
            name = ids.part_location_name(part, garage_slot)
            stage = floor if garage_slot is None else max(floor, garage_slot_stages[garage_slot])
            out.append(SeedLocation(name, stage, rules.part_rule(garage_slot, player), missable))
    for garage_slot in perf.garage_slots[1:]:
        name = ids.garage_slot_event(garage_slot)
        out.append(SeedLocation(name, garage_slot_stages[garage_slot], rules.garage_slot_rule(plan, garage_slot, player),
                               event=name))
    return out


def seed_locations(plan: CareerPlan, player: int) -> list[SeedLocation]:
    out = race_locations(plan, player) if plan.context.options.per_race_checks else []
    out += free_check_locations(plan, player)
    out += win_locations(plan, player)
    out += sponsor_race_locations(plan, player)
    out += part_locations(plan, player)
    career = plan.context.data.career
    for stage in career.stages:
        number = stage.number
        league_won = ids.league_won_event(number)
        out.append(SeedLocation(league_won, number, rules.league_won_rule(plan, number, player), event=league_won))
        if career.advances_on_grand_final(number):
            cleared = ids.cleared_event(number)
            out.append(SeedLocation(cleared, number, rules.grand_final_rule(player), event=cleared))
    return out

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Callable, Iterable

from . import ids
from .career import CareerPlan
from .gamedata import Race, WinCounter, game_data

if TYPE_CHECKING:
    from BaseClasses import CollectionState

    from . import NFSU2World

Rule = Callable[["CollectionState"], bool]
# Every item held, and each (races, how many) quota of those races open.
Needs = tuple[list[str], list[tuple[Iterable[int], int]]]


def never(state: CollectionState) -> bool:
    return False


def region_of(race: Race) -> str | None:
    return race.region.name if race.region is not None else None


def drag_need(plan: CareerPlan, index: int) -> int:
    if plan.item_race_by_index[index].type_name != "DRAG":
        return 0
    return plan.perf.drag_parts_by_stage.get(plan.placement.stage_by_index[index], 0)


# How many of these races the held items open, counting a drag race only with its stage's drag parts held.
def open_race_counter(plan: CareerPlan, indices: Iterable[int],
                      player: int) -> tuple[int, Callable[[CollectionState, float], int]]:
    counts = Counter((plan.unlocks.item_by_index[index], drag_need(plan, index)) for index in indices)
    plain = tuple((item, k) for (item, parts), k in counts.items() if not parts)
    behind: dict[int, list[tuple[str, int]]] = {}
    for (item, parts), k in counts.items():
        if parts:
            behind.setdefault(parts, []).append((item, k))
    groups = tuple((parts, tuple(group)) for parts, group in behind.items())
    drag = plan.perf.drag_counted_items
    waived = ids.DRAG_PARTS_WAIVED

    def count(state: CollectionState, enough: float) -> int:
        held = state.prog_items[player]
        got = 0
        for item, k in plain:
            if held.get(item):
                got += k
                if got >= enough:
                    return got
        for parts, group in groups:
            if not state.has_from_list(drag, player, parts) and not state.has(waived, player):
                continue
            for item, k in group:
                if held.get(item):
                    got += k
                    if got >= enough:
                        return got
        return got
    return sum(counts.values()), count


def opened(plan: CareerPlan, indices: Iterable[int], need: int, player: int) -> Rule | None:
    if need <= 0:
        return None
    total, count = open_race_counter(plan, indices, player)
    if need > total:
        return never
    return lambda state: count(state, need) >= need


def needs_rule(plan: CareerPlan, needs: Needs, player: int) -> Rule | None:
    items, quotas = needs
    parts = [rule for rule in (opened(plan, races, need, player) for races, need in quotas) if rule is not None]
    if not items and not parts:
        return None

    def rule(state: CollectionState) -> bool:
        if not state.has_all(items, player):
            return False
        for part in parts:
            if not part(state):
                return False
        return True
    return rule


# Signing one of the stage's sponsors needs this many of its regular races won.
def sign_quota(plan: CareerPlan, stage: int) -> list[tuple[Iterable[int], int]]:
    wanted = game_data().career.stages[stage].sign_wins
    return [(plan.requirements[stage].regular_feeds, min(wanted))] if wanted else []


def league_won_needs(plan: CareerPlan, stage: int) -> Needs:
    league = plan.leagues.drawn.get(stage)
    requirements = plan.requirements[stage]
    slots = requirements.targets[WinCounter.SPONSOR]
    items = [plan.unlocks.item_by_index[league.last.index]] if league is not None else []
    items += plan.sponsor_slot_items(stage, slots)
    quotas = [(requirements.regular_feeds, requirements.targets[WinCounter.REGULAR])]
    if slots:
        quotas += sign_quota(plan, stage)
    return sorted(set(items)), quotas


def garage_slot_needs(plan: CareerPlan, garage_slot: int) -> Needs:
    signings = game_data().career.garage_slot_stages[1:garage_slot + 1]
    return [], [quota for stage in signings for quota in sign_quota(plan, stage)]


# VANILLA: barriers - each wall comes down when its vanilla stage is reached; revisit when barriers is randomized.
# A wall is stated as an event, never a region test: a region test inside the sweep can strand regions.
def barrier_event(opens_at: int) -> str | None:
    return ids.cleared_event(opens_at - 1) if opens_at > 0 else None


def barrier_rule(opens_at: int, player: int) -> Rule | None:
    event = barrier_event(opens_at)
    if event is None:
        return None
    return lambda state: state.has(event, player)


def league_won_rule(plan: CareerPlan, stage: int, player: int) -> Rule | None:
    if stage not in game_data().career.win_stages:
        return None
    return needs_rule(plan, league_won_needs(plan, stage), player)


def grand_final_rule(player: int) -> Rule:
    grand_final = game_data().career.grand_final
    offered = ids.league_won_event(grand_final.stage)
    region = region_of(grand_final)
    return lambda state: state.has(offered, player) and (region is None or state.can_reach_region(region, player))


def garage_slot_rule(plan: CareerPlan, garage_slot: int, player: int) -> Rule | None:
    return needs_rule(plan, garage_slot_needs(plan, garage_slot), player)


# VANILLA: cars - an SUV is owned during stage 2, from the start or by a stage-2 URL rung (car_shuffle keeps it so); revisit when cars is randomized.
def suv_owned(plan: CareerPlan, player: int) -> Rule | None:
    if plan.suv_wins is None:
        return None
    return opened(plan, plan.requirements[game_data().cars.suv_stage].regular_feeds, plan.suv_wins, player)


def race_rule(plan: CareerPlan, race: Race, stage: int, suv: Rule | None, player: int) -> Rule:
    index = race.index
    held = [plan.unlocks.item_by_index[index]]
    league_stage = plan.leagues.stage_by_drawn_league_last.get(index)
    # A drawn league's last race is won after its stage's other requirements, so it cannot hold an item they need.
    if league_stage is not None:
        held.append(ids.league_won_event(league_stage))
    if not (plan.context.terms[index].needs_suv and stage <= game_data().cars.suv_stage):
        suv = None
    parts = drag_need(plan, index)
    drag = plan.perf.drag_counted_items
    waived = ids.DRAG_PARTS_WAIVED
    region = region_of(race)

    def rule(state: CollectionState) -> bool:
        return (state.has_all(held, player)
                and (suv is None or suv(state))
                and (not parts or state.has_from_list(drag, player, parts) or state.has(waived, player))
                and (region is None or state.can_reach_region(region, player)))
    return rule


# A findable hidden race is won where it is found, or sent when its stage is cleared.
def free_check_rule(plan: CareerPlan, race_index: int, stage: int, player: int) -> Rule | None:
    race = game_data().career_events[race_index]
    region = region_of(race)
    if race is game_data().career.grand_final:
        return grand_final_rule(player)
    if plan.context.options.auto_send:
        cleared = ids.cleared_event(stage)
        return lambda state: state.has(cleared, player)
    if region is None:
        return None
    return lambda state: state.can_reach_region(region, player)


def race_win_rule(plan: CareerPlan, stage: int, n: int, player: int) -> Rule | None:
    requirements = plan.requirements[stage]
    target = requirements.targets[WinCounter.REGULAR]
    rule = opened(plan, requirements.regular_feeds, n if n <= target else max(0, n - requirements.hidden_feeds), player)
    if n > target and plan.context.options.auto_send and rule is not None:
        cleared = ids.cleared_event(stage)
        won = rule
        return lambda state: state.has(cleared, player) or won(state)
    return rule


# The n-th URL win: a rung's at its threshold of regular wins; the last race's with the league won, when the stage requires any item.
def url_win_needs(plan: CareerPlan, stage: int, n: int) -> Needs:
    thresholds = plan.requirements[stage].url_rung_thresholds
    if n <= len(thresholds):
        return [], [(plan.requirements[stage].regular_feeds, thresholds[n - 1])]
    if plan.stage_required_items[stage]:
        return [ids.league_won_event(stage)], []
    return [], []


def url_win_rule(plan: CareerPlan, stage: int, n: int, player: int) -> Rule | None:
    rule = needs_rule(plan, url_win_needs(plan, stage, n), player)
    if n > plan.requirements[stage].targets[WinCounter.URL] and plan.context.options.auto_send and rule is not None:
        cleared = ids.cleared_event(stage)
        won = rule
        return lambda state: state.has(cleared, player) or won(state)
    return rule


def sponsor_race_rule(plan: CareerPlan, stage: int, k: int, player: int) -> Rule | None:
    return needs_rule(plan, (sorted(plan.sponsor_slot_items(stage, k + 1)), sign_quota(plan, stage)), player)


def part_rule(garage_slot: int | None, player: int) -> Rule | None:
    if not garage_slot:
        return None
    event = ids.garage_slot_event(garage_slot)
    return lambda state: state.has(event, player)


def set_rules(world: NFSU2World) -> None:
    player = world.player
    for entrance in world.seed_entrances:
        if entrance.rule is not None:
            world.set_rule(world.get_entrance(entrance.name), entrance.rule)
    for location in world.seed_locations:
        if location.rule is not None:
            world.set_rule(world.get_location(location.name), location.rule)
    final = ids.cleared_event(world.options.required_stages.value - 1)
    world.set_rule(world.get_location(ids.CAREER_COMPLETE), lambda state: state.has(final, player))
    world.set_completion_rule(lambda state: state.has(ids.VICTORY, player))


# What a location named by the player needs: the stage events, a finale, a URL win or a sponsor race slot.
def explain_rule(world: NFSU2World, name: str, state: CollectionState) -> list[dict[str, str]] | None:
    wanted = name.strip().casefold()
    location = next((r for r in world.seed_locations if r.name.casefold() == wanted), None)
    if location is None or location.rule is None:
        return None
    plan = world.plan
    player = world.player
    stage = location.stage
    requirements = plan.requirements[stage]
    url_wins = {ids.win_name(stage, WinCounter.URL, n): n for n in range(1, plan.leagues[stage].url_win_checks + 1)}
    sponsor_slots = {ids.sponsor_slot_name(stage, k): k for k in range(game_data().career.sponsor_race_slots)}
    notes: list[str] = []
    if location.name in (ids.league_won_event(stage), ids.league_last_name(stage)):
        items, quotas = league_won_needs(plan, stage)
    elif location.name == ids.cleared_event(stage):
        items, quotas = [ids.league_won_event(stage)], []
    elif location.name in url_wins:
        n = url_wins[location.name]
        items, quotas = url_win_needs(plan, stage, n)
        league = plan.leagues[stage]
        if n > len(requirements.url_rung_thresholds):
            notes.append(f"won on {league.last.name}, the league's last race")
        else:
            threshold = requirements.url_rung_thresholds[n - 1]
            open_races = [race.name for race, _ in league.rungs
                          if requirements.rung_thresholds[race.index] <= threshold]
            notes.append(f"won on any of {', '.join(open_races)}, open at {threshold} race wins")
        if n > requirements.targets[WinCounter.URL] and plan.context.options.auto_send:
            notes.append(f"or sent when {ids.cleared_event(stage)}")
    elif location.name in sponsor_slots:
        k = sponsor_slots[location.name]
        items, quotas = sorted(plan.sponsor_slot_items(stage, k + 1)), sign_quota(plan, stage)
        needed = ids.sponsor_slot_name(stage, k) in plan.stage_required_items[stage]
        notes.append(f"{ids.cleared_event(stage)} {'needs' if needed else 'does not need'} this slot's item")
        for offer in plan.placement.sponsor_offers.get(stage, ()):
            notes.append(f"signed with {offer.sponsor.name}, it opens {offer.races[k].name}")
    elif location.event is not None:
        garage_slot = next(s for s in plan.perf.garage_slots[1:] if ids.garage_slot_event(s) == location.name)
        items, quotas = garage_slot_needs(plan, garage_slot)
    else:
        return None
    needs: list[tuple[str, bool]] = []
    before = barrier_event(stage)
    if before is not None:
        needs.append((before, state.has(before, player)))
    needs += [(item, state.has(item, player)) for item in items]
    for races, need in quotas:
        total, count = open_race_counter(plan, races, player)
        if need > 0:
            got = count(state, total + 1)
            needs.append((f"{got} of {need} races opened", got >= need))
    parts = [{"type": "text", "text": f"{location.name} needs:"}]
    for text, held in needs:
        parts.append({"type": "text", "text": "\n  "})
        parts.append({"type": "color", "color": "green" if held else "red", "text": text})
    for text in notes:
        parts.append({"type": "text", "text": f"\n  {text}"})
    return parts

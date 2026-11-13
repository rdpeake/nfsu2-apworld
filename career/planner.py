from __future__ import annotations

import hashlib
import math
import random
from collections import Counter
from typing import Mapping, Sequence

from .. import ids
from ..bundle import OFFER_EMPTY, OFFER_REWARD_PERF, REWARD_REGULAR, REWARD_SPONSOR, REWARD_URL, STATS_STAGE_RAMP
from ..gamedata import (CANDIDATE_LIST_SIZE, CATEGORY_NAMES, CATEGORY_SUV, COUNTER_CAP, N_GARAGE_SLOTS,
                        PLAIN_CATEGORY_BY_TYPE, RACE_TYPE_DISPLAY, SPONSOR_OFFER_CATEGORY_BY_TYPE,
                        VISUAL_POINTS_PER_STAR, Career, GameData, League, LeagueRace, PartLevel, Race, WinCounter,
                        game_data)
from .model import (CareerOptions, CareerPlan, ConditionSourceByLevel, FreeCheck, Leagues, PerfParts, Placement,
                    PlanContext, PlanError, RaceIndex, RaceTerms, Shuffles, SponsorOffer, SponsorSlot,
                    StageRequirements, Unlocks, WinClass)

PIN_SAFE_REDRAWS = 1000
COSMETIC_TRIES = 200

COUNTER_BY_REWARD = {REWARD_SPONSOR: WinCounter.SPONSOR, REWARD_URL: WinCounter.URL, REWARD_REGULAR: WinCounter.REGULAR}

BODY_PAINT = ("PAINT_GLOSS", "PAINT_METALLIC", "PAINT_PEARL")


# Rooms rebuild careers from plan_seed: every rng draw happens in this order (pinned plans in tools/plan_selftest.py hold it).
def build_plan(options: CareerOptions, rng: random.Random) -> CareerPlan:
    shuffle_seed = repr(rng.getstate())
    data = game_data()
    terms = race_terms(options, data)
    context = PlanContext(options, data, terms, draw_pool(data, terms))
    url_leagues = draw_url_leagues(context, rng)
    item_races = pick_item_races(context, url_leagues)
    leagues = draw_leagues(context, item_races, url_leagues, rng)
    sponsor_slots, sponsor_offers = draw_sponsor_races(context, item_races, leagues, rng)
    stage_by_index = deal_races(context, item_races, leagues, sponsor_slots, rng)
    counter_by_index = assign_win_counters(context, item_races, leagues, sponsor_slots)
    placement = Placement(stage_by_index, sponsor_slots, sponsor_offers, counter_by_index)
    check_candidate_lists(context, item_races, placement)
    requirements = draw_stage_requirements(context, item_races, leagues, placement, rng)
    race_name_by_index, item_by_index = name_and_unlock(context, item_races, leagues, placement)
    starting_unlocks = pick_starting_items(context, item_races, placement, item_by_index)
    checks_without_item = list_free_checks(context)
    unlocks = Unlocks(race_name_by_index, item_by_index, starting_unlocks, checks_without_item)
    car_by_unlock = draw_car_shuffle(context, shuffle_rng(shuffle_seed, "cars"))
    perf_condition_source_by_level = draw_perf_condition_shuffle(context,
                                                                 shuffle_rng(shuffle_seed, "perf part conditions"))
    outrun_categories_by_offer = draw_outrun_category_shuffle(context, shuffle_rng(shuffle_seed, "showcase rewards"))
    cosmetic_condition_source_by_level = draw_cosmetic_shuffle(context, requirements,
                                                               shuffle_rng(shuffle_seed, "cosmetics"))
    shuffles = Shuffles(car_by_unlock, perf_condition_source_by_level, cosmetic_condition_source_by_level,
                        outrun_categories_by_offer)
    suv_wins = wins_to_own_suv(context, leagues, requirements, car_by_unlock)
    perf = plan_perf_parts(context, item_races, placement, requirements, shuffles)
    return CareerPlan(context, item_races, leagues, placement, requirements, unlocks, shuffles, suv_wins, perf)


def race_terms(options: CareerOptions, data: GameData) -> dict[RaceIndex, RaceTerms]:
    suv_stage = data.cars.suv_stage
    out = {}
    for race in data.races.all:
        needs_suv = bool(race.is_suv) and not options.suv_any_car
        if race.reward == REWARD_SPONSOR and not options.sponsor_all_plain:
            win_class = WinClass.SPONSOR
        elif needs_suv:
            win_class = WinClass.SUV
        else:
            win_class = WinClass.REGULAR
        # VANILLA: cars - SUV races stay at or above the vanilla SUV unlock stage; revisit when cars is randomized.
        if options.vanilla_order:
            held_back = needs_suv and race.stage < suv_stage
            stages = range(0) if held_back else range(race.stage, race.stage + 1)
        else:
            stages = range(max(race.opens_at, suv_stage) if needs_suv else race.opens_at, len(data.career.stages))
        stays_hidden = bool(race.is_hidden) and not options.hidden_unhidden
        out[race.index] = RaceTerms(race, needs_suv, stays_hidden, win_class, stages)
    return out


# Every visible race outside the URL leagues but the grand final, and the hidden ones once unhidden.
def draw_pool(data: GameData, terms: Mapping[RaceIndex, RaceTerms]) -> tuple[Race, ...]:
    visible = tuple(r for r in data.races.all
                    if not r.is_hidden and r.reward != REWARD_URL and r is not data.career.grand_final)
    return visible + tuple(r for r in data.races.hidden if not terms[r.index].stays_hidden)


# A URL-class record is offered only with condition kind 3 or 4, which only a circuit or sprint completes.
def may_end_stage(terms: RaceTerms, data: GameData) -> bool:
    return (terms.race.url_capable
            and terms.win_class == WinClass.REGULAR
            and not terms.stays_hidden
            and terms.race.index not in data.career.vanilla_stage_ends)


# A shared map pin starts its lowest-index offered race first, and a stage-ending win ends the stage's offers.
def waits_behind_on_pin(ends: Sequence[Race], races: Sequence[Race]) -> bool:
    return any(end.marker == race.marker and end.index < race.index for end in ends for race in races)


# Within its terms' stages; offline, not on a pin behind a stage end, nor ending the stage ahead of races waiting there.
def may_sit_at(context: PlanContext, race: Race, stage: int, ends: Sequence[Race] = (),
               waiting: Sequence[Race] = ()) -> bool:
    if stage not in context.terms[race.index].stages:
        return False
    return not (context.options.pin_order_safe
                and (waits_behind_on_pin(ends, [race]) or waits_behind_on_pin([race], waiting)))


# VANILLA: start_order - the prologue's story event and the grand final end their stages in every seed; revisit when start_order is randomized.
def stage_ends(career: Career, stage: int, last: Race | None) -> list[Race]:
    hard_coded = [race for race in (career.prologue_end, career.grand_final) if race.stage == stage]
    return hard_coded if last is None else [last, *hard_coded]


# VANILLA: url_ladder - each stage's league keeps its vanilla length and rung thresholds; revisit when url_ladder is randomized.
def draw_url_leagues(context: PlanContext, rng: random.Random) -> dict[int, League]:
    options = context.options
    data = context.data
    terms = context.terms
    if not options.url_shuffled:
        return {}
    drawable = {r.index for r in context.draw_pool + data.races.url}
    unmoved_by_stage: dict[int, list[Race]] = {}
    for event in data.career_events.values():
        if event.index not in drawable:
            unmoved_by_stage.setdefault(event.stage, []).append(event)
    pool = [r for r in context.draw_pool if may_end_stage(terms[r.index], data)]
    taken: set[RaceIndex] = set()
    leagues: dict[int, League] = {}
    for number in data.career.league_stages:
        stage = data.career.stages[number]
        vanilla = stage.league
        unmoved = unmoved_by_stage.get(number, [])
        hard_coded_ends = stage_ends(data.career, number, None)
        lasts = [r for r in pool if r.index not in taken and may_sit_at(context, r, number, hard_coded_ends, unmoved)]
        if not lasts:
            raise PlanError(f"NFSU2: no race can end stage {number}'s URL league. It is a circuit "
                            f"or sprint that may sit at the stage. Try another seed.")
        last = rng.choice(lasts)
        taken.add(last.index)
        ends = stage_ends(data.career, number, last)
        rung_pool = [r for r in pool if r.index not in taken and may_sit_at(context, r, number, ends)]
        if len(rung_pool) < len(vanilla.rungs):
            raise PlanError(f"NFSU2: stage {number}'s URL league needs {len(vanilla.rungs)} rungs and "
                            f"only {len(rung_pool)} races can sit there. Try another seed.")
        drawn = rng.sample(rung_pool, len(vanilla.rungs))
        taken.update(r.index for r in drawn)
        leagues[number] = League(LeagueRace(race, vanilla_race.regular_wins)
                                 for race, vanilla_race in zip([*drawn, last], vanilla))
    return leagues


# The draw pool but the races drawn into a URL league's rungs, and under url_shuffled the vanilla URL races, which then play as regular races.
def pick_item_races(context: PlanContext, url_leagues: Mapping[int, League]) -> tuple[Race, ...]:
    if not context.options.url_shuffled:
        return context.draw_pool
    rungs = {rung.race.index for league in url_leagues.values() for rung in league.rungs}
    return tuple(r for r in context.draw_pool if r.index not in rungs) + context.data.races.url


def draw_leagues(context: PlanContext, item_races: tuple[Race, ...], url_leagues: Mapping[int, League],
                 rng: random.Random) -> Leagues:
    options = context.options
    data = context.data
    terms = context.terms
    by_stage = {stage.number: url_leagues.get(stage.number, stage.league) for stage in data.career.stages}
    stage_by_league_last = {league.last.index: stage for stage, league in by_stage.items() if league}
    rung_stage = {rung.race.index: stage for stage, league in url_leagues.items() for rung in league.rungs}
    item_indices = {r.index for r in item_races}
    fixed_at = [(rung_stage.get(r.index, r.stage), r)
                for r in data.career_events.values()
                if r.index not in item_indices]
    for race in item_races:
        kept = race.stage if options.vanilla_order else stage_by_league_last.get(race.index)
        if kept is not None:
            fixed_at.append((kept, race))
    for stage in data.career.stages:
        # Only the race the stage settings name advances a stage, so a stage with no league gets a one-race league.
        if stage.league or stage.number == data.career.prologue_end.stage:
            continue
        here = [race for at, race in fixed_at if at == stage.number]
        pool = [r for r in item_races
                if may_end_stage(terms[r.index], data)
                and r.index not in stage_by_league_last
                and may_sit_at(context, r, stage.number, waiting=here)]
        if not pool:
            raise PlanError(f"NFSU2: no URL-capable race can end stage {stage.number}. This is a bug "
                            f"in the world, not an option clash.")
        race = rng.choice(pool)
        by_stage[stage.number] = League([LeagueRace(race, stage.vanilla_targets[WinCounter.REGULAR])])
        stage_by_league_last[race.index] = stage.number
        fixed_at.append((stage.number, race))
    return Leagues.of(data, by_stage, stage_by_league_last)


def draw_sponsor_races(context: PlanContext, item_races: tuple[Race, ...], leagues: Leagues, rng: random.Random
                       ) -> tuple[dict[RaceIndex, SponsorSlot], dict[int, tuple[SponsorOffer, ...]]]:
    options = context.options
    data = context.data
    terms = context.terms
    if options.sponsor_all_plain:
        return {}, {}
    sponsor_stage: dict[RaceIndex, int] = {}
    lowest_slot: dict[RaceIndex, int] = {}
    offers: dict[int, tuple[SponsorOffer, ...]] = {}
    for stage in data.career.stages:
        if not stage.sponsors:
            continue
        ends = stage_ends(data.career, stage.number, leagues[stage.number].last)
        chosen: dict[int, list[Race]] = {}
        for category, n in sorted(stage.sponsor_profile.items()):
            pool = [r for r in item_races
                    if r.index not in sponsor_stage
                    and r.index not in data.career.vanilla_stage_ends
                    and r.index not in leagues.stage_by_league_last
                    and r.sponsor_category == category
                    and not terms[r.index].needs_suv
                    and may_sit_at(context, r, stage.number, ends)]
            rng.shuffle(pool)
            if len(pool) < n:
                raise PlanError(f"NFSU2: stage {stage.number} needs {n} "
                                f"{data.career.sponsor_category_names[category]} "
                                f"races to serve its sponsors and only {len(pool)} are eligible to sit "
                                f"there.")
            chosen[category] = sorted(pool[:n], key=lambda r: r.index)
            for race in chosen[category]:
                sponsor_stage[race.index] = stage.number
        # A signed sponsor offers its j-th race of a category as the stage's j-th: slots 1..k open k of any sponsor's.
        stage_offers = []
        for sponsor in stage.sponsors:
            seen: Counter[int] = Counter()
            races = []
            for slot, category in enumerate(sponsor.offers_categories):
                race = chosen[category][seen[category]]
                seen[category] += 1
                races.append(race)
                lowest_slot[race.index] = min(slot, lowest_slot.get(race.index, slot))
            stage_offers.append(SponsorOffer(sponsor, tuple(races)))
        offers[stage.number] = tuple(stage_offers)
        unoffered = [race.name for races in chosen.values() for race in races if race.index not in lowest_slot]
        if unoffered:
            raise PlanError(f"NFSU2: no sponsor at stage {stage.number} offers a slot for {', '.join(unoffered)}. "
                            f"This is a bug in the world, not a problem with your options.")
    return {index: SponsorSlot(stage, lowest_slot[index]) for index, stage in sponsor_stage.items()}, offers


# A race's home is the vanilla stage of its win class it fills: its own, or for a drawn league's race the vanilla league race's.
def deal_races(context: PlanContext, item_races: tuple[Race, ...], leagues: Leagues,
               sponsor_slots: Mapping[RaceIndex, SponsorSlot], rng: random.Random) -> dict[RaceIndex, int]:
    options = context.options
    data = context.data
    terms = context.terms
    if options.vanilla_order:
        return {r.index: r.stage for r in item_races}
    home = {r.index: r.stage for r in item_races}
    for league_race, vanilla_race in leagues.pairs:
        home[vanilla_race.index] = league_race.stage
        home[league_race.index] = vanilla_race.stage
    by_class: dict[WinClass | None, list[Race]] = {}
    for race in item_races:
        by_class.setdefault(None if options.full_order else terms[race.index].win_class, []).append(race)
    kept: dict[RaceIndex, int] = {}
    pools: list[tuple[list[Race], dict[int, int]]] = []
    for races in by_class.values():
        room = {stage.number: 0 for stage in data.career.stages}
        for race in races:
            room[home[race.index]] += 1
        movable = []
        for race in races:
            if race.index in sponsor_slots:
                stage = sponsor_slots[race.index].stage
            else:
                stage = leagues.stage_by_league_last.get(race.index)
            if stage is None:
                movable.append(race)
                continue
            kept[race.index] = stage
            room[stage] -= 1
        pools.append((movable, room))
    dealt = fill_lowest_first(context, pools, rng)
    if options.pin_order_safe:
        movable_by_index = {r.index: r for movable, _ in pools for r in movable}
        ends = {stage.number: stage_ends(data.career, stage.number, leagues[stage.number].last)
                for stage in data.career.stages}
        # Redraws use a generator seeded from rng's state, so later draws do not depend on how many it took.
        redraw_rng = random.Random(repr(rng.getstate()))
        redraws = 0
        while any(waits_behind_on_pin(ends[s], [movable_by_index[i]]) for i, s in dealt.items()):
            if redraws == PIN_SAFE_REDRAWS:
                raise PlanError(f"NFSU2: {redraws + 1} deals of this seed each put a race behind a race "
                                f"that ends its stage on their map pin, where the game would start that "
                                f"one first. Try another seed.")
            dealt = fill_lowest_first(context, pools, redraw_rng)
            redraws += 1
    return {**kept, **dealt}


def fill_lowest_first(context: PlanContext, pools: list[tuple[list[Race], dict[int, int]]],
                      rng: random.Random) -> dict[RaceIndex, int]:
    stage_by_index: dict[RaceIndex, int] = {}
    for movable, room in pools:
        left = list(movable)
        for stage, size in sorted(room.items()):
            if size < 0:
                raise PlanError(f"NFSU2: stage {stage} keeps {-size} more races in place than it has seats. This "
                                f"is a bug in the world, not a problem with your options.")
            here = [r for r in left if may_sit_at(context, r, stage)]
            if len(here) < size:
                raise PlanError(f"NFSU2: stage {stage} has {size} open seats and {len(here)} "
                                f"races left that may be played there. This is a bug in the world, not a "
                                f"problem with your options.")
            chosen = rng.sample(here, size)
            for race in chosen:
                stage_by_index[race.index] = stage
            chosen_indices = {r.index for r in chosen}
            left = [r for r in left if r.index not in chosen_indices]
    return stage_by_index


# The win counter each race's win feeds, by the reward class it plays as; an SUV-only regular race feeds none.
def assign_win_counters(context: PlanContext, item_races: tuple[Race, ...], leagues: Leagues,
                        sponsor_slots: Mapping[RaceIndex, SponsorSlot]) -> dict[RaceIndex, WinCounter | None]:
    data = context.data
    url_class = {league_race.race.index for league in leagues.drawn.values() for league_race in league}
    retired = {r.index for r in data.races.url} if context.options.url_shuffled else set()
    item_indices = {r.index for r in item_races}
    counter_by_index: dict[RaceIndex, WinCounter | None] = {}
    for race in data.races.all:
        reward = race.reward
        if race.index in sponsor_slots:
            reward = REWARD_SPONSOR
        elif race.index in url_class:
            reward = REWARD_URL
        elif race.index in retired or (reward == REWARD_SPONSOR and race.index in item_indices):
            reward = REWARD_REGULAR
        counter = COUNTER_BY_REWARD.get(reward)
        needs_suv = context.terms[race.index].needs_suv
        counter_by_index[race.index] = None if counter == WinCounter.REGULAR and needs_suv else counter
    return counter_by_index


# A race joins the SUV list if it needs an SUV, its type's regular list if it feeds regular wins, its type's sponsor list if it feeds sponsor wins.
def check_candidate_lists(context: PlanContext, item_races: tuple[Race, ...], placement: Placement) -> None:
    group_sizes: Counter[tuple[int, int]] = Counter()
    for race in item_races:
        counter = placement.counter_by_index[race.index]
        groups = set()
        if context.terms[race.index].needs_suv:
            groups.add(CATEGORY_SUV)
        if counter == WinCounter.REGULAR and race.type_name in PLAIN_CATEGORY_BY_TYPE:
            groups.add(PLAIN_CATEGORY_BY_TYPE[race.type_name])
        if counter == WinCounter.SPONSOR and race.type_name in SPONSOR_OFFER_CATEGORY_BY_TYPE:
            groups.add(SPONSOR_OFFER_CATEGORY_BY_TYPE[race.type_name])
        for group in groups:
            group_sizes[(placement.stage_by_index[race.index], group)] += 1
    for (stage, group), n in group_sizes.items():
        if n > CANDIDATE_LIST_SIZE:
            raise PlanError(f"NFSU2: this seed puts {n} {CATEGORY_NAMES[group]} races at stage {stage}, "
                            f"and the game's candidate list holds {CANDIDATE_LIST_SIZE}; one more crashes "
                            f"it, so generation refuses.")


# VANILLA: start_order - stage 0 is the prologue and requires nothing; revisit when start_order is randomized.
# VANILLA: url_ladder - url_wins counts every rung of the stage's league, never its last race; revisit when url_ladder is randomized.
def draw_stage_requirements(context: PlanContext, item_races: tuple[Race, ...], leagues: Leagues,
                    placement: Placement, rng: random.Random) -> dict[int, StageRequirements]:
    options = context.options
    data = context.data
    terms = context.terms
    stage_by_index = placement.stage_by_index
    sponsor_slots = placement.sponsor_slots
    counter_by_index = placement.counter_by_index
    slots_per_stage = data.career.sponsor_race_slots
    caps = {**COUNTER_CAP, WinCounter.SPONSOR: slots_per_stage}
    requirements: dict[int, StageRequirements] = {}
    for stage in data.career.stages:
        number = stage.number
        league = leagues[number]
        last = league.last
        here = [r for r in item_races if stage_by_index[r.index] == number]
        pool = [r for r in here if r.index not in sponsor_slots]
        slots_here = slots_per_stage if any(r.index in sponsor_slots for r in here) else 0
        if number == 0 or not (pool or slots_here):
            quota, required_slots = [], 0
        elif options.every_race_required:
            quota, required_slots = pool, slots_here
        else:
            universe = len(pool) + slots_here
            want = max(1, min(universe * options.stage_advance_races // 100, universe))
            kept = [r for r in pool if r is last]
            others = [r for r in pool if r is not last]
            # The stage requires a random share of its other races and sponsor slot wins: a share past the races is a slot's win.
            shares = list(range(len(others) + slots_here))
            rng.shuffle(shares)
            drawn = shares[:max(0, want - len(kept))]
            quota = kept + [others[share] for share in drawn if share < len(others)]
            required_slots = sum(1 for share in drawn if share >= len(others))
        supply = {WinCounter.REGULAR: sum(1 for r in quota
                                          if r is not last
                                          and counter_by_index[r.index] == WinCounter.REGULAR),
                  WinCounter.SPONSOR: required_slots,
                  WinCounter.URL: len(league.rungs)}
        vanilla = stage.vanilla_targets
        ceiling = caps if options.targets_match_seed else {counter: min(vanilla[counter], cap)
                                                           for counter, cap in caps.items()}
        targets = {counter: min(supply[counter], ceiling[counter]) for counter in caps}

        required = []
        need = targets[WinCounter.REGULAR]
        for race in quota:
            if race is last:
                required.append(race)
            elif counter_by_index[race.index] == WinCounter.REGULAR and need > 0:
                required.append(race)
                need -= 1
        feeds = tuple(r.index for r in here if counter_by_index[r.index] == WinCounter.REGULAR)
        hidden = sum(1 for r in data.races.all
                     if terms[r.index].stays_hidden
                     and r.stage == number
                     and counter_by_index[r.index] == WinCounter.REGULAR)
        rung_thresholds = {rung.race.index: scaled_threshold(context, number, WinCounter.REGULAR, rung.regular_wins,
                                                             targets)
                           for rung in league.rungs}
        requirements[number] = StageRequirements(targets, tuple(required), feeds, hidden, rung_thresholds)
    return requirements


def scaled_threshold(context: PlanContext, stage: int, counter: WinCounter, vanilla: int,
                     targets: Mapping[WinCounter, int]) -> int:
    target = targets[counter]
    reference = context.data.career.stages[stage].vanilla_targets[counter]
    if not context.options.targets_match_seed or reference <= 0:
        return min(vanilla, target)
    scaled = vanilla * target // reference
    if vanilla > 0 and target > 0:
        scaled = max(1, scaled)
    return min(scaled, target)


# VANILLA: start_order - stages run 0..5 in order with stage 0 as the prologue; revisit when start_order is randomized.
def name_and_unlock(context: PlanContext, item_races: tuple[Race, ...], leagues: Leagues,
                    placement: Placement) -> tuple[dict[RaceIndex, str], dict[RaceIndex, str]]:
    options = context.options
    terms = context.terms
    stage_by_index = placement.stage_by_index
    sponsor_slots = placement.sponsor_slots
    stage_by_drawn_league_last = leagues.stage_by_drawn_league_last
    race_name_by_index: dict[RaceIndex, str] = {}
    by_kind: dict[tuple[int, str], list[Race]] = {}
    for race in sorted(item_races, key=lambda r: r.index):
        if race.index in sponsor_slots:
            continue
        if race.index in stage_by_drawn_league_last:
            race_name_by_index[race.index] = ids.league_last_name(stage_by_drawn_league_last[race.index])
            continue
        word = RACE_TYPE_DISPLAY[race.type_name]
        kind = f"SUV {word}" if terms[race.index].needs_suv else word
        by_kind.setdefault((stage_by_index[race.index], kind), []).append(race)
    for (stage, kind), races in by_kind.items():
        for n, race in enumerate(races, start=1):
            race_name_by_index[race.index] = ids.race_name(stage, kind, n)

    item_by_index = {}
    for race in item_races:
        if race.index in sponsor_slots:
            item_by_index[race.index] = ids.sponsor_slot_name(stage_by_index[race.index], sponsor_slots[race.index].slot)
        elif race.index in stage_by_drawn_league_last:
            item_by_index[race.index] = ids.league_last_name(stage_by_drawn_league_last[race.index])
        elif options.item_per_race:
            item_by_index[race.index] = race_name_by_index[race.index]
        else:
            item_by_index[race.index] = ids.race_group_name(stage_by_index[race.index], race.type_name)
    return race_name_by_index, item_by_index


def pick_starting_items(context: PlanContext, item_races: tuple[Race, ...], placement: Placement,
                        item_by_index: Mapping[RaceIndex, str]) -> tuple[str, ...]:
    options = context.options
    stage_by_index = placement.stage_by_index
    # Stage 0's races are held from the start unless their checks may carry progression.
    held: list[str] = []
    opened = 0
    first = 0
    if not options.auto_send or not options.per_race_checks:
        held = sorted({item_by_index[r.index] for r in item_races if stage_by_index[r.index] == 0})
        first = 1
    for stage in context.data.career.stages[first:]:
        opens = Counter(item_by_index[race.index] for race in item_races if stage_by_index[race.index] == stage.number)
        for item, size in sorted(opens.items()):
            if opened >= options.starting_races:
                break
            if item not in held:
                held.append(item)
                opened += size
        if opened >= options.starting_races:
            break
    return tuple(held)


def list_free_checks(context: PlanContext) -> dict[RaceIndex, FreeCheck]:
    options = context.options
    data = context.data
    checks_without_item: dict[RaceIndex, FreeCheck] = {}
    if not options.per_race_checks:
        return checks_without_item
    if options.hidden_races_are_checks:
        by_stage: dict[int, list[Race]] = {}
        for race in sorted(data.races.hidden, key=lambda r: r.index):
            by_stage.setdefault(race.stage, []).append(race)
        for stage, races in by_stage.items():
            for n, race in enumerate(races, start=1):
                checks_without_item[race.index] = FreeCheck(ids.race_name(stage, ids.HIDDEN_KIND, n), stage)
    # The game offers the grand final once stage 5's league's last race is won, with no stage test: no item can lock it.
    grand_final = data.career.grand_final
    checks_without_item[grand_final.index] = FreeCheck(ids.grand_final_name(), grand_final.stage)
    return checks_without_item


# The car, part and cosmetic shuffles are not AP checks: each draws from its own generator, never moving a draw of rng.
def shuffle_rng(shuffle_seed: str, shuffle: str) -> random.Random:
    digest = hashlib.sha256(f"{shuffle}:{shuffle_seed}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "little"))


# VANILLA: cars - the 7 starters and 15 traffic bodies have no car unlock and stay out of car_shuffle; revisit when cars is randomized.
def draw_car_shuffle(context: PlanContext, rng: random.Random) -> tuple[str, ...]:
    options = context.options
    data = context.data
    keys = [c.key for c in data.cars.unlocks]
    if not options.cars_shuffled:
        return tuple(keys)
    if options.suv_any_car:
        rng.shuffle(keys)
        return tuple(keys)
    suvs = [k for k in keys if k in data.cars.suv_keys]
    placed: list[str | None] = [None] * len(keys)
    for unlock, key in zip(rng.sample(data.cars.suv_stage_unlocks, len(suvs)), suvs):
        placed[unlock] = key
    rest = [k for k in keys if k not in data.cars.suv_keys]
    rng.shuffle(rest)
    others = iter(rest)
    return tuple(k if k is not None else next(others) for k in placed)


def draw_perf_condition_shuffle(context: PlanContext, rng: random.Random) -> ConditionSourceByLevel:
    if not context.options.perf_conditions_shuffled:
        return {}
    return permute([(category.unlock.number, level)
                    for category in context.data.shop.perf.categories.values() for level in category.levels], rng)


# The three outrun offers with a performance reward list different performance categories: the categories trade places, an empty one stays.
def draw_outrun_category_shuffle(context: PlanContext, rng: random.Random) -> dict[int, tuple[int, ...]]:
    data = context.data
    if not context.options.perf_conditions_shuffled:
        return {}
    offers = [offer for offer in data.showcase_offers.values() if offer.reward_kind == OFFER_REWARD_PERF]
    categories = [category for offer in offers for category in offer.reward_ids if category != OFFER_EMPTY]
    rng.shuffle(categories)
    drawn = iter(categories)
    categories_by_offer = {}
    for offer in offers:
        listed = tuple(category if category == OFFER_EMPTY else next(drawn) for category in offer.reward_ids)
        if listed != offer.reward_ids:
            categories_by_offer[offer.index] = listed
    return categories_by_offer


def draw_cosmetic_shuffle(context: PlanContext, requirements: Mapping[int, StageRequirements],
                          rng: random.Random) -> ConditionSourceByLevel:
    if not context.options.cosmetics_shuffled:
        return {}
    pools = cosmetic_pools(context.data)
    # A stage's required DVDs are offered once the car's visual rating reaches their minimum.
    for _ in range(COSMETIC_TRIES):
        layout: ConditionSourceByLevel = {}
        for levels in pools.values():
            layout.update(permute(levels, rng))
        if not stages_short_of_visual_rating(context, requirements, layout):
            return layout
    raise PlanError(f"NFSU2: cosmetic_shuffle found no layout in {COSMETIC_TRIES} draws that keeps every "
                    f"stage's required DVDs reachable. This is a generation bug.")


def permute(levels: list[tuple[int, int]], rng: random.Random) -> ConditionSourceByLevel:
    sources = list(levels)
    rng.shuffle(sources)
    return {dest: src for dest, src in zip(levels, sources) if dest != src}


# VANILLA: cosmetics - only part-unlock conditions move; kit and rim identity and the level-4 unique tier are vanilla; revisit when cosmetics is randomized.
def cosmetic_pools(data: GameData) -> dict[str, list[tuple[int, int]]]:
    pools: dict[str, list[tuple[int, int]]] = {"vinyl": [], "body paint": [], "paint colour": [], "part": []}
    for part_number, part in data.shop.unlocks.items():
        if part.kind != "cosmetic" or part.name.startswith("UNUSED_"):
            continue
        pool = ("vinyl" if part.name.startswith("VINYL_GROUP_") else
                "body paint" if part.name in BODY_PAINT else
                "paint colour" if part.name.startswith("PAINT_") else "part")
        pools[pool] += [(part_number, number) for number, level in part.levels.items() if level.exists]
    return pools


def stages_short_of_visual_rating(context: PlanContext, requirements: Mapping[int, StageRequirements],
                                  conditions: ConditionSourceByLevel) -> list[tuple[int, int, float]]:
    out = []
    for stage in context.data.career.stages:
        need = stage.required_visual_rating * VISUAL_POINTS_PER_STAR
        if need:
            have = visual_points(context, requirements, conditions, stage.number)
            if have < need:
                out.append((stage.number, have, need))
    return out


def visual_points(context: PlanContext, requirements: Mapping[int, StageRequirements],
                  conditions: ConditionSourceByLevel, stage: int) -> int:
    data = context.data
    # Only one part per place on the car counts toward its visual rating.
    best: dict[str, int] = {}
    for part_number, part in data.shop.unlocks.items():
        if part.kind != "cosmetic":
            continue
        family = visual_family(part.name)
        for number, level in part.levels.items():
            source_part, source_level = conditions.get((part_number, number), (part_number, number))
            cond = data.shop.unlocks[source_part].levels[source_level]
            if cond.cond == "shop_open":
                open_by = data.shop.stage_by_hash.get(cond.value, 99) <= stage
            elif cond.counter is not None:
                target = requirements[cond.stage].targets[cond.counter]
                open_by = cond.stage <= stage and part_threshold(context, requirements, cond) <= target
            else:
                open_by = True
            if level.visual_points > 0 and open_by:
                best[family] = max(best.get(family, 0), level.visual_points)
    return sum(best.values())


def visual_family(name: str) -> str:
    for family, members in (("hood", ("HOOD", "CARBON_HOOD", "SPLIT_HOOD")),
                            ("spoiler", ("SPOILER", "CARBON_SPOILER")),
                            ("mirror", ("MIRROR", "CARBON_MIRROR")),
                            ("roof", ("ROOF_SCOOP", "CARBON_ROOF_SCOOP")),
                            ("body paint", BODY_PAINT)):
        if name in members:
            return family
    return "vinyl" if name.startswith("VINYL_GROUP_") else name


def part_threshold(context: PlanContext, requirements: Mapping[int, StageRequirements], level: PartLevel) -> int:
    return scaled_threshold(context, level.stage, level.counter, level.threshold, requirements[level.stage].targets)


def car_unlock_races(data: GameData, leagues: Leagues, car_by_unlock: tuple[str, ...]
                     ) -> dict[str, tuple[str | None, str | None]]:
    swap = {vanilla_race.name: league_race.name for league_race, vanilla_race in leagues.pairs}
    return {key: tuple(swap.get(r, r) if r else None for r in c.unlock_races)
            for c, key in zip(data.cars.unlocks, car_by_unlock)}


# VANILLA: cars - an SUV is owned during stage 2, from the start or by a stage-2 URL rung (car_shuffle keeps it so); revisit when cars is randomized.
def wins_to_own_suv(context: PlanContext, leagues: Leagues, requirements: Mapping[int, StageRequirements],
                    car_by_unlock: tuple[str, ...]) -> int | None:
    data = context.data
    if context.options.suv_any_car:
        return None
    threshold_by_name = {data.career_events[index].name: threshold
                         for index, threshold in requirements[data.cars.suv_stage].rung_thresholds.items()}
    suv_unlock_races = [races for car, races in car_unlock_races(data, leagues, car_by_unlock).items()
                        if car in data.cars.suv_keys]
    worst = 0
    # The US release and every other release read their own unlock race: an SUV must be owned in both.
    for release_races in zip(*suv_unlock_races):
        needed = [0 if name is None else threshold_by_name[name]
                  for name in release_races
                  if name is None or name in threshold_by_name]
        assert needed, "no SUV unlocks on the SUV stage"
        worst = max(worst, min(needed))
    return worst


def plan_perf_parts(context: PlanContext, item_races: tuple[Race, ...], placement: Placement,
                    requirements: Mapping[int, StageRequirements], shuffles: Shuffles) -> PerfParts:
    options = context.options
    data = context.data
    perf = data.shop.perf
    if not options.perf_checks:
        return PerfParts()
    garage_slots = tuple(range(N_GARAGE_SLOTS)) if options.perf_per_car else ()
    progressive = options.perf_progressive
    last_stage = data.career.last_stage.number
    grant_by_part: dict[int, tuple[str, int]] = {}
    grant_by_part_slot: dict[tuple[int, int], tuple[str, int]] = {}
    count_by_item: Counter[str] = Counter()
    ordinal: Counter[int] = Counter()
    check_stage_by_part = {}
    missable = set()
    for part in perf.parts:
        ordinal[part.category] += 1
        copies = ordinal[part.category] if progressive else 1
        for garage_slot in ids.part_slots(garage_slots):
            name = ids.part_item_name(part, garage_slot, progressive)
            if garage_slot is None or garage_slot == 0:
                grant_by_part[part.id] = (name, copies)
            if garage_slot is not None:
                grant_by_part_slot[(part.id, garage_slot)] = (name, copies)
            count_by_item[name] += 1

        # A counter condition at stage S holds once the last race of S's league is won if that race waits for as many wins.
        floor = perf.first_stage[part.level]
        cond = shuffles.perf_condition(data, part.category, part.level)
        if cond.cond == "always":
            stage, may_miss = floor, False
        elif cond.cond == "shop_open":
            stage, may_miss = max(floor, data.shop.stage_by_hash[cond.value]), False
        elif cond.stage >= last_stage:
            stage, may_miss = last_stage, True
        else:
            stage = max(floor, cond.stage + 1)
            may_miss = part_threshold(context, requirements, cond) > requirements[cond.stage].targets[cond.counter]
        check_stage_by_part[part.id] = stage
        if may_miss:
            missable.add(part.id)

    part_items = tuple(dict.fromkeys(name for name, _ in grant_by_part.values()))
    drag_parts_by_stage = {}
    percent = options.drag_part_requirement
    total = sum(count_by_item[name] for name in part_items)
    drag_stages = {placement.stage_by_index[r.index] for r in item_races if r.type_name == "DRAG"}
    for stage in data.career.stages:
        # Opponents on the stage's ramp reach its opponent_perf_ceil (0..10), and a drag is decided by the car.
        if percent <= 0 or stage.stats_multiplier != STATS_STAGE_RAMP or stage.number not in drag_stages:
            continue
        need = math.ceil(stage.opponent_perf_ceil / 10.0 * total * percent / 100.0)
        if need > 0:
            drag_parts_by_stage[stage.number] = min(need, total)
    return PerfParts(perf.parts, garage_slots, grant_by_part, grant_by_part_slot, dict(count_by_item),
                     check_stage_by_part, frozenset(missable), drag_parts_by_stage,
                     part_items if drag_parts_by_stage else ())

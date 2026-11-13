from __future__ import annotations

from dataclasses import dataclass, field, fields
from enum import Enum
from functools import cached_property
from typing import Any, NamedTuple

from .. import ids
from ..gamedata import COUNTER_CAP, GameData, League, PartLevel, PerfPart, Race, Sponsor, WinCounter

RaceIndex = int

# Each (part, level) whose unlock condition this seed moves, to the (part, level) whose condition it takes.
ConditionSourceByLevel = dict[tuple[int, int], tuple[int, int]]


class PlanError(Exception):
    pass


CHOICES: dict[str, tuple[str, ...]] = {
    "race_order": ("vanilla", "shuffled", "full"),
    "race_sanity": ("by_stage_and_type", "full"),
    "stage_exit_checks": ("missable", "auto_send"),
    "sponsor_races": ("per_slot", "all_plain"),
    "stage_requirement": ("vanilla_or_less", "match_seed"),
    "suv_races": ("vanilla", "any_car"),
    "url_races": ("vanilla", "shuffled"),
    "url_race_laps": ("vanilla", "one"),
    "circuit_race_laps": ("vanilla", "one"),
    "perf_sanity": ("off", "career", "per_car"),
    "hidden_races": ("not_ap", "vanilla", "unhidden"),
    "car_shuffle": ("off", "on"),
    "perf_part_shuffle": ("off", "on"),
    "cosmetic_shuffle": ("off", "on"),
}

RANGES: dict[str, tuple[int, int]] = {
    "stage_advance_races": (50, 100),
    "starting_races": (1, 20),
    "race_payout_multiplier": (1, 10),
    "drag_part_requirement": (0, 100),
}

PLANNER_FLAGS: frozenset[str] = frozenset({"pin_order_safe"})

OPTION_GROUPS: dict[str, tuple[str, ...]] = {
    "Races": ("race_order", "race_sanity", "starting_races", "suv_races", "hidden_races", "url_races", "sponsor_races",
              "url_race_laps", "circuit_race_laps"),
    "Goal": ("required_stages", "stage_advance_races", "stage_exit_checks", "per_race_checks", "stage_requirement"),
    "Shops": ("perf_sanity", "perf_progressive", "drag_part_requirement"),
    "Money": ("cash_filler_multiplier", "race_payout_multiplier"),
    "Shuffles": ("car_shuffle", "perf_part_shuffle", "cosmetic_shuffle"),
}


@dataclass(frozen=True)
class CareerOptions:
    race_order: str = "shuffled"
    race_sanity: str = "by_stage_and_type"
    stage_advance_races: int = 100
    stage_exit_checks: str = "auto_send"
    sponsor_races: str = "per_slot"
    stage_requirement: str = "vanilla_or_less"
    suv_races: str = "any_car"
    url_races: str = "vanilla"
    url_race_laps: str = "vanilla"
    circuit_race_laps: str = "vanilla"
    starting_races: int = 5
    perf_sanity: str = "career"
    per_race_checks: bool = True
    perf_progressive: bool = True
    drag_part_requirement: int = 100
    hidden_races: str = "not_ap"
    race_payout_multiplier: int = 1
    car_shuffle: str = "off"
    perf_part_shuffle: str = "off"
    cosmetic_shuffle: str = "off"
    # offline only: the Archipelago client lets the player choose among races sharing a map pin
    pin_order_safe: bool = False

    def __post_init__(self) -> None:
        for option in fields(self):
            value = getattr(self, option.name)
            keys = CHOICES.get(option.name)
            if keys is not None and value not in keys:
                raise PlanError(f"NFSU2: {option.name} is {value!r}; it takes one of {', '.join(keys)}.")
            bounds = RANGES.get(option.name)
            if bounds is not None and not bounds[0] <= value <= bounds[1]:
                raise PlanError(f"NFSU2: {option.name} is {value}; it takes {bounds[0]}..{bounds[1]}.")

    @property
    def vanilla_order(self) -> bool:
        return self.race_order == "vanilla"

    @property
    def full_order(self) -> bool:
        return self.race_order == "full"

    @property
    def item_per_race(self) -> bool:
        return self.race_sanity == "full"

    @property
    def every_race_required(self) -> bool:
        return self.stage_advance_races == 100

    @property
    def auto_send(self) -> bool:
        return self.stage_exit_checks == "auto_send"

    @property
    def sponsor_all_plain(self) -> bool:
        return self.sponsor_races == "all_plain"

    @property
    def targets_match_seed(self) -> bool:
        return self.stage_requirement == "match_seed"

    @property
    def suv_any_car(self) -> bool:
        return self.suv_races == "any_car"

    @property
    def url_shuffled(self) -> bool:
        return self.url_races == "shuffled" and not self.vanilla_order

    @property
    def url_races_one_lap(self) -> bool:
        return self.url_race_laps == "one"

    @property
    def circuit_races_one_lap(self) -> bool:
        return self.circuit_race_laps == "one"

    @property
    def perf_checks(self) -> bool:
        return self.perf_sanity != "off"

    @property
    def perf_per_car(self) -> bool:
        return self.perf_sanity == "per_car"

    @property
    def hidden_races_are_checks(self) -> bool:
        return self.hidden_races == "vanilla"

    @property
    def hidden_unhidden(self) -> bool:
        return self.hidden_races == "unhidden"

    @property
    def cars_shuffled(self) -> bool:
        return self.car_shuffle == "on"

    @property
    def perf_conditions_shuffled(self) -> bool:
        return self.perf_part_shuffle == "on"

    @property
    def cosmetics_shuffled(self) -> bool:
        return self.cosmetic_shuffle == "on"

    @property
    def shuffles_on(self) -> bool:
        return self.cars_shuffled or self.perf_conditions_shuffled or self.cosmetics_shuffled


# Under race_order shuffled a race trades stages only within its class.
class WinClass(Enum):
    SPONSOR = "sponsor"
    SUV = "suv"
    REGULAR = "regular"


# How this seed's options make the game treat a race.
@dataclass(frozen=True, eq=False)
class RaceTerms:
    race: Race
    # Only an SUV may enter it.
    needs_suv: bool
    # It has no map pin: the player finds it by driving into its start.
    stays_hidden: bool
    win_class: WinClass
    # The stages it may sit at.
    stages: range


# What every planning step reads, set once when the plan starts.
@dataclass(frozen=True, eq=False)
class PlanContext:
    options: CareerOptions
    data: GameData
    terms: dict[RaceIndex, RaceTerms]
    # The races this seed draws its URL leagues and its item races from.
    draw_pool: tuple[Race, ...]


# Every stage's league, beside the vanilla ones.
@dataclass(frozen=True, eq=False)
class Leagues:
    by_stage: dict[int, League]
    # The leagues this seed drew: those that differ from the vanilla ones.
    drawn: dict[int, League]
    # Every league's last race, to its stage.
    stage_by_league_last: dict[RaceIndex, int]
    # The last race of each league this seed draws, to its stage: an item race.
    stage_by_drawn_league_last: dict[RaceIndex, int]
    # (a drawn league's race, the vanilla league race in its place, whose home stage and car unlocks it takes).
    pairs: tuple[tuple[Race, Race], ...]

    @staticmethod
    def of(data: GameData, by_stage: dict[int, League], stage_by_league_last: dict[RaceIndex, int]) -> Leagues:
        stages = data.career.stages
        drawn = {stage: league for stage, league in by_stage.items() if league != stages[stage].league}
        return Leagues(by_stage, drawn, stage_by_league_last,
                       {league.last.index: stage for stage, league in drawn.items()},
                       tuple((race, vanilla) for stage, league in drawn.items()
                             for (race, _), (vanilla, _) in zip(league, stages[stage].league)))

    def __getitem__(self, stage: int) -> League:
        return self.by_stage[stage]


# A check that no unlock item opens: a findable hidden race, or the grand final.
class FreeCheck(NamedTuple):
    location: str
    stage: int


# A sponsor race's stage, and the lowest sponsor race slot any of the stage's sponsors offers it in.
class SponsorSlot(NamedTuple):
    stage: int
    slot: int


# A sponsor and the race each of its sponsor race slots opens, slot 1 first.
class SponsorOffer(NamedTuple):
    sponsor: Sponsor
    races: tuple[Race, ...]


@dataclass(frozen=True)
class StageRequirements:
    targets: dict[WinCounter, int]
    required: tuple[Race, ...]
    # The races whose win counts toward the stage's regular_wins: they feed it.
    regular_feeds: tuple[RaceIndex, ...]
    hidden_feeds: int
    # Each rung race's regular-win threshold, as written.
    rung_thresholds: dict[RaceIndex, int]

    @property
    def url_rung_thresholds(self) -> tuple[int, ...]:
        return tuple(sorted(self.rung_thresholds.values()))

    @property
    def regular_win_checks(self) -> int:
        return min(COUNTER_CAP[WinCounter.REGULAR], len(self.regular_feeds) + self.hidden_feeds)

    @property
    def every_regular_race_needed(self) -> bool:
        return 0 < self.targets[WinCounter.REGULAR] == len(self.regular_feeds) + self.hidden_feeds


@dataclass(frozen=True)
class Placement:
    # The stage each item race is played at.
    stage_by_index: dict[RaceIndex, int]
    sponsor_slots: dict[RaceIndex, SponsorSlot]
    sponsor_offers: dict[int, tuple[SponsorOffer, ...]]
    counter_by_index: dict[RaceIndex, WinCounter | None]


@dataclass(frozen=True)
class Unlocks:
    race_name_by_index: dict[RaceIndex, str]
    item_by_index: dict[RaceIndex, str]
    starting_unlocks: tuple[str, ...]
    checks_without_item: dict[RaceIndex, FreeCheck]


@dataclass(frozen=True)
class Shuffles:
    car_by_unlock: tuple[str, ...]
    perf_condition_source_by_level: ConditionSourceByLevel
    cosmetic_condition_source_by_level: ConditionSourceByLevel
    # The performance categories each outrun offer this seed changes lists.
    outrun_categories_by_offer: dict[int, tuple[int, ...]]

    # Both shuffles' moves, as the part-unlock table takes them.
    @cached_property
    def condition_source_by_level(self) -> ConditionSourceByLevel:
        return {**self.perf_condition_source_by_level, **self.cosmetic_condition_source_by_level}

    def part_condition(self, data: GameData, part: int, level: int) -> PartLevel:
        source_part, source_level = self.condition_source_by_level.get((part, level), (part, level))
        return data.shop.unlocks[source_part].levels[source_level]

    def perf_condition(self, data: GameData, category: int, level: int) -> PartLevel:
        return self.part_condition(data, data.shop.perf.categories[category].unlock.number, level)


@dataclass(frozen=True)
class PerfParts:
    parts: tuple[PerfPart, ...] = ()
    garage_slots: tuple[int, ...] = ()
    grant_by_part: dict[int, tuple[str, int]] = field(default_factory=dict)
    grant_by_part_slot: dict[tuple[int, int], tuple[str, int]] = field(default_factory=dict)
    count_by_item: dict[str, int] = field(default_factory=dict)
    check_stage_by_part: dict[int, int] = field(default_factory=dict)
    missable: frozenset[int] = frozenset()
    drag_parts_by_stage: dict[int, int] = field(default_factory=dict)
    # The part items a stage's drag races count, when any stage's drags need parts.
    drag_counted_items: tuple[str, ...] = ()


@dataclass(frozen=True, eq=False)
class CareerPlan:
    context: PlanContext
    # The races an unlock item opens: the client parks each until its item arrives.
    item_races: tuple[Race, ...]
    leagues: Leagues
    placement: Placement
    requirements: dict[int, StageRequirements]
    unlocks: Unlocks
    shuffles: Shuffles
    # The regular wins at the SUV stage that own an SUV; None when any car may run SUV races.
    suv_wins: int | None
    perf: PerfParts

    @cached_property
    def item_race_by_index(self) -> dict[RaceIndex, Race]:
        return {r.index: r for r in self.item_races}

    @cached_property
    def races_by_stage(self) -> dict[int, list[Race]]:
        stage_by_index = self.placement.stage_by_index
        return {stage.number: [r for r in self.item_races if stage_by_index[r.index] == stage.number]
                for stage in self.context.data.career.stages}

    # The race whose win ends each stage.
    @cached_property
    def stage_end_by_stage(self) -> dict[int, Race]:
        career = self.context.data.career
        ends = {}
        for stage in career.stages:
            if stage.number == career.prologue_end.stage:
                ends[stage.number] = career.prologue_end
            elif career.advances_on_grand_final(stage.number):
                ends[stage.number] = career.grand_final
            else:
                ends[stage.number] = self.leagues[stage.number].last
        return ends

    # The stages whose end race this seed changes from the vanilla career's.
    @cached_property
    def changed_stage_ends(self) -> dict[int, Race]:
        vanilla = self.context.data.career.vanilla_stage_ends
        return {stage: race for stage, race in self.stage_end_by_stage.items() if race.index not in vanilla}

    @cached_property
    def unlock_items(self) -> frozenset[str]:
        return frozenset(self.unlocks.item_by_index.values())

    # The items of the stage's first n sponsor race slots, those this seed makes.
    def sponsor_slot_items(self, stage: int, n: int) -> list[str]:
        return [name for name in (ids.sponsor_slot_name(stage, k) for k in range(n)) if name in self.unlock_items]

    # The unlock items each stage's required wins need.
    @cached_property
    def stage_required_items(self) -> dict[int, frozenset[str]]:
        return {stage: frozenset([self.unlocks.item_by_index[r.index] for r in requirements.required]
                                 + self.sponsor_slot_items(stage, requirements.targets[WinCounter.SPONSOR]))
                for stage, requirements in self.requirements.items()}

    @cached_property
    def career_writes(self) -> tuple[dict[str, Any], ...]:
        from .writes import career_writes
        return tuple(career_writes(self))

    @cached_property
    def race_unlock_items(self) -> list[tuple[RaceIndex, int]]:
        name_to_id = ids.item_name_to_id()
        base = ids.item_base()
        item_by_index = self.unlocks.item_by_index
        return sorted((r.index, name_to_id[item_by_index[r.index]] - base) for r in self.item_races)

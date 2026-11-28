"""Player options for the NFSU2 world.

The option class docstrings are player-facing: Archipelago shows them in the
options creator and the template YAML.
"""

import logging
from dataclasses import dataclass, fields

from Options import (Choice, DefaultOnToggle, ItemsAccessibility, OptionGroup,
                     PerGameCommonOptions, Range, Toggle, Visibility)

from .career import CHOICES, OPTION_GROUPS, PLANNER_FLAGS, RANGES, CareerOptions
from .gamedata import game_data

CAREER_DEFAULTS = {field.name: field.default for field in fields(CareerOptions)}


# A Choice, Range or toggle base with career/model.py's keys, bounds and default: Archipelago merges a base's keys.
def career_option(name: str, choice: type[Choice] = Choice) -> type:
    default = CAREER_DEFAULTS[name]
    if name in CHOICES:
        keys = CHOICES[name]
        attrs = {f"option_{key}": number for number, key in enumerate(keys)}
        attrs["default"] = keys.index(default)
        return type(choice)(f"{choice.__name__}_{name}", (choice,), attrs)
    if name in RANGES:
        start, end = RANGES[name]
        return type(Range)(f"Range_{name}", (Range,), {"range_start": start, "range_end": end, "default": default})
    return DefaultOnToggle if default else Toggle


class NFSU2Accessibility(ItemsAccessibility):
    """
    Set rules for reachability of your items/locations.

    full - every location can be reached. Needs stage_exit_checks: auto_send;
    with missable, full is lowered to items.

    minimal - only what your goal needs can be reached.

    items - every item that matters can be reached; some locations may not be.
    """


class RaceOrder(career_option("race_order")):
    """
    Whether races move between career stages.

    vanilla - every race stays in its usual stage.

    shuffled - a race swaps stages only with a race of its kind (sponsor with
    sponsor, SUV with SUV); each stage keeps its usual mix. Recommended.

    full - races move freely; a stage's win requirements fit the races it
    gets. Sponsor races: see sponsor_races.
    """

    display_name = "Race Order"


class RaceSanity(career_option("race_sanity")):
    """
    How race unlock items are grouped. A locked race opens when its item
    arrives.

    by_stage_and_type - one item per stage and race type ("Stage 3 Drift
    Races").

    full - one item per race ("Stage 3 Circuit 2"). Many more items.

    Both: a stage's final race that is a check has its own item ("Stage 3
    Finale").
    """

    display_name = "Race Sanity"


class RequiredStages(Range):
    """
    How far through the career you must get. Six stages, 0 to 5.

    6 - win Stage 5's grand final.

    3 - clear Stages 0, 1 and 2. Any N: clear Stages 0 to N-1.

    Later stages still hold checks; you need not reach them.
    """

    display_name = "Required Stages"
    range_start = 1
    range_end = len(game_data().career.stages)
    default = range_end


class StageAdvanceRaces(career_option("stage_advance_races")):
    """
    Race wins a stage needs before its final race opens, as a share of the
    races the seed places there (rounded down, at least 1). 100: one win per
    race. A stage's three sponsor race checks count as races.

    Any of the stage's races count; the rest are optional checks. Hidden races
    count if found, and are never needed. With stage_requirement:
    vanilla_or_less, never more wins than the retail game.
    """

    display_name = "Stage Quota (%)"


class StageExitChecks(career_option("stage_exit_checks")):
    """
    What happens to the checks you skipped when you clear a stage. The game
    offers only races of your current stage.

    auto_send - they are sent for you. Any check can hold anything.

    missable - they are lost, so they hold only filler. Progression is in
    checks the stage cannot be left without: its win counts up to what its
    final race needs, and the final race.

    Not related to Archipelago's !release.
    """

    display_name = "Stage Exit Checks"


class SponsorRaces(career_option("sponsor_races")):
    """
    How sponsor races become checks.

    per_slot - Stages 2 to 5 keep 11 sponsor races each, with the usual mix of
    race types, under every race_order; the seed picks the races. A signed
    sponsor offers 3 of them, by sponsor. Per stage, 3 checks: your 1st, 2nd and
    3rd sponsor race won there, any sponsor. The races open with "Sponsor Race
    1 (Stage 3)"-style items and need a signed sponsor.

    all_plain - no sponsor races: they are ordinary races and checks, no
    sponsor needed. Signing a sponsor still pays and still gives a garage slot.
    """

    display_name = "Sponsor Races"


class StageRequirement(career_option("stage_requirement")):
    """
    Whether a stage may ask for more race wins than the retail game. A stage's
    final race, its URL races and many shop parts open after a number of wins
    at the stage; the seed fits those numbers to its races.

    vanilla_or_less - never more than the retail game; a stage with extra
    races has optional ones.

    match_seed - the numbers follow the seed up or down, and the stage's other
    unlocks scale with them.

    Nothing needs more wins than the stage's final race.
    """

    display_name = "Stage Requirement"


class SuvRaces(career_option("suv_races")):
    """
    The 13 SUV races.

    vanilla - as in the retail game: offered only while you drive an SUV, and a
    win counts toward nothing. The SUVs unlock at Stage 2, so SUV races are
    never placed before it.

    any_car - any car can race them; a win counts toward the stage's win
    requirements.
    """

    display_name = "SUV Races"


class UrlRaces(career_option("url_races")):
    """
    Which races make up each stage's Underground Racing League (URL).

    vanilla - the 24 retail URL races. Not checks.

    shuffled - Stages 2 to 5 each get a new league of circuits and sprints from
    the whole career: 3, 5, 7 and 9 races, each opening after the usual wins
    and unlocking the usual cars. League races open by wins and are not checks,
    except the top one: the stage's final race, which needs its item and is a
    check ("Stage 3 Finale"). Stage 5's opens the last race of the career. The
    24 retail URL races become ordinary races and checks.

    A league race is never a sponsor race, a race that stays hidden, or (with
    suv_races: vanilla) an SUV race. shuffled needs race_order: shuffled or
    full; with race_order: vanilla, url_races is vanilla.
    """

    display_name = "URL Races"


class UrlRaceLaps(career_option("url_race_laps")):
    """
    Laps per leg of the 24 retail URL races, wherever they are placed.

    vanilla - the game's 3 to 6.

    one - one lap per leg. A one-lap race shows in the game as a sprint and
    runs normally.
    """

    display_name = "URL Race Laps"


class CircuitRaceLaps(career_option("circuit_race_laps")):
    """
    Laps in every other circuit race, SUV circuits included.

    vanilla - the game's 2 to 5.

    one - one lap. A one-lap race shows in the game as a sprint and runs
    normally.
    """

    display_name = "Circuit Race Laps"


# VANILLA: start_order - starting races come from the earliest stages of a fixed 0..5 order; revisit when start_order is randomized.
class StartingRaces(career_option("starting_races")):
    """
    Races open at the start, picked from the races reachable in the earliest
    stages: at least this many, as a group item can open several. With
    stage_exit_checks: missable or per_race_checks: false, every Stage 0 race
    is open too.
    """

    display_name = "Starting Races"


class PerfSanity(career_option("perf_sanity")):
    """
    Whether buying performance parts gives checks. The shops sell 54
    performance parts (engine, brakes, tires and so on) at their usual stages.

    off - buying a part is not a check.

    career - buying each part the first time is a check, on any car: 54 checks.

    per_car - each of your five garage slots has its own 54 checks and part
    items ("... (Slot 2)"): 270 of each. A slot's checks need that slot: sign a
    sponsor at each sponsor stage before it. A slot's parts go on the car in
    it; an item for a slot you do not have yet waits for it.

    A purchase costs the usual price and gives nothing; the part comes with its
    item, on every car (per_car: on its slot's car).

    Some parts go on sale only after a number of wins at a stage. When the seed
    does not require that many, the check is missable, holds only filler, and
    its hint says so.
    """

    display_name = "Performance Part Sanity"


class DragPartRequirement(career_option("drag_part_requirement")):
    """
    Performance part items logic expects you to hold before a stage's drag
    races count as winnable. From Stage 2 on, drag opponents get faster every
    stage; your car has only the parts you received.

    100 - 17, 22, 44 and 54 of the starting car's 54 part items at Stages 2
    to 5. Lower values scale these down. 0 turns it off: a drag can be in logic
    before your car can win it.

    These parts become progression. Used only when perf_sanity is not off.
    """

    display_name = "Drag Part Requirement (%)"


class PerRaceChecks(career_option("per_race_checks")):
    """
    Whether each race won is a check.

    Win-count checks always exist: "Stage 3 Race Win 5" once you have won any
    five regular races at Stage 3, "Stage 3 URL Win 2" likewise for URL races.
    They carry most progression: a stage ends after a number of wins, not
    particular races.

    true - every race won is also its own check, "Stage 5 Grand Final"
    included. With stage_exit_checks: missable, a race check holds progression
    only if the stage cannot be left without winning it.

    false - races still need their items; a win sends nothing of its own.
    """

    display_name = "Per-Race Checks"


class PerfProgressive(career_option("perf_progressive")):
    """
    Whether performance part items are progressive.

    true - one repeating item per category ("Progressive Engine Part"); each
    copy gives the next part, cheapest first.

    false - one item per part ("Engine: Blueprint the Block"), in any order.

    Used only when perf_sanity is not off.
    """

    display_name = "Progressive Performance Parts"


class HiddenRaces(career_option("hidden_races")):
    """
    The 33 hidden races: 1, 4, 8, 10 and 10 at Stages 0 and 2 to 5, with no
    pin on the map or minimap. Drive into a start to find one; the radio
    sometimes names its district as you enter a neighbourhood.

    not_ap - hidden in their usual stage, not checks. A win counts toward the
    stage's race wins.

    vanilla - as not_ap, and each win is a check ("Stage 3 Hidden 2"). With
    stage_exit_checks: auto_send, sent when you leave their stage, and any item.
    With missable, filler only (four have no radio clue). No checks with
    per_race_checks: false.

    unhidden - ordinary races with a map pin: locked behind items, moved and
    checked like any other.
    """

    display_name = "Hidden Races"


class CashFillerMultiplier(Range):
    """
    Credits per "Cash" filler item: 150 (the city's average money pickup)
    times this. Raise it if you are short of money for parts.
    """

    display_name = "Cash Filler Multiplier"
    range_start = 1
    range_end = 10
    default = 1


class RacePayoutMultiplier(career_option("race_payout_multiplier")):
    """
    Multiplies every race's prize money, sponsor per-race payments included; a
    race that pays nothing still pays nothing.
    """

    display_name = "Race Payout Multiplier"


class ShuffleChoice(Choice):
    """An off/on shuffle. While off it is left out of the spoiler log."""

    def __init__(self, value: int) -> None:
        super().__init__(value)
        if not self.value:
            self.visibility = Visibility.all & ~Visibility.spoiler


class CarShuffle(career_option("car_shuffle", ShuffleChoice)):
    """
    Which race unlocks which car.

    off - each car unlocks at its usual place in the URL league.

    on - the 24 cars the career unlocks trade places; any can come early or
    late. The 7 cars on sale from the start stay. With suv_races: vanilla the 3
    SUVs still unlock early in Stage 2.
    """
    display_name = "Car Shuffle"


class PerfPartShuffle(career_option("perf_part_shuffle", ShuffleChoice)):
    """
    When each performance part level goes on sale.

    off - the usual order.

    on - the 27 part levels trade unlock requirements: a top part can sell
    early, a basic one late. Prices stay with their parts; a shop sells only
    what it stocks. The three outrun offers list other performance categories.
    """
    display_name = "Performance Part Shuffle"


class CosmeticShuffle(career_option("cosmetic_shuffle", ShuffleChoice)):
    """
    When each visual part goes on sale.

    off - the usual order.

    on - unlock requirements trade places within each kind: vinyls, paint
    types, part colours, and the other body parts, rims and lights. Every stage
    still sells enough visual rating for its required DVD shoots.
    """
    display_name = "Cosmetic Shuffle"


@dataclass
class NFSU2Options(PerGameCommonOptions):
    accessibility: NFSU2Accessibility
    race_order: RaceOrder
    race_sanity: RaceSanity
    required_stages: RequiredStages
    stage_advance_races: StageAdvanceRaces
    starting_races: StartingRaces
    stage_exit_checks: StageExitChecks
    per_race_checks: PerRaceChecks
    suv_races: SuvRaces
    hidden_races: HiddenRaces
    url_races: UrlRaces
    url_race_laps: UrlRaceLaps
    circuit_race_laps: CircuitRaceLaps
    stage_requirement: StageRequirement
    sponsor_races: SponsorRaces
    perf_sanity: PerfSanity
    perf_progressive: PerfProgressive
    drag_part_requirement: DragPartRequirement
    cash_filler_multiplier: CashFillerMultiplier
    race_payout_multiplier: RacePayoutMultiplier
    car_shuffle: CarShuffle
    perf_part_shuffle: PerfPartShuffle
    cosmetic_shuffle: CosmeticShuffle


NFSU2_OPTION_GROUPS = [OptionGroup(group, [NFSU2Options.type_hints[name] for name in names])
                       for group, names in OPTION_GROUPS.items()]


def settle_options(options: NFSU2Options, player_name: str) -> None:
    if options.stage_exit_checks != options.stage_exit_checks.option_auto_send and \
            options.accessibility == options.accessibility.option_full:
        options.accessibility.value = options.accessibility.option_items
        logging.warning(
            f"NFSU2 ({player_name}): accessibility full lowered to "
            f"items. With stage_exit_checks: missable, checks skipped in a "
            f"stage are lost when the career moves on, so not every "
            f"location can be guaranteed. Use stage_exit_checks: auto_send "
            f"for full.")
    if options.url_races == options.url_races.option_shuffled and not career_options(options).url_shuffled:
        options.url_races.value = options.url_races.option_vanilla
        logging.warning(
            f"NFSU2 ({player_name}): url_races shuffled needs "
            f"race_order shuffled or full; with race_order vanilla the "
            f"retail URL league plays (url_races vanilla).")


def career_options(options: NFSU2Options) -> CareerOptions:
    values = {}
    for field in fields(CareerOptions):
        if field.name in PLANNER_FLAGS:
            continue
        option = getattr(options, field.name)
        if field.name in CHOICES:
            values[field.name] = option.current_key
        elif field.type == "bool":
            values[field.name] = bool(option.value)
        else:
            values[field.name] = option.value
    return CareerOptions(**values)

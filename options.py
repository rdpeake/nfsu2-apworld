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

    **Full:** ensure everything can be reached and acquired. Needs Stage Exit
    Checks: auto_send; with missable it is lowered to items, because checks you
    skip in a stage are lost.

    **Minimal:** ensure what is needed to reach your goal can be acquired.

    **Items:** ensure all logically relevant items can be acquired. Some
    locations may be inaccessible.
    """


class RaceOrder(career_option("race_order")):
    """
    Whether races move between career stages.

    vanilla - every race stays in its usual stage.

    shuffled - a race only swaps stages with a race of the same kind (sponsor
    with sponsor, SUV with SUV), so each stage keeps its usual mix. Recommended.

    full - races move freely between stages; a stage's win requirements adjust
    to the races it gets. Sponsor races are the exception: see Sponsor Races.
    """

    display_name = "Race Order"


class RaceSanity(career_option("race_sanity")):
    """
    How race unlock items are grouped. Races start locked until their item
    arrives.

    by_stage_and_type - one item per stage and race type, such as "Stage 3
    Drift Races".

    full - one item per race, such as "Stage 3 Circuit 2". Many more items.

    Either way a stage's final race that is a check has its own item ("Stage 3
    Finale").
    """

    display_name = "Race Sanity"


class RequiredStages(Range):
    """
    How far through the career you must get. The career has six stages, 0 to 5.

    At 6 you must win the last race of Stage 5; at 3, clear Stages 0, 1 and 2.
    Later stages still hold checks, but you need not reach them.
    """

    display_name = "Required Stages"
    range_start = 1
    range_end = len(game_data().career.stages)
    default = range_end


class StageAdvanceRaces(career_option("stage_advance_races")):
    """
    How many race wins a stage needs before its final race opens: this share of
    the races the seed places in the stage (rounded down, at least one). At 100,
    one win per race. Each stage's three sponsor race checks count as races.

    Any of the stage's races count, so the rest are optional checks. Hidden races
    count if you find them but are never needed. With Stage Requirement:
    vanilla_or_less it never asks for more wins than the retail game.
    """

    display_name = "Stage Quota (%)"


class StageExitChecks(career_option("stage_exit_checks")):
    """
    What happens to the checks you skipped when you clear a stage. The game only
    offers races of your current stage, so once you move on the rest are gone.

    auto_send - they are sent for you, so whatever they held still reaches its
    player. Any check can hold anything.

    missable - they are lost. Checks you can skip only hold filler; important
    items are in checks the stage cannot be left without, such as its win-count
    checks up to what its final race needs, and the final race itself.

    This is unrelated to Archipelago's !release command.
    """

    display_name = "Stage Exit Checks"


class SponsorRaces(career_option("sponsor_races")):
    """
    How sponsor races become checks.

    per_slot - each of Stages 2 to 5 keeps 11 sponsor races with its usual mix
    of race types, under every Race Order, but the seed picks which races they
    are. A signed sponsor offers only 3 of them, and which 3 depends on the
    sponsor. Each stage has 3 checks: your 1st, 2nd and 3rd sponsor race won
    there, whichever sponsor you signed. The races open with "Sponsor Race 1
    (Stage 3)"-style items and need a signed sponsor.

    all_plain - there are no sponsor races: they become ordinary races and
    checks, with no sponsor needed. Signing one still pays and still gives you a
    garage slot.
    """

    display_name = "Sponsor Races"


class StageRequirement(career_option("stage_requirement")):
    """
    Whether a stage may ask for more race wins than the retail game. A stage's
    final race, its URL races and many shop parts open after a number of wins at
    that stage, and the seed sets those numbers to fit the races it placed.

    vanilla_or_less - never more than the retail game; a stage with extra races
    has optional ones.

    match_seed - the numbers follow the seed up or down, and the stage's other
    unlocks scale with them: longer stages, paced by the seed.

    Nothing ever needs more wins than the stage's final race.
    """

    display_name = "Stage Requirement"


class SuvRaces(career_option("suv_races")):
    """
    What to do with the 13 SUV races.

    vanilla - as in the retail game: one is only offered while you drive an SUV,
    and its win counts toward nothing. The SUVs unlock in Stage 2, so SUV races
    are never placed before it.

    any_car - any car can race them, and their wins count toward the stage's
    win requirements.
    """

    display_name = "SUV Races"


class UrlRaces(career_option("url_races")):
    """
    Which races make up each stage's Underground Racing League (URL).

    vanilla - the 24 retail URL races, which are not checks.

    shuffled - Stages 2 to 5 each get a new league of circuits and sprints from
    the whole career, with the usual number of races (3, 5, 7 and 9), each
    opening after the usual number of wins and unlocking the usual cars. League
    races open by wins and are not checks, except the top one: the stage's final
    race, which needs its item and is a check ("Stage 3 Finale"). In Stage 5 it
    opens the last race of the career. The 24 retail URL races become ordinary
    races and checks.

    A league race is never a sponsor race, a race that stays hidden, or (with
    SUV Races: vanilla) an SUV race. shuffled needs Race Order shuffled or full;
    with Race Order vanilla the URL races stay vanilla.
    """

    display_name = "URL Races"


class UrlRaceLaps(career_option("url_race_laps")):
    """
    Laps in every leg of the 24 retail URL races, wherever they are placed:
    vanilla keeps the game's 3 to 6, one makes each leg a single lap.
    A one-lap race shows in the game as a sprint and runs and completes normally.
    """

    display_name = "URL Race Laps"


class CircuitRaceLaps(career_option("circuit_race_laps")):
    """
    Laps in every other circuit race, SUV circuits included: vanilla keeps the
    game's 2 to 5, one makes each a single lap.
    A one-lap race shows in the game as a sprint and runs and completes normally.
    """

    display_name = "Circuit Race Laps"


# VANILLA: start_order - starting races come from the earliest stages of a fixed 0..5 order; revisit when start_order is randomized.
class StartingRaces(career_option("starting_races")):
    """
    How many races are unlocked at the start, from the earliest stages. Raise it
    for more choice early on.
    """

    display_name = "Starting Races"


class PerfSanity(career_option("perf_sanity")):
    """
    Whether buying performance parts gives checks. The shops sell 54 performance
    parts (engine, brakes, tyres and so on) at their usual stages.

    off - buying a part is not a check.

    career - buying each part the first time is a check, on any car: 54 checks.

    per_car - each of your five garage slots has its own 54 checks and part
    items ("... (Slot 2)"): 270 of each. A slot's checks need that slot, which
    comes from signing a sponsor at each sponsor stage before it. A slot's parts
    go to whatever car is in it, and an item for a slot you do not have yet
    waits for it.

    Buying a part costs its usual price and gives you nothing; the part comes
    when its item arrives, on every car (per_car: on its slot's car).

    A few parts go on sale only after a number of race wins at a stage. When the
    seed does not require that many, the check is missable, holds only filler,
    and its hint says so.
    """

    display_name = "Performance Part Sanity"


class DragPartRequirement(career_option("drag_part_requirement")):
    """
    How many performance part items logic expects you to hold before a stage's
    drag races count as winnable. From Stage 2 on, drag opponents get faster
    every stage while your car has only the parts you have received, and a drag
    is won by the car.

    100 - 17, 22, 44 and 54 of the starting car's 54 part items at Stages 2 to 5.
    Lower values scale those down; 0 turns this off, so a drag can be in logic
    before your car can win it.

    Those parts become progression. Only used when Performance Part Sanity is on.
    """

    display_name = "Drag Part Requirement (%)"


class PerRaceChecks(career_option("per_race_checks")):
    """
    Whether winning each race is a check.

    Win-count checks always exist: "Stage 3 Race Win 5" is sent once you have
    won any five regular races in Stage 3, and "Stage 3 URL Win 2" likewise for
    URL races. They carry most of the progression, because a stage ends after a
    number of wins, not particular races.

    On - every race you win is also its own check. With Stage Exit Checks:
    missable, a race check only holds something important if the stage cannot be
    left without winning it.

    Off - races still need their items, but a win sends nothing of its own.
    """

    display_name = "Per-Race Checks"


class PerfProgressive(career_option("perf_progressive")):
    """
    Whether performance part items are progressive.

    On - one repeating item per kind ("Progressive Engine Part"); each copy gives
    the next part, cheapest first.

    Off - one item per part ("Engine: Blueprint the Block"), arriving in any
    order.

    Only used when Performance Part Sanity is on.
    """

    display_name = "Progressive Performance Parts"


class HiddenRaces(career_option("hidden_races")):
    """
    What to do with the 33 hidden races: 1, 4, 8, 10 and 10 at Stages 0 and 2 to
    5, with no pin on the map or minimap. You find one by driving into its start;
    the only clue is the radio naming its district from time to time as you
    enter a neighbourhood.

    not_ap - they stay hidden in their usual stage and are not checks. A win
    still counts toward the stage's race wins.

    vanilla - as not_ap, and each win is a check ("Stage 3 Hidden 2") that holds
    only filler, since they are hard to find (four have no radio clue). With
    Stage Exit Checks: auto_send they are sent when you leave their stage and may
    hold anything. No checks with Per-Race Checks off.

    unhidden - they become ordinary races with a map pin, locked behind items,
    moved and checked like any other.
    """

    display_name = "Hidden Races"


class CashFillerMultiplier(Range):
    """
    How much each "Cash" filler item gives: 150 credits, the average money pickup
    in the city, times this. Raise it if you are short of money for parts.
    """

    display_name = "Cash Filler Multiplier"
    range_start = 1
    range_end = 10
    default = 1


class RacePayoutMultiplier(career_option("race_payout_multiplier")):
    """
    Multiplies every race's prize money, sponsor per-race payments included;
    races that pay nothing still pay nothing. Raise it if you are short of money
    for parts.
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

    on - the 24 cars you unlock in the career trade places, so any of them can
    come early or late. The 7 cars on sale from the start are unchanged. With SUV
    Races: vanilla the 3 SUVs still unlock early in Stage 2.
    """
    display_name = "Car Shuffle"


class PerfPartShuffle(career_option("perf_part_shuffle", ShuffleChoice)):
    """
    When each performance part level goes on sale.

    off - the usual order.

    on - the 27 performance part levels trade unlock requirements, so a top part
    can go on sale early and a basic one late. Prices stay with their parts, and
    a shop still only sells what it stocks. The three outrun offers list
    different performance categories.
    """
    display_name = "Performance Part Shuffle"


class CosmeticShuffle(career_option("cosmetic_shuffle", ShuffleChoice)):
    """
    When each visual part goes on sale.

    off - the usual order.

    on - unlock requirements trade places within each kind: vinyls, paint
    types, part colours, and the other body parts, rims and lights. Every stage
    still sells enough visual rating for the magazine and DVD covers it requires.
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

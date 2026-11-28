"""What each item and location means, for a player who has only Archipelago.

`item_descriptions` / `location_descriptions` are one text per name for the
whole game, so every sentence is true under every option combination.
`hint_information` is per seed: it marks the checks the player can miss, and
the performance parts this seed puts behind a hidden shop.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import ids
from .gamedata import RACE_TYPE_DISPLAY, PartLevel, PerfPart, WinCounter, game_data

if TYPE_CHECKING:
    from . import NFSU2World


_ORDINAL = {0: "first", 1: "second", 2: "third", 3: "fourth", 4: "fifth"}


def _race(term: ids.Name) -> str:
    if term.kind == "finale":
        return f"Stage {term.stage}'s finale"
    if term.word == ids.HIDDEN_KIND:
        return f"hidden race {term.n} of Stage {term.stage} (no map pin)"
    return f"the race this seed calls “{term.name}”"


def _fitted(term: ids.Name) -> str:
    if term.slot is None:
        return "fitted on every car in your garage."
    return f"for garage slot {term.slot + 1} only."


def _item(term: ids.Name) -> str:
    if term.kind == "part" and term.progressive:
        return f"The next {term.part.display} part, cheapest first, {_fitted(term)}"
    if term.kind == "part":
        part = term.part
        return f"{part.display} level {part.level}, {_fitted(term)}"
    if term.kind in ("race", "finale"):
        return f"Opens {_race(term)}."
    if term.kind == "group":
        word = ("sponsor" if term.word == ids.SPONSOR_KIND
                else RACE_TYPE_DISPLAY[term.word])
        return f"Opens Stage {term.stage}'s {word} races."
    if term.kind == "sponsor_slot":
        return (f"One more of Stage {term.stage}'s sponsor races, whichever "
                f"sponsor you sign.")
    return f"{game_data().cash_pickup_unit} credits times cash_filler_multiplier."


# A shop condition names a hidden performance shop (gamedata asserts it); one opens per stage.
def _hidden_shop_stage(condition: PartLevel) -> int | None:
    if condition.cond != "shop_open":
        return None
    return game_data().shop.stage_by_hash[condition.value]


def _vanilla_condition(part: PerfPart) -> PartLevel:
    return game_data().shop.perf.categories[part.category].unlock.levels[part.level]


# A stage's finale waits for its required DVD shoots; they need the stage's top DVD's visual stars.
def _dvd_note(stage: int) -> str:
    stars = game_data().career.stages[stage].required_visual_rating
    if not stars:
        return ""
    unit = "star" if stars == 1 else "stars"
    return f" Needs Stage {stage}'s DVD shoots done first ({stars:g} visual {unit})."


def _location(term: ids.Name) -> str:
    if term.kind == "part":
        part = term.part
        head = (f"Buy the {part.text} ({part.display} level "
                f"{part.level}) in a performance shop for "
                f"{part.price:,} credits")
        if term.slot is not None:
            head += f" while driving the car in garage slot {term.slot + 1}"
        text = head + "; the part arrives as its item, not from the purchase."
        shop_stage = _hidden_shop_stage(_vanilla_condition(part))
        if shop_stage is not None:
            text += (f" With perf_part_shuffle off, needs the hidden Stage {shop_stage} "
                     f"performance shop found first.")
        return text
    if term.kind == "race":
        return f"Win {_race(term)}."
    if term.kind == "finale":
        return f"Win {_race(term)}.{_dvd_note(term.stage)}"
    if term.kind == "sponsor_slot":
        return f"Win your {_ORDINAL[term.n]} sponsor race of Stage {term.stage}."
    if term.kind == "win":
        kind = "regular race" if term.word == WinCounter.REGULAR else "URL race"
        plural = "" if term.n == 1 else "s"
        text = f"Win {term.n} {kind}{plural} at Stage {term.stage}."
        league = game_data().career.stages[term.stage].league
        # Past the rungs, the next URL win is the finale's.
        if term.word == WinCounter.URL and term.n > len(league.rungs):
            text += _dvd_note(term.stage)
        return text
    stage = game_data().career.grand_final.stage
    return (f"Win Stage {stage}'s grand final, which opens once Stage {stage}'s finale is won; "
            f"its win clears Stage {stage}.")


def item_descriptions() -> dict[str, str]:
    return {term.name: _item(term) for term in ids.vocabulary(items=True)}


def location_descriptions() -> dict[str, str]:
    out = {term.name: _location(term) for term in ids.vocabulary(items=False)}
    stage = game_data().career.grand_final.stage
    out[ids.CAREER_COMPLETE] = f"Clear the last required stage; Stage {stage} clears on its grand final's win."
    return out


def hint_information(world: NFSU2World) -> dict[int, str]:
    """`Missable N%` (N the Stage Quota; `Missable` at 100%) on every check
    the player can miss, except a sponsor slot, which is missable in the
    retail game too; `Find hidden Stage S perf shop` on every performance part check
    this seed's unlock table puts behind a hidden performance shop."""
    plan = world.plan
    table = ids.location_name_to_id()
    missable = (f"Missable {plan.context.options.stage_advance_races}%"
                if not plan.context.options.every_race_required else "Missable")
    sponsor = world.location_name_groups["Sponsor Wins"]
    part_by_name = {term.name: term.part for term in ids.vocabulary(items=False) if term.kind == "part"}
    out: dict[int, list[str]] = {}
    for location in world.seed_locations:
        if location.name not in table:
            continue
        notes = out.setdefault(table[location.name], [])
        if location.missable and location.name not in sponsor:
            notes.append(missable)
        part = part_by_name.get(location.name)
        if part is not None:
            shop_stage = _hidden_shop_stage(plan.shuffles.perf_condition(game_data(), part.category, part.level))
            if shop_stage is not None:
                notes.append(f"Find hidden Stage {shop_stage} perf shop")
    return {location_id: "; ".join(notes) for location_id, notes in out.items() if notes}

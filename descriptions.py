"""What each item and location means, for a player who has only Archipelago.

`item_descriptions` / `location_descriptions` are one text per name for the
whole game, so every sentence is true under every option combination.
`hint_information` is per seed: it marks the checks the player can miss.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import ids
from .gamedata import RACE_TYPE_DISPLAY, WinCounter, game_data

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
    return f"{game_data().cash_pickup_unit} credits times Cash Filler Multiplier."


def _location(term: ids.Name) -> str:
    if term.kind == "part":
        part = term.part
        head = (f"Buy the {part.text} ({part.display} level "
                f"{part.level}) in a performance shop for "
                f"{part.price:,} credits")
        if term.slot is not None:
            head += f" while driving the car in garage slot {term.slot + 1}"
        return head + "; the part arrives as its item, not from the purchase."
    if term.kind in ("race", "finale"):
        return f"Win {_race(term)}."
    if term.kind == "sponsor_slot":
        return f"Win your {_ORDINAL[term.n]} sponsor race of Stage {term.stage}."
    if term.kind == "win":
        kind = "regular races" if term.word == WinCounter.REGULAR else "URL races"
        return f"Win {term.n} {kind} at Stage {term.stage}."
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
    retail game too."""
    plan = world.plan
    table = ids.location_name_to_id()
    text = (f"Missable {plan.context.options.stage_advance_races}%"
            if not plan.context.options.every_race_required else "Missable")
    sponsor = world.location_name_groups["Sponsor Wins"]
    return {table[name]: text for name in [location.name for location in world.seed_locations if location.missable]
            if name in table and name not in sponsor}

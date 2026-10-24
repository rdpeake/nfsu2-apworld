"""The frozen id table (`data/ids.json`) and every item and location name; ids are only appended, by
`tools/make_ids.py`."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from typing import Any, NamedTuple

from .gamedata import (CANDIDATE_LIST_SIZE, COUNTER_CAP, N_GARAGE_SLOTS, RACE_TYPE_DISPLAY, PerfCategory, PerfPart,
                       WinCounter, game_data, load_json)

SCHEME_VERSION = 1

#: frozen order: the position is the kind code in a race id
RACE_KINDS = ("Circuit", "Sprint", "Street X", "Drag", "Drift",
              "SUV Circuit", "SUV Sprint", "SUV Drift", "Hidden")
#: frozen order: the position is the counter code in a win id
WIN_COUNTERS = (WinCounter.REGULAR, WinCounter.URL)
WIN_WORD = {WinCounter.REGULAR: "Race", WinCounter.URL: "URL"}
FILLER = "Cash"
HIDDEN_KIND = "Hidden"
#: the race-group kind of a stage's sponsor races, beside the race type names
SPONSOR_KIND = "SPONSOR"
GAME = "Need for Speed Underground 2"
CAREER_COMPLETE = "Career Complete"
VICTORY = "Victory"
# Universal Tracker's out-of-logic item: held, a drag race counts without its stage's drag parts.
DRAG_PARTS_WAIVED = "Drag Parts Waived"


@lru_cache(maxsize=None)
def item_name_to_id() -> dict[str, int]:
    return dict(load_json("ids")["items"])


@lru_cache(maxsize=None)
def location_name_to_id() -> dict[str, int]:
    return dict(load_json("ids")["locations"])


def item_base() -> int:
    return load_json("ids")["item_base"]


def location_base() -> int:
    return load_json("ids")["location_base"]


@lru_cache(maxsize=None)
def scheme() -> dict[str, Any]:
    """What the client and the room compare when they meet."""
    table = load_json("ids")
    canonical = json.dumps({"items": table["items"], "locations": table["locations"]},
                           sort_keys=True, separators=(",", ":"))
    return {"version": SCHEME_VERSION,
            "hash": hashlib.sha256(canonical.encode()).hexdigest()[:16],
            "item_base": table["item_base"],
            "location_base": table["location_base"]}


def grand_final_name() -> str:
    return f"Stage {game_data().career.grand_final.stage} Grand Final"


def race_name(stage: int, kind: str, n: int) -> str:
    return f"Stage {stage} {kind} {n}"


def cleared_event(stage: int) -> str:
    return f"Stage {stage} Cleared"


# The event a win of the stage's league's last race gives.
def league_won_event(stage: int) -> str:
    if game_data().career.advances_on_grand_final(stage):
        return f"{grand_final_name()} Offered"
    return cleared_event(stage)


def garage_slot_event(garage_slot: int) -> str:
    return f"Garage Slot {garage_slot + 1}"


def race_group_name(stage: int, kind: str) -> str:
    word = "Sponsor" if kind == SPONSOR_KIND else RACE_TYPE_DISPLAY[kind]
    return f"Stage {stage} {word} Races"


def league_last_name(stage: int) -> str:
    return f"Stage {stage} Finale"


def sponsor_slot_name(stage: int, k: int) -> str:
    return f"Sponsor Race {k + 1} (Stage {stage})"


def win_name(stage: int, counter: WinCounter, n: int) -> str:
    return f"Stage {stage} {WIN_WORD[counter]} Win {n}"


def _slot(name: str, slot: int | None) -> str:
    return name if slot is None else f"{name} (Slot {slot + 1})"


def part_item_name(part: PerfPart | PerfCategory, slot: int | None = None,
                   progressive: bool = False) -> str:
    if progressive:
        return _slot(f"Progressive {part.display} Part", slot)
    return _slot(f"{part.display}: {part.text}", slot)


def part_location_name(part: PerfPart, slot: int | None = None) -> str:
    return _slot(f"Buy {part.display}: {part.text}", slot)


def part_slots(car_slots: tuple[int, ...]) -> tuple[int | None, ...]:
    """The garage slots a part has checks and items for: each of
    `car_slots` under `per_car`, else one unscoped (None)."""
    return car_slots or (None,)


class Name(NamedTuple):
    name: str
    kind: str              # race finale grand_final win sponsor_slot group part filler
    stage: int | None = None
    word: str | None = None    # race kind, group race type, or win counter
    n: int = 0                 # race ordinal, sponsor slot (0-based) or win count
    slot: int | None = None    # garage slot of a part name
    part: PerfPart | PerfCategory | None = None
    progressive: bool = False


def _stage_numbers() -> list[int]:
    return [stage.number for stage in game_data().career.stages]


def _race_names() -> list[Name]:
    out = []
    for stage in _stage_numbers():
        if stage in game_data().career.win_stages:
            out.append(Name(league_last_name(stage), "finale", stage))
        for kind in RACE_KINDS:
            for n in range(1, CANDIDATE_LIST_SIZE + 1):
                out.append(Name(race_name(stage, kind, n), "race", stage, kind, n))
    return out


def _sponsor_names() -> list[Name]:
    return [Name(sponsor_slot_name(stage, k), "sponsor_slot", stage, n=k)
            for stage in _stage_numbers()
            for k in range(game_data().career.sponsor_race_slots)]


def _progressive_parts() -> list[PerfCategory]:
    return sorted(game_data().shop.perf.categories.values(), key=lambda c: c.category)


@lru_cache(maxsize=None)
def vocabulary(items: bool) -> tuple[Name, ...]:
    """Every item (or location) name in the table, with what it names."""
    out: list[Name] = []
    if items:
        for stage in _stage_numbers():
            for kind in game_data().races.types + (SPONSOR_KIND,):
                out.append(Name(race_group_name(stage, kind), "group", stage, kind))
        out += _sponsor_names()
        for slot in (None, *range(N_GARAGE_SLOTS)):
            for part in game_data().shop.perf.parts:
                out.append(Name(part_item_name(part, slot), "part", slot=slot, part=part))
            for part in _progressive_parts():
                out.append(Name(part_item_name(part, slot, True), "part",
                                slot=slot, part=part, progressive=True))
        out.append(Name(FILLER, "filler"))
        out += _race_names()
        return tuple(out)
    out += _sponsor_names()
    for slot in (None, *range(N_GARAGE_SLOTS)):
        for part in game_data().shop.perf.parts:
            out.append(Name(part_location_name(part, slot), "part", slot=slot, part=part))
    out += _race_names()
    grand_final = game_data().career.grand_final
    out.append(Name(grand_final_name(), "grand_final", grand_final.stage))
    for stage in _stage_numbers():
        for counter in WIN_COUNTERS:
            for n in range(1, COUNTER_CAP[counter] + 1):
                out.append(Name(win_name(stage, counter, n), "win", stage, counter, n))
    return tuple(out)


def _groups_of(term: Name, items: bool) -> list[str]:
    stage = f"Stage {term.stage}"
    if term.kind in ("race", "finale", "grand_final"):
        if term.kind != "race":
            kind = "Finales"
        elif term.word.startswith("SUV "):
            kind = "SUV"
        else:
            kind = term.word
        return [stage, "Races", kind]
    if term.kind == "sponsor_slot":
        return [stage, "Sponsor", "Races"] + ([] if items else ["Wins", "Sponsor Wins"])
    if term.kind == "win":
        return [stage, "Wins", f"{WIN_WORD[term.word]} Wins"]
    if term.kind == "group":
        word = ("Sponsor" if term.word == SPONSOR_KIND
                else RACE_TYPE_DISPLAY[term.word])
        return [stage, word, "Races"]
    if term.kind == "part":
        if items and term.slot is not None:
            return ["Performance Parts", f"Slot {term.slot + 1} Parts"]
        return ["Performance Parts"]
    return []


def _groups(items: bool) -> dict[str, set[str]]:
    groups: dict[str, set[str]] = {}
    for term in vocabulary(items):
        for group in _groups_of(term, items):
            groups.setdefault(group, set()).add(term.name)
    return groups


def item_name_groups() -> dict[str, set[str]]:
    return _groups(items=True)


def location_name_groups() -> dict[str, set[str]]:
    return _groups(items=False)

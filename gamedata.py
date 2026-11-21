from __future__ import annotations

import json
import pkgutil
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, NamedTuple

from .bundle import COND_KIND_TARGETS, REWARD_DDAY, REWARD_URL


class WinCounter(StrEnum):
    REGULAR = "regular_wins"
    SPONSOR = "sponsor_wins"
    URL = "url_wins"


# The game runs a URL record in URL mode, which a drift never finishes and which drops a drag's or street X's rules.
URL_CAPABLE_RACE_TYPES = frozenset({"CIRCUIT", "SPRINT"})
RACE_TYPE_DISPLAY = {"CIRCUIT": "Circuit", "SPRINT": "Sprint", "STREETX": "Street X", "DRAG": "Drag", "DRIFT": "Drift"}

# A counter array holds this many wins: a threshold above it never holds.
COUNTER_CAP = {WinCounter.REGULAR: 35, WinCounter.SPONSOR: 4, WinCounter.URL: 10}
N_GARAGE_SLOTS = 5

# The game gathers one offer group's candidates into a list this long with no bound check: one more crashes it.
CANDIDATE_LIST_SIZE = 32
CATEGORY_SUV = 5
CATEGORY_NAMES = {0: "CIRCUIT", 1: "DRAG", 2: "DRIFT", 3: "SPRINT", 4: "STREETX", 5: "SUV", 6: "SPON_CIRCUIT",
                  7: "SPON_DRAG", 8: "SPON_DRIFT", 9: "SPON_SPRINT", 10: "SPON_STREETX"}
PLAIN_CATEGORY_BY_TYPE = {"CIRCUIT": 0, "DRAG": 1, "DRIFT": 2, "SPRINT": 3, "STREETX": 4}
SPONSOR_OFFER_CATEGORY_BY_TYPE = {"CIRCUIT": 6, "DRAG": 7, "DRIFT": 8, "SPRINT": 9, "STREETX": 10}

COUNTER_BY_CONDITION = {"count_regular_wins": WinCounter.REGULAR,
                        "count_url_wins": WinCounter.URL,
                        "count_sponsor_wins": WinCounter.SPONSOR}


def read_data(relative: str) -> bytes:
    if __package__:
        raw = pkgutil.get_data(__package__, relative)
        if raw is not None:
            return raw
    path = Path(__file__).resolve().parent / relative
    if not path.exists():
        raise FileNotFoundError(f"{relative} is missing from the world package")
    return path.read_bytes()


@lru_cache(maxsize=None)
def load_json(name: str) -> Any:
    return json.loads(read_data(f"data/{name}.json").decode("utf-8"))


def hex_int(value: str | int) -> int:
    return value if isinstance(value, int) else int(value, 16)


@dataclass(frozen=True)
class UnlockCondition:
    kind: str
    regular_wins: int = 0
    sponsor_wins: int = 0
    url_wins: int = 0


@dataclass(frozen=True, eq=False)
class MapRegion:
    number: int
    name: str
    opens_at: int


@dataclass(frozen=True, eq=False)
class RegionEdge:
    a: MapRegion
    b: MapRegion
    opens_at: int


# The game's districts as the career barriers divide them, and the stage each barrier between two opens at.
@dataclass(frozen=True, eq=False)
class CityMap:
    regions: tuple[MapRegion, ...]
    start: MapRegion
    edges: tuple[RegionEdge, ...]


# One career event: a race, or one of the prologue's two story events.
@dataclass(frozen=True, eq=False)
class Race:
    index: int
    id: int
    name: str
    type_name: str
    is_suv: int
    reward: int
    cond_type: int
    cond_value: int
    cond: UnlockCondition
    stage: int
    is_hidden: int
    # Its map pin: of the offered races sharing a pin the game starts the lowest-index one.
    marker: int
    opponent_multipliers: tuple[int, ...]
    # Each leg's laps, legs in the order they are raced.
    laps: tuple[int, ...]
    region: MapRegion | None
    sponsor_category: int | None

    @property
    def opens_at(self) -> int:
        return 0 if self.region is None else self.region.opens_at

    @property
    def url_capable(self) -> bool:
        return self.type_name in URL_CAPABLE_RACE_TYPES


# The career's races: every career event but the story events.
@dataclass(frozen=True, eq=False)
class Races:
    all: tuple[Race, ...]
    hidden: tuple[Race, ...]
    url: tuple[Race, ...]
    by_name: dict[str, Race]
    # The race type names, in race-type order.
    types: tuple[str, ...]


class LeagueRace(NamedTuple):
    race: Race
    regular_wins: int


# A stage league: URL-class races offered one by one, each once the stage's regular wins reach its count; winning the last advances the stage.
class League(tuple[LeagueRace, ...]):
    # The rungs: every league race before the last.
    @property
    def rungs(self) -> tuple[LeagueRace, ...]:
        return self[:-1]

    @property
    def last(self) -> Race | None:
        return self[-1].race if self else None

    # Every league win is a URL win check, up to the counter's cap; the stage's URL-win target counts only the rungs.
    @property
    def url_win_checks(self) -> int:
        return min(COUNTER_CAP[WinCounter.URL], len(self))


@dataclass(frozen=True, eq=False)
class Sponsor:
    name: str
    hash: int
    offers_categories: tuple[int, ...]


@dataclass(frozen=True, eq=False)
class Stage:
    number: int
    row: int
    opponent_perf_ceil: float
    stats_multiplier: int
    stats_multiplier_suv: int
    sponsors: tuple[Sponsor, ...]
    # The most races of each sponsor category any one sponsor offers: the stage supplies that many.
    sponsor_profile: dict[int, int]
    sign_wins: tuple[int, ...]
    required_visual_rating: float
    league: League
    # The counter targets the seed's are scaled against.
    vanilla_targets: Mapping[WinCounter, int]


@dataclass(frozen=True, eq=False)
class Career:
    stages: tuple[Stage, ...]
    # stage 0's story event: a new car, then the garage
    prologue_end: Race
    # The game hard-codes the career's last race: once its condition race is won it hides every other race and offers itself.
    grand_final: Race
    league_stages: tuple[int, ...]
    # The races whose win advances their stage in the vanilla career.
    vanilla_stage_ends: frozenset[int]
    sponsor_stages: tuple[int, ...]
    # Every sponsor offers this many sponsor races.
    sponsor_race_slots: int
    sponsor_category_names: dict[int, str]
    # Garage slot 0 holds the starting car; slot N comes with the sponsor signed at the Nth sponsor stage.
    garage_slot_stages: tuple[int, ...]

    @property
    def last_stage(self) -> Stage:
        return self.stages[-1]

    # Stage 0 ends on the prologue end, stages 1-4 on their league's last race, stage 5 on the grand final's win, which its league's last race offers.
    def advances_on_grand_final(self, stage: int) -> bool:
        return stage == self.grand_final.stage

    # The stages a seed makes win-count checks for: every stage after the prologue.
    @property
    def win_stages(self) -> tuple[int, ...]:
        return tuple(stage.number for stage in self.stages[1:])


@dataclass(frozen=True, eq=False)
class CarUnlock:
    key: str
    hash: int
    # The race whose win puts it in the car lot in the US release, and in every other release.
    us_release_race: str | None
    other_release_race: str | None
    is_suv: bool

    @property
    def unlock_races(self) -> tuple[str | None, str | None]:
        return self.us_release_race, self.other_release_race


@dataclass(frozen=True, eq=False)
class Cars:
    unlocks: tuple[CarUnlock, ...]
    # An SUV race needs an SUV owned by the SUV stage: the unlocks (by position) won by nothing or a URL rung by then.
    suv_stage_unlocks: tuple[int, ...]
    # The first stage a race unlocks an SUV at.
    suv_stage: int

    @property
    def suv_keys(self) -> frozenset[str]:
        return frozenset(car.key for car in self.unlocks if car.is_suv)


@dataclass(frozen=True, eq=False)
class PartLevel:
    level: int
    cond_type: int
    cond: str
    value: int
    stage: int | None
    threshold: int | None
    shop_name: str | None
    visual_points: int
    exists: bool

    @property
    def counter(self) -> WinCounter | None:
        return COUNTER_BY_CONDITION.get(self.cond)

    def with_threshold(self, threshold: int) -> int:
        return (self.value & 0xFFFF0000) | (threshold & 0xFFFF)


@dataclass(frozen=True, eq=False)
class PartUnlock:
    number: int
    id: int
    name: str
    kind: str
    levels: dict[int, PartLevel]


@dataclass(frozen=True, eq=False)
class PerfCategory:
    category: int
    display: str
    unlock: PartUnlock
    levels: tuple[int, ...]


@dataclass(frozen=True, eq=False)
class PerfPart:
    id: int
    category: int
    level: int
    display: str
    text: str
    price: int


@dataclass(frozen=True, eq=False)
class PerfCatalogue:
    categories: dict[int, PerfCategory]
    parts: tuple[PerfPart, ...]
    first_stage: dict[int, int]


# The game's one part-unlock table, written back by row and shuffled across rows; perf is its performance rows' catalogue.
@dataclass(frozen=True, eq=False)
class Shop:
    unlocks: dict[int, PartUnlock]
    unlock_by_id: dict[int, PartUnlock]
    stage_by_hash: dict[int, int]
    perf: PerfCatalogue


@dataclass(frozen=True, eq=False)
class ShowcaseOffer:
    index: int
    name: str
    stage: int
    threshold: int
    reward_kind: int
    # With a performance reward (kind 2), the performance categories it lists.
    reward_ids: tuple[int, ...]


@dataclass(frozen=True)
class VisualRating:
    # (stars, points) corners, ascending: the game's star rating is piecewise linear between them.
    bands: tuple[tuple[int, int], ...]

    def stars(self, points: int) -> float:
        top_stars, top_points = self.bands[-1]
        if points >= top_points:
            return float(top_stars)
        for (low_stars, low_points), (high_stars, high_points) in zip(self.bands, self.bands[1:]):
            if low_points <= points <= high_points:
                width = high_points - low_points
                fraction = (points - low_points) / width if width else 0.0
                return low_stars + (high_stars - low_stars) * fraction
        return 0.0


@dataclass(frozen=True, eq=False)
class GameData:
    # Every career event by index: the races and the prologue's two story events.
    career_events: dict[int, Race]
    races: Races
    career: Career
    map: CityMap
    cars: Cars
    shop: Shop
    showcase_offers: dict[int, ShowcaseOffer]
    cash_pickup_unit: int
    visual_rating: VisualRating


@lru_cache(maxsize=None)
def game_data() -> GameData:
    doc = load_json("regions")
    opens = {int(k): int(v) for k, v in doc["vanilla_region_opens_at"].items()}
    regions = {number: MapRegion(number, doc["region_names"][str(number)].split("(")[0].strip().title(), opens[number])
               for number in sorted(opens)}
    edges = tuple(RegionEdge(regions[int(e["regions"][0])], regions[int(e["regions"][1])], int(e["vanilla_opens_at"]))
                  for e in doc["region_edges"])
    region_of = {int(k): regions[int(v)] for k, v in doc["race_region"].items()}

    loaded_sponsors = load_json("sponsors")["sponsors"]
    category_names = {c: name for s in loaded_sponsors
                      for c, name in zip(s["offers_categories"], s["offers_category_names"])}
    category_by_type = {name: c for c, name in category_names.items()}
    career_events: dict[int, Race] = {}
    events = load_json("career_events")["events"]
    for position, e in enumerate(events):
        assert e["index"] == position, f"career_events: record {e['index']} at position {position}"
        cond = e.get("unlock_cond") or {}
        active = e["opponents"][:e["opponent_count"]]
        assert all(o["active"] for o in active), e["name"]
        career_events[e["index"]] = Race(
            index=e["index"], id=e["id"], name=e["name"], type_name=e["race_type_name"],
            is_suv=e["is_suv"], reward=e["reward_type"],
            cond_type=e["unlock_cond_type"], cond_value=hex_int(e["unlock_cond_value"]),
            cond=UnlockCondition(cond.get("kind", "none"), int(cond.get("count_regular_wins_min", 0)),
                                 int(cond.get("count_sponsor_wins_min", 0)), int(cond.get("count_url_wins_min", 0))),
            stage=e["stage_index"], is_hidden=e["is_hidden"], marker=hex_int(e["marker_hash"]),
            opponent_multipliers=tuple(o["stats_multiplier"] for o in active),
            laps=tuple(e["laps"]),
            region=region_of.get(e["index"]), sponsor_category=category_by_type.get(e["race_type_name"]))
    event_ids = {r.id for r in career_events.values()}
    assert len(event_ids) == len(career_events) and 0 not in event_ids
    races = tuple(r for r in career_events.values() if r.reward != REWARD_DDAY)
    by_name = {r.name: r for r in races}
    url_races = tuple(r for r in races if r.reward == REWARD_URL)

    sponsors = {hex_int(s["hash"]): Sponsor(s["name"], hex_int(s["hash"]), tuple(s["offers_categories"]))
                for s in loaded_sponsors}
    (sponsor_race_slots,) = {len(s.offers_categories) for s in sponsors.values()}
    dvd_ratings: dict[int, float] = {}
    for show in load_json("showcases")["showcases"]:
        if show["required"]:
            dvd_ratings[show["stage_index"]] = max(dvd_ratings.get(show["stage_index"], 0.0), show["visual_rating_min"])
    stages = []
    stage_settings = sorted(load_json("career_stages")["stages"], key=lambda r: r["stage_index"])
    vanilla_stage_ends = [career_events[settings["goal_event_index"]]
                          for settings in stage_settings if settings.get("goal_event_index") is not None]
    for settings in stage_settings:
        number = settings["stage_index"]
        offered = tuple(sponsors[hex_int(slot["hash"])] for slot in settings.get("sponsor_slots") or ())
        profile: dict[int, int] = {}
        for sponsor in offered:
            for category in dict.fromkeys(sponsor.offers_categories):
                profile[category] = max(profile.get(category, 0), sponsor.offers_categories.count(category))
        league = League(LeagueRace(r, r.cond.regular_wins)
                        for r in sorted((r for r in url_races if r.stage == number),
                                        key=lambda r: (r.cond_type == COND_KIND_TARGETS, r.cond.regular_wins, r.index)))
        last = league.last
        targets = {WinCounter.REGULAR: last.cond.regular_wins if last else 0,
                   WinCounter.SPONSOR: last.cond.sponsor_wins if last else 0,
                   WinCounter.URL: last.cond.url_wins if last else 0}
        # VANILLA: url_ladder - each stage's reference targets are its vanilla league's last race's, and a stage that ends on all its races waits for all but one; revisit when url_ladder is randomized.
        if settings.get("goal_event_index") is None:
            targets[WinCounter.REGULAR] = max(0, int(settings["regular_race_pool"]) - 1)
        stages.append(Stage(
            number=number, row=settings["row"],
            opponent_perf_ceil=float(settings.get("opponent_perf_ceil") or 0.0),
            stats_multiplier=settings["stats_multiplier"],
            stats_multiplier_suv=settings["stats_multiplier_suv_race"], sponsors=offered, sponsor_profile=profile,
            sign_wins=tuple(int(s.get("required_races_won", 0)) for s in settings.get("sponsor_slots") or ()),
            required_visual_rating=dvd_ratings.get(number, 0.0), league=league,
            vanilla_targets=MappingProxyType(targets)))
    sponsor_stages = tuple(stage.number for stage in stages if stage.sponsors)
    career = Career(
        stages=tuple(stages), prologue_end=career_events[stage_settings[0]["goal_event_index"]],
        grand_final=career_events[stage_settings[-1]["goal_event_index"]],
        league_stages=tuple(stage.number for stage in stages if stage.league),
        vanilla_stage_ends=frozenset(race.index for race in vanilla_stage_ends),
        sponsor_stages=sponsor_stages, sponsor_race_slots=sponsor_race_slots, sponsor_category_names=category_names,
        garage_slot_stages=(0, *sponsor_stages[:N_GARAGE_SLOTS - 1]))

    car_unlocks = []
    for c in load_json("items")["cars"]["items"]:
        if not c.get("gated"):
            continue
        us, other = (None if not n or str(n).startswith("0x") else n
                     for n in (c.get("us_release_race"), c.get("other_release_race")))
        assert all(n is None or n in by_name for n in (us, other)), c["key"]
        car_unlocks.append(CarUnlock(c["key"], hex_int(c["key_hash"]), us, other, bool(c["is_suv"])))
    suv_stage = min(by_name[n].stage for c in car_unlocks if c.is_suv for n in c.unlock_races if n)
    suv_stage_unlocks = tuple(i for i, unlock in enumerate(car_unlocks)
                              if all(name is None
                                     or (by_name[name].stage <= suv_stage and by_name[name].cond.kind == "counter")
                                     for name in unlock.unlock_races))

    upgrade_names = {int(u["id"]): u["name"] for u in load_json("items")["upgrades"]["items"]}
    part_unlocks: dict[int, PartUnlock] = {}
    for position, p in enumerate(load_json("part_unlocks")["parts"]):
        levels = {}
        for number, level in enumerate(p["levels"], start=1):
            assert level["level"] == number
            levels[number] = PartLevel(number, level["cond_type"], level["cond"], hex_int(level["value"]),
                                       level.get("stage_index"), level.get("threshold"), level.get("shop_name"),
                                       int(level.get("visual_rating_points") or 0), bool(level.get("level_exists")))
        part_unlocks[position] = PartUnlock(position, int(p["id"]), upgrade_names[int(p["id"])], p["kind"], levels)
    unlock_by_id = {p.id: p for p in part_unlocks.values()}

    shops = load_json("career_shops")["shops"]
    hidden_shops = {hex_int(s["hash"]) for s in shops if s["is_hidden"]}
    perf = load_json("perf_groups")
    categories = {}
    parts = []
    for c in perf["categories"]:
        if not c["real"]:
            continue
        unlock = unlock_by_id[c["upgrade_id"]]
        levels = tuple(sorted(int(level) for level in c["levels"]))
        for number in levels:
            cond = unlock.levels[number]
            assert cond.cond in ("always", "shop_open") or cond.counter is not None, f"perf {c['category']} {number}"
            assert cond.cond != "shop_open" or cond.value in hidden_shops, f"perf {c['category']} {number}: shop not hidden"
        categories[c["category"]] = PerfCategory(c["category"], c["display"], unlock, levels)
        for p in c["catalogue"]:
            assert p.get("text"), f"perf_groups: catalogue part {p['id']} of category {c['category']} has no text"
            parts.append(PerfPart(int(p["id"]), c["category"], int(p["level"]), c["display"], p["text"], p["price"]))
    shop = Shop(
        unlocks=part_unlocks, unlock_by_id=unlock_by_id,
        stage_by_hash={hex_int(s["hash"]): int(s["stage_index"]) for s in shops},
        perf=PerfCatalogue(categories, tuple(sorted(parts, key=lambda p: p.id)),
                           {int(level): int(stage) for level, stage in perf["first_stage_for_level"].items()}))

    offers = {}
    for position, o in enumerate(load_json("showcase_offers")["offers"]):
        assert o["index"] == position
        offers[position] = ShowcaseOffer(position, o["name"], o["stage_index"], o["threshold"], o["reward_kind"],
                                         tuple(o["reward_part_ids"]))
    amounts = [int(p["amount"]) for p in load_json("money_pickups")["pickups"]]

    race_types = sorted({(e["race_type"], e["race_type_name"]) for e in events if e["reward_type"] != REWARD_DDAY})
    return GameData(
        career_events=career_events,
        races=Races(all=races, hidden=tuple(r for r in races if r.is_hidden), url=url_races, by_name=by_name,
                    types=tuple(name for _, name in race_types)),
        career=career, map=CityMap(tuple(regions.values()), regions[int(doc["start_region"])], edges),
        cars=Cars(tuple(car_unlocks), suv_stage_unlocks, suv_stage), shop=shop, showcase_offers=offers,
        cash_pickup_unit=int(round(sum(amounts) / len(amounts) / 50.0)) * 50,
        visual_rating=VisualRating(tuple((int(b["stars"]), int(b["points"]))
                                         for b in load_json("visual_rating_bands")["bands"])))

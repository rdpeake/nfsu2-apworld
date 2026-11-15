from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from BaseClasses import LocationProgressType, Region

from . import ids
from .gamedata import game_data
from .items import NFSU2Item
from .locations import NFSU2Location
from .rules import Rule, barrier_rule

if TYPE_CHECKING:
    from . import NFSU2World


def stage_region(stage: int) -> str:
    return f"Stage {stage}"


def stage_entrance(stage: int) -> str:
    return f"Complete Stage {stage - 1}" if stage else "Start Career"


def map_entrance(source: str, target: str) -> str:
    return f"{source} to {target}"


@dataclass(frozen=True)
class SeedEntrance:
    name: str
    source: str
    target: str
    rule: Rule | None = None


def region_names() -> list[str]:
    data = game_data()
    return (["Menu"] + [stage_region(stage.number) for stage in data.career.stages]
            + [region.name for region in data.map.regions])


def seed_entrances(player: int) -> list[SeedEntrance]:
    data = game_data()
    out = []
    previous = "Menu"
    for stage in data.career.stages:
        number = stage.number
        out.append(SeedEntrance(stage_entrance(number), previous, stage_region(number), barrier_rule(number, player)))
        previous = stage_region(number)
    start = data.map.start.name
    out.append(SeedEntrance(f"Arrive in {start}", "Menu", start))
    for edge in data.map.edges:
        a = edge.a.name
        b = edge.b.name
        for source, target in ((a, b), (b, a)):
            out.append(SeedEntrance(map_entrance(source, target), source, target, barrier_rule(edge.opens_at, player)))
    return out


def create_regions(world: NFSU2World) -> None:
    player = world.player
    multiworld = world.multiworld
    regions = {name: Region(name, player, multiworld) for name in region_names()}
    multiworld.regions += regions.values()
    for entrance in world.seed_entrances:
        regions[entrance.source].connect(regions[entrance.target], entrance.name)
    for seed_location in world.seed_locations:
        region = regions[stage_region(seed_location.stage)]
        if seed_location.event is not None:
            region.add_event(seed_location.name, seed_location.event, location_type=NFSU2Location, item_type=NFSU2Item)
            continue
        location = NFSU2Location(player, seed_location.name, world.location_name_to_id[seed_location.name], region)
        if seed_location.missable:
            location.progress_type = LocationProgressType.EXCLUDED
        region.locations.append(location)
    final = regions[stage_region(world.options.required_stages.value - 1)]
    final.add_event(ids.CAREER_COMPLETE, ids.VICTORY, location_type=NFSU2Location, item_type=NFSU2Item)

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from BaseClasses import CollectionState, Item, ItemClassification, LocationProgressType

from . import ids
from .career import CareerPlan
from .gamedata import game_data

if TYPE_CHECKING:
    from . import NFSU2World


class NFSU2Item(Item):
    game = ids.GAME


@dataclass(frozen=True)
class SeedItem:
    name: str
    count: int
    classification: str
    kind: str
    starting: int | None = None
    required_stage: int | None = None
    opens: int = 0
    first_stage: int = 0
    price_rank: tuple[int, int, int] | None = None
    drag: bool = False


def seed_items(plan: CareerPlan) -> dict[str, SeedItem]:
    auto_send = plan.context.options.auto_send
    required_items = plan.stage_required_items
    starting = {name: i for i, name in enumerate(plan.unlocks.starting_unlocks)}
    required_stage: dict[str, int] = {}
    for stage in plan.context.data.career.stages:
        for name in required_items.get(stage.number, ()):
            required_stage.setdefault(name, stage.number)
    progression = {name for req in required_items.values() for name in req}
    first_stage: dict[str, int] = {}
    for stage, races in plan.races_by_stage.items():
        for race in races:
            first_stage.setdefault(plan.unlocks.item_by_index[race.index], stage)
    opens: dict[str, int] = {}
    for name in plan.unlocks.item_by_index.values():
        opens[name] = opens.get(name, 0) + 1
    out = [SeedItem(name, 1, "progression" if auto_send or name in progression else "filler", "unlock",
                   starting.get(name), required_stage.get(name), opens[name], first_stage[name])
           for name in list(dict.fromkeys(plan.unlocks.item_by_index.values()))]
    perf = plan.perf
    price = {part.id: part.price for part in perf.parts}
    grants = ([((part_id, None), grant) for part_id, grant in perf.grant_by_part.items()]
              + list(perf.grant_by_part_slot.items()))
    rank: dict[str, tuple[int, int, int]] = {}
    for (part_id, garage_slot), (name, _) in grants:
        key = (price[part_id], part_id, -(garage_slot or 0))
        rank[name] = min(rank.get(name, key), key)
    drag = set(perf.drag_counted_items)
    out += [SeedItem(name, copies, "progression" if name in drag else "useful", "part",
                    price_rank=rank[name], drag=name in drag)
            for name, copies in perf.count_by_item.items()]
    return {seed_item.name: seed_item for seed_item in out}


def classification(world: NFSU2World, name: str) -> ItemClassification:
    seed_item = world.seed_items.get(name)
    if seed_item is not None:
        return ItemClassification[seed_item.classification]
    if name == ids.FILLER:
        return ItemClassification.filler
    return ItemClassification.progression if world.plan.context.options.auto_send else ItemClassification.filler


def create_item(world: NFSU2World, name: str) -> NFSU2Item:
    if name == ids.DRAG_PARTS_WAIVED:
        return NFSU2Item(name, ItemClassification.progression, None, world.player)
    kind = ItemClassification.filler if name in world.demoted_items else classification(world, name)
    return NFSU2Item(name, kind, world.item_name_to_id[name], world.player)


def parts_cheapest_first(world: NFSU2World) -> list[str]:
    parts = [seed_item for seed_item in world.seed_items.values() if seed_item.kind == "part"]
    return [part.name for part in sorted(parts, key=lambda part: part.price_rank)]


def create_items(world: NFSU2World) -> None:
    seed_items = list(world.seed_items.values())
    for seed_item in sorted((r for r in seed_items if r.starting is not None), key=lambda r: r.starting):
        world.push_precollected(world.create_item(seed_item.name))
    itempool = [world.create_item(seed_item.name) for seed_item in seed_items for _ in range(seed_item.count)
                if seed_item.starting is None]
    unfilled = len(world.multiworld.get_unfilled_locations(world.player))
    surplus = len(itempool) - unfilled
    if surplus > 0:
        unlocks = sorted((r for r in seed_items if r.kind == "unlock"), key=lambda r: (r.first_stage, r.name))
        order = ([r.name for r in unlocks if r.required_stage is None]
                 + parts_cheapest_first(world)
                 + [r.name for r in unlocks if r.required_stage is not None])
        by_name: dict[str, list[NFSU2Item]] = {}
        for item in itempool:
            by_name.setdefault(item.name, []).append(item)
        moved = [item for name in order for item in by_name.get(name, ())][:surplus]
        for item in moved:
            itempool.remove(item)
            world.push_precollected(item)
        logging.info(f"NFSU2 ({world.player_name}): {surplus} more items than "
                     f"locations; the surplus starts in the inventory.")
    itempool += [world.create_filler() for _ in range(unfilled - len(itempool))]
    world.multiworld.itempool += itempool


def precollect_for_bootstrap(world: NFSU2World) -> None:
    multiworld, player = world.multiworld, world.player
    if multiworld.players > 1:
        return
    queue = [item for item in multiworld.itempool if item.player == player and item.advancement]
    if not queue:
        return

    after_every_stage = len(game_data().career.stages)

    def order(item: Item) -> tuple[int, int, str]:
        seed_item = world.seed_items.get(item.name)
        stage = seed_item.required_stage if seed_item is not None else None
        opens = seed_item.opens if seed_item is not None else 0
        return (after_every_stage if stage is None else stage, -opens, item.name)

    queue.sort(key=order)
    minimal = world.options.accessibility == world.options.accessibility.option_minimal
    fillable = [location for location in multiworld.get_unfilled_locations(player)
                if location.progress_type != LocationProgressType.EXCLUDED]
    state = CollectionState(multiworld)
    state.sweep_for_advancements()
    used = 0
    unreached, reached = fillable, 0
    moved: list[Item] = []
    for item in queue:
        if minimal and state.has(ids.VICTORY, player):
            break
        still = [location for location in unreached if not location.can_reach(state)]
        reached += len(unreached) - len(still)
        unreached = still
        if reached > used:
            used += 1
        else:
            moved.append(item)
        state.collect(item, True)
        state.sweep_for_advancements()
    if not moved:
        return
    for item in moved:
        multiworld.itempool.remove(item)
        multiworld.itempool.append(world.create_filler())
        world.push_precollected(item)
    logging.info(f"NFSU2 ({world.player_name}): {len(moved)} progression "
                 f"item(s) start in the inventory because no location could "
                 f"hold them in a completable order: "
                 f"{sorted(item.name for item in moved)}")


def filler_shortfall(world: NFSU2World, pool: list[NFSU2Item]) -> int:
    multiworld = world.multiworld
    strict = world.options.accessibility != world.options.accessibility.option_minimal
    if strict:
        state = multiworld.state.copy()
        for item in pool:
            if item.advancement:
                state.collect(item, True)
        state.sweep_for_advancements()
    demand = sum(1 for loc in multiworld.get_unfilled_locations(world.player)
                 if loc.progress_type == LocationProgressType.EXCLUDED
                 or (strict and not loc.can_reach(state)))
    return demand - sum(1 for item in pool if item.classification == ItemClassification.filler)


def plan_filler_demotions(world: NFSU2World) -> None:
    pool = [item for item in world.multiworld.itempool if item.player == world.player]
    precollected = world.multiworld.precollected_items[world.player]
    short = filler_shortfall(world, pool)
    if short <= 0:
        return

    def classify(name: str, kind: ItemClassification) -> None:
        for item in pool + precollected:
            if item.name == name:
                item.classification = kind

    if world.options.accessibility == world.options.accessibility.option_minimal:
        for seed_item in world.seed_items.values():
            if short <= 0:
                break
            if seed_item.kind != "unlock" or seed_item.required_stage is not None or not any(
                    item.name == seed_item.name and item.advancement for item in pool):
                continue
            world.demoted_items[seed_item.name] = "optional race unlock"
            classify(seed_item.name, ItemClassification.filler)
            after = filler_shortfall(world, pool)
            if after < short:
                short = after
                continue
            del world.demoted_items[seed_item.name]
            classify(seed_item.name, classification(world, seed_item.name))

    keep = max(world.plan.perf.drag_parts_by_stage.values(), default=0)
    drag = {seed_item.name for seed_item in world.seed_items.values() if seed_item.drag}
    counted = sum(1 for item in pool if item.name in drag and item.advancement)
    for name in parts_cheapest_first(world):
        if short <= 0:
            break
        copies = sum(1 for item in pool if item.name == name)
        if name in drag:
            if counted - copies < keep:
                continue
            counted -= copies
        world.demoted_items[name] = "performance part"
        classify(name, ItemClassification.filler)
        short -= copies

    by_kind: dict[str, int] = {}
    for item in pool:
        kind = world.demoted_items.get(item.name)
        if kind:
            by_kind[kind] = by_kind.get(kind, 0) + 1
    summary = ", ".join(f"{n} {kind} cop{'y' if n == 1 else 'ies'}" for kind, n in sorted(by_kind.items()))
    logging.info(f"NFSU2 ({world.player_name}): demoted to filler for filler-only "
                 f"locations: {summary}: {sorted(world.demoted_items)}")


def not_progression(world: NFSU2World) -> list[int]:
    names = [seed_item.name for seed_item in world.seed_items.values() if seed_item.kind == "unlock" or seed_item.drag]
    return sorted(world.item_name_to_id[name] for name in names if not world.create_item(name).advancement)


def pre_fill(world: NFSU2World) -> None:
    # Needs the final pool and exclusions, and item classifications must settle before fill.
    precollect_for_bootstrap(world)
    plan_filler_demotions(world)
    codes = not_progression(world)
    if codes:
        world.tracker["not_progression"] = codes

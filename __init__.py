from __future__ import annotations

import random
from typing import Any, ClassVar

from BaseClasses import CollectionState, Tutorial
from Options import OptionError
from worlds.AutoWorld import WebWorld, World

from . import components as components  # noqa: F401
from . import descriptions, ids, items, locations, output, regions, rules
from .career import CareerPlan, PlanError, build_plan
from .career.writes import tracker_block
from .components import NFSU2Settings
from .options import NFSU2_OPTION_GROUPS, NFSU2Options, career_options, settle_options


class NFSU2Web(WebWorld):
    theme = "dirt"
    option_groups = NFSU2_OPTION_GROUPS
    tutorials = [Tutorial(
        tutorial_name="Multiworld Setup Guide",
        description="A guide to setting up Need for Speed Underground 2 for "
                    "Archipelago multiworld games.",
        language="English",
        file_name="setup_en.md",
        link="setup/en",
        authors=["rdpeake"])]
    item_descriptions = descriptions.item_descriptions()
    location_descriptions = descriptions.location_descriptions()


class NFSU2World(World):
    """
    Need for Speed Underground 2 is a 2004 street racing game with an open city
    and a five-stage career. Races are unlocked by Archipelago items and each
    race you win is a check.
    """

    game = ids.GAME
    web = NFSU2Web()

    options_dataclass = NFSU2Options
    options: NFSU2Options

    # The default would name the host.yaml section after this module.
    settings_key = "nfsu2_options"
    settings: ClassVar[NFSU2Settings]

    item_name_to_id = ids.item_name_to_id()
    location_name_to_id = ids.location_name_to_id()
    item_name_groups = ids.item_name_groups()
    location_name_groups = ids.location_name_groups()

    item_class = items.NFSU2Item
    topology_present = True
    ut_can_gen_without_yaml = True
    glitches_item_name = ids.DRAG_PARTS_WAIVED

    plan_seed: int
    plan: CareerPlan
    seed_items: dict[str, items.SeedItem]
    seed_locations: list[locations.SeedLocation]
    seed_entrances: list[regions.SeedEntrance]
    tracker: dict[str, Any]
    demoted_items: dict[str, str]

    def generate_early(self) -> None:
        room = output.room_slot_data(self)
        if room is None:
            # 53 bits, so a JSON number in slot data holds it exactly.
            self.plan_seed = self.random.getrandbits(53)
        else:
            output.take_room_options(self, room)
        settle_options(self.options, self.player_name)
        self.demoted_items = {}
        try:
            self.plan = build_plan(career_options(self.options), random.Random(self.plan_seed))
        except PlanError as error:
            raise OptionError(str(error)) from error
        self.seed_items = items.seed_items(self.plan)
        self.seed_locations = locations.seed_locations(self.plan, self.player)
        self.seed_entrances = regions.seed_entrances(self.player)
        self.tracker = tracker_block(self.plan)
        if room is not None:
            output.check_room_tracker(self, room)
        self.location_id_to_alias = output.location_aliases(self)

    @staticmethod
    def interpret_slot_data(slot_data: dict[str, Any]) -> dict[str, Any]:
        return slot_data

    def create_regions(self) -> None:
        regions.create_regions(self)

    def create_items(self) -> None:
        items.create_items(self)

    def create_item(self, name: str) -> items.NFSU2Item:
        return items.create_item(self, name)

    def get_filler_item_name(self) -> str:
        return ids.FILLER

    def set_rules(self) -> None:
        rules.set_rules(self)

    def pre_fill(self) -> None:
        items.pre_fill(self)

    def explain_rule(self, target_name: str, state: CollectionState) -> list[dict[str, str]] | None:
        return rules.explain_rule(self, target_name, state)

    def fill_slot_data(self) -> dict[str, Any]:
        return output.fill_slot_data(self)

    def generate_output(self, output_directory: str) -> None:
        output.generate_output(self, output_directory)

    def extend_hint_information(self, hint_data: dict[int, dict[int, str]]) -> None:
        hint_data.setdefault(self.player, {}).update(descriptions.hint_information(self))

#!/usr/bin/env python3
"""Golden-output harness: prove a refactor leaves every generated seed byte-identical.

    python3 tools/golden.py record OUT.json      # generate the matrix, write a baseline
    python3 tools/golden.py check  OUT.json      # regenerate, diff against it, exit 1 on change
    python3 tools/golden.py diff   A.json B.json # compare two recordings, no generation
    python3 tools/golden.py matrix [--regen]     # print the fixed matrix (or rebuild it)

Black box: each (combo, seed) is a real `Generate.py` subprocess WITH output, so
what is compared is exactly what a player and a server would receive. Per run it
records the sha256 (and a compressed copy, for readable diffs) of:

  patch:<member>    every member of the .apnfsu2 zip, hashed individually
                    (zip timestamps vary; member contents must not)
  slot_data         canonical JSON
  placement         location -> item (player, flags) for every location, from
                    the .archipelago multidata, sorted by location id
  precollected      starting inventory, in the order the world pushed it
  er_hint_data      the per-location hint text from extend_hint_information
  spheres           the playthrough spheres, as sorted location names
  datapackage       this game's datapackage entry (names, ids, groups)
  min_client        the client version the world demands
  spoiler           the spoiler log up to "Playthrough:", AP version normalised
  spoiler.playthrough  the rest (Playthrough + Paths) - SOFT, see below
  spoiler.locations its "Locations:" section (runs until "Playthrough:")
  item_pool         item name -> count (placed + precollected)
  error             (failed runs only) the final exception line

Volatile and normalised, because they are not the world's output: the AP
version on the spoiler's first line, zip member timestamps, file names (the
seed name is derived from --seed and is in fact stable).

SOFT: the spoiler's Playthrough section is NOT reproducible, even with a fixed
PYTHONHASHSEED. The core's create_playthrough (BaseClasses.py ~1749-1757 in
the 0.6.8 dev core) culls each sphere by iterating a `set` of Location objects,
and Location has no __hash__, so iteration follows object addresses: when two
locations are interchangeable, which one survives the cull varies run to run
(measured: 1 of 147 runs, c24/s222). The multidata `spheres` - the unculled
spheres - are stable and are compared strictly. A Playthrough difference is
printed with "~" and does not fail `check` unless --strict.

The same cull reorders the spoiler's "Starting Items": create_playthrough
removes each progression starting item and pushes it back (to the end) when
the culled spheres still need it (BaseClasses.py ~1764-1777, ~1815), so the
order follows the cull (measured: 7 of 24 runs, c20/s11). A `spoiler` that
differs only in that order is printed with "~" and does not fail `check`
unless --strict; the items themselves, and the multidata `precollected` list
(built before create_playthrough), are compared strictly.

PYTHONHASHSEED is passed through untouched unless --hashseed is given, so a
world whose output depends on str/set hash order shows up as a `check` failure
rather than being masked. Run `record --hashseed 0` and `record --hashseed 1`
and `diff` them to test for it.

Core: --ap-core DIR, else NFSU2_AP_CORE, is an Archipelago checkout whose
worlds/nfsu2 must resolve to THIS apworld (the directory above this file);
--ap-pylibs DIR, else NFSU2_AP_PYLIBS, optional, holds the core's requirements
and is prepended to PYTHONPATH. Stdlib only, plus the core's own Utils for
unpickling the multidata.

The matrix is the literal MATRIX below, not re-derived at run time, so that a
refactor of options.py cannot silently change what is being compared. `check`
uses the matrix and seeds stored in the baseline file. `matrix --regen`
rebuilds a pairwise covering set from the current options.py, for when options
are added on purpose.
"""

from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

APWORLD = Path(__file__).resolve().parent.parent
# Set by use_core from --ap-core / --ap-pylibs or NFSU2_AP_CORE / NFSU2_AP_PYLIBS.
AP_CORE = Path()
AP_PYLIBS = ""
GAME = "Need for Speed Underground 2"
# Artefacts whose differences are reported but do not fail `check`: produced by
# the AP core, not the world, and not reproducible run to run (see SOFT note).
SOFT = {"spoiler.playthrough"}
FORMAT = 1
SEEDS = [11, 222, 3333]

# Pairwise (every value of every option paired with every value of every other
# option at least once) over the world's own options; ranges are sampled at
# start / quartiles / default / end (all values where there are six or fewer).
# Built by `matrix --regen`. Combo "c00"
# is the empty yaml: every option at its default.
# fmt: off
MATRIX = [
    {},
    {"accessibility": "full", "race_order": "vanilla", "race_sanity": "full", "required_stages": 4, "stage_advance_races": 100, "starting_races": 20, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 50, "cash_filler_multiplier": 10, "race_payout_multiplier": 1, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 2, "stage_advance_races": 50, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "one", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 75, "cash_filler_multiplier": 8, "race_payout_multiplier": 5, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "minimal", "race_order": "full", "race_sanity": "full", "required_stages": 6, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "vanilla", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "one", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 25, "cash_filler_multiplier": 1, "race_payout_multiplier": 8, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 3, "stage_advance_races": 88, "starting_races": 10, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "vanilla", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 100, "cash_filler_multiplier": 3, "race_payout_multiplier": 3, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 1, "stage_advance_races": 100, "starting_races": 5, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 0, "cash_filler_multiplier": 5, "race_payout_multiplier": 10, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "full", "required_stages": 5, "stage_advance_races": 100, "starting_races": 5, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "unhidden", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "one", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "off", "perf_progressive": True, "drag_part_requirement": 75, "cash_filler_multiplier": 5, "race_payout_multiplier": 10, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "full", "race_sanity": "full", "required_stages": 2, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 0, "cash_filler_multiplier": 8, "race_payout_multiplier": 5, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 6, "stage_advance_races": 62, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 25, "cash_filler_multiplier": 1, "race_payout_multiplier": 8, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 5, "stage_advance_races": 75, "starting_races": 20, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "one", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 50, "cash_filler_multiplier": 3, "race_payout_multiplier": 1, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "vanilla", "race_sanity": "full", "required_stages": 3, "stage_advance_races": 100, "starting_races": 10, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "one", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 100, "cash_filler_multiplier": 10, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 4, "stage_advance_races": 100, "starting_races": 5, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "vanilla", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "one", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 0, "cash_filler_multiplier": 10, "race_payout_multiplier": 10, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "vanilla", "race_sanity": "full", "required_stages": 1, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "vanilla", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "off", "perf_progressive": True, "drag_part_requirement": 75, "cash_filler_multiplier": 3, "race_payout_multiplier": 5, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "full", "required_stages": 1, "stage_advance_races": 88, "starting_races": 10, "stage_exit_checks": "missable", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "one", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 100, "cash_filler_multiplier": 8, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 4, "stage_advance_races": 62, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "off", "perf_progressive": True, "drag_part_requirement": 75, "cash_filler_multiplier": 1, "race_payout_multiplier": 8, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "full", "race_sanity": "full", "required_stages": 6, "stage_advance_races": 100, "starting_races": 20, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "vanilla", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "off", "perf_progressive": True, "drag_part_requirement": 25, "cash_filler_multiplier": 5, "race_payout_multiplier": 1, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 3, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "vanilla", "url_races": "vanilla", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 50, "cash_filler_multiplier": 8, "race_payout_multiplier": 10, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "off"},
    {"accessibility": "full", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 5, "stage_advance_races": 100, "starting_races": 10, "stage_exit_checks": "missable", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 25, "cash_filler_multiplier": 3, "race_payout_multiplier": 5, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 1, "stage_advance_races": 88, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 50, "cash_filler_multiplier": 5, "race_payout_multiplier": 8, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "full", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 2, "stage_advance_races": 100, "starting_races": 20, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "vanilla", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 100, "cash_filler_multiplier": 1, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "full", "required_stages": 6, "stage_advance_races": 75, "starting_races": 5, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "shuffled", "url_race_laps": "one", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 25, "cash_filler_multiplier": 8, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "full", "race_order": "shuffled", "race_sanity": "full", "required_stages": 3, "stage_advance_races": 62, "starting_races": 5, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "one", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 0, "cash_filler_multiplier": 1, "race_payout_multiplier": 1, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 4, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 100, "cash_filler_multiplier": 10, "race_payout_multiplier": 3, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 2, "stage_advance_races": 75, "starting_races": 10, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 100, "cash_filler_multiplier": 5, "race_payout_multiplier": 8, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "full", "race_sanity": "full", "required_stages": 5, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "vanilla", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 75, "cash_filler_multiplier": 10, "race_payout_multiplier": 1, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "full", "required_stages": 3, "stage_advance_races": 62, "starting_races": 20, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 75, "cash_filler_multiplier": 5, "race_payout_multiplier": 5, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 6, "stage_advance_races": 100, "starting_races": 20, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 0, "cash_filler_multiplier": 3, "race_payout_multiplier": 10, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "full", "required_stages": 6, "stage_advance_races": 100, "starting_races": 10, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 50, "cash_filler_multiplier": 1, "race_payout_multiplier": 5, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 5, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 0, "cash_filler_multiplier": 8, "race_payout_multiplier": 8, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 1, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 25, "cash_filler_multiplier": 1, "race_payout_multiplier": 10, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "full", "required_stages": 2, "stage_advance_races": 100, "starting_races": 5, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 50, "cash_filler_multiplier": 3, "race_payout_multiplier": 8, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 2, "stage_advance_races": 88, "starting_races": 5, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 25, "cash_filler_multiplier": 10, "race_payout_multiplier": 5, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "full", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 5, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 100, "cash_filler_multiplier": 5, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "items", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 1, "stage_advance_races": 100, "starting_races": 10, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 75, "cash_filler_multiplier": 10, "race_payout_multiplier": 1, "car_shuffle": "on", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 4, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 25, "cash_filler_multiplier": 3, "race_payout_multiplier": 5, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 3, "stage_advance_races": 100, "starting_races": 5, "stage_exit_checks": "missable", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": True, "drag_part_requirement": 50, "cash_filler_multiplier": 10, "race_payout_multiplier": 8, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 2, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 100, "cash_filler_multiplier": 8, "race_payout_multiplier": 1, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 4, "stage_advance_races": 62, "starting_races": 10, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 0, "cash_filler_multiplier": 8, "race_payout_multiplier": 10, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 4, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 100, "cash_filler_multiplier": 5, "race_payout_multiplier": 10, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "full", "race_sanity": "full", "required_stages": 6, "stage_advance_races": 88, "starting_races": 5, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 100, "cash_filler_multiplier": 1, "race_payout_multiplier": 5, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 6, "stage_advance_races": 100, "starting_races": 1, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "per_slot", "perf_sanity": "off", "perf_progressive": True, "drag_part_requirement": 75, "cash_filler_multiplier": 10, "race_payout_multiplier": 3, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "full", "required_stages": 1, "stage_advance_races": 75, "starting_races": 20, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "vanilla", "hidden_races": "vanilla", "url_races": "shuffled", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": True, "drag_part_requirement": 0, "cash_filler_multiplier": 8, "race_payout_multiplier": 8, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "off"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "full", "required_stages": 3, "stage_advance_races": 100, "starting_races": 16, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "unhidden", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "all_plain", "perf_sanity": "career", "perf_progressive": False, "drag_part_requirement": 25, "cash_filler_multiplier": 3, "race_payout_multiplier": 8, "car_shuffle": "on", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "full", "race_order": "shuffled", "race_sanity": "by_stage_and_type", "required_stages": 5, "stage_advance_races": 75, "starting_races": 1, "stage_exit_checks": "missable", "per_race_checks": True, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "vanilla_or_less", "sponsor_races": "per_slot", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 0, "cash_filler_multiplier": 1, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
    {"accessibility": "items", "race_order": "full", "race_sanity": "by_stage_and_type", "required_stages": 2, "stage_advance_races": 88, "starting_races": 1, "stage_exit_checks": "auto_send", "per_race_checks": False, "suv_races": "any_car", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "off", "perf_progressive": False, "drag_part_requirement": 75, "cash_filler_multiplier": 1, "race_payout_multiplier": 10, "car_shuffle": "off", "perf_part_shuffle": "off", "cosmetic_shuffle": "on"},
    {"accessibility": "minimal", "race_order": "vanilla", "race_sanity": "by_stage_and_type", "required_stages": 3, "stage_advance_races": 75, "starting_races": 10, "stage_exit_checks": "auto_send", "per_race_checks": True, "suv_races": "vanilla", "hidden_races": "not_ap", "url_races": "vanilla", "url_race_laps": "vanilla", "circuit_race_laps": "vanilla", "stage_requirement": "match_seed", "sponsor_races": "all_plain", "perf_sanity": "per_car", "perf_progressive": False, "drag_part_requirement": 50, "cash_filler_multiplier": 8, "race_payout_multiplier": 3, "car_shuffle": "off", "perf_part_shuffle": "on", "cosmetic_shuffle": "off"},
]
# fmt: on


# --------------------------------------------------------------------------- matrix

def option_domains() -> list[tuple[str, list]]:
    """The world's options and the values the matrix must cover."""
    sys.path.insert(0, str(AP_CORE))
    import importlib.util
    spec = importlib.util.spec_from_file_location("_nfsu2_options", APWORLD / "options.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import dataclasses
    from Options import Choice, Range, Toggle, PerGameCommonOptions
    common = {f.name for f in dataclasses.fields(PerGameCommonOptions)}
    out = []
    for f in dataclasses.fields(mod.NFSU2Options):
        if f.name in common and f.name != "accessibility":
            continue
        t = f.type
        if isinstance(t, str):
            t = getattr(mod, t)
        if issubclass(t, Toggle):
            vals = [False, True]
        elif issubclass(t, Choice):
            vals = [k for k, _ in sorted(t.options.items(), key=lambda kv: kv[1])
                    if t.name_lookup.get(t.options[k]) == k]
        elif issubclass(t, Range):
            lo, hi = t.range_start, t.range_end
            vals = (list(range(lo, hi + 1)) if hi - lo < 6 else
                    sorted({lo, hi, t.default, (lo + hi) // 2,
                            lo + (hi - lo) // 4, hi - (hi - lo) // 4}))
        else:
            raise SystemExit(f"unhandled option type for {f.name}: {t}")
        out.append((f.name, vals))
    return out


def pairwise(domains: list[tuple[str, list]], seed: int = 0, tries: int = 60) -> list[dict]:
    """Greedy AETG-style pairwise covering array; deterministic for a seed."""
    rng = random.Random(seed)
    n = len(domains)
    uncovered = {(i, a, j, b) for i in range(n) for j in range(i + 1, n)
                 for a in range(len(domains[i][1])) for b in range(len(domains[j][1]))}
    rows = []
    while uncovered:
        best, best_gain = None, -1
        for _ in range(tries):
            i0, a0, j0, b0 = min(uncovered) if not rows or rng.random() < .3 \
                else rng.choice(sorted(uncovered))
            row = [None] * n
            row[i0], row[j0] = a0, b0
            order = [k for k in range(n) if row[k] is None]
            rng.shuffle(order)
            for k in order:
                scores = []
                for v in range(len(domains[k][1])):
                    g = sum(1 for m in range(n) if row[m] is not None and
                            ((m, row[m], k, v) if m < k else (k, v, m, row[m])) in uncovered)
                    scores.append(g)
                top = max(scores)
                row[k] = rng.choice([v for v, s in enumerate(scores) if s == top])
            gain = sum(1 for i in range(n) for j in range(i + 1, n)
                       if (i, row[i], j, row[j]) in uncovered)
            if gain > best_gain:
                best, best_gain = row, gain
        rows.append(best)
        uncovered -= {(i, best[i], j, best[j]) for i in range(n) for j in range(i + 1, n)}
    return [{domains[k][0]: domains[k][1][r[k]] for k in range(n)} for r in rows]


def combos(matrix: list[dict]) -> list[dict]:
    return [{"id": f"c{i:02d}", "options": o} for i, o in enumerate(matrix)]


# --------------------------------------------------------------------------- generation

def yaml_for(options: dict) -> str:
    def scalar(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        return str(v)
    lines = ["name: P1", f"game: {GAME}", f"{GAME}:"]
    lines += [f"  {k}: {scalar(v)}" for k, v in options.items()] or []
    if not options:
        lines[-1] += " {}"
    return "\n".join(lines) + "\n"


def add_core_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ap-core", default=os.environ.get("NFSU2_AP_CORE"),
                        help="Archipelago checkout whose worlds/nfsu2 is this apworld (default: NFSU2_AP_CORE)")
    parser.add_argument("--ap-pylibs", default=os.environ.get("NFSU2_AP_PYLIBS", ""),
                        help="directory holding the core's requirements (default: NFSU2_AP_PYLIBS; optional)")


def core_paths(args) -> tuple[Path, str]:
    """The Archipelago core and its requirements directory named by add_core_arguments' options."""
    if not args.ap_core:
        raise SystemExit("no Archipelago core: pass --ap-core DIR or set NFSU2_AP_CORE")
    if args.ap_pylibs and not Path(args.ap_pylibs).is_dir():
        raise SystemExit(f"the core's requirements directory {args.ap_pylibs} does not exist "
                         "(--ap-pylibs or NFSU2_AP_PYLIBS)")
    return Path(args.ap_core), args.ap_pylibs


def use_core(args) -> None:
    global AP_CORE, AP_PYLIBS
    AP_CORE, AP_PYLIBS = core_paths(args)


def check_core() -> None:
    link = AP_CORE / "worlds" / "nfsu2"
    if not (AP_CORE / "Generate.py").exists():
        raise SystemExit(f"the Archipelago core {AP_CORE} has no Generate.py")
    if not link.exists() or link.resolve() != APWORLD:
        raise SystemExit(f"{link} resolves to {link.resolve() if link.exists() else 'nothing'}, "
                         f"not {APWORLD}; point --ap-core at a core whose worlds/nfsu2 is this apworld")


def generate(options: dict, seed: int, hashseed: str | None, workdir: Path) -> dict:
    """One Generate.py run. Returns {status, artefacts, counts, seconds}."""
    workdir.mkdir(parents=True)
    (workdir / "y").mkdir()
    (workdir / "o").mkdir()
    (workdir / "y" / "p.yaml").write_text(yaml_for(options))
    env = dict(os.environ, SKIP_REQUIREMENTS_UPDATE="1",
               PYTHONPATH=os.pathsep.join(p for p in (AP_PYLIBS, os.environ.get("PYTHONPATH")) if p))
    if hashseed is not None:
        env["PYTHONHASHSEED"] = hashseed
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, "Generate.py", "--player_files_path", str(workdir / "y"),
                            "--outputpath", str(workdir / "o"), "--seed", str(seed)],
                           cwd=AP_CORE, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        log, rc = p.stdout.decode("utf-8", "replace"), p.returncode
    except subprocess.TimeoutExpired:
        log, rc = "TimeoutExpired", -1
    secs = round(time.time() - t0, 1)
    zips = list((workdir / "o").glob("AP_*.zip"))
    if rc != 0 or len(zips) != 1:
        return {"status": "fail", "seconds": secs, "counts": {},
                "artefacts": {"error": art(error_line(log))}, "_log": log}
    res = {"status": "ok", "seconds": secs, **extract(zips[0])}
    return res


def error_line(log: str) -> str:
    """The last exception line, with paths, addresses and object ids stripped."""
    lines = [l for l in log.splitlines() if re.match(r"^[A-Za-z_.]*(Error|Exception)\b", l)
             and not l.startswith(("EOFError", "Exception ignored"))]
    line = lines[-1] if lines else (log.strip().splitlines() or ["(no output)"])[-1]
    line = re.sub(r"/[^\s'\"]*/", "", line)
    return re.sub(r"0x[0-9a-f]{6,}", "0x?", line)


# --------------------------------------------------------------------------- extraction

def canon(o):
    """JSON-able, order-stable form: sets sorted, tuples listed, keys stringified."""
    if isinstance(o, dict):
        return {str(k): canon(v) for k, v in sorted(o.items(), key=lambda kv: str(kv[0]))}
    if isinstance(o, (set, frozenset)):
        return sorted((canon(v) for v in o), key=lambda v: json.dumps(v, sort_keys=True))
    if isinstance(o, (list, tuple)):
        return [canon(v) for v in o]
    if isinstance(o, (str, int, float, bool)) or o is None:
        return o
    if hasattr(o, "_asdict"):
        return canon(o._asdict())
    if hasattr(o, "value") and hasattr(o, "name"):
        return o.name
    return repr(o)


def cjson(o) -> str:
    return json.dumps(canon(o), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def art(text: str | bytes) -> dict:
    b = text.encode("utf-8") if isinstance(text, str) else text
    return {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b),
            "z": base64.b64encode(zlib.compress(b, 9)).decode("ascii")}


def unart(a: dict, blobs: dict | None = None) -> bytes:
    z = a.get("z") or (blobs or {}).get(a["sha256"])
    return zlib.decompress(base64.b64decode(z))


def pool_blobs(runs: dict) -> dict:
    """Move every artefact's content into one sha256-keyed table (it dedupes well:
    the datapackage, for one, is the same in every run)."""
    blobs = {}
    for r in runs.values():
        for a in r["artefacts"].values():
            if "z" in a:
                blobs[a["sha256"]] = a.pop("z")
    return blobs


def normalise_spoiler(s: str) -> str:
    s = s.lstrip("﻿")
    return re.sub(r"^Archipelago Version \S+", "Archipelago Version <normalised>", s, count=1)


def load_multidata(raw: bytes) -> dict:
    if str(AP_CORE) not in sys.path:
        sys.path.insert(0, str(AP_CORE))
    if AP_PYLIBS and AP_PYLIBS not in sys.path:
        sys.path.insert(1, AP_PYLIBS)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from Utils import restricted_loads
    return restricted_loads(zlib.decompress(raw[1:]))


def extract(zpath: Path) -> dict:
    arts, counts = {}, {}
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        patches = [n for n in names if n.endswith(".apnfsu2")]
        multis = [n for n in names if n.endswith(".archipelago")]
        spoilers = [n for n in names if n.endswith("_Spoiler.txt")]
        counts["output_files"] = sorted(re.sub(r"^AP_\d+", "AP_<seed>", n) for n in names)
        for n in patches:
            raw = z.read(n)
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as pz:
                    for m in sorted(pz.namelist()):
                        arts[f"patch:{m}"] = art(pz.read(m))
            except zipfile.BadZipFile:
                arts["patch"] = art(raw)
        if multis:
            md = load_multidata(z.read(multis[0]))
            dp = md["datapackage"][GAME]
            loc_name = {v: k for k, v in dp["location_name_to_id"].items()}
            item_name = {v: k for k, v in dp["item_name_to_id"].items()}
            locs = md["locations"][1]
            arts["slot_data"] = art(cjson(md["slot_data"][1]))
            arts["placement"] = art("".join(
                f"{loc_name.get(l, l)}\t{item_name.get(i, i)}\t{p}\t{f}\n"
                for l, (i, p, f) in sorted(locs.items())))
            pre = md["precollected_items"].get(1, [])
            arts["precollected"] = art("".join(f"{item_name.get(i, i)}\n" for i in pre))
            arts["er_hint_data"] = art(cjson({loc_name.get(k, k): v for k, v in
                                              md.get("er_hint_data", {}).get(1, {}).items()}))
            arts["spheres"] = art(cjson([sorted(loc_name.get(l, l) for l in sph.get(1, ()))
                                         for sph in md.get("spheres", [])]))
            arts["datapackage"] = art(cjson(dp))
            arts["min_client"] = art(cjson(md["minimum_versions"]["clients"].get(1)))
            pool = {}
            for i, _, _ in locs.values():
                pool[item_name.get(i, str(i))] = pool.get(item_name.get(i, str(i)), 0) + 1
            for i in pre:
                pool[item_name.get(i, str(i))] = pool.get(item_name.get(i, str(i)), 0) + 1
            arts["item_pool"] = art(cjson(pool))
            counts.update(locations=len(locs), items_placed=len(locs), precollected=len(pre),
                          item_kinds=len(pool), spheres=len(md.get("spheres", [])),
                          patch_bytes=sum(a["size"] for k, a in arts.items() if k.startswith("patch")))
        if spoilers:
            s = normalise_spoiler(z.read(spoilers[0]).decode("utf-8"))
            head, sep, tail = s.partition("\n\nPlaythrough:\n")
            arts["spoiler"] = art(head)
            arts["spoiler.playthrough"] = art(sep + tail)
            m = re.search(r"\nLocations:\n(.*?)\n\s*Playthrough:\n", s, re.S)
            arts["spoiler.locations"] = art(m.group(1) if m else "")
            m = re.search(r"Location Count:\s+(\d+)", s)
            if m:
                counts["spoiler_location_count"] = int(m.group(1))
    return {"artefacts": arts, "counts": counts}


# --------------------------------------------------------------------------- record / diff

def git_state() -> dict:
    def g(*a):
        try:
            return subprocess.run(["git", "-C", str(APWORLD), *a], capture_output=True,
                                  text=True).stdout.strip()
        except OSError:
            return ""
    return {"path": str(APWORLD), "head": g("rev-parse", "HEAD"),
            "status": [l for l in g("status", "--porcelain").splitlines()
                       if l and not l.endswith("tools/golden.py")]}


def run_matrix(cs: list[dict], seeds: list[int], hashseed: str | None, jobs: int,
               keep_logs: Path | None = None) -> dict:
    check_core()
    jobsl = [(c, s) for c in cs for s in seeds]
    tmp = Path(tempfile.mkdtemp(prefix="golden-"))
    results = {}
    done = [0]

    def one(cs_):
        c, s = cs_
        key = f"{c['id']}/s{s}"
        r = generate(c["options"], s, hashseed, tmp / key.replace("/", "_"))
        log = r.pop("_log", None)
        if log and keep_logs:
            keep_logs.mkdir(parents=True, exist_ok=True)
            (keep_logs / f"{key.replace('/', '_')}.log").write_text(log)
        results[key] = r
        done[0] += 1
        if sys.stderr.isatty():
            print(f"\r  {done[0]}/{len(jobsl)} {key} {r['status']} {r['seconds']}s   ",
                  end="", file=sys.stderr, flush=True)

    t0 = time.time()
    try:
        one(jobsl[0])                       # serial first: warm __pycache__ on a fresh core
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            list(ex.map(one, jobsl[1:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n  {len(jobsl)} generations in {time.time() - t0:.0f}s", file=sys.stderr)
    return {k: results[k] for k in sorted(results)}


def record(args) -> int:
    matrix = combos(MATRIX)
    if args.only:
        matrix = [c for c in matrix if c["id"] in args.only.split(",")]
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else SEEDS
    runs = run_matrix(matrix, seeds, args.hashseed, args.jobs,
                      Path(args.logs) if args.logs else None)
    out = {"tool": "golden.py", "format": FORMAT, "recorded": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "apworld": git_state(), "core": str(AP_CORE), "python": sys.version.split()[0],
           "hashseed": args.hashseed, "seeds": seeds, "matrix": matrix, "runs": runs}
    out["blobs"] = pool_blobs(runs)
    Path(args.out).write_text(json.dumps(out, indent=1, sort_keys=True))
    fails = sorted(k for k, r in runs.items() if r["status"] != "ok")
    print(f"wrote {args.out}: {len(matrix)} combos x {len(seeds)} seeds = {len(runs)} runs, "
          f"{len(fails)} failed generation{': ' + ', '.join(fails) if fails else ''}")
    if out["apworld"]["status"]:
        print("⚠ apworld working tree is dirty:\n  " + "\n  ".join(out["apworld"]["status"]))
    return 0


def json_paths_diff(a, b, path="$", out=None, limit=8):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a:
                out.append(f"{path}.{k}: <absent> -> {short(b[k])}")
            elif k not in b:
                out.append(f"{path}.{k}: {short(a[k])} -> <absent>")
            elif a[k] != b[k]:
                json_paths_diff(a[k], b[k], f"{path}.{k}", out, limit)
            if len(out) >= limit:
                break
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                json_paths_diff(x, y, f"{path}[{i}]", out, limit)
            if len(out) >= limit:
                break
    else:
        out.append(f"{path}: {short(a)} -> {short(b)}")
    return out


def short(v, n=100):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f"...({len(s)} chars)"


def readable_diff(old: bytes, new: bytes, lines: int = 12) -> list[str]:
    try:
        return json_paths_diff(json.loads(old), json.loads(new))
    except (ValueError, UnicodeDecodeError):
        pass
    try:
        a, b = old.decode("utf-8").splitlines(), new.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return [f"binary, {len(old)} -> {len(new)} bytes"]
    d = [l for l in difflib.unified_diff(a, b, "old", "new", n=0, lineterm="")
         if not l.startswith(("---", "+++"))]
    return d[:lines] + ([f"... ({len(d) - lines} more diff lines)"] if len(d) > lines else [])


def spoiler_with_sorted_starting_items(text: str) -> str:
    head, marker, rest = text.partition("\n\nStarting Items:\n\n")
    if not marker:
        return text
    starting, end, tail = rest.partition("\n\nLocations:\n")
    return head + marker + "\n".join(sorted(starting.split("\n"))) + end + tail


def compare(base: dict, new: dict, verbose: bool = True, strict: bool = False) -> int:
    bad = 0
    for key in sorted(set(base["runs"]) | set(new["runs"])):
        a, b = base["runs"].get(key), new["runs"].get(key)
        if a is None or b is None:
            print(f"{key}: only in {'new' if a is None else 'baseline'}")
            bad += 1
            continue
        msgs = []
        if a["status"] != b["status"]:
            msgs.append(f"status {a['status']} -> {b['status']}")
        if a.get("counts") != b.get("counts"):
            ca, cb = a.get("counts", {}), b.get("counts", {})
            msgs.append("counts " + ", ".join(f"{k} {ca.get(k)} -> {cb.get(k)}"
                                              for k in sorted(set(ca) | set(cb)) if ca.get(k) != cb.get(k)))
        aa, ab = a["artefacts"], b["artefacts"]
        soft = []
        for name in sorted(set(aa) | set(ab)):
            if name in SOFT and not strict and name in aa and name in ab:
                if aa[name]["sha256"] != ab[name]["sha256"]:
                    soft.append(f"~ {key} {name}: changed (soft - core playthrough culling "
                                f"is not reproducible; not a failure)")
                continue
            if (name == "spoiler" and not strict and name in aa and name in ab
                    and aa[name]["sha256"] != ab[name]["sha256"]
                    and spoiler_with_sorted_starting_items(unart(aa[name], base.get("blobs")).decode("utf-8"))
                    == spoiler_with_sorted_starting_items(unart(ab[name], new.get("blobs")).decode("utf-8"))):
                soft.append(f"~ {key} spoiler: Starting Items order only (soft - core playthrough culling "
                            f"reorders it; not a failure)")
                continue
            if name not in aa or name not in ab:
                msgs.append(f"{name}: {'added' if name not in aa else 'removed'}")
            elif aa[name]["sha256"] != ab[name]["sha256"]:
                msgs.append(f"{name}: changed ({aa[name]['size']} -> {ab[name]['size']} bytes)")
                if verbose:
                    msgs += ["    " + l for l in readable_diff(unart(aa[name], base.get("blobs")),
                                                           unart(ab[name], new.get("blobs")))]
        for m in soft:
            print(m)
        if msgs:
            bad += 1
            opts = next((c["options"] for c in base["matrix"] if c["id"] == key.split("/")[0]), {})
            print(f"✗ {key}  {json.dumps(opts)}")
            for m in msgs:
                print(f"  {m}")
    n = len(set(base["runs"]) | set(new["runs"]))
    print(f"{'OK' if not bad else 'DIFFERENT'}: {n - bad}/{n} runs identical"
          f" (baseline apworld {base['apworld']['head'][:10]}, now {new['apworld']['head'][:10]})")
    return 1 if bad else 0


def check(args) -> int:
    base = json.loads(Path(args.baseline).read_text())
    if base.get("format") != FORMAT:
        raise SystemExit(f"{args.baseline}: format {base.get('format')}, this tool writes {FORMAT}")
    matrix = base["matrix"]
    if args.only:
        matrix = [c for c in matrix if c["id"] in args.only.split(",")]
        base = dict(base, runs={k: v for k, v in base["runs"].items()
                                if k.split("/")[0] in {c["id"] for c in matrix}})
    hashseed = args.hashseed if args.hashseed is not None else base.get("hashseed")
    runs = run_matrix(matrix, base["seeds"], hashseed, args.jobs,
                      Path(args.logs) if args.logs else None)
    new = {"apworld": git_state(), "runs": runs, "matrix": matrix}
    new["blobs"] = pool_blobs(runs)
    if args.save:
        Path(args.save).write_text(json.dumps(dict(base, **new, hashseed=hashseed), indent=1,
                                              sort_keys=True))
    return compare(base, new, not args.quiet, args.strict)


def diff(args) -> int:
    a = json.loads(Path(args.a).read_text())
    b = json.loads(Path(args.b).read_text())
    return compare(a, b, not args.quiet, args.strict)


def matrix_cmd(args) -> int:
    if args.regen:
        doms = option_domains()
        rows = pairwise(doms)
        print(f"# {len(rows)} pairwise rows over {len(doms)} options:", file=sys.stderr)
        for name, vals in doms:
            print(f"#   {name}: {vals}", file=sys.stderr)
        for r in rows:
            print("    " + json.dumps(r).replace("true", "True").replace("false", "False") + ",")
        return 0
    for c in combos(MATRIX):
        print(c["id"], json.dumps(c["options"]))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    jobs = min(16, os.cpu_count() or 4)
    for name in ("record", "check"):
        p = sub.add_parser(name)
        p.add_argument("baseline" if name == "check" else "out")
        p.add_argument("-j", "--jobs", type=int, default=jobs)
        p.add_argument("--hashseed", help="PYTHONHASHSEED for the generator subprocesses "
                       "(default: inherit; check defaults to the baseline's)")
        p.add_argument("--only", help="comma-separated combo ids, e.g. c00,c07")
        p.add_argument("--logs", help="directory to keep the logs of failed generations in")
        add_core_arguments(p)
        if name == "record":
            p.add_argument("--seeds", help=f"comma-separated (default {SEEDS})")
        else:
            p.add_argument("--save", help="also write this run as a recording")
            p.add_argument("-q", "--quiet", action="store_true", help="no content diffs")
            p.add_argument("--strict", action="store_true", help="SOFT artefacts fail too")
    p = sub.add_parser("diff")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--strict", action="store_true")
    p = sub.add_parser("matrix")
    p.add_argument("--regen", action="store_true",
                   help="rebuild a pairwise matrix from the current options.py")
    add_core_arguments(p)
    args = ap.parse_args(argv)
    if args.cmd in ("record", "check") or (args.cmd == "matrix" and args.regen):
        use_core(args)
    return {"record": record, "check": check, "diff": diff, "matrix": matrix_cmd}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())

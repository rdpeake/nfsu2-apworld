# Contributing

- **Data**: `data/` is generated, so a pull request that changes it is closed
  automatically. Report a data correction as an issue.
- **Code**: pull requests are welcome. For anything larger than a small fix,
  open an issue first so the shape can be agreed.

A useful issue says:

- the apworld version, and your options yaml;
- the spoiler log, or the seed and room;
- what happened in game, and what you expected.

A data correction (a race, price or condition that looks wrong) is best
reported against the game itself, saying what you checked.

## Layout

| part | files | holds |
|---|---|---|
| Archipelago | `__init__.py` | the World: each hook calls the same-named function of the same-named module |
| | `options.py` | the player options, and `career_options` (the planner's `CareerOptions` from them) |
| | `items.py` | the item rows, the pool, `create_item`, and `pre_fill`'s precollect and filler demotions |
| | `locations.py` | one function per location family (`race_locations`, `win_locations`, `sponsor_race_locations`, `part_locations`, ...) building the location rows |
| | `regions.py` | the stage and map regions, their entrances, `create_regions` |
| | `rules.py` | one rule function per location family (`race_rule`, `free_check_rule`, `race_win_rule`, `url_win_rule`, `sponsor_race_rule`, `part_rule`, `stage_clear_rule`, `barrier_rule`, ...), each returning the Archipelago rule; `set_rules` sets the rows' rules |
| | `output.py` | slot data, the `.apnfsu2` (`NFSU2Patch`), and Universal Tracker's room round trip |
| | `descriptions.py` | item and location texts, hint information |
| planner | `career/` | plans the career from option values and a generator; imports nothing from Archipelago |
| | `career/model.py` | `CareerOptions`, `PlanError`, the result types and `CareerPlan` |
| | `career/planner.py` | `build_plan` and its steps, in the order they run: each race's terms and the draw pool, URL leagues, item races, every stage's league, sponsor races, the deal, win counters, the candidate-list check, stage requirements, names and unlocks, starting items, the checks no item opens, the car, performance-part, outrun-category and cosmetic shuffles, the SUV wins, performance parts |
| | `career/writes.py` | what a plan writes: the bundle edits (`bundle_edits`), the unlock-table rows, the tracker block of slot data |
| game data | `gamedata.py`, `ids.py`, `bundle.py` | the vanilla tables as typed records (`game_data()`: races, career, map, cars, shop, showcase offers), the frozen names and ids, the bundle reader and applier |
| player tools | `installer.py`, `cleanup.py`, `components.py`, `offline.py`, `offline_ui.py` | applying a patch, removing old seeds, the Launcher entries, the offline randomiser |

`generate_early` turns the options into a `CareerOptions`, calls
`build_plan(options, random.Random(plan_seed))`, and keeps the plan and its
item, location and entrance rows. Every draw from the generator happens in one
order, so the same options and seed give the same career for every caller.
A `PlanError` is raised as `OptionError`.

The offline randomiser loads the folder as a package without running
`__init__.py` (which registers the world), as `tools/plan_selftest.py`'s
`load_package` does:

```python
import importlib.util, random, sys

spec = importlib.util.spec_from_file_location(
    "nfsu2", APWORLD_DIR / "__init__.py",
    submodule_search_locations=[str(APWORLD_DIR)])
sys.modules["nfsu2"] = importlib.util.module_from_spec(spec)   # not executed

from nfsu2.bundle import apply_patch
from nfsu2.career import CareerOptions, build_plan, bundle_edits

plan = build_plan(CareerOptions(race_order="full"), random.Random(seed))
patched, report = apply_patch(bundle_bytes, bundle_edits(plan))
```

`CareerOptions` takes the keys and defaults `options.py` declares.

- **`pin_order_safe`**: offline only (`offline.py` turns it on); a race that
  ends a stage is last on its shared pin. The Archipelago client has a chooser
  instead.
- **Shuffles** (`car_shuffle`, `perf_part_shuffle`, `cosmetic_shuffle`): draw
  last, so turning one on moves no race; off adds nothing to the patch.
- **Cosmetic layouts**: redrawn until every stage's required DVDs stay
  reachable; `career/planner.visual_points` is a lower bound on the visual
  rating one car can carry at each stage.

## Building

- `python3 build_apworld.py`: `build/nfsu2.apworld`.
- `python3 tools/build_offline.py`: `build/nfsu2-offline.pyz`, `build/README-OFFLINE.txt`.

## Checks

- `tools/selftest.py`: the bundle applier against a bundle built from nothing.
- `tools/plan_selftest.py`: the planner with Archipelago imports refused, its
  options against `options.py`, and its edits applied to a bundle built from
  the data tables.
- `tools/offline_selftest.py GAME_FOLDER`: the offline randomiser end to end,
  on the game folder's own bundle too.
- `tools/golden.py check BASELINE.json`: regenerates a fixed matrix of seeds
  and compares every output a player or server receives. A refactor must
  leave it identical.
- `tools/determinism_check.py --seed N`: generates a few combinations several
  times each, with a different PYTHONHASHSEED per run, and requires every
  output to match run to run.
- `tools/tracker_check.py`: regenerates seeds the way Universal Tracker does,
  from slot data alone.
- golden, determinism_check and tracker_check run Archipelago: `--ap-core DIR`
  (or `NFSU2_AP_CORE`) is a core checkout whose `worlds/nfsu2` is this
  apworld; `--ap-pylibs DIR` (or `NFSU2_AP_PYLIBS`) holds its requirements
  when the Python running it lacks them.
- `tools/make_ids.py --verify`: the frozen id table against `ids.vocabulary`.
- `tools/compat_check.py`: applies a seed to a real bundle and prints the
  hashes of the files the installer writes.

## Vanilla assumptions

Code that is only correct while a game axis is as the retail game has it
carries one comment:

    # VANILLA: <axis> - <what is assumed>; revisit when <axis> is randomized.

Randomizing an axis means revisiting every place marked with it:

    grep -rn "# VANILLA:" --include=*.py

## File formats

The game formats (the chunked bundle, the career tables, JDLZ) are documented
in [nfsu2-reference](https://github.com/rdpeake/nfsu2-reference); the fields
the patch writes are listed in [`data/REFERENCE.md`](data/REFERENCE.md). This
section covers the two files this repository defines. The slot-data keys are
in [`docs/tracker_en.md`](docs/tracker_en.md).

```mermaid
flowchart LR
    G["generation<br/>output.patch_payload"] --> Z[".apnfsu2<br/>zip: patch.json"]
    Z --> I["installer.install<br/>(player's machine)"]
    S["GLOBAL\GLOBALB.LZC / .BUN<br/>the player's own files, read only"] --> I
    I -- "bundle.apply_patch" --> B["GLOBAL\GLOBALB_AP_&lt;H8&gt;.LZC / .BUN"]
    I -- "bundle.unlock_file_bytes" --> U["GLOBAL\GLOBALB_AP_&lt;H8&gt;.APUNLOCK"]
    B --> M["nfsu2_ap.asi<br/>redirects the bundle name"]
    U --> M
```

`<H8>` is the first eight characters of `seed_hash`, upper case. A copy is
built for each of `GLOBALB.LZC` / `GLOBALB.BUN` the install has; the
`.APUNLOCK` shares the stem. Nothing is edited in place and nothing is
deleted (`cleanup.py` is the separate removal step). A JDLZ-compressed source
(the stock `GlobalB.lzc`) is expanded first, and every copy is written as the
plain chunk stream, which the game loads under either name.

### `patch.json` (inside the `.apnfsu2`)

Built by `output.patch_payload`, applied by `bundle.apply_patch`. Every edit is
addressed by record or row, never by file offset.

| key | holds |
|---|---|
| `patch_version`, `game`, `seed_hash`, `save_leaf`, `race_sanity` | identity; `seed_hash` names the output files |
| `bundle` | `logical_name` `GLOBALB`, `output_name` `GLOBALB_AP_<H8>` |
| `career` | `section` `0x34A11`, `stride` `0x88`, `writes: [{record, offset, value, name, role}]` |
| `stage_settings` | `section` `0x34A18`, `stride` `0x50`, `writes: [{row, offset 0x28, value, goal_race, stage}]` |
| `opponents` | `slot_base` `0x40`, `slot_stride` `0x0C`, `writes: [{record, slot, offset 0x02, value, name}]` |
| `car_unlocks` | `section` `0x34A1F`, `race_offsets [4, 8]`, `retargets: [{from, to, count, ...}]`; with `car_shuffle`: `name_offset 0`, `car_names: [{from, to, races, ...}]` |
| `part_unlocks` | `section` `0x34A1C`, `writes: [{row, id, level, offset, was, value}]`; with a part shuffle: `conditions: [{row, id, level, type_offset, offset, was_type, was, type, value, ...}]` |
| `showcase_offers` | only with `perf_part_shuffle`: `section` `0x34A1B`, `stride` `0x18`, `reward_kind_offset 0x14`, `reward_kind 2`, `writes: [{row, offset, was, value}]` |
| `payouts` | `multiplier` 1..10 and where it applies |
| `unlock_table` | the `.APUNLOCK` content, below: `rows`, `races` (APRN; location `null` when the win sends none of its own), `ungated` (APRH), `labels` (APNM); plus `names` for reading the patch by eye |

Each block carries the `section` and `stride` it was built against, and
`apply_patch` refuses on any disagreement. It also refuses, before writing a
byte:

- a `career` offset outside `RACE_WRITABLE` or a value outside its set; a
  write whose `name` is not the record's; reward type 2 without condition
  kind 3 or 4 on the same record;
- an `opponents` slot at or past the record's count, or a value other than 1
  or 3;
- a `part_unlocks` write that does not find its `id` and `was` on a counter
  condition, or changes more than the low 16 bits (the threshold);
- `car_unlocks` that do not find exactly `count` cells holding `from`;
  `car_names` that are not a permutation or whose rows do not hold `races`;
- `conditions` that do not find their `id`, type and value, carry a type the
  table does not use, a shop the table does not name, a counter outside stages
  1-5, or share a slot with a threshold write;
- `showcase_offers` writes outside a reward-kind-2 row's id cells, or that are
  not a reordering;
- an output whose length differs from the input.

The bundle is located by walking its chunks, never by byte pattern, and
refused unless the top-level chunks account for the whole file. Each table is
the largest chunk with its id; the part-unlock table is written in every
non-empty copy.

### The `.APUNLOCK` file

Written by `bundle.unlock_file_bytes`, read by the client. Little-endian,
sections in this order:

```mermaid
flowchart TD
    T["table (required)<br/>char[8] NFSU2APU · u16 version = 1 · u16 count<br/>count x {u16 record, u16 item offset}<br/>strictly ascending by record"]
    T --> RN["APRN (required)<br/>char[4] · u16 count == row count<br/>per row, in row order: u16 record, u16 location offset<br/>(0xFFFF: sponsor race), u8 n, n bytes name"]
    RN --> RH["APRH (always written; optional to the reader)<br/>char[4] · u16 count<br/>u16 record, u16 location offset, u8 n, name<br/>ascending, no record that is also a row"]
    RH --> NM["APNM (only when there are shop labels)<br/>char[4] · u16 count<br/>u16 location offset, u8 n, item, u8 m, player<br/>ascending; m = 0: this slot's own item"]
```

- A race is locked if and only if it has a row. APRH lists the races no item locks
  with a check of their own: the hidden races under `hidden_races: vanilla`,
  and S5_CIRCUIT_36 ("Stage 5 Grand Final") with per-race checks on, which
  the game offers with no stage test. Item offsets are ids minus `item_base`;
  location offsets are ids minus `location_base`.
- Names are folded to `bundle.LABEL_CHARSET` and capped at `RACE_NAME_MAX`
  (40), `LABEL_ITEM_MAX` (60) and `LABEL_PLAYER_MAX` (16) bytes.

**`content_crc`** (slot data, `bundle.unlock_content_crc`) is `zlib.crc32` of
the table section, continued over four bytes per row in row order from that
record in the patched bundle: stage `+0x37`, reward type `+0x34`, SUV flag
`+0x0D`, hidden flag `+0x7F`. The name sections are outside it, so a label can
never refuse a seed. The client recomputes it at profile load; a stale or
foreign bundle or table fails it.

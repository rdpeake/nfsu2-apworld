# Need for Speed Underground 2

## Where is the options page?

There is none on archipelago.gg. In the Archipelago Launcher, run *Generate Template Options*: it writes
`Need for Speed Underground 2.yaml`, with every option, to Archipelago's `Players/Templates` folder. The
[setup guide](setup_en.md) has every step.

## What does randomization do to this game?

- **Locked races**: most races start locked. A locked race appears on the map once its unlock item has arrived **and**
  your career has reached the stage the seed placed it in.
- **Races with no item**: URL league races open by wins; hidden races (except under `hidden_races: unhidden`) and the
  grand final need no item.
- **Checks**: races won, win counts and (optionally) performance part purchases. Your progress depends on items found by
  you and the other players.

Depending on your options:

- **Race order**: races move between the six career stages (0-5), swapping with races of their kind or freely.
- **URL leagues**: each stage's Underground Racing League can be rebuilt from races of the whole career, ending on a new
  final race; the retail URL races become ordinary races.
- **Sponsor, SUV and hidden races**: can be shuffled in with the rest.
- **Laps**: URL races and other circuit races can be cut to one lap per leg. A one-lap circuit race shows in the game
  as a sprint and runs normally.
- **Stage requirements**: the wins a stage needs before its final race opens are rewritten to fit the races the seed
  placed there.
- **Performance parts**: buying each part (engine, brakes, tires and so on) can be a check.
- **Money**: race prize money and Cash items can be multiplied.
- **Car shuffle** (`car_shuffle`): which race unlocks each car.
- **Performance part shuffle** (`perf_part_shuffle`): when each performance part level goes on sale.
- **Cosmetic shuffle** (`cosmetic_shuffle`): when each visual part goes on sale, within its kind.

## What items and locations get shuffled?

**Items:**

- **Race unlocks.** `race_sanity: by_stage_and_type` (the default): one item per group, such as "Stage 3 Drift Races".
  `race_sanity: full`: one item per race, such as "Stage 3 Circuit 2".
  - A stage's final race, where it is a check, has its own item ("Stage 3 Finale").
  - Sponsor races open with "Sponsor Race 1 (Stage 3)"-style items.
- **Performance parts**, when `perf_sanity` is not off: one item per part ("Engine: ...") or, with
  `perf_progressive: true`, progressive items per category ("Progressive Engine Part"). A received part goes on every
  car in your garage.
  - `perf_sanity: per_car`: every garage slot has its own part items ("Engine: ... (Slot 2)", "Progressive Engine Part
    (Slot 2)"), fitted only to the car in that slot; a car traded into the slot gets them too.
  - **Drag races**: from Stage 2 on, drag opponents are tuned to the stage while your car has only the parts you have
    received. A stage's drag races are in logic only once you hold a number of part items (`drag_part_requirement`);
    those parts are progression.
- **Cash**, the filler item.

**Locations:**

- **Win counts**, in each stage: "Stage 3 Race Win 5" once you have won any five regular races in Stage 3; "Stage 3 URL
  Win 2" likewise for URL races.
- **Each race won** ("Stage 3 Circuit 2", "Stage 3 Finale", ...), with `per_race_checks: true` (the default).
  - URL races that open by win counts are not checks of their own; with `url_races: shuffled` each stage's URL final is
    ("Stage 3 Finale").
  - "Stage 5 Grand Final", the last race of the career: needs no item and opens once Stage 5's final race is won.
- **Sponsor races**: your first, second and third sponsor race won in each stage.
- **Performance parts**: buying each part for the first time ("Buy Engine: ..."). With `perf_sanity: per_car`, once
  per garage slot ("Buy Engine: ... (Slot 2)"), which needs that garage slot: one sponsor signed at each sponsor stage
  before it.

## What is the goal?

Clear the last stage your seed requires (`required_stages`).

- **6** (the default): win Stage 5's grand final, which opens once Stage 5's final race is won.
- **N below 6**: clear Stages 0 to N-1.

## Can I miss checks?

Not by default. The game shows only races of your current stage, so once you advance, races you did not drive in the
stage you left are gone.

- `stage_exit_checks: auto_send` (the default): their checks are sent for you when you clear the stage.
- `stage_exit_checks: missable`: they are lost, so they hold only filler.

## Hidden shops and DVD shoots

These are the retail game's rules; the seed's logic follows them.

- **Hidden shops**: a hidden shop is not on the map until you drive onto its marker, at or after the stage it opens in.
  The performance shops of Stages 2, 4 and 5 are hidden.
- **Performance parts**: Tires, Brakes and Weight Reduction at every level, and Nitrous, Transmission and Turbo level 3,
  go on sale only once the hidden performance shop for their level is found: Stage 2 for level 1, Stage 4 for level 2,
  Stage 5 for level 3.
  - With `perf_part_shuffle: on` these needs move to other parts; the check's hint says `Find hidden Stage S perf shop`.
- **DVD shoots**: Stages 2 to 5 have 1, 2, 3 and 4 DVD shoots. A stage's finale opens, and the stage clears, only once
  all its DVD shoots are done.
  - Each DVD is offered once your car's visual rating reaches its stars: the last one of Stages 2 to 5 needs 1, 3, 6
    and 10 stars.
- **Visual rating**: the stars the shop screen shows for your car, from the visual parts fitted to it; at most 10.

## What does another world's item look like in Need for Speed Underground 2?

Nothing in the city changes. A location is a race win, a win count or a shop purchase; the check is sent the moment it
happens. Buying a part that is a check charges the normal price and greys the row out; the part itself comes when its
item arrives.

## When the player receives an item, what happens?

- **Race unlock**: the race appears on the map once your career is at its stage.
- **Performance part**: fitted to your cars (`per_car`: to its slot's car).
- **Cash**: added to your career's money.
- **HUD banner**: in free roam, every item that arrives while the game is connected is announced ("Unlocked: Stage 3
  Circuit 2", "Received: Cash"). In races and menus it waits. Starting items, and items that arrived while the game was
  not connected, show no banner; the connect panel counts them.
- **Race pins**: driving onto a race's map pin shows the name this seed gives that race on the banner, so hints can be
  matched to pins. Where several races share a pin, PgUp/PgDn cycles through them.

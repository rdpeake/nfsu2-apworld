# Need for Speed Underground 2

## Where is the options page?

There is none on archipelago.gg. In the Archipelago Launcher, run *Generate Template Options*: it writes
`Need for Speed Underground 2.yaml`, with every option, to Archipelago's `Players/Templates` folder.

## What does randomization do to this game?

Every race in the career starts locked. A race only appears on the map once its unlock item has arrived **and** your
career has reached the stage the seed placed it in. Winning races, reaching win counts and (optionally) buying
performance parts send checks, so your progress through the career depends on items found by you and the other players
in the multiworld.

Depending on your options:

- Races can move between the six career stages (0-5), either swapping with races of the same kind or freely.
- Each stage's Underground Racing League (URL) can be rebuilt from races of the whole career, ending on a new final
  race; the usual URL races then become ordinary races.
- Sponsor races, SUV races and the hidden races can be shuffled in with the rest.
- URL races and other circuit races can be cut to one lap per leg.
  A one-lap circuit race shows in the game as a sprint and runs and completes normally.
- How many race wins a stage needs before its final race opens is rewritten to fit the races the seed placed there.
- Buying each performance part (engine, brakes, tyres and so on) can be a check.
- Race prize money and Cash items can be multiplied.

## What items and locations get shuffled?

**Items:**

- **Race unlocks.** By default one item opens a group, such as "Stage 3 Drift Races"; with Race Sanity: full there is one
  item per race, such as "Stage 3 Circuit 2". A stage's final race, where it is a check, is its own item ("Stage 3
  Finale"), and sponsor races are unlocked by "Sponsor Race 1 (Stage 3)"-style items.
- **Performance parts**, when Performance Part Sanity is on: either one item per part ("Engine: ...") or progressive
  items per category ("Progressive Engine Part"). A received part goes on every car in your garage.
  With the per_car option every garage slot has its own part items ("Engine: ... (Slot 2)", "Progressive Engine Part
  (Slot 2)"), each fitted only to the car in that slot; a car traded into the slot gets them too.
  From Stage 2 on, drag opponents are tuned to the stage while your car has only the parts you have received, so
  each stage's drag races are in logic only once you hold a number of part items (Drag Part Requirement); those parts
  are progression.
- **Cash**, the filler item.

**Locations:**

- Win counts in each stage: "Stage 3 Race Win 5" is sent once you have won any five regular races in Stage 3, and
  "Stage 3 URL Win 2" likewise for URL races.
- Each race you win ("Stage 3 Circuit 2", "Stage 3 Finale", ...), unless Per-Race Checks is off. URL races that open
  by win counts are not checks of their own; with URL Races: shuffled each stage's URL final is ("Stage 3 Finale").
  The last race of the career is always a check ("Stage 5 Grand Final"); it needs no item and opens once Stage 5's
  final race is won.
- Your first, second and third sponsor race won in each stage.
- Buying each performance part for the first time ("Buy Engine: ..."), or once per garage slot with the per_car option
  ("Buy Engine: ... (Slot 2)", which needs that garage slot: one sponsor signed at each sponsor stage before it).

## What is the goal?

Clear the last stage your seed requires. With Required Stages at 6 (the default) that means winning Stage 5's grand
final, which opens once Stage 5's final race is won; at a lower value the seed is complete once the stages before it are cleared.

## Can I miss checks?

Not by default. The game only shows races of your current stage, so once you advance, races you did not drive in the
stage you left are gone. With Stage Exit Checks: auto_send (the default) their checks are sent for you when you clear
the stage; with missable they are lost, and so only ever hold filler.

## What does another world's item look like in Need for Speed Underground 2?

Nothing in the city changes. A location is a race win, a win count or a shop purchase, and the check is sent the moment
it happens. Buying a part that is a check charges the normal price and greys the row out; you get the part itself only
when its item arrives.

## When the player receives an item, what happens?

A race unlock makes the race appear on the map once your career is at its stage. Received performance parts and Cash
are announced on the in-game HUD banner while you are free roaming. Driving onto a race's map pin shows the name this
seed gives that race on the banner, so hints can be matched to pins; where several races share a pin, PgUp/PgDn cycles
through them.

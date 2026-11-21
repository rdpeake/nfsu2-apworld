# Need for Speed Underground 2 Offline Randomizer

The offline randomizer shuffles the career of your own copy of the game, with the same planner the Archipelago world
uses, and writes it straight into the game's career data. There is no server to connect to and no client mod: you
start the game and play.

What it changes is data the game reads at startup: which stage each race is in, which race finishes each stage and
how many wins it waits for, URL and sponsor races, the SUV restriction, hidden races, car and part unlocks, opponent
difficulty and race payouts. Every race is available as soon as its stage is reached; there are no items to find.

## Requirements

- Need for Speed Underground 2 whose career bundle (`GLOBAL\GlobalB.lzc`, or without one `GLOBAL\GLOBALB.BUN`) carries
  the **stock career**. The file may be the game's own or one from an **HD texture pack**, which ships its own
  `GlobalB` because the textures live in the same bundle: the randomizer reads the bundle's section tree, requires it to
  account for the whole file, and checks only the career tables it plans from and writes (sections `0x34A11`, `0x34A12`,
  `0x34A15`, `0x34A16`, `0x34A18`, `0x34A19`, `0x34A1B`, `0x34A1C`, `0x34A1D`, `0x34A1E`, `0x34A1F`) against the stock
  game's. A bundle whose career tables another mod has changed is refused, and the message names the table that
  differs.
- One of: the standalone `nfsu2-offline.exe`, or `nfsu2-offline.pyz` and Python 3.10 or later (see **Without the
  Archipelago Launcher**); Archipelago 0.6.7
  or later with `nfsu2.apworld` installed (for the Launcher entry); or Python 3.10 or later and a checkout of this
  world.

The game executable is not checked or changed, and nothing is downloaded.

## Using the Launcher

1. Open the Archipelago Launcher and run **NFSU2 Offline Randomizer**.
2. The first time, you are asked for your game folder (the one holding `SPEED2.EXE`). It is saved in `host.yaml` as
   `nfsu2_options: game_folder:`, shared with the Archipelago setup entry.
3. Choose a seed (a random one is filled in; **New** draws another) and the options, then click **Apply**.
4. **Restore original** puts the game's own file back.

Run from a command line rather than inside the Launcher, the entry opens the standalone tool's window (below) with the
game folder from `host.yaml`.

What was written goes to the Launcher's log; the seed's contents do not.

## Without the Archipelago Launcher

Two standalone forms are attached to the release beside `nfsu2.apworld`, each with a `README-OFFLINE.txt` that says the
same as this section. Neither needs Archipelago.

- **`nfsu2-offline.exe`** (Windows, nothing to install): **double-click it.**
- **`nfsu2-offline.pyz`** (any system with Python 3.10 or later; `py` is the Windows Python launcher, `python` works
  too): double-click it, or run `py nfsu2-offline.pyz`.

Started without arguments, either opens the randomizer's window:

1. **Game folder**: **Browse...** to the folder holding `SPEED2.EXE`. The window says what it finds there: whether a
   seed is applied, and whether the Archipelago mod is installed (choose **Play unmodified** in its login window).
2. **Seed**: a random one is filled in; type your own, or **New seed** draws another.
3. The options, grouped as in the Archipelago options (Races, Goal, Shops, Money, Shuffles). The Archipelago-only options are
   not shown.
4. **Apply** writes the seed. The status pane below the buttons shows what was written, or why nothing was: a career
   mod's bundle (naming the table), a texture pack updated over a seed (see **What it writes**), a bad seed or option.
5. **Open spoiler** opens the seed's spoiler log; **Restore original** puts the game's own file back.

The game folder and the options are remembered between runs in `%APPDATA%\nfsu2-offline\settings.json` (elsewhere
`~/.config/nfsu2-offline/settings.json`; the `NFSU2_OFFLINE_CONFIG` variable names another file). The `.pyz` started
by double-click runs under `python.exe`, whose console is hidden while the window is open.

Given arguments, both are the command line:

```
py nfsu2-offline.pyz --help
py nfsu2-offline.pyz options
py nfsu2-offline.pyz apply --game "C:\Games\NFSU2" --seed 12345 --option race_order=full
py nfsu2-offline.pyz restore --game "C:\Games\NFSU2"

nfsu2-offline.exe apply --game "C:\Games\NFSU2" --seed 12345
start /wait nfsu2-offline.exe restore --game "C:\Games\NFSU2"
```

The exe is a **windowed** program, so a double-click opens no console. From a terminal it prints into that terminal's
console, but `cmd` does not wait for a windowed program: the prompt can come back before the output. `start /wait`
waits, and passes the exit code back (`%ERRORLEVEL%`: 0 done, 1 refused, 2 bad arguments). A leading `--cli` is
accepted and ignored (`nfsu2-offline.exe --cli apply ...`). Run with arguments but no terminal (a shortcut), it shows
the output in a message box.

From a checkout, `python3 tools/build_offline.py` builds `build\nfsu2-offline.pyz` and `build\README-OFFLINE.txt`.

The exe on the release is built by the repository's GitHub Actions workflow (`.github/workflows/offline-exe.yml`) with
PyInstaller (`--onefile --windowed`). The workflow runs only by hand (**Actions > Offline randomiser exe > Run
workflow**) and never creates a release: with no tag it uploads the `nfsu2-offline-exe` artifact; with a release's tag it
builds that tag and adds the exe and its README to that existing release. **The exe is untested**: it was written
without a Windows machine to run it on. To test it first, use the `.pyz` (any Python 3.10 or later), or build the
identical exe locally with `tools\build_offline_exe.bat` (Python 3.10 or later on `PATH`; it makes a venv under
`build\`, installs PyInstaller there and writes `dist\nfsu2-offline.exe` and `dist\README-OFFLINE.txt`).

## Using the command line

From a checkout of the world:

```
python3 offline.py apply --game "C:\Games\NFSU2" --seed 12345 --option race_order=full --option url_races=shuffled
python3 offline.py restore --game "C:\Games\NFSU2"
python3 offline.py options
```

`--seed` is optional (a random seed is chosen and printed). `--option KEY=VALUE` may be repeated. Unknown commands,
flags or options are refused. The installed Launcher accepts the same arguments:
`ArchipelagoLauncher.exe "NFSU2 Offline Randomizer" -- apply --game "C:\Games\NFSU2"`.

## Options

`offline.py options` lists them with their values and defaults. They mean what they mean in the Archipelago world:

| option | values | default |
|---|---|---|
| `race_order` | vanilla, shuffled, full | shuffled |
| `stage_advance_races` | 50..100 | 100 |
| `sponsor_races` | per_slot, all_plain | per_slot |
| `stage_requirement` | vanilla_or_less, match_seed | vanilla_or_less |
| `suv_races` | vanilla, any_car | any_car |
| `url_races` | vanilla, shuffled | vanilla |
| `url_race_laps` | vanilla, one | vanilla |
| `circuit_race_laps` | vanilla, one | vanilla |
| `drag_part_requirement` | 0..100 | 100 |
| `hidden_races` | not_ap, vanilla, unhidden | not_ap |
| `race_payout_multiplier` | 1..10 | 1 |
| `car_shuffle` | off, on | off |
| `perf_part_shuffle` | off, on | off |
| `cosmetic_shuffle` | off, on | off |

Options added to the world's career planner later appear in the list by themselves.

These shape only the Archipelago layer (items, checks and logic) and have no effect offline; they are held at their
defaults: `race_sanity`, `stage_exit_checks`, `starting_races`, `perf_sanity`, `per_race_checks`,
`perf_progressive`. `hidden_races: not_ap` and `vanilla` differ only in checks, so offline they write the same game.
`url_races: shuffled` needs `race_order` shuffled or full; with `race_order: vanilla` the retail league plays.
The world's `required_stages` is not used either: offline you play the whole career.

## What it writes

All in the game's `GLOBAL` folder, next to the bundle:

| file | |
|---|---|
| `GlobalB.lzc` | the randomized career data, written uncompressed (the game reads either form) |
| `GlobalB.lzc.orig` | the file you had before the first apply (the game's own or your texture pack's), copied once and never overwritten |
| `GlobalB.lzc.offline-spoiler.txt` | the seed, the options, every stage's races, the race that ends it and win thresholds; per car, the race that unlocks it (US release / other regions) and which cars are in the lot from the start; the performance part levels, outrun performance categories and cosmetics (by kind) whose unlock differs from the stock game, each as "unlocks at stage S after N wins (was ...)" or "when shop X opens" |
| `GlobalB.lzc.offline.json` | which seed was applied, so a later run can tell its own file from another mod's |

Applying again with a different seed starts from the `.orig` copy; applying the same seed and options writes nothing.
The file is replaced in one step, so an interrupted run leaves the old file or the new one. **Restore** puts the `.orig`
bytes back exactly, so with a texture pack you get the texture pack's file back.

**Installing or updating a texture pack after randomizing.** The pack overwrites the randomized file. The next apply
sees a file it did not write and refuses rather than guess: randomizing from the old `.orig` would undo the pack's
update, and replacing the `.orig` would lose the file in it. If the new file is the one to keep, delete
`GlobalB.lzc.orig` and apply again; the new file becomes the original. To go back to the old `.orig` instead, run
restore. (Install the pack before randomizing and none of this comes up.)

## Playing a seed

- **Start a new career profile for each seed.** A career saved under another seed, or under the original, will not
  match the new tables.
- **Restart the game after applying or restoring**: the career data is read when the game starts.
- If the Archipelago mod (`scripts\nfsu2_ap.asi`) is installed, its login window appears when the game starts. Choose
  **Play unmodified** for offline play, or remove the mod. The randomizer warns when it finds it.
- **Shared map pins.** Some pins hold more than one race of a stage. The game starts the one that comes first in its
  career table; win it and the next one appears on the same pin. A race that ends a stage or a league is always the last on its pin,
  so nothing is left behind it when the stage ends.
- Texture packs that replace `GlobalB.lzc` combine with it. Mods that change the career (races, shops, unlocks) do
  not: the randomizer plans from the stock career tables and refuses a bundle whose tables differ.

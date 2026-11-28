# Need for Speed Underground 2 Offline Randomizer

Shuffles the career of your own copy of the game with the Archipelago world's planner, written into the game's career
data. No server, no client mod, no items: every race is open once its stage is reached.

- **Changes**: the stage of each race, the race that ends each stage and its win count, URL and sponsor races, the SUV
  restriction, hidden races, car and part unlocks, opponent difficulty, race payouts.

## Requirements

- **Game**: Need for Speed Underground 2 whose career bundle (`GLOBAL\GlobalB.lzc`, or without one
  `GLOBAL\GLOBALB.BUN`) carries the **stock career**.
  - **HD texture packs**: accepted. Their `GlobalB` is checked only in the career tables (sections `0x34A11`,
    `0x34A12`, `0x34A15`, `0x34A16`, `0x34A18`, `0x34A19`, `0x34A1B`, `0x34A1C`, `0x34A1D`, `0x34A1E`, `0x34A1F`).
  - **Career mods**: refused; the message names the table that differs.
- **The tool**, one of:
  - `nfsu2-offline.exe` (Windows);
  - `nfsu2-offline.pyz` and Python 3.10 or later;
  - Archipelago 0.6.7 or later with `nfsu2.apworld` installed (the Launcher entry);
  - Python 3.10 or later and a checkout of this world.

The downloads are on the [release page](https://github.com/rdpeake/nfsu2-apworld/releases/latest).

The game executable is not checked or changed, and nothing is downloaded.

## Using the Launcher

1. Open the Archipelago Launcher and run **NFSU2 Offline Randomizer**.
2. If the game is not in `C:\Program Files (x86)\EA GAMES\Need for Speed Underground 2`, you are asked for its folder
   (the one holding `SPEED2.EXE`) the first time. It is saved in `host.yaml` as `nfsu2_options: game_folder:`, shared
   with the Archipelago setup entry.
3. Choose a seed (a random one is filled in; **New** draws another) and the options, then click **Apply**.
4. **Restore original** puts the game's own file back.

- **From a command line**: the entry opens the standalone window (below) on the game folder from `host.yaml`. The folder
  cannot be changed there, and nothing is remembered.
- **Log**: what was written goes to the Launcher's log; the seed's contents do not.

## Without the Archipelago Launcher

Two standalone forms, on the [release page](https://github.com/rdpeake/nfsu2-apworld/releases/latest) beside
`nfsu2.apworld`. Neither needs Archipelago. `README-OFFLINE.txt` beside them says the same as this section.

- **`nfsu2-offline.exe`** (Windows, nothing to install): **double-click it.**
- **`nfsu2-offline.pyz`** (Python 3.10 or later; `py` is the Windows Python launcher, `python` works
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

- **Remembered**: the game folder and the options, in `%APPDATA%\nfsu2-offline\settings.json`
  (`NFSU2_OFFLINE_CONFIG` names another file).
- **Console**: the `.pyz` started by double-click hides its console while the window is open.

Given arguments, both are the command line:

```
py nfsu2-offline.pyz --help
py nfsu2-offline.pyz options
py nfsu2-offline.pyz apply --game "C:\Games\NFSU2" --seed 12345 --option race_order=full
py nfsu2-offline.pyz restore --game "C:\Games\NFSU2"

nfsu2-offline.exe apply --game "C:\Games\NFSU2" --seed 12345
start /wait nfsu2-offline.exe restore --game "C:\Games\NFSU2"
```

The exe is a **windowed** program:

- **Double-click**: no console.
- **From `cmd`**: prints into the terminal, but `cmd` does not wait; the prompt can come back first. `start /wait` waits
  and sets `%ERRORLEVEL%`: 0 done, 1 refused, 2 bad arguments.
- **`--cli`**: a leading `--cli` is accepted and ignored (`nfsu2-offline.exe --cli apply ...`).
- **No terminal** (a shortcut with arguments): the output shows in a message box.

Building:

- **`.pyz`**: from a checkout, `python3 tools/build_offline.py` writes `build\nfsu2-offline.pyz` and
  `build\README-OFFLINE.txt`.
- **Release exe**: the GitHub Actions workflow `.github/workflows/offline-exe.yml` (PyInstaller `--onefile --windowed`),
  run by hand: **Actions > Offline randomiser exe > Run workflow**. No tag: uploads the `nfsu2-offline-exe` artifact. A
  release's tag: builds that tag and adds the exe and its README to that existing release. It never creates a release.
- **Local exe**: `tools\build_offline_exe.bat` (Python 3.10 or later on `PATH`): a venv under `build\` with PyInstaller,
  writing `dist\nfsu2-offline.exe` and `dist\README-OFFLINE.txt`.
- **The exe is untested** on Windows. The `.pyz` is the tested form.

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
| `hidden_races` | not_ap, vanilla, unhidden | not_ap |
| `race_payout_multiplier` | 1..10 | 1 |
| `car_shuffle` | off, on | off |
| `perf_part_shuffle` | off, on | off |
| `cosmetic_shuffle` | off, on | off |

- **Archipelago only** (no effect offline; held at the default): `race_sanity`, `stage_exit_checks`, `starting_races`,
  `perf_sanity`, `per_race_checks`, `perf_progressive`, `drag_part_requirement`.
- **`hidden_races`**: `not_ap` and `vanilla` differ only in checks; offline they write the same game.
- **`url_races: shuffled`**: needs `race_order` shuffled or full; with `race_order: vanilla` the retail league plays.
- **`required_stages`**: not used; offline you play the whole career.

## What it writes

All in the game's `GLOBAL` folder, next to the bundle. Without `GlobalB.lzc` the same names are on `GLOBALB.BUN`
(`GLOBALB.BUN.orig` and so on).

| file | |
|---|---|
| `GlobalB.lzc` | the randomized career data, written uncompressed (the game reads either form) |
| `GlobalB.lzc.orig` | the file you had before the first apply (the game's own or your texture pack's), copied once and never overwritten |
| `GlobalB.lzc.offline-spoiler.txt` | the spoiler log, below |
| `GlobalB.lzc.offline.json` | which seed was applied, so a later run can tell its own file from another mod's |

The spoiler log:

- the seed and the options;
- per stage: its races, the race that ends it, the win thresholds;
- per car: the race that unlocks it (US release / other regions); the cars in the lot from the start;
- the performance part levels, outrun performance categories and cosmetics (by kind) whose unlock differs from the
  stock game: "unlocks at stage S after N wins (was ...)" or "when shop X opens".

Applying again:

- **Another seed**: starts from the `.orig` copy.
- **The same seed and options**: writes nothing.
- **Interrupted**: the file is replaced in one step; you have the old file or the new one.
- **Restore**: puts the `.orig` bytes back exactly (with a texture pack, the pack's file).

**A texture pack installed or updated after randomizing** overwrites the randomized file. The next apply refuses: the
file is not one it wrote.

- Keep the new file: delete `GlobalB.lzc.orig` and apply again; the new file becomes the original.
- Go back to the old `.orig`: run restore.
- Install the pack before randomizing and this does not come up.

## Playing a seed

- **Start a new career profile for each seed.** A career saved under another seed, or under the original, will not
  match the new tables.
- **Restart the game after applying or restoring**: the career data is read when the game starts.
- If the Archipelago mod (`scripts\nfsu2_ap.asi`) is installed, its login window appears when the game starts. Choose
  **Play unmodified** for offline play, or remove the mod. The randomizer warns when it finds it.
- **Shared map pins.** Some pins hold more than one race of a stage. The game starts the first in its career table; win
  it and the next appears on the same pin. A race that ends a stage or a league is always last on its pin.
- Texture packs that replace `GlobalB.lzc` combine with it. Mods that change the career (races, shops, unlocks) do
  not: the randomizer plans from the stock career tables and refuses a bundle whose tables differ.

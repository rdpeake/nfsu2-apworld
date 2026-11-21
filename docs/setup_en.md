# Need for Speed Underground 2 Setup Guide

## Required Software

- Need for Speed Underground 2 for Windows, with the **retail 2005-03-09 `SPEED2.EXE`**:
  - size 4,800,512 bytes
  - SHA-256 `f9dd86c054878ce6276beb07c1fd61874f7a1e4bf1f241b084c65b73e24168a7`

  The same exe made Large Address Aware (the "4GB patch") is accepted too; it changes only two header fields. Any
  other build is refused, including other releases, no-CD executables and executables edited by another mod. To
  check yours, run this in PowerShell from the game folder (a 4GB-patched exe shows another hash, and is still
  accepted):

  ```
  Get-FileHash SPEED2.EXE -Algorithm SHA256
  ```
- [Archipelago](https://github.com/ArchipelagoMW/Archipelago/releases/latest) 0.6.7 or later (tested: 0.6.7, 0.6.8).
- The `nfsu2.apworld` file for this world.
The setup step downloads the game-side mod, `nfsu2_ap.asi`, from the
[nfsu2-apclient releases](https://github.com/rdpeake/nfsu2-apclient/releases) and checks it against the version this
world was built for. It also downloads [ThirteenAG's Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader)
(`dinput8.dll`) if your game folder does not already have one. Both need an internet connection the first time.

Windows, or Wine: a full run under Wine reached the goal. Proton is untested.

## Installation

1. Install Archipelago, then double-click `nfsu2.apworld` (or copy it into Archipelago's `custom_worlds` folder).

The mod is installed the first time you apply a patch (see below).

Other ASI mods (WidescreenFix, ExOpts and so on) can stay installed. An ASI loader you already have is never replaced.

## Generating a Game

1. Create your options file (YAML): in the Archipelago Launcher, run *Generate Template Options*. It writes
   `Need for Speed Underground 2.yaml` to Archipelago's `Players/Templates` folder; edit a copy of it.
2. Generate the multiworld as usual. Your output includes an `.apnfsu2` patch file for your slot.

## Applying the Patch and Starting the Game

1. Open the Archipelago Launcher, click **Open Patch** and choose your `.apnfsu2` file.
2. The first time, you are asked for your game folder (the one holding `SPEED2.EXE`). The answer is saved in
   Archipelago's `host.yaml` as `nfsu2_options: game_folder:`; edit it there if you move the game.
3. The setup checks your `SPEED2.EXE`, installs the ASI loader if needed, builds this seed's copy of the career data
   next to the game's own (`GLOBAL\GLOBALB_AP_*`), writes your server and slot into
   `scripts\nfsu2_ap.ini`, and then **starts the game**. No window appears unless something is wrong.

Do this every time you want to play the seed; it is quick when nothing has changed. The setup never modifies a file the
game shipped with, and applying a patch never deletes anything: each seed's copy stays beside the others.

## Cleaning Up Old Seeds

Each seed's copy of the career data is 8 to 25 MB. To reclaim the space, run **NFSU2 Clean Up Old Seeds** from the
Archipelago Launcher. It lists the seeds with files in `GLOBAL`, keeps every seed that has a save folder (a folder
named after your slot and the seed, under the game's `SAVE` folder or `%LOCALAPPDATA%`), and asks before deleting the
rest. Applying a removed seed's patch again rebuilds its copy.

## Connecting

Before the game window opens, a small **login window** appears, filled in from `scripts\nfsu2_ap.ini`:

- **Host**: the server address and port, for example `archipelago.gg:38281`. It is filled in for you when the patch
  knows the room's address; otherwise type it.
- **Slot**: your slot name.
- **Password**: the room password, if any.

The seed, its copy of the career data and its save folder come from the room once connected.

Press **Connect**. The window waits until you connect, so you can correct the details and press Connect again.
*Play unmodified* starts the game **without** the randomizer; *Quit* closes the game.

Each seed gets its own save folder, so **start a new career profile** for a new seed. A career started under one seed
cannot be loaded under another.

## Hidden Shops and DVD Shoots

These are the retail game's rules; the seed's logic follows them.

- **Hidden shops**: a hidden shop is not on the map until you drive onto its marker, at or after the stage it opens
  in. The performance shops of Stages 2, 4 and 5 are hidden, and so are the visual shops.
- **Performance parts**: Tires, Brakes and Weight Reduction at every level, and Nitrous, Transmission and Turbo level 3,
  go on sale only once the hidden performance shop for their level is found: Stage 2 for level 1, Stage 4 for level
  2, Stage 5 for level 3. With *Performance Part Shuffle* on, these needs move to other parts; a hint for the check
  says `Find hidden Stage S perf shop`.
- **DVD shoots**: Stages 2 to 5 have 1, 2, 3 and 4 DVD shoots. A stage's finale opens, and the stage clears, only once
  all its DVD shoots are done. Each DVD is offered once your car's visual rating reaches its stars: the last one of
  Stages 2 to 5 needs 1, 3, 6 and 10 stars.
- **Visual rating**: the stars the shop screen shows for your car, from the visual parts fitted to it; at most 10.

## Troubleshooting

Messages from the setup step appear in a dialog. More detail is in the Launcher's log, `logs\Launcher_*.txt` in your
Archipelago folder. The mod writes its own log, `scripts\nfsu2_ap.log`, next to the `.asi`.

- **"NFSU2 install not found"**: the game folder was not chosen. Set `nfsu2_options: game_folder:` in `host.yaml` and
  apply the patch again.
- **"No SPEED2.EXE in ..."**: the game folder setting points at the wrong folder.
- **"... is not the build this mod was made for, so nothing was installed."**: your executable is not the supported
  build (see Required Software). Nothing was changed.
- **"The Archipelago mod is not installed."**: the mod could not be downloaded. Download `nfsu2_ap.asi` from the
  [nfsu2-apclient releases](https://github.com/rdpeake/nfsu2-apclient/releases), put it in `<game folder>\scripts\`
  and apply the patch again. The game is not started in this state, because it would run an ordinary career.
- **"Could not download ..."**: the ASI loader or the mod could not be downloaded. Check your connection and try again.
- **"... is missing ..., so it was generated by a world too old or too new for this installer."**: the patch and your
  installed `nfsu2.apworld` are different versions. Use the apworld the seed was generated with.
- **"NFSU2 setup failed"**: a bug in the world, not in your install. Please report it with the Launcher log.
- **The game starts but nothing is randomized**: you pressed *Play unmodified*. Check
  `scripts\nfsu2_ap.log`, then apply the patch again and press Connect.

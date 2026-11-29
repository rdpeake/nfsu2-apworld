# Need for Speed Underground 2 Setup Guide

## Required Software

- **Need for Speed Underground 2** for Windows, with the **retail 2005-03-09 `SPEED2.EXE`**:
  - size 4,800,512 bytes;
  - SHA-256 `f9dd86c054878ce6276beb07c1fd61874f7a1e4bf1f241b084c65b73e24168a7`;
  - the 4GB-patched (Large Address Aware) exe is accepted too. Any other build is refused.

  To check yours, run this in PowerShell in the game folder (a 4GB-patched exe shows another hash):

  ```
  Get-FileHash SPEED2.EXE -Algorithm SHA256
  ```
- **[Archipelago](https://github.com/ArchipelagoMW/Archipelago/releases/latest)** 0.6.7 or later (tested: 0.6.7,
  0.6.8).
- **`nfsu2.apworld`**, from the [nfsu2-apworld release page](https://github.com/rdpeake/nfsu2-apworld/releases/latest).
- **An internet connection** the first time you open a patch: the setup downloads the game-side mod, `nfsu2_ap.asi`
  ([nfsu2-apclient releases](https://github.com/rdpeake/nfsu2-apclient/releases)), and
  [ThirteenAG's Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) (`dinput8.dll`) if the game
  folder has no loader.

**Other mods**:

- **ASI mods** (WidescreenFix, ExtraOptions and so on) can stay installed. An ASI loader you already have is never
  replaced.
- **ExtraOptions**: keep `[Gameplay] UnlockAllThings = 0` and do not press its `[Hotkeys]` key (F5). It puts every
  part on sale in the career; the mod switches it off anyway.
- **Career mods**: refused (see Troubleshooting).

## 1. Download the apworld

1. Open the [nfsu2-apworld release page](https://github.com/rdpeake/nfsu2-apworld/releases/latest).
2. Under **Assets**, download `nfsu2.apworld`.

## 2. Install it

1. Install Archipelago.
2. Double-click `nfsu2.apworld`, or in the Archipelago Launcher click **Install APWorld** and choose it.
3. You should see "Installed APWorld from ...". Close and reopen the Launcher.

The game-side mod is installed later, when you open a patch (step 6).

## 3. Options and generating

1. In the Launcher, click **Generate Template Options**. It writes `Need for Speed Underground 2.yaml` to
   `Players\Templates` in your Archipelago folder (**Browse Files** in the Launcher opens that folder).
2. Copy the file to `Players\`, for example as `Players\YourName.yaml`.
3. Edit the copy: set `name:` to your slot name (16 characters at most), and the options. Each option's comment says
   what its values do; the [game page](<en_Need for Speed Underground 2.md>) explains the checks. Set
   `hidden_races: unhidden`: with the default `not_ap`, a seed can stall (see the README's known issues).
4. Put the other players' yaml files in `Players\` too.
5. In the Launcher, click **Generate**. A console window runs and ends with "Done. Enjoy. Total Time: ...".

## 4. Find your patch file

1. Open `output\` in your Archipelago folder. Generate wrote `AP_<seed>.zip` there.
2. Open the zip. Your patch is `AP_<seed>_P<n>_<slot name>.apnfsu2`.
3. Extract it, for example to your Downloads folder. Each player gets their own `.apnfsu2`.

## 5. Host the room

Choose one.

**On your own computer:**

1. In the Launcher, click **Host** and choose `output\AP_<seed>.zip`.
2. The server window says `Hosting game at <address>:38281`.
3. The address to type: `localhost:38281` on the same computer; `<address>:38281` on other computers.
4. Keep the window open while you play.

**On archipelago.gg:**

1. Open [archipelago.gg/uploads](https://archipelago.gg/uploads) and upload `output\AP_<seed>.zip`.
2. Click **Create New Room**.
3. The room page says `/connect archipelago.gg:<port>`. The address to type: `archipelago.gg:<port>`.
4. On the room page, **Download Patch File...** beside your slot. Use this `.apnfsu2` in step 6: it carries the
   room's address.

## 6. Open the patch

1. In the Launcher, click **Open Patch** and choose your `.apnfsu2`.
2. If the game is not in `C:\Program Files (x86)\EA GAMES\Need for Speed Underground 2`, a folder picker asks for it
   the first time: "Select Need for Speed Underground 2 install folder". Choose the folder holding `SPEED2.EXE`. It is
   saved in Archipelago's `host.yaml` as `nfsu2_options: game_folder:`; edit it there if you move the game.
3. The setup installs, in the game folder:
   - `dinput8.dll`, the ASI loader, with its licence in `NFSU2-AP-Licenses\`, if the folder has no loader;
   - `scripts\nfsu2_ap.asi`, the game-side mod. An `nfsu2_ap.asi` that is not the build this apworld pins is replaced;
   - `scripts\nfsu2_ap.ini`, with your slot, and the room's address when the patch carries it;
   - `GLOBAL\GLOBALB_AP_<8 hex>.LZC` / `.BUN` / `.APUNLOCK`, this seed's copy of the career data. The game's own files
     are never changed.
4. It then starts the game. No dialog appears unless something is wrong.

## 7. The login window

Before the game window opens, a small login window appears.

1. **Host**: shows `archipelago.gg:38281` unless the patch carried the room's address or you connected before.
   Replace it with your room's address from step 5.
2. **Slot**: your slot name, filled in from the patch.
3. **Password**: the room password, if any. It is never saved.
4. Press **Connect**. You should see `Connected to <host> as <slot>`, then the game starts.

- **Wrong details**: correct them and press Connect again; the window waits.
- **Play unmodified**: starts the game **without** the randomizer.
- **Quit**: closes the game.

Once the game runs, the window becomes a status panel, behind the game window:

- **To see it**: Alt+Tab to "NFS Underground 2 Archipelago".
- **Hide** or its close button: hides it until the game restarts. The game keeps running.

## 8. Start a new career

1. On the title screen choose **Career**, then **Start New Career**, and create a profile. Each seed needs its own
   profile; a career from another seed cannot be loaded.
2. The status panel shows "Races unlocked N/M    Checks sent 0/L    Items received K":
   - **N**: the races your starting items open, at least `starting_races` (default 5);
   - **K**: your starting items.
3. **Starting races**: the seed picks them from the races reachable in its earliest stages. Other locked races open as
   their items arrive.

- **Banners**: an item that arrives while the game is connected shows on the HUD banner in free roam. Starting items,
  and items that arrived while the game was not connected, show none; the panel counts them.
- **Saves**: in `SAVE\<slot>_<8 hex>\` in the game folder.
- **"Unable to contact satellite"** on the HUD is the game's GPS text, not the Archipelago connection.

## 9. Tracker (optional)

**PopTracker:**

1. Install [PopTracker](https://github.com/black-sliver/PopTracker/releases) 0.32 or newer.
2. Download the pack's zip from the [nfsu2-poptracker release page](https://github.com/rdpeake/nfsu2-poptracker/releases/latest).
3. Put the zip, not extracted, in PopTracker's `packs` folder.
4. Start PopTracker, load **Need for Speed: Underground 2 (Archipelago)**, variant **Map tracker (Archipelago)**.
5. Click **AP** in the toolbar and enter the room's address, your slot name and the password, if any.

The pack's [README](https://github.com/rdpeake/nfsu2-poptracker#readme) says what each tab shows.

**Universal Tracker**: install its apworld
([Universal Tracker releases](https://github.com/FarisTheAncient/Archipelago/releases)) beside `nfsu2.apworld`, run
**Universal Tracker** from the Launcher and connect. It needs the same `nfsu2.apworld` version as the room, and says so
when they differ.

Tracker authors: [slot data for trackers](tracker_en.md).

## 10. Coming back to the same seed

1. **Room**:
   - own computer: **Host** the same `AP_<seed>.zip`. Progress is kept in `AP_<seed>.apsave` beside it.
   - archipelago.gg: open the room page; the room starts again. The port can change: use the one the page shows.
2. **Game**: **Open Patch** with the same `.apnfsu2` (quick when nothing changed), or start `SPEED2.EXE` yourself.
3. **Login window**: it holds the host and slot that last connected. Check the port, enter the password, press
   **Connect**.
4. **Career**: load your profile for this seed. Do not start a new one.
5. **Tracker**: connect it again.

## Cleaning up old seeds

Each seed's copy of the career data is about 16 MB on a stock install. To reclaim the space:

1. In the Launcher, run **NFSU2 Clean Up Old Seeds**.
2. It lists the seeds with files in `GLOBAL`, keeps every seed that has a save folder (under the game's `SAVE` folder
   or `%LOCALAPPDATA%`), and asks before deleting the rest.

Opening a removed seed's patch again rebuilds its copy.

## Troubleshooting

- **Setup messages**: in a dialog. Detail: the Launcher's log, `logs\Launcher_*.txt` in your Archipelago folder.
- **Mod log**: `scripts\nfsu2_ap.log` in the game folder.

Setup:

- **"NFSU2 install not found"**: the game folder was not chosen. Set `nfsu2_options: game_folder:` in `host.yaml` and
  open the patch again.
- **"No SPEED2.EXE in ..."**: the game folder setting points at the wrong folder.
- **"No GLOBAL folder in ..."** / **"Neither GLOBALB.LZC nor GLOBALB.BUN is in ..."**: the game folder is wrong or the
  install is incomplete.
- **"... is not the build this mod was made for, so nothing was installed."**: your `SPEED2.EXE` is not the supported
  build (see Required Software). Nothing was changed.
- **"Could not download ..."**: the ASI loader or the mod could not be downloaded. Check your connection and try again.
- **"... failed its integrity check, so nothing was installed."**: the downloaded `nfsu2_ap.asi` or loader is not the
  pinned build. Try again; if it persists, report it.
- **A refusal naming a table, section or record**: another mod changed the career data. Restore the game's own
  `GLOBAL\GlobalB.lzc` and `GLOBAL\GLOBALB.BUN`.
- **"... is missing ..., so it was generated by a world too old or too new for this installer."**: the patch and your
  installed `nfsu2.apworld` are different versions. Use the apworld the seed was generated with.
- **"NFSU2 setup failed"**: a bug in the world, not in your install. Please report it with the Launcher log.

Game:

- **"Cannot find GLOBALB_AP_... , did you apply the patch?"** in the login window: this seed's copy is missing. Open
  the patch (step 6); the window goes on once the files are there.
- **The game starts but nothing is randomized**: you pressed *Play unmodified*. Check `scripts\nfsu2_ap.log`, then
  start the game again and press Connect.

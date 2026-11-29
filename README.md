# nfsu2-apworld

An **Archipelago** world for *Need for Speed: Underground 2*. MIT licensed,
matching Archipelago's core.

Races move between career stages and are unlocked by items. Each race won and
each win count is a check; options set sponsor, hidden-race and
performance-part checks, rebuild the URL leagues, and shuffle cars and part
unlocks. An offline randomiser plays the same careers without a multiworld.

- **Download**: [release page](https://github.com/rdpeake/nfsu2-apworld/releases/latest)
- [Setup guide](docs/setup_en.md): from download to a connected game
- [Game page](<docs/en_Need for Speed Underground 2.md>): what is randomised, the goal, the checks
- [Offline randomiser](docs/offline_en.md)
- **Tracker**: the [PopTracker pack](https://github.com/rdpeake/nfsu2-poptracker/releases/latest);
  [slot data](docs/tracker_en.md) for tracker authors
- [Contributing](CONTRIBUTING.md)

The game side is a separate mod, [nfsu2-apclient](https://github.com/rdpeake/nfsu2-apclient),
built on the reverse engineering in [nfsu2-reference](https://github.com/rdpeake/nfsu2-reference).
Opening a `.apnfsu2` (*Open Patch* in the Archipelago Launcher) builds the
seed's copy of the career bundle from your own game files and starts the game.
The patch holds instructions, never game bytes.

## Known issues

- **Hidden races can stall a seed**: with `hidden_races` set to `not_ap` (the
  default) or `vanilla`, logic may expect a stage's hidden races toward its Race
  Win checks. Use `hidden_races: unhidden`. Stuck? Find and win that stage's
  hidden races (no map pin, no item needed).
- **NFSU2Unlimiter car lot** (Unlimiter's own bug, also in vanilla careers):
  cars unlocked after your first car lot visit are for sale only after a game
  restart.
- **Part purchase save-scum**: the check sends at once; quit without saving
  and the cash returns. Fix options (open an issue with your preference):
  - hold the check until the next save;
  - force a save after a purchase;
  - charge on load for a part the save has not paid for.

## Acknowledgements

- [Archipelago](https://archipelago.gg) (<https://github.com/ArchipelagoMW/Archipelago>, MIT).
- **ThirteenAG**'s [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader)
  (MIT). Not bundled: an install with no loader gets a pinned release from
  ThirteenAG's GitHub, with its licence written to `NFSU2-AP-Licenses\`.
- [nfsu2-apclient](https://github.com/rdpeake/nfsu2-apclient), whose
  `THIRD_PARTY_LICENSES` covers the libraries linked into it, and
  [nfsu2-reference](https://github.com/rdpeake/nfsu2-reference), whose README
  credits the projects it cross-checked.
- `data/` is derived from the game's shipped career tables.

Need for Speed and Need for Speed: Underground 2 are trademarks of Electronic
Arts Inc. This is an unofficial, non-commercial fan project, not affiliated
with or endorsed by EA, and contains no EA code or assets; you need your own
copy of the game.

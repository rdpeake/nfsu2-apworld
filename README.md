# nfsu2-apworld

An **Archipelago** world for *Need for Speed: Underground 2*. MIT licensed,
matching Archipelago's core.

Races move between career stages and are unlocked by items, and each race won
is a check; options add sponsor, win-count, hidden-race and performance-part
checks, rebuild the URL leagues, and shuffle cars and part unlocks. An offline
randomiser plays the same careers without a multiworld.

- [Game page](<docs/en_Need for Speed Underground 2.md>): what is randomised, the goal, the checks
- [Setup guide](docs/setup_en.md): installing, applying a patch, connecting
- [Offline randomiser](docs/offline_en.md)
- [Tracker data](docs/tracker_en.md): the slot data a tracker reads
- [Contributing](CONTRIBUTING.md)

The game side is a separate mod, [nfsu2-apclient](https://github.com/rdpeake/nfsu2-apclient),
built on the reverse engineering in [nfsu2-reference](https://github.com/rdpeake/nfsu2-reference).
Applying a `.apnfsu2` (*Open Patch* in the Archipelago Launcher) builds the
seed's copy of the career bundle from your own game files and starts the game;
the patch holds instructions, never game bytes.

## Known issues

- **Buying a performance part can be save-scummed.** The purchase sends its
  check straight away, but the money only leaves the career in memory: quit
  without saving and the next load has the cash back. The item still goes
  where the seed put it. Feedback on which fix you would want is welcome:
  hold the check until the next save, force a save after a purchase, or
  charge on load for a part the save has not paid for.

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

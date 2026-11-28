# `data/`: from the retail game files

**Generated from the retail game files. Do not hand-edit.**

- **Source**: `GLOBAL/GLOBALB.BUN` and the track bundles of the retail game.
- **Fields**: only those the world reads.
- **Wrong value**: open an issue.

`visual_rating_bands.json` is read out of `SPEED2.EXE` instead: the table the game
turns fitted visual points into its star rating with.

`mod_manifest.json` is the one exception: it is hand-maintained, holds no game
data, and names where the game-side mod is published for `installer.py`.

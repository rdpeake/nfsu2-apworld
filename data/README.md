# `data/` — extracted from the shipped game files

**Generated. Do not hand-edit.** Every file here is read straight out of
`GLOBAL/GLOBALB.BUN` and the track bundles of the retail game by the maintainer's
extraction tools, so it is what the game actually ships rather than what anyone
remembers it shipping. Only the fields the world reads are published.

A hand edit is overwritten by the next regeneration; report a wrong value as
an issue instead.

If a number here looks wrong, it is worth checking - but check it against the
bundle, not against a wiki.

`visual_rating_bands.json` is read out of `SPEED2.EXE` instead: the table the game
turns fitted visual points into its star rating with.

`mod_manifest.json` is the one exception: it is hand-maintained, holds no game
data, and names where the game-side mod is published for `installer.py`.

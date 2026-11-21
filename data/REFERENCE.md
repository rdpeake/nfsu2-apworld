# Field reference

Where the patch writes, in GLOBALB. Little-endian. Constants: `bundle.py`.

| Section | Rows x stride | Field | Meaning |
|---|---|---|---|
| 0x34A11 career races | 224 x 0x88 | +0x00 u16 | name, offset into the career-name pool (0x34A1D) |
| | | +0x08 u32 | race hash |
| | | +0x0C u8 | unlock condition kind (below) |
| | | +0x0D u8 | 1 = offered only while an SUV is driven; its win counts nowhere |
| | | +0x0F u8 | race type: 0 circuit, 1 sprint, 2 street X, 4 drag, 5 drift |
| | | +0x10 u32 | unlock condition value (below) |
| | | +0x18 | four legs (routes), 4 bytes each: u16 track, u8 direction, u8 laps (+0x1B / +0x1F / +0x23 / +0x27) |
| | | +0x30 s32 | prize; -1 = none |
| | | +0x34 u8 | reward type: 0 DDay intro, 1 sponsor, 2 URL, 3 regular |
| | | +0x37 s8 | stage (tier); the client parks a gated race at 6 |
| | | +0x40 | five opponent slots, 0x0C each; slot +0x02 performance selector: 1 mirrors the player's car, 3 follows the stage's ramp |
| | | +0x7C u8 | opponent slots in use |
| | | +0x7E u8 | legs raced, from the first |
| | | +0x7F u8 | 1 = hidden: no map pin |
| 0x34A18 stage settings | 6 x 0x50 | +0x28 u32 | goal race hash |
| 0x34A19 sponsors | x 0x10 | +0x02 u16 | bank per sponsor race |
| 0x34A1B outrun offers | 28 x 0x18 | +0x14 u8 | reward kind: 1 visual part, 2 performance categories, 4 showcase |
| | | +0x15..+0x17 u8 | upgrade ids (with kind 2, performance categories); 0xFF empty |
| 0x34A1C part unlocks | 86 x 0x28 | +0x00 u32 | upgrade id |
| | | +0x08 / +0x14 / +0x20 u32 | level 1-3 tag `(level << 8) \| type` (type: 1 shop, 2/3/4 regular/URL/sponsor wins, other: always) |
| | | +0x0C / +0x18 / +0x24 u32 | level 1-3 value: shop hash, or `(stage << 16) \| wins` |
| 0x34A1F car unlocks | 24 x 0x0C | +0x00 u32 | car name hash |
| | | +0x04 / +0x08 u32 | race whose win unlocks it, US / other regions; 0 = in the lot from the start |

Unlock condition, career race +0x0C / +0x10. A URL-class race (reward 2) is
offered only with kind 3 or 4.

| Kind | Value |
|---|---|
| 0 | hash of the race it waits for (S5_CIRCUIT_36 waits for stage 5's final) |
| 1 | none |
| 3 | `(regular_wins << 16) \| own stage` |
| 4 | `(url_wins << 24) \| (sponsor_wins << 16) \| (regular_wins << 8) \| own stage` |

Win counters, per stage: a regular race (reward 3, not SUV-only) counts in
regular_wins (35 slots), a sponsor race in sponsor_wins (4), a URL race in
url_wins (10).

Offer groups (32 candidates each, a 33rd crashes the game): 0-4 plain circuit,
drag, drift, sprint, street X (reward 3, not SUV-only); 5 SUV-only; 6-10 the
sponsor ones (reward 1).

Star rating, read from `SPEED2.EXE` (`visual_rating_bands.json`): 11 corners at 0x007FA238, stride 8,
`{s32 stars, s32 points}`. The rating of the fitted visual points P is the first band with
`points[i-1] <= P <= points[i]`, linear between its corners; `points[10]` or more gives `stars[10]`.

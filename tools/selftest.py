#!/usr/bin/env python3
"""Check `bundle.py` against a bundle this file builds from nothing.

It uses no game data. The applier writes into the player's own copyrighted
asset bundle, so testing it must not need a copy of that bundle. Everything here is synthesised:
a container with the three career sections in it, records with names and tiers
this file chose, and a seed-shaped payload over the top.

    python3 tools/selftest.py        # exits 0 when every case holds

It proves the walk, the arithmetic and the refusals, not that the sections it
builds are shaped like the ones EA shipped; `tools/compat_check.py` applies a
seed to a real bundle.
"""

from __future__ import annotations

import copy
import importlib
import random
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bundle import (CAR_UNLOCK_SECTION, OFFER_SECTION, OFFER_STRIDE,
                    PART_UNLOCK_SECTION,
                    PART_UNLOCK_STRIDE, CAREER_SECTION, CAREER_STRIDE, NESTED, OFF_RACE_HASH,
                    OFF_RACE_NAME, OFF_RACE_STAGE, OFF_STAGE_GOAL, POOL_SECTION,
                    STAGE_SECTION, STAGE_STRIDE, CareerBundle, PatchRefused,
                    apply_patch, coverage, label_text,
                    location_labels_bytes, unlock_file_bytes,
                    race_names_bytes, NO_LOCATION, ungated_names_bytes,
                    SPONSOR_SECTION, SPONSOR_STRIDE, OFF_RACE_PAYOUT,
                    unlock_table_bytes, walk, codec, expand,
                    jdlz_decompress)
import plan_selftest  # noqa: E402
plan_selftest.load_package()
from nfsu2 import installer  # noqa: E402
from plan_selftest import section  # noqa: E402

RACES = [(f"S{1 + i // 4}_CIRCUIT_{i}", 1 + i // 4) for i in range(24)]
STAGES = 6


def synthetic() -> bytes:
    """A bundle shaped like the one the game ships, built out of nothing.

    It carries the awkward parts on purpose: a nested container, a zero-magic
    padding header (which a walk must step over rather than stop at), and a
    decoy career section smaller than the real one (which `_largest` must not
    pick).
    """
    pool = b"\0"
    offsets = []
    for name, _ in RACES:
        offsets.append(len(pool))
        pool += name.encode("ascii") + b"\0"

    records = bytearray()
    for index, ((_, stage), offset) in enumerate(zip(RACES, offsets)):
        record = bytearray(CAREER_STRIDE)
        struct.pack_into("<H", record, OFF_RACE_NAME, offset)
        struct.pack_into("<I", record, OFF_RACE_HASH, 0xAA000000 + index)
        struct.pack_into("<b", record, OFF_RACE_STAGE, stage)
        # prizes: record 0 pays nothing (-1), the rest 100 * index
        struct.pack_into("<i", record, OFF_RACE_PAYOUT, -1 if index == 0 else 100 * index)
        records += record

    stages = bytearray()
    for row in range(STAGES):
        entry = bytearray(STAGE_STRIDE)
        entry[0] = row
        struct.pack_into("<I", entry, OFF_STAGE_GOAL, 0)
        stages += entry

    inner = (section(CAREER_SECTION, bytes(records))
             + section(0x00000000, b"\0" * 24)          # padding, not a terminator
             + section(POOL_SECTION, pool))
    return (section(0x00039000, b"unrelated section")
            + section(CAREER_SECTION, bytes(records[:CAREER_STRIDE]))  # a decoy
            + section(NESTED | 0x1234, inner)
            + section(STAGE_SECTION, bytes(stages))
            # the shipped file carries the part-unlock table twice, identical,
            # and a second car-unlock table that is empty - both shapes here
            + section(PART_UNLOCK_SECTION, parts_table())
            + section(CAR_UNLOCK_SECTION, cars_table())
            + section(SPONSOR_SECTION, sponsors_table())
            + section(NESTED | 0x1235, section(PART_UNLOCK_SECTION, parts_table())
                      + section(CAR_UNLOCK_SECTION, b""))
            + section(OFFER_SECTION, offers_table()))


def offers_table() -> bytes:
    """Three showcase offers: two performance rewards (kind 2) with ids
    (1, 5, 7) and (2, 9, 0xFF), and a visual one (kind 1) with id 11."""
    out = bytearray()
    for kind, ids in ((2, (1, 5, 7)), (1, (11, 0xFF, 0xFF)), (2, (2, 9, 0xFF))):
        row = bytearray(OFFER_STRIDE)
        row[0x14] = kind
        row[0x15:0x18] = bytes(ids)
        out += row
    return bytes(out)


def parts_table() -> bytes:
    """Two rows: id 1 with a regular_wins condition (stage 3, 13 wins) at level 2,
    and id 2 whose levels are all 'always'."""
    out = bytearray()
    for ident, level2 in ((1, (0x0202, 0x0003000D)), (2, (0x0206, 0))):
        row = bytearray(PART_UNLOCK_STRIDE)
        struct.pack_into("<I", row, 0, ident)
        for level in (1, 2, 3):
            tag, value = level2 if level == 2 else ((level << 8) | 6, 0)
            struct.pack_into("<hhII", row, 4 + (level - 1) * 12, -1, -1, tag, value)
        out += row
    return bytes(out)


def sponsors_table() -> bytes:
    """Two sponsors whose per-race bank (+0x02) is 900 and 40000."""
    out = bytearray()
    for bank in (900, 40000):
        row = bytearray(SPONSOR_STRIDE)
        struct.pack_into("<H", row, 2, bank)
        out += row
    return bytes(out)


def cars_table() -> bytes:
    """Three rows (car, raceIfUS, raceIfNotUS); race 0xAA000005 is named 3x."""
    return b"".join(struct.pack("<3I", *row) for row in (
        (0x111, 0xAA000005, 0xAA000005), (0x222, 0xAA000006, 0xAA000005),
        (0x333, 0, 0xAA000007)))


def payload(bundle: CareerBundle) -> dict:
    """A seed that parks every race and fixes a goal race per stage."""
    return {
        "patch_version": 1,
        "game": "Need for Speed Underground 2",
        "career": {
            "section": f"0x{CAREER_SECTION:X}", "stride": CAREER_STRIDE,
            "writes": [{"record": i, "offset": OFF_RACE_STAGE, "value": 6,
                        "name": bundle.race_name(i)}
                       for i in range(bundle.race_count)],
        },
        "stage_settings": {
            "section": f"0x{STAGE_SECTION:X}", "stride": STAGE_STRIDE,
            "writes": [{"row": r, "offset": OFF_STAGE_GOAL,
                        "value": 0xAA000000 + r, "stage": r,
                        "goal_race": RACES[r][0]}
                       for r in range(STAGES)],
        },
    }


def jdlz(plain: bytes) -> bytes:
    """A JDLZ stream for `plain`, encoded from the format's description.

    Greedy and slow, which is fine for a few kilobytes: its job is to emit all
    three token kinds (literal, near back-reference, far back-reference,
    overlapping ones included) so the decoder is tested against the format
    rather than against itself.
    """
    tokens = []   # (is_match, near, payload bytes)
    i = 0
    while i < len(plain):
        best = None
        for dist in range(1, min(i, 0x7FF + 0x11) + 1):
            near = dist <= 16
            limit = 0xFFF + 3 if near else 0x1F + 3
            n = 0
            while n < limit and i + n < len(plain) and plain[i + n - dist] == plain[i + n]:
                n += 1
            if n >= 3 and (best is None or n > best[0]):
                best = (n, dist, near)
        if best:
            n, dist, near = best
            if near:
                pay = bytes([(((n - 3) >> 4) & 0xF0) | (dist - 1), (n - 3) & 0xFF])
            else:
                d = dist - 0x11
                pay = bytes([((d >> 3) & 0xE0) | (n - 3), d & 0xFF])
            tokens.append((True, near, pay))
            i += n
        else:
            tokens.append((False, False, plain[i:i + 1]))
            i += 1

    def bits(seq: list[bool], at: int) -> int:
        return sum(1 << k for k, b in enumerate(seq[at:at + 8]) if b)

    a_bits = [t[0] for t in tokens]
    b_bits = [t[1] for t in tokens if t[0]]
    body = bytearray([bits(a_bits, 0), bits(b_bits, 0)])
    na = nb = 0          # tokens / matches consumed
    for is_match, _, pay in tokens:
        body += pay
        na += 1
        nb += is_match
        if na % 8 == 0:
            body.append(bits(a_bits, na))
        if is_match and nb % 8 == 0:
            body.append(bits(b_bits, nb))
    csize = 0x10 + len(body)
    return (b"JDLZ" + bytes([2, 0x10, 0, 0])
            + struct.pack("<II", len(plain), csize) + bytes(body))


class Checks(plan_selftest.Checks):
    def refuses(self, what: str, expect: str, source: bytes, spec: dict) -> None:
        """A refusal must happen AND say why in terms the player can act on."""
        try:
            apply_patch(source, spec, name="synthetic")
        except PatchRefused as error:
            self.ok(expect.lower() in str(error).lower(),
                    f"{what}\n         -> {str(error).splitlines()[0][:96]}")
        else:
            self.ok(False, f"{what}  (NOT REFUSED)")


def one_lap(checks: Checks) -> None:
    """The lap options on a bundle built from the world's data tables: `one`
    sets exactly the lap byte of each affected leg to 1, `vanilla` writes
    nothing."""
    print("\none lap")
    career = importlib.import_module("nfsu2.career")
    data = importlib.import_module("nfsu2.gamedata").game_data()
    b = importlib.import_module("nfsu2.bundle")
    source = plan_selftest.bundle_from_tables(data, b)

    def patched(**values) -> tuple[bytes, list[dict]]:
        plan = career.build_plan(career.CareerOptions(**values), random.Random(1))
        edits = career.bundle_edits(plan)
        out, _ = b.apply_patch(source, {"patch_version": 1, **edits}, name="from-tables")
        return out, edits["career"]["writes"]

    plain, plain_writes = patched()
    checks.ok(not any(w["offset"] in b.OFF_RACE_LAPS for w in plain_writes),
              "vanilla writes no lap byte")
    tables = b.CareerBundle(source, name="from-tables")
    url = [r for r in data.races.all if r.reward == b.REWARD_URL]
    circuits = [r for r in data.races.all if r.reward != b.REWARD_URL and r.type_name == "CIRCUIT"]
    for values, races in ((dict(url_race_laps="one"), url),
                          (dict(circuit_race_laps="one"), circuits),
                          (dict(url_race_laps="one", circuit_race_laps="one"), url + circuits)):
        out, _ = patched(**values)
        legs = {tables._record(r.index) + b.OFF_RACE_LAPS[leg]
                for r in races for leg, laps in enumerate(r.laps) if laps != 1}
        changed = {o for o in range(len(source)) if plain[o] != out[o]}
        checks.ok(changed == legs and all(out[o] == 1 for o in legs),
                  f"{values}: {len(legs)} legs of {len(races)} races set to one lap, "
                  f"{len(changed - legs)} other byte(s) changed")
        by_legs = {len(r.laps): r for r in races}
        checks.ok(all(out[tables._record(r.index) + b.OFF_RACE_LAPS[leg]] == 1
                      for r in by_legs.values() for leg in range(len(r.laps))),
                  f"{values}: every leg is one lap in "
                  + ", ".join(f"{r.name} ({legs} legs)" for legs, r in sorted(by_legs.items())))


def main() -> int:
    checks = Checks()
    raw = synthetic()
    sections = list(walk(raw))

    print("the walk")
    checks.ok(abs(coverage(raw, sections) - 1.0) < 1e-9,
              f"accounts for every byte ({coverage(raw, sections):.4%})")
    checks.ok(any(s.depth == 1 for s in sections), "descends into a nested container")
    checks.ok(any(s.magic == 0 for s in sections),
              "steps over a zero magic instead of stopping at it")

    print("\nreading")
    bundle = CareerBundle(raw, name="synthetic")
    checks.ok(bundle.race_count == len(RACES), f"{bundle.race_count} races")
    checks.ok(bundle.stage_count == STAGES, f"{bundle.stage_count} stages")
    checks.ok([bundle.race_name(i) for i in range(bundle.race_count)]
              == [n for n, _ in RACES], "every name, out of the string pool")
    checks.ok([bundle.race_stage(i) for i in range(bundle.race_count)]
              == [s for _, s in RACES], "every shipped tier")
    checks.ok(bundle.race_count == len(RACES),
              "the decoy career section is ignored for the larger one")

    print("\napplying a seed")
    spec = payload(bundle)
    out, report = apply_patch(raw, spec, name="synthetic")
    after = CareerBundle(out, name="patched")
    checks.ok(len(out) == len(raw), "the file does not change length")
    checks.ok(all(after.race_stage(i) == 6 for i in range(after.race_count)),
              "every race is parked at PARK_STAGE")
    checks.ok([after.stage_goal(r) for r in range(STAGES)]
              == [0xAA000000 + r for r in range(STAGES)],
              "every stage gets the goal race the patch names")
    checks.ok([after.race_name(i) for i in range(after.race_count)]
              == [n for n, _ in RACES], "no name moved")
    # The property that makes this safe to run on a file we did not write.
    expected = {bundle._record(i) + OFF_RACE_STAGE for i in range(bundle.race_count)}
    expected |= {bundle._stages + r * STAGE_STRIDE + OFF_STAGE_GOAL + k
                 for r in range(STAGES) for k in range(4)}
    stray = [o for o in range(len(raw)) if raw[o] != out[o] and o not in expected]
    checks.ok(not stray, f"nothing outside those two fields is touched "
                         f"({len(stray)} stray byte(s), 0 expected)")
    checks.ok(report and "unchanged in length" in report[0], "and it says so")

    print("\napplying it twice is applying it once")
    twice, _ = apply_patch(out, spec, name="synthetic")
    checks.ok(twice == out, "the second pass changes nothing")

    one_lap(checks)

    print("\na JDLZ-compressed source")
    small = b"abcabcabcabcabc-" + bytes(range(64)) * 3 + b"z" * 300
    packed = jdlz(small)
    checks.ok(codec(packed) == "JDLZ" and codec(raw) is None,
              "the codec is told by the leading bytes")
    checks.ok(jdlz_decompress(packed) == small,
              "a stream with literals, near, far and overlapping copies "
              "round-trips")
    whole = jdlz(raw)
    checks.ok(expand(whole) == raw and len(whole) < len(raw),
              f"the synthetic bundle round-trips ({len(raw):,} -> "
              f"{len(whole):,} bytes)")
    from_packed, _ = apply_patch(whole, spec, name="synthetic")
    checks.ok(from_packed == out,
              "a compressed source yields the same, uncompressed, copy")
    checks.refuses("a truncated JDLZ stream", "does not expand",
                   whole[:len(whole) // 2], spec)
    checks.refuses("a codec this installer cannot expand", "huff",
                   b"HUFF\x01\x10\x00\x00" + whole[8:], spec)

    print("\nrefusals - each must name what is wrong, not just fail")
    bad = copy.deepcopy(spec)
    bad["career"]["writes"][2]["name"] = "NOT_A_RACE"
    checks.refuses("a record naming a different race", "is not the data", raw, bad)
    bad = copy.deepcopy(spec)
    bad["career"]["writes"][2]["record"] = 9999
    checks.refuses("a record past the end of the table", "holds", raw, bad)
    bad = copy.deepcopy(spec)
    bad["career"]["writes"][2]["offset"] = 0x7E
    checks.refuses("a write to a career field it does not understand",
                   "does not understand", raw, bad)
    bad = copy.deepcopy(spec)
    bad["career"]["writes"][2]["value"] = 42
    checks.refuses("a tier outside the game's range", "only accepts", raw, bad)
    # The race-class fields, and the one refusal about the game rather than
    # the patch format: a URL race (reward type 2) without condition kind 3 or
    # 4 is never offered - IsRaceUnlockConditionMet returns false for every
    # other kind and PickCandidate excludes reward type 2. That is a permanent
    # soft-lock, so the installer refuses the patch.
    bad = copy.deepcopy(spec)
    bad["career"]["writes"].append(
        {"record": 2, "offset": 0x34, "value": 2, "name": "S1_CIRCUIT_2"})
    checks.refuses("a URL promotion with no unlock condition",
                   "never offer it", raw, bad)
    bad = copy.deepcopy(spec)
    bad["career"]["writes"].append(
        {"record": 2, "offset": 0x0C, "value": 9, "name": "S1_CIRCUIT_2"})
    checks.refuses("an unlock condition kind the engine has no branch for",
                   "only accepts", raw, bad)
    bad = copy.deepcopy(spec)
    bad["career"]["writes"].append(
        {"record": 2, "offset": 0x0D, "value": 7, "name": "S1_CIRCUIT_2"})
    checks.refuses("a nonsense SUV flag", "only accepts", raw, bad)
    bad = copy.deepcopy(spec)
    bad["career"]["stride"] = CAREER_STRIDE + 8
    checks.refuses("a layout this installer does not read", "does not match", raw, bad)
    bad = copy.deepcopy(spec)
    bad["stage_settings"]["writes"][0]["row"] = 99
    checks.refuses("a stage row past the end", "holds", raw, bad)
    checks.refuses("a truncated bundle", "truncated", raw[:len(raw) // 3], spec)
    checks.refuses("a file that is not a bundle", "not one of", b"\xff" * 64, spec)
    checks.refuses("a bundle with no career table", "no career race table",
                   section(0x00039000, b"x" * 4096), spec)

    # The shop labels. The game's text path eats '$' (an icon token that
    # swallows the rest of the line), '%' (the dialog text is a printf format
    # twice) and '^' (a line break) - none may survive.
    drawn = label_text("Cafe\u0301 $100 50% ^Bob's\tHook\u2603shot", 60)
    checks.ok(drawn == "Cafe S100 50pct Bob's Hook?shot",
              f"a label is folded to what the font draws: {drawn!r}")
    checks.ok(len(label_text("x" * 200, 60)) == 60
              and label_text("x" * 200, 60).endswith("..."),
              "a long label is cut to the limit with an ellipsis")
    rows = [(1, 5), (4, 9)]
    blob = unlock_file_bytes(rows, [(5009, "Nitro", "Bob"), (5001, "Cash", "")])
    table = unlock_table_bytes(rows)
    checks.ok(blob.startswith(table) and blob[len(table):len(table) + 4] == b"APNM",
              "the labels follow the rows, and the table span is unchanged")
    checks.ok(blob[len(table):] == location_labels_bytes(
                  [(5001, "Cash", ""), (5009, "Nitro", "Bob")])
              and blob[len(table) + 6:len(table) + 8] == (5001).to_bytes(2, "little"),
              "labels are written ascending by location offset")
    checks.ok(unlock_file_bytes(rows, []) == table,
              "no labels: the file ends after the rows")

    # The race names: after the rows, before the labels, one entry per row
    # in row order; a sponsor race carries NO_LOCATION.
    races = [(1, 23102, "Stage 3 Circuit 2"),
             (4, NO_LOCATION, "Sponsor Race 1 (Stage 3)")]
    blob = unlock_file_bytes(rows, [(5001, "Cash", "")], races)
    names = race_names_bytes(races, rows)
    checks.ok(blob == table + names + b"APRH\x00\x00"
              + location_labels_bytes([(5001, "Cash", "")]),
              "APRN, then an empty APRH, sit between the rows and the labels")
    ungated = [(2, 22901, "Stage 2 Hidden 1"), (7, 22902, "Stage 2 Hidden 2")]
    blob = unlock_file_bytes(rows, [], races, ungated)
    aprh = ungated_names_bytes(ungated, rows)
    checks.ok(blob == table + names + aprh and aprh[:6] == b"APRH\x02\x00"
              and aprh[6:11] == bytes([2, 0, 0x75, 0x59, 16]),
              f"an APRH entry is u16 record, u16 offset, u8 n, name: {aprh[:27]!r}")
    for why, bad_u in (("an ungated race that is also a row", [(4, 22901, "x")]),
                       ("ungated races out of record order", ungated[::-1]),
                       ("an ungated race with no location", [(2, NO_LOCATION, "x")])):
        try:
            ungated_names_bytes(bad_u, rows)
            checks.ok(False, f"{why} is refused")
        except ValueError:
            checks.ok(True, f"{why} is refused")
    checks.ok(names[:6] == b"APRN\x02\x00"
              and names[6:11] == bytes([1, 0, 0x3E, 0x5A, 17])
              and names[11:28] == b"Stage 3 Circuit 2",
              f"an APRN entry is u16 record, u16 offset, u8 n, name: {names[:28]!r}")
    try:
        race_names_bytes(races[:1], rows)
        checks.ok(False, "race names that miss a row are refused")
    except ValueError:
        checks.ok(True, "race names that miss a row are refused")
    written: list = []
    installer._write_unlock_table(Path("seed"), "GLOBALB_AP_0", {
        "version": 1, "rows": [list(row) for row in rows],
        "races": [[1, 23102, "Stage 3 Circuit 2"], [4, None, "Sponsor Race 1 (Stage 3)"]],
        "ungated": [list(row) for row in ungated]}, written)
    checks.ok(written[0][1] == unlock_file_bytes(rows, [], races, ungated),
              "the installer writes patch.json's null location as NO_LOCATION and its ungated races as APRH")

    print("\ncar unlocks and part unlocks")
    extra = {
        "career": {"section": f"0x{CAREER_SECTION:X}", "stride": CAREER_STRIDE,
                   "writes": []},
        "car_unlocks": {"section": f"0x{CAR_UNLOCK_SECTION:X}", "stride": 0x0C,
                        "race_offsets": [4, 8],
                        "retargets": [{"from": 0xAA000005, "to": 0xAA000009,
                                       "count": 3, "cars": ["A", "B"]}]},
        "part_unlocks": {"section": f"0x{PART_UNLOCK_SECTION:X}", "stride": 0x28,
                         "writes": [{"row": 0, "id": 1, "level": 2, "offset": 0x18,
                                     "was": 0x0003000D, "value": 0x00030009}]},
    }
    out2, _ = apply_patch(raw, extra, name="synthetic")
    cars_at = raw.index(cars_table())
    got = [struct.unpack_from("<3I", out2, cars_at + 12 * r) for r in range(3)]
    checks.ok(got == [(0x111, 0xAA000009, 0xAA000009), (0x222, 0xAA000006, 0xAA000009),
                      (0x333, 0, 0xAA000007)],
              "every cell naming the demoted race names the promoted one")
    first = raw.index(parts_table())
    second = raw.index(parts_table(), first + 1)
    checks.ok(all(struct.unpack_from("<I", out2, at + 0x18)[0] == 0x00030009
                  for at in (first, second)),
              "the threshold is retuned in BOTH copies of the part table, stage kept")
    changed = [o for o in range(len(raw)) if raw[o] != out2[o]]
    checks.ok(len(changed) <= 3 * 4 + 2 * 4, f"nothing else moves ({len(changed)} bytes)")
    bad = copy.deepcopy(extra)
    bad["car_unlocks"]["retargets"][0]["count"] = 2
    checks.refuses("a car retarget that finds a different number of cells",
                   "different car-unlock table", raw, bad)
    bad = copy.deepcopy(extra)
    bad["part_unlocks"]["writes"][0]["was"] = 0x0003000E
    checks.refuses("a part write whose old value does not match", "expected", raw, bad)
    bad = copy.deepcopy(extra)
    bad["part_unlocks"]["writes"][0]["value"] = 0x00040009
    checks.refuses("a part write that moves the condition's stage", "only the threshold",
                   raw, bad)
    bad = copy.deepcopy(extra)
    bad["part_unlocks"]["writes"][0].update(row=1, id=2, was=0)
    checks.refuses("a part write onto a non-counter condition", "counter condition",
                   raw, bad)

    print("\nshuffles: car names, whole part conditions, outrun rewards")
    shuf = {
        "career": {"section": f"0x{CAREER_SECTION:X}", "stride": CAREER_STRIDE,
                   "writes": []},
        "car_unlocks": {"section": f"0x{CAR_UNLOCK_SECTION:X}", "stride": 0x0C,
                        "race_offsets": [4, 8], "name_offset": 0,
                        "retargets": [{"from": 0xAA000005, "to": 0xAA000009,
                                       "count": 3, "cars": ["A", "B"]}],
                        "car_names": [
                            {"from": 0x111, "to": 0x333,
                             "races": [0xAA000005, 0xAA000005]},
                            {"from": 0x333, "to": 0x111,
                             "races": [0, 0xAA000007]}]},
        "part_unlocks": {"section": f"0x{PART_UNLOCK_SECTION:X}", "stride": 0x28,
                         "writes": [],
                         "conditions": [
                             {"row": 0, "id": 1, "level": 2, "type_offset": 0x14,
                              "offset": 0x18, "was_type": 2, "was": 0x0003000D,
                              "type": 6, "value": 0},
                             {"row": 1, "id": 2, "level": 3, "type_offset": 0x20,
                              "offset": 0x24, "was_type": 6, "was": 0,
                              "type": 2, "value": 0x00030009}]},
        "showcase_offers": {"section": f"0x{OFFER_SECTION:X}", "stride": OFFER_STRIDE,
                            "reward_kind_offset": 0x14, "reward_kind": 2,
                            "writes": [{"row": 0, "offset": 0x15, "was": 1, "value": 9},
                                       {"row": 2, "offset": 0x16, "was": 9, "value": 1}]},
    }
    out4, _ = apply_patch(raw, shuf, name="synthetic")
    got = [struct.unpack_from("<3I", out4, cars_at + 12 * r) for r in range(3)]
    checks.ok(got == [(0x333, 0xAA000009, 0xAA000009), (0x222, 0xAA000006, 0xAA000009),
                      (0x111, 0, 0xAA000007)],
              "car names swap rows, and compose with a race retarget")
    checks.ok(all(out4[at + 0x14] == 6 and out4[at + 0x15] == 2
                  and struct.unpack_from("<I", out4, at + 0x18)[0] == 0
                  and out4[at + 0x28 + 0x20] == 2 and out4[at + 0x28 + 0x21] == 3
                  and struct.unpack_from("<I", out4, at + 0x28 + 0x24)[0] == 0x00030009
                  for at in (first, second)),
              "a moved condition writes type and value in BOTH copies, level byte kept")
    offers = raw.index(offers_table())
    checks.ok(list(out4[offers + 0x15:offers + 0x18]) == [9, 5, 7]
              and list(out4[offers + 2 * OFFER_STRIDE + 0x15:
                            offers + 2 * OFFER_STRIDE + 0x18]) == [2, 1, 0xFF],
              "outrun performance categories are reordered")
    old_seed = {k: v for k, v in extra.items()}
    checks.ok(apply_patch(raw, old_seed, name="synthetic")[0] == out2,
              "a seed without the shuffle blocks applies exactly as before")
    bad = copy.deepcopy(shuf)
    bad["car_unlocks"]["car_names"][1]["to"] = 0x222
    checks.refuses("car names that are not a permutation", "exactly once", raw, bad)
    bad = copy.deepcopy(shuf)
    bad["car_unlocks"]["car_names"][0]["races"] = [1, 2]
    checks.refuses("a car name on a row with other races", "different car-unlock",
                   raw, bad)
    bad = copy.deepcopy(shuf)
    bad["car_unlocks"]["name_offset"] = 4
    checks.refuses("car names at another offset", "names at", raw, bad)
    bad = copy.deepcopy(shuf)
    bad["part_unlocks"]["conditions"][0]["was_type"] = 3
    checks.refuses("a moved condition whose old type does not match", "expected",
                   raw, bad)
    bad = copy.deepcopy(shuf)
    bad["part_unlocks"]["conditions"][1]["value"] = 0x00090001
    checks.refuses("a moved counter of a stage that does not exist", "not an always",
                   raw, bad)
    bad = copy.deepcopy(shuf)
    bad["part_unlocks"]["conditions"][1].update(
        type=1, value=0x12345678)
    checks.refuses("a moved shop condition naming no shop of the table",
                   "not an always", raw, bad)
    bad = copy.deepcopy(shuf)
    bad["part_unlocks"]["writes"] = [
        {"row": 0, "id": 1, "level": 2, "offset": 0x18, "was": 0x0003000D,
         "value": 0x00030009}]
    checks.refuses("a threshold write and a moved condition on one slot",
                   "one write", raw, bad)
    bad = copy.deepcopy(shuf)
    bad["showcase_offers"]["writes"].pop()
    checks.refuses("outrun rewards that are not a reordering", "reordering", raw, bad)
    bad = copy.deepcopy(shuf)
    bad["showcase_offers"]["writes"][0]["row"] = 1
    checks.refuses("an outrun write onto a visual reward", "performance category",
                   raw, bad)

    print("\nthe race payout multiplier")
    pay = {"career": {"section": f"0x{CAREER_SECTION:X}", "stride": CAREER_STRIDE,
                      "writes": []},
           "payouts": {"multiplier": 3, "race_section": f"0x{CAREER_SECTION:X}",
                       "race_stride": CAREER_STRIDE, "race_offset": 0x30,
                       "sponsor_section": f"0x{SPONSOR_SECTION:X}",
                       "sponsor_stride": SPONSOR_STRIDE, "sponsor_offset": 2}}
    out3, _ = apply_patch(raw, pay, name="synthetic")
    b3 = CareerBundle(out3, name="synthetic")
    prize = [struct.unpack_from("<i", out3, b3._record(i) + 0x30)[0]
             for i in range(b3.race_count)]
    checks.ok(prize[0] == -1 and prize[1:] == [300 * i for i in range(1, 24)],
              "every prize is tripled and -1 (no money) stays -1")
    spon = raw.index(sponsors_table())
    banks = [struct.unpack_from("<H", out3, spon + r * SPONSOR_STRIDE + 2)[0]
             for r in range(2)]
    checks.ok(banks == [2700, 0xFFFF],
              f"a sponsor bank is scaled and CLAMPED to its u16: {banks}")
    same, _ = apply_patch(raw, {**pay, "payouts": {**pay["payouts"],
                                                   "multiplier": 1}},
                          name="synthetic")
    checks.ok(same == raw, "x1 changes nothing")
    bad = copy.deepcopy(pay)
    bad["payouts"]["multiplier"] = 11
    checks.refuses("a multiplier past 10", "accepts", raw, bad)
    bad = copy.deepcopy(pay)
    bad["payouts"]["race_offset"] = 0x34
    checks.refuses("payouts placed somewhere else", "does not", raw, bad)

    print()
    if checks.failed:
        print(f"{checks.failed} check(s) FAILED")
        return 1
    print("every check holds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

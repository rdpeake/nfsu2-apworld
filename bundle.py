from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Any, Iterator, NamedTuple


# .APUNLOCK, beside the per-seed bundle: u16 (record, item offset) rows, one per gated race, ascending by record.
UNLOCK_MAGIC = b"NFSU2APU"
UNLOCK_TABLE_VERSION = 1
UNLOCK_SUFFIX = ".APUNLOCK"


def unlock_table_bytes(rows: list[tuple[int, int]]) -> bytes:
    out = bytearray(UNLOCK_MAGIC)
    out += struct.pack("<HH", UNLOCK_TABLE_VERSION, len(rows))
    for record, offset in rows:
        out += struct.pack("<HH", record, offset)
    return bytes(out)


# APNM, after the rows: u16 count, then per label u16 location offset, u8 len + item, u8 len + player (empty: this slot).
# Outside the content CRC: a label is display text and must not refuse a seed.
LABELS_MAGIC = b"APNM"
LABEL_ITEM_MAX = 60
LABEL_PLAYER_MAX = 16

# The game's text path: '$' starts an icon token, '%' is a printf conversion, '^' a line break; the fonts draw ASCII.
LABEL_CHARSET = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    " !\"#&'()*+,-./:;<=>?@[]_")


def label_text(text: str, limit: int) -> str:
    import unicodedata
    folded = unicodedata.normalize("NFKD", str(text))
    out = []
    for ch in folded:
        if unicodedata.combining(ch):
            continue
        if ch in "\t\r\n^":
            ch = " "
        elif ch == "$":
            ch = "S"
        elif ch == "%":
            ch = "pct"
        elif ch not in LABEL_CHARSET:
            ch = "?"
        out.append(ch)
    clean = " ".join("".join(out).split())
    if len(clean) > limit:
        clean = clean[:limit - 3].rstrip() + "..."
    return clean


def location_labels_bytes(labels: list[tuple[int, str, str]]) -> bytes:
    rows = sorted(labels)
    out = bytearray(LABELS_MAGIC)
    out += struct.pack("<H", len(rows))
    last = -1
    for offset, item, player in rows:
        if not 0 <= offset <= 0xFFFF or offset == last:
            raise ValueError(f"label offset {offset} is out of range or repeated")
        last = offset
        item_b = label_text(item, LABEL_ITEM_MAX).encode("ascii")
        player_b = (label_text(player, LABEL_PLAYER_MAX).encode("ascii")
                    if player else b"")
        out += struct.pack("<HB", offset, len(item_b)) + item_b
        out += struct.pack("<B", len(player_b)) + player_b
    return bytes(out)


# APRN, after the rows and before APNM: u16 count (= rows), then per row u16 record, u16 location offset
# (NO_LOCATION: none of its own), u8 len + name. The mod refuses a file without it.
RACE_NAMES_MAGIC = b"APRN"
RACE_NAME_MAX = 40
NO_LOCATION = 0xFFFF


def race_names_bytes(races: list[tuple[int, int, str]],
                     rows: list[tuple[int, int]]) -> bytes:
    if [r for r, _, _ in races] != [r for r, _ in rows]:
        raise ValueError("race names must cover exactly the unlock rows, "
                         "in row order")
    out = bytearray(RACE_NAMES_MAGIC)
    out += struct.pack("<H", len(races))
    for record, offset, name in races:
        if not 0 <= offset <= 0xFFFF:
            raise ValueError(f"race {record}: location offset {offset} does "
                             f"not fit a u16")
        name_b = label_text(name, RACE_NAME_MAX).encode("ascii")
        out += struct.pack("<HHB", record, offset, len(name_b)) + name_b
    return bytes(out)


# APRH, after APRN: the checks no item locks (u16 record, u16 location offset, u8 len + name), ascending, none a row.
UNGATED_NAMES_MAGIC = b"APRH"


def ungated_names_bytes(ungated: list[tuple[int, int, str]],
                        rows: list[tuple[int, int]]) -> bytes:
    gated = {r for r, _ in rows}
    out = bytearray(UNGATED_NAMES_MAGIC)
    out += struct.pack("<H", len(ungated))
    last = -1
    for record, offset, name in ungated:
        if record <= last or record in gated or not 0 <= offset < NO_LOCATION:
            raise ValueError(f"ungated race {record}: out of order, also an "
                             f"unlock row, or offset {offset} is not a location")
        last = record
        name_b = label_text(name, RACE_NAME_MAX).encode("ascii")
        out += struct.pack("<HHB", record, offset, len(name_b)) + name_b
    return bytes(out)


def unlock_file_bytes(rows: list[tuple[int, int]],
                      labels: list[tuple[int, str, str]] | None = None,
                      races: list[tuple[int, int, str]] | None = None,
                      ungated: list[tuple[int, int, str]] | None = None) -> bytes:
    blob = unlock_table_bytes(rows)
    if races is not None:
        blob += race_names_bytes(races, rows)
        blob += ungated_names_bytes(ungated or [], rows)
    if labels:
        blob += location_labels_bytes(labels)
    return blob


# The mod recomputes this from what the game parsed and refuses a stale or foreign bundle.
def unlock_content_crc(rows: list[tuple[int, int]],
                       columns: dict[int, bytes]) -> int:
    crc = zlib.crc32(unlock_table_bytes(rows))
    return zlib.crc32(b"".join(columns[record] for record, _ in rows), crc)


NESTED = 0x80000000

CAREER_SECTION = 0x00034A11
CAREER_STRIDE = 0x88
OFF_RACE_NAME = 0x00      # u16, an offset into the career string pool
OFF_RACE_HASH = 0x08      # u32
OFF_RACE_STAGE = 0x37     # s8  - the tier
OFF_RACE_COND_TYPE = 0x0C    # u8  - unlock condition KIND
OFF_RACE_COND_VALUE = 0x10   # u32 - unlock condition VALUE
OFF_RACE_IS_SUV = 0x0D       # u8  - 1 = needs an SUV
OFF_RACE_REWARD_TYPE = 0x34  # u8  - 0 DDay, 1 sponsor, 2 URL, 3 regular
OFF_RACE_IS_HIDDEN = 0x7F    # u8  - 1 = hidden (no pin, pass D); `unhidden` clears
OFF_RACE_LAPS = (0x1B, 0x1F, 0x23, 0x27)  # u8 - each leg's laps, legs 1-4

REWARD_DDAY, REWARD_SPONSOR, REWARD_URL, REWARD_REGULAR = 0, 1, 2, 3
# Condition kinds: 0 waits for a race hash; 3 = (regular << 16) | stage; 4 = (url << 24) | (sponsor << 16) |
# (regular << 8) | stage. A URL-class race is offered only with kind 3 or 4.
COND_KIND_NONE = 1
COND_KIND_COUNTER = 3
COND_KIND_TARGETS = 4
STAGE_MIN = -1
# The client parks a gated race here until its item arrives: past every stage the menus list.
PARK_STAGE = 6

#: offset -> (struct code, size, allowed values or None for "any of that width")
RACE_WRITABLE: dict[int, tuple[str, int, set[int] | None]] = {
    OFF_RACE_STAGE:       ("<b", 1, set(range(STAGE_MIN, PARK_STAGE + 1))),
    OFF_RACE_COND_TYPE:   ("<B", 1, {0, COND_KIND_NONE, 2, COND_KIND_COUNTER, COND_KIND_TARGETS}),
    OFF_RACE_COND_VALUE:  ("<I", 4, None),
    OFF_RACE_IS_SUV:      ("<B", 1, {0, 1}),
    OFF_RACE_REWARD_TYPE: ("<B", 1, {REWARD_DDAY, REWARD_SPONSOR, REWARD_URL, REWARD_REGULAR}),
    OFF_RACE_IS_HIDDEN:   ("<B", 1, {0, 1}),
    **{offset: ("<B", 1, {1}) for offset in OFF_RACE_LAPS},
}

# race_payout_multiplier scales these from the bytes on disk; the patch ships the factor alone.
OFF_RACE_PAYOUT = 0x30       # s32 bankToWinFromRace, -1 = no money
SPONSOR_SECTION = 0x00034A19
SPONSOR_STRIDE = 0x10
OFF_SPONSOR_PAYOUT = 0x02    # u16 bankPerSponsorRace
PAYOUT_MULTIPLIER_MAX = 10

STAGE_SECTION = 0x00034A18
STAGE_STRIDE = 0x50
OFF_STAGE_GOAL = 0x28     # u32 - the only stage field anything here writes

POOL_SECTION = 0x00034A1D

CAR_UNLOCK_SECTION = 0x00034A1F   # 24 x (carNameHash, raceIfUS, raceIfNotUS)
CAR_UNLOCK_STRIDE = 0x0C
CAR_UNLOCK_RACE_OFFSETS = (0x04, 0x08)
CAR_UNLOCK_NAME_OFFSET = 0x00      # u32 carNameHash; `car_shuffle` permutes it

PART_UNLOCK_SECTION = 0x00034A1C  # 86 x (u32 id, 3 x {s16, s16, u32 tag, u32 value})
PART_UNLOCK_STRIDE = 0x28
#: where each level's condition VALUE sits, and its tag (low byte = type)
PART_VALUE_OFFSETS = {1: 0x0C, 2: 0x18, 3: 0x24}
#: the condition TYPE byte of each level: the low byte of the slot's tag,
#: `(level << 8) | type`; `IsUpgradeAvailable` switches on this byte alone
PART_TYPE_OFFSETS = {level: at - 4 for level, at in PART_VALUE_OFFSETS.items()}
#: the types a moved condition may carry: always (0, 5, 6), a shop (1) or a
#: per-stage counter (2-4), as the shipped table uses them
PART_CONDITION_TYPES = {0, 1, 2, 3, 4, 5, 6}

OFFER_SECTION = 0x00034A1B   # 28 x showcase offer
OFFER_STRIDE = 0x18
OFFER_REWARD_KIND = 0x14     # u8: 1 visual part, 2 performance categories, 4 showcase
OFFER_REWARD_PERF = 2
OFFER_REWARD_IDS = (0x15, 0x16, 0x17)   # u8 upgrade ids: with kind 2, performance categories
OFFER_EMPTY = 0xFF
PART_COUNTER_TYPES = {2, 3, 4}    # regular_wins / url_wins / sponsor_wins

OPPONENT_BASE = 0x40      # a fixed five-slot inline array at the record's end
OPPONENT_STRIDE = 0x0C
OPPONENT_COUNT = 0x7C     # u8: how many of those five the engine reads
OFF_STATS_MULTIPLIER = 0x02   # the only opponent byte anything here writes

# The opponent performance selectors a shipped career race uses: 1 mirrors the player's car, 3 follows the stage ramp.
STATS_MIRROR, STATS_STAGE_RAMP = 1, 3
VANILLA_MULTIPLIERS = (STATS_MIRROR, STATS_STAGE_RAMP)


class PatchRefused(Exception):
    pass


class Section(NamedTuple):
    depth: int
    offset: int   # of the 8-byte header; the body starts at +8
    magic: int
    size: int


# A zero magic is padding, not a terminator.
def walk(data: bytes, offset: int = 0, end: int | None = None,
         depth: int = 0) -> Iterator[Section]:
    if end is None:
        end = len(data)
    while offset + 8 <= end:
        magic, size = struct.unpack_from("<II", data, offset)
        if offset + 8 + size > end:
            break
        yield Section(depth, offset, magic, size)
        if magic & NESTED:
            yield from walk(data, offset + 8, offset + 8 + size, depth + 1)
        offset += 8 + size


# Top level only: a nested section's bytes are inside its container's size, and a walk that stops early must show.
def coverage(data: bytes, sections: list[Section]) -> float:
    if not data:
        return 0.0
    return sum(8 + s.size for s in sections if s.depth == 0) / len(data)


# The engine expands a file by its first eight bytes, not its name: a per-seed copy is written expanded.

#: tag -> the version byte the game requires beside it
CODEC_TAGS = {b"JDLZ": 2, b"HUFF": 1, b"RAWW": 1, b"COMP": 1}
JDLZ_HEADER = 0x12


def codec(data: bytes) -> str | None:
    tag = bytes(data[:4])
    if len(data) >= 8 and tag in CODEC_TAGS and data[4] == CODEC_TAGS[tag]:
        return tag.decode("ascii")
    return None


# A literal arriving once the output is full is consumed but not written, as the engine does.
def jdlz_decompress(data: bytes) -> bytes:
    if bytes(data[:4]) != b"JDLZ" or len(data) < JDLZ_HEADER:
        raise ValueError("not a JDLZ stream")
    if data[4] != 2:
        raise ValueError(f"JDLZ version {data[4]}, and only version 2 is known")
    usize, csize = struct.unpack_from("<II", data, 8)
    if csize > len(data):
        raise ValueError(f"declares {csize:,} bytes and the file has {len(data):,}")
    out = bytearray()
    ip = JDLZ_HEADER
    flag_a = data[0x10] | 0x100
    flag_b = data[0x11] | 0x100
    remaining = csize - JDLZ_HEADER
    try:
        while remaining > 0:
            if flag_a & 1:
                b0, b1 = data[ip], data[ip + 1]
                if flag_b & 1:
                    count = (((b0 & 0xF0) << 4) | b1) + 3
                    dist = (b0 & 0x0F) + 1
                else:
                    dist = (((b0 & 0xE0) << 3) | b1) + 0x11
                    count = (b0 & 0x1F) + 3
                start = len(out) - dist
                if start < 0:
                    raise ValueError(f"a back-reference {dist} bytes behind "
                                     f"output position {len(out)}")
                if dist >= count:
                    out += out[start:start + count]
                else:   # overlapping: the last `dist` bytes, repeated
                    out += (out[start:] * (count // dist + 1))[:count]
                ip += 2
                remaining -= 2
                flag_b >>= 1
            else:
                if len(out) < usize:
                    out.append(data[ip])
                    ip += 1
                remaining -= 1
            flag_a >>= 1
            if flag_a == 1:
                flag_a = data[ip] | 0x100
                ip += 1
                remaining -= 1
            if flag_b == 1:
                flag_b = data[ip] | 0x100
                ip += 1
                remaining -= 1
    except IndexError:
        raise ValueError("the token stream ends early") from None
    if len(out) != usize:
        raise ValueError(f"expands to {len(out):,} bytes and declares {usize:,}")
    return bytes(out)


def expand(data: bytes, *, name: str = "bundle") -> bytes:
    tag = codec(data)
    if tag is None:
        return bytes(data)
    if tag != "JDLZ":
        raise PatchRefused(
            f"{name} is compressed with {tag}, which this installer cannot "
            "expand (it reads plain bundles and JDLZ). Nothing was written.")
    try:
        return jdlz_decompress(data)
    except ValueError as error:
        raise PatchRefused(
            f"{name} is JDLZ-compressed but does not expand ({error}), so it "
            "is damaged or truncated. Nothing was written.") from error


class CareerBundle:
    def __init__(self, data: bytes | bytearray, *, name: str = "bundle") -> None:
        self.name = name
        self.data = bytearray(data)
        sections = list(walk(bytes(self.data)))
        if not sections:
            raise PatchRefused(
                f"{name} has no readable section headers, so it is not one of "
                "the game's asset bundles. Nothing was written.")
        found = coverage(bytes(self.data), sections)
        if found < 0.9999:
            raise PatchRefused(
                f"{name}: only {found:.2%} of the file is accounted for by its "
                "sections, so it is truncated, compressed, or not a bundle at "
                "all. Nothing was written - patching a file this walk does not "
                "understand would write to whatever happens to lie at those "
                "offsets.")

        self._races, races_size = self._largest(sections, CAREER_SECTION, "career race")
        self._stages, stages_size = self._largest(sections, STAGE_SECTION, "career stage")
        self._pool, self._pool_size = self._largest(sections, POOL_SECTION, "career name")
        self.race_count = races_size // CAREER_STRIDE
        self.stage_count = stages_size // STAGE_STRIDE
        self._sections = sections

    # The shipped GLOBALB carries two identical part-unlock tables: both are written.
    def tables(self, magic: int, stride: int, what: str) -> list[tuple[int, int]]:
        found = [(s.offset + 8, s.size // stride) for s in self._sections
                 if s.magic == magic and s.size >= stride]
        if not found:
            raise PatchRefused(
                f"{self.name} has no {what} table (section 0x{magic:X}), so it "
                "is not this game's GLOBALB. Nothing was written.")
        return found

    # Biggest, not first: a bundle may carry a small decoy of the same magic.
    def _largest(self, sections: list[Section], magic: int,
                 what: str) -> tuple[int, int]:
        best: Section | None = None
        for section in sections:
            if section.magic == magic and (best is None or section.size > best.size):
                best = section
        if best is None:
            raise PatchRefused(
                f"{self.name} has no {what} table (section 0x{magic:X}), so it "
                "is not this game's GLOBALB. Nothing was written.")
        return best.offset + 8, best.size


    def _record(self, index: int) -> int:
        return self._races + index * CAREER_STRIDE

    def race_name(self, index: int) -> str:
        offset = struct.unpack_from("<H", self.data, self._record(index) + OFF_RACE_NAME)[0]
        if offset >= self._pool_size:
            return f"#{index}"
        start = self._pool + offset
        end = self.data.find(b"\0", start)
        return self.data[start:end].decode("ascii", "replace")

    def race_stage(self, index: int) -> int:
        return struct.unpack_from("<b", self.data, self._record(index) + OFF_RACE_STAGE)[0]

    def opponent_count(self, index: int) -> int:
        return self.data[self._record(index) + OPPONENT_COUNT]

    def stage_goal(self, row: int) -> int:
        return struct.unpack_from(
            "<I", self.data, self._stages + row * STAGE_STRIDE + OFF_STAGE_GOAL)[0]


    def set_race_field(self, index: int, offset: int, code: str, size: int,
                       value: int) -> None:
        limit = 1 << (size * 8)
        if not 0 <= value < limit and not (code.startswith("<b") and
                                           -(limit >> 1) <= value < (limit >> 1)):
            raise PatchRefused(
                f"{self.name}: this seed writes {value} to record {index} "
                f"offset 0x{offset:X}, which is {size} byte(s) wide. Nothing "
                "was written.")
        struct.pack_into(code, self.data, self._record(index) + offset, value)

    def set_stats_multiplier(self, index: int, slot: int, value: int) -> None:
        if value not in VANILLA_MULTIPLIERS:
            raise PatchRefused(
                f"{self.name}: this seed sets record {index} slot {slot} to "
                f"opponent difficulty {value}, and the shipped game only ever "
                f"uses {' or '.join(map(str, VANILLA_MULTIPLIERS))}. "
                "Nothing was written.")
        self.data[self._record(index) + OPPONENT_BASE
                  + slot * OPPONENT_STRIDE + OFF_STATS_MULTIPLIER] = value

    def set_stage_goal(self, row: int, value: int) -> None:
        struct.pack_into(
            "<I", self.data, self._stages + row * STAGE_STRIDE + OFF_STAGE_GOAL, value)



def _section_matches(spec: dict[str, Any], section: int, stride: int,
                     what: str) -> None:
    got_section = int(str(spec.get("section", "0")), 16)
    got_stride = spec.get("stride")
    if got_section != section or got_stride != stride:
        raise PatchRefused(
            f"This seed addresses the {what} table as section "
            f"0x{got_section:X} stride 0x{got_stride:X}, and this installer "
            f"reads 0x{section:X} stride 0x{stride:X}. The world that made the "
            "patch does not match this installer. Nothing was written.")


def _check_car_names(cars: dict[str, Any], names: list[dict[str, Any]]) -> None:
    if cars.get("name_offset") != CAR_UNLOCK_NAME_OFFSET:
        raise PatchRefused(
            f"This seed writes the car-unlock car names at "
            f"{cars.get('name_offset')}, and this installer at "
            f"{CAR_UNLOCK_NAME_OFFSET}. Nothing was written.")
    froms = [w["from"] for w in names]
    tos = [w["to"] for w in names]
    if len(set(froms)) != len(froms) or sorted(froms) != sorted(tos):
        raise PatchRefused(
            "This seed's car-unlock rows do not name each car exactly once. "
            "Nothing was written.")


def apply_patch(source: bytes, payload: dict[str, Any], *,
                name: str = "bundle") -> tuple[bytes, list[str]]:
    source = expand(source, name=name)
    bundle = CareerBundle(source, name=name)

    career = payload.get("career") or {}
    _section_matches(career, CAREER_SECTION, CAREER_STRIDE, "career race")
    writes = career.get("writes") or []

    moved = 0
    for write in writes:
        index = write["record"]
        if not 0 <= index < bundle.race_count:
            raise PatchRefused(
                f"This seed names career record {index}, and {name} holds "
                f"{bundle.race_count}. Nothing was written - this is a "
                "different build of the game's data than the seed was "
                "generated against.")
        offset = write["offset"]
        spec = RACE_WRITABLE.get(offset)
        if spec is None:
            raise PatchRefused(
                f"This seed writes career offset 0x{offset:X}, which this "
                "installer does not understand. It writes only "
                + ", ".join(f"0x{o:X}" for o in sorted(RACE_WRITABLE))
                + ". Nothing was written.")
        code, size, allowed = spec
        if allowed is not None and write["value"] not in allowed:
            raise PatchRefused(
                f"This seed writes {write['value']} to career offset "
                f"0x{offset:X}, which only accepts "
                f"{sorted(allowed)}. Nothing was written.")
        # A URL-class race is offered only with condition kind 3 or 4.
        if offset == OFF_RACE_REWARD_TYPE and write["value"] == REWARD_URL:
            kinds = {w["value"] for w in writes
                     if w["record"] == index
                     and w["offset"] == OFF_RACE_COND_TYPE}
            if not kinds & {COND_KIND_COUNTER, COND_KIND_TARGETS}:
                raise PatchRefused(
                    f"This seed makes career record {index} a URL race "
                    f"(reward type 2) without also giving it unlock condition "
                    f"kind 3 or 4. The engine would never offer it and the seed "
                    f"could not be completed. Nothing was written.")
        # A repacked bundle keeps the records in order; a different build of the data would not.
        expected = write.get("name")
        found = bundle.race_name(index)
        if expected and expected != found:
            raise PatchRefused(
                f"Career record {index} is {found!r} in {name} but {expected!r} "
                "in this seed, so this is not the data the seed was generated "
                "against. Nothing was written.")
        if offset == OFF_RACE_STAGE and bundle.race_stage(index) != write["value"]:
            moved += 1
        bundle.set_race_field(index, offset, code, size, write["value"])

    stages = payload.get("stage_settings") or {}
    goal_writes = stages.get("writes") or []
    if goal_writes:
        _section_matches(stages, STAGE_SECTION, STAGE_STRIDE, "career stage")
    goals = []
    for write in goal_writes:
        row = write["row"]
        if not 0 <= row < bundle.stage_count:
            raise PatchRefused(
                f"This seed names stage row {row}, and {name} holds "
                f"{bundle.stage_count}. Nothing was written.")
        if write["offset"] != OFF_STAGE_GOAL:
            raise PatchRefused(
                f"This seed writes stage offset 0x{write['offset']:X}; this "
                f"installer only writes the goal race at 0x{OFF_STAGE_GOAL:X}. "
                "Nothing was written.")
        bundle.set_stage_goal(row, write["value"])
        goals.append(f"stage {write.get('stage', row)} is finished on "
                     f"{write.get('goal_race', '?')}")

    opponents = payload.get("opponents") or {}
    opponent_writes = opponents.get("writes") or []
    if opponent_writes:
        _section_matches(opponents, CAREER_SECTION, CAREER_STRIDE, "career race")
        if (opponents.get("slot_base") != OPPONENT_BASE
                or opponents.get("slot_stride") != OPPONENT_STRIDE):
            raise PatchRefused(
                f"This seed places the opponent slots at +0x"
                f"{opponents.get('slot_base', 0):X} stride 0x"
                f"{opponents.get('slot_stride', 0):X}, and this installer reads "
                f"+0x{OPPONENT_BASE:X} stride 0x{OPPONENT_STRIDE:X}. "
                "Nothing was written.")
    retuned = set()
    for write in opponent_writes:
        index, slot = write["record"], write["slot"]
        if not 0 <= index < bundle.race_count:
            raise PatchRefused(
                f"This seed names career record {index}, and {name} holds "
                f"{bundle.race_count}. Nothing was written.")
        if write["offset"] != OFF_STATS_MULTIPLIER:
            raise PatchRefused(
                f"This seed writes opponent offset 0x{write['offset']:X}; this "
                f"installer only writes the difficulty selector at "
                f"0x{OFF_STATS_MULTIPLIER:X}. Nothing was written.")
        # The engine reads only the record's first `count` opponent slots.
        live = bundle.opponent_count(index)
        if not 0 <= slot < live:
            raise PatchRefused(
                f"This seed writes opponent slot {slot} of career record "
                f"{index} ({bundle.race_name(index)}), which fields {live}. "
                "Nothing was written.")
        expected = write.get("name")
        if expected and expected != bundle.race_name(index):
            raise PatchRefused(
                f"Career record {index} is {bundle.race_name(index)!r} in "
                f"{name} but {expected!r} in this seed. Nothing was written.")
        bundle.set_stats_multiplier(index, slot, write["value"])
        retuned.add(index)

    cars = payload.get("car_unlocks") or {}
    retargets = cars.get("retargets") or []
    car_names = cars.get("car_names") or []
    car_lines = []
    if retargets or car_names:
        _section_matches(cars, CAR_UNLOCK_SECTION, CAR_UNLOCK_STRIDE, "car unlock")
        if tuple(cars.get("race_offsets") or ()) != CAR_UNLOCK_RACE_OFFSETS:
            raise PatchRefused(
                f"This seed reads the car-unlock races at "
                f"{cars.get('race_offsets')}, and this installer at "
                f"{list(CAR_UNLOCK_RACE_OFFSETS)}. Nothing was written.")
        if car_names:
            _check_car_names(cars, car_names)
        for base, rows in bundle.tables(CAR_UNLOCK_SECTION, CAR_UNLOCK_STRIDE,
                                        "car unlock"):
            cells = [base + r * CAR_UNLOCK_STRIDE + o
                     for r in range(rows) for o in CAR_UNLOCK_RACE_OFFSETS]
            original = {c: struct.unpack_from("<I", bundle.data, c)[0]
                        for c in cells}
            # Checked against the race columns as shipped, before the retargets rewrite them.
            name_at = {}
            for w in car_names:
                hits = [base + r * CAR_UNLOCK_STRIDE for r in range(rows)
                        if struct.unpack_from("<I", bundle.data, base + r
                                              * CAR_UNLOCK_STRIDE)[0] == w["from"]]
                races = [original[h + o] for h in hits
                         for o in CAR_UNLOCK_RACE_OFFSETS]
                if len(hits) != 1 or races != list(w.get("races") or ()):
                    raise PatchRefused(
                        f"This seed moves car {w.get('from_key', hex(w['from']))} "
                        f"off a car-unlock row unlocked by {w.get('races')}; in "
                        f"{name} it has {len(hits)} row(s), unlocked by "
                        f"{races}. Nothing was written - this is a "
                        "different car-unlock table than the seed was generated "
                        "against.")
                name_at[hits[0]] = w["to"]
            for rt in retargets:
                hits = [c for c in cells if original[c] == rt["from"]]
                if len(hits) != rt["count"]:
                    raise PatchRefused(
                        f"This seed moves {rt['count']} car unlock(s) off "
                        f"{rt.get('from_name', hex(rt['from']))}, and {name} has "
                        f"{len(hits)}. Nothing was written - this is a different "
                        "car-unlock table than the seed was generated against.")
                for c in hits:
                    struct.pack_into("<I", bundle.data, c, rt["to"])
            for at, car in name_at.items():
                struct.pack_into("<I", bundle.data, at + CAR_UNLOCK_NAME_OFFSET, car)
        # rt["cars"] names each row's shipped car; under car_shuffle the row now holds to_key.
        now_on = {w.get("from_key"): w.get("to_key") for w in car_names}
        car_lines = [f"{', '.join(sorted(now_on.get(c) or c for c in rt.get('cars', ())))}"
                     f" unlock on {rt.get('to_name', hex(rt['to']))}"
                     for rt in retargets]
        if car_names:
            car_lines.append(f"{len(car_names)} car(s) moved to another "
                             f"car-unlock row")

    payouts = payload.get("payouts") or {}
    mult = int(payouts.get("multiplier", 1) or 1)
    payout_lines = []
    if mult != 1:
        if not 1 <= mult <= PAYOUT_MULTIPLIER_MAX:
            raise PatchRefused(
                f"This seed multiplies race payouts by {mult}; this installer "
                f"accepts 1..{PAYOUT_MULTIPLIER_MAX}. Nothing was written.")
        if (int(str(payouts.get("race_section", "0")), 16) != CAREER_SECTION
                or payouts.get("race_stride") != CAREER_STRIDE
                or payouts.get("race_offset") != OFF_RACE_PAYOUT
                or int(str(payouts.get("sponsor_section", "0")), 16)
                != SPONSOR_SECTION
                or payouts.get("sponsor_stride") != SPONSOR_STRIDE
                or payouts.get("sponsor_offset") != OFF_SPONSOR_PAYOUT):
            raise PatchRefused(
                "This seed places the race payouts somewhere this installer "
                "does not: it reads CareerRace +0x30 and sponsor +0x02 in bin "
                "0x34A19. Nothing was written.")
        scaled = 0
        for index in range(bundle.race_count):
            cell = bundle._record(index) + OFF_RACE_PAYOUT
            was = struct.unpack_from("<i", bundle.data, cell)[0]
            if was <= 0:
                continue
            struct.pack_into("<i", bundle.data, cell,
                             min(was * mult, 0x7FFFFFFF))
            scaled += 1
        banks = 0
        for base, rows in bundle.tables(SPONSOR_SECTION, SPONSOR_STRIDE,
                                        "sponsor"):
            for r in range(rows):
                cell = base + r * SPONSOR_STRIDE + OFF_SPONSOR_PAYOUT
                was = struct.unpack_from("<H", bundle.data, cell)[0]
                if was:
                    struct.pack_into("<H", bundle.data, cell,
                                     min(was * mult, 0xFFFF))
                    banks += 1
        payout_lines.append(f"race payouts x{mult}: {scaled} race prize(s) and "
                            f"{banks} sponsor per-race bank(s) scaled.")

    parts = payload.get("part_unlocks") or {}
    part_writes = parts.get("writes") or []
    if part_writes:
        _section_matches(parts, PART_UNLOCK_SECTION, PART_UNLOCK_STRIDE,
                         "part unlock")
        copies = bundle.tables(PART_UNLOCK_SECTION, PART_UNLOCK_STRIDE,
                               "part unlock")
        for w in part_writes:
            row, level = w["row"], w["level"]
            for base, rows in copies:
                if not 0 <= row < rows or PART_VALUE_OFFSETS.get(level) != w["offset"]:
                    raise PatchRefused(
                        f"This seed writes part-unlock row {row} level {level} "
                        f"at 0x{w['offset']:X}; {name} holds {rows} rows and "
                        "this installer knows levels 1-3. Nothing was written.")
                record = base + row * PART_UNLOCK_STRIDE
                ident = struct.unpack_from("<I", bundle.data, record)[0]
                cell = record + w["offset"]
                tag = bundle.data[cell - 4]
                was = struct.unpack_from("<I", bundle.data, cell)[0]
                if ident != w["id"] or was != w["was"] \
                        or tag not in PART_COUNTER_TYPES:
                    raise PatchRefused(
                        f"Part-unlock row {row} is id {ident}, condition type "
                        f"{tag}, value 0x{was:08X} in {name}; this seed expected "
                        f"id {w['id']}, a counter condition, value "
                        f"0x{w['was']:08X}. Nothing was written.")
                if (w["value"] ^ was) & 0xFFFF0000 \
                        or not 0 <= w["value"] <= 0xFFFFFFFF:
                    raise PatchRefused(
                        f"This seed changes the STAGE of part-unlock row {row} "
                        f"level {level}; only the threshold may move. Nothing "
                        "was written.")
                struct.pack_into("<I", bundle.data, cell, w["value"])

    # Whole conditions moved between level slots; the tag's level byte and the slot's points and price stay.
    moves = parts.get("conditions") or []
    if moves:
        _section_matches(parts, PART_UNLOCK_SECTION, PART_UNLOCK_STRIDE,
                         "part unlock")
        copies = bundle.tables(PART_UNLOCK_SECTION, PART_UNLOCK_STRIDE,
                               "part unlock")
        thresholds = {(w["row"], w["level"]) for w in part_writes}
        for base, rows in copies:
            # A moved shop condition may name only a shop the table itself uses.
            shops = {struct.unpack_from("<I", bundle.data, base + r
                                        * PART_UNLOCK_STRIDE + at)[0]
                     for r in range(rows) for lv, at in PART_VALUE_OFFSETS.items()
                     if bundle.data[base + r * PART_UNLOCK_STRIDE
                                    + PART_TYPE_OFFSETS[lv]] == 1}
            pending = []
            for w in moves:
                row, level = w["row"], w["level"]
                if (not 0 <= row < rows
                        or PART_VALUE_OFFSETS.get(level) != w["offset"]
                        or PART_TYPE_OFFSETS.get(level) != w["type_offset"]
                        or (row, level) in thresholds):
                    raise PatchRefused(
                        f"This seed moves a condition into part-unlock row {row} "
                        f"level {level} at 0x{w['type_offset']:X}/0x{w['offset']:X}; "
                        f"{name} holds {rows} rows, this installer knows levels "
                        "1-3, and a slot takes one write. Nothing was written.")
                record = base + row * PART_UNLOCK_STRIDE
                ident = struct.unpack_from("<I", bundle.data, record)[0]
                tag = bundle.data[record + w["type_offset"]]
                was = struct.unpack_from("<I", bundle.data, record + w["offset"])[0]
                if ident != w["id"] or tag != w["was_type"] or was != w["was"]:
                    raise PatchRefused(
                        f"Part-unlock row {row} is id {ident}, level {level} "
                        f"condition type {tag} value 0x{was:08X} in {name}; this "
                        f"seed expected id {w['id']}, type {w['was_type']}, value "
                        f"0x{w['was']:08X}. Nothing was written.")
                kind, value = w["type"], w["value"]
                ok = (kind in PART_CONDITION_TYPES and 0 <= value <= 0xFFFFFFFF
                      and (kind != 1 or value in shops)
                      and (kind not in PART_COUNTER_TYPES
                           or 1 <= value >> 16 <= 5))      # stages 1-5
                if not ok:
                    raise PatchRefused(
                        f"This seed gives part-unlock row {row} level {level} "
                        f"condition type {kind} value 0x{value:08X}, which is not "
                        "an always, a shop the table names, or a counter of "
                        "stage 1-5. Nothing was written.")
                pending.append((record, w))
            for record, w in pending:
                bundle.data[record + w["type_offset"]] = w["type"]
                struct.pack_into("<I", bundle.data, record + w["offset"], w["value"])

    offers = payload.get("showcase_offers") or {}
    offer_writes = offers.get("writes") or []
    if offer_writes:
        _section_matches(offers, OFFER_SECTION, OFFER_STRIDE, "showcase offer")
        if (offers.get("reward_kind_offset") != OFFER_REWARD_KIND
                or offers.get("reward_kind") != OFFER_REWARD_PERF):
            raise PatchRefused(
                "This seed rewrites showcase-offer rewards of another kind or at "
                f"another place than performance categories at +0x{OFFER_REWARD_KIND:X}. "
                "Nothing was written.")
        for base, rows in bundle.tables(OFFER_SECTION, OFFER_STRIDE,
                                        "showcase offer"):
            def cells() -> list[int]:
                return sorted(bundle.data[base + r * OFFER_STRIDE + o]
                              for r in range(rows)
                              if bundle.data[base + r * OFFER_STRIDE
                                             + OFFER_REWARD_KIND] == OFFER_REWARD_PERF
                              for o in OFFER_REWARD_IDS)
            before = cells()
            pending = []
            for w in offer_writes:
                row, offset = w["row"], w["offset"]
                at = base + row * OFFER_STRIDE + offset
                if (not 0 <= row < rows or offset not in OFFER_REWARD_IDS
                        or bundle.data[base + row * OFFER_STRIDE
                                       + OFFER_REWARD_KIND] != OFFER_REWARD_PERF
                        or bundle.data[at] != w["was"]
                        or not 1 <= w["value"] < OFFER_EMPTY):
                    raise PatchRefused(
                        f"Showcase offer row {row} +0x{offset:X} is not the "
                        f"performance category {w['was']} this seed expected in "
                        f"{name}. Nothing was written.")
                pending.append((at, w["value"]))
            for at, value in pending:
                bundle.data[at] = value
            if cells() != before:
                raise PatchRefused(
                    "This seed's outrun performance categories are not a reordering of the ones "
                    f"{name} ships. Nothing was written.")

    out = bytes(bundle.data)
    if len(out) != len(source):
        raise PatchRefused(
            f"{name} changed length ({len(source):,} -> {len(out):,}). That is "
            "a defect in this installer, not in your game. Nothing was written.")

    report = [f"{name}: {len(writes)} race(s) re-tiered, {moved} of them moved; "
              f"{len(out):,} bytes, unchanged in length."]
    if retuned:
        report.append(f"   {len(retuned)} race(s) had their opponent difficulty "
                      f"put back in step with their new stage "
                      f"({len(opponent_writes)} slot(s)).")
    report.extend("   " + line for line in goals)
    report.extend("   " + line for line in car_lines)
    if part_writes:
        report.append(f"   {len(part_writes)} part-unlock threshold(s) retuned to "
                      f"this seed's stage win counts.")
    if moves:
        report.append(f"   {len(moves)} part-unlock condition(s) moved between "
                      f"part levels.")
    if offer_writes:
        report.append(f"   {len(offer_writes)} outrun performance category id(s) reordered.")
    report.extend("   " + line for line in payout_lines)
    return out, report


def read_bundle(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise PatchRefused(f"Could not read {path}: {error}") from error

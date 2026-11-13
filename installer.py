from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import subprocess
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from .bundle import (NO_LOCATION, UNLOCK_SUFFIX, UNLOCK_TABLE_VERSION, PatchRefused, apply_patch, read_bundle,
                     unlock_file_bytes)
from .gamedata import load_json


logger = logging.getLogger("Need for Speed Underground 2")


class InstallRefused(Exception):
    pass


EXE_NAME = "SPEED2.EXE"
EXE_SHA256 = "f9dd86c054878ce6276beb07c1fd61874f7a1e4bf1f241b084c65b73e24168a7"
EXE_SIZE = 4_800_512
# Every address the mod uses is valid for this build alone; a Large Address Aware patch changes only these PE fields.
PE_OFFSET_FIELD = 0x3C
COFF_CHARACTERISTICS = 0x16
OPTIONAL_CHECKSUM = 0x58
LARGE_ADDRESS_AWARE = 0x0020
EXE_RETAIL_CHECKSUM = 0x214D4C48

# Win32: the game is 32-bit, and a Win64 loader silently ignores every .asi. MIT: its notice ships beside it.
LOADER_DLL = "dinput8.dll"
LOADER_TAG = "v9.7.4"
LOADER_URL = ("https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/"
              f"download/{LOADER_TAG}/Ultimate-ASI-Loader-NoPDB.zip")
LOADER_ZIP_SHA256 = "14b3a1ad018899571ac9aa01482977f3c6d49e6cba99f552d01c5acacd1315e1"
LOADER_LICENSE_URL = ("https://raw.githubusercontent.com/ThirteenAG/"
                      f"Ultimate-ASI-Loader/{LOADER_TAG}/license")
LOADER_LICENSE_PATH = "NFSU2-AP-Licenses/Ultimate-ASI-Loader-license.txt"

# The mod reads its ini from its own folder under the name baked into it.
ASI_NAME = "nfsu2_ap.asi"
INI_NAME = "nfsu2_ap.ini"
SCRIPTS_DIR = "scripts"

BUNDLE_DIR = "GLOBAL"
BUNDLE_STEM = "GLOBALB"
SEED_STEM = BUNDLE_STEM + "_AP_"
BUNDLE_SUFFIXES = (".LZC", ".BUN")
# The engine strncpy's the per-seed bundle path to this length.
INI_PATH_LIMIT = 58

MAX_DOWNLOAD = 16 * 1024 * 1024
TIMEOUT = 30
USER_AGENT = "nfsu2-apworld-installer"


# Installs differ in the case of SPEED2.EXE and GLOBALB.BUN.
def resolve_child(parent: Path, name: str) -> Path | None:
    direct = parent / name
    if direct.exists():
        return direct
    if not parent.is_dir():
        return None
    folded = name.lower()
    for child in parent.iterdir():
        if child.name.lower() == folded:
            return child
    return None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def laa_neutral_bytes(data: bytes) -> bytes:
    if len(data) != EXE_SIZE:
        return data
    pe = int.from_bytes(data[PE_OFFSET_FIELD:PE_OFFSET_FIELD + 4], "little")
    if pe + OPTIONAL_CHECKSUM + 4 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        return data
    out = bytearray(data)
    chars_at = pe + COFF_CHARACTERISTICS
    chars = int.from_bytes(out[chars_at:chars_at + 2], "little")
    out[chars_at:chars_at + 2] = (chars & ~LARGE_ADDRESS_AWARE).to_bytes(2, "little")
    checksum_at = pe + OPTIONAL_CHECKSUM
    out[checksum_at:checksum_at + 4] = EXE_RETAIL_CHECKSUM.to_bytes(4, "little")
    return bytes(out)


def verify_exe(game_dir: Path) -> None:
    exe = resolve_child(game_dir, EXE_NAME)
    if exe is None:
        raise InstallRefused(
            f"No {EXE_NAME} in {game_dir}.\n"
            "Point the installer at the folder that holds the game executable.")
    found = _sha256_file(exe)
    if found == EXE_SHA256:
        return
    if sha256_hex(laa_neutral_bytes(exe.read_bytes())) == EXE_SHA256:
        logger.info("%s is the retail build made Large Address Aware; accepted.", exe)
        return
    raise InstallRefused(
            f"{exe} is not the build this mod was made for, so nothing was "
            f"installed.\n"
            f"  expected  {EXE_SHA256}  ({EXE_SIZE:,} bytes, 2005-03-09)\n"
            f"  found     {found}  ({exe.stat().st_size:,} bytes)\n"
            "Every address the mod uses is valid for the expected build only. "
            "A different release, a no-CD patch or another mod's exe edit all "
            "produce this, and installing anyway would write to whatever "
            "happens to live at those addresses.")


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = response.read(MAX_DOWNLOAD + 1)
    except (OSError, urllib.error.URLError) as error:
        raise InstallRefused(
            f"Could not download {url}\n"
            f"  {error}\n"
            "Nothing was installed. Check your connection and run this again; "
            "if the loader and the mod are already in place this step is not "
            "needed at all.") from error
    if len(data) > MAX_DOWNLOAD:
        raise InstallRefused(f"{url} is larger than expected; nothing was installed.")
    return data


def download(url: str, sha256: str) -> bytes:
    data = _get(url)
    if sha256_hex(data) != sha256:
        raise InstallRefused(
            f"{url} failed its integrity check, so nothing was installed.\n"
            f"  expected {sha256}\n  got      {sha256_hex(data)}")
    return data


def _ini_line(key: str, value: str) -> str:
    return f"{key} = {value}\n"


# A line edit: the shipped ini's comments and the player's own keys survive.
def render_ini(existing: str, values: dict[str, str]) -> str:
    lines = existing.splitlines(keepends=True) if existing else []
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"

    out: list[str] = []
    written: set[str] = set()
    section = ""
    end_of_ap = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if section == "ap":
                end_of_ap = len(out)
            section = stripped[1:-1].strip().lower()
        elif section == "ap" and "=" in stripped and not stripped.startswith((";", "#")):
            key = stripped.split("=", 1)[0].strip().lower()
            if key in values:
                out.append(_ini_line(key, values[key]))
                written.add(key)
                continue
        out.append(line)

    missing = [_ini_line(k, v) for k, v in values.items() if k not in written]
    if not missing:
        return "".join(out)
    if section != "ap" and end_of_ap is None:
        return "".join(out) + ("\n" if out else "") + "[ap]\n" + "".join(missing)
    at = len(out) if end_of_ap is None else end_of_ap
    return "".join(out[:at]) + "".join(missing) + "".join(out[at:])


# The mod redirects each bundle name the install ships, so each gets this seed's copy.
def bundle_keys(game_dir: Path, output_name: str) -> dict[str, str]:
    folder = resolve_child(game_dir, BUNDLE_DIR)
    if folder is None:
        raise InstallRefused(
            f"No {BUNDLE_DIR} folder in {game_dir}, so this is not a game "
            "install. Nothing was written.")
    keys = {}
    for suffix, key in zip(BUNDLE_SUFFIXES, ("globalb_lzc", "globalb")):
        if resolve_child(folder, BUNDLE_STEM + suffix) is None:
            continue
        value = f"{BUNDLE_DIR}\\{output_name}{suffix}"
        if len(value) > INI_PATH_LIMIT:
            raise InstallRefused(
                f"{value} is {len(value)} bytes, past the engine's "
                f"{INI_PATH_LIMIT}-byte bound; nothing was written.")
        keys[key] = value
    if not keys:
        raise InstallRefused(
            f"Neither {BUNDLE_STEM}.LZC nor {BUNDLE_STEM}.BUN is in "
            f"{folder}. Nothing was written.")
    return keys


# The mod's bundle paths are relative to the game folder.
def launch_game(game_dir: Path) -> None:
    exe = resolve_child(game_dir, EXE_NAME)
    if exe is None:
        raise InstallRefused(f"No {EXE_NAME} in {game_dir}, so there is nothing "
                             "to start.")
    try:
        subprocess.Popen([str(exe)], cwd=str(game_dir), close_fds=True)
    except OSError as error:
        raise InstallRefused(
            f"Could not start {exe}:\n  {error}\n\n"
            "The install is set up correctly - only starting it failed, so "
            "running the game yourself will work.") from error


def read_patch(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("archipelago.json"))
            payload = json.loads(archive.read("patch.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
        raise InstallRefused(f"{path} is not a readable .apnfsu2 ({error}).") from error
    try:
        return {
            "server": manifest.get("server") or "",
            "slot": manifest["player_name"],
            "seed": payload["seed_hash"],
            "output_name": payload["bundle"]["output_name"],
            "unlock_table": payload["unlock_table"],
            "payload": payload,
        }
    except KeyError as error:
        raise InstallRefused(
            f"{path} is missing {error}, so it was generated by a world too "
            "old or too new for this installer.") from error


PARTIAL_SUFFIX = ".partial"

def write_file(path: Path, data: bytes, *, keep_existing: bool) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if keep_existing:
        # Other mods use the same loader: overwriting it breaks their configuration.
        try:
            with path.open("xb") as handle:
                handle.write(data)
        except FileExistsError:
            return False
        return True
    try:
        if path.stat().st_size == len(data) and path.read_bytes() == data:
            return False
    except FileNotFoundError:
        pass
    partial = path.with_name(path.name + PARTIAL_SUFFIX)
    try:
        with partial.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(partial, path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return True


def _build_bundles(folder: Path, bundles: dict[str, str], payload: dict[str, Any],
                   writes: list[tuple[Path, bytes, bool]]) -> None:
    for _, value in sorted(bundles.items()):
        leaf = value.split("\\", 1)[1]
        suffix = Path(leaf).suffix
        source = resolve_child(folder, BUNDLE_STEM + suffix)
        if source is None:
            raise InstallRefused(
                f"{BUNDLE_STEM}{suffix} is not in {folder}, so this seed's "
                f"{leaf} cannot be built. Nothing was written.")
        try:
            patched, lines = apply_patch(
                read_bundle(source), payload, name=source.name)
        except PatchRefused as error:
            raise InstallRefused(str(error)) from error
        writes.append((folder / leaf, patched, False))
        logger.info("%s prepared from %s.", leaf, source.name)
        # Spoilers: DEBUG only.
        for line in lines:
            logger.debug("  %s", line.strip())


# On the bundle's stem: the mod derives this file's name from the bundle path.
def _write_unlock_table(folder: Path, output_name: str, table: dict[str, Any],
                        writes: list[tuple[Path, bytes, bool]]) -> str:
    if table.get("version") != UNLOCK_TABLE_VERSION:
        raise InstallRefused(
            f"This seed's unlock table is format version "
            f"{table.get('version')!r} and this installer writes version {UNLOCK_TABLE_VERSION}. "
            "Nothing was written.")
    rows = [tuple(row) for row in table["rows"]]
    if not rows:
        raise InstallRefused(
            "This seed's unlock table has no rows, so no item could open any "
            "race and every race would stay parked forever. Nothing was "
            "written.")
    leaf = output_name + UNLOCK_SUFFIX
    labels = [(int(o), str(i), str(p or ""))
              for o, i, p in table.get("labels") or []]
    # The mod refuses a file without race names.
    races = [(int(r), NO_LOCATION if o is None else int(o), str(n)) for r, o, n in table.get("races") or []]
    if [r for r, _, _ in races] != [r for r, _ in rows]:
        raise InstallRefused(
            "This seed's patch carries no race names for its unlock rows (or "
            "they do not match), so the mod could not send a single race "
            "check. Regenerate the seed with this apworld. Nothing was "
            "written.")
    ungated = [(int(r), int(o), str(n)) for r, o, n in table.get("ungated") or []]
    try:
        blob = unlock_file_bytes(rows, labels, races, ungated)
    except ValueError as error:
        raise InstallRefused(
            f"This seed's ungated race names are malformed ({error}). "
            "Regenerate the seed with this apworld. Nothing was written.")
    writes.append((folder / leaf, blob, False))
    logger.info("%s prepared.", leaf)
    logger.debug("  %d gated race(s), %d distinct unlock item(s), %d race "
                 "name(s), %d shop label(s), %d ungated race(s).", len(rows),
                 len(set(o for _, o in rows)), len(races), len(labels),
                 len(ungated))
    return leaf


def install(game_dir: Path, patch_path: Path | None = None) -> list[str]:
    verify_exe(game_dir)
    seed = read_patch(patch_path) if patch_path is not None else None
    logger.info("%s in %s matches the supported build.", EXE_NAME, game_dir)
    problems: list[str] = []

    # Prepared in memory first: a refusal leaves the install untouched.
    writes: list[tuple[Path, bytes, bool]] = []

    if (loader := resolve_child(game_dir, LOADER_DLL)) is not None:
        logger.info("ASI loader already present (%s); left alone.", loader.name)
    else:
        archive = download(LOADER_URL, LOADER_ZIP_SHA256)
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            writes.append((game_dir / LOADER_DLL, zf.read(LOADER_DLL), True))
        writes.append((game_dir / LOADER_LICENSE_PATH, _get(LOADER_LICENSE_URL), True))
        logger.info("Installing the ASI loader (%s %s) with its MIT notice.",
                    LOADER_DLL, LOADER_TAG)

    mod = load_json("mod_manifest")
    asi = game_dir / SCRIPTS_DIR / ASI_NAME
    if not mod.get("url") or not mod.get("sha256"):
        if asi.exists():
            logger.info("Archipelago mod present at %s.", asi)
        else:
            # Without the mod the game runs vanilla and looks like a working seed: the caller must not start it.
            where = (f" from https://github.com/{mod['repo']}/releases"
                     if mod.get("repo") else "")
            problems.append(
                f"The Archipelago mod is not installed.\n\nPut {ASI_NAME}{where} at\n"
                f"    {asi}\nand apply your patch again.")
            logger.warning("Archipelago mod missing at %s.", asi)
    elif asi.exists() and _sha256_file(asi) == mod["sha256"]:
        logger.info("Archipelago mod %s already installed.", mod.get("version", "?"))
    else:
        writes.append((asi, download(mod["url"], mod["sha256"]), False))
        logger.info("Installing Archipelago mod %s.", mod.get("version", "?"))

    if seed is not None:
        values = {"slot": seed["slot"]}
        if seed["server"]:
            values["host"] = seed["server"]
        ini = game_dir / SCRIPTS_DIR / INI_NAME
        existing = ini.read_text(encoding="utf-8") if ini.exists() else ""
        rendered = render_ini(existing, values)
        if rendered != existing:
            writes.append((ini, rendered.encode("utf-8"), False))
        bundles = bundle_keys(game_dir, seed["output_name"])
        logger.info("%s: slot %s, server %s; seed %s, %s", INI_NAME, seed["slot"],
                    seed["server"] or "(unset)", seed["seed"],
                    ", ".join(v for _, v in sorted(bundles.items())))
        folder = resolve_child(game_dir, BUNDLE_DIR)
        _build_bundles(folder, bundles, seed["payload"], writes)
        _write_unlock_table(folder, seed["output_name"],
                            seed["unlock_table"], writes)
    else:
        logger.info("No patch given, so %s was left alone.", INI_NAME)

    for path, data, keep_existing in writes:
        if write_file(path, data, keep_existing=keep_existing):
            logger.info("Wrote %s.", path)
        else:
            logger.info("%s already up to date.", path)
    return problems

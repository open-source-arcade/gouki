"""Where the ROMs are, and how a ROM set is laid out.

Resolution is BY CONTENT, never a hardcoded path: these repos have been
renamed and regrouped more than once and every hardcoded path broke.

    GOUKI_ROMS=/path/to/roms   overrides the search entirely.
"""
import json
import os
from pathlib import Path

from cps2.gamepack import GamePack, repo_root

# A directory is the ROM repo if it holds BOTH of these. Requiring two makes
# a stray directory holding one unrelated zip fail to match.
_MARKERS = ("vsavj.zip", "sfa3.zip")
_ROMS_JSON_MARKER = Path("cps2rom") / "roms.json"


def _candidate_dirs() -> list[Path]:
    seen, out = set(), []
    bases = [repo_root().parent, Path.home() / "dev", Path.home() / "dev" / "anita"]
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            candidate = child / "roms"
            if candidate.is_dir() and candidate not in seen:
                seen.add(candidate)
                out.append(candidate)
    return out


def find_rom_repo() -> Path:
    override = os.environ.get("GOUKI_ROMS")
    if override:
        path = Path(override)
        if not path.is_dir():
            raise FileNotFoundError(f"GOUKI_ROMS={override} is not a directory")
        return path
    for candidate in _candidate_dirs():
        if all((candidate / marker).exists() for marker in _MARKERS):
            return candidate
    raise FileNotFoundError(
        "could not locate a ROM directory containing " + " and ".join(_MARKERS) +
        ". Set GOUKI_ROMS to point at one."
    )


def rom_zip(pack: GamePack) -> Path:
    path = find_rom_repo() / pack.get("rom.zip")
    if not path.exists():
        raise FileNotFoundError(f"{pack.id}: {path} not found")
    return path


def find_roms_json() -> Path:
    """mbdcps2's roms.json -- the authoritative CPS2 ROM-set layout."""
    override = os.environ.get("GOUKI_ROMS_JSON")
    if override:
        path = Path(override)
        if not path.is_file():
            raise FileNotFoundError(f"GOUKI_ROMS_JSON={override} is not a file")
        return path
    bases = [Path.home() / "dev", Path.home() / "dev" / "anita"]
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            candidate = child / _ROMS_JSON_MARKER
            if candidate.exists():
                return candidate
    raise FileNotFoundError(
        "could not locate mbdcps2's cps2rom/roms.json. "
        "Set GOUKI_ROMS_JSON to point at it."
    )


def region_map(pack: GamePack) -> dict:
    with find_roms_json().open() as fh:
        data = json.load(fh)
    set_name = pack.get("rom.set")
    if set_name not in data:
        raise KeyError(f"roms.json has no ROM set named {set_name!r}")
    return data[set_name]


def part_offsets(pack: GamePack) -> dict[str, int]:
    """filename -> base offset in the concatenated maincpu image."""
    ops = region_map(pack)["maincpu"]["operations"]
    return {o["filename"]: o["offset"] for o in ops if o["type"] == "load"}

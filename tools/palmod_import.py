#!/usr/bin/env python3
"""CLI: dump a PalMod title's palette definitions as gouki source JSON.

    python3 tools/palmod_import.py --game sfa3
        writes games/sfa3/sources/palmod-sfa3.json

    python3 tools/palmod_import.py --game sfa3 --check
        re-parses the PalMod header and diffs the result against the
        already-committed games/sfa3/sources/palmod-sfa3.json, exiting 1 on
        any difference (other than the `_generator` provenance string).

Stdlib only. Reads (read-only) a PalMod checkout located by
`cps2.palmod.find_palmod()` (honouring `GOUKI_PALMOD`); never writes
anything under it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import palmod  # noqa: E402
from cps2.palmod_schema import build_game_record  # noqa: E402

# game code -> (DEF header filename, game header filename, full display
# title), for titles whose filenames don't follow the `<CODE>_A_DEF.h` /
# `Game_<CODE>_A.h` convention, or whose sCoreGameData friendly_name is a
# short console label rather than the full title.
_GAME_HEADERS = {
    "sfa3": ("SFA3_A_DEF.h", "Game_SFA3_A.h", "Street Fighter Alpha 3"),
    "vsav": ("VSAV_A_DEF.h", "Game_VSAV_A.h", "Vampire Savior"),
}

# Title-specific rom/color notes that cannot be derived from the PalMod
# headers alone (e.g. the exact MAME ROM_LOAD base address). Only present
# for titles where a human has verified them; `build_game_record` falls
# back to a generic, schema-level note otherwise.
_ROM_NOTES = {
    "sfa3": {
        "offset_note": (
            "nPaletteOffset values are relative to the START of the primary "
            "ROM file loaded standalone.  For a MAME concatenated maincpu "
            "image, add the file's ROM_LOAD base (0x300000 for sz3.09c) AND "
            "un-byteswap: the raw sz3.09c file equals the maincpu image "
            "region byte-swapped per 16-bit word (ROM_LOAD16_WORD_SWAP).  "
            "rom_offset_shift is ADDED to every nPaletteOffset for that "
            "CRC variant; a per-unit nROMShift (units[].rom_shift) is added "
            "on top of that (all zero for SFA3)."
        ),
        "color_note": (
            "ColMode COLMODE_RGB444_BE: PalMod reads each colour as a raw "
            "host-order (little-endian) uint16 out of the standalone ROM "
            "file, then decodes nibbles as 0xBRGB -- [15:12] brightness/"
            "alpha, [11:8] red, [7:4] green, [3:0] blue.  'BE' names the "
            "nibble order (red high), NOT the file byte order.  Equivalent: "
            "read the un-byteswapped maincpu image as big-endian uint16."
        ),
    },
}


def _headers_for(game: str) -> tuple[str, str, str | None]:
    if game in _GAME_HEADERS:
        return _GAME_HEADERS[game]
    code = game.upper()
    return f"{code}_A_DEF.h", f"Game_{code}_A.h", None


def _output_path(game: str) -> Path:
    return REPO_ROOT / "games" / game / "sources" / f"palmod-{game}.json"


def build(game: str) -> dict:
    palmod_root = palmod.find_palmod()
    game_dir = palmod_root / "palmod" / "Game"
    def_name, hdr_name, display_name = _headers_for(game)
    notes = _ROM_NOTES.get(game, {})
    return build_game_record(
        game_dir / def_name,
        game_dir / hdr_name,
        palmod_root,
        display_name=display_name,
        offset_note=notes.get("offset_note"),
        color_note=notes.get("color_note"),
    )


def _diff(generated, committed, path: str = "$") -> list[str]:
    """Minimal structural diff. Ignores dict key order and the
    `_generator` provenance string (an implementation detail of which tool
    produced the file, not data the reader could disagree about)."""
    diffs: list[str] = []
    if isinstance(generated, dict) and isinstance(committed, dict):
        for k in sorted(set(generated) | set(committed)):
            if k == "_generator":
                continue
            if k not in generated:
                diffs.append(f"{path}.{k}: missing in generated output")
            elif k not in committed:
                diffs.append(f"{path}.{k}: missing in committed file")
            else:
                diffs.extend(_diff(generated[k], committed[k], f"{path}.{k}"))
    elif isinstance(generated, list) and isinstance(committed, list):
        if len(generated) != len(committed):
            diffs.append(
                f"{path}: length {len(generated)} (generated) != "
                f"{len(committed)} (committed)"
            )
        for i, (x, y) in enumerate(zip(generated, committed)):
            diffs.extend(_diff(x, y, f"{path}[{i}]"))
    else:
        if generated != committed:
            diffs.append(f"{path}: {generated!r} (generated) != {committed!r} (committed)")
    return diffs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", required=True, help="game code, e.g. sfa3, vsav")
    ap.add_argument(
        "--check",
        action="store_true",
        help="re-parse and diff against the committed JSON instead of writing",
    )
    args = ap.parse_args(argv)

    record = build(args.game)
    out_path = _output_path(args.game)

    if args.check:
        if not out_path.is_file():
            print(f"{args.game}: no committed file at {out_path}", file=sys.stderr)
            return 1
        committed = json.loads(out_path.read_text())
        # Round-trip the freshly generated record through JSON so its typing
        # (tuple->list, etc.) lines up exactly with what json.load produced
        # for the committed file before diffing.
        generated = json.loads(json.dumps(record))
        diffs = _diff(generated, committed)
        if diffs:
            print(f"{args.game}: DIFFERS from {out_path} ({len(diffs)} difference(s)):")
            for d in diffs[:50]:
                print(f"  {d}")
            if len(diffs) > 50:
                print(f"  ... and {len(diffs) - 50} more")
            return 1
        total = record["derived"]["totals"]["palette_entries_reachable_from_tree"]
        print(f"{args.game}: matches committed {out_path} ({total} entries)")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=1))
    t = record["derived"]["totals"]
    print(f"wrote {out_path}")
    print(f"palette entries reachable from tree : {t['palette_entries_reachable_from_tree']}")
    print(f"palette arrays referenced by tree    : {t['palette_arrays_referenced_by_tree']}")
    print(f"unit count                           : {t['unit_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

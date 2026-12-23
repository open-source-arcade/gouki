"""Legacy PalMod-JSON schema builder, layered on top of `cps2.palmod`.

`cps2.palmod` is the required reader interface for task 6: `PaletteEntry`,
`find_palmod()`, `parse_def()`, and the six hazard handlers -- nothing in
it depends on anything outside a single `*_A_DEF.h` header (plus its
sibling `ImgIdDef.h` for sprite-id resolution).

This module is a second, strictly additive layer used only by
`tools/palmod_import.py`. It also reads the companion `Game_<CODE>_A.h`
header (arcade class body, CRC/ROM revision table, `sCoreGameData`) to
reproduce the fuller record `games/sfa3/sources/palmod-sfa3.json` already
carries: `game`, `rom`, `other_builds`, `cps2_sprite_enum`, `units`,
`palettes`, `derived`. `cps2.palmod.parse_def` never needs any of this.

Stdlib only. Depends on `cps2.palmod`'s private text-parsing helpers
(brace/comma splitting, offset evaluation, dead-`#ifdef` stripping, the
unit-tree walk) rather than duplicating them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

from cps2.palmod import (
    _load,
    _load_sprite_enum,
    _match_brace,
    _parse_string,
    _split_fields,
    _split_groups,
    _walk_units,
    parse_int_expr,
    strip_dead_ifdefs,
)


# --------------------------------------------------------------------------
# Game_*.h : game identity / ROM revisions / file-loading rules
# --------------------------------------------------------------------------
def _parse_class_blocks(src: str):
    """Return [(class_name, body)] for `class X : ... { ... };` blocks."""
    out = []
    for m in re.finditer(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)\s*:[^{;]*\{", src):
        open_idx = m.end() - 1
        end = _match_brace(src, open_idx)
        out.append((m.group(1), src[open_idx + 1 : end - 1]))
    return out


def _parse_crc_table(body: str):
    """Scoped to one class body (hazard 5: `m_rgCRC32Data` can repeat once
    per class/ROM-revision in the same header)."""
    m = re.search(r"std::vector<sCRC32ValueSet>\s+\w+\s*=\s*\{", body)
    if not m:
        return []
    end = _match_brace(body, m.end() - 1)
    rows = []
    for g in _split_groups(body[m.end() : end - 1]):
        f = _split_fields(g)
        if not f or _parse_string(f[0]) is None:
            continue
        shift_expr = f[3].strip() if len(f) > 3 else "0"
        crc = parse_int_expr(f[2]) if len(f) > 2 else None
        rows.append(
            {
                "friendly_name": _parse_string(f[0]),
                "rom_file": _parse_string(f[1]) if len(f) > 1 else None,
                "crc32": crc,
                "crc32_hex": ("0x%08x" % crc) if crc is not None else None,
                "rom_offset_shift": parse_int_expr(shift_expr) or 0,
                "rom_offset_shift_expr": shift_expr,
            }
        )
    return rows


def _parse_file_rules(body: str):
    m = re.search(r"const\s+sDirectoryLoadingData\s+\w+\s*=\s*\{", body)
    if not m:
        return [], "Sequential"
    end = _match_brace(body, m.end() - 1)
    fields = _split_fields(body[m.end() : end - 1])
    rules = []
    read_type = "Sequential"
    if fields:
        inner = fields[0].strip()
        if inner.startswith("{"):
            inner = inner[1 : inner.rfind("}")]
        for g in _split_groups(inner):
            f = _split_fields(g)
            rules.append(
                {
                    "file": _parse_string(f[0]) if f else None,
                    "expected_size": parse_int_expr(f[1]) if len(f) > 1 else None,
                }
            )
    for fld in fields[1:]:
        mm = re.search(r"FileReadType::(\w+)", fld)
        if mm:
            read_type = mm.group(1)
    return rules, read_type


def _parse_core_game_data(body: str):
    m = re.search(r"const\s+sCoreGameData\s+\w+\s*=?\s*\{", body)
    if not m:
        return None
    end = _match_brace(body, m.end() - 1)
    f = _split_fields(body[m.end() : end - 1])

    def g(i):
        return f[i].strip() if i < len(f) else None

    return {
        "friendly_name": _parse_string(g(0)),
        "game_id": g(1),
        "img_section": g(2),
        "img_ids_symbol": g(3),
        "create_pal_options": g(4),
        "display_style": g(5),
        "button_labels": g(6),
        "alpha_mode": g(7),
        "color_mode": g(8),
        "units_symbol": g(11),
        "extra_filename": _parse_string(g(13)),
        "declared_palette_count": parse_int_expr(g(14)),
        "lowest_known_palette_location": parse_int_expr(g(15)),
        "lowest_known_palette_location_expr": g(15),
    }


def _game_stem(def_path: Path) -> str:
    """`SFA3_A_DEF.h` -> `SFA3_A`; `VSAV_A_DEF.h` -> `VSAV_A`."""
    stem = def_path.stem
    if stem.upper().endswith("_DEF"):
        stem = stem[: -len("_DEF")]
    return stem


def build_game_record(
    def_path: Path,
    game_header_path: Path,
    palmod_root: Path,
    unit_filter: Optional[Callable[[str], bool]] = None,
    display_name: Optional[str] = None,
    offset_note: Optional[str] = None,
    color_note: Optional[str] = None,
) -> dict:
    """Build the full per-title record: game identity, ROM revisions/file
    rules, the CPS2 sprite enum, the unit/collection tree, every palette
    entry, and derived per-character summaries.

    This is the schema `games/sfa3/sources/palmod-sfa3.json` is written in
    (that file is exactly this function's output for SFA3, from the
    verified reference extraction this module was adapted from). Stdlib
    only; reads only `def_path`, `game_header_path`, and the sibling
    `ImgIdDef.h`.

    `display_name`, if given, overrides `game.name` (the header's
    `sCoreGameData` only carries a short console-friendly label like
    "SFA3 (CPS2)", not the full title -- the caller may know the latter).
    Defaults to that short label.

    `offset_note`/`color_note`, if given, override the generic notes this
    function writes into `rom.offset_note`/`rom.color_note`. Those generic
    notes describe the schema; a caller with title-specific ROM/decode
    knowledge (e.g. the exact MAME ROM_LOAD base, which is not declared in
    either PalMod header and so cannot be derived here) may supply a more
    precise note.
    """
    def_path = Path(def_path)
    game_header_path = Path(game_header_path)
    palmod_root = Path(palmod_root)
    game_dir = def_path.parent

    def_src = _load(def_path)
    def_src, def_dead = strip_dead_ifdefs(def_src, live_symbols=())
    hdr_src = _load(game_header_path)
    hdr_src, hdr_dead = strip_dead_ifdefs(hdr_src, live_symbols=())

    sprite_enum, sprite_by_value = _load_sprite_enum(game_dir)

    entries, unit_records, pal_arrays, pal_order, used_arrays, units_name = _walk_units(
        def_src, def_path.stem, sprite_enum, sprite_by_value, unit_filter
    )

    orphan_arrays = [n for n in pal_order if n not in used_arrays]
    orphan_entries = sum(len(pal_arrays[n]) for n in orphan_arrays)
    total_defined = sum(len(v) for v in pal_arrays.values())

    games = []
    for cls, body in _parse_class_blocks(hdr_src):
        core = _parse_core_game_data(body)
        if not core:
            continue
        rules, read_type = _parse_file_rules(body)
        games.append(
            {
                "class": cls,
                "core": core,
                "file_rules": rules,
                "file_read_type": read_type,
                "rom_variants": _parse_crc_table(body),
            }
        )
    stem = _game_stem(def_path)
    arcade_class = f"CGame_{stem}"
    arcade = next((g for g in games if g["class"] == arcade_class), games[0] if games else None)
    if arcade is None:
        raise ValueError(f"no sCoreGameData found in {game_header_path}")

    # ---- derived, per character -------------------------------------
    derived_per_char: dict[str, dict] = {}
    for e in entries:
        d = derived_per_char.setdefault(
            e.character,
            {
                "entry_count": 0,
                "min_file_offset": None,
                "max_file_offset": None,
                "max_end_offset": None,
                "groups": [],
                "_spans": [],
                "sprites_used": set(),
            },
        )
        d["entry_count"] += 1
        s, en = e.file_offset, e.end_offset
        if s is not None:
            d["min_file_offset"] = s if d["min_file_offset"] is None else min(d["min_file_offset"], s)
            d["max_file_offset"] = s if d["max_file_offset"] is None else max(d["max_file_offset"], s)
        if en is not None:
            d["max_end_offset"] = en if d["max_end_offset"] is None else max(d["max_end_offset"], en)
        if s is not None and en is not None:
            d["_spans"].append((s, en))
        if e.has_sprite:
            d["sprites_used"].add(e.image_set)
        if e.group not in d["groups"]:
            d["groups"].append(e.group)

    for name, d in derived_per_char.items():
        spans = sorted(d.pop("_spans"))
        contiguous = True
        gaps = []
        for i in range(1, len(spans)):
            prev_end = spans[i - 1][1]
            cur_start = spans[i][0]
            if cur_start != prev_end:
                contiguous = False
                gaps.append(
                    {
                        "after": "0x%x" % prev_end,
                        "next": "0x%x" % cur_start,
                        "delta": cur_start - prev_end,
                    }
                )
        d["offsets_contiguous"] = contiguous
        d["gap_count"] = len(gaps)
        d["gaps"] = gaps[:64]
        d["min_file_offset_hex"] = (
            "0x%x" % d["min_file_offset"] if d["min_file_offset"] is not None else None
        )
        d["max_file_offset_hex"] = (
            "0x%x" % d["max_file_offset"] if d["max_file_offset"] is not None else None
        )
        d["sprites_used"] = sorted(d["sprites_used"])

    all_starts = [e.file_offset for e in entries if e.file_offset is not None]
    all_ends = [e.end_offset for e in entries if e.end_offset is not None]

    record = {
        "_generator": "cps2/palmod_schema.py:build_game_record",
        "_source": {
            "palmod_root": str(palmod_root),
            "def_header": str(def_path.relative_to(palmod_root)),
            "game_header": str(game_header_path.relative_to(palmod_root)),
            "img_id_header": str((game_dir / "ImgIdDef.h").relative_to(palmod_root)),
            "dead_ifdef_blocks_dropped": {
                def_path.name: sorted(set(def_dead)),
                game_header_path.name: sorted(set(hdr_dead)),
            },
        },
        "game": {
            "name": display_name if display_name is not None else arcade["core"]["friendly_name"],
            "palmod_game_id": arcade["core"]["game_id"],
            "friendly_name": arcade["core"]["friendly_name"],
            "hardware": "CPS2",
            "img_section": arcade["core"]["img_section"],
            "img_ids_symbol": arcade["core"]["img_ids_symbol"],
            "color_mode": arcade["core"]["color_mode"],
            "alpha_mode": arcade["core"]["alpha_mode"],
            "bytes_per_color": 2,
            "button_labels": arcade["core"]["button_labels"],
            "extra_filename": arcade["core"]["extra_filename"],
            "declared_palette_count": arcade["core"]["declared_palette_count"],
            "lowest_known_palette_location": arcade["core"]["lowest_known_palette_location"],
            "units_symbol": arcade["core"]["units_symbol"],
        },
        "rom": {
            "file_rules": arcade["file_rules"],
            "file_read_type": arcade["file_read_type"],
            "variants": arcade["rom_variants"],
            "offset_note": offset_note if offset_note is not None else (
                "nPaletteOffset values are relative to the START of the primary "
                "ROM file loaded standalone. rom_offset_shift is ADDED to every "
                "nPaletteOffset for that CRC variant; a per-unit nROMShift "
                "(units[].rom_shift) is added on top of that."
            ),
            "color_note": color_note if color_note is not None else (
                "ColMode/AlphaMode as declared in sCoreGameData; see PalMod's "
                "own PaletteDefs.h for the exact per-mode decode."
            ),
            "bytes_per_color": 2,
        },
        "other_builds": [
            {
                "class": g["class"],
                "friendly_name": g["core"]["friendly_name"],
                "game_id": g["core"]["game_id"],
                "color_mode": g["core"]["color_mode"],
                "file_rules": g["file_rules"],
                "variants": g["rom_variants"],
            }
            for g in games
            if g["class"] != arcade["class"]
        ],
        "cps2_sprite_enum": {
            "enum": "CHARACTERS_CPS2",
            "note": (
                "Flat implicitly-numbered enum shared by every IMGDAT_SECTION_CPS2 "
                "game.  image_set is a direct index into this space; image_index "
                "selects a sub-sprite within it."
            ),
            "member_count": len(sprite_enum),
            "values": {k: v for k, v in sorted(sprite_enum.items(), key=lambda kv: kv[1])},
        },
        "units": unit_records,
        "palettes": [e.__dict__ for e in entries],
        "derived": {
            "per_character": derived_per_char,
            "totals": {
                "palette_entries_reachable_from_tree": len(entries),
                "palette_entries_defined_in_header": total_defined,
                "palette_arrays_defined_in_header": len(pal_arrays),
                "palette_arrays_referenced_by_tree": len(used_arrays),
                "orphan_arrays": orphan_arrays,
                "orphan_entry_count": orphan_entries,
                "unit_count": len(unit_records),
                "character_unit_count": len(
                    [u for u in unit_records if u["character"] not in ("Bonus Palettes", "Stages")]
                ),
                "declared_palette_count_in_source": arcade["core"]["declared_palette_count"],
                "min_file_offset": min(all_starts) if all_starts else None,
                "min_file_offset_hex": "0x%x" % min(all_starts) if all_starts else None,
                "max_end_offset": max(all_ends) if all_ends else None,
                "max_end_offset_hex": "0x%x" % max(all_ends) if all_ends else None,
                "entries_without_sprite": len([e for e in entries if not e.has_sprite]),
                "distinct_byte_lengths": sorted(
                    {e.byte_length for e in entries if e.byte_length is not None}
                ),
            },
        },
    }
    return record

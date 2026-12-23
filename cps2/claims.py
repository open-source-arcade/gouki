"""The claim registry `tools/docs_check.py` resolves docs-check directives
against.

    from cps2 import claims
    claims.REGISTRY["char_id_distinct_nonzero"](game="sfa3")   # -> 26

WHY THIS EXISTS. `tools/control.py` recomputes VSAV's published numbers from
the ROM and fails on drift. Nothing recomputed a *prose* claim from
committed data -- and every error that survived to the final review of the
SFA3 foundation cycle was in a summarising sentence, not a measurement (150
of 151 disassembly listing lines were correct; the prose above them carried
errors under `[ROM]`/`[MEASURED]` tags). `docs/superpowers/specs/
2026-08-07-process-and-documentation-strategy.md` §4 is the contract this
module and `tools/docs_check.py` implement.

THE REGISTRY IS A WHITELIST, NEVER `eval`'d. `tools/docs_check.py` looks
callables up in `REGISTRY` by name and calls them with kwargs parsed via
`ast.literal_eval`; nothing here is reachable from a doc except through this
dict.

`control.py`'s four checks (`view_diff`, `abs_branch_scan`) are NOT
reimplemented here -- they are imported and wrapped, so the two tools cannot
drift apart from each other the way the docs and the ROM once did.
"""
from __future__ import annotations

import functools
import json
from functools import lru_cache
from pathlib import Path

from cps2 import image
from cps2.gamepack import load_pack, repo_root
from tools.control import JSR_ABS_L, abs_branch_scan, view_diff

# ---------------------------------------------------------------------------
# CHAR_ID -- games/<id>/game.toml's [char_id] section, ROM-recomputed
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _char_id_table_values(game: str) -> tuple[int, ...]:
    """The CHAR_ID lookup table's word entries, scanned from `char_id.table_base`
    up to (not including) the `0x4EB9` (`jsr (xxx).L`) terminator.

    This is the exact fix for the bug named in `docs/sfa3/char-id.md`: an
    earlier reproduce script hardcoded the table length (34, not 32) and
    counted the terminator opcode as a table entry. Scanning FOR the
    terminator, rather than trusting a stored count, makes that class of
    error structurally impossible to repeat here.
    """
    pack = load_pack(game)
    base = pack.get("char_id.table_base")
    buf = image.load(pack, "code")
    values: list[int] = []
    limit = 4096   # generous; every known table terminates in single digits of KB
    for k in range(limit):
        word = int.from_bytes(buf[base + k * 2: base + k * 2 + 2], "big")
        if word == JSR_ABS_L:
            return tuple(values)
        values.append(word)
    raise ValueError(
        f"{game}: no 0x4EB9 terminator found within {limit} words of "
        f"char_id.table_base {base:#x} -- the table is longer than expected "
        f"or table_base is wrong; this is not a safe default to paper over"
    )


def char_id_table_length(game: str) -> int:
    """Table length up to (not including) the `4EB9` terminator."""
    return len(_char_id_table_values(game))


def char_id_distinct_nonzero(game: str) -> int:
    """Distinct non-zero values in the CHAR_ID table."""
    values = _char_id_table_values(game)
    return len({v for v in values if v != 0})


# ---------------------------------------------------------------------------
# PalMod -- games/<id>/sources/palmod-<id>.json, committed data
# ---------------------------------------------------------------------------


def _palmod_path(game: str) -> Path:
    return repo_root() / "games" / game / "sources" / f"palmod-{game}.json"


@lru_cache(maxsize=None)
def _palmod_record(game: str) -> dict:
    path = _palmod_path(game)
    if not path.is_file():
        raise FileNotFoundError(
            f"{game}: no committed PalMod source at {path} -- this game has "
            f"no PalMod coverage recorded (absent, not zero); run "
            f"tools/palmod_import.py --game {game} if it should exist"
        )
    return json.loads(path.read_text())


def palmod_entry_count(game: str) -> int:
    """Entries in the committed PalMod JSON."""
    return len(_palmod_record(game)["palettes"])


def palmod_unit_count(game: str) -> int:
    """Distinct characters/units in the committed PalMod JSON (the raw unit
    tree, including non-character units like Bonus Palettes/Stages -- see
    `docs/superpowers/specs/2026-08-07-process-and-documentation-strategy.md`
    §4.1's own example, which subtracts those out at the call site rather
    than here)."""
    units = _palmod_record(game)["units"]
    return len({u["character"] for u in units})


def palette_offset_residues(game: str, modulus: int) -> int:
    """Count of distinct `file_offset % modulus` residues across the
    committed PalMod entries -- the palette-lattice measurement from
    `docs/superpowers/specs/2026-08-06-gouki-cps2-re-tooling-design.md` §8."""
    palettes = _palmod_record(game)["palettes"]
    return len({p["file_offset"] % modulus for p in palettes})


# ---------------------------------------------------------------------------
# cps2/anim.py's decoded animation dataset -- per-frame box ids
# and box-table provenance (docs/sfa3/animation-records.md #7,
# docs/sfa3/disassembly-notes.md #5.7). Imported, not re-derived, same
# reasoning as control.py's checks above: this and cps2/anim.py/
# anim_from_rom.py cannot drift apart from each other.
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _sprite_viewer_tables(game: str) -> tuple:
    from cps2 import anim
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    tables, _ = anim.build_tables(b)
    return tuple(tables)


def sprite_viewer_anim_count(game: str) -> int:
    return sum(len(t["entries"]) for t in _sprite_viewer_tables(game))


def sprite_viewer_frame_count(game: str) -> int:
    return sum(len(e["frames"]) for t in _sprite_viewer_tables(game) for e in t["entries"])


def sprite_viewer_frames_with_atk_id(game: str) -> int:
    return sum(1 for t in _sprite_viewer_tables(game) for e in t["entries"]
               for f in e["frames"] if f["atk"])


def sprite_viewer_frames_with_vuln_id(game: str) -> int:
    return sum(1 for t in _sprite_viewer_tables(game) for e in t["entries"]
               for f in e["frames"] if f["vuln"])


def sprite_viewer_anims_with_atk_frame(game: str) -> int:
    return sum(1 for t in _sprite_viewer_tables(game) for e in t["entries"]
               if e["summary"]["hasAttack"])


def sprite_viewer_vuln_id_distinct_nonzero(game: str) -> int:
    vals = {f["vuln"] for t in _sprite_viewer_tables(game) for e in t["entries"] for f in e["frames"]}
    return len(vals - {0})


def sprite_viewer_box_geometry_resolved(game: str) -> int:
    """Animations with at least one resolved hitbox rectangle.

    CORRECTION. This used to `return 0` behind a docstring saying "character
    identity of every decoded table is [OPEN], so no rectangle is drawn for
    any of them". That identity is no longer open: cps2.anim.slot_char_ids
    binds an animation-table slot to a CHAR_ID through the animation-set
    header table at 0x0DD412, and rectangles are drawn. A claim function that
    returns a CONSTANT cannot notice when the thing it asserts stops being
    true -- which is precisely what happened here -- so it now computes."""
    from cps2 import anim
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    # Copied: attach_boxes annotates the dicts it is given, and the cached
    # tuple behind _sprite_viewer_tables is shared with the other claims.
    tables = [dict(t, entries=[dict(e, frames=[dict(f) for f in e["frames"]])
                               for e in t["entries"]])
              for t in _sprite_viewer_tables(game)]
    _, stats = anim.attach_boxes(tables, b)
    return stats["animsWithBoxes"]


def sprite_viewer_wiki_matched(game: str) -> int:
    """Still 0, but for a NARROWER reason than before.

    The blocker used to be stated as "matching needs a CHAR_ID -> character
    binding, which is [OPEN]". That half is now closed (see above). What
    remains open is the other half: nothing maps an animation-table INDEX to
    a named move, so a ROM animation still cannot be paired with a published
    frame-data row."""
    return 0


# ---------------------------------------------------------------------------
# Box tables -- tools/anim_from_rom.py's CHAR_ID -> box-table-address chain,
# docs/sfa3/disassembly-notes.md #5.7. [ROM], general over CHAR_ID -- NOT
# tied to any sprite_viewer table (that binding is [OPEN], see above).
# ---------------------------------------------------------------------------


def box_table_char_count(game: str) -> int:
    from tools import anim_from_rom
    return anim_from_rom.BOX_TABLE_C_COUNT


def box_char_table_addr(game: str, char_id: int, slot: str) -> str:
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    boxes = anim_from_rom.box_tables_for_char(b, char_id)
    return f"0x{boxes[slot]:06X}"


def box_char_entry(game: str, char_id: int, box_id: int, slot: str):
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    boxes = anim_from_rom.box_tables_for_char(b, char_id)
    return anim_from_rom.box_entry(b, boxes[slot], box_id, slot)


# ---------------------------------------------------------------------------
# tools/roster_contact_sheet.py -- the roster-order hypothesis under test
# (docs/sfa3/roster-check.html, docs/sfa3/char-id.md "Roster-order
# hypothesis" section). Every number here is a PREDICTION input or a
# cross-check of an already-recorded [OBSERVED] fact -- none of it asserts
# a character identity.
# ---------------------------------------------------------------------------


def anim_table_entry_count(game: str, addr: int) -> int:
    """Entry count for the candidate animation table at `addr`, recomputed
    the same way `tools/anim_from_rom.py --scan` does (`_table_score`), not
    hand-copied from its output."""
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    return anim_from_rom._table_score(b, addr)


def _anim_active_windows(game: str) -> tuple[int, int, int]:
    """(animations with 2+ attacking frames, how many of those have MORE THAN
    ONE active window, the largest window count seen).

    A window is a maximal run of consecutive frames carrying a nonzero attack
    id. More than one window means the move stops being active and becomes
    active again WITHOUT the animation ending -- a multi-hit move."""
    from cps2 import anim
    from cps2 import image as cps2_image
    from cps2.gamepack import load_pack
    data_view = cps2_image.load(load_pack(game), "data")
    tables, _ = anim.build_tables(data_view, anim.viewer_tables(data_view))
    multi = gapped = widest = 0
    for table in tables:
        for entry in table["entries"]:
            ids = [f.get("atk") or 0 for f in entry["frames"]]
            if sum(1 for v in ids if v) < 2:
                continue
            multi += 1
            runs, prev = 0, 0
            for value in ids:
                if value and not prev:
                    runs += 1
                prev = value
            if runs > 1:
                gapped += 1
            widest = max(widest, runs)
    return multi, gapped, widest


def anim_multi_hit_candidates(game: str) -> int:
    """Animations whose active span is INTERRUPTED -- the population that
    `frame_data_summary`'s single first-to-last `active` figure misdescribes."""
    return _anim_active_windows(game)[1]


def anim_multi_hit_population(game: str) -> int:
    """Denominator for `anim_multi_hit_candidates`: animations with 2+
    attacking frames, i.e. those where a gap is even possible."""
    return _anim_active_windows(game)[0]


def anim_max_active_windows(game: str) -> int:
    """Most separate active windows any one animation carries."""
    return _anim_active_windows(game)[2]


def anim_bank_table_page(game: str, char_id: int) -> int:
    """The graphics bank/page BANK_TABLE (0x02FC94) records for one CHAR_ID
    (0..31) -- [ROM], general, independent of which animation table (if
    any) that CHAR_ID owns."""
    from cps2 import anim
    from tools import anim_from_rom
    b_code = anim_from_rom._buf(game, "code")
    return anim_from_rom.bank_table(b_code)[char_id]["page"]


def anim_bank_table_observed_match_count(game: str) -> int:
    """Of the 6 animation tables `cps2/anim.py` already assigned a
    graphics page to by VISUAL inspection ([OBSERVED], its own docstring),
    how many agree with `BANK_TABLE[i]` when `i` is that table's position in
    the roster-order hypothesis's predicted 27-slot list (0=Ryu, 1=Ken,
    2=Akuma/Gouki, 3=Charlie, 4=Chun-Li, 6=Sodom -- index 5, Adon, was never
    independently OBSERVED so is not one of the 6 anchors here).

    This is a cross-check of the DERIVATION mechanism the roster contact
    sheet uses to pick a default graphics page for the 21 tables that were
    never visually inspected -- not a claim about character identity."""
    from cps2 import anim
    from tools import anim_from_rom
    b_code = anim_from_rom._buf(game, "code")
    rows = anim_from_rom.bank_table(b_code)
    anchors = {0: 0x146218, 1: 0x152DD4, 2: 0x15C5FC, 3: 0x167CE0, 4: 0x1713D8, 6: 0x1856A6}
    return sum(1 for idx, addr in anchors.items() if rows[idx]["page"] == anim.SPRITE_VIEWER_TABLES[addr])


def anim_bank_table_observed_anchor_count(game: str) -> int:
    """Denominator for `anim_bank_table_observed_match_count` -- how many
    OBSERVED anchors exist to check against."""
    return 6


# ---------------------------------------------------------------------------
# peon2 -- games/<id>/sources/peon2-<id>.json, committed data
# ---------------------------------------------------------------------------


def _peon2_path(game: str) -> Path:
    return repo_root() / "games" / game / "sources" / f"peon2-{game}.json"


@lru_cache(maxsize=None)
def _peon2_record(game: str) -> dict:
    path = _peon2_path(game)
    if not path.is_file():
        raise FileNotFoundError(
            f"{game}: no committed peon2 seed at {path} -- this game has no "
            f"peon2 coverage recorded (absent, not zero); run "
            f"tools/peon2_import.py if it should exist"
        )
    return json.loads(path.read_text())


def peon2_entry_count(game: str) -> int:
    return len(_peon2_record(game)["entries"])


def peon2_verdict_count(game: str, verdict: str) -> int:
    """Entries with the given verdict (CONFIRMED / PARTIAL / UNCONFIRMED)."""
    valid = {"CONFIRMED", "PARTIAL", "UNCONFIRMED"}
    if verdict not in valid:
        raise ValueError(f"verdict must be one of {sorted(valid)}, got {verdict!r}")
    return sum(1 for e in _peon2_record(game)["entries"] if e["verdict"] == verdict)


# ---------------------------------------------------------------------------
# capcomcolors -- palette blocks located by matching an external colour
# reference against ROM bytes (tools/capcomcolors_import.py)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _capcomcolors_record(game: str) -> dict:
    path = repo_root() / "games" / game / "sources" / f"capcomcolors-{game}.json"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found -- run tools/capcomcolors_import.py --game {game}")
    with path.open() as fh:
        return json.load(fh)


def capcomcolors_block_count(game: str) -> int:
    return len(_capcomcolors_record(game)["blocks"])


def capcomcolors_exact_matches(game: str) -> int:
    return _capcomcolors_record(game)["coverage"]["exact_match"]


def capcomcolors_block_index(game: str, character: str) -> int:
    return _capcomcolors_record(game)["blocks"][character]["index"]


def capcomcolors_block_base(game: str, character: str) -> str:
    return _capcomcolors_record(game)["blocks"][character]["base"]


def capcomcolors_block_collisions(game: str) -> int:
    return len(_capcomcolors_record(game)["index_collisions"])


def palette_colour_at_index(game: str, addr: int, index: int) -> str:
    """The colour an on-screen palette index actually takes, as 3 hex digits.

    Guards the reversal rule: index `v` takes ROM word `(16 - v) mod 16`, not
    word `v`. Measured against a decoded capcomcolors reference sprite (see
    cps2.anim.rom_palette_hex). Rendering word[v] directly is what
    gave Ryu a brown gi for months, so a doc that states the fixed colours
    should be able to prove them."""
    from cps2 import anim
    hexstr = anim.rom_palette_hex(image.load(load_pack(game), "data"), addr)
    return hexstr[index * 3:index * 3 + 3]


def palette_line_counter_run(game: str, start: int, lines: int) -> int:
    """How many consecutive 0x20-strided palette lines from `start` carry a
    word 0 that continues the sequence begun by the line at `start`.

    This is the check behind "word 0 is a line counter, not a colour": read
    word 0 of each line and require it to increment by exactly 1. A colour
    column would not do that for even a handful of lines, let alone dozens."""
    pack = load_pack(game)
    blob = image.read(pack, start, start + lines * 0x20, view="data")
    first = int.from_bytes(blob[0:2], "big") & 0xFFF
    run = 0
    for i in range(lines):
        word = int.from_bytes(blob[i * 0x20:i * 0x20 + 2], "big") & 0xFFF
        if word != (first + i) & 0xFFF:
            break
        run += 1
    return run


# ---------------------------------------------------------------------------
# control.py's four checks -- the first entries in this registry, per the
# process-and-documentation-strategy spec §4.1: "control.py's four checks
# become the first four entries in the registry rather than a separate
# mechanism." Thin wrappers only -- view_diff/abs_branch_scan are imported,
# never re-derived, so this tool and control.py cannot drift apart.
# ---------------------------------------------------------------------------


def view_diff_below(game: str) -> int:
    return view_diff(load_pack(game))[0]


def view_diff_above(game: str) -> int:
    return view_diff(load_pack(game))[1]


def abs_branch_below(game: str) -> int:
    return abs_branch_scan(load_pack(game))[0]


def abs_branch_above(game: str) -> int:
    return abs_branch_scan(load_pack(game))[1]


# ---------------------------------------------------------------------------
# the whitelist -- tools/docs_check.py resolves against THIS dict, never
# by attribute lookup on this module and never by eval
# ---------------------------------------------------------------------------


def packed_state_writes(game: str, regs: str = "a1,a6") -> int:
    """Count `move.l #imm32,(0x4,An)` sites -- the packed 32-bit write of the
    status/substate/state/air_state cluster at player+0x04.

    `regs` selects which destination address registers count. This parameter
    exists because three different figures for "the same" count were in
    circulation (683 / 685 / 707) and they differ ONLY by register scope:
    a6/fp alone is 668, a1+a6 is 685, all registers is 707. A claim about
    PLAYER-STRUCT writes should cite the a6 figure; a1 is a second pointer to
    the same struct in some routines. See docs/sfa3/state-model.md.
    """
    from cps2 import image
    from cps2.gamepack import load_pack
    want = {int(r.strip().lstrip("a")) for r in regs.split(",")}
    buf = image.load(load_pack(game), "code")
    bound = load_pack(game).get("encryption.upper")
    n = 0
    for i in range(0, bound - 8, 2):
        op = (buf[i] << 8) | buf[i + 1]
        if (op & 0xF1FF) == 0x217C and ((op >> 9) & 7) in want:
            if int.from_bytes(buf[i + 6:i + 8], "big") == 0x0004:
                n += 1
    return n


# ---------------------------------------------------------------------------
# The four animation-set columns -- which is which, and the entity classes
# reached from them. Wiki: "SFA3 -- Which Animation Column Is Which".
# Nothing here asserts a MOVE NAME; the claims are structural counts and one
# re-derivation of the loader's column -> struct-offset mapping.
# ---------------------------------------------------------------------------

ANIM_COLUMN_LOADER = 0x02FC4A       # the routine that caches the four columns
ANIM_COLUMN_STUB = {0: 0x02A708, 1: 0x02A75E, 2: 0x02A758, 3: 0x02A74E}
ANIM_COLUMN_STUB_ALT = {3: 0x02A710}
ANIM_CANCEL_ATTR_TABLE = 0x0DCB12
ANIM_CHAR_CODE_TABLE = 0x0DCB92
ANIM_ENTITY_CLASS_ANIM_TABLE = 0x03327A


def _anim_columns(game):
    from cps2 import anim
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    out = []
    for cid in range(32):
        h = anim_from_rom.u32(b, anim.ANIM_SET_HEADER + 4 * cid)
        out.append([anim_from_rom.u32(b, h + 4 * c) for c in range(4)])
    return out


def anim_column_entry_count(game: str, char_id: int, column: int) -> int:
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    return len(anim_from_rom.table_entries(b, _anim_columns(game)[char_id][column]))


@functools.lru_cache(maxsize=None)
def _anim_column_totals(game: str):
    """(entries, frames, attacking frames) per header column, over all 32 CHAR_IDs."""
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    totals = [[0, 0, 0] for _ in range(4)]
    for cols in _anim_columns(game):
        for c, tab in enumerate(cols):
            entries = anim_from_rom.table_entries(b, tab)
            totals[c][0] += len(entries)
            for addr in entries:
                try:
                    frames = anim_from_rom.decode_animation(b, addr)
                except Exception:
                    continue
                totals[c][1] += len(frames)
                totals[c][2] += sum(1 for f in frames if f["atk_id"])
    return tuple(tuple(t) for t in totals)


def anim_column_frames(game: str, column: int) -> int:
    return _anim_column_totals(game)[column][1]


def anim_column_attack_frames(game: str, column: int) -> int:
    return _anim_column_totals(game)[column][2]


def anim_column_char_ids_with_size(game: str, column: int, size: int) -> int:
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    return sum(1 for cols in _anim_columns(game)
               if len(anim_from_rom.table_entries(b, cols[column])) == size)


def anim_column_cached_offset(game: str, column: int) -> int:
    """The player-struct offset the loader at 0x02FC4A caches header `column`
    into -- RE-DERIVED from the instruction stream, not tabulated.

    The loader writes the four longwords with post-increment reads in header
    order, so the Nth `movel %a0@(+),%fp@(d)` in the routine is column N. The
    destination order is NOT ascending: column 1 goes to +0x2B8 and column 2
    to +0x2B4. Anyone who assumes struct order swaps them."""
    from cps2 import dasm
    from cps2.gamepack import load_pack
    pack = load_pack(game)
    dests = []
    for insn in dasm.disassemble(pack, ANIM_COLUMN_LOADER, count=24, view="code"):
        if insn.mnemonic == "movel" and insn.operands.startswith("%a0@"):
            dests.append(insn.displacements[-1])
        elif dests and insn.mnemonic == "rts":
            break
    return dests[column]


def anim_cancel_attr_length_matches(game: str, tolerance: int = 0) -> int:
    """CHAR_IDs whose cancel-attribute sub-table (0x0DCB12) has as many 2-byte
    entries as that CHAR_ID's column 3 has animations, within `tolerance`.

    This 1:1 correspondence is what ties the attribute table to column 3 and
    to no other column."""
    from tools import anim_from_rom as A
    b = A._buf(game, "data")
    hits = 0
    for cid, cols in enumerate(_anim_columns(game)):
        block = A.u32(b, ANIM_CANCEL_ATTR_TABLE + 4 * cid)
        offs = [A.u16(b, block + 2 * k) for k in range(3)]
        ordered = sorted(set(offs))
        lengths = []
        for o in offs:
            after = [x for x in ordered if x > o]
            if after:
                lengths.append((after[0] - o) // 2)
        if not lengths:
            continue
        want = len(A.table_entries(b, cols[3]))
        if all(abs(n - want) <= tolerance for n in lengths):
            hits += 1
    return hits


def anim_entity_class_table(game: str, entity_class: int) -> str:
    """The animation table an object of `entity_class` plays out of, from the
    per-class table at 0x03327A."""
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    return "0x%06X" % anim_from_rom.u32(b, ANIM_ENTITY_CLASS_ANIM_TABLE + 4 * entity_class)


def anim_entity_class_owner_char_id(game: str, entity_class: int) -> int:
    """Which CHAR_ID's graphics block the class's animation table falls inside.

    Blocks are bounded by the lowest of each CHAR_ID's four columns, in
    address order -- so this answers "whose sprites does this entity use"."""
    from tools import anim_from_rom
    b = anim_from_rom._buf(game, "data")
    addr = anim_from_rom.u32(b, ANIM_ENTITY_CLASS_ANIM_TABLE + 4 * entity_class)
    # CHAR_IDs 0/18/20/23 share one block and 17/19 share another, so a block
    # start maps to SEVERAL CHAR_IDs; report the lowest, the same convention
    # cps2.anim.slot_char_ids uses for an aliased block.
    blocks = {}
    for cid, cols in enumerate(_anim_columns(game)):
        blocks.setdefault(min(cols), []).append(cid)
    owner = None
    for start in sorted(blocks):
        if start <= addr:
            owner = min(blocks[start])
        else:
            break
    return owner


# ---------------------------------------------------------------------------
# HUD -- games/<id>/game.toml's [hud] section, ROM-recomputed. Derivation in
# the wiki tiddler "SFA3 HUD Decoded".
# ---------------------------------------------------------------------------


def hud_pool_slots(game: str) -> int:
    """Slot count recomputed from the pool driver's own `move.b #N,0xB5(a5)`.

    Reads the declared DRIVER address rather than the declared slot count, so
    the game pack cannot drift away from the instruction the count came from.
    """
    pack = load_pack(game)
    addr = pack.get("hud.pool_driver")
    buf = image.load(pack, "code")
    if buf[addr:addr + 2] != b"\x4d\xed":                 # lea d16(a5),a6
        raise ValueError(f"{addr:#x} is not a pool driver: no lea d16(a5),a6")
    base = 0xFF8000 + int.from_bytes(buf[addr + 2:addr + 4], "big")
    if base != pack.get("hud.pool_base"):
        raise ValueError(f"driver pools {base:#x}, pack declares "
                         f"{pack.get('hud.pool_base'):#x}")
    if buf[addr + 4:addr + 6] != b"\x1b\x7c":             # move.b #N,d16(a5)
        raise ValueError(f"{addr + 4:#x} is not move.b #N,d16(a5)")
    return int.from_bytes(buf[addr + 6:addr + 8], "big")


def hud_class_handler(game: str, cls: int) -> str:
    """The long at `hud.class_table` + 4*cls, as `0x......`."""
    pack = load_pack(game)
    count = pack.get("hud.class_count")
    if not 0 <= cls < count:
        raise ValueError(f"class {cls} outside the declared 0..{count - 1}")
    base = pack.get("hud.class_table")
    buf = image.load(pack, "code")
    return "0x%06x" % int.from_bytes(buf[base + 4 * cls: base + 4 * cls + 4], "big")


def hud_bar_tables_close(game: str) -> str:
    """Where the three bar tile tables end -- must be the P1 X table's base.

    The tables carry no terminator, so their extent is only credible because
    3 * rows * stride lands exactly on the next known structure. Recomputing
    the arithmetic here is what makes that an assertion instead of a remark.
    """
    pack = load_pack(game)
    tables = pack.get("hud.bar_tile_tables")
    rows, stride = pack.get("hud.bar_tile_rows"), pack.get("hud.bar_tile_stride")
    return "0x%06x" % (min(tables) + len(tables) * rows * stride)


def hud_guard_max(game: str, char_id: int) -> int:
    """This CHAR_ID's initial guard-power maximum, from the DATA view.

    Data view, not code: `0x02BE14` reaches the table through `movea.l #imm,a0`
    and then `move.b (a0,d0.w)`, an address-register mode.
    """
    pack = load_pack(game)
    count = pack.get("char_id.count")
    if not 0 <= char_id < count:
        raise ValueError(f"char_id {char_id} outside the declared 0..{count - 1}")
    buf = image.load(pack, "data")
    return buf[pack.get("hud.guard_max_table") + char_id]


def hud_bar_row(game: str, table: int, row: int) -> str:
    """One bar tile row's seven READ words, space-separated hex.

    Only seven of the nine words in each row are read by the ROM's own loader
    at `0x0BBA96`; this returns exactly those seven, not the whole stride, so
    the claim cannot quietly become a claim about the two unexplained words.
    """
    pack = load_pack(game)
    tables = pack.get("hud.bar_tile_tables")
    if table not in tables:
        raise ValueError(f"{table:#x} is not one of the declared {tables}")
    rows, stride = pack.get("hud.bar_tile_rows"), pack.get("hud.bar_tile_stride")
    if not 0 <= row < rows:
        raise ValueError(f"row {row} outside 0..{rows - 1}")
    cells = pack.get("hud.bar_cells")
    buf = image.load(pack, "data")
    base = table + row * stride
    return " ".join("%04x" % int.from_bytes(buf[base + 2 * k: base + 2 * k + 2], "big")
                    for k in range(cells))


def dasm_offset_verdict(game: str, addr: int, expected: list, count: int = 8,
                        view: str = "code") -> str:
    """`cps2.dasm.verify_offsets`' verdict as a string, for a doc to assert.

    GENERAL, not HUD-specific. Every struct-offset claim in this wiki is
    admitted by verify_offsets, but until now the verdict lived only in prose:
    a doc could go on saying CONFIRMED after the thing it described moved.
    `view` is passed through explicitly and is never defaulted away at the
    call site, same rule as everywhere else.
    """
    from cps2 import dasm
    pack = load_pack(game)
    return dasm.verify_offsets(pack, addr, list(expected), count=count,
                               view=view).verdict


# ---------------------------------------------------------------------------
# Stage tilemap -- games/<id>/game.toml's [stage] section, ROM-recomputed.
# Derivation: wiki tiddler "SFA3 Stage Tilemap and Scroll Layers". The
# OFFSET tables are read through an address register by the ROM, so the DATA
# view is the correct one (CLAUDE.md #2); reading them in the code view
# returns plausible noise, which is exactly the failure this recomputation
# is here to catch.
# ---------------------------------------------------------------------------

_STAGE_ID_COUNT = {                       # layer -> {mode byte: superblock ids}
    "scroll1": {0: 4, 2: 8},
    "scroll2": {0: 16},
    "scroll3": {0: 64},
}


def _stage_tables(game: str, layer: str) -> tuple:
    if layer not in _STAGE_ID_COUNT:
        raise ValueError(f"{layer!r} is not a scroll layer")
    pack = load_pack(game)
    return (pack, pack.get(f"stage.mode_table.{layer}"),
            pack.get(f"stage.offset_table.{layer}"))


def stage_layer_map_offsets(game: str, layer: str) -> tuple:
    """The `stage.count` self-relative map offsets one OFFSET table holds."""
    pack, _, offs = _stage_tables(game, layer)
    buf = image.load(pack, "data")
    return tuple(int.from_bytes(buf[offs + 2 * i: offs + 2 * i + 2], "big")
                 for i in range(pack.get("stage.count")))


def stage_layer_distinct_maps(game: str, layer: str) -> int:
    """How many DISTINCT maps the 32 stages share between them."""
    return len(set(stage_layer_map_offsets(game, layer)))


def stage_layer_mode_size_agreement(game: str, layer: str) -> int:
    """Stages whose id-block size matches what their MODE byte predicts.

    The size is measured independently of the mode -- as the gap to the next
    distinct offset in the OFFSET table -- so this is a cross-check between
    two unrelated readings, not a restatement of one. The stage holding the
    largest offset has no successor and is not counted, so the ceiling is
    `stage.count - 1`.
    """
    pack, mode_t, _ = _stage_tables(game, layer)
    buf = image.load(pack, "data")
    sizes = _STAGE_ID_COUNT[layer]
    offs = stage_layer_map_offsets(game, layer)
    ordered = sorted(set(offs))
    gap = {ordered[i]: ordered[i + 1] - ordered[i] for i in range(len(ordered) - 1)}
    agree = 0
    for i in range(pack.get("stage.count")):
        want = sizes.get(buf[mode_t + 2 * i + 1])
        got = gap.get(offs[i])
        if got is not None and want == got:
            agree += 1
    return agree


def stage_superblock_ids(game: str, layer: str, stage: int) -> str:
    """One stage's superblock id array for one layer, space-separated."""
    pack, mode_t, offs_t = _stage_tables(game, layer)
    if not 0 <= stage < pack.get("stage.count"):
        raise ValueError(f"stage {stage} outside 0..{pack.get('stage.count') - 1}")
    buf = image.load(pack, "data")
    mode = buf[mode_t + 2 * stage + 1]
    if mode not in _STAGE_ID_COUNT[layer]:
        raise ValueError(f"{layer} stage {stage}: unknown mode byte {mode:#x}")
    base = offs_t + int.from_bytes(buf[offs_t + 2 * stage: offs_t + 2 * stage + 2], "big")
    n = _STAGE_ID_COUNT[layer][mode]
    return " ".join(str(v) for v in buf[base: base + n])

# ---------------------------------------------------------------------------
# MEASURED FRAME DATA -- games/vsav/frame-data-measured.json (tools/vsav_frame_data.py)
# ---------------------------------------------------------------------------


def _frame_data() -> dict:
    return json.loads((repo_root() / "games" / "vsav" / "frame-data-measured.json").read_text())


def frame_data_seed_verdict(cell: str, verdict: str) -> int:
    """how many seed notations got `verdict` (agree / disagree / ...) for `cell`; 0 when none did"""
    return sum(1 for o in _frame_data()["comparison"] if o["cell"] == cell and o["verdict"] == verdict)


def frame_data_validation(key: str, value: str) -> int:
    """a validation tally of the measured file, e.g. ("again_read_on_F_plus_1_started_at", "1"); 0 when absent"""
    return _frame_data()["validation"].get(key, {}).get(value, 0)


def frame_data_meta(key: str):
    return _frame_data()["meta"][key]


REGISTRY = {
    "capcomcolors_block_count": capcomcolors_block_count,
    "capcomcolors_exact_matches": capcomcolors_exact_matches,
    "capcomcolors_block_index": capcomcolors_block_index,
    "capcomcolors_block_base": capcomcolors_block_base,
    "capcomcolors_block_collisions": capcomcolors_block_collisions,
    "palette_line_counter_run": palette_line_counter_run,
    "palette_colour_at_index": palette_colour_at_index,
    "packed_state_writes": packed_state_writes,
    "view_diff_below": view_diff_below,
    "view_diff_above": view_diff_above,
    "abs_branch_below": abs_branch_below,
    "abs_branch_above": abs_branch_above,
    "char_id_distinct_nonzero": char_id_distinct_nonzero,
    "char_id_table_length": char_id_table_length,
    "palmod_entry_count": palmod_entry_count,
    "palmod_unit_count": palmod_unit_count,
    "palette_offset_residues": palette_offset_residues,
    "peon2_entry_count": peon2_entry_count,
    "peon2_verdict_count": peon2_verdict_count,
    "sprite_viewer_anim_count": sprite_viewer_anim_count,
    "sprite_viewer_frame_count": sprite_viewer_frame_count,
    "sprite_viewer_frames_with_atk_id": sprite_viewer_frames_with_atk_id,
    "sprite_viewer_frames_with_vuln_id": sprite_viewer_frames_with_vuln_id,
    "sprite_viewer_anims_with_atk_frame": sprite_viewer_anims_with_atk_frame,
    "sprite_viewer_vuln_id_distinct_nonzero": sprite_viewer_vuln_id_distinct_nonzero,
    "sprite_viewer_box_geometry_resolved": sprite_viewer_box_geometry_resolved,
    "sprite_viewer_wiki_matched": sprite_viewer_wiki_matched,
    "box_table_char_count": box_table_char_count,
    "box_char_table_addr": box_char_table_addr,
    "box_char_entry": box_char_entry,
    "anim_table_entry_count": anim_table_entry_count,
    "anim_bank_table_page": anim_bank_table_page,
    "anim_bank_table_observed_match_count": anim_bank_table_observed_match_count,
    "anim_bank_table_observed_anchor_count": anim_bank_table_observed_anchor_count,
    "anim_multi_hit_population": anim_multi_hit_population,
    "anim_multi_hit_candidates": anim_multi_hit_candidates,
    "anim_max_active_windows": anim_max_active_windows,
    "anim_column_entry_count": anim_column_entry_count,
    "anim_column_frames": anim_column_frames,
    "anim_column_attack_frames": anim_column_attack_frames,
    "anim_column_char_ids_with_size": anim_column_char_ids_with_size,
    "anim_column_cached_offset": anim_column_cached_offset,
    "anim_cancel_attr_length_matches": anim_cancel_attr_length_matches,
    "anim_entity_class_table": anim_entity_class_table,
    "anim_entity_class_owner_char_id": anim_entity_class_owner_char_id,
    "hud_pool_slots": hud_pool_slots,
    "hud_class_handler": hud_class_handler,
    "hud_bar_tables_close": hud_bar_tables_close,
    "hud_guard_max": hud_guard_max,
    "hud_bar_row": hud_bar_row,
    "dasm_offset_verdict": dasm_offset_verdict,
    "stage_layer_map_offsets": stage_layer_map_offsets,
    "stage_layer_distinct_maps": stage_layer_distinct_maps,
    "stage_layer_mode_size_agreement": stage_layer_mode_size_agreement,
    "stage_superblock_ids": stage_superblock_ids,
    "frame_data_seed_verdict": frame_data_seed_verdict,
    "frame_data_validation": frame_data_validation,
    "frame_data_meta": frame_data_meta,
}

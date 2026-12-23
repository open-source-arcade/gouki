#!/usr/bin/env python3
"""SFA3's animation record chain, decoded and re-derivable from ROM.

    python3 tools/anim_from_rom.py --check              # recompute every claim, exit 1 on drift
    python3 tools/anim_from_rom.py --scan                # candidate per-character main tables
    python3 tools/anim_from_rom.py --decode ADDR N       # decode animation index N of table at ADDR
    python3 tools/anim_from_rom.py --emit ADDR N         # ANIMS-shape JSON, one animation

WHY THIS EXISTS. docs/sfa3/animation-records.md is the write-up; this is the
command that regenerates every number in it. Per this repo's rule (CLAUDE.md
#2 "recompute before you summarise"), a document's numeric claims must be
re-run in the same session that states them, and this is what that command is.

THE CHAIN (see docs/sfa3/animation-records.md for the full derivation):

    player + 0x1C  ->  20-byte frame record
      +0x00 byte    hold duration, mirrored to a per-object scratch field and
                    decremented there each tick (same MECHANISM as VSAV's
                    equivalent field, different offset -- see the doc)
      +0x01 byte    flags: 0x00 advance +0x14 to the next record; bit7 set
                    ("negative") -> the record carries a LONGWORD jump target
                    at +0x14 (loops); bit6 set -> freeze, animation is over
      +0x04 long    -> sprite-list block
      +0x08 byte    box-id GROUP index -- NOT a box id, see the correction at
                    BOX_ID_GROUP_TABLE_C below
      +0x09 byte    attack box id (disassembly-notes.md #5.3), CONFIRMED
      +0x14 long    (only meaningful when +0x01 is negative) loop/jump target

    +0x08 byte   box-id GROUP index. It selects a 4-byte entry in a
                 per-CHAR_ID table, and that entry carries FOUR ids --
                 vuln1, vuln2, vuln3, push/throw -- which the engine writes
                 as one longword to player+0xC8. Two earlier readings of this
                 byte ("vulnerability-suppression flag", then "vulnerability
                 box id") are both superseded; see BOX_ID_GROUP_TABLE_C for
                 the disassembly. The decoded VALUE is unchanged, so every
                 published count over it still stands -- only what it means
                 changed.
    +0x09 byte   attack box id (varies; 0 = no attack box this frame)

    sprite-list block, header-dependent (word at +0x00 selects one of a
    small dispatch table at 0x020F84; two variants decoded so far):

      header 0x0002 -- ARRANGEMENT-TABLE form (matches VSAV's shape):
        +0x02 word   piece count (capacity/budget check)
        +0x04 word   piece count - 1 (dbf loop seed)
        +0x06 long   -> arrangement table, 4 bytes/piece: s16 x, s16 y
        +0x0A ...    N x 4-byte piece descriptors: [tile#(word)][size][ctrl]

      header 0x0006 -- SHARED-OFFSET-TABLE form (the common case in the one
      table this tool has decoded so far -- NOT assumed to be universal):
        +0x02 word   piece count (capacity/budget check)
        +0x04 word   piece count - 1 (dbf loop seed)
        +0x06 word   anchor x (signed, added to every piece, flip-negated)
        +0x08 word   anchor y (signed, added to every piece, flip-negated)
        +0x0A ...    N x 6-byte pieces: [offset_table_index(word)]
                     [tile#(word)][size][ctrl] -- the per-piece x/y is
                     OFFSET_TABLE[index] + anchor, not a per-animation table

    OFFSET_TABLE = 0x0229AE (code-view; shared across the whole ROM, a
    precomputed 16px-grid lookup, NOT per-character and NOT per-animation).

STANDARDS. Every number this module prints is computed from
`.cache/sfa3/program-{code,data}.bin`, never hand-copied. `--check` is the
gate `python3 tools/check_all.py` calls.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402

# ---------------------------------------------------------------------------
# Game constants -- declared in games/<id>/game.toml, NOT here
# ---------------------------------------------------------------------------
# These were module-level literals, which is precisely why this tool could
# only ever address SFA3: every call site passed the literal "sfa3" and the
# addresses it would use were fixed at import. They are not constants of the
# CPS2 kernel -- they are addresses in one program -- so they belong in the
# game pack, where a second game can declare its own or legitimately declare
# none at all.
#
# VSAV deliberately declares NO [anim]/[boxes] section. `pack.get()` raises
# MissingField there, which is the correct answer: absent, never zero. Do not
# "fix" that by copying SFA3's values or phobos's.
#
# STILL SINGLE-GAME, HONESTLY. The values now have one home, but the module
# still resolves them once for DEFAULT_GAME rather than threading a `game`
# argument through all 45 call sites. That thread is the remaining half of the
# job; this half is what stops the numbers from living in two places.
DEFAULT_GAME = "sfa3"
_PACK = load_pack(DEFAULT_GAME)

FRAME = _PACK.get("anim.frame_stride")          # 20-byte player frame record
OFFSET_TABLE = _PACK.get("anim.offset_table")   # shared 16px-grid piece offsets
BANK_TABLE = _PACK.get("anim.bank_table")       # per-CHAR_ID tile-page table
BANK_SETTER = _PACK.get("anim.bank_setter")     # writes player+0x1A from it
BANK_TABLE_COUNT = _PACK.get("anim.bank_table_count")

# CHAR_ID_TABLE/_COUNT used to be declared here too, duplicating the
# [char_id] section BOTH games already carry. Read the one that existed.
CHAR_ID_TABLE = _PACK.get("char_id.table_base")
CHAR_ID_TABLE_COUNT = _PACK.get("char_id.count")

VALID_HEADERS = set(range(0x00, _PACK.get('anim.header_max'), 2))
TRACED_HEADERS = set(_PACK.get('anim.traced_headers'))

DEMO_TABLE = _PACK.get('anim.demo.table')          # worked example --check reproduces
DEMO_TABLE_ENTRIES = _PACK.get('anim.demo.entries')

# ---------------------------------------------------------------------------
# Box tables -- CHAR_ID -> {vuln1, vuln2, vuln3, push_throw, attack} table
# addresses, docs/sfa3/disassembly-notes.md #5.7. [ROM], general over CHAR_ID
# 0..31 -- NOT applied to any particular sprite_viewer table, because which
# CHAR_ID a given decoded animation table belongs to is [OPEN] (see that
# doc's #8/#12 and docs/sfa3/animation-records.md #12).
#
# Chain (both setter routines at 0x02AD26 and 0x03323A write identically):
#   CHAR_ID (player+0x102) * 4  --index-->  BOX_TABLE_C (code-view address,
#     read via the DATA view -- this is a register-indirect data read, not a
#     PC-relative one; see cps2/dasm.py's view rule)
#   -> a per-character pointer P (32 entries, one per CHAR_ID)
#   -> variant = P + BOX_VARIANT_OFFSETS[k] (k picked by player+0x132 in the
#      setter; 0 is "variant 0" and is the only one this session resolved)
#   -> BASE, a per-(character,variant) record of 5 self-relative WORD offsets
#   -> BASE + offset[i] = table address for BOX_SLOTS[i], in this exact order
#
# id_shift: 3 (8 bytes/entry) for the 4 small box types, 5 (32 bytes/entry,
# double width) for attack -- matches reference/fbneo-rr/fbneo-training-mode/
# hitboxes/cps2-hitboxes.lua's sfa3 box_list id_shift values exactly.
BOX_TABLE_C = _PACK.get('boxes.table_c')
BOX_TABLE_C_COUNT = _PACK.get('boxes.table_c_count')
BOX_VARIANT_OFFSETS = tuple(_PACK.get('boxes.variant_offsets'))
BOX_SLOTS = tuple(_PACK.get('boxes.slots'))
BOX_SHIFT = _PACK.get('boxes.shift')
BOX_ENTRY_SIZE = {k: 1 << v for k, v in BOX_SHIFT.items()}   # 8 or 32 bytes


def box_char_base(b_data: bytes, char_id: int, variant: int = 0) -> int | None:
    """CHAR_ID -> the per-(character,variant) box-anchor BASE address, or
    None if the table_C slot / variant pointer is out of range (not every
    CHAR_ID slot is a real character -- char-id.md's holes/duplicates)."""
    if not (0 <= char_id < BOX_TABLE_C_COUNT):
        return None
    if variant not in BOX_VARIANT_OFFSETS:
        raise ValueError(f"variant must be one of {BOX_VARIANT_OFFSETS}, got {variant}")
    p = u32(b_data, BOX_TABLE_C + char_id * 4)
    if not (0 < p < len(b_data)):
        return None
    base = u32(b_data, p + variant)
    if not (0 < base < len(b_data)):
        return None
    return base


def box_tables_for_char(b_data: bytes, char_id: int, variant: int = 0) -> dict[str, int] | None:
    """{"vuln1": addr, "vuln2": addr, "vuln3": addr, "push_throw": addr,
    "attack": addr} for one CHAR_ID, or None -- see box_char_base()."""
    base = box_char_base(b_data, char_id, variant)
    if base is None:
        return None
    out = {}
    for i, slot in enumerate(BOX_SLOTS):
        off = u16(b_data, base + i * 2)
        out[slot] = (base + off) & 0xFFFFFF
    return out


def box_entry(b_data: bytes, table_addr: int, box_id: int, slot: str) -> tuple[int, int, int, int]:
    """(x, y, w, h) for one box id in one table. `slot` selects the entry
    width (8 bytes for the 4 small types, 32 for attack -- BOX_SHIFT/
    BOX_ENTRY_SIZE) -- only the leading 4 signed words are decoded; attack's
    remaining 24 bytes carry other move properties, not box geometry, and
    are NOT decoded here ([OPEN], see docs/sfa3/disassembly-notes.md #5.7)."""
    size = BOX_ENTRY_SIZE[slot]
    off = table_addr + box_id * size
    return (s16(b_data, off), s16(b_data, off + 2), s16(b_data, off + 4), s16(b_data, off + 6))


# ---------------------------------------------------------------------------
# The per-frame BOX-ID GROUP table -- and a CORRECTION to what frame +0x08 is
# ---------------------------------------------------------------------------
# CORRECTION [ROM]. This module's own header, and cps2/anim.py's
# frame_data_summary docstring, called frame record +0x08 "the vulnerability
# box id". It is not a box id. It is an INDEX into a per-CHAR_ID table of
# 4-byte ID GROUPS, and the group supplies FOUR ids at once -- vuln1, vuln2,
# vuln3 and push/throw -- which is exactly the longword the box-collision code
# then reads at player+0xC8 (see the wiki tiddler "SFA3 Hitbox and Box-Table
# Disassembly" #5.1, which reads +0xC8 as a longword and consumes it a byte at
# a time). The setter, at the head of the per-frame animation advance:
#
#   0331ee  movel  %a0,%fp@(28)      ; a0 = the current 20-byte FRAME RECORD
#   0331f8  moveb  %a0@(8),%d0       ; frame +0x08 -- the GROUP index
#   0331fc  lslw   #2,%d0            ; x4 -- 4-byte entries, not a box id
#   0331fe  moveal %fp@(136),%a0     ; player+0x88 = this character's group table
#   033202  lea    %a0@(0,%d0:w),%a0
#   03320a  movel  %a0@,%fp@(200)    ; player+0xC8 = (vuln1, vuln2, vuln3, push)
#
# (0x02A778-0x02A78C is the identical sequence in the other advance routine.)
# player+0x88 itself is loaded from a 32-entry per-CHAR_ID pointer table, in
# the SAME routine that loads BOX_TABLE_C:
#
#   02ad26  moveb  %fp@(258),%d0     ; CHAR_ID, player+0x102
#   02ad2c  lslw   #2,%d0
#   02ad2e  moveal #0xDD092,%a0      ; BOX_ID_GROUP_TABLE_C
#   02ad34  movel  %a0@(0,%d0:w),%fp@(136)
#
# Register-indirect, so this is a DATA-view read exactly like BOX_TABLE_C
# (CLAUDE.md #2). PROPOSED for games/sfa3/game.toml as
# `[boxes] id_group_table_c = 0xDD092`; not written there, per the brief.
BOX_ID_GROUP_TABLE_C = 0x0DD092
BOX_ID_GROUP_SLOTS = ("vuln1", "vuln2", "vuln3", "push_throw")


def box_id_group_table(b_data: bytes, char_id: int) -> int | None:
    """CHAR_ID -> the address of its 4-byte-per-entry box-id GROUP table."""
    if not (0 <= char_id < BOX_TABLE_C_COUNT):
        return None
    p = u32(b_data, BOX_ID_GROUP_TABLE_C + char_id * 4)
    return p if 0 < p < len(b_data) else None


def box_id_group(b_data: bytes, table_addr: int, group_id: int) -> tuple[int, int, int, int]:
    """One group -> (vuln1_id, vuln2_id, vuln3_id, push_throw_id)."""
    off = table_addr + group_id * 4
    return (b_data[off], b_data[off + 1], b_data[off + 2], b_data[off + 3])


# ---------------------------------------------------------------------------
# CHAR_ID -> animation-set HEADER -> animation table. The binding.
# ---------------------------------------------------------------------------
# [ROM] This is the table that closes the slot -> CHAR_ID gap the sprite
# viewer had. A 32-entry longword pointer table in the DATA view; each entry
# points at a 0x30-byte per-character HEADER BLOCK laid out as 3 ISM rows of
# 4 longword columns:
#
#     row +0x00  A-ism      col 0   the animation table the viewer renders
#     row +0x10  X-ism      col 1..3  three further tables, not decoded here
#     row +0x20  V-ism
#
# The ISM row is chosen by player +0x132, the same byte that chooses the box
# VARIANT at 0x02AD52 -- and in the same order, because that dispatch is
# `0 -> 0` (A), `-1 -> 4` (X), else `8` (V). So a slot reached through the
# X-ism row must take box variant 4, not variant 0. That distinction is not
# hypothetical and it is not free: exactly ONE CHAR_ID has a variant-specific
# box anchor (CHAR_ID 4, 0x10846E for X against 0x108464 for A and V), and it
# is the same CHAR_ID that has an X-ism-specific animation table. Getting the
# row right and the variant wrong would draw Chun-Li's A-ism boxes on her
# X-ism sprites.
#
# Column 0 is the only column that ever holds one of the 27 animation-table
# addresses the viewer carries -- checked over all 32*3*4 longwords.
ANIM_HEADER_TABLE_C = 0x0DD412
ANIM_HEADER_ROW_STRIDE = 0x10
ANIM_HEADER_COLUMNS = 4
# (ism name, row offset, the box variant that same +0x132 value selects)
ISM_ROWS = (("A", 0x00, 0), ("X", 0x10, 4), ("V", 0x20, 8))


def char_id_anim_header(b_data: bytes, char_id: int) -> int | None:
    """CHAR_ID -> its 0x30-byte animation-set header block."""
    if not (0 <= char_id < BOX_TABLE_C_COUNT):
        return None
    p = u32(b_data, ANIM_HEADER_TABLE_C + char_id * 4)
    return p if 0 < p + 0x30 <= len(b_data) else None


def char_id_anim_sets(b_data: bytes) -> dict[int, dict[str, list[int]]]:
    """CHAR_ID -> ism -> its 4 animation-table addresses."""
    out: dict[int, dict[str, list[int]]] = {}
    for cid in range(BOX_TABLE_C_COUNT):
        head = char_id_anim_header(b_data, cid)
        if head is None:
            continue
        out[cid] = {
            ism: [u32(b_data, head + row + 4 * c) for c in range(ANIM_HEADER_COLUMNS)]
            for ism, row, _ in ISM_ROWS
        }
    return out


# A SECOND, COARSER table of the same shape, kept as a cross-reference and
# NOT used for the binding. 32 longwords of animation-table addresses read
# PC-relative -- so it is a CODE-view address and the code view is the only
# view that reads back sane values here (CLAUDE.md #2; the data view at
# 0x0AA644 is unrelated bytes):
#
#   0aa630  moveq  #0,%d1
#   0aa632  moveb  %fp@(127),%d1                    ; +0x7F -- a CHAR_ID (below)
#   0aa636  addw   %d1,%d1
#   0aa638  addw   %d1,%d1                          ; x4
#   0aa63a  moveal %pc@(0xaa644,%d1:w),%a0          ; <- CHAR_ID_ANIM_TABLE
#   0aa63e  jmp    0x1b6e0
#
# WHY +0x7F IS A CHAR_ID [ROM]. 0x02FC84 is the per-CHAR_ID tile-bank lookup
# ([anim] bank_setter / bank_table in games/sfa3/game.toml): it reads
# `moveb %fp@(258),%d0` -- player+0x102, the CHAR_ID -- and falls through to
# 0x02FC88, which does the table index. Callers that ALREADY hold the id in
# d0 enter at 0x02FC88 instead, and 0x0A75B0 does exactly that with +0x7F:
#
#   0a75b0  moveb  %fp@(127),%d0
#   0a75b4  jsr    0x2fc88                          ; = bank_table[d0]
#
# So the same byte that indexes CHAR_ID_ANIM_TABLE is fed, unscaled, to a
# table this repo already declares as per-CHAR_ID -- which is why this table
# is worth recording at all.
#
# WHY IT IS NOT THE BINDING. It agrees with ANIM_HEADER_TABLE_C's A-ism
# column 0 for 30 of 32 CHAR_IDs and DISAGREES for two, and the header table
# is right both times:
#   * CHAR_ID 19 -- here 0x146218 (CHAR_ID 0's), header 0x229500. CHAR_ID 19's
#     box tables are CHAR_ID 17's (Gen), and 0x229500 sits inside Gen's
#     animation region; 0x146218 does not.
#   * CHAR_ID 21 -- here 0x146218, header 0x23881C, which is roster slot 23,
#     the slot the committed human answers name "Balrog (Boxer)" -- and
#     CHAR_ID 21's body palette is Balrog's.
# Using this table alone would therefore have silently dropped slot 23 and
# mis-assigned CHAR_ID 19. Recorded rather than deleted: a table that is
# right 30 times out of 32 is exactly the kind that gets trusted on the
# strength of a spot check.
CHAR_ID_ANIM_TABLE = 0x0AA644
CHAR_ID_ANIM_TABLE_COUNT = 32


def char_id_anim_tables(b_code: bytes) -> list[int]:
    """CHAR_ID -> one animation-table address, all 32 slots. Cross-reference
    only -- see the note above before using this to bind anything.

    Duplicates are REAL and must not be de-duplicated by the caller: five
    CHAR_IDs (18, 19, 20, 21, 23) share CHAR_ID 0's table here, the same
    alias shape BOX_TABLE_C and the 0x3DEA word table show."""
    return [u32(b_code, CHAR_ID_ANIM_TABLE + i * 4)
            for i in range(CHAR_ID_ANIM_TABLE_COUNT)]


def _buf(pack_id: str, view: str) -> bytes:
    return image.load(load_pack(pack_id), view)


def u8(b: bytes, o: int) -> int:
    return b[o]


def u16(b: bytes, o: int) -> int:
    return (b[o] << 8) | b[o + 1]


def s16(b: bytes, o: int) -> int:
    v = u16(b, o)
    return v - 0x10000 if v > 0x7FFF else v


def u32(b: bytes, o: int) -> int:
    return (b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]


# ---------------------------------------------------------------------------
# Frame records
# ---------------------------------------------------------------------------


def decode_frames(b: bytes, addr: int, max_frames: int = 64) -> list[dict]:
    """Walk a chain of 20-byte frame records starting at `addr`.

    Stops on: bit6 flags (freeze/end), bit7 flags (loop -- the target is
    recorded but NOT followed, so a self-referencing or mutually-looping
    chain terminates here rather than looping this function forever), or
    `max_frames` as a hard backstop against a malformed chain.
    """
    frames = []
    rec = addr
    for _ in range(max_frames):
        dur = u8(b, rec)
        flags = u8(b, rec + 1)
        sl = u32(b, rec + 4)
        vuln_id = u8(b, rec + 8)
        atk_id = u8(b, rec + 9)
        entry = {"addr": rec, "duration": dur, "flags": flags, "sprite_list": sl,
                  "vuln_id": vuln_id, "atk_id": atk_id}
        if flags & 0x40:
            entry["end"] = True
            frames.append(entry)
            break
        if flags & 0x80:
            entry["loop_target"] = u32(b, rec + 0x14)
            frames.append(entry)
            break
        frames.append(entry)
        rec += FRAME
    return frames


# ---------------------------------------------------------------------------
# Sprite-list blocks (two header-dependent shapes)
# ---------------------------------------------------------------------------


def decode_sprite_list(b: bytes, sl: int) -> dict:
    header = u16(b, sl)
    budget = u16(b, sl + 2)
    loopcnt = u16(b, sl + 4)
    n = loopcnt + 1
    out = {"addr": sl, "header": header, "budget": budget, "piece_count": n}
    if header == 0x0002:
        arr_ptr = u32(b, sl + 6)
        out["arrangement_table"] = arr_ptr
        pieces = []
        off = sl + 0x0A
        for i in range(n):
            raw = u32(b, off)
            tile, size, ctrl = (raw >> 16) & 0xFFFF, (raw >> 8) & 0xFF, raw & 0xFF
            x, y = s16(b, arr_ptr + i * 4), s16(b, arr_ptr + i * 4 + 2)
            pieces.append({"tile": tile, "size": size, "ctrl": ctrl, "x": x, "y": y})
            off += 4
        out["pieces"] = pieces
    elif header == 0x0006:
        ax, ay = s16(b, sl + 6), s16(b, sl + 8)
        out["anchor"] = (ax, ay)
        pieces = []
        off = sl + 0x0A
        for i in range(n):
            idx = u16(b, off)
            off += 2
            raw = u32(b, off)
            off += 4
            tile, size, ctrl = (raw >> 16) & 0xFFFF, (raw >> 8) & 0xFF, raw & 0xFF
            tx, ty = s16(b, OFFSET_TABLE + idx), s16(b, OFFSET_TABLE + idx + 2)
            pieces.append({
                "tile": tile, "size": size, "ctrl": ctrl,
                "table_index": idx, "table_xy": (tx, ty),
                "x": ax + tx, "y": ay + ty,
            })
        out["pieces"] = pieces
    else:
        out["undecoded"] = True
    return out


def decode_animation(b: bytes, addr: int) -> list[dict]:
    """Frame records, each with its sprite-list block decoded in place."""
    frames = decode_frames(b, addr)
    for f in frames:
        if f.get("sprite_list"):
            f["sprite_list_decoded"] = decode_sprite_list(b, f["sprite_list"])
    return frames


# ---------------------------------------------------------------------------
# Per-character main-table candidate scan
# ---------------------------------------------------------------------------


def _valid_frame(b: bytes, a: int) -> bool:
    if a + 8 > len(b) or a < 0:
        return False
    lst = u32(b, a + 4)
    if not (0x1000 < lst <= 0x3FFFFE):
        return False
    return u16(b, lst) in VALID_HEADERS


def _table_score(b: bytes, tab: int) -> int:
    """How many consecutive self-relative-offset entries validate as animations.

    Same shape as phobos's anim_table_for()/cmd_write_candidates: bound by
    the table's OWN first offset (it is self-terminating -- the table ends
    where its own data begins), then validate every entry rather than
    trusting the bound alone (an entry can be in-range but not a real
    animation).
    """
    if tab + 2 > len(b):
        return 0
    first = u16(b, tab)
    if first == 0 or first % 2 or first > 0x2000 or first < 8:
        return 0
    n = 0
    for i in range(first // 2):
        off = tab + i * 2
        if off + 2 > len(b):
            break
        w = u16(b, off)
        if w == 0 or w < 8:
            break
        if not _valid_frame(b, tab + w):
            break
        n += 1
    return n


def scan_candidates(b: bytes, lo: int, hi: int, min_score: int = 15) -> list[tuple[int, int]]:
    found = []
    a = lo
    while a < hi:
        n = _table_score(b, a)
        if n >= min_score:
            found.append((a, n))
            a += 0x40
        else:
            a += 2
    return found


def table_entries(b: bytes, tab: int) -> list[int]:
    """Every animation address a candidate table points at (see _table_score)."""
    first = u16(b, tab)
    addrs = []
    for i in range(first // 2):
        w = u16(b, tab + i * 2)
        if w == 0 or w < 8:
            break
        a = tab + w
        if not _valid_frame(b, a):
            break
        addrs.append(a)
    return addrs


# ---------------------------------------------------------------------------
# Tile page (graphics bank)
# ---------------------------------------------------------------------------


def bank_table(b_code: bytes) -> list[dict]:
    rows = []
    for i in range(BANK_TABLE_COUNT):
        w = u16(b_code, BANK_TABLE + i * 2)
        rows.append({"char_id": i, "bank": w, "page": (w & 0x6000) << 3})
    return rows


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_scan(args) -> int:
    b = _buf("sfa3", "data")
    found = scan_candidates(b, 0x100000, args.hi, args.min_score)
    print(f"{len(found)} candidate tables in 0x100000-0x{args.hi:06X} "
          f"(score >= {args.min_score})")
    for addr, n in found[:args.limit]:
        print(f"  0x{addr:06X}  {n} entries")
    if len(found) > args.limit:
        print(f"  ... and {len(found) - args.limit} more")
    return 0


def cmd_decode(args) -> int:
    b = _buf("sfa3", "data")
    addrs = table_entries(b, args.addr)
    if args.index >= len(addrs):
        print(f"table 0x{args.addr:06X} has {len(addrs)} entries, "
              f"index {args.index} out of range", file=sys.stderr)
        return 2
    a = addrs[args.index]
    frames = decode_animation(b, a)
    print(f"table 0x{args.addr:06X} entry {args.index} -> 0x{a:06X}  "
          f"{len(frames)} frame(s)\n")
    for i, f in enumerate(frames):
        tag = ""
        if f.get("end"):
            tag = "  [END]"
        elif "loop_target" in f:
            tag = f"  [LOOP -> 0x{f['loop_target']:06X}]"
        print(f"frame {i}: rec=0x{f['addr']:06X} dur={f['duration']:3d} "
              f"flags=0x{f['flags']:02X} sprite_list=0x{f['sprite_list']:06X}{tag}")
        sld = f.get("sprite_list_decoded", {})
        if sld.get("undecoded"):
            print(f"    header=0x{sld['header']:04X} UNDECODED (not in {sorted(TRACED_HEADERS)})")
            continue
        print(f"    header=0x{sld['header']:04X} pieces={sld['piece_count']}")
        for j, p in enumerate(sld.get("pieces", [])):
            print(f"      piece {j}: tile=0x{p['tile']:04X} size=0x{p['size']:02X} "
                  f"x={p['x']} y={p['y']}")
    return 0


def cmd_emit(args) -> int:
    """ANIMS-shape output: [name, base_addr, [[frame_addr, [tile,attr,x,y,...]], ...]]

    Matches vsav-sprites.html's embedded ANIMS array shape (see
    reference/phobos/docs/vsav-sprites.html), with `attr` = the piece's size
    byte (no VSAV-style combined attribute byte has been decoded for SFA3
    yet -- see docs/sfa3/animation-records.md's open items).
    """
    b = _buf("sfa3", "data")
    addrs = table_entries(b, args.addr)
    if args.index >= len(addrs):
        print(f"index out of range (table has {len(addrs)} entries)", file=sys.stderr)
        return 2
    a = addrs[args.index]
    frames = decode_animation(b, a)
    out_frames = []
    for f in frames:
        flat = []
        for p in f.get("sprite_list_decoded", {}).get("pieces", []):
            flat.extend([p["tile"], p["size"], p["x"], p["y"]])
        out_frames.append([f"0x{f['addr']:06X}", flat])
    name = f"table_0x{args.addr:06X}_entry_{args.index}"
    doc = [name, f"0x{args.addr:06X}", out_frames]
    print(json.dumps(doc, indent=2))
    return 0


def cmd_boxes(args) -> int:
    """Print the 5 box table addresses for one CHAR_ID (any of 0..31), plus
    the first few entries of each -- a manual-inspection counterpart to
    --decode. General [ROM] capability; NOT tied to which sprite_viewer
    table (if any) this CHAR_ID's animations are."""
    b = _buf("sfa3", "data")
    boxes = box_tables_for_char(b, args.char_id, args.variant)
    if boxes is None:
        print(f"CHAR_ID {args.char_id} (variant {args.variant}): does not resolve "
              f"(out-of-range table_C slot or pointer)", file=sys.stderr)
        return 2
    print(f"CHAR_ID {args.char_id} variant {args.variant}:")
    for slot in BOX_SLOTS:
        addr = boxes[slot]
        print(f"  {slot:<12s} table @ 0x{addr:06X}  ({BOX_ENTRY_SIZE[slot]} bytes/entry)")
        for box_id in range(args.n):
            x, y, w, h = box_entry(b, addr, box_id, slot)
            print(f"      id={box_id:3d}  x={x:5d} y={y:5d} w={w:5d} h={h:5d}")
    return 0


def cmd_check(args) -> int:
    ok = True

    def check(label, got, want):
        nonlocal ok
        status = "OK" if got == want else "FAIL"
        if got != want:
            ok = False
        print(f"  [{status}] {label}: got {got!r}, want {want!r}")

    print("-- frame record stride, validated on VSAV first --")
    import re
    from cps2 import dasm

    def strides(pack_id):
        pack = load_pack(pack_id)
        insns = list(dasm.iter_disassembly(pack, 0, 0x100000, view="code"))
        found = []
        for i, insn in enumerate(insns):
            if insn.mnemonic == "moveb" and insn.operands.strip().endswith(",%d0") \
                    and "@(1)" in insn.operands:
                back = insns[max(0, i - 3):i]
                if not any("subqb" in bb.mnemonic for bb in back):
                    continue
                fwd = insns[i + 1:i + 8]
                s = set()
                for f in fwd:
                    m = re.match(r"%a(\d)@\((\d+)\),%a(\d)", f.operands)
                    if f.mnemonic == "lea" and m and m.group(1) == m.group(3):
                        s.add(int(m.group(2)))
                if s:
                    found.append((insn.addr, sorted(s)))
        return found

    vsav_strides = sorted({s for _, ss in strides("vsav") for s in ss})
    check("VSAV strides seen (control)", vsav_strides, [8, 16, 24])
    sfa3_strides = sorted({s for _, ss in strides("sfa3") for s in ss})
    check("SFA3 strides seen", sfa3_strides, [8, 20])

    print("\n-- tile-page (graphics bank) table --")
    b_code = _buf("sfa3", "code")
    rows = bank_table(b_code)
    pages = sorted({r["page"] for r in rows})
    check("distinct pages, 32-entry table", pages, [0x00000, 0x10000, 0x20000, 0x30000])
    garbage = u16(b_code, BANK_TABLE + BANK_TABLE_COUNT * 2)
    check("entry 32 is garbage (table ends at 32)", garbage not in (0x0000, 0x2000, 0x4000, 0x6000), True)

    print("\n-- CHAR_ID table (cross-reference, not re-derived here) --")
    check("table length", CHAR_ID_TABLE_COUNT, 32)

    print("\n-- candidate per-character tables --")
    b_data = _buf("sfa3", "data")
    n = _table_score(b_data, DEMO_TABLE)
    check(f"table 0x{DEMO_TABLE:06X} entry count", n, DEMO_TABLE_ENTRIES)

    print("\n-- worked example: table 0x146218 entry 0 --")
    addrs = table_entries(b_data, DEMO_TABLE)
    check("entry 0 address", f"0x{addrs[0]:06X}" if addrs else None, "0x146402")
    frames = decode_animation(b_data, addrs[0]) if addrs else []
    check("frame count", len(frames), 6)
    if frames:
        check("last frame loops to entry 0",
              frames[-1].get("loop_target"), addrs[0])
        check("first sprite-list header", frames[0]["sprite_list_decoded"]["header"], 0x0006)
        check("first sprite-list piece count",
              frames[0]["sprite_list_decoded"]["piece_count"], 13)

    print("\n-- box table provenance: CHAR_ID -> table_C -> variant -> 5 box tables --")
    print("   (docs/sfa3/disassembly-notes.md #5.7 -- general over CHAR_ID, NOT tied")
    print("   to any sprite_viewer table: which CHAR_ID owns which table is [OPEN])")
    boxes0 = box_tables_for_char(b_data, 0)
    check("CHAR_ID 0 box tables resolve", boxes0 is not None, True)
    if boxes0:
        check("CHAR_ID 0 vuln1 table addr", f"0x{boxes0['vuln1']:06X}", "0x100256")
        check("CHAR_ID 0 attack table addr", f"0x{boxes0['attack']:06X}", "0x10082E")
        v1_id1 = box_entry(b_data, boxes0["vuln1"], 1, "vuln1")
        check("CHAR_ID 0 vuln1 id=1 box (x,y,w,h)", v1_id1, (-6, 83, 9, 8))
        v1_id0 = box_entry(b_data, boxes0["vuln1"], 0, "vuln1")
        check("CHAR_ID 0 vuln1 id=0 is the disabled (all-zero) box", v1_id0, (0, 0, 0, 0))

    print("\n-- box table CHAR_ID holes/duplicates cross-validate against char-id.md's")
    print("   independently-derived 0x3DEA table (same index space, same holes) --")
    bases = [box_char_base(b_data, i) for i in range(BOX_TABLE_C_COUNT)]
    check("alias: base[18] == base[0]  (char-id.md: slot 18 is 0x0000)", bases[18], bases[0])
    check("alias: base[20] == base[0]  (char-id.md: slot 20 is 0x0000)", bases[20], bases[0])
    check("alias: base[23] == base[0]  (char-id.md: slot 23 is 0x0000)", bases[23], bases[0])
    check("alias: base[19] == base[17] (char-id.md: 0525 at 17,19)", bases[19], bases[17])
    check("alias: base[30] == base[22] (char-id.md: 05C5 at 22,30,31)", bases[30], bases[22])
    check("alias: base[31] == base[22] (char-id.md: 05C5 at 22,30,31)", bases[31], bases[22])

    print("\n-- box-id GROUP table: frame +0x08 is a group index, not a box id --")
    grp0 = box_id_group_table(b_data, 0)
    check("CHAR_ID 0 group table addr", f"0x{grp0:06X}" if grp0 else None, "0x100074")
    check("group 0 disables every box", box_id_group(b_data, grp0, 0), (0, 0, 0, 0))
    check("group 1 = (1,1,1,1)", box_id_group(b_data, grp0, 1), (1, 1, 1, 1))
    check("group 3 = (3,0,0,3) -- vuln2/vuln3 off, so a group is NOT one id "
          "broadcast four ways", box_id_group(b_data, grp0, 3), (3, 0, 0, 3))

    print("\n-- CHAR_ID -> animation-set header (0x0DD412, DATA view) -- THE BINDING --")
    sets = char_id_anim_sets(b_data)
    check("32 headers resolve", len(sets), 32)
    check("CHAR_ID 0 header addr", f"0x{char_id_anim_header(b_data, 0):06X}", "0x1461E8")
    check("CHAR_ID 0, A-ism, column 0 is the worked-example table",
          f"0x{sets[0]['A'][0]:06X}", f"0x{DEMO_TABLE:06X}")
    # The ISM row is the whole reason two roster slots exist for one
    # character. If this ever stops holding, the X-ism slots silently take
    # the A-ism boxes.
    check("CHAR_ID 4 (Chun-Li) has an X-ism-specific animation table",
          sets[4]["X"][0] != sets[4]["A"][0], True)
    check("CHAR_ID 6 (Sodom) has an X-ism-specific animation table",
          sets[6]["X"][0] != sets[6]["A"][0], True)
    check("...and CHAR_ID 4 is the ONE character with a variant-specific box "
          "anchor, which is the same character",
          [i for i in range(BOX_TABLE_C_COUNT)
           if len({box_char_base(b_data, i, v) for v in BOX_VARIANT_OFFSETS}) > 1],
          [4])
    # Only column 0 ever holds one of the roster tables. Columns 1-3 are real
    # pointers to other animation tables, but not to any the viewer carries --
    # so binding on "appears anywhere in the header" would over-match.
    from cps2.anim import SLOT_TABLES        # deferred: cps2.anim imports this module
    roster = {addr for _, addr in SLOT_TABLES}
    cols = {c for cid in sets for ism in sets[cid]
            for c, v in enumerate(sets[cid][ism]) if v in roster}
    check("only column 0 holds a roster animation table", sorted(cols), [0])

    print("\n-- CHAR_ID -> animation table (0x0AA644, CODE view) -- cross-reference --")
    anim_tables = char_id_anim_tables(b_code)
    check("32 entries", len(anim_tables), 32)
    check("CHAR_ID 0 -> the worked-example table", f"0x{anim_tables[0]:06X}",
          f"0x{DEMO_TABLE:06X}")
    check("every entry is inside the image",
          all(0x100000 < a < len(b_code) for a in anim_tables), True)
    disagree = [i for i in range(32) if anim_tables[i] != sets[i]["A"][0]]
    check("agrees with the header table's A-ism column 0 except at 19 and 21",
          disagree, [19, 21])
    # ...and the CODE view is not a formality here: read the same address
    # through the DATA view and the values are not table entries at all.
    check("the DATA view at 0x0AA644 does NOT decode as this table",
          u32(b_data, CHAR_ID_ANIM_TABLE) == anim_tables[0], False)

    print()
    print("check ok" if ok else "CHECK FAILED")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                     help="recompute every claim this tool makes; exit 1 on drift")
    ap.add_argument("--scan", action="store_true",
                     help="find candidate per-character main tables")
    ap.add_argument("--decode", nargs=2, metavar=("ADDR", "INDEX"),
                     help="decode one animation: table addr, entry index")
    ap.add_argument("--emit", nargs=2, metavar=("ADDR", "INDEX"),
                     help="ANIMS-shape JSON for one animation")
    ap.add_argument("--boxes", type=int, metavar="CHAR_ID",
                     help="print the 5 box table addresses + entries for one CHAR_ID (0..31)")
    ap.add_argument("--variant", type=int, default=0, choices=list(BOX_VARIANT_OFFSETS),
                     help="--boxes costume/variant selector (default 0)")
    ap.add_argument("--n", type=int, default=8, help="--boxes: entries to print per table")
    ap.add_argument("--hi", type=lambda s: int(s, 0), default=0x300000,
                     help="--scan upper bound (default 0x300000)")
    ap.add_argument("--min-score", type=int, default=15, help="--scan threshold")
    ap.add_argument("--limit", type=int, default=40, help="--scan print limit")
    args = ap.parse_args()

    if args.check:
        return cmd_check(args)
    if args.scan:
        return cmd_scan(args)
    if args.decode:
        args.addr, args.index = int(args.decode[0], 0), int(args.decode[1])
        return cmd_decode(args)
    if args.emit:
        args.addr, args.index = int(args.emit[0], 0), int(args.emit[1])
        return cmd_emit(args)
    if args.boxes is not None:
        args.char_id = args.boxes
        return cmd_boxes(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

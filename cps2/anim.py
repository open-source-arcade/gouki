"""SFA3 animation, sprite-piece and palette decode -- the shared core.

Extracted verbatim from `tools/sprite_viewer.py` and
`tools/roster_contact_sheet.py`, which grew it as page-generator internals
and then had to lend it to everything else: `tools/wiki_data.py`,
`tools/human_tasks.py`, `cps2/claims.py` and two test modules all imported a
PAGE GENERATOR to reach a ROM decoder.

That is why those generators could not be deleted once the wiki replaced
them -- the thing depending on them was not the page, it was this. Code that
several callers need is a library; leaving it inside one caller makes every
other caller depend on that caller's reason for existing.

Nothing here renders HTML. `view` is required on every ROM read, per
CLAUDE.md #2, and the palette convention (index `v` takes ROM word
`(16 - v) mod 16`) is documented on `rom_palette_hex`.

Stdlib only.
"""
from __future__ import annotations

import base64
import json

from cps2 import gfx
from cps2.gamepack import load_pack, repo_root
from tools import anim_from_rom as A

# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------

TICK_HZ = 59.63  # [ASSUMED] standard CPS2/arcade NTSC refresh; not independently

HOLD_DURATION = 0xFF   # "hold forever" -- not a tick count, see _tick_sum()


# ---------------------------------------------------------------------------
# Roster geometry (see tools/roster_contact_sheet.py for the provenance notes)
# ---------------------------------------------------------------------------

TOP_K = 6           # animations offered per table on the stepper
ALT_PAGE_FRAMES = 1  # frames (of the single default entry) bundled at the 3 non-default pages

PAGES = (0x00000, 0x10000, 0x20000, 0x30000)

SLOT_TABLES: list[tuple[int, int]] = [
    (0, 0x146218),
    (1, 0x152DD4),
    (2, 0x15C5FC),
    (3, 0x167CE0),
    (4, 0x1713D8),
    (5, 0x176A36),
    (6, 0x1856A6),
    (7, 0x18EFFC),
    (8, 0x193060),
    (9, 0x1A5F1C),
    (10, 0x1AF816),
    (11, 0x1BB422),
    (12, 0x1C0874),
    (13, 0x1CA20E),
    (14, 0x1CF38A),
    (15, 0x1DE8AE),
    (16, 0x1E94A2),
    (17, 0x1F1142),
    (18, 0x1FE392),
    (19, 0x2044B8),
    (20, 0x20D396),
    (21, 0x21BE14),
    (22, 0x229478),
    (23, 0x23881C),
    (24, 0x23FE30),
    (25, 0x24BE3A),
    (26, 0x254B6C),
]

OBSERVED_ANCHOR_INDICES = {0, 1, 2, 3, 4, 6}

# The 6 table->page pairs picked by eye in an earlier session, [OBSERVED].
# build_cards cross-checks the BANK_TABLE-derived page against these and
# refuses to silently prefer the derived value over the recorded observation.
SPRITE_VIEWER_TABLES: dict[int, int] = {
    0x146218: 0x00000,
    0x152DD4: 0x00000,
    0x15C5FC: 0x00000,
    0x167CE0: 0x00000,
    0x1713D8: 0x00000,
    0x1856A6: 0x20000,
}


PALETTE_HINT: dict[int, str] = {2: "Gouki"}   # PalMod's "Akuma" is "Gouki"

# The game sets a character's page from BANK_TABLE by CHAR_ID [ROM 0x02FC84]. Every slot whose CHAR_ID is known must
# equal that row (tests/test_viewer.py). Corrected 2026-12-22: slots 13 (M. Bison, CHAR_ID 10) and 26 (Blanka, CHAR_ID
# 25) had been read with the SLOT as the row, or by eye, as 0x20000, and drew as scrambled tiles.
PAGE_PICK: dict[int, tuple[int, str]] = {
    0: (0x00000, "ANCHOR"), 1: (0x00000, "ANCHOR"), 2: (0x00000, "ANCHOR"),
    3: (0x00000, "ANCHOR"), 4: (0x00000, "ANCHOR"), 6: (0x20000, "ANCHOR"),
    5: (0x00000, "SWEEP"), 7: (0x20000, "SWEEP"), 8: (0x20000, "SWEEP"),
    9: (0x20000, "SWEEP"), 10: (0x00000, "SWEEP"), 11: (0x10000, "SWEEP"),
    12: (0x00000, "AMBIGUOUS"), 13: (0x00000, "ROM"), 14: (0x20000, "AMBIGUOUS"),
    15: (0x20000, "SWEEP"), 16: (0x00000, "SWEEP"), 17: (0x20000, "SWEEP"),
    18: (0x20000, "SWEEP"), 19: (0x00000, "AMBIGUOUS"),
    20: (0x00000, "SWEEP"), 21: (0x20000, "SWEEP"), 22: (0x00000, "SWEEP"),
    23: (0x20000, "SWEEP"), 24: (0x20000, "SWEEP"), 25: (0x00000, "SWEEP"),
    26: (0x30000, "ROM"),
}


# ---------------------------------------------------------------------------
# Tiles, frames, palettes -- from sprite_viewer
# ---------------------------------------------------------------------------

def tile_at(n: int, dx: int, dy: int) -> int:
    """The confirmed VSAV sub-tile stepping rule (wraps within a 16-tile
    ROM row rather than adding consecutively) -- reference/phobos/docs/
    vsav-sprites.html's tileAt(), reused verbatim as an engine-level
    convention, not a VSAV-specific one (docs/sfa3/animation-records.md:
    "engine-level shape transfers, gameplay-data offsets do not")."""
    return (n & ~0x0F) + (dy << 4) + ((n + dx) & 0x0F)

def _tick_sum(durs: list[int]) -> tuple[int, bool]:
    """Sum tick durations for a span of frames. A HOLD_DURATION (0xFF) frame
    does not advance on its own -- it is not "255 ticks", it is open-ended --
    so it is excluded from the sum and flagged via the returned `hold` bool
    rather than added in. Caller decides how to render an open-ended span;
    this function never fabricates a finite number for one.

    Coordinator trap this exists to avoid: naively summing 0xFF as 255 turns
    one held pose into "recovery: 269 ticks", which is nonsense."""
    total = 0
    hold = False
    for d in durs:
        if d == HOLD_DURATION:
            hold = True
        else:
            total += d
    return total, hold

def frame_data_summary(out_frames: list[dict]) -> dict:
    """Cumulative ticks + startup/active/recovery, derived from the
    per-frame attack-id span -- docs/sfa3/animation-records.md's frame
    record +0x09 (attack id) is CONFIRMED [ROM]; +0x08 (vulnerability id)
    is corrected here from "suppression flag" to a proper id, matching
    VSAV's frame-record layout (disassembly-notes.md #5.7). "Active" is the
    span from the first to the last frame carrying a nonzero attack id,
    inclusive -- not just the count of nonzero frames, because SFA3's
    per-frame duration is variable (VSAV's own doc counts FRAMES because its
    captured example happens to be 1 tick/frame throughout; ticks is the
    correct unit here and generalises to VSAV too)."""
    durs = [f["dur"] for f in out_frames]
    atk = [f["atk"] for f in out_frames]
    total, total_hold = _tick_sum(durs)
    nz = [i for i, a in enumerate(atk) if a != 0]
    if not nz:
        return {"ticks": total, "ticksHold": total_hold, "hasAttack": False,
                "startup": None, "active": None, "recovery": None, "activeSpan": None}
    i0, i1 = nz[0], nz[-1]
    startup, startup_hold = _tick_sum(durs[:i0])
    active, active_hold = _tick_sum(durs[i0:i1 + 1])
    recovery, recovery_hold = _tick_sum(durs[i1 + 1:])
    return {
        "ticks": total, "ticksHold": total_hold, "hasAttack": True,
        "startup": startup, "startupHold": startup_hold,
        "active": active, "activeHold": active_hold,
        "recovery": recovery, "recoveryHold": recovery_hold,
        "activeSpan": [i0, i1],
    }

ANIM_SET_HEADER = 0x0DD412      # 32 longs, CHAR_ID -> animation-set header
ISM_ROW = {"A": 0x00, "X": 0x10, "V": 0x20}
COLUMN_COUNT = 4

# What each header column holds. Attack-frame density per column over all 32
# CHAR_IDs: 0 is 1.2%, 1 is 0.0%, 2 is 16.9%, 3 is 18.4%. Density alone said
# only "2 and 3 attack" -- it could not say which was which. The
# identifications below are structural and each has an independent basis; see
# the wiki tiddler "SFA3 -- Which Animation Column Is Which":
#
#   0  player+0x2B0, stub 0x02A708 -- the set SLOT_TABLES already held.
#   1  player+0x2B8, stub 0x02A75E -- 48 entries for 30 of 32 CHAR_IDs, ZERO
#      attack frames in 5415, 38 of its 43 call sites in the shared +0x54
#      reel/knockdown state machine, and the only column ever loaded from the
#      OPPONENT's struct (0x02FC36) via a CHAR_ID x CHAR_ID pair table.
#   2  player+0x2B4, stub 0x02A758 -- 1220 of 1223 call sites inside a
#      per-CHAR_ID code region, size varies 39..120 with the character, and
#      the projectile spawn (0x034D58) is thrown out of it.
#   3  player+0x2BC, stubs 0x02A710/0x02A74E -- the only column with
#      per-animation cancel windows (one attribute entry per animation, exact
#      for 28 of 32 CHAR_IDs and within 2 for 32 of 32), and the ROM's own
#      developer overlay prints those two bytes under the literal ASCII label
#      "CANCEL" (0x01C992).
#
# The loader at 0x02FC4A writes these OUT OF ORDER (col1 -> +0x2B8 before
# col2 -> +0x2B4); assuming struct order swaps columns 1 and 2.
#
# "reactions", "specials" and "normals" are the genre words for those
# structures. Only "CANCEL" is a string the ROM itself contains.
COLUMN_LABEL = {
    0: "movement",
    1: "reactions",
    2: "specials",
    3: "normals",
}

# Longer form, for a UI with room for it.
COLUMN_LABEL_LONG = {
    0: "movement / neutral",
    1: "hit & throw reactions",
    2: "specials & command moves",
    3: "normals (cancelable)",
}


def viewer_tables(data_view: bytes | None = None) -> dict[int, dict]:
    """table address -> {page, tier, slot, character, charId, column, ism}.

    ALL FOUR COLUMNS of each bound slot's animation-set header, not just
    column 0. Column 0 is the only one the viewer used to carry, and it holds
    almost no attacks -- Ryu's has exactly ONE attacking animation out of 75.
    His specials and normals are in columns 2 and 3 (49% and 97% of their
    animations attack). Showing column 0 alone was showing a character with
    no moves.

    Falls back to column 0 only when no data view is supplied, so callers
    that just want the old set still work."""
    base = {addr: {"page": PAGE_PICK.get(slot, (0x00000, "AMBIGUOUS"))[0],
                   "tier": PAGE_PICK.get(slot, (0x00000, "AMBIGUOUS"))[1],
                   "slot": slot, "character": None, "charId": None,
                   "column": 0, "ism": "A"}
            for slot, addr in SLOT_TABLES}
    if data_view is None:
        return base

    import struct
    bound, _unbound = slot_char_ids(data_view)
    out = {}
    for slot, addr in SLOT_TABLES:
        info = bound.get(slot)
        meta = base[addr]
        if not info:
            out[addr] = meta          # unbound: column 0 only, as before
            continue
        cid = info["charId"]
        hdr = struct.unpack(">I", data_view[ANIM_SET_HEADER + 4 * cid:
                                            ANIM_SET_HEADER + 4 * cid + 4])[0]
        ism = (info.get("isms") or ["A"])[0][:1]
        row = ISM_ROW.get(ism, 0x00)
        for col in range(COLUMN_COUNT):
            off = hdr + row + 4 * col
            if off + 4 > len(data_view):
                continue
            caddr = struct.unpack(">I", data_view[off:off + 4])[0]
            if not (0 < caddr < len(data_view)) or caddr in out:
                continue
            out[caddr] = dict(meta, column=col, ism=ism,
                              character=info.get("romName"), charId=cid)
    return out


def viewer_page_tier() -> dict[int, str]:
    return {addr: PAGE_PICK.get(slot, (0x00000, "AMBIGUOUS"))[1]
            for slot, addr in SLOT_TABLES}


def build_tables(b: bytes, tables: dict[int, int] | None = None) -> tuple[list[dict], set[int]]:
    out_tables = []
    abs_tiles: set[int] = set()
    tiers = viewer_page_tier()
    src = tables if tables is not None else SPRITE_VIEWER_TABLES
    for tab_addr, meta in src.items():
        # A caller may pass either {addr: page} (the old shape) or
        # {addr: {page, column, ...}} (viewer_tables with a data view).
        meta = meta if isinstance(meta, dict) else {"page": meta}
        page = meta["page"]
        entries = []
        for decoded in decode_table(b, tab_addr):
            idx, a, frames = decoded["i"], decoded["addr"], decoded["frames"]
            out_frames = []
            for f in frames:
                sld = f.get("sprite_list_decoded", {})
                pieces = []
                undecoded = bool(sld.get("undecoded"))
                if not undecoded:
                    for p in sld.get("pieces", []):
                        w = (p["size"] & 0x0F) + 1
                        h = (p["size"] >> 4) + 1
                        for dy in range(h):
                            for dx in range(w):
                                abs_tiles.add(page | tile_at(p["tile"], dx, dy))
                        pieces.append([p["tile"], p["size"], p["x"], p["y"], p["ctrl"]])
                out_frames.append({
                    "addr": f["addr"],
                    "dur": f["duration"],
                    "flags": f["flags"],
                    "end": bool(f.get("end")),
                    "loop": f.get("loop_target"),
                    "sl": f.get("sprite_list", 0),
                    "hdr": sld.get("header"),
                    "undecoded": undecoded,
                    "atk": f["atk_id"],
                    "vuln": f["vuln_id"],
                    "pieces": pieces,
                })
            entries.append({
                "i": idx, "addr": a, "frames": out_frames,
                "summary": frame_data_summary(out_frames),
                # A chain that ran off the end of the ROM. Counted and shown,
                # never silently rendered as an animation with no pieces.
                "decodeError": decoded["decodeError"],
            })
        out_tables.append({
            "addr": tab_addr, "page": page, "entries": entries,
            # The character this table belongs to, from the committed human
            # answers -- the same sole authority build_cards uses. None when
            # nobody has identified the slot; the viewer then shows the
            # address rather than inventing a name.
            # Character: the metadata's own name when the caller resolved one
            # through the animation-set header (ROM), else the committed human
            # answer for a column-0 table. None when nobody knows.
            "character": meta.get("character") or _character_for_table(tab_addr),
            "pageTier": meta.get("tier") or tiers.get(tab_addr, "AMBIGUOUS"),
            "metaCharId": meta.get("charId"),
            "column": meta.get("column", 0),
            "columnLabel": COLUMN_LABEL.get(meta.get("column", 0), "?"),
            "columnLabelLong": COLUMN_LABEL_LONG.get(meta.get("column", 0), "?"),
            "ism": meta.get("ism", "A"),
        })
    return out_tables, abs_tiles


def _character_for_table(tab_addr: int) -> str | None:
    """Table address -> identified character, or None.

    Imported lazily: tools.human_tasks imports this module, so a top-level
    import would be circular. The run-time dependency is one-way -- this
    needs only the committed answer file."""
    from tools import human_tasks

    answers = human_tasks.answers("sfa3", "char-id")
    for slot, addr in SLOT_TABLES:
        if addr == tab_addr:
            return answers.get(slot)
    return None

def build_tile_blob(pixel_nibbles: bytes, abs_tiles: set[int]) -> tuple[list[int], str]:
    """Sorted tile list + one base64 blob, 128 packed bytes (2 px/byte,
    high nibble first) per tile in list order."""
    tile_list = sorted(abs_tiles)
    packed = bytearray(len(tile_list) * 128)
    for i, t in enumerate(tile_list):
        block = gfx.tile_pixels(pixel_nibbles, t)
        base = i * 128
        for j in range(128):
            packed[base + j] = (block[j * 2] << 4) | block[j * 2 + 1]
    return tile_list, base64.b64encode(bytes(packed)).decode("ascii")

def rom_palette_hex(data_view: bytes, off: int, color_count: int = 16) -> str:
    """3 hex chars (R,G,B) per colour, brightness nibble dropped -- matches
    reference/phobos/docs/vsav-sprites.html's romPalette() JS convention.
    `off` is an ABSOLUTE maincpu address, big-endian words: verified against
    Ryu's "X-Ism Punch" at 0x32C0D2 -- words[2:8] read back exactly 0EA7
    0D85 0A53 0842 0530 0FFF, a skin ramp ending in white.

    CORRECTION. This docstring used to call words 0-1 "a background/outline
    pair". Word 0 is not a colour at all: it is a sequential palette-LINE
    COUNTER, running 0000, 0001, 0002 ... at 0x20 stride and resetting every
    30 lines -- one character block. It occupies CPS2 index 0, the
    transparent index, which is never sampled; that is why the game can keep
    bookkeeping there and why nothing ever rendered wrong on its account.

    THE LINE IS STORED IN REVERSE INDEX ORDER. On-screen index `v` takes ROM
    word `(16 - v) mod 16`, not word `v`. This is [MEASURED], not inferred:
    capcomcolors' Ryu X-Ism Punch GIF was LZW-decoded, its pose located in
    our own data by mask overlap (IoU 0.842, table 0x146218 entry 10), and
    the index->colour correspondence read off pixel by pixel. The rule held
    for 10 of 10 indices that carried enough pixels to measure.

    Everything already known falls into place under it. `raw = v ^ 0xF` is
    the pre-XOR nibble `cps2.gfx` decodes, so the rule is equivalently
    `word[raw + 1]`: raw 0-14 take words 1-15 -- the fifteen colours -- and
    raw 15 takes word 0, the palette-LINE COUNTER, which is exactly the
    transparent index and is never drawn. That is why blank tiles decode to
    raw 15, why capcomcolors' colour sets are 15 wide and never 16, and why
    word 0 can hold bookkeeping at all.

    What this fixes: rendering `word[v]` directly gave Ryu a brown gi and
    white gloves where the gi is white and the gloves are red. That symptom
    was recorded for months as "none of the palettes tried was correct" and
    blamed in turn on the transparent index, a 9-word header, a +-1 shift,
    and the brightness nibble. It was none of those; the line simply runs
    the other way.

    All 16 words are returned, in ON-SCREEN index order, so callers index
    `pal[v]` directly and nothing downstream needs to know."""
    out = []
    for v in range(color_count):
        i = (16 - v) % 16
        w = (data_view[off + i * 2] << 8) | data_view[off + i * 2 + 1]
        r, g, b = (w >> 8) & 0xF, (w >> 4) & 0xF, w & 0xF
        out.append(f"{r:X}{g:X}{b:X}")
    return "".join(out)

def build_palettes(data_view: bytes) -> list[list]:
    """Every selectable palette: character bodies, stages, and UI.

    Each row is `[label, absolute_address, hex48, category]`.

    CHARACTER rows come from `capcomcolors-sfa3.json` -- block bases located
    by matching colour sets against ROM bytes, six ISM/button groups each.

    STAGE and UI rows come from PalMod's `Stages` and `Bonus Palettes` units,
    whose offsets are keyed to the standalone sz3.09c file and are converted
    through the pack's [parts] table. Only the FIRST 16-colour line of each
    row is offered: many are multi-line (Character Select Icons is 160
    colours, ten lines), and a sprite is drawn with one line at a time.

    NO STAGE ART COMES WITH THESE. PalMod's rows carry `has_sprite` and an
    `image_index`, but those point into PalMod's own asset files, not into
    anything this repo decodes. SFA3's stage tilemaps and layer geometry are
    undecoded, so a stage palette can be applied to a sprite and inspected,
    and that is all -- no stage renders."""
    src = repo_root() / "games" / "sfa3" / "sources" / "capcomcolors-sfa3.json"
    with src.open() as fh:
        data = json.load(fh)
    stride = int(data["layout"]["group_stride"], 16)
    groups = data["layout"]["group_order"]
    out = []
    for character, blk in sorted(data["blocks"].items(), key=lambda kv: kv[1]["index"]):
        base = int(blk["base"], 16)
        for gi, group in enumerate(groups):
            addr = base + gi * stride
            out.append([f"{character} - {group}", addr,
                        rom_palette_hex(data_view, addr), "character"])
    out.extend(_palmod_extra_palettes(data_view))
    return out


def _norm(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


# Where the two naming systems genuinely disagree rather than abbreviate.
# The human answers use the name the GAME shows; capcomcolors uses the name
# its author filed under. Everything else resolves by prefix.
_NAME_ALIASES = {"ehonda": "edmondhonda"}


def character_palette_ids(character: str, palettes: list[list]) -> list[int]:
    """Indices of `character`'s own six palettes, or [] if none resolve.

    Name reconciliation lives in `cps2.names`, not here. A prefix match
    written inline once found nothing for 9 of 20 characters and fell back to
    "keep the previous palette" -- a page that looked right while showing the
    wrong character's colours. Returning [] is a real answer the caller must
    handle."""
    from cps2 import names

    by_block: dict[str, list[int]] = {}
    for i, row in enumerate(palettes):
        if row[3] != "character":
            continue
        by_block.setdefault(row[0].rsplit(" - ", 1)[0], []).append(i)
    hit = names.resolve(character, by_block)
    return by_block.get(hit, []) if hit else []


def _same_character(human: str, block: str) -> bool:
    """Do a human roster answer and a capcomcolors block name name the same
    person? Same resolution order as character_palette_ids()."""
    cands = [_norm(human)]
    if "(" in human:
        cands.append(_norm(human.split("(", 1)[1].split(")")[0]))
        cands.append(_norm(human.split("(")[0]))
    cands += [_NAME_ALIASES[c] for c in list(cands) if c in _NAME_ALIASES]
    nb = _norm(block)
    return any(nb and c and (nb == c or nb.startswith(c) or c.startswith(nb))
               for c in cands)


# ---------------------------------------------------------------------------
# Slot -> CHAR_ID -> hitbox rectangles
# ---------------------------------------------------------------------------
# THE BINDING. Everything below exists because the viewer indexes animations
# by ANIMATION-TABLE SLOT and the box tables are indexed by CHAR_ID, and until
# this was found nothing in the repo joined the two -- which is why
# sprite_viewer reported `boxGeomResolvedAnims: 0` and drew nothing.
#
# The join is CHAR_ID -> a 0x30-byte animation-set HEADER (3 ISM rows x 4
# columns) through the 32-entry pointer table at 0x0DD412, whose column 0 is
# the animation table the viewer renders -- see tools/anim_from_rom.py's
# ANIM_HEADER_TABLE_C. Reversing it gives slot -> (CHAR_ID, ism). It is not
# injective in either direction and every failure is handled explicitly:
#
#  * 3 of the 27 slots (12, 14, 19) are named by NO CHAR_ID in any ISM row.
#    They get no boxes and the page says which and why.
#  * 4 CHAR_IDs (0, 18, 20, 23) share CHAR_ID 0's table -- the same alias
#    indices BOX_TABLE_C and the 0x3DEA word table show. Slot 0 is therefore
#    claimed by four CHAR_IDs; the tie is broken by the committed human answer
#    agreeing with the ROM body-palette name, never by "take the lowest".
#    (All four happen to share CHAR_ID 0's box tables, so the rectangles would
#    be identical either way -- but the CHAR_ID shown to the reader would not.)
#  * A slot reached only through the X-ism row is that character's X-ism sprite
#    set, and takes the X-ism BOX VARIANT with it. Slots 5 and 8 are exactly
#    this: Chun-Li's and Sodom's X-ism tables. Chun-Li is also the one CHAR_ID
#    whose box anchor is variant-specific, so this is a difference that shows.

BOX_COLOUR_ROLE = {                      # -> the page's ID_COLOR keys
    "vuln1": "vuln", "vuln2": "vuln", "vuln3": "vuln",
    "push_throw": "push", "attack": "atk",
}

# master[3] of the palette-script master table (wiki tiddler "SFA3 Stage, HUD
# and Character Select -- First Pass" section 3): a 32-entry word-offset table
# of per-CHAR_ID BODY palettes, in the DATA view.
BODY_PALETTE_TABLE = 0x32C094


def char_id_body_palettes(data_view: bytes) -> list[int]:
    """CHAR_ID -> the absolute address of its body-palette line.

    Self-relative WORD offsets from the table's own base, and the resulting
    pointer is PalMod's line start + 2 -- the loader copies 16 words starting
    one word in, past the palette-line counter word (same tiddler, section 0)."""
    base = BODY_PALETTE_TABLE
    return [base + ((data_view[base + 2 * k] << 8) | data_view[base + 2 * k + 1])
            for k in range(32)]


def char_id_names(data_view: bytes) -> list[str | None]:
    """CHAR_ID -> capcomcolors block name, or None.

    This is the verification leg, not an oracle: `capcomcolors-sfa3.json`'s
    block bases were located by matching an EXTERNAL colour reference against
    ROM bytes, entirely independently of the body-palette table read here. A
    CHAR_ID whose body-palette pointer lands exactly on `block base + 2` is
    confirmed by two sources that never saw each other."""
    src = repo_root() / "games" / "sfa3" / "sources" / "capcomcolors-sfa3.json"
    with src.open() as fh:
        blocks = json.load(fh)["blocks"]
    by_addr = {int(v["base"], 16) + 2: k for k, v in blocks.items()}
    return [by_addr.get(p) for p in char_id_body_palettes(data_view)]


def slot_char_ids(data_view: bytes) -> tuple[dict, dict]:
    """(slot -> {charId, isms, variant, romName, how}, slot -> why unbound).

    `how` is the evidence tier and travels to the page, because they are not
    equally strong:
      UNIQUE  -- exactly one CHAR_ID's header names this table. Pure [ROM].
      ISM     -- same, and only through a non-A-ism row, so the slot is that
                 character's ISM-specific sprite set and takes the matching
                 box variant. Pure [ROM].
      SHARED  -- several CHAR_IDs name it (the alias slots); the tie is broken
                 by the committed human answer agreeing with the ROM
                 body-palette name. [ROM] + [OBSERVED].
    A slot no rule resolves is returned in the second dict with its reason and
    draws nothing."""
    from tools import human_tasks

    answers = human_tasks.answers("sfa3", "char-id")
    names = char_id_names(data_view)
    sets = A.char_id_anim_sets(data_view)

    # Column 0 only -- --check asserts no other column ever holds a roster
    # table, so widening this would only ever over-match.
    owners: dict[int, list[tuple[int, str, int]]] = {}
    for cid, rows in sets.items():
        for ism, _row, variant in A.ISM_ROWS:
            owners.setdefault(rows[ism][0], []).append((cid, ism, variant))

    def _bind(slot, cid, entries, how):
        variants = {v for c, _i, v in entries if c == cid}
        bases = {A.box_char_base(data_view, cid, v) for v in variants}
        if len(bases) > 1:
            # Would mean one animation table serving two ISMs whose box
            # anchors differ -- no character in this ROM does that, and if one
            # ever did, picking either anchor would be a coin toss.
            return None
        isms = sorted({i for c, i, _v in entries if c == cid})
        return {"charId": cid, "isms": isms, "variant": sorted(variants)[0],
                "romName": names[cid], "how": "ISM" if "A" not in isms else how}

    bound: dict[int, dict] = {}
    unbound: dict[int, str] = {}
    for slot, addr in SLOT_TABLES:
        entries = owners.get(addr, [])
        cids = sorted({c for c, _i, _v in entries})
        if not cids:
            unbound[slot] = (
                "column 0 of no CHAR_ID's animation-set header (0x0DD412), in "
                "any of its three ISM rows, is this table -- so nothing in the "
                "ROM says which character's box tables it belongs to")
            continue
        if len(cids) == 1:
            got = _bind(slot, cids[0], entries, "UNIQUE")
            if got:
                bound[slot] = got
            else:
                unbound[slot] = (
                    f"CHAR_ID {cids[0]} reaches this table through ISM rows whose "
                    "box variants disagree, so no box anchor is chosen")
            continue
        human = answers.get(slot)
        if not human:
            unbound[slot] = (
                f"{len(cids)} CHAR_IDs ({', '.join(map(str, cids))}) share this "
                "animation table and no committed human answer exists for the "
                "slot, so the tie cannot be broken")
            continue
        hits = [c for c in cids if names[c] and _same_character(human, names[c])]
        if len(hits) == 1:
            got = _bind(slot, hits[0], entries, "SHARED")
            if got:
                bound[slot] = got
                continue
        unbound[slot] = (
            f"{len(cids)} CHAR_IDs share this animation table and the human "
            f"answer {human!r} matches {len(hits)} of their ROM body-palette "
            "names -- ambiguous, so no box table is chosen")
    return bound, unbound


def box_context(data_view: bytes, char_id: int, variant: int = 0) -> dict | None:
    """The two per-CHAR_ID tables a frame's two id bytes are read through.

    `variant` is the ISM-selected costume/box variant (0/4/8 = A/X/V, chosen
    at 0x02AD52 by the same player+0x132 byte that chooses the animation-set
    header ROW) -- so it must be the variant the slot's own ISM row implies,
    not a default."""
    tables = A.box_tables_for_char(data_view, char_id, variant)
    groups = A.box_id_group_table(data_view, char_id)
    if tables is None or groups is None:
        return None
    return {"tables": tables, "groups": groups}


def frame_boxes(data_view: bytes, ctx: dict, group_id: int, atk_id: int) -> list[list]:
    """One frame's rectangles, in the SPRITE VIEWER's world space.

    Returned as `[role, cx, cy, rx, ry]`: a CENTRE and two RADII, not a corner
    and a size, and `cy` already negated. See BOX_CONVENTION below for where
    every part of that comes from -- it is taken from a working renderer, not
    guessed, and it is checked against the sprites at build time."""
    out = []
    ids = A.box_id_group(data_view, ctx["groups"], group_id)
    for slot, box_id in zip(A.BOX_ID_GROUP_SLOTS, ids):
        if not box_id:
            continue
        cx, cy, rx, ry = A.box_entry(data_view, ctx["tables"][slot], box_id, slot)
        if not (rx or ry):
            continue                      # an explicitly disabled box
        out.append([BOX_COLOUR_ROLE[slot], cx, -cy, rx, ry])
    if atk_id:
        cx, cy, rx, ry = A.box_entry(data_view, ctx["tables"]["attack"], atk_id, "attack")
        if rx or ry:
            out.append([BOX_COLOUR_ROLE["attack"], cx, -cy, rx, ry])
    return out


# The convention, and its source. NOT assumed -- read out of
# reference/fbneo-rr/fbneo-training-mode/hitboxes/cps2-hitboxes.lua, which is
# a working SFA3 hitbox renderer, and then checked against this repo's own
# sprite geometry by box_convention_evidence() below.
#
#   * The four signed words of a box entry are (val_x, val_y, rad_x, rad_y) --
#     the lua's post-process block gives an sfa3 profile no `box` overrides, so
#     it takes the defaults `val_x=0x0, val_y=0x2, rad_x=0x4, rad_y=0x6`,
#     read with `rws`/`rw` (words), `radscale = 1` (pixels, unscaled).
#     tools/anim_from_rom.py's box_entry() calls them (x, y, w, h); they are a
#     CENTRE and two RADII, so the box is `val +- rad`, 2*rad wide.
#   * `define_box`: `left = val_x - rad_x`, `right = val_x + rad_x`,
#     `top = val_y - rad_y`, `bottom = val_y + rad_y`.
#   * Y IS NEGATED: `box.val_y = obj.pos_y - box.val_y`. Game Y grows UP from
#     the character's feet (the lua's get_y() flips it into screen space); the
#     sprite viewer's world Y grows DOWN from the same origin. So the viewer's
#     centre is -val_y.
#   * FLIP is `box.val_x = obj.pos_x + box.val_x * obj.flip_x`, flip_x = -1 --
#     a reflection of the centre about the object's own origin, radii
#     unchanged. That is the same reflection the viewer's
#     `screenX(x, w, flip) = -(x + w*16)` already applies to a piece spanning
#     [x, x+w*16], so the two live in one space and the flip is applied in JS
#     at draw time, not baked into the data.
BOX_CONVENTION = (
    "centre+radius, y negated into the viewer's Y-down world, flip = reflect "
    "the centre about x=0 -- reference/fbneo-rr/fbneo-training-mode/hitboxes/"
    "cps2-hitboxes.lua, sfa3 profile + define_box['hitbox ptr']"
)


def box_convention_evidence(frames: list[tuple[list, list]]) -> dict:
    """A/B the Y sign against this repo's own sprite pixels.

    `frames` is (boxes, pieces) pairs. For every frame carrying a push box,
    ask whether that box's vertical span falls inside the span the frame's
    own sprite pieces occupy -- under the adopted sign, and under the
    opposite one. A pushbox is the right probe: it is the character's
    physical body, so it must sit inside the drawn body.

    This check CAN fail, which is the point (CLAUDE.md #4): negate the sign in
    frame_boxes() and `agree` collapses while `flipped` takes over. It is not
    a proof of the convention -- it is a falsifiable consequence of it that
    the other reading does not share."""
    margin = 12
    agree = flipped = total = 0
    for boxes, pieces in frames:
        push = next((b for b in boxes if b[0] == "push"), None)
        if push is None or not pieces:
            continue
        # piece = [tile, size, x, y, ctrl]; size's high nibble is height-1.
        tops = [p[3] for p in pieces]
        bottoms = [p[3] + ((p[1] >> 4) + 1) * 16 for p in pieces]
        sy0 = min(tops) - margin
        sy1 = max(bottoms) + margin
        _, _, cy, _, ry = push
        total += 1
        agree += (sy0 <= cy - ry and cy + ry <= sy1)
        flipped += (sy0 <= -cy - ry and -cy + ry <= sy1)
    return {"frames": total, "agree": agree, "flipped": flipped}


def attach_boxes(tables: list[dict], data_view: bytes) -> tuple[list, dict]:
    """Resolve every frame's rectangles and hang them on `tables` as DATA.

    Returns (box_sets, stats). Frames index into `box_sets` through `bs`
    rather than carrying their own copy: the same pose repeats constantly, so
    a shared table is both smaller on the page and easier to audit -- there
    are a few hundred distinct box sets behind several thousand frames.

    A table with no CHAR_ID binding gets `charId: None` and a `boxNote` saying
    why, and every one of its frames omits `bs`. That is the whole handling of
    the unresolved case; nothing downstream invents a rectangle."""
    bound, unbound = slot_char_ids(data_view)
    slot_of = {addr: slot for slot, addr in SLOT_TABLES}
    # A character's columns 1-3 are NOT in SLOT_TABLES -- that list only ever
    # held column 0 -- so a slot lookup finds nothing for them and they would
    # get no rectangles at all. They are exactly the tables that need them:
    # column 0 holds 1.1% attacking animations, columns 2 and 3 hold 17-18%.
    # build_tables carries the header-derived CHAR_ID on each table, so bind
    # through that when there is no slot, reusing that character's own
    # variant and ISM.
    by_cid = {}
    for info in bound.values():
        by_cid.setdefault(info["charId"], info)
    ctx_by_cid: dict[tuple[int, int], dict | None] = {}

    box_sets: list[list] = []
    seen: dict[tuple, int] = {}
    evidence_input: list[tuple[list, list]] = []
    n_frames_with_boxes = 0
    n_anims = 0

    for t in tables:
        slot = slot_of.get(t["addr"])
        binding = bound.get(slot) if slot is not None else None
        if binding is None and t.get("metaCharId") is not None:
            binding = by_cid.get(t["metaCharId"])
        t["slot"] = slot
        t["charId"] = binding["charId"] if binding else None
        t["romName"] = binding.get("romName") if binding else None
        t["boxHow"] = binding["how"] if binding else None
        t["isms"] = binding["isms"] if binding else None
        t["boxVariant"] = binding["variant"] if binding else None
        t["boxNote"] = None if binding else (
            unbound.get(slot) if slot is not None else
            "this table is not one of the 27 roster slots, so it has no slot "
            "to bind")
        ctx = None
        if binding:
            cid, variant = binding["charId"], binding["variant"]
            if (cid, variant) not in ctx_by_cid:
                ctx_by_cid[(cid, variant)] = box_context(data_view, cid, variant)
            ctx = ctx_by_cid[(cid, variant)]
            if ctx is None:
                t["charId"] = None
                t["boxNote"] = (
                    f"CHAR_ID {cid} binds, but its box tables do not resolve "
                    "(BOX_TABLE_C or the box-id group table points out of range)")
        for e in t["entries"]:
            any_box = False
            for f in e["frames"]:
                if ctx is None:
                    continue
                rects = frame_boxes(data_view, ctx, f["vuln"], f["atk"])
                if not rects:
                    continue
                key = tuple(tuple(r) for r in rects)
                idx = seen.get(key)
                if idx is None:
                    idx = seen[key] = len(box_sets)
                    box_sets.append(rects)
                f["bs"] = idx
                n_frames_with_boxes += 1
                any_box = True
                evidence_input.append((rects, f["pieces"]))
            if any_box:
                n_anims += 1

    stats = {
        "slotsBound": len(bound),
        "slotsUnbound": len(unbound),
        "slotsBoundUnique": sum(1 for v in bound.values() if v["how"] == "UNIQUE"),
        "slotsBoundShared": sum(1 for v in bound.values() if v["how"] == "SHARED"),
        "slotsBoundIsm": sum(1 for v in bound.values() if v["how"] == "ISM"),
        "boxSets": len(box_sets),
        "framesWithBoxes": n_frames_with_boxes,
        "animsWithBoxes": n_anims,
        "unbound": {str(k): v for k, v in sorted(unbound.items())},
        "convention": box_convention_evidence(evidence_input),
    }
    return box_sets, stats


def _palmod_extra_palettes(data_view: bytes) -> list[list]:
    """Stage and UI palettes from PalMod's non-character units."""
    path = repo_root() / "games" / "sfa3" / "sources" / "palmod-sfa3.json"
    if not path.is_file():
        return []
    with path.open() as fh:
        record = json.load(fh)
    base = load_pack("sfa3").get("parts.sz3_09c")
    category = {"Stages": "stage", "Bonus Palettes": "ui"}
    rows = []
    for entry in record["palettes"]:
        kind = category.get(entry.get("character"))
        if kind is None:
            continue
        addr = base + entry["file_offset"]
        if addr + 32 > len(data_view):
            continue
        label = f"{entry['group']} - {entry['name']}"
        rows.append([label, addr, rom_palette_hex(data_view, addr), kind])
    return rows


def decode_table(b: bytes, addr: int) -> list[dict]:
    """Every entry of one candidate table, each with its full frame chain
    decoded (reuses tools/anim_from_rom.py's decode_animation verbatim).

    `_valid_frame` (anim_from_rom.py) only bounds-checks an entry's FIRST
    frame; `decode_frames` then walks a linked chain up to 64 records with
    no re-validation of later links. For 2 of these 27 tables (0x1C0874,
    0x1CF38A -- new territory this scan never walked before: the original
    6-table sprite_viewer.py page never hit this), a fraction of entries
    chain into a sprite-list pointer past the end of the ROM buffer and
    `decode_animation` raises IndexError. That is treated here as a HARD
    DECODE FAILURE for that one entry, not silently as "0 pieces" and not
    papered over with a truncated/partial chain -- `decodeError: True` is
    recorded and surfaced in table_stats() (CLAUDE.md: zero is a result,
    report it explicitly). The entry naturally ranks last (0 pieces) and is
    unlikely to be offered on the stepper, but it is COUNTED, not hidden."""
    out = []
    for idx, a in enumerate(A.table_entries(b, addr)):
        try:
            frames = A.decode_animation(b, a)
            out.append({"i": idx, "addr": a, "frames": frames, "decodeError": False})
        except IndexError:
            out.append({"i": idx, "addr": a, "frames": [], "decodeError": True})
    return out

def first_frame_piece_count(entry: dict) -> int:
    if not entry["frames"]:
        return 0
    sld = entry["frames"][0].get("sprite_list_decoded", {})
    if sld.get("undecoded"):
        return 0
    return len(sld.get("pieces", []))

def table_stats(entries: list[dict]) -> dict:
    """Full-corpus stats for the WHOLE table (not just the K entries
    rendered) -- CLAUDE.md's "report zero as a number" rule applies to the
    entries and frames that are NOT selected too, not only the ones shown."""
    n_entries = len(entries)
    n_frames = sum(len(e["frames"]) for e in entries)
    n_frames_with_pieces = 0
    n_entries_with_any_piece = 0
    n_decode_errors = sum(1 for e in entries if e.get("decodeError"))
    for e in entries:
        any_piece = False
        for f in e["frames"]:
            sld = f.get("sprite_list_decoded", {})
            if not sld.get("undecoded") and sld.get("pieces"):
                n_frames_with_pieces += 1
                any_piece = True
        if any_piece:
            n_entries_with_any_piece += 1
    return {
        "entries": n_entries,
        "frames": n_frames,
        "framesWithPieces": n_frames_with_pieces,
        "entriesWithAnyPiece": n_entries_with_any_piece,
        "decodeErrors": n_decode_errors,
    }

def emit_frame(f: dict, page: int, abs_tiles: set[int]) -> dict:
    sld = f.get("sprite_list_decoded", {})
    undecoded = bool(sld.get("undecoded"))
    pieces = []
    if not undecoded:
        for p in sld.get("pieces", []):
            w = (p["size"] & 0x0F) + 1
            h = (p["size"] >> 4) + 1
            for dy in range(h):
                for dx in range(w):
                    abs_tiles.add(page | tile_at(p["tile"], dx, dy))
            pieces.append([p["tile"], p["size"], p["x"], p["y"], p["ctrl"]])
    return {
        "addr": f["addr"], "dur": f["duration"], "flags": f["flags"],
        "end": bool(f.get("end")), "loop": f.get("loop_target"),
        "sl": f.get("sprite_list", 0), "hdr": sld.get("header"),
        "undecoded": undecoded, "atk": f["atk_id"], "vuln": f["vuln_id"],
        "pieces": pieces,
    }

def build_cards(b: bytes, b_code: bytes) -> tuple[list[dict], set[int]]:
    rows = A.bank_table(b_code)
    abs_tiles: set[int] = set()
    cards = []
    # Imported HERE, not at module scope: tools/human_tasks.py imports THIS
    # module (for build_cards/build_palettes/PAGES), so a top-level import
    # would be circular. The dependency is genuinely one-way at run time --
    # this function needs only the committed answer file.
    from tools import human_tasks as HT

    # The human answers are the sole authority on slot -> character.
    identified = HT.answers("sfa3", "char-id")
    for idx, addr in SLOT_TABLES:
        name = identified.get(idx)
        status = "ANSWERED" if name else "UNANSWERED"
        entries = decode_table(b, addr)
        stats = table_stats(entries)
        bank_derived_page = rows[idx]["page"]
        if idx in OBSERVED_ANCHOR_INDICES and bank_derived_page != SPRITE_VIEWER_TABLES[addr]:
            # Should never happen (that's exactly the 6/6 match claims.py
            # checks) -- if it ever does, do not silently trust the derived
            # value over the recorded observation.
            raise ValueError(
                f"slot {idx} (0x{addr:06X}): BANK_TABLE-derived page 0x{bank_derived_page:05X} "
                f"disagrees with sprite_viewer.py's OBSERVED page "
                f"0x{SPRITE_VIEWER_TABLES[addr]:05X} -- investigate before rendering"
            )
        derived_page, page_anchor = PAGE_PICK.get(idx, (bank_derived_page, "AMBIGUOUS"))

        ranked = sorted(entries, key=lambda e: (-first_frame_piece_count(e), e["i"]))
        top = ranked[:TOP_K]

        anims = []
        for e in top:
            out_frames = [emit_frame(f, derived_page, abs_tiles) for f in e["frames"]]
            anims.append({
                "i": e["i"], "addr": e["addr"], "frames": out_frames,
                "summary": frame_data_summary(out_frames),
                "firstFramePieces": first_frame_piece_count(e),
            })

        # Alt-page preview: the single default (top-ranked) entry's first
        # frame ONLY, bundled at the 3 non-default candidate pages, so the
        # page selector shows real art for at least one pose without
        # bundling every candidate page for every stepped animation.
        alt_pages = {}
        if top:
            default_first = top[0]["frames"][:ALT_PAGE_FRAMES]
            for cand in PAGES:
                if cand == derived_page:
                    continue
                out_frames = [emit_frame(f, cand, abs_tiles) for f in default_first]
                alt_pages[cand] = out_frames

        cards.append({
            "idx": idx, "addr": addr, "name": name, "status": status,
            "page": derived_page, "pageAnchor": page_anchor,
            "bankDerivedPage": bank_derived_page,
            "altPages": alt_pages,
            "stats": stats, "anims": anims,
            "maxFirstFramePieces": anims[0]["firstFramePieces"] if anims else 0,
            "paletteHint": PALETTE_HINT.get(idx),
        })
    return cards, abs_tiles

#!/usr/bin/env python3
"""Human identification tasks -- generate, render, merge, check.

    python3 tools/human_tasks.py --generate --game sfa3 [--topic char-id]
        (re)generate a topic's task set from committed ROM/game-pack data,
        merging into games/<id>/sources/human-<topic>.json per the merge
        rules below -- never overwrites an existing answer.

    python3 tools/human_tasks.py --render --game sfa3
        emit docs/sfa3/identify.html -- self-contained, no network.

    python3 tools/human_tasks.py --merge <downloaded.json> --game sfa3
        import a browser session's exported answers into the committed
        sources (one topic file per task_kind found in the download).

    python3 tools/human_tasks.py --check [--game sfa3] [--topic char-id]
        recompute evidence hashes, report answered/unanswered/stale/
        undecodable counts, hard-fail on unflagged drift.

Implements `docs/superpowers/specs/2026-08-07-human-identification-tasks-
design.md`. Read that spec before changing this file -- this is the
implementation, not a redesign.

WHAT THIS BUILD COVERS. Three of the spec's four generator kinds are wired
up: `char_id_binding` (topic `char-id`), `entity_class` (topic
`entity-class`), and `default_palette` (topic `default-palette`).
`default_palette` is no longer `[OPEN]` -- the incident that motivates it is
the animation-records.md "Palette mismatch" investigation (2026-08-07):
Ryu's table renders with a plausible-but-wrong colour under every uniform
correction tried (wrong transparent index, a hidden header, a +-1 word
shift/rotation, the brightness nibble -- all ruled out by rendering; a
per-character alias hack was implemented and rejected as a special case).
The live hypothesis, from the user's own roster identification, is that
SFA3 sprite sets are ISM-paired (Chun-Li owns slots 4 and 5, Sodom 7 and 8
-- one per ISM), so a table may simply be getting a different ISM's palette
than the one it belongs to. `gen_default_palette` tests exactly this: one
task per animation-table slot that already has a CONFIRMED
`char_id_binding` answer (gated on the COMMITTED `human-char-id.json`, per
spec section 3.1's pipeline ordering -- not a second copy of the seed
table), showing that character's own six ISM/button body palettes
(`games/sfa3/sources/palmod-sfa3.json`'s per-character group structure,
looked up per character, never hardcoded to one character's offsets) so a
human can judge whether the paired ISM palette is the one that actually
looks right. `NONE` is a first-class, expected-possible answer here, not a
formality: it would mean ISM-pairing is not the (whole) explanation.
`alias_stance` remains `[OPEN]` -- it needs the shared-parameter-value/
tile-overlap pairing logic from char-id.md's "duplicated values" table, not
yet built. `--check-tags` (spec section 5, the `human_`-prefix
claims-registry lint) is also not built this pass -- nothing in this file
feeds a `cps2/claims.py` derivation yet, so there is no call graph to lint.
Both are recorded here as the actual scope boundary, not silently absent.

REUSE, NOT REIMPLEMENTATION. Every pixel this file renders comes from
`tools/roster_contact_sheet.py`'s `build_cards()` (itself built on
`tools/anim_from_rom.py` + `cps2/gfx.py`) -- the SFA3 27-slot predicted table,
the per-slot page pick, the top-ranked-entry ranking, all reused by import.
This file adds exactly one new rendering step: a silhouette-only (no
palette) PNG snapshot per task, using `cps2.gfx.tile_pixels` and
`tools.sprite_viewer.tile_at` directly -- the same tile decode every other
page in this repo uses, not a fork of it.

STANDARDS. `cps2/` and `tools/` are stdlib-only -- the PNG writer below is a
~30-line stdlib `zlib` encoder, not a dependency. A stimulus that fails to
render is a Task with `status: "undecodable"`, counted and printed, never
silently dropped (CLAUDE.md's "zero is a result" rule, and section 7 of the
spec).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import struct
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import gfx, roms  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402
from tools import anim_from_rom as A  # noqa: E402
from cps2 import anim as SV  # noqa: E402
from cps2 import anim as RCS  # noqa: E402

# Bump whenever the *decode/render chain* used to build a stimulus changes
# (a fix in cps2/gfx.py, a change to which entry/frame/page is "canonical"
# for a task). Baked into evidence_hash so a decoder fix invalidates
# evidence_hash the same way a moved table address does (spec section 4).
DECODER_VERSION = "human_tasks.v1"

DEFAULT_ANSWERED_BY = "NBeing"

# ---------------------------------------------------------------------------
# Candidate domains
# ---------------------------------------------------------------------------
NONE_UNSURE = ["NONE", "UNSURE"]

# The 28-character SFA3 roster, games/sfa3/sources/palmod-sfa3.json's
# `character` field values minus the two non-character units ("Bonus
# Palettes", "Stages") -- matching docs/sfa3/char-id.md's "28 characters
# (PalMod)". Display labels carry the user's own word alongside PalMod's
# name where they differ (Gouki/Akuma, Balrog/Boxer) so a seeded answer's
# `value` reads the same way the user actually said it.
SFA3_ROSTER_CANDIDATES = [
    "Adon", "Balrog (Boxer)", "Birdie", "Blanka", "Cammy", "Charlie",
    "Chun-Li", "Cody", "Dan", "Dhalsim", "E. Honda", "Gen", "Gouki (Akuma)",
    "Guy", "Juli", "Juni", "Karin", "Ken", "M. Bison", "R. Mika", "Rolento",
    "Rose", "Ryu", "Sagat", "Sakura", "Sodom", "Vega", "Zangief",
]

ENTITY_CLASS_CANDIDATES = ["CHARACTER", "EFFECT", "PROJECTILE", "STAGE_ELEMENT"] + NONE_UNSURE

# SFA3's three ISMs (V, X, Z -- PalMod names Z as "A-Ism") x two body-palette
# groups (punch/kick) = six default-palette candidates per character, matching
# `games/sfa3/sources/palmod-sfa3.json`'s own `group` field values exactly (no
# renaming needed -- PalMod already calls the third ISM "A-Ism", the same name
# the user's ISM-pairing hypothesis uses).
SFA3_ISM_PALETTE_GROUPS = [
    "X-Ism Punch", "X-Ism Kick", "A-Ism Punch", "A-Ism Kick", "V-Ism Punch", "V-Ism Kick",
]
DEFAULT_PALETTE_CANDIDATES = SFA3_ISM_PALETTE_GROUPS + NONE_UNSURE

# char_id_binding's seeded/answered `value` strings carry the user's own word
# alongside PalMod's (Gouki/Akuma, Balrog/Boxer -- see SFA3_ROSTER_CANDIDATES
# above); palmod-sfa3.json's `character` field only ever uses PalMod's own
# name. This is the one place that difference needs bridging, so a
# default_palette lookup for "Gouki (Akuma)" finds Gouki's own palette rows,
# not zero rows.
SFA3_DISPLAY_TO_PALMOD_CHARACTER = {
    "Gouki (Akuma)": "Gouki",
    "Balrog (Boxer)": "Balrog",
}

TASK_KIND_TO_TOPIC = {
    "char_id_binding": "char-id",
    "default_palette": "default-palette",
    "alias_stance": "alias-stance",
    "entity_class": "entity-class",
}

# ---------------------------------------------------------------------------
# The 22 answers the user already gave, transcribed 2026-08-07 from
# docs/sfa3/char-id.md's "Roster identification -- USER-SUPPLIED" section
# (`[OBSERVED]` 2026-08-07 there), so they are recorded once, in schema, and
# never asked again. slot -> (candidate value, confidence, note). Hedge
# language is preserved, never upgraded (only slot 5 is "probable" -- the
# user's own "i think" -- every other slot's identification was stated flatly).
# ---------------------------------------------------------------------------
SFA3_CHAR_ID_SEED: dict[int, tuple[str, str, str]] = {
    0: ("Ryu", "certain",
        "Identified 2026-08-06, before this task set existed -- the original "
        "SFA3 CHAR_ID anchor (docs/sfa3/animation-records.md). Transcribed "
        "into this schema 2026-08-07."),
    1: ("Ken", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    2: ("Gouki (Akuma)", "certain",
        "User said \"Akuma\" -- PalMod's own name for this character is "
        "\"Gouki\". Transcribed 2026-08-07."),
    3: ("Charlie", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    4: ("Chun-Li", "certain",
        "First of two Chun-Li sprite-set tables -- see slot 5."),
    5: ("Chun-Li", "probable",
        "User: \"4 and 5 are both chunli? i think depending on whether u "
        "pick x or a or v she has a diff sprite.\" Hedged (\"i think\") -- "
        "recorded as probable, not certain, per the spec's rule that a hedge "
        "is never silently upgraded. Second Chun-Li sprite-set table, "
        "ISM-dependent -- see docs/sfa3/animation-records.md's ISM-pairing "
        "hypothesis for the palette-mismatch investigation this also feeds."),
    6: ("Adon", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    7: ("Sodom", "certain", "First of two Sodom sprite-set tables -- see slot 8."),
    8: ("Sodom", "certain", "Second Sodom sprite-set table, X-ISM only."),
    9: ("Guy", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    10: ("Birdie", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    11: ("Rose", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    # 12, 13, 14: rendered scrambled -- left unanswered, not seeded.
    15: ("Sagat", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    16: ("Dan", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    17: ("Sakura", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    18: ("Rolento", "certain",
         "Refutes the Dolls (Juni/Juli) prediction for slot 18 -- see "
         "docs/sfa3/char-id.md, 'The Dolls prediction is REFUTED'."),
    # 19: user "cannot tell" -- left unanswered, not seeded.
    20: ("Dhalsim", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    21: ("Zangief", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    22: ("Gen", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    23: ("Balrog (Boxer)", "certain",
         "User said \"Boxer\" -- Balrog's in-game SFA3 name. Absent from "
         "PalMod's portrait table (one of Balrog/Juni/Juli without one)."),
    24: ("Cammy", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    25: ("E. Honda", "certain", "Transcribed 2026-08-07 from docs/sfa3/char-id.md."),
    # 26: "holds some random pals ... the only clear one is blankas
    # electricity at 0x300000" -- left unanswered, not a character
    # identification; see SFA3_ENTITY_CLASS_FLAGS below.
}

SEED_ANSWERED_AT = "2026-08-07T00:00:00Z"

# Which char_id_binding-eligible slots get an entity_class task ahead of
# (rather than instead of) their char_id_binding task -- per spec section
# 3.1, entity_class normally runs FIRST and gates char_id_binding
# generation entirely; this build takes the narrower, evidence-scoped path
# of flagging only the slots where the USER'S OWN WORDS already suggest
# "not a character", rather than generating one for all 27 slots (which
# would bury the 5-6 real open questions under 27 more -- exactly what
# spec section 8 rules out: "not a labelling sweatshop"). Slots 12/13/14/19
# are merely unidentified (scrambled / "cannot tell"); slot 26 is the one
# the user affirmatively described as not moveset-shaped.
SFA3_ENTITY_CLASS_FLAGS: dict[int, str] = {
    26: (
        "Renders as incoherent/random-looking piece sets across most "
        "entries; the one clearly identifiable element the user found is "
        "Blanka's electricity effect at 0x300000. User: \"holds some "
        "random pals... the only clear one is blankas electricity at "
        "0x300000\" -- suggesting this table is not a per-character "
        "moveset at all (docs/sfa3/char-id.md, 2026-08-07)."
    ),
}


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
def sources_dir(game: str) -> Path:
    return repo_root() / "games" / game / "sources"


def human_source_path(game: str, topic: str) -> Path:
    return sources_dir(game) / f"human-{topic}.json"


# ---------------------------------------------------------------------------
# evidence_hash -- sha256 over the exact inputs that produced `stimulus`
# (spec section 4): table address, entry index, frame index, palette
# reference, decoder-version string. NOT over the rendered image bytes, so a
# cosmetic re-render never invalidates an answer.
#
# `page` (optional, keyword-compatible as a trailing positional) folds in
# which of the four GFX banks (0x00000/0x10000/0x20000/0x30000) the tile
# data came from -- tools/roster_contact_sheet.py (commit ec28dae) measured
# that BANK_TABLE's derived page disagrees with the page that actually
# renders coherently on 14 of 27 SFA3 slots, so an answer given against one
# bank must NOT silently validate a later render at a different one.
# Deliberately omitted (left at its default None, producing the exact same
# hash as before this parameter existed) for char_id_binding/entity_class:
# their 22 already-answered slots were identified before this field existed
# and the page each was actually viewed under was never recorded, so making
# THEIR hash page-sensitive now would force all 22 to "stale" on a fact we
# do not have (the historical page), not on real drift. `default_palette`
# is greenfield -- no legacy answers exist -- so it opts in from the start;
# see gen_default_palette. Extending char_id_binding/entity_class the same
# way is a real, separate piece of work (recording page going forward is
# already wired into the page's answer-capture, see identify_page.py), not
# silently done here.
# ---------------------------------------------------------------------------
def evidence_hash(table_base: int, entry: int | None, frame: int, palette_ref: str | None,
                   page: int | None = None) -> str:
    payload = f"{table_base:#x}|{entry}|{frame}|{palette_ref}|{DECODER_VERSION}"
    if page is not None:
        payload = f"{table_base:#x}|{entry}|{frame}|{palette_ref}|{page:#x}|{DECODER_VERSION}"
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# A ~30-line stdlib PNG writer -- RGBA, no filtering beyond "none" (filter
# byte 0 per scanline), zlib-compressed. Used only for the archival
# silhouette snapshot embedded in each Task's stimulus.image_b64; the
# interactive page (--render) re-renders live from the tile blob, same as
# tools/roster_contact_sheet.py and tools/sprite_viewer.py already do.
# ---------------------------------------------------------------------------
def _png_bytes(w: int, h: int, rgba: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # 8-bit RGBA, no interlace
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # filter type 0 ("none") for every scanline
        raw.extend(rgba[y * stride:(y + 1) * stride])
    idat = zlib.compress(bytes(raw), 9)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _piece_bbox(pieces: list) -> tuple[int, int, int, int]:
    if not pieces:
        return -80, -160, 80, 20
    x0 = y0 = 1 << 30
    x1 = y1 = -(1 << 30)
    for tile, size, x, y, ctrl in pieces:
        w = (size & 0x0F) + 1
        h = (size >> 4) + 1
        x0, x1 = min(x0, x), max(x1, x + w * 16)
        y0, y1 = min(y0, y), max(y1, y + h * 16)
    return x0 - 8, y0 - 8, x1 + 8, y1 + 8


# Silhouette fill colour -- deliberately NOT a character palette colour.
# Per the spec (section 3.1, table row 1): "the generator must never apply a
# colour the render pipeline cannot justify." Flat off-white on transparent.
_SILHOUETTE_RGBA = (235, 235, 240, 255)


def _render_piece_png(pieces: list, page: int, pixel_nibbles: bytes,
                       pal_rgb: list[tuple[int, int, int]] | None) -> tuple[str | None, str | None]:
    """-> (base64 PNG or None, decode_error or None). Reuses
    cps2.gfx.tile_pixels + tools.sprite_viewer.tile_at exactly -- the same
    tile decode every other rendered page in this repo uses. Shared by
    render_silhouette_png (`pal_rgb=None` -> the flat silhouette fill) and
    render_palette_png (`pal_rgb` -> a real 16-colour RGB444 ramp) -- same
    tile/piece decode either way, only the per-index colour differs, so the
    two renderers cannot silently drift apart on geometry."""
    if not pieces:
        return None, "0 pieces in this frame"
    x0, y0, x1, y1 = _piece_bbox(pieces)
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0 or w * h > 4_000_000:
        return None, f"implausible bounding box ({w}x{h}) for this frame's pieces"
    buf = bytearray(w * h * 4)
    for tile, size, x, y, ctrl in pieces:
        pw, ph = (size & 0x0F) + 1, (size >> 4) + 1
        for dy in range(ph):
            for dx in range(pw):
                abs_tile = page | SV.tile_at(tile, dx, dy)
                block = gfx.tile_pixels(pixel_nibbles, abs_tile)
                base_x, base_y = x + dx * 16 - x0, y + dy * 16 - y0
                for py in range(16):
                    row = py * 16
                    for px in range(16):
                        v = block[row + px]
                        if v <= 0:
                            continue
                        dxp, dyp = base_x + px, base_y + py
                        if dxp < 0 or dyp < 0 or dxp >= w or dyp >= h:
                            continue
                        o = (dyp * w + dxp) * 4
                        rgb = pal_rgb[v] if pal_rgb is not None else _SILHOUETTE_RGBA[:3]
                        buf[o:o + 4] = bytes((*rgb, 255))
    if not any(buf[3::4]):
        return None, "frame decoded but every sub-tile fell outside the bundled tile set"
    return base64.b64encode(_png_bytes(w, h, bytes(buf))).decode("ascii"), None


def render_silhouette_png(pieces: list, page: int, pixel_nibbles: bytes) -> tuple[str | None, str | None]:
    """-> (base64 PNG or None, decode_error or None). No palette applied --
    used by char_id_binding, whose whole design rule is judging silhouette,
    proportion and pose, never colour (see the module docstring)."""
    return _render_piece_png(pieces, page, pixel_nibbles, None)


def _pal_rgb(hexstr: str) -> list[tuple[int, int, int]]:
    """Parse a `tools/sprite_viewer.py`-style rom_palette_hex() string (16
    colours, 3 hex chars each -- R,G,B, brightness nibble already dropped)
    into 16 (r,g,b) 0-255 tuples. Same convention identify.html's own JS
    `palRGB()` uses for the interactive char_id_binding renderer."""
    return [(int(hexstr[i * 3], 16) * 17, int(hexstr[i * 3 + 1], 16) * 17, int(hexstr[i * 3 + 2], 16) * 17)
            for i in range(16)]


def render_palette_png(pieces: list, page: int, pixel_nibbles: bytes, hexstr: str) -> tuple[str | None, str | None]:
    """-> (base64 PNG or None, decode_error or None). Same frame/geometry as
    render_silhouette_png, coloured with `hexstr`'s 16-colour ramp -- used by
    default_palette, one call per candidate palette."""
    return _render_piece_png(pieces, page, pixel_nibbles, _pal_rgb(hexstr))


# ---------------------------------------------------------------------------
# SFA3 rendering context -- built once, reused by both generators and
# --render. `cards` reuses tools/roster_contact_sheet.py's build_cards()
# verbatim (the 27-slot predicted table, ranking, page picks) -- not
# reimplemented here.
# ---------------------------------------------------------------------------
_SFA3_CTX: dict | None = None


def sfa3_context() -> dict:
    global _SFA3_CTX
    if _SFA3_CTX is not None:
        return _SFA3_CTX
    pack = load_pack("sfa3")
    b_data = A._buf("sfa3", "data")
    b_code = A._buf("sfa3", "code")
    cards, abs_tiles = RCS.build_cards(b_data, b_code)
    zip_path = roms.rom_zip(pack)
    pixel_nibbles = gfx.build_pixel_nibbles("sfa3", zip_path, pack.get("rom.set"))
    from cps2 import image
    data_view = image.load(pack, "data")
    palettes = RCS.build_palettes(data_view)
    tile_list, tile_blob_b64 = SV.build_tile_blob(pixel_nibbles, abs_tiles)
    _SFA3_CTX = {
        "pack": pack, "cards": {c["idx"]: c for c in cards},
        "cards_ordered": cards, "pixel_nibbles": pixel_nibbles,
        "palettes": palettes, "tile_list": tile_list, "tile_blob_b64": tile_blob_b64,
        "data_view": data_view,
    }
    return _SFA3_CTX


def _top_frame(card: dict) -> tuple[int | None, list | None, str | None]:
    """(entry, pieces, error) -- the top-ranked entry's frame 0 for a card.
    error is None iff pieces is not None. Shared by every generator that
    needs "the" canonical frame for a slot, so char_id_binding's silhouette
    and default_palette's per-palette renders judge the SAME geometry --
    an answer about colour must never be confounded by a different pose."""
    anims = card["anims"]
    if not anims:
        return None, None, "0 entries decoded for this table"
    top = anims[0]
    entry = top["i"]
    frames = top["frames"]
    if not frames:
        return entry, None, "top-ranked entry decoded 0 frames"
    return entry, frames[0]["pieces"], None


def _page_hex(page: int) -> str:
    """`0x00000`-style GFX-bank label -- matches identify.html's own JS
    formatting (`card.page.toString(16).toUpperCase().padStart(5,"0")`) and
    the roster contact sheet's convention, so a page value reads the same
    way everywhere it is displayed."""
    return f"0x{page:05X}"


def _canonical_stimulus(card: dict, pixel_nibbles: bytes) -> dict:
    """One Artifact (spec section 1.3) for a card: top-ranked entry, frame 0,
    no palette applied. `entry`/`frame` here are also exactly what
    evidence_hash is computed over. `page` is the GFX bank
    (0x00000/0x10000/0x20000/0x30000) the tiles were read from -- recorded
    for provenance/display (tools/roster_contact_sheet.py's BANK_TABLE
    disagrees with the coherently-rendering page on 14 of 27 SFA3 slots) but
    NOT folded into evidence_hash here -- see evidence_hash's own docstring
    for why char_id_binding/entity_class don't opt into page-sensitivity."""
    addr = card["addr"]
    page = card["page"]
    entry, pieces, err = _top_frame(card)
    if err is not None:
        return {
            "kind": "sprite_render", "table_base": f"0x{addr:06X}",
            "entry": entry, "frame": 0, "palette_ref": None, "page": _page_hex(page),
            "image_b64": None, "decode_error": err,
        }
    image_b64, decode_error = render_silhouette_png(pieces, page, pixel_nibbles)
    return {
        "kind": "sprite_render", "table_base": f"0x{addr:06X}",
        "entry": entry, "frame": 0, "palette_ref": None, "page": _page_hex(page),
        "image_b64": image_b64, "decode_error": decode_error,
    }


def _task_skeleton(task_id: str, game: str, task_kind: str, prompt: str,
                    stimulus: list[dict], candidates: list[str], priority: int,
                    ev_hash: str, generated_by: str) -> dict:
    undecodable = any(s["image_b64"] is None for s in stimulus)
    return {
        "id": task_id, "game": game, "task_kind": task_kind, "prompt": prompt,
        "stimulus": stimulus, "candidates": candidates, "priority": priority,
        "evidence_hash": ev_hash, "generated_by": generated_by, "generated_at": _now_iso(),
        "status": "undecodable" if undecodable else "unanswered",
        "answer": None,
    }


# ---------------------------------------------------------------------------
# Palette lookup -- games/sfa3/sources/palmod-sfa3.json's per-character
# group structure, cross-referenced by ISM. Reused by gen_default_palette;
# kept separate so a per-character lookup is one call, never six inlined
# hardcoded offsets (Ryu's ROM addresses in the task brief are a WORKED
# EXAMPLE to verify against, per-character offsets differ character to
# character -- see tests/test_human_tasks.py's own-offsets-not-Ryu's test).
# ---------------------------------------------------------------------------
_PALMOD_SFA3_PALETTES: list[dict] | None = None


def _palmod_sfa3_palettes() -> list[dict]:
    global _PALMOD_SFA3_PALETTES
    if _PALMOD_SFA3_PALETTES is None:
        src = sources_dir("sfa3") / "palmod-sfa3.json"
        _PALMOD_SFA3_PALETTES = json.loads(src.read_text(encoding="utf-8"))["palettes"]
    return _PALMOD_SFA3_PALETTES


def _palmod_character_name(display_name: str) -> str:
    """char_id_binding answers carry the user's own word alongside PalMod's
    (SFA3_DISPLAY_TO_PALMOD_CHARACTER); palmod-sfa3.json's `character` field
    only ever uses PalMod's own name."""
    return SFA3_DISPLAY_TO_PALMOD_CHARACTER.get(display_name, display_name)


def character_ism_palettes(character: str, data_view: bytes) -> list[tuple[str, str, int]]:
    """-> [(group, hex48, file_offset), ...] for `character`'s six ISM/button
    body palettes -- the first (`index_in_array == 0`) row of each ISM group
    in palmod-sfa3.json, i.e. THIS character's own group structure, derived
    the same way for every character, never Ryu's offsets copied onto
    someone else. `hex48` is `tools/sprite_viewer.py`'s rom_palette_hex()
    convention (16 colours x 3 hex chars, brightness nibble dropped),
    PalMod keys its offsets to the standalone sz3.09c file, so they are
    converted to absolute maincpu addresses through the game pack's [parts]
    table rather than by adding a hardcoded 0x300000. `rom_palette_hex`
    takes an ABSOLUTE address -- it did not always, and this call site was
    missed when that changed, which silently rendered every palette stimulus
    from 0x2C0D2 (arbitrary code) instead of 0x32C0D2. See
    `test_palette_stimulus_is_plausible` for the guard that now catches it."""
    palmod_name = _palmod_character_name(character)
    palmod_base = load_pack("sfa3").get("parts.sz3_09c")
    rows_by_group = {
        p["group"]: p for p in _palmod_sfa3_palettes()
        if p["character"] == palmod_name and p["index_in_array"] == 0
    }
    out = []
    for group in SFA3_ISM_PALETTE_GROUPS:
        row = rows_by_group.get(group)
        if row is None:
            continue
        addr = palmod_base + row["file_offset"]
        hexstr = SV.rom_palette_hex(data_view, addr, row.get("color_count") or 16)
        out.append((group, hexstr, addr))
    return out


# ---------------------------------------------------------------------------
# Generator: char_id_binding (topic "char-id")
# ---------------------------------------------------------------------------
def gen_char_id_binding(game: str) -> list[dict]:
    if game != "sfa3":
        raise ValueError(f"char_id_binding generator only covers 'sfa3' in this build, got {game!r}")
    ctx = sfa3_context()
    generated_by = "tools/human_tasks.py --generate --topic char-id --game sfa3"
    candidates = SFA3_ROSTER_CANDIDATES + NONE_UNSURE
    tasks = []
    for idx, card in sorted(ctx["cards"].items()):
        stim = _canonical_stimulus(card, ctx["pixel_nibbles"])
        ev_hash = evidence_hash(card["addr"], stim["entry"], stim["frame"], stim["palette_ref"])
        prompt = (
            f"Which SFA3 roster character does animation-table slot {idx} "
            f"(table 0x{card['addr']:06X}) belong to? Colours are expected to "
            f"be wrong here (see the page's palette note) -- judge by "
            f"silhouette, proportion and pose only."
        )
        priority = 40 + min(card["stats"]["entries"], 120) + (60 if card["status"] == "TEST" else 0)
        task_id = f"{game}-char_id_binding-{idx:04d}"
        tasks.append(_task_skeleton(task_id, game, "char_id_binding", prompt,
                                     [stim], candidates, priority, ev_hash, generated_by))
    return tasks


# ---------------------------------------------------------------------------
# Generator: entity_class (topic "entity-class")
# ---------------------------------------------------------------------------
def gen_entity_class(game: str) -> list[dict]:
    if game != "sfa3":
        raise ValueError(f"entity_class generator only covers 'sfa3' in this build, got {game!r}")
    ctx = sfa3_context()
    generated_by = "tools/human_tasks.py --generate --topic entity-class --game sfa3"
    candidates = ENTITY_CLASS_CANDIDATES
    tasks = []
    for idx, reason in sorted(SFA3_ENTITY_CLASS_FLAGS.items()):
        card = ctx["cards"][idx]
        stim = _canonical_stimulus(card, ctx["pixel_nibbles"])
        ev_hash = evidence_hash(card["addr"], stim["entry"], stim["frame"], stim["palette_ref"])
        prompt = (
            f"Is animation-table slot {idx} (table 0x{card['addr']:06X}) a "
            f"character at all? {reason}"
        )
        task_id = f"{game}-entity_class-{idx:04d}"
        tasks.append(_task_skeleton(task_id, game, "entity_class", prompt,
                                     [stim], candidates, 90, ev_hash, generated_by))
    return tasks


# ---------------------------------------------------------------------------
# Generator: default_palette (topic "default-palette")
#
# Per spec section 3.1: gated on an already-ANSWERED char_id_binding task --
# one task per animation-table slot that already has a CONFIRMED character
# identification in the COMMITTED games/sfa3/sources/human-char-id.json
# (status "answered", value not NONE/UNSURE). This reads the committed file
# rather than SFA3_CHAR_ID_SEED directly so a slot answered later through
# identify.html (not just the 22 seeded this session) automatically gets a
# default_palette task on the next --generate, with no code change --
# exactly the pipeline-gate behaviour spec section 8 describes.
#
# Stimulus is a list of six renders, one per candidate ISM/button palette,
# same top-ranked-entry/frame-0 geometry as char_id_binding's silhouette
# (via _top_frame) so a wrong answer can only be about colour, never pose.
# ---------------------------------------------------------------------------
def gen_default_palette(game: str) -> list[dict]:
    if game != "sfa3":
        raise ValueError(f"default_palette generator only covers 'sfa3' in this build, got {game!r}")
    ctx = sfa3_context()
    generated_by = "tools/human_tasks.py --generate --topic default-palette --game sfa3"
    candidates = DEFAULT_PALETTE_CANDIDATES
    char_id_doc = load_source(game, "char-id")
    tasks = []
    for t in sorted(char_id_doc["tasks"], key=lambda t: t["id"]):
        if t["status"] != "answered" or t["answer"]["value"] in NONE_UNSURE:
            continue
        idx = int(t["id"].rsplit("-", 1)[1])
        character = t["answer"]["value"]
        card = ctx["cards"][idx]
        page = card["page"]
        entry, pieces, err = _top_frame(card)
        ism_palettes = character_ism_palettes(character, ctx["data_view"])
        stim = []
        palette_refs = []
        for group, hexstr, file_offset in ism_palettes:
            palette_ref = f"sfa3:{character}:{group}"
            palette_refs.append(palette_ref)
            if err is not None:
                image_b64, decode_error = None, err
            else:
                image_b64, decode_error = render_palette_png(pieces, page, ctx["pixel_nibbles"], hexstr)
            stim.append({
                "kind": "sprite_render", "table_base": f"0x{card['addr']:06X}",
                "entry": entry, "frame": 0, "palette_ref": palette_ref, "page": _page_hex(page),
                "image_b64": image_b64, "decode_error": decode_error,
            })
        if not ism_palettes:
            # No ISM palette rows found for this character at all -- report
            # it as undecodable, never silently produce a 0-candidate task
            # (CLAUDE.md #4 -- the palette_anchors.scan_for_index_tables
            # precedent this repo's own spec names).
            stim.append({
                "kind": "sprite_render", "table_base": f"0x{card['addr']:06X}",
                "entry": entry, "frame": 0, "palette_ref": f"sfa3:{character}:*", "page": _page_hex(page),
                "image_b64": None,
                "decode_error": f"no ISM palette rows found for character {character!r} in palmod-sfa3.json",
            })
            palette_refs.append(f"sfa3:{character}:MISSING")
        # `page` folded into evidence_hash here (unlike char_id_binding/
        # entity_class -- see evidence_hash's docstring): an answer given
        # against one GFX bank's render must not silently validate a later
        # render at a different bank, per the BANK_TABLE-disagreement finding.
        ev_hash = evidence_hash(card["addr"], entry, 0, "|".join(palette_refs), page)
        prompt = (
            f"Slot {idx} (table 0x{card['addr']:06X}) is confirmed as {character}. Which of "
            f"{character}'s six ISM/button body palettes shown below is this sprite set's "
            f"default? A correct render has the gi/costume colour, the skin tone, AND the "
            f"accent colours (headband, gloves, belt) all simultaneously plausible together -- "
            f"not just one area looking right. (The rejected +1-word-shift fix made exactly this "
            f"mistake: it fixed the gi and broke the headband at the same time.) If no candidate "
            f"looks right in every one of those areas at once, answer NONE -- that is a real, "
            f"useful finding here, not a placeholder: it would mean ISM-pairing is not the "
            f"(whole) explanation for the palette mismatch that motivated this task set."
        )
        task_id = f"{game}-default_palette-{idx:04d}"
        # priority: gated on an already-answered anchor, and directly tests
        # this generator's own motivating hypothesis (module docstring) --
        # same high tier as entity_class's gating questions, not address order.
        tasks.append(_task_skeleton(task_id, game, "default_palette", prompt,
                                     stim, candidates, 90, ev_hash, generated_by))
    return tasks


GENERATORS = {
    "char-id": (gen_char_id_binding, "char_id_binding"),
    "entity-class": (gen_entity_class, "entity_class"),
    "default-palette": (gen_default_palette, "default_palette"),
}


# ---------------------------------------------------------------------------
# Seed answers -- expressed as an "incoming answers" dict, applied through
# the SAME merge_answers() path a real --merge would use (spec section 3's
# merge rules apply uniformly; seeding is not a special case).
# ---------------------------------------------------------------------------
def seed_answers(game: str, topic: str) -> dict[str, dict]:
    if game == "sfa3" and topic == "char-id":
        out = {}
        for idx, (value, confidence, note) in SFA3_CHAR_ID_SEED.items():
            task_id = f"{game}-char_id_binding-{idx:04d}"
            out[task_id] = {
                "value": value, "confidence": confidence,
                "answered_by": DEFAULT_ANSWERED_BY, "answered_at": SEED_ANSWERED_AT,
                "note": note,
            }
        return out
    return {}


# ---------------------------------------------------------------------------
# Merge -- spec section 3 (regeneration) + section 6 (browser round-trip).
# `fresh_tasks` are freshly generated, structurally correct, `answer: null`
# always (generators never answer their own questions). `existing_by_id` is
# the currently-committed file's tasks, if any. `incoming_answers` is either
# seed_answers() or a browser export's answers for this topic.
# ---------------------------------------------------------------------------
def _same_answer(a: dict, b: dict) -> bool:
    return (a["value"], a["confidence"], a["note"], a["answered_by"]) == \
        (b["value"], b["confidence"], b["note"], b["answered_by"])


def merge_answers(existing_by_id: dict[str, dict], fresh_tasks: list[dict],
                   incoming_answers: dict[str, dict]) -> tuple[list[dict], dict]:
    stats = {
        "answered": 0, "unanswered": 0, "stale": 0, "undecodable": 0,
        "answers_added": 0, "answers_overwritten": 0, "answers_declined_older": 0,
        "regressed_to_undecodable": 0,
    }
    merged = []
    for fresh in fresh_tasks:
        task_id = fresh["id"]
        old = existing_by_id.get(task_id)
        new_task = dict(fresh)  # structural fields (prompt/stimulus/candidates/priority) always fresh

        if old is not None and old["evidence_hash"] == fresh["evidence_hash"]:
            # unchanged evidence -- keep the original generation stamp
            new_task["generated_by"] = old["generated_by"]
            new_task["generated_at"] = old["generated_at"]

        existing_answer = old["answer"] if old else None
        incoming_answer = incoming_answers.get(task_id)

        if fresh["status"] == "undecodable":
            if existing_answer is not None:
                # a previously-answerable stimulus stopped decoding: do not
                # silently drop the human's answer (CLAUDE.md #4) -- keep it,
                # flip to stale so --check surfaces the regression loudly.
                new_task["answer"] = existing_answer
                new_task["status"] = "stale"
                stats["stale"] += 1
                stats["regressed_to_undecodable"] += 1
            else:
                new_task["answer"] = None
                new_task["status"] = "undecodable"
                stats["undecodable"] += 1
            merged.append(new_task)
            continue

        # A genuinely new/changed submission gets a fresh shown_hash (it was
        # just shown against CURRENT evidence). Re-merging an IDENTICAL
        # answer (e.g. re-running --generate, which always re-offers the
        # same seed) must NOT refresh shown_hash -- doing so would silently
        # re-anchor a historical answer to today's evidence on every run and
        # make staleness undetectable. That case falls through to the
        # existing-answer branch below, which checks the answer's OWN
        # recorded shown_hash instead.
        is_identical_repeat = existing_answer is not None and incoming_answer is not None \
            and _same_answer(incoming_answer, existing_answer)
        is_new_or_changed = incoming_answer is not None and not is_identical_repeat and (
            existing_answer is None or incoming_answer["answered_at"] >= existing_answer["answered_at"]
        )

        if is_new_or_changed:
            if existing_answer is not None:
                stats["answers_overwritten"] += 1
            else:
                stats["answers_added"] += 1
            applied = dict(incoming_answer)
            applied["shown_hash"] = new_task["evidence_hash"]
            new_task["answer"] = applied
            new_task["status"] = "answered"
            stats["answered"] += 1
        elif existing_answer is not None:
            if incoming_answer is not None and not is_identical_repeat:
                stats["answers_declined_older"] += 1  # genuinely older/different -- not applied
            new_task["answer"] = existing_answer
            if new_task["evidence_hash"] == existing_answer["shown_hash"]:
                new_task["status"] = "answered"
                stats["answered"] += 1
            else:
                new_task["status"] = "stale"
                stats["stale"] += 1
        else:
            new_task["answer"] = None
            new_task["status"] = "unanswered"
            stats["unanswered"] += 1
        merged.append(new_task)
    return merged, stats


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------
def load_source(game: str, topic: str) -> dict:
    path = human_source_path(game, topic)
    if not path.is_file():
        return {"_generator": "tools/human_tasks.py", "_topic": topic, "_game": game, "tasks": []}
    return json.loads(path.read_text(encoding="utf-8"))


def answer_records(game: str, topic: str) -> dict[int, dict]:
    """Slot index -> the full `answer` record, for ANSWERED tasks only.

    The slot index is the trailing integer of the task id
    (`sfa3-char_id_binding-0007` -> 7), which is how every generator was
    already recovering it -- inline, separately, once per call site.

    WHY THIS EXISTS. `tools/roster_contact_sheet.py` carried a hardcoded
    slot->character list and never read this file. It disagreed with the
    committed human answers on 17 of 27 slots and shipped a page labelling
    the table the user had identified as Chun-Li "Adon". The defect was not
    that the list went stale; it was that consulting the answers took
    bespoke code at every call site, so no call site did it. This is that
    code, written once.

    Excludes `NONE`/`UNSURE`. Those are real answers -- "I looked and there
    is nothing there", "I looked and cannot tell" -- but they are not values
    a caller may render as an identification. A caller that needs to tell
    `unanswered` from `answered UNSURE` reads the task list directly."""
    out: dict[int, dict] = {}
    for task in load_source(game, topic).get("tasks", []):
        if task.get("status") != "answered":
            continue
        answer = task.get("answer") or {}
        value = answer.get("value")
        if value is None or value in NONE_UNSURE:
            continue
        tail = str(task.get("id", "")).rsplit("-", 1)[-1]
        if not tail.isdigit():
            continue
        out[int(tail)] = answer
    return out


def answers(game: str, topic: str) -> dict[int, str]:
    """Slot index -> answered value. See `answer_records` for the semantics."""
    return {slot: rec["value"] for slot, rec in answer_records(game, topic).items()}


def write_source(game: str, topic: str, tasks: list[dict]) -> Path:
    path = human_source_path(game, topic)
    doc = {"_generator": "tools/human_tasks.py", "_topic": topic, "_game": game, "tasks": tasks}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path


def _print_stats(label: str, stats: dict) -> None:
    print(f"  {label}: {stats['answered']} answered, {stats['unanswered']} unanswered, "
          f"{stats['stale']} stale, {stats['undecodable']} undecodable")
    events = []
    if stats["answers_added"]:
        events.append(f"{stats['answers_added']} new answer(s) applied")
    if stats["answers_overwritten"]:
        events.append(f"{stats['answers_overwritten']} answer(s) OVERWRITTEN by a newer submission")
    if stats["answers_declined_older"]:
        events.append(f"{stats['answers_declined_older']} incoming answer(s) DECLINED (older than what's recorded)")
    if stats["regressed_to_undecodable"]:
        events.append(f"{stats['regressed_to_undecodable']} previously-answered task(s) now fail to decode -- flagged stale, answer kept")
    if events:
        print("    " + "; ".join(events))


# ---------------------------------------------------------------------------
# CLI: --generate
# ---------------------------------------------------------------------------
def cmd_generate(game: str, topic: str | None) -> int:
    topics = [topic] if topic else list(GENERATORS.keys())
    for t in topics:
        if t not in GENERATORS:
            print(f"no generator registered for topic {t!r}", file=sys.stderr)
            return 1
        gen_fn, task_kind = GENERATORS[t]
        fresh = gen_fn(game)
        existing_doc = load_source(game, t)
        existing_by_id = {task["id"]: task for task in existing_doc["tasks"]}
        incoming = seed_answers(game, t)
        merged, stats = merge_answers(existing_by_id, fresh, incoming)
        path = write_source(game, t, merged)
        print(f"-- {t} ({task_kind}) -> {path}")
        _print_stats(f"{len(merged)} tasks", stats)
    return 0


# ---------------------------------------------------------------------------
# CLI: --merge
# ---------------------------------------------------------------------------
def cmd_merge(download_path: str, game: str) -> int:
    doc = json.loads(Path(download_path).read_text(encoding="utf-8"))
    answers_by_id: dict[str, dict] = doc.get("answers", {})
    by_topic: dict[str, dict[str, dict]] = {}
    unrouted = 0
    for task_id, answer in answers_by_id.items():
        parts = task_id.split("-")
        if len(parts) != 3 or parts[0] != game:
            unrouted += 1
            continue
        task_kind = parts[1]
        topic = TASK_KIND_TO_TOPIC.get(task_kind)
        if topic is None:
            unrouted += 1
            continue
        by_topic.setdefault(topic, {})[task_id] = answer

    if unrouted:
        print(f"WARNING: {unrouted} answer(s) in {download_path} could not be routed to a "
              f"topic (unknown task_kind or wrong game) -- NOT merged, not silently dropped.",
              file=sys.stderr)

    for topic, incoming in sorted(by_topic.items()):
        if topic not in GENERATORS:
            print(f"WARNING: {len(incoming)} answer(s) for topic {topic!r} -- no generator "
                  f"registered in this build, cannot recompute evidence_hash -- NOT merged.",
                  file=sys.stderr)
            continue
        gen_fn, task_kind = GENERATORS[topic]
        fresh = gen_fn(game)
        existing_doc = load_source(game, topic)
        existing_by_id = {task["id"]: task for task in existing_doc["tasks"]}
        merged, stats = merge_answers(existing_by_id, fresh, incoming)
        path = write_source(game, topic, merged)
        print(f"-- merged {len(incoming)} answer(s) into {topic} -> {path}")
        _print_stats(f"{len(merged)} tasks", stats)

    if not by_topic and not unrouted:
        print("nothing to merge: 0 answers in the downloaded file")
    return 0


# ---------------------------------------------------------------------------
# CLI: --check
# ---------------------------------------------------------------------------
def _discover_source_files(game: str | None) -> list[Path]:
    games = [game] if game else sorted(p.name for p in (repo_root() / "games").iterdir() if p.is_dir())
    out = []
    for g in games:
        d = sources_dir(g)
        if d.is_dir():
            out.extend(sorted(d.glob("human-*.json")))
    return out


def cmd_check(game: str | None, topic: str | None) -> int:
    totals = {"answered": 0, "unanswered": 0, "stale": 0, "undecodable": 0}
    hard_fail = False
    checked_files = 0
    for path in _discover_source_files(game):
        this_topic = path.stem[len("human-"):]
        if topic and this_topic != topic:
            continue
        checked_files += 1
        doc = json.loads(path.read_text(encoding="utf-8"))
        this_game = doc.get("_game")
        gen = GENERATORS.get(this_topic)
        fresh_by_id = {t["id"]: t for t in gen[0](this_game)} if gen else None
        if gen is None:
            print(f"{path}: topic {this_topic!r} has no registered generator -- "
                  f"trusting stored evidence_hash, not recomputed")
        for t in doc["tasks"]:
            status = t["status"]
            if status == "unanswered":
                totals["unanswered"] += 1
            elif status == "undecodable":
                totals["undecodable"] += 1
            elif status in ("answered", "stale"):
                current_hash = t["evidence_hash"]
                if fresh_by_id is not None:
                    fresh = fresh_by_id.get(t["id"])
                    if fresh is None:
                        print(f"{path}: task {t['id']}: no longer produced by the "
                              f"{this_topic} generator (orphaned, evidence not recomputed)")
                    else:
                        current_hash = fresh["evidence_hash"]
                shown = t["answer"]["shown_hash"]
                if status == "answered":
                    totals["answered"] += 1
                    if current_hash != shown:
                        print(f"{path}: task {t['id']}: evidence changed since answer "
                              f"(was {shown}, now {current_hash}) -- status must be "
                              f"\"stale\", not \"answered\"")
                        hard_fail = True
                else:  # stale -- expected, not itself a failure
                    totals["stale"] += 1
            else:
                print(f"{path}: task {t['id']}: unrecognised status {status!r}", file=sys.stderr)
                hard_fail = True

    print(f"human_tasks: {checked_files} source file(s) -- "
          f"{totals['answered']} answered, {totals['unanswered']} unanswered, "
          f"{totals['stale']} stale, {totals['undecodable']} undecodable")
    if hard_fail:
        print("FAIL: human_tasks --check found unflagged drift", file=sys.stderr)
        return 1
    print("human_tasks ok")
    return 0


# ---------------------------------------------------------------------------
# CLI: --render (docs/sfa3/identify.html)
# ---------------------------------------------------------------------------
def cmd_render(game: str) -> int:
    if game != "sfa3":
        print(f"--render only covers 'sfa3' in this build, got {game!r}", file=sys.stderr)
        return 1
    from tools import identify_page
    path = identify_page.build(game)
    print(f"wrote {path}")
    return 0


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--generate", "--gen", dest="generate", action="store_true",
                     help="(re)generate a topic's task set, merging per spec section 3")
    ap.add_argument("--render", action="store_true", help="emit docs/<game>/identify.html")
    ap.add_argument("--merge", metavar="DOWNLOADED_JSON",
                     help="import a browser session's exported answers")
    ap.add_argument("--check", action="store_true",
                     help="recompute evidence hashes, report counts, fail on unflagged drift")
    ap.add_argument("--game", default=None,
                     help="defaults to 'sfa3' for --generate/--render/--merge; "
                          "--check with no --game scans every games/*/sources/human-*.json")
    ap.add_argument("--topic", choices=sorted(set(GENERATORS) | {"default-palette", "alias-stance"}),
                     default=None)
    args = ap.parse_args(argv)

    if not any([args.generate, args.render, args.merge, args.check]):
        ap.print_help()
        return 1

    if args.generate:
        rc = cmd_generate(args.game or "sfa3", args.topic)
        if rc:
            return rc
    if args.render:
        rc = cmd_render(args.game or "sfa3")
        if rc:
            return rc
    if args.merge:
        rc = cmd_merge(args.merge, args.game or "sfa3")
        if rc:
            return rc
    if args.check:
        rc = cmd_check(args.game, args.topic)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())

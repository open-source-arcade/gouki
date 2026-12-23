#!/usr/bin/env python3
"""Every VSAV character animation, decoded from the ROM, and how much each palette index is drawn -- gouki's port of
phobos's `anim_names_from_rom.py --export`.

    python3 tools/vsav_anim_export.py --write    # games/vsav/anims.json (+ usage into games/vsav/palette-usage.json)
    python3 tools/vsav_anim_export.py --check    # both must equal a fresh generation
    python3 tools/vsav_anim_export.py --check --sabotage

WHY A PORT. phobos's export is the right chain but cannot be used here as it stands: it writes to a fixed path
inside phobos's tree (read-only for gouki), it reads the ROM through Ghidra, and it only exports animations a human
named in the Ghidra annotations (rich for Demitri, sparse for everyone else). This port keeps the chain and changes
the three inputs: our own ROM image (cps2/dasm data view), our own output path, and the animation list taken from
phobos's ROM-GENERATED tables (scripts/state/anim-index.lua, anim-attacks.lua, anim-throw.lua, anim-projectile.lua --
"DO NOT HAND-EDIT", each a per-character run of animation start addresses), so every character is covered.

THE CHAIN [ROM, as phobos documents and measured it]
  animation = a run of 24-byte frame records. Per record: +0x00 duration, +0x01 flags, +0x04 long -> sprite list.
  flags & 0x80: jump to the long at +0x18 (this record is not shown); flags & 0x40: last frame (its duration counts);
  else the next record. (Player frame stepper 0x01505A; sign test first.)
  sprite list: +0x05 piece count; +0x06 long -> arrangement (per piece: s16 x, s16 y); +0x0A pieces, 4 bytes each:
  [tile word][size byte ((h-1)<<4 | (w-1), in 16 px tiles)][ctrl byte: flips + palette line, cps2/sprites.py].
  Tile numbers are PAGE-LESS: on screen = character page (phobos gfx-banks.lua, from SetPlayerGraphicsBank 0x0282B8)
  + tile. A w x h piece draws tiles  base + col + 16*row  (CPS2 block layout).
  Pixels: cps2/gfx.py tile_pixels returns the decoded INDEX v (0 = empty). The ROM palette WORD drawn is (16 - v) % 16:
  empty pixels fall on word 0 (the line's header/counter word, never drawn), word 1 is the outline. Counts are kept
  per ROM word (pixels_by_word, word 0 = the empty pixels kept for completeness; order_by_use = words 1..15).
  [OBSERVED, settled 2026-10-04 by the Homelab STL viewer agent and re-checked here: rendered from
  games/vsav/representative-sprites.json, all 15 characters come out right only under 16 - v (B.B. Hood's red hood
  and white apron, Morrigan's green hair, Victor's blue skin); sprite edges are darker than interiors for 14/15
  characters.] Earlier versions keyed by word v, then by word v ^ 0xF (that is the RAM entry, one less than the ROM word) -- both wrong, both corrected in the wiki.

USAGE PER CHARACTER [ROM-derived, a GUESS about palettes]. Every pixel of every frame of every exported animation is
counted by palette word, weighted by the frame's duration (how long it is on screen). Which palette slot a piece is
drawn with is chosen at RUNTIME and is not in this data (wiki: phobos's own conclusion), so the counts are attached
to the character's BODY palettes (palettes.json kind 'body') as `by_metadata`: the obvious owner, not a measurement
of which slot was used. Effect and part palettes are not attributed yet.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import dasm, gfx, palette, sprites  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

LAYOUT = sprites.layout_from_pack(load_pack("vsav"))

PHOBOS_STATE = ROOT / "reference" / "phobos" / "scripts" / "state"
TABLES = ["anim-index.lua", "anim-attacks.lua", "anim-throw.lua", "anim-projectile.lua"]
OUT_ANIMS = ROOT / "games" / "vsav" / "anims.json"
OUT_USAGE = ROOT / "games" / "vsav" / "palette-usage.json"
PALETTES = ROOT / "games" / "vsav" / "palettes.json"
FRAME, FLAG_END, FLAG_GOTO, GOTO_OPERAND, MAX_FRAMES = 0x18, 0x40, 0x80, 0x18, 64
# [ROM] the player animation tables (char id x 4 -> a list of u16 offsets from the list's own base). The game adds the
# offset SIGNED: 0x027EE0 `move.w (0,a0,d0.w),d0` / 0x027EE4 `lea (0,a0,d0.w),a0`. phobos's ROM-generated tables
# added it unsigned, which differs only where the top bit is set: Sasquatch anim-attacks 30 and 31 (offsets 0xE0A6,
# 0xE19A from 0x1EED80 -> the game's 0x1ECE26 / 0x1ECF1A, phobos's 0x1FCE26 / 0x1FCF1A). Found by tools/move_boxes.py's
# cross-check. Each start is re-derived here; a correction keeps phobos's address as `phobos_addr`.
SIGNED_TABLES = {"anim-index": 0x0BCE7A, "anim-attacks": 0x0BCEFA, "anim-throw": 0x0BCFFA}
# phobos two-letter prefixes -> char id and the owner name palettes.json uses
CHARS = {"BU": (0x00, "Bulleta"), "DE": (0x01, "Demitri"), "GA": (0x02, "Gallon"), "VI": (0x03, "Victor"),
         "ZA": (0x04, "Zabel"), "MO": (0x05, "Morrigan"), "AN": (0x06, "Anakaris"), "FE": (0x07, "Felicia"),
         "BI": (0x08, "Bishamon"), "AU": (0x09, "Aulbath"), "SA": (0x0A, "Sasquatch"), "QB": (0x0C, "Q-Bee"),
         "LE": (0x0D, "Lei-Lei"), "LI": (0x0E, "Lilith"), "JE": (0x0F, "Jedah")}


def phobos_tables():
    """{prefix: [(table, index, addr)]} from phobos's ROM-generated Lua tables (read only)."""
    out = {}
    for fn in TABLES:
        text = (PHOBOS_STATE / fn).read_text()
        for m in re.finditer(r'\["(\w+)"\]\s*=\s*\{[^}]*?addrs\s*=\s*\{([^}]*)\}', text):
            pre, body = m.group(1), m.group(2)
            for i, a in enumerate(re.findall(r"0x[0-9A-Fa-f]+", body)):
                out.setdefault(pre, []).append((fn[:-4], i, int(a, 16)))
    return out


def pages():
    text = (PHOBOS_STATE / "gfx-banks.lua").read_text()
    return {int(m.group(1), 16): int(m.group(2), 16)
            for m in re.finditer(r"\[(0x[0-9A-F]+)\]\s*=\s*\{\s*bank\s*=\s*0x[0-9A-F]+,\s*page\s*=\s*(0x[0-9A-F]+)", text)}


class Img:
    def __init__(self):
        self.b = dasm._image_path(load_pack("vsav"), "data").read_bytes()

    def u8(self, a): return self.b[a]
    def u16(self, a): return (self.b[a] << 8) | self.b[a + 1]
    def s16(self, a): v = self.u16(a); return v - 0x10000 if v & 0x8000 else v
    def u32(self, a): return (self.u16(a) << 16) | self.u16(a + 2)


def walk(img, ptr):
    """the frames of one animation and how it ends. A record is shown for its duration and only then are its flags
    read [ROM 0x027F70 players, 0x054570 projectiles: subq.b #1,0x20(a6) / bne; tst flags; bmi -> movea.l 0x18(a0)], so the record carrying the jump
    IS a frame. (Corrected 2026-12-22: it was dropped, the last frame of every looping or chaining animation.)"""
    frames = []
    for i in range(MAX_FRAMES):
        at = ptr + i * FRAME
        dur, flags = img.u8(at), img.u8(at + 1)
        frames.append((at, dur, img.u32(at + 0x04) & 0xFFFFFF))
        if flags & FLAG_GOTO:
            nxt = img.u32(at + GOTO_OPERAND) & 0xFFFFFF
            return frames, ("loop" if ptr <= nxt < at + FRAME else "goto 0x%06X" % nxt)
        if flags & FLAG_END:
            return frames, "end"
    return frames, "runaway"


def sprite_list(img, sl):
    """-> (pieces as [tile, w, h, x, y, ctrl], ok) -- cps2/sprites.py decode_sprite_list with the pack's [sprite_list]
    layout. +0x05 is the LAST piece's index (pieces = value + 1); +0x02 is the tile total, a checksum. [MEASURED over
    all 7,978 lists the export reaches: 7,960 add up with +1, NONE with u8(+0x05) as the count.] Found by the Homelab
    STL viewer agent (Felicia's right foot was missing); phobos's piece_table has the same gap."""
    pieces, ok = sprites.decode_sprite_list(img.u8, img.u16, img.u32, sl, LAYOUT)
    return [[p.tile, p.w, p.h, p.x, p.y, p.ctrl] for p in pieces], ok


block_tiles = sprites.block_tiles


def build():
    img, pg, tabs = Img(), pages(), phobos_tables()
    # vsavj.zip is maincpu-only; the GFX ROMs are in vsav.zip (same art), as cps2/gfx.py's own VSAV control reads them
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    tile_hist = {}

    def hist(abs_tile):
        if abs_tile not in tile_hist:
            px = gfx.tile_pixels(nib, abs_tile)
            tile_hist[abs_tile] = Counter(palette.rom_word_for_index(v) for v in px)   # INDEX v (0 = empty) -> ROM word 16 - v; empty -> word 0
        return tile_hist[abs_tile]

    anims, usage = {}, {}
    for pre, (cid, owner) in CHARS.items():
        page = pg.get(cid)
        seen, out, cnt, tiles = set(), [], Counter(), set()
        for table, idx, addr in tabs.get(pre, []):
            phobos_addr = addr
            if table in SIGNED_TABLES:      # the game's own reading of the entry (see SIGNED_TABLES)
                base = img.u32(SIGNED_TABLES[table] + 4 * cid)
                addr = base + img.s16(base + 2 * idx)
            frames, ends = walk(img, addr)
            rec = {"table": table, "index": idx, "addr": "0x%06X" % addr, "ends": ends, "frames": []}
            if addr != phobos_addr:
                rec["phobos_addr"] = "0x%06X" % phobos_addr
            for at, dur, sl in frames:
                ps, ok = sprite_list(img, sl) if sl else ([], False)
                rec["frames"].append({"record": "0x%06X" % at, "duration": dur, "sprite_list": "0x%06X" % sl,
                                      "tiles_ok": ok, "pieces": ps})
                if addr in seen or not ok:          # a list whose tiles don't add up to +0x02 is not counted
                    continue
                for tile, w, h, _x, _y, _ctrl in ps:
                    for t in block_tiles(tile, w, h):
                        a = page + t
                        tiles.add(a)
                        for k, v in hist(a).items():
                            cnt[k] += v * max(dur, 1)
            seen.add(addr)
            out.append(rec)
        anims[owner] = {"char_id": cid, "prefix": pre, "page": "0x%05X" % page, "animations": out}
        total = sum(v for k, v in cnt.items() if k != 0)
        usage[owner] = {"tiles": len(tiles), "animations": len(seen),
                        "pixels_by_word": {str(k): cnt.get(k, 0) for k in range(16)},
                        "order_by_use": [k for k, _ in sorted(((k, cnt.get(k, 0)) for k in range(1, 16)), key=lambda kv: (-kv[1], kv[0]))],
                        "share_by_word": {str(k): round(cnt.get(k, 0) / total, 4) if total else 0 for k in range(1, 16)}}
    return anims, usage


def attach(usage):
    """palette id -> usage, for the BODY palettes of each character (by metadata: the obvious owner)."""
    pal = json.loads(PALETTES.read_text())["palettes"]
    att = {}
    for p in pal:
        if p["kind"] == "body" and p["owner"] in usage:
            u = usage[p["owner"]]
            att[str(p["id"])] = {"basis": "by_metadata: the character's own body palette; every exported animation of "
                                          "the character counted (the runtime palette slot is not in the data)",
                                 "owner": p["owner"], "button": p["button"], **u}
    return att


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    anims, usage = build()
    pu = {"_generator": "tools/vsav_anim_export.py", "per_character": usage, "per_palette": attach(usage)}
    if a.sabotage:
        first = next(iter(usage.values()))
        first["pixels_by_word"]["1"] += 1
    ja = json.dumps({"_generator": "tools/vsav_anim_export.py", "characters": anims}, separators=(",", ":")) + "\n"
    ju = json.dumps(pu, indent=1) + "\n"
    if a.write:
        OUT_ANIMS.write_text(ja)
        OUT_USAGE.write_text(ju)
        for o, u in usage.items():
            print("%-9s %3d animations, %5d tiles, colours by use %s" % (o, u["animations"], u["tiles"], u["order_by_use"][:6]))
        return 0
    bad = [p.relative_to(ROOT) for p, t in ((OUT_ANIMS, ja), (OUT_USAGE, ju)) if not p.exists() or p.read_text() != t]
    for b in bad:
        print("vsav_anim_export: %s differs from a fresh generation (run --write)" % b)
    print("vsav_anim_export %s" % ("ok" if not bad else "FAIL"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

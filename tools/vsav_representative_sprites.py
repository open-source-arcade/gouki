#!/usr/bin/env python3
"""One representative sprite per VSAV character -- the standing pose -- as rows of palette WORDS, for drawing a
character in any palette (requested by the Homelab STL viewer agent for its palette widget).

    python3 tools/vsav_representative_sprites.py --write   # games/vsav/representative-sprites.json
    python3 tools/vsav_representative_sprites.py --check   # must equal a fresh generation

WHICH FRAME. Main animation table index 0, frame 0, for every character (games/vsav/anims.json, decoded from the ROM by
tools/vsav_anim_export.py). Index 0 is idle by phobos's anim-index.lua AGREED_NAMES ("BI=BI_idle; DE=DE_idle": two
independently annotated characters agree, and the table index is stable across characters) -- [SOURCE], extended to
all fifteen by that stability, not checked per character by eye.

PIXELS. Each piece [tile, w, h, x, y] covers w x h 16-pixel tiles: tile (col, row) = page + (tile & ~0xF) +
((tile + col) & 0xF) + 16*row, placed at (x + 16*col, y + 16*row) -- the arrangement offsets phobos measured against
live capture (48/48 pieces), unflipped. cps2/gfx.py tile_pixels gives the decoded index v (0 = empty); the ROM palette
word drawn is (16 - v) % 16 (INDEX TO WORD below). Where pieces overlap, the LATER piece in the list
is on top [MEASURED 2026-10-04, cps2/sprites.py OVERLAP; this file assumed "earlier" until then].

INDEX TO WORD [OBSERVED, 2026-10-04]: ROM word = (16 - v) % 16 -- word 0 (the line's header/counter) is never drawn,
word 1 is the outline. Found by the Homelab STL viewer agent rendering this file: all 15 characters right only under
16 - v; re-checked here (B.B. Hood, Morrigan, Victor by eye; edges darker for 14/15). The palette RAM the hardware
reads has transparent ENTRY 15 (probes/nbneo/palette-word-order.lua); the ROM line carries a header word in front, so
ROM word k is RAM entry k - 1. An earlier version of this file said ROM word = v ^ 0xF -- wrong by one: v ^ 0xF (= 15 - v) is the RAM ENTRY;
the ROM word is one more, because of the header.

PALETTE LINES. A piece's ctrl byte names a palette line counted from the body palette (cps2/sprites.py CTRL BYTE).
`rows` keeps one digit per pixel, so it cannot say which line a pixel uses; `other_line_pieces` counts the pieces whose
line is not 0, which are therefore shown here in the wrong colours. tools/sprite_render.py draws them right.
(Corrected 2026-12-22: this said the choice was made at runtime and is not in the data. It is in the data.)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, sprites  # noqa: E402

ANIMS = ROOT / "games" / "vsav" / "anims.json"
OUT = ROOT / "games" / "vsav" / "representative-sprites.json"


def build():
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    chars = json.loads(ANIMS.read_text())["characters"]
    out = {}
    for name, c in chars.items():
        page = int(c["page"], 16)
        anim = next(a for a in c["animations"] if a["table"] == "anim-index" and a["index"] == 0)
        frame = anim["frames"][0]
        pieces = [sprites.Piece(*p) for p in frame["pieces"]]
        img = sprites.crop(sprites.compose(pieces, page, lambda t: gfx.tile_pixels(nib, t), on_top="later"))
        out[name] = {"animation": {"table": "anim-index", "index": 0, "addr": anim["addr"]}, "frame": 0,
                     "sprite_list": frame["sprite_list"], "pieces": len(frame["pieces"]),
                     "other_line_pieces": sum(p.line != 0 for p in pieces),
                     "origin": img["origin"], "width": img["width"], "height": img["height"], "rows": img["rows"]}
    meta = {"_generator": "tools/vsav_representative_sprites.py",
            "frame_choice": "main animation table index 0 (idle by phobos AGREED_NAMES), frame 0, every character",
            "pixel": "one hex digit per pixel = the DECODED INDEX v from cps2/gfx.py tile_pixels; 0 = empty",
            "index_to_word": "the ROM palette word drawn is (16 - v) % 16: empty -> word 0 (the line's header, never "
                             "drawn); word 1 is the outline",
            "palette": "every piece shown in the body palette; other_line_pieces counts those the game draws from another line",
            "overlap": "later piece on top (measured: cps2/sprites.py OVERLAP)",
            "origin": "pixel offset of the character's position within the cropped image"}
    return {"meta": meta, "characters": out}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args()
    text = json.dumps(build(), indent=1) + "\n"
    if a.write:
        OUT.write_text(text)
        print("wrote %s" % OUT.relative_to(ROOT))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_representative_sprites %s" % ("ok" if ok else "FAIL -- differs from a fresh generation"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Render any ROM sprite list to a PNG, in any palette -- the portable front end of cps2/sprites.py + cps2/palette.py.

    python3 tools/sprite_render.py --game vsav --list 0x134B0A --page 0x30000 --palette 495 --out demitri.png
    python3 tools/sprite_render.py --game vsav --list 0x134B0A --page 0x30000 --palette 495 --flip --scale 3 --out d.png

--list   a ROM sprite-list address (a frame record's +0x04; games/vsav/anims.json "sprite_list")
--page   the owner's graphics page (anims.json "page"; for a player, (+0x18 & 0x6000) << 3)
         Pieces are flipped and coloured by their ctrl byte: line N = the chosen palette + N lines (cps2/sprites.py)
--palette a palette id from games/<game>/palettes.json (the colours; word drawn = cps2/palette.py rule)
Works for any game whose pack declares [sprite_list] (cps2/sprites.py layout_from_pack) and has a palettes.json and
GFX ROMs cps2/gfx.py can decode; a missing pack key raises rather than defaulting. Prints the composed size and the
sprite list's tile-total check (ok = the pieces add up to the list's own count).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, image, palette, sprites  # noqa: E402
from cps2 import png as png_mod  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402


def render(game, list_addr, page, palette_id, flip=False, scale=1, bg=(40, 40, 48)):
    pack = load_pack(game)
    data = image.load(pack, "data")
    u8 = lambda a: data[a]
    u16 = lambda a: (data[a] << 8) | data[a + 1]
    u32 = lambda a: (u16(a) << 16) | u16(a + 2)
    pieces, ok = sprites.decode_sprite_list(u8, u16, u32, list_addr, sprites.layout_from_pack(pack))
    nib = gfx.pixel_nibbles_for(pack)
    px = sprites.compose(pieces, page, lambda t: gfx.tile_pixels(nib, t), flip_x=flip, with_line=True)
    if not px:
        raise SystemExit("sprite_render: list 0x%06X draws nothing" % list_addr)
    xs, ys = [p[0] for p in px], [p[1] for p in px]
    width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    pals = {p["id"]: p for p in json.loads((ROOT / "games" / game / "palettes.json").read_text())["palettes"]}
    # a piece's ctrl line counts on from the chosen palette: line N is 0x20 * N further in ROM
    base = int(pals[palette_id]["cpu_address"], 16)
    lines = {n: [u16(base + 0x20 * n + 2 * i) for i in range(16)] for n in {v >> 4 for v in px.values()}}
    out = bytearray()
    for y in range(min(ys), max(ys) + 1):
        vs = (px.get((x, y), 0) for x in range(min(xs), max(xs) + 1))
        out += b"".join(bytes(palette.colour_for_index(lines[v >> 4], v & 15) if v else bg) * scale for v in vs) * scale
    return ((width, height, sorted(lines)), ok, png_mod.encode_png_rgb(width * scale, height * scale, bytes(out)),
            pals[palette_id]["pretty"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", required=True)
    ap.add_argument("--list", required=True, type=lambda s: int(s, 0))
    ap.add_argument("--page", required=True, type=lambda s: int(s, 0))
    ap.add_argument("--palette", required=True, type=int)
    ap.add_argument("--flip", action="store_true")
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    img, ok, data, name = render(a.game, a.list, a.page, a.palette, a.flip, a.scale)
    Path(a.out).write_bytes(data)
    print("wrote %s: %dx%d, tiles_ok=%s, palette %s, lines used %s" % (a.out, img[0], img[1], ok, name, img[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

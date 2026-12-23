#!/usr/bin/env python3
"""Which CPS2 sprite entry is on top where two overlap -- decided by the emulator's own picture, not by reading its
source. Input: probes/nbneo/obj-draw-order.lua output (scroll layers off, so only sprites are drawn).

    python3 tools/obj_draw_order.py order.txt

For each captured frame, every combination of (sprite list half 0/1) x (list read before / after the step) x
(palette RAM before / after) x (overlap rule: later entry on top / earlier entry on top) is composed to RGB and
compared with the picture:
  * `all`      -- agreement over every pixel the composition draws (finds the right half and moments: ~100%);
  * `disputed` -- agreement over only the pixels where the two overlap rules give DIFFERENT colours. This is the
                  measurement: the right rule scores ~all of them, the wrong one ~none. Both columns are printed so a
                  rule that "wins" on 3 pixels is visibly not a result.
Colour: RAM entry 15 - v for decoded index v (cps2/palette.py: ROM word (16 - v) % 16, RAM entry = ROM word - 1);
RGB with brightness [SOURCE nbneo-rr cps_pal.cpp]: c * 0x11 * (0x0F + 2 * (w >> 12)) // 0x2D. Position: 10-bit
signed less the sprite offset 0x40, 0x10 (the value the census recorded on every snapshot).
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, palette, sprites  # noqa: E402

OFFSET_X, OFFSET_Y = 0x40, 0x10
SCREEN_W, SCREEN_H = 384, 224
FLIP_X, FLIP_Y = 0x20, 0x40
TILE_PX = 16


def signed10(v):
    v &= 0x3FF
    return v - 0x400 if v & 0x200 else v


def parse(path):
    frames, cur = [], None
    for line in Path(path).read_text().splitlines():
        p = line.split()
        if len(p) < 2 or p[0] != "probe|":
            continue
        if p[1] == "N":
            cur = {"n": int(p[2]), "obj": defaultdict(list), "pal": {}, "screen": {}}
            frames.append(cur)
        elif p[1] == "O":
            tag, half, idx, x, y, tile, w, h, flips, slot = p[2], *map(int, p[3:7]), int(p[7], 16), *map(int, p[8:12])
            cur["obj"][(tag, half)].append((idx, x, y, tile, w, h, flips, slot))
        elif p[1] == "Q":
            hexw = p[4]
            cur["pal"][(p[2], int(p[3]))] = [int(hexw[i:i + 4], 16) for i in range(0, 64, 4)]
        elif p[1] == "X":
            y, row = int(p[2]), p[3]
            for x in range(SCREEN_W):
                cur["screen"][(x, y)] = tuple(int(row[6 * x + k:6 * x + k + 2], 16) for k in (0, 2, 4))
    return frames


def compose(entries, pal, tag, tile_pixels, later_on_top):
    px = {}
    order = sorted(entries) if later_on_top else sorted(entries, reverse=True)
    for idx, x, y, tile, w, h, flips, slot in order:
        x, y = signed10(x) - OFFSET_X, signed10(y) - OFFSET_Y
        tiles = sprites.block_tiles(tile, w, h)
        for r in range(h):
            for c in range(w):
                bx = x + TILE_PX * ((w - 1 - c) if flips & FLIP_X else c)
                by = y + TILE_PX * ((h - 1 - r) if flips & FLIP_Y else r)
                for i, v in enumerate(tile_pixels(tiles[r * w + c])):
                    if not v:
                        continue
                    tx, ty = i % TILE_PX, i // TILE_PX
                    X = bx + (TILE_PX - 1 - tx if flips & FLIP_X else tx)
                    Y = by + (TILE_PX - 1 - ty if flips & FLIP_Y else ty)
                    if 0 <= X < SCREEN_W and 0 <= Y < SCREEN_H:
                        px[(X, Y)] = palette.rgb_hw(pal[(tag, slot)][palette.ram_entry_for_index(v)])
    return px


def main():
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    cache = {}

    def tp(t):
        if t not in cache:
            cache[t] = gfx.tile_pixels(nib, t)
        return cache[t]
    for f in parse(sys.argv[1]):
        print("frame %d" % f["n"])
        for (otag, half), ents in sorted(f["obj"].items()):
            for ptag in ("before", "after"):
                later = compose(ents, f["pal"], ptag, tp, True)
                earlier = compose(ents, f["pal"], ptag, tp, False)
                disputed = [k for k in later if later[k] != earlier[k]]
                for name, img in (("later-on-top", later), ("earlier-on-top", earlier)):
                    a = sum(1 for k, c in img.items() if f["screen"][k] == c)
                    d = sum(1 for k in disputed if f["screen"][k] == img[k])
                    print("  list %-6s half %d  palette %-6s  %-15s all %6d/%-6d  disputed %5d/%d"
                          % (otag, half, ptag, name, a, len(img), d, len(disputed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

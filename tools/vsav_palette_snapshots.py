#!/usr/bin/env python3
"""On-screen palette snapshots: for each palette CONTENT the census saw, every sprite drawn with it on ONE captured
frame -- composited at its screen position, as the hardware lays it out -- so a palette can be shown on the art it
actually colours, in context.

    python3 tools/vsav_palette_snapshots.py --write             # games/vsav/palette-snapshots.json
    python3 tools/vsav_palette_snapshots.py --check             # the JSON must equal a fresh build (check_all)
    python3 tools/vsav_palette_snapshots.py --check --sabotage  # must fail
    python3 tools/vsav_palette_snapshots.py --png DIR [--only ID,...] [--scale N]   # look at them

INPUT: the `S` lines of games/vsav/sources/palette-census.txt (probes/nbneo/palette-census.lua). Per palette content
(the slot's 16 hardware palette RAM words) the probe keeps the frame and buffer half where entries drawn with it
covered the most 16x16 tiles, and lists every such entry: raw x, y, tile, w, h, flip bits (attr & 0x60), priority
(w0 >> 13), list index. A content seen in several runs keeps its largest frame (first run on a tie).

COMPOSITING [SOURCE nbneo-rr core/src/burn/drv/capcom/cps_obj.cpp Cps2ObjDraw + ctv_do.h PLOT]:
  * an entry's block is tile (base & ~0xF) + ((base + col) & 0xF) + 0x10 * row (cps2/sprites.py block_tiles);
  * x-flip (attr 0x20) draws column col at x + 16 * (w - 1 - col) with each tile's pixels mirrored; y-flip (0x40)
    the same vertically;
  * position is 10-bit signed (x & 0x3FF, sign at 0x200) less the sprite offset the game writes to the CPS2 object
    registers 0x400008 / 0x40000A [ROM 0x0012D4 / 0x0012DC from $3C/$3E(a5); boot constants 0x40, 0x10 at
    0x000952 / 0x00095A]; the probe records it per snapshot (0x40:0x10 on all 871) -- pixels off the 384x224
    screen are clipped, `origin` is the crop's top-left on screen;
  * OVERLAP: entries are painted in list order and a later one overwrites (unmasked PLOT stores unconditionally;
    the masked PLOT draws only over a LOWER ordinal) -- so the LATER entry is on top. Priority (w0 >> 13) orders
    sprites against the scroll layers, not against each other; it is kept per entry, unused here.
  Only entries using this palette are drawn: a sprite in another palette lying over them is not shown.
OUTPUT rows_z holds the decoded tile index (cps2/gfx tile_pixels: 0 = empty/transparent); colour = ROM word
(16 - v) % 16 of the palette (cps2/palette.py). Contents matching no ROM line (fades, flashes, cleared slots) are
kept with rom_palette_ids [] -- absent from the ROM is not absent from the screen.
"""
import argparse
import base64
import json
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, palette, sprites  # noqa: E402
from cps2 import png as png_mod  # noqa: E402

CENSUS = ROOT / "games" / "vsav" / "sources" / "palette-census.txt"
PALETTES = ROOT / "games" / "vsav" / "palettes.json"
OUT = ROOT / "games" / "vsav" / "palette-snapshots.json"
FLIP_X, FLIP_Y = 0x20, 0x40          # sprite attribute bits (cps2-obj.lua)
POS_MASK, POS_SIGN = 0x3FF, 0x200    # 10-bit signed sprite coordinates
TILE_PX = 16
ENTRY_FIELDS = ["x", "y", "tile", "w", "h", "flips", "priority", "index"]
SCREEN_W, SCREEN_H = 384, 224        # CPS2 visible area (FBNeo Cps2ObjDraw's CTT_CARE bounds)


def signed10(v):
    v &= POS_MASK
    return v - 2 * POS_SIGN if v & POS_SIGN else v


def read_snapshots():
    """-> {ram_words: snapshot source} -- the largest frame per content over every run."""
    best, run = {}, None
    for line in CENSUS.read_text().splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] != "probe|":
            continue
        if parts[1] == "R":
            run = parts[2]
        elif parts[1] == "S":
            words, area, src, frame, half, mode, offset, entries = parts[2], int(parts[3]), parts[4], \
                int(parts[5]), int(parts[6]), parts[7], parts[8], parts[9]
            ox, oy = (int(v, 16) for v in offset.split(":"))
            if words in best and best[words]["tile_area"] >= area:
                continue
            ents = []
            for e in entries.split(";"):
                x, y, tile, w, h, flips, prio, idx = e.split(",")
                ents.append({"x": signed10(int(x)) - ox, "y": signed10(int(y)) - oy, "tile": int(tile, 16), "w": int(w),
                             "h": int(h), "flips": int(flips), "priority": int(prio), "index": int(idx)})
            best[words] = {"tile_area": area, "run": run, "source": src, "frame": frame, "half": half,
                           "mode_words": mode, "obj_offset": [ox, oy], "entries": ents}
    return best


def composite(entries, tile_pixels):
    """{(x, y): index}, later list entries on top."""
    px = {}
    for e in sorted(entries, key=lambda e: e["index"]):
        tiles = sprites.block_tiles(e["tile"], e["w"], e["h"])
        fx, fy = e["flips"] & FLIP_X, e["flips"] & FLIP_Y
        for r in range(e["h"]):
            for c in range(e["w"]):
                data = tile_pixels(tiles[r * e["w"] + c])
                bx = e["x"] + TILE_PX * ((e["w"] - 1 - c) if fx else c)
                by = e["y"] + TILE_PX * ((e["h"] - 1 - r) if fy else r)
                for i, v in enumerate(data):
                    if v:
                        tx, ty = i % TILE_PX, i // TILE_PX
                        x, y = bx + (TILE_PX - 1 - tx if fx else tx), by + (TILE_PX - 1 - ty if fy else ty)
                        if 0 <= x < SCREEN_W and 0 <= y < SCREEN_H:
                            px[(x, y)] = v
    return px


def pack_rows(rows):
    return base64.b64encode(zlib.compress("".join(rows).encode(), 9)).decode()


def unpack_rows(s):
    flat = zlib.decompress(base64.b64decode(s["rows_z"])).decode()
    return [flat[i:i + s["width"]] for i in range(0, len(flat), s["width"])] if s["width"] else []


def build():
    pal = json.loads(PALETTES.read_text())["palettes"]
    rom_lines = {}
    for p in pal:
        w = p["words"]
        for k in range(0, len(w) - 63, 64):
            rom_lines.setdefault(palette.colours_key(palette.words(w[k:k + 64])), []).append(
                {"id": p["id"], "line": k // 64})
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    cache = {}

    def tile_pixels(t):
        if t not in cache:
            cache[t] = gfx.tile_pixels(nib, t)
        return cache[t]
    snaps = []
    for words, s in sorted(read_snapshots().items()):
        img = sprites.crop(composite(s["entries"], tile_pixels))
        matches = rom_lines.get(palette.ram_key(palette.words(words)), [])
        snaps.append({"ram_words": words, "rom_palettes": matches, "ambiguous": len(matches) > 1,
                      "width": img["width"], "height": img["height"],
                      "origin": [-img["origin"][0], -img["origin"][1]], "rows_z": pack_rows(img["rows"]),
                      "offscreen": not img["rows"],
                      "from": {k: s[k] for k in ("run", "source", "frame", "half", "mode_words", "obj_offset",
                                                 "tile_area")},
                      "entries": [[e[k] for k in ENTRY_FIELDS] for e in s["entries"]]})
    by_palette = {}
    for i, s in enumerate(snaps):
        for m in s["rom_palettes"]:
            by_palette.setdefault(str(m["id"]), []).append(i)
    meta = {"_generator": "tools/vsav_palette_snapshots.py", "census": str(CENSUS.relative_to(ROOT)),
            "snapshots": len(snaps), "matched": sum(1 for s in snaps if s["rom_palettes"]),
            "palettes_with_a_snapshot": len(by_palette),
            "rows_z": "base64 of zlib(height rows of width hex digits, concatenated): decoded tile index per pixel, "
                      "0 = transparent; colour = ROM word (16 - v) % 16. Browser: DecompressionStream('deflate')",
            "entry_fields": ENTRY_FIELDS,
            "origin": "the crop's top-left on the 384x224 screen",
            "offscreen": sum(1 for s in snaps if s["offscreen"]),
            "overlap": "later list entry on top [SOURCE FBNeo Cps2ObjDraw]; only this palette's entries drawn",
            "scope": "sprites (object layer) only; scroll layers are not captured yet"}
    return {"meta": meta, "by_palette": by_palette, "snapshots": snaps}


def write_pngs(data, out, only, scale, bg=(40, 40, 48)):
    out.mkdir(parents=True, exist_ok=True)
    pals = {p["id"]: p for p in json.loads(PALETTES.read_text())["palettes"]}
    n = 0
    for pid, idxs in sorted(data["by_palette"].items(), key=lambda kv: int(kv[0])):
        if only and int(pid) not in only:
            continue
        for i in idxs:
            s = data["snapshots"][i]
            ln = next(m["line"] for m in s["rom_palettes"] if m["id"] == int(pid))
            line = palette.words(pals[int(pid)]["words"])[ln * 16:ln * 16 + 16]
            buf = bytearray()
            for r in unpack_rows(s):
                row = b"".join(bytes(palette.colour_for_index(line, int(ch, 16)) or bg) * scale for ch in r)
                buf += row * scale
            (out / ("%s-%d.png" % (pid, i))).write_bytes(
                png_mod.encode_png_rgb(s["width"] * scale, s["height"] * scale, bytes(buf)))
            print("%s-%d.png  %dx%d  %s  %s frame %d" % (pid, i, s["width"], s["height"], pals[int(pid)]["pretty"],
                                                        s["from"]["source"], s["from"]["frame"]))
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--png", metavar="DIR")
    ap.add_argument("--only", default="")
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    data = build()
    if a.png:
        write_pngs(data, Path(a.png), {int(x) for x in a.only.split(",") if x}, a.scale)
        return 0
    if a.sabotage:
        data["snapshots"][0]["entries"][0][0] += 1
    text = json.dumps(data, separators=(",", ":")) + "\n"
    if a.write:
        OUT.write_text(text)
        print(json.dumps(data["meta"], indent=1), "\n%d bytes" % len(text))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_palette_snapshots %s" % ("ok" if ok else "FAIL -- %s differs from a fresh build" % OUT.relative_to(ROOT)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

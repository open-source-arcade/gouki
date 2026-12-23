#!/usr/bin/env python3
"""Render a CPS2 stage backdrop plane to PNG from ROM data alone -- no emulator.

    python3 tools/render_stage.py --game vsav --stage 0 --layer scroll2 --out /tmp
    python3 tools/render_stage.py --game vsav --stage all --layer all --out /tmp

WHAT THIS PROVES, AND WHAT IT DOES NOT. A stage backdrop's ``geometry`` -- which
tile sits where -- is a ROM asset: three loaders expand a one- or two-level
index of superblock ids into (tile code, attribute) pairs, and this script walks
the SAME ROM libraries the 68000 does (never the run-time tilemap RAM) and blits
the tiles. If the output is coherent art, the geometry claim holds. See
[[VSAV Stage Tilemap and Scroll Layers]] / [[SFA3 Stage Tilemap and Scroll Layers]].

Two things are deliberately NOT settled here and the output must be read with
them in mind:

  * ``COLOUR from ROM alone is still approximate.`` Without ``--palette-start`` tiles
    are rendered GRAYSCALE by palette index -- the shapes are real, the greys are
    not the game's colours. The per-pixel rule itself is settled for VSAV
    [MEASURED 2026-10-04]: index v draws palette RAM entry 15 - v of line a & 0x1F
    in the plane's page (cps2/scroll.py, pixel-exact in tests/test_scroll.py); what
    a ROM-only render lacks is WHICH ROM palette block the game loads into each
    page. For the game's real colours on any frame, use cps2/scroll.py on a live
    capture (games/vsav/stage-snapshots.json).

  * ``SUPERBLOCK ORDERING`` was an assumption when this was written; it is settled for the whole planes and for the wide
    scroll1 [MEASURED 2026-12-23, `stage_cells`]. This command still draws a wide scroll1's first half only; the sprite
    viewer (tools/viewer_build.py) draws all of it, in colour. (The VSAV render that first justified this was reported as
    "scroll2: stage 0's cathedral arches"; that layer label was wrong -- scroll2
    and scroll3 were swapped in games/vsav/game.toml until 2026-10-04 -- and the
    claim did not reproduce. With the labels corrected, stage 0's scroll2 is the
    floor and its ornaments, scroll3 the moon, clouds and gargoyle.) It is a defensible convention, not a measured hardware fact --
    ``--sb-order`` exists to try the alternative, and disagreement is recorded,
    never hidden.

Everything the render needs comes from ``games/<game>/game.toml``'s ``[stage]``
block -- adding a game is a config edit, not a code edit. Tile GFX comes from the
full graphics romset (vsav.zip for vsav, whose game.toml zip is MAINCPU-only).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cps2 import gamepack, image, gfx, png, scroll  # noqa: E402

LAYERS = ("scroll1", "scroll2", "scroll3")

# Tile pixel size per plane, and how a hardware tile code maps to a
# `cps2.gfx.pixel_nibbles` 16x16-tile slice (SFA3 chapter section 5a, CPS2-wide).
#   scroll1 8x8   -> half of a 16x16 tile: tile (off + code>>1), (code&1) picks
#                    the top/bottom 8 rows, cols 0-7.
#   scroll2 16x16 -> tile (off + code), whole 16x16.
#   scroll3 32x32 -> four consecutive 16x16 tiles read as a flat 32-wide strip:
#                    pixel_nibbles[(off + 4*code)*256 + 32*row : +32].
TILE_PX = scroll.TILE_PX                     # one copy: cps2/scroll.py


class Pack:
    """Thin reader over one game's [stage] config + its data/GFX views."""

    def __init__(self, game: str):
        self.game = game
        self.pack = gamepack.load_pack(game)
        self.data = image.load(self.pack, "data")
        # 0x800000 bytes into the PACKED 4bpp GFX ROM, where a 16x16 tile is
        # 0x80 bytes -> tile index 0x10000 in cps2.gfx's unpacked pixel_nibbles.
        self.scroll_off = self.pack.get("stage.gfx_scroll_off") // 0x80  # -> tiles
        self.count = self.pack.get("stage.count")
        self.pn = gfx.pixel_nibbles_for(self.pack)

    def w(self, addr: int) -> int:
        return int.from_bytes(self.data[addr:addr + 2], "big")

    def get(self, key: str, default=None):
        try:
            return self.pack.get(key)
        except Exception:
            return default


def id_count(p: Pack, layer: str, mode: int, stage: int = -1) -> int:
    if layer == "scroll1":
        return p.get(f"stage.id_count.scroll1_mode{mode}")
    return p.get(f"stage.id_count.{layer}") * (2 if stage in p.get("stage.second_map.stages", []) and layer == "scroll2" else 1)


def superblock_ids(p: Pack, layer: str, stage: int) -> tuple[list[int], int]:
    """The stage's superblock-id array for one layer, plus its MODE byte."""
    mode_t = p.get(f"stage.mode_table.{layer}")
    offs_t = p.get(f"stage.offset_table.{layer}")
    mode = p.data[mode_t + 2 * stage + 1]
    off = p.w(offs_t + 2 * stage)
    base = offs_t + off
    n = id_count(p, layer, mode, stage)
    return list(p.data[base:base + n]), mode


def record_pairs(p: Pack, base: int, n: int, fmt: str) -> list[tuple[int, int]]:
    """`n` (code, attr) word pairs from a library record at `base`."""
    if fmt == "split":                       # n code words, then n attribute BYTES (stride 3 n)
        return [(p.w(base + 2 * i), p.data[base + 2 * n + i]) for i in range(n)]
    return [(p.w(base + 4 * i), p.w(base + 4 * i + 2)) for i in range(n)]  # interleaved


# CPS2 tilemap swizzle: screen tile (fx, fy) -> tile-entry index the hardware
# reads there. [ROM] reference/fbneo-rr cps_scr.cpp (scroll1/3), cpsrd.cpp
# FindTile (scroll2); each is the C expression `p >> 2` with p the byte offset.
SWIZZLE = scroll.SWIZZLE                     # one copy: cps2/scroll.py
PLANE_TILES = scroll.PLANE_TILES          # every scroll plane is 64x64 tile entries


def _isqrt(n: int) -> int:
    r = int(n ** 0.5)
    while r * r > n:
        r -= 1
    while (r + 1) * (r + 1) <= n:
        r += 1
    return r


def simulate_ram(p: Pack, layer: str, stage: int, bank: int = 0) -> tuple[dict, int]:
    """Replay the stage loader's writes into a virtual 64x64 tilemap and return
    ``{tile-entry index -> (hardware code, attr)}`` plus the MODE byte.

    This reproduces the game's own expander (the stage tiddler's section 4), not
    a re-imagining of it: the tile the hardware later reads at screen (fx, fy)
    is the one written here at ``SWIZZLE[layer](fx, fy)``. The write strides all
    derive from the ``[stage]`` config -- a block is ``bw x bw`` tiles, a
    superblock ``sbw x sbw``, and superblocks stack in RAM. ``bank`` picks which
    plane's worth of superblock ids to expand: scroll2 may hold a second whole
    map there, and a wide scroll1 (MODE 2) its other half -- `stage_cells` puts
    the two halves together."""
    fmt = p.get(f"stage.record_format.{layer}", "interleaved")
    code_base = p.get(f"stage.code_base.{layer}")
    sb_lib = p.get(f"stage.superblock.{layer}")
    sb_stride = p.get(f"stage.superblock_stride.{layer}")
    block_lib = p.get(f"stage.superblock.{layer}_block", None)
    ids, mode = superblock_ids(p, layer, stage)
    ram: dict[int, tuple[int, int]] = {}

    if block_lib is None:                        # one level (no block library): linear
        per = sb_stride // 4 if fmt == "interleaved" else sb_stride // 3
        bank1 = PLANE_TILES * PLANE_TILES // per
        for sb, sid in enumerate(ids[bank * bank1:(bank + 1) * bank1]):
            rec = record_pairs(p, sb_lib + sid * sb_stride, per, fmt)
            for t, (c, a) in enumerate(rec):
                ram[sb * per + t] = (c + code_base, a)
        return ram, mode

    # two levels (a block library is declared): superblock -> grid of blocks -> tiles
    blk_stride = p.get(f"stage.superblock_stride.{layer}_block")
    per_block = blk_stride // 4 if fmt == "interleaved" else blk_stride // 3
    bw = _isqrt(per_block)                        # tiles across a block
    bcols = _isqrt(sb_stride // 2)                # blocks across a superblock
    sbw = bcols * bw                              # tiles across a superblock
    sb_tiles = sbw * sbw
    bank1 = PLANE_TILES * PLANE_TILES // sb_tiles
    for sb, sid in enumerate(ids[bank * bank1:(bank + 1) * bank1]):
        sbase = sb_lib + sid * sb_stride
        for bi in range(bcols * bcols):
            bid = p.w(sbase + 2 * bi)
            br, bc = bi // bcols, bi % bcols
            rec = record_pairs(p, block_lib + bid * blk_stride, per_block, fmt)
            for k, (c, a) in enumerate(rec):
                tr, tc = br * bw + k // bw, bc * bw + k % bw
                ram[sb * sb_tiles + tr * sbw + tc] = (c + code_base, a)
    return ram, mode


def stage_cells(p: Pack, layer: str, stage: int, bank: int = 0) -> tuple[int, int, dict]:
    """(columns, rows, {(fx, fy): (code, attr)}) of one layer of a stage, as the camera sees it.

    A MODE 2 scroll1 is WIDE: its 8 superblocks are 4 across and 2 down (128 x 64 tiles), and the game keeps the half
    around the camera in the 64-tile plane, column X of the map in plane column X mod 64 [MEASURED 2026-12-23: every
    visible cell of 20 of 20 wide captures, games/*/stage-captures.json]."""
    ram, mode = simulate_ram(p, layer, stage, bank)
    if layer != "scroll1" or mode == 0:
        n = PLANE_TILES
        return n, n, {(x, y): ram[SWIZZLE[layer](x, y)] for y in range(n) for x in range(n) if SWIZZLE[layer](x, y) in ram}
    ram.update({k + PLANE_TILES ** 2: v for k, v in simulate_ram(p, layer, stage, 1)[0].items()})
    return 128, 64, {(x, y): ram[(((y >> 5) * 4 + (x >> 5)) << 10) + ((x & 31) << 5) + (y & 31)] for y in range(64) for x in range(128)}


def tile_values(p: Pack, layer: str, code: int) -> bytes | None:
    """One tile's palette-index pixels (tpx*tpx bytes, 0=transparent), or None
    if the code lands outside the GFX region."""
    tpx = TILE_PX[layer]
    pn = p.pn
    if layer == "scroll2":
        at = p.scroll_off + code
        if (at + 1) * 256 > len(pn):
            return None
        return gfx.tile_pixels(pn, at)
    if layer == "scroll1":                   # 8x8 = one half of a 16x16 tile
        at = p.scroll_off + (code >> 1)
        if (at + 1) * 256 > len(pn):
            return None
        tp = gfx.tile_pixels(pn, at)
        r0 = (code & 1) * 8
        return b"".join(tp[(r0 + r) * 16:(r0 + r) * 16 + 8] for r in range(8))
    at = p.scroll_off + 4 * code             # scroll3 32x32 = 4 tiles, flat strip
    if (at + 4) * 256 > len(pn):
        return None
    return pn[at * 256:(at + 4) * 256]


def oriented(v: bytes, tpx: int, attr: int) -> bytes:
    """Apply the CPS2 scroll attribute's flip bits to a tile's pixels:
    bit 5 (0x20) = X flip (horizontal), bit 6 (0x40) = Y flip (vertical).
    [ROM] reference/fbneo-rr cps_scr.cpp / cpsrd.cpp (nCpstFlip = (a>>5)&3),
    cpst.cpp (&1 horizontal, &2 vertical)."""
    if not attr & 0x60:
        return v
    rows = [v[r * tpx:(r + 1) * tpx] for r in range(tpx)]
    if attr & 0x20:
        rows = [row[::-1] for row in rows]
    if attr & 0x40:
        rows = rows[::-1]
    return b"".join(rows)


def palette_lines(p: Pack, start: int, n_lines: int) -> list[list[tuple[int, int, int]]]:
    """`n_lines` RGB444BE palettes (16 colours each) at a PalMod `start`."""
    base = (p.get("stage.palette.prog_base") + start
            + p.get("stage.palette.region_shift"))
    out = []
    for ln in range(n_lines):
        line = []
        for i in range(16):
            wd = p.w(base + ln * 0x20 + 2 * i)
            r, g, b = (wd >> 8) & 0xF, (wd >> 4) & 0xF, wd & 0xF
            line.append((r * 17, g * 17, b * 17))
        out.append(line)
    return out


def render_layer(p: Pack, stage: int, layer: str, out_dir: Path,
                 pal_start: int | None = None, pal_lines: int = 32) -> Path:
    ram, mode = simulate_ram(p, layer, stage)
    swz = SWIZZLE[layer]
    tpx = TILE_PX[layer]
    pw = ph = PLANE_TILES * tpx
    lines = palette_lines(p, pal_start, pal_lines) if pal_start is not None else None
    img = bytearray(pw * ph) if lines is None else None
    rgb = bytearray(pw * ph * 3) if lines is not None else None

    for fy in range(PLANE_TILES):
        for fx in range(PLANE_TILES):
            cell = ram.get(swz(fx, fy))
            if cell is None:
                continue
            code, attr = cell
            v = tile_values(p, layer, code)
            if v is None:
                continue
            v = oriented(v, tpx, attr)
            tx, ty = fx * tpx, fy * tpx
            if lines is None:                    # grayscale
                for r in range(tpx):
                    b = (ty + r) * pw + tx
                    img[b:b + tpx] = v[r * tpx:r * tpx + tpx]
            else:                                # colour
                pal = lines[(attr & 0x1F) % len(lines)]
                for r in range(tpx):
                    for c in range(tpx):
                        idx = v[r * tpx + c]
                        if idx == 0:             # transparent
                            continue
                        col = pal[(16 - idx) % 16]     # SFA3 reverse-index rule
                        o = ((ty + r) * pw + tx + c) * 3
                        rgb[o:o + 3] = bytes(col)

    if lines is None:
        tag = "gray"
        data = png.encode_png_indexed4(pw, ph, bytes(img),
                                       [(g * 17, g * 17, g * 17) for g in range(16)])
    else:
        tag = f"colour_{pal_start:05x}"
        data = png.encode_png_rgb(pw, ph, bytes(rgb))
    suffix = "" if mode == 0 else f"_mode{mode}"
    out = out_dir / f"{p.game}_stage{stage:02d}_{layer}_{tag}{suffix}.png"
    out.write_bytes(data)
    note = "" if mode == 0 else f"  [MODE {mode}: windowed -- first-bank approximation]"
    print(f"  {out.name}: {pw}x{ph}px{note}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True)
    ap.add_argument("--stage", default="0", help="stage index, or 'all'")
    ap.add_argument("--layer", default="all", choices=("all", *LAYERS))
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--palette-start", default=None,
                    help="a PalMod BG-block start (hex); enables colour output")
    ap.add_argument("--palette-lines", default=32, type=int,
                    help="palette lines to read (default 32 = one full CPS2 scroll page)")
    args = ap.parse_args()
    pal_start = int(args.palette_start, 0) if args.palette_start else None

    p = Pack(args.game)
    args.out.mkdir(parents=True, exist_ok=True)
    stages = range(p.count) if args.stage == "all" else [int(args.stage, 0)]
    layers = LAYERS if args.layer == "all" else [args.layer]
    for st in stages:
        print(f"stage {st}:")
        for layer in layers:
            try:
                render_layer(p, st, layer, args.out, pal_start, args.palette_lines)
            except Exception as e:  # a layer a game does not declare, etc.
                print(f"  {layer}: SKIP ({e})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

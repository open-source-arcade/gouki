"""CPS2 scroll layers (stage backgrounds): redraw one frame's three planes from video RAM and the video registers.

CPS2-general hardware rules; the per-board numbers (which register holds the layer control, which bits enable which
layer) come from the game pack's [video] section via `pack.get` -- absent raises. VSAV is the control.

INPUT (probes/nbneo/lib/cps2-scroll.lua dumps all of it):
  * `video`: video RAM 0x900000..0x92FFFF as bytes, big-endian words (nbneo's `video` view);
  * `regs`:  the 0x100 bytes of CPS-A/CPS-B registers (nbneo's `cpsb` view, big-endian);
  * `palette`: palette RAM 0x90C000.. (6 pages x 0x400 bytes) of the frame BEFORE the one drawn [MEASURED: the
    picture uses the previous frame's palette -- 4,465 scroll2 mismatches on animated lines, all fixed by it.
    The registers too: with a moving camera only the frame before matches, tools/stage_capture.py, 2026-12-23];
  * `tile_pixels(t)`: 256 decoded indices of 16x16 GFX tile t (cps2/gfx.py), t counted from the start of GFX ROM.

THE RULES [SOURCE nbneo-rr core/src/burn/drv/capcom: cps_draw.cpp, cps_scr.cpp, cpsrd.cpp, cpsr.cpp, cpst.cpp;
MEASURED 2026-10-04 against the emulator's single-layer frames -- tests/test_scroll.py]
  * a plane's map base is register value << 8, & 0xFFC000; 64 x 64 entries of (code word, attribute word), found
    through the plane's swizzle (SWIZZLE);
  * screen (x, y) -> plane (x + scrollX + 0x40, y + scrollY + 0x10), wrapped to the plane (64 tiles of 8 / 16 / 32
    px); scroll2 adds a per-line row-scroll value when register 0x22 bit 0 is set: rowtable[(reg 0x20 + 16 + y) &
    0x3FF], the table at register 0x08 << 8 & 0xFFF800;
  * tiles: scroll GFX starts `gfx_scroll_off` bytes in (0x800000 = 16x16 tile 0x10000); scroll1 8x8 = half a 16x16
    tile (code >> 1, row half code & 1); scroll2 16x16 = tile code; scroll3 32x32 = four 16x16 tiles read as one flat
    32-wide strip; codes wrap at the GFX size (FBNeo nCpsGfxMask);
  * attribute: line = a & 0x1F, x-flip 0x20, y-flip 0x40;
  * colour: palette page 1 / 2 / 3 for scroll1 / 2 / 3, entry 15 - v of the line (cps2/palette.py
    ram_entry_for_index -- the same rule as sprites); v = 0 is transparent;
  * order: the layer-control register (pack video.layer_control) holds four 2-bit slots, bottom (bits 6-7) to top
    (bits 12-13): 0 = sprites, 1..3 = scroll1..3; a layer repeated lower down is dropped; a layer is drawn only if
    its enable bit (pack video.layer_enable) is set.
NOT HERE: sprites (cps2/sprites.py), the layer-vs-sprite priority register 0x400004 (not in the `cpsb` view), and
mid-frame register changes (raster splits) -- one register set per frame is assumed.
"""
from __future__ import annotations

from typing import Callable

from cps2 import palette

LAYERS = ("scroll1", "scroll2", "scroll3")
SCREEN_W, SCREEN_H = 384, 224
PLANE_TILES = 64
VIDEO_BASE = 0x900000
MAP_BASE_MASK = 0xFFC000
ROWSCROLL_BASE_MASK = 0xFFF800
ROWSCROLL_ROWS_MASK = 0x3FF
ROWSCROLL_LINE_OFFSET = 16
SCREEN_OFFSET_X, SCREEN_OFFSET_Y = 0x40, 0x10      # cps_draw.cpp: nScrX += 0x40, nScrY += 0x10
PALETTE_PAGE_BYTES = 0x400
PALETTE_LINE_BYTES = 0x20
GFX_TILE_BYTES = 0x80                              # a packed 16x16 4bpp tile
TILE_PX = {"scroll1": 8, "scroll2": 16, "scroll3": 32}
PALETTE_PAGE = {"scroll1": 1, "scroll2": 2, "scroll3": 3}
LINE_MASK, FLIP_X, FLIP_Y = 0x1F, 0x20, 0x40

# CPS-A registers (byte offsets into the `cpsb` dump)
REG_MAP_BASE = {"scroll1": 0x02, "scroll2": 0x04, "scroll3": 0x06}
REG_ROWSCROLL_BASE = 0x08
REG_SCROLL_X = {"scroll1": 0x0C, "scroll2": 0x10, "scroll3": 0x14}
REG_SCROLL_Y = {"scroll1": 0x0E, "scroll2": 0x12, "scroll3": 0x16}
REG_ROWSCROLL_START = 0x20
REG_VIDEO_CONTROL = 0x22
ROWSCROLL_ENABLE = 0x01                            # video control bit 0: scroll2 row scroll on

SWIZZLE = {   # plane tile (fx, fy) -> entry index [cps_scr.cpp scroll1/3, cpsrd.cpp FindTile scroll2]
    "scroll1": lambda fx, fy: ((fy & 0x20) << 6) | ((fx & 0x3F) << 5) | (fy & 0x1F),
    "scroll2": lambda fx, fy: ((fy & 0x30) << 6) | ((fx & 0x3F) << 4) | (fy & 0x0F),
    "scroll3": lambda fx, fy: ((fy & 0x38) << 6) | ((fx & 0x3F) << 3) | (fy & 0x07),
}
SPRITES = 0                                        # layer-control slot value for the sprite plane


def reg(regs: bytes, off: int) -> int:
    return (regs[off] << 8) | regs[off + 1]


def word(buf: bytes, off: int) -> int:
    return (buf[off] << 8) | buf[off + 1]


def map_base(regs: bytes, layer: str) -> int:
    return (reg(regs, REG_MAP_BASE[layer]) << 8) & MAP_BASE_MASK


def row_offsets(video: bytes, regs: bytes) -> list[int] | None:
    """scroll2's per-line x offsets, or None when row scroll is off."""
    if not reg(regs, REG_VIDEO_CONTROL) & ROWSCROLL_ENABLE:
        return None
    tab = ((reg(regs, REG_ROWSCROLL_BASE) << 8) & ROWSCROLL_BASE_MASK) - VIDEO_BASE
    start = reg(regs, REG_ROWSCROLL_START) + ROWSCROLL_LINE_OFFSET
    return [word(video, tab + 2 * ((start + y) & ROWSCROLL_ROWS_MASK)) for y in range(SCREEN_H)]


def tile_reader(tile_pixels: Callable[[int], bytes], gfx_scroll_off: int, gfx_tiles: int):
    """layer, code -> the tile's decoded indices, TILE_PX[layer] square, row-major."""
    first = gfx_scroll_off // GFX_TILE_BYTES
    cache: dict = {}

    def t16(n):
        return tile_pixels((first + n) % gfx_tiles)

    def read(layer, code):
        key = (layer, code)
        if key not in cache:
            if layer == "scroll1":
                tp, r0 = t16(code >> 1), (code & 1) * 8
                cache[key] = b"".join(tp[(r0 + r) * 16:(r0 + r) * 16 + 8] for r in range(8))
            elif layer == "scroll2":
                cache[key] = t16(code)
            else:                                   # four consecutive 16x16 tiles read as one 32-wide strip
                cache[key] = b"".join(t16(4 * code + k) for k in range(4))
        return cache[key]
    return read


def layer_indices(video: bytes, regs: bytes, layer: str, read_tile, rowscroll: bool = True) -> dict:
    """{(x, y): (v, line)} for every non-transparent screen pixel of one plane."""
    T, swz = TILE_PX[layer], SWIZZLE[layer]
    size = PLANE_TILES * T
    base = map_base(regs, layer) - VIDEO_BASE
    sx = reg(regs, REG_SCROLL_X[layer]) + SCREEN_OFFSET_X
    sy = reg(regs, REG_SCROLL_Y[layer]) + SCREEN_OFFSET_Y
    rows = row_offsets(video, regs) if (layer == "scroll2" and rowscroll) else None
    out = {}
    for y in range(SCREEN_H):
        py = (y + sy) % size
        lx = sx + (rows[y] if rows else 0)
        for x in range(SCREEN_W):
            px = (x + lx) % size
            o = base + 4 * swz(px // T, py // T)
            code, attr = word(video, o), word(video, o + 2)
            cx, cy = px % T, py % T
            if attr & FLIP_X:
                cx = T - 1 - cx
            if attr & FLIP_Y:
                cy = T - 1 - cy
            v = read_tile(layer, code)[cy * T + cx]
            if v != palette.TRANSPARENT_INDEX:
                out[(x, y)] = (v, attr & LINE_MASK)
    return out


def colour(pal: bytes, layer: str, line: int, v: int) -> tuple[int, int, int]:
    """`pal` = palette RAM from 0x90C000 (the previous frame's)."""
    o = PALETTE_PAGE[layer] * PALETTE_PAGE_BYTES + line * PALETTE_LINE_BYTES + 2 * palette.ram_entry_for_index(v)
    return palette.rgb_hw(word(pal, o))


def layer_rgb(video: bytes, regs: bytes, pal: bytes, layer: str, read_tile, rowscroll: bool = True) -> dict:
    return {xy: colour(pal, layer, ln, v) for xy, (v, ln) in layer_indices(video, regs, layer, read_tile,
                                                                            rowscroll).items()}


def draw_order(regs: bytes, layer_control: int, layer_enable: list[int]) -> list[str]:
    """the scroll layers drawn this frame, bottom first (sprites' slot left out); FBNeo Cps2Layers."""
    lc = reg(regs, layer_control)
    slots = [(lc >> s) & 3 for s in (6, 8, 10, 12)]
    for hi in range(3, 0, -1):                       # a layer repeated lower down is dropped
        for lo in range(hi):
            if slots[lo] == slots[hi]:
                slots[lo] = -1
    return [LAYERS[s - 1] for s in slots if s > SPRITES and lc & layer_enable[s - 1]]


def layers_from_pack(pack) -> tuple[int, list[int]]:
    """(layer-control register offset, [enable bit of scroll1, scroll2, scroll3]) from the pack's [video]."""
    return pack.get("video.layer_control"), list(pack.get("video.layer_enable"))


def background_rgb(video: bytes, regs: bytes, pal: bytes, read_tile, layer_control: int,
                   layer_enable: list[int]) -> dict:
    """the scroll layers composited in the frame's own order (no sprites): {(x, y): (r, g, b)}."""
    out = {}
    for layer in draw_order(regs, layer_control, layer_enable):
        out.update(layer_rgb(video, regs, pal, layer, read_tile))
    return out

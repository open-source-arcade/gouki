"""CPS2 sprite assembly: decode a ROM sprite list, and compose its pieces into an indexed image -- in order.

CPS2-general; the one game-specific input is the sprite-list LAYOUT, which comes from the game pack's [sprite_list]
section (`layout_from_pack`), so a game with a different list format supplies its own numbers or does not use this.

SPRITE LIST [ROM, VSAV -- phobos's chain, measured against live capture; wiki "CPS2 Sprite-Engine Pattern Library"]
  +last_index (u8)  index of the LAST piece: the list holds value + 1 pieces [MEASURED: 7,960 of 7,978 lists' tile
                    totals add up only this way -- tools/vsav_anim_export.py]
  +tile_total (u16) total 16x16 tiles over all pieces: a checksum (ok = it adds up)
  +arrangement (u32) pointer to 4 bytes per piece: s16 x, s16 y (where the piece's top-left sits from the origin)
  +pieces           4 bytes per piece: tile word, size byte ((h-1) << 4 | (w-1), in 16 px tiles), ctrl byte
CTRL BYTE [ROM vsavj 0x01B234, MEASURED tools/piece_attr_check.py: 291,000 writes over 15 characters, 0 differ]
  0x20 mirrors the piece in X and 0x40 in Y, each inside the piece's own box (its x, y do not move); 0x1F is a palette
  line. The drawing object's +0x0E decides what the line means: 0 = it is the line; negative = it is ADDED to the
  object's own line +0x0F (what every player does); positive = it is ignored and +0x0F is used.
  (Corrected 2026-12-22: this file called the byte unused. 22,204 of 92,429 pieces have it non-zero.)
A w x h piece draws tiles  (base & ~0xF) + ((base + col) & 0xF) + 0x10 * row  (CPS2 block layout).

COMPOSITION
  * Unflipped: piece pixel (px, py) of tile (col, row) lands at (x + 16*col + px, y + 16*row + py).
  * Flipped horizontally [MEASURED by phobos, 13/13 pieces]: screen_x = origin_x - x - width_px, with the block's
    columns and each tile's pixels mirrored -- a plain sign flip is wrong.
  * OVERLAP [MEASURED 2026-10-04]: the LATER piece is on top. Two facts compose it:
      - the hardware paints sprite entries in list order, a later entry over an earlier one: composing the OBJ list
        that way reproduces the emulator's sprite-only picture on 63,806 of 63,806 pixels over three attract frames,
        and on the 13,808 pixels where the two rules disagree, later-on-top scores 13,808 and earlier-on-top 0
        (probes/nbneo/obj-draw-order.lua + tools/obj_draw_order.py; FBNeo Cps2ObjDraw agrees);
      - the game writes a ROM list's pieces to the OBJ list in ROM order: 23 of 24 ROM lists found among the census
        snapshots' entries are contiguous and in order (1 is out of order) -- a small sample, so `on_top` stays
        explicit at every call.
    (Corrected: this was "earlier on top", an assumption, until the measurement.)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Layout:
    last_index: int      # offset of the u8 last-piece index
    tile_total: int      # offset of the u16 tile-count checksum
    arrangement: int     # offset of the u32 arrangement pointer
    pieces: int          # offset of the first piece descriptor
    piece_stride: int    # bytes per piece descriptor
    arrangement_stride: int  # bytes per arrangement entry


def layout_from_pack(pack) -> Layout:
    """the [sprite_list] section of games/<id>/game.toml; a missing key raises (never defaulted)."""
    return Layout(*(pack.get("sprite_list." + k) for k in
                    ("last_index", "tile_total", "arrangement", "pieces", "piece_stride", "arrangement_stride")))


CTRL_FLIP_X, CTRL_FLIP_Y, CTRL_LINE = 0x20, 0x40, 0x1F


@dataclass(frozen=True)
class Piece:
    tile: int   # page-less tile number (add the character's graphics page)
    w: int      # width in 16 px tiles
    h: int      # height in 16 px tiles
    x: int | None
    y: int | None
    ctrl: int = 0   # CTRL_FLIP_X | CTRL_FLIP_Y | palette line (CTRL_LINE)

    @property
    def line(self) -> int:
        """palette line, relative to the drawing object's own (see CTRL BYTE)."""
        return self.ctrl & CTRL_LINE


def decode_sprite_list(u8: Callable[[int], int], u16: Callable[[int], int], u32: Callable[[int], int],
                       addr: int, layout: Layout) -> tuple[list[Piece], bool]:
    """-> (pieces in list order, tiles_ok). Readers take ROM addresses (data view)."""
    n = u8(addr + layout.last_index) + 1
    ar = u32(addr + layout.arrangement) & 0xFFFFFF

    def s16(a):
        v = u16(a)
        return v - 0x10000 if v & 0x8000 else v
    out = []
    for i in range(n):
        d = addr + layout.pieces + i * layout.piece_stride
        size = u8(d + 2)
        x, y = (s16(ar + i * layout.arrangement_stride), s16(ar + i * layout.arrangement_stride + 2)) if ar else (None, None)
        out.append(Piece(u16(d), (size & 0xF) + 1, (size >> 4) + 1, x, y, u8(d + 3)))
    ok = sum(p.w * p.h for p in out) == u16(addr + layout.tile_total)
    return out, ok


def block_tiles(base: int, w: int, h: int) -> list[int]:
    """tile numbers of a w x h block, row-major (CPS2 block layout: the low nibble wraps within its row of 16)."""
    return [(base & ~0xF) + ((base + c) & 0xF) + 0x10 * r for r in range(h) for c in range(w)]


def compose(pieces: list[Piece], page: int, tile_pixels: Callable[[int], bytes], *, on_top: str = "later",
            flip_x: bool = False, flip_y: bool = False, with_line: bool = False) -> dict[tuple[int, int], int]:
    """{(x, y): decoded index} for every non-empty pixel, origin at (0, 0). `tile_pixels(abs_tile)` returns 256
    decoded indices (cps2/gfx.py tile_pixels). on_top='later' (measured -- see above) lets the later piece win where
    two overlap; 'earlier' keeps the earlier one. flip_x / flip_y mirror the whole sprite about the origin; each
    piece's own ctrl flips are always applied. with_line=True returns `line << 4 | index` instead of the index."""
    if on_top not in ("earlier", "later"):
        raise ValueError("on_top must be 'earlier' or 'later'")
    px: dict[tuple[int, int], int] = {}
    for p in pieces:
        if p.x is None:
            continue
        width, height = 16 * p.w, 16 * p.h
        mx, my = flip_x != bool(p.ctrl & CTRL_FLIP_X), flip_y != bool(p.ctrl & CTRL_FLIP_Y)
        x0, y0 = -p.x - width if flip_x else p.x, -p.y - height if flip_y else p.y
        high = p.line << 4 if with_line else 0
        for r in range(p.h):
            for c in range(p.w):
                data = tile_pixels(page + block_tiles(p.tile, p.w, p.h)[r * p.w + c])
                for i, v in enumerate(data):
                    if v == 0:
                        continue
                    tx, ty = 16 * c + (i % 16), 16 * r + (i // 16)
                    pos = (x0 + (width - 1 - tx if mx else tx), y0 + (height - 1 - ty if my else ty))
                    if on_top == "later" or pos not in px:
                        px[pos] = high | v
    return px


def crop(px: dict[tuple[int, int], int], empty: str = "0") -> dict:
    """-> {width, height, origin: [ox, oy] (the origin's position in the crop), rows: [hex strings]}."""
    if not px:
        return {"width": 0, "height": 0, "origin": [0, 0], "rows": []}
    xs = [p[0] for p in px]
    ys = [p[1] for p in px]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    rows = ["".join("%x" % px[(x, y)] if (x, y) in px else empty for x in range(x0, x1 + 1))
            for y in range(y0, y1 + 1)]
    return {"width": x1 - x0 + 1, "height": y1 - y0 + 1, "origin": [-x0, -y0], "rows": rows}

"""The tile atlas: many 16x16 CPS2 tiles packed into one indexed PNG.

Replaces `sprite_viewer.build_tile_blob`, which base64-encoded the packed
nibbles directly. Measured on the real 12,539-tile SFA3 set:

    base64 of packed nibbles   2,139,992 bytes
    indexed PNG as base64        763,632 bytes     2.80x smaller

The saving is entirely zlib's: sprite data is highly repetitive (large
transparent runs, repeated ramps) and base64 cannot exploit that while
DEFLATE can. See `cps2.png`'s module docstring for why a PNG rather than a
raw deflate blob, and why it must travel as a `data:` URI.

TWO THINGS MEASURED AND DEFERRED, so nobody re-derives them at full price:

  - CONTENT DEDUPLICATION IS NOT WORTH A LAYER. Of 12,539 tiles, 12,356 are
    unique -- 1.5% duplication, 143 of them blank. An identity map costs more
    code and more index than it saves bytes.
  - SPLITTING THE ATLAS PER CHARACTER SAVES NOTHING. 27 separate streams
    measured 0.8% LARGER in total (each loses the others' compression
    context), and in a single-file wiki `$tw.boot` parses the entire tiddler
    store at startup regardless -- so "load on demand" would defer only the
    `atob` and unpack, never the download or the parse.

Stdlib only.
"""
from __future__ import annotations

import base64

from cps2 import gfx, png

TILE_W = TILE_H = 16
DEFAULT_COLS = 64


def grid_dimensions(tile_count: int, cols: int = DEFAULT_COLS) -> tuple[int, int, int]:
    """(width, height, rows) in pixels for `tile_count` tiles laid out `cols`
    wide. The final row is padded with blank tiles rather than ragged, because
    a PNG must be rectangular."""
    if tile_count <= 0:
        raise ValueError("an atlas needs at least one tile")
    rows = (tile_count + cols - 1) // cols
    return cols * TILE_W, rows * TILE_H, rows


def tile_position(slot: int, cols: int = DEFAULT_COLS) -> tuple[int, int]:
    """Top-left pixel of atlas slot `slot`. The JS side computes this too;
    keeping it here as one named function is what makes the two comparable."""
    return (slot % cols) * TILE_W, (slot // cols) * TILE_H


def build_atlas(pixel_nibbles: bytes, abs_tiles, cols: int = DEFAULT_COLS):
    """`(png_bytes, index)` for the given absolute tile numbers.

    `index` is `{"cols": .., "tiles": [abs_tile, ...], "width": .., "height": ..}`
    where a tile's atlas SLOT is its position in `tiles` -- the same
    sorted-order contract `build_tile_blob` had, so a consumer that already
    built a `Map(tiles -> slot)` needs no change beyond where the pixels come
    from.

    The tile list is sorted, not insertion-ordered: two runs over the same
    ROM must produce byte-identical output or the wiki's git history fills
    with reorderings that mean nothing."""
    tiles = sorted(abs_tiles)
    width, height, rows = grid_dimensions(len(tiles), cols)
    indices = bytearray(width * height)          # 0 = transparent, and blank padding
    for slot, abs_tile in enumerate(tiles):
        block = gfx.tile_pixels(pixel_nibbles, abs_tile)
        x0, y0 = tile_position(slot, cols)
        for y in range(TILE_H):
            row = (y0 + y) * width + x0
            indices[row:row + TILE_W] = block[y * TILE_W:(y + 1) * TILE_W]
    blob = png.encode_png_indexed4(width, height, bytes(indices))
    return blob, {"cols": cols, "width": width, "height": height, "tiles": tiles}


def data_uri(png_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def unpack_tile(indices: bytes, index: dict, slot: int) -> bytes:
    """The 256 palette-index bytes of atlas slot `slot`, row-major.

    The Python mirror of what the wiki's JS does after canvas readback. It
    exists so a test can assert the atlas round-trips to the SAME bytes
    `gfx.tile_pixels` produced, without a browser."""
    cols, width = index["cols"], index["width"]
    x0, y0 = tile_position(slot, cols)
    out = bytearray(TILE_W * TILE_H)
    for y in range(TILE_H):
        row = (y0 + y) * width + x0
        out[y * TILE_W:(y + 1) * TILE_W] = indices[row:row + TILE_W]
    return bytes(out)

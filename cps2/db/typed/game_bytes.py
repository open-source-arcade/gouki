"""The game itself, as bytes: the program ROM in both views, and every 16x16 graphics tile's decoded pixels.

  rom        one row per (game, view): the whole 4 MB program image as a BLOB. Two views, because below the
             encryption bound the CODE view (what the CPU executes, PC-relative reads) and the DATA view (what
             address-register reads see) are different bytes and neither errors on the wrong pick (CLAUDE.md rule
             2). Read an address with SQL `substr(bytes, addr + 1, n)` or cps2/db/query.py's rom_u8/u16/u32.
  gfx_tile   one row per 16x16 GFX tile: 256 decoded pixel indices, row-major (cps2/gfx.py tile_pixels: 0 =
             transparent, colour = ROM palette word (16 - v) % 16), and how many of them are opaque.

Built from the local ROM set through the game pack (cps2/image.py load; cps2/gfx.py pixel_nibbles_for). The ROM is
never tracked, so source_path names the pack that says how the image is assembled. On a machine without the ROMs
these tables are simply empty for that game -- absence, recorded in the build notes, never zeros.
"""
import hashlib

from cps2 import gfx
from cps2 import image as cps2_image

from . import builder

SCHEMA = """
CREATE TABLE rom (
    game TEXT NOT NULL, view TEXT NOT NULL,     -- 'code' | 'data'
    size INTEGER NOT NULL, sha256 TEXT NOT NULL,
    bytes BLOB NOT NULL,                        -- address a is byte a (substr(bytes, a + 1, n))
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, view));
CREATE TABLE gfx_tile (
    game TEXT NOT NULL, tile INTEGER NOT NULL,  -- absolute 16x16 tile number (page included)
    pixels BLOB NOT NULL,                       -- 256 decoded indices, row-major, 0 = transparent
    opaque INTEGER NOT NULL,                    -- how many of the 256 are not 0
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, tile)) WITHOUT ROWID;
"""
TABLES = ("rom", "gfx_tile")
VIEWS = ("code", "data")
TILE_PIXELS = 256


@builder("game-bytes", SCHEMA, TABLES, order=5)
def build(conn, pack, ctx):
    g, src = pack.id, "games/%s/game.toml" % pack.id
    try:
        images = {v: cps2_image.load(pack, v) for v in VIEWS}
    except Exception as e:                          # no ROM set / no assembler on this machine
        ctx.notes.append("%s: rom left empty (%s: %s)" % (g, type(e).__name__, e))
        images = {}
    for v, b in images.items():
        conn.execute("INSERT INTO rom VALUES (?,?,?,?,?,?,?)",
                     (g, v, len(b), hashlib.sha256(b).hexdigest(), b, "ROM", src))
    try:
        nib = gfx.pixel_nibbles_for(pack)
    except Exception as e:                          # no [gfx] in the pack, or no GFX zip here
        ctx.notes.append("%s: gfx_tile left empty (%s: %s)" % (g, type(e).__name__, e))
        return
    conn.executemany("INSERT INTO gfx_tile VALUES (?,?,?,?,?,?)",
                     ((g, t, nib[t * TILE_PIXELS:(t + 1) * TILE_PIXELS],
                       TILE_PIXELS - nib.count(0, t * TILE_PIXELS, (t + 1) * TILE_PIXELS), "ROM", src)
                      for t in range(len(nib) // TILE_PIXELS)))

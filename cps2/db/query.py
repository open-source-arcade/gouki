"""Open the fact database for asking questions about the game: SQLite plus the few functions raw SQL lacks.

    from cps2.db import query
    conn = query.connect()                      # .cache/gouki.sqlite
    conn.execute("SELECT printf('%06X', rom_u32('vsav', 'data', 0x134B0A + 6))").fetchone()

Functions (all big-endian, as the 68000 and CPS2 store them; offsets and addresses 0-based):
  u8(blob, off)  u16(blob, off)  s16(blob, off)  u32(blob, off)     -- read a number out of any BLOB
  rom_u8(game, view, addr)  rom_u16(...)  rom_s16(...)  rom_u32(...)  -- read the program ROM; view 'code' | 'data'
                                                                        (CLAUDE.md rule 2: the view is required)
  px(pixels, x, y)                                                  -- one pixel of a gfx_tile row (0 = transparent)
A plain sqlite3 client works too: `substr(bytes, addr + 1, n)` reads the same bytes, the functions only decode them.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .core import DEFAULT_PATH, repo_root

TILE_PX = 16


def _num(b, off, n, signed=False):
    if b is None or off is None or off < 0 or off + n > len(b):
        return None
    return int.from_bytes(b[off:off + n], "big", signed=signed)


def connect(path: Path | None = None, readonly: bool = False, check_same_thread: bool = True) -> sqlite3.Connection:
    """open the database with the readers below. readonly=True opens it with SQLite's URI `mode=ro` and sets
    `PRAGMA query_only`, so no statement on this connection can change the file (tools/db_serve.py uses it)."""
    path = Path(path or repo_root() / DEFAULT_PATH)
    if readonly:
        if not path.exists():           # mode=ro never creates a file; say which one is missing
            raise FileNotFoundError(path)
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=check_same_thread)
        conn.execute("PRAGMA query_only = ON")
    else:
        conn = sqlite3.connect(str(path), check_same_thread=check_same_thread)
    conn.create_function("u8", 2, lambda b, o: _num(b, o, 1), deterministic=True)
    conn.create_function("u16", 2, lambda b, o: _num(b, o, 2), deterministic=True)
    conn.create_function("s16", 2, lambda b, o: _num(b, o, 2, True), deterministic=True)
    conn.create_function("u32", 2, lambda b, o: _num(b, o, 4), deterministic=True)
    roms: dict = {}

    def rom(game, view):
        if (game, view) not in roms:
            if view not in ("code", "data"):
                raise ValueError("view must be 'code' or 'data' (CLAUDE.md rule 2)")
            r = conn.execute("SELECT bytes FROM rom WHERE game = ? AND view = ?", (game, view)).fetchone()
            roms[(game, view)] = r[0] if r else None
        return roms[(game, view)]
    conn.create_function("rom_u8", 3, lambda g, v, a: _num(rom(g, v), a, 1))
    conn.create_function("rom_u16", 3, lambda g, v, a: _num(rom(g, v), a, 2))
    conn.create_function("rom_s16", 3, lambda g, v, a: _num(rom(g, v), a, 2, True))
    conn.create_function("rom_u32", 3, lambda g, v, a: _num(rom(g, v), a, 4))
    conn.create_function("px", 3, lambda b, x, y: b[y * TILE_PX + x] if b and 0 <= x < TILE_PX and 0 <= y < TILE_PX
                         else None, deterministic=True)
    return conn

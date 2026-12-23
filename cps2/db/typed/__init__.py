"""Layer-2 builders: typed tables per DOMAIN, each a pure f(conn, pack, ctx) registered with @builder.

A builder reads LAYER 1 (ctx.doc / ctx.docs -- the parsed files in the database, not the disk) and writes rows for
ONE game. Game specifics come only through the game pack (cps2.gamepack.load_pack): its id names the
games/<id>/ directory the builder's source files live in, and its keys say the rest. A game without a builder's
source files simply gets no rows from it -- absence, never zeros.

EVERY LAYER-2 TABLE carries `game`, `evidence` (the wiki's vocabulary: ROM MEASURED OBSERVED VERIFIED ANNOTATION
SOURCE WIKI OPEN) and `source_path` (a tracked file). The round trip checks all three on every row of every table a
builder declares, so a new builder cannot skip provenance.

KEYS. Integers for data (ROM address, tile, palette id, char_id); interaction ids are strings; a palette CONTENT is
keyed by its ram words, never by a census run's local number.
"""
from __future__ import annotations

import importlib
import json
import pkgutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from cps2.gamepack import load_pack

_REGISTRY: dict[str, "Builder"] = {}


@dataclass
class Builder:
    name: str
    schema: str              # CREATE TABLE statements (created once, before any game is built)
    tables: tuple[str, ...]
    fn: Callable
    order: int


def builder(name: str, schema: str, tables: tuple[str, ...], order: int = 50):
    def deco(fn):
        if name in _REGISTRY:
            raise ValueError("builder %r registered twice" % name)
        _REGISTRY[name] = Builder(name, schema, tuple(tables), fn, order)
        return fn
    return deco


def ordered() -> list[Builder]:
    for mod in pkgutil.iter_modules(__path__):
        importlib.import_module(__name__ + "." + mod.name)
    return sorted(_REGISTRY.values(), key=lambda b: (b.order, b.name))


def all_games(root: Path) -> list[str]:
    return sorted(p.parent.name for p in (root / "games").glob("*/game.toml"))


def layer2_tables() -> list[str]:
    return [t for b in ordered() for t in b.tables]


def build_all(ctx, games: list[str]) -> list[str]:
    conn = ctx.conn
    builders = ordered()
    conn.execute("CREATE TABLE layer2_table (name TEXT PRIMARY KEY, builder TEXT NOT NULL)")
    for b in builders:
        conn.executescript(b.schema)
        conn.executemany("INSERT INTO layer2_table VALUES (?,?)", [(t, b.name) for t in b.tables])
    for g in games:
        pack = load_pack(g, ctx.root)
        for b in builders:
            b.fn(conn, pack, ctx)
    return list(games)


# ---- small helpers shared by the builders ---------------------------------------------------------------

def hexint(v):
    """'0x134B0A' / '134B0A' / 0x134B0A -> int; None stays None (absent)."""
    if v is None:
        return None
    if isinstance(v, int):
        return v
    s = str(v).strip()
    return int(s, 16)


def evidence_from(word: str | None, default: str) -> str:
    """a source's own evidence word ('measured', 'rom+measured', 'wiki', ...) -> the wiki vocabulary."""
    if not word:
        return default
    first = str(word).split("+")[0].strip().lower()
    return {"measured": "MEASURED", "rom": "ROM", "observed": "OBSERVED", "verified": "VERIFIED", "wiki": "WIKI",
            "derived": "WIKI", "source": "SOURCE", "annotation": "ANNOTATION", "open": "OPEN"}.get(first, default)


def _cell(v):
    """a dict or list value is stored as JSON text (query it with json_extract); scalars as themselves."""
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v


def insert(conn, table: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    cols = list(rows[0])
    conn.executemany("INSERT INTO %s (%s) VALUES (%s)" % (table, ",".join(cols), ",".join("?" * len(cols))),
                     [tuple(_cell(r[c]) for c in cols) for r in rows])
    return len(rows)

#!/usr/bin/env python3
"""An MCP server over gouki's fact database, so a Claude session can ask it directly -- read-only.

    python3 tools/db_mcp.py                       # serve over stdio (what .mcp.json at the repo root runs)
    python3 tools/db_mcp.py --db PATH             # another database file (the tests use a tiny one)
    GOUKI_DB=PATH python3 tools/db_mcp.py         # the same, from the environment

WHAT IT IS. The Model Context Protocol's stdio transport, written here with the stdlib (this directory is
stdlib-only): JSON-RPC 2.0, one message per line on stdin, one reply per line on stdout, logging on stderr only.
Methods: initialize, notifications/initialized, ping, tools/list, tools/call. Each tool's result is one text block
holding JSON, and every result names the tables (or files) it came from in `sources`, so an answer stays
traceable to the build -- and through each row's `source_path` to the tracked file.

READ-ONLY (cps2/db/readonly.py): an authorizer denies anything but reads, the file is opened mode=ro so it cannot
change even if that were wrong, PRAGMA query_only is on, and `query` refuses up front anything but one SELECT/WITH
(which lock stops what is measured in readonly.py's docstring). Rows are capped
(default 200, at most 5000), a query stops at a time limit, a BLOB comes back as its length and a hex preview.

WHICH DATABASE. --db, else $GOUKI_DB, else .cache/gouki.sqlite beside this script's checkout, else (in a git
worktree, which has no .cache) the main checkout's. The connection is reopened when the file changes: the
post-commit hook replaces it by rename, and an open connection would keep reading the old one.
`provenance` says which file, when it was built and at which commit.
Wiki: "Gouki Fact Database" (section "Asking it from a Claude session: the MCP server").
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.db import readonly  # noqa: E402
from cps2.db.core import EVIDENCE  # noqa: E402

SERVER = {"name": "gouki-db", "version": "1"}
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")   # newest first; the first is our answer
FACT_DB_TIDDLER = "wiki/tiddlers/master/gouki-fact-database.tid"
LAYER0 = {"build_info": "the build's own record: games built, tracked-file count, the git HEAD it was built at, "
                        "seconds per layer",
          "layer2_table": "which builder (cps2/db/typed/) owns each layer-2 table",
          "file": "layer 0: one row per `git ls-files` path with its exact bytes (BLOB), sha256, git blob id, kind, "
                  "and the importer that claimed it"}
SKIP_TEXT_KINDS = ("png", "html", "submodule")    # not searched by address(): images, built pages, gitlinks
RULE2 = ("rule 2 (CLAUDE.md): `view` is required on every ROM read. Below the encryption bound (0x100000 on the "
         "CPS2 games here) the CODE view and the DATA view are different bytes and neither errors on the wrong "
         "pick. The ADDRESSING MODE decides: an opcode fetch or a PC-relative read sees 'code'; an address-register "
         "/ absolute read sees 'data'. Above the bound the two views are the same bytes. Say which one the game "
         "uses and pass it as view='code' or view='data'.")


def log(*a):
    print("db_mcp:", *a, file=sys.stderr, flush=True)


def parse_addr(v) -> int:
    if isinstance(v, bool):
        raise ValueError("address must be an integer or a hex string")
    if isinstance(v, int):
        return v
    s = str(v).strip().replace("_", "")
    if s.startswith("$"):
        return int(s[1:], 16)
    if s.lower().startswith("0x"):
        return int(s, 16)
    if re.fullmatch(r"[0-9]+", s) and len(s) < 6:
        return int(s)
    return int(s, 16)                      # bare hex, as the repo writes addresses (027ACC)


class ToolError(Exception):
    """reported as a tool result with isError: the call was understood but cannot be answered."""


# ---- the database, reopened when the file is replaced ----------------------------------------------------------

class DB:
    def __init__(self, explicit=None):
        self.path, self.how = readonly.resolve_path(explicit)
        self.conn = None
        self.stamp = None
        self.cache: dict = {}

    def get(self) -> sqlite3.Connection:
        try:
            st = self.path.stat()
        except FileNotFoundError:
            raise ToolError("no fact database at %s (%s) -- build it: python3 tools/db_build.py --write"
                            % (self.path, self.how))
        stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
        if self.conn is None or stamp != self.stamp:
            if self.conn is not None:
                log("database file changed; reopening")
                self.conn.close()
            self.conn = readonly.connect(self.path)
            self.stamp = stamp
            self.cache = {}
        return self.conn

    def select(self, sql, params=(), limit=readonly.MAX_LIMIT, max_cell=readonly.MAX_CELL, timeout_s=10.0):
        return readonly.run_select(self.get(), sql, params, limit=limit, max_cell=max_cell, timeout_s=timeout_s)

    def rows(self, sql, params=(), limit=readonly.MAX_LIMIT, max_cell=readonly.MAX_CELL):
        r = self.select(sql, params, limit, max_cell)
        return [dict(zip(r["columns"], row)) for row in r["rows"]]

    def has(self, name: str) -> bool:
        return name in self.cached("names", lambda: {r["name"] for r in self.rows(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")})

    def cached(self, key, fn):
        self.get()
        if key not in self.cache:
            self.cache[key] = fn()
        return self.cache[key]


# ---- table purposes: from the fact-database tiddler as built into the database --------------------------------

def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def purposes(db: DB) -> dict[str, str]:
    """table/view -> one line, read from the "Gouki Fact Database" tiddler's tables IN THE DATABASE (so it matches the
    build), then the `--` comments above a CREATE VIEW, then the layer-0 text here; the builder name otherwise."""
    def make():
        names = {r["name"] for r in db.rows("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
        views = {r["name"] for r in db.rows("SELECT name FROM sqlite_master WHERE type = 'view'")}
        out: dict[str, str] = {}
        body = db.rows("SELECT body FROM tiddler WHERE path = ?", (FACT_DB_TIDDLER,),
                       max_cell=0) if db.has("tiddler") else []
        prefix = ""
        for line in (body[0]["body"] if body else "").splitlines():
            if not line.startswith("|"):
                prefix = ""
                continue
            cells = _cells(line)
            if cells and cells[0].startswith("!"):
                prefix = "one row per " if any("one row per" in c for c in cells) else ""
                continue
            if len(cells) < 2:
                continue
            first = re.findall(r"`(\w+)`", cells[0])
            if first:
                for n in first:
                    if n in names:
                        out.setdefault(n, prefix + cells[1])
            elif len(cells) >= 3:
                for n in re.findall(r"`(\w+)`", cells[1]):
                    if n in names:
                        out.setdefault(n, "domain %s; from %s" % (cells[0], cells[2]))
        try:
            from tools import db_schema
            for v, text in db_schema.view_comments(None).items():
                if v in names:
                    out.setdefault(v, text)
        except Exception as e:              # the source tree may be ahead of or behind the build; purposes are help
            log("view comments unavailable:", e)
        for t, text in LAYER0.items():
            out.setdefault(t, text)
        try:                                 # the builder module's own first docstring line, from the source tree
            from cps2.db.typed import ordered
            bdoc = {b.name: (sys.modules[b.fn.__module__].__doc__ or "").strip().split("\n")[0] for b in ordered()}
        except Exception as e:
            log("builder docstrings unavailable:", e)
            bdoc = {}
        if db.has("layer2_table"):
            for r in db.rows("SELECT name, builder FROM layer2_table"):
                out.setdefault(r["name"], "builder %s: %s" % (r["builder"], bdoc.get(r["builder"], "")))
        for n in names - set(out):
            out[n] = "a view -- describe() shows its SQL" if n in views else "(no description found)"
        return {k: (v if len(v) <= 160 else v[:157] + "...") for k, v in out.items()}
    return db.cached("purposes", make)


def column_comments(sql: str, names: list[str]) -> dict[str, str]:
    from tools import db_schema
    return db_schema.column_comments(sql or "", names)


# ---- the tools --------------------------------------------------------------------------------------------------

def t_query(db: DB, a: dict) -> dict:
    sql = a.get("sql")
    try:
        r = db.select(sql, limit=a.get("limit", readonly.DEFAULT_LIMIT),
                      max_cell=a.get("max_cell", readonly.MAX_CELL),
                      timeout_s=min(float(a.get("timeout_s", readonly.DEFAULT_TIMEOUT_S)), 30.0))
    except readonly.ReadOnlyError as e:
        raise ToolError(str(e) + " -- this server is read-only; the tracked files are the source of truth "
                        "(change a file, then python3 tools/db_build.py --write)")
    except TimeoutError as e:
        raise ToolError(str(e) + "; narrow the query or pass a larger timeout_s (at most 30)")
    except sqlite3.Error as e:
        hint = ""
        if "user-defined function raised exception" in str(e):
            hint = (" -- a reader refused its arguments: rom_u8/u16/s16/u32(game, view, address) need view 'code' "
                    "or 'data' (" + RULE2 + ")")
        raise ToolError("SQLite: %s%s" % (e, hint))
    r["sources"] = r.pop("tables_read")
    return r


def t_tables(db: DB, a: dict) -> dict:
    t0 = time.monotonic()

    def make():
        owner = {r["name"]: r["builder"] for r in db.rows("SELECT name, builder FROM layer2_table")
                 } if db.has("layer2_table") else {}
        out = []
        pur = purposes(db)
        for r in db.rows("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') "
                         "AND name NOT LIKE 'sqlite_%' ORDER BY type, name"):
            n = r["name"]
            layer = ("view" if r["type"] == "view" else "2" if n in owner
                     else "0" if n in ("file", "file_importer", "build_info") else "1")
            cnt = db.rows("SELECT count(*) AS n FROM \"%s\"" % n)[0]["n"]
            out.append({"name": n, "kind": r["type"], "layer": layer, "builder": owner.get(n), "rows": cnt,
                        "purpose": pur.get(n)})
        return out
    tables = db.cached("tables", make)
    return {"tables": tables, "count": len(tables),
            "note": "row counts are computed once per database file and cached; layer 0 = raw files, 1 = generic "
                    "parses, 2 = typed per-game tables (every row has game, evidence, source_path); "
                    "describe(table) for columns",
            "sources": ["sqlite_master", "layer2_table", "tiddler (%s)" % FACT_DB_TIDDLER],
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 1)}


def t_describe(db: DB, a: dict) -> dict:
    t0 = time.monotonic()
    name = a.get("table")
    m = db.rows("SELECT type, name, sql FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?", (name,),
                max_cell=0)
    if not m:
        raise ToolError("no table or view named %r -- tables() lists them" % name)
    m = m[0]
    info = db.rows("SELECT cid, name, type, \"notnull\", pk FROM pragma_table_info(?)", (name,))
    com = column_comments(m["sql"], [c["name"] for c in info])
    cols = [{"name": c["name"], "type": c["type"], "not_null": bool(c["notnull"]), "pk": c["pk"] or None,
             "comment": com.get(c["name"])} for c in info]
    sample = db.select("SELECT * FROM \"%s\" LIMIT 3" % name, max_cell=200)
    out = {"name": name, "kind": m["type"], "purpose": purposes(db).get(name), "columns": cols,
           "rows": db.rows("SELECT count(*) AS n FROM \"%s\"" % name)[0]["n"],
           "sample": {"columns": sample["columns"], "rows": sample["rows"]},
           "sources": ["sqlite_master", name]}
    if m["type"] == "view":
        out["sql"] = m["sql"]
    out["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 1)
    return out


def _bound(db: DB, game: str):
    r = db.rows("SELECT json_extract(json, '$.encryption.upper') AS u FROM doc WHERE path = ?",
                ("games/%s/game.toml" % game,))
    return r[0]["u"] if r and r[0]["u"] is not None else None


def t_rom_read(db: DB, a: dict) -> dict:
    t0 = time.monotonic()
    view = a.get("view")
    if view not in ("code", "data"):
        raise ToolError("refused: view is %s. %s" % ("missing" if view is None else "%r, not 'code' or 'data'" % view,
                                                     RULE2))
    game = a.get("game")
    if not game:
        raise ToolError("game is required (e.g. 'vsav' -- vsavj's program; games are the rom table's game column)")
    try:
        addr = parse_addr(a.get("address"))
    except (TypeError, ValueError):
        raise ToolError("address must be an integer or a hex string like '0x028BE0', got %r" % a.get("address"))
    length = int(a.get("length", 16))
    if not 1 <= length <= 256:
        raise ToolError("length must be 1..256")
    r = db.rows("SELECT size, sha256, source_path, evidence, hex(substr(bytes, ? + 1, ?)) AS h FROM rom "
                "WHERE game = ? AND view = ?", (addr, length, game, view))
    if not r:
        games = sorted({x["game"] for x in db.rows("SELECT game FROM rom")})
        raise ToolError("no %r ROM in this database (games with a ROM: %s; a game without its local ROM set has no "
                        "rom row -- absent, not zero)" % (game, ", ".join(games) or "none"))
    r = r[0]
    if addr < 0 or addr >= r["size"]:
        raise ToolError("address 0x%06X is outside the %d-byte program ROM" % (addr, r["size"]))
    b = bytes.fromhex(r["h"])
    other = db.rows("SELECT hex(substr(bytes, ? + 1, ?)) AS h FROM rom WHERE game = ? AND view = ?",
                    (addr, length, game, "data" if view == "code" else "code"))
    bound = _bound(db, game)
    out = {"game": game, "view": view, "address": "0x%06X" % addr, "length": len(b),
           "hex": " ".join(b[i:i + 2].hex().upper() for i in range(0, len(b), 2)),
           "u16": ["%04X" % int.from_bytes(b[i:i + 2], "big") for i in range(0, len(b) - 1, 2)],
           "u32": ["%08X" % int.from_bytes(b[i:i + 4], "big") for i in range(0, len(b) - 3, 4)],
           "encryption_upper": None if bound is None else "0x%06X" % bound,
           "other_view_differs": (bytes.fromhex(other[0]["h"]) != b) if other else None,
           "rom": {"sha256": r["sha256"], "source_path": r["source_path"], "evidence": r["evidence"]},
           "sources": ["rom", "doc (games/%s/game.toml [encryption])" % game]}
    if bound is not None and addr < bound:
        out["note"] = ("below the encryption bound: the other view holds different bytes here; the addressing mode "
                       "decides which one the game reads (rule 2)")
    out["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 1)
    return out


ADDR_COL = re.compile(r"^(addr|handler|site|at|pc|list|record|sprite_list|call_at|call_target|stacked_pc)$|_addr(ess)?$")
TOKEN = re.compile(r"(?i)(?<![0-9a-z_])(0x|\$)?([0-9a-f]{1,8})(?![0-9a-z_])")


def address_columns(db: DB) -> list[tuple[str, str, bool]]:
    """(table, column, has_game) for every INTEGER column of a layer-2 table whose name says it holds a 68000
    address; and (table, 'start_addr..end_addr', ...) for range tables."""
    def make():
        out = []
        if not db.has("layer2_table"):
            return out
        for (t,) in [(r["name"],) for r in db.rows("SELECT name FROM layer2_table ORDER BY name")]:
            info = db.rows("SELECT name, type FROM pragma_table_info(?)", (t,))
            cols = {c["name"]: c["type"] for c in info}
            g = "game" in cols
            if "start_addr" in cols and "end_addr" in cols:
                out.append((t, "start_addr..end_addr", g))
            for c, ty in cols.items():
                if ty == "INTEGER" and ADDR_COL.search(c) and c not in ("start_addr", "end_addr"):
                    out.append((t, c, g))
        return out
    return db.cached("address_columns", make)


def hexed(row: dict) -> dict:
    """address-like integer columns shown as 0x%06X, so a row reads the way the repo writes addresses."""
    return {k: ("0x%06X" % v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 and ADDR_COL.search(k)
                else v) for k, v in row.items()}


def mentions(text: str, addr: int) -> bool:
    for m in TOKEN.finditer(text):
        digits = m.group(2)
        if int(digits, 16) == addr and (m.group(1) or len(digits) >= 6):
            return True
    return False


def t_address(db: DB, a: dict) -> dict:
    t0 = time.monotonic()
    try:
        addr = parse_addr(a.get("address"))
    except (TypeError, ValueError):
        raise ToolError("address must be an integer or a hex string like '0x027ACC', got %r" % a.get("address"))
    game = a.get("game")
    per = max(1, min(int(a.get("limit", 10)), 100))
    hx = "%06X" % addr
    gsql, gpar = (" AND game = ?", (game,)) if game else ("", ())
    out: dict = {"address": "0x" + hx, "game": game}
    sources = set()

    # typed tables, every address-like column
    typed = []
    for t, col, has_game in address_columns(db):
        g = gsql if has_game else ""
        p = gpar if has_game else ()
        if col == "start_addr..end_addr":
            where, par = "start_addr <= ? AND ? <= end_addr", (addr, addr)
        else:
            where, par = "\"%s\" = ?" % col, (addr,)
        r = db.select("SELECT * FROM \"%s\" WHERE %s%s" % (t, where, g), par + p, limit=per, max_cell=300)
        if r["rows"]:
            sources.add(t)
            typed.append({"table": t, "column": col, "rows": [hexed(dict(zip(r["columns"], x))) for x in r["rows"]],
                          "truncated": r["truncated"]})
    out["typed"] = typed
    below = db.rows("SELECT game, addr, label, comment, source_path FROM label WHERE addr <= ?%s "
                    "ORDER BY addr DESC LIMIT 1" % gsql, (addr,) + gpar, max_cell=300) if db.has("label") else []
    if below and below[0]["addr"] != addr:
        b = below[0]
        b["distance"] = addr - b["addr"]
        b["addr"] = "0x%06X" % b["addr"]
        out["nearest_label_below"] = b
        sources.add("label")

    # the per-ROM-set map (games/vsav/set-map.json, in layer 1)
    sm = []
    for r in db.rows("SELECT d.path, e.value AS entry FROM doc d, json_each(d.json, '$.entries') e "
                     "WHERE d.path LIKE 'games/%/set-map.json'", max_cell=0) if db.has("doc") else []:
        e = json.loads(r["entry"])
        hit = []
        for k, v in e.items():
            vals = [v] if isinstance(v, str) else [v.get("addr")] if isinstance(v, dict) else []
            for x in vals:
                try:
                    if x is not None and parse_addr(x) == addr:
                        hit.append(k)
                except ValueError:
                    pass
        if hit:
            sm.append({"path": r["path"], "name": e.get("name"), "kind": e.get("kind"), "matched_sets": hit,
                       "entry": e})
    out["set_map"] = sm[:per]
    if sm:
        sources.add("doc (set-map.json)")

    # Python literal tables that name it
    ct = [{"file": r["file"], "name": r["name"], "line": r["line"]} for r in
          db.rows("SELECT file, name, line, source FROM code_table WHERE instr(upper(source), ?) > 0",
                  (hx.lstrip("0") or "0",), max_cell=0) if mentions(r["source"], addr)] if db.has("code_table") else []
    out["code_tables"] = ct[:per]
    if ct:
        sources.add("code_table")

    # every tracked text file (layer 0), line by line; tiddler lines carry their title and claim level
    needle = hx.lstrip("0") or "0"
    # raw bytes (a tracked file need not be valid UTF-8), so not through rows()/cell(), which preview BLOBs
    files = [{"path": p, "kind": k, "text": bytes(b).decode("utf-8", "replace")} for p, k, b in db.get().execute(
        "SELECT path, kind, bytes FROM file WHERE bytes IS NOT NULL AND kind NOT IN (%s) "
        "AND instr(upper(CAST(bytes AS TEXT)), ?) > 0" % ",".join("?" * len(SKIP_TEXT_KINDS)),
        SKIP_TEXT_KINDS + (needle,))] if db.has("file") else []
    titles = {}
    claims = {}
    hits = []
    for f in files:
        text = f["text"] or ""
        lines = [(i + 1, ln) for i, ln in enumerate(text.splitlines()) if needle in ln.upper() and mentions(ln, addr)]
        if not lines:
            continue
        if f["kind"] == "tid" and f["path"] not in titles:
            tr = db.rows("SELECT title FROM tiddler WHERE path = ?", (f["path"],)) if db.has("tiddler") else []
            titles[f["path"]] = tr[0]["title"] if tr else None
            claims[f["path"]] = {r["line"]: r["level"] for r in
                                 db.rows("SELECT line, level FROM claim WHERE path = ?", (f["path"],))
                                 } if db.has("claim") else {}
        h = {"path": f["path"], "lines": len(lines),
             "first": [{"line": n, "text": ln.strip()[:240],
                        **({"claim": claims[f["path"]][n]} if n in claims.get(f["path"], {}) else {})}
                       for n, ln in lines[:3]]}
        if f["kind"] == "tid":
            h["tiddler"] = titles[f["path"]]
        hits.append(h)
    hits.sort(key=lambda h: (not h["path"].startswith("wiki/"), -h["lines"], h["path"]))
    out["files"] = hits[:max(per, 25)]
    out["files_total"] = len(hits)
    if hits:
        sources.update(["file (layer 0, text files except %s)" % "/".join(SKIP_TEXT_KINDS), "tiddler", "claim"])

    # the bytes there, in both views, so the reader sees rule 2 at work
    rb = []
    for r in db.rows("SELECT game, view, hex(substr(bytes, ? + 1, 8)) AS h FROM rom WHERE size > ?%s "
                     "ORDER BY game, view" % gsql, (addr, addr) + gpar) if db.has("rom") else []:
        rb.append({"game": r["game"], "view": r["view"], "bytes": r["h"]})
    out["rom_bytes"] = rb[:16] if game else [x for x in rb if x["game"] == "vsav"]
    if rb:
        sources.add("rom")
    out["note"] = ("typed = exact matches in every integer column named like an address (addr, handler, *_addr, "
                   "site, pc, list, ...) and start_addr..end_addr ranges; ported rows use the mirror (+0xA00000) "
                   "and donor_addr is in the DONOR's space. files = tracked text files mentioning it as 0x%s, $%s or "
                   "a 6+-digit hex word. rom_bytes: 8 bytes per view%s." % (
                       hx.lstrip("0") or "0", hx.lstrip("0") or "0", "" if game else ", vsav only (pass game)"))
    out["sources"] = sorted(sources)
    out["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 1)
    return out


def t_claims(db: DB, a: dict) -> dict:
    t0 = time.monotonic()
    where, par = [], []
    if a.get("text"):
        where.append("instr(lower(text), lower(?)) > 0")
        par.append(a["text"])
    if a.get("level"):
        where.append("level = ?")
        lv = str(a["level"])
        par.append(lv.upper() if lv.upper() in EVIDENCE else lv)
    if a.get("tiddler"):
        where.append("instr(lower(tiddler), lower(?)) > 0")
        par.append(a["tiddler"])
    sql = ("SELECT tiddler, path, line, kind, level, date, label, text, malformed FROM claim%s ORDER BY path, line"
           % (" WHERE " + " AND ".join(where) if where else ""))
    lim = max(1, min(int(a.get("limit", 50)), 500))
    r = db.select(sql, tuple(par), limit=lim, max_cell=600)
    total = db.rows("SELECT count(*) AS n FROM claim%s" % (" WHERE " + " AND ".join(where) if where else ""),
                    tuple(par))[0]["n"]
    levels = db.rows("SELECT level, count(*) AS n FROM claim%s GROUP BY level ORDER BY n DESC"
                     % (" WHERE " + " AND ".join(where) if where else ""), tuple(par))
    return {"claims": [dict(zip(r["columns"], x)) for x in r["rows"]], "returned": r["row_count"], "total": total,
            "by_level": {x["level"]: x["n"] for x in levels}, "truncated": r["truncated"],
            "note": "kind ev/evd = an <<ev>>/<<evd>> badge, callout = <<callout>> (level is its kind: correction, "
                    "note...), bracket = a bare [LEVEL] tag; text is the whole source line; line is 1-based in the "
                    ".tid file",
            "sources": ["claim"], "elapsed_ms": round((time.monotonic() - t0) * 1000, 1)}


def t_to_measure(db: DB, a: dict) -> dict:
    t0 = time.monotonic()
    g = a.get("game")
    r = db.rows("SELECT game, priority, domain, item, how, fills, evidence, source_path FROM to_measure%s "
                "ORDER BY game, priority" % (" WHERE game = ?" if g else ""), (g,) if g else (), max_cell=0)
    return {"to_measure": r, "count": len(r),
            "note": "the open gaps: each row names the probe or tool that would fill it (how) and the table.column it "
                    "would fill; until then those cells are absent, never zero",
            "sources": ["to_measure"], "elapsed_ms": round((time.monotonic() - t0) * 1000, 1)}


def git(*args) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def t_provenance(db: DB, a: dict) -> dict:
    t0 = time.monotonic()
    db.get()
    st = db.path.stat()
    info = {r["key"]: r["value"] for r in db.rows("SELECT key, value FROM build_info", max_cell=0)}
    built = info.get("head")
    head = git("rev-parse", "HEAD")
    out = {"db_path": str(db.path), "found_via": db.how, "size_bytes": st.st_size,
           "mtime": datetime.datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
           "built_at_commit": built,
           "built_at_commit_subject": git("log", "-1", "--format=%s", built) if built else None,
           "build_info": info,
           "checkout_head": head,
           "built_at_head": (built == head) if built and head else None,
           "commits_since_build": int(git("rev-list", "--count", "%s..HEAD" % built) or 0) if built and head and
           git("cat-file", "-e", built + "^{commit}") is not None else None,
           "rebuild_running": (db.path.parent / "db_build.lock").exists(),
           "note": "built_at_commit is build_info.head, recorded by tools/db_build.py at build time (HEAD then; a "
                   "build from a dirty tree also includes its uncommitted tracked files). checkout_head is this "
                   "server's checkout now. The post-commit hook (tools/githooks/rebuild-db) rebuilds in the "
                   "background; this server reopens the file when it is replaced.",
           "sources": ["build_info", "the database file's stat", "git"]}
    out["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 1)
    return out


_GAME = {"type": "string", "description": "a game id as the database keys it: 'vsav' (vsavj, the Japanese set gouki "
                                          "studies), 'vsav2', 'sfa3', 'mvsc', 'vsavae', 'vsavae15', 'vsaveuro'"}
_ADDR = {"type": ["integer", "string"], "description": "a 68000 program-ROM address: an integer, or hex as '0x027ACC', "
                                                       "'$027ACC' or '027ACC'"}
TOOLS = [
    ("query", t_query,
     "Run ONE read-only SQL statement (SELECT or WITH) against gouki's fact database (SQLite) and get columns + rows. "
     "Writes, ATTACH and PRAGMA are refused. Extra functions: u8/u16/s16/u32(blob, offset) and "
     "rom_u8/rom_u16/rom_s16/rom_u32(game, view, address) -- big-endian, view 'code' or 'data' REQUIRED -- and "
     "px(pixels, x, y). Addresses are INTEGER columns: write 0x027ACC in SQL, printf('0x%06X', addr) to show one. "
     "Every layer-2 row has game, evidence (ROM MEASURED OBSERVED VERIFIED ANNOTATION SOURCE WIKI OPEN) and "
     "source_path. NULL means absent (not measured), never zero. BLOBs come back as length + hex preview; long text "
     "is cut at max_cell characters. Use tables()/describe() first if you do not know the schema. Result: columns, "
     "rows, truncated (more rows existed than limit), elapsed_ms, sources (the tables the statement read).",
     {"sql": {"type": "string", "description": "one SELECT/WITH statement"},
      "limit": {"type": "integer", "description": "max rows returned (default 200, at most 5000)"},
      "max_cell": {"type": "integer", "description": "characters of a text cell before it is cut (default 2000; "
                                                      "0 = never cut)"},
      "timeout_s": {"type": "number", "description": "time limit in seconds (default 5, at most 30)"}}, ["sql"]),
    ("tables", t_tables,
     "List every table and view in the fact database with its layer (0 raw tracked files, 1 generic parses: doc, "
     "tiddler, claim, code_table, census_line; 2 typed per-game tables; view), the builder that owns it, its row "
     "count, and a one-line purpose taken from the 'Gouki Fact Database' wiki tiddler. Start here.",
     {}, []),
    ("describe", t_describe,
     "One table or view: each column's type, key and the comment written beside it in its CREATE statement, its "
     "purpose, row count, 3 sample rows, and a view's SQL.",
     {"table": {"type": "string", "description": "table or view name, as tables() lists it"}}, ["table"]),
    ("rom_read", t_rom_read,
     "Read bytes of a game's 4 MB program ROM from the database, in the view you name: hex, big-endian u16 and u32 "
     "words, and whether the other view differs there. view is REQUIRED (CLAUDE.md rule 2): below the encryption "
     "bound (0x100000) 'code' (opcode fetches and PC-relative reads) and 'data' (address-register/absolute reads) are "
     "different bytes, and the addressing mode of the instruction that reads it decides which is right.",
     {"game": _GAME, "view": {"type": "string", "enum": ["code", "data"],
                              "description": "'code' or 'data' -- required, no default"},
      "address": _ADDR, "length": {"type": "integer", "description": "bytes, 1..256 (default 16)"}},
     ["game", "view", "address"]),
    ("address", t_address,
     "Everything the database knows about one ROM address: rows of every typed table whose address-like column "
     "(addr, handler, target_addr, donor_addr, site, pc, list, start_addr..end_addr, ...) equals or spans it -- "
     "labels, move handlers, port hand methods and thunks, sprite lists, animations, crash stacks; the nearest hand "
     "label below it; its per-ROM-set map entry (set-map.json); Python literal tables that name it; every tracked "
     "text file line that mentions it (tiddler lines with their title and evidence claim level, probes, tools, "
     "configs); and 8 bytes there in both views.",
     {"address": _ADDR, "game": dict(_GAME, description=_GAME["description"] + " -- optional; restricts the typed "
                                                                               "tables and ROM bytes to one game"),
      "limit": {"type": "integer", "description": "rows per table / entries per section (default 10)"}},
     ["address"]),
    ("claims", t_claims,
     "Search the wiki's evidence-tagged claims (every <<ev LEVEL>> / <<evd LEVEL date>> badge, <<callout>> and bare "
     "[LEVEL] tag in every tiddler) by case-insensitive substring of the claim's source line, by level (ROM, "
     "MEASURED, OBSERVED, VERIFIED, ANNOTATION, SOURCE, WIKI, OPEN, or a callout kind such as correction) and by "
     "tiddler title substring. Returns tiddler title, file path and line, level, date, text; plus total and per-level "
     "counts of all matches.",
     {"text": {"type": "string", "description": "substring of the claim line (case-insensitive)"},
      "level": {"type": "string", "description": "ROM | MEASURED | OBSERVED | VERIFIED | ANNOTATION | SOURCE | WIKI "
                                                 "| OPEN | correction | ..."},
      "tiddler": {"type": "string", "description": "substring of the tiddler title"},
      "limit": {"type": "integer", "description": "max claims returned (default 50, at most 500)"}}, []),
    ("to_measure", t_to_measure,
     "The open-gaps list: what the move and mechanics tables cannot answer yet, by priority, each with the probe or "
     "tool that would fill it and the table.column it would fill.",
     {"game": dict(_GAME, description="optional game filter")}, []),
    ("provenance", t_provenance,
     "Which database file this server reads, its mtime and size, the git commit it was built at (build_info.head), "
     "this checkout's HEAD now and how many commits the build is behind, and whether a background rebuild is "
     "running. Ask this before quoting a number as current.",
     {}, []),
]
TOOL_FN = {name: fn for name, fn, *_ in TOOLS}


def tool_list() -> list[dict]:
    return [{"name": n, "description": d,
             "inputSchema": {"type": "object", "properties": p, "required": r, "additionalProperties": False},
             "annotations": {"readOnlyHint": True, "openWorldHint": False}}
            for n, _fn, d, p, r in TOOLS]


# ---- JSON-RPC over stdio ----------------------------------------------------------------------------------------

class Server:
    def __init__(self, db: DB):
        self.db = db
        self.protocol = None

    def handle(self, msg):
        """one JSON-RPC message (dict) -> reply dict, or None for a notification."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and "method" not in msg and ("result" in msg or "error" in msg):
                return None                                   # a reply to a request we never send
            return err(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
        mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        notification = "id" not in msg
        try:
            result = self.dispatch(method, params)
        except RpcError as e:
            return None if notification else err(mid, e.code, e.message, e.data)
        except Exception as e:                                # never let one request kill the server
            log("internal error:", traceback.format_exc())
            return None if notification else err(mid, -32603, "internal error: %s" % e)
        return None if notification or result is NOTIFY else {"jsonrpc": "2.0", "id": mid, "result": result}

    def dispatch(self, method, params):
        if method == "initialize":
            asked = params.get("protocolVersion")
            self.protocol = asked if asked in PROTOCOLS else PROTOCOLS[0]
            log("initialize: client asked %s, answering %s; database %s (%s)" % (asked, self.protocol, self.db.path,
                                                                               self.db.how))
            return {"protocolVersion": self.protocol, "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": SERVER,
                    "instructions": "gouki's fact database, read-only. Start with tables() or address(); every "
                                    "result names its source tables; NULL = not measured (absent), never zero; ROM "
                                    "reads need view 'code' or 'data' (rule 2). provenance() says which build."}
        if method.startswith("notifications/"):
            return NOTIFY
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": tool_list()}
        if method == "tools/call":
            name = params.get("name")
            if name not in TOOL_FN:
                raise RpcError(-32602, "unknown tool: %r (tools/list names %s)" % (name, ", ".join(TOOL_FN)))
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                raise RpcError(-32602, "arguments must be an object")
            t0 = time.monotonic()
            try:
                res = TOOL_FN[name](self.db, args)
                is_error = False
            except ToolError as e:
                res, is_error = {"error": str(e)}, True
            except (ValueError, TypeError) as e:
                res, is_error = {"error": "bad arguments: %s" % e}, True
            log("%s %s -> %s in %.0f ms" % (name, json.dumps(args)[:120], "ERROR" if is_error else "ok",
                                            (time.monotonic() - t0) * 1000))
            return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, default=str)}],
                    "isError": is_error}
        raise RpcError(-32601, "method not found: %s" % method)


NOTIFY = object()


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def err(mid, code, message, data=None):
    e = {"code": code, "message": message}
    if data is not None:
        e["data"] = data
    return {"jsonrpc": "2.0", "id": mid, "error": e}


def serve(server: Server, inp=sys.stdin, out=sys.stdout):
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as e:
            reply = err(None, -32700, "parse error: %s" % e)
        else:
            if isinstance(msg, list):                         # a batch (2025-03-26); answered as one array
                replies = [r for r in (server.handle(m) for m in msg) if r is not None]
                reply = replies or None
            else:
                reply = server.handle(msg)
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False, default=str) + "\n")
            out.flush()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", help="database file (default: $GOUKI_DB, else .cache/gouki.sqlite, else the main "
                                 "checkout's when this is a worktree)")
    a = ap.parse_args(argv)
    db = DB(a.db)
    log("serving %s (%s), stdio" % (db.path, db.how))
    proto = sys.stdout
    sys.stdout = sys.stderr              # a stray print anywhere must never corrupt the protocol stream
    try:
        serve(Server(db), sys.stdin, proto)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

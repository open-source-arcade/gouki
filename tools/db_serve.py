#!/usr/bin/env python3
"""Browse the fact database in a web browser: starter queries, a query runner and a table explorer, on localhost.

    python3 tools/db_serve.py                      # serve .cache/gouki.sqlite on http://127.0.0.1:8765/
    python3 tools/db_serve.py --port 9000          # another port
    python3 tools/db_serve.py --db /tmp/other.sqlite
    python3 tools/db_serve.py --examples           # run every starter query against the database, print rows + time

READ-ONLY, THREE TIMES OVER. The database is a build artifact (tools/db_build.py); nothing here may change it.
  1. it is opened with SQLite's URI `mode=ro` and `PRAGMA query_only = ON` (cps2/db/query.py connect(readonly=True));
  2. a query must be ONE statement starting with SELECT or WITH;
  3. an authorizer allows only reading (SELECT, READ, FUNCTION, RECURSIVE): no INSERT/UPDATE/DELETE/DROP/CREATE,
     no ATTACH, no PRAGMA, no transaction control -- each is refused before it runs.
A query is capped in rows (--max-rows) and in time (a progress handler interrupts it after --timeout seconds).
A BLOB comes back as its length and a short hex preview, never its bytes; a long text is cut and says so.

ENDPOINTS (JSON unless noted)
  GET  /                       the page (tools/db_serve_page.html, self-contained: no CDN, no network)
  GET  /api/info               database path, size, mtime, build_info (the commit it was built at), repo HEAD
  GET  /api/tables             every table and view with its row count (counted once, then cached)
  GET  /api/table/<name>?offset=&limit=&order=&filter=
                               one page of rows. <name> must be a table or view in sqlite_master. order is a column,
                               `-column` for descending. filter (repeatable, ANDed) is `<column><op><value>` with op
                               one of = != < <= > >= ~ (~ is LIKE %value%); a value like 12 or 0x12D40A is a number
  POST /api/query  {sql, limit}  run one read-only statement
  GET  /api/examples           the starter queries

Binds 127.0.0.1 only. stdlib only (http.server, sqlite3, json).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from cps2.db import DEFAULT_PATH, query  # noqa: E402

PAGE = Path(__file__).resolve().parent / "db_serve_page.html"
DEFAULT_PORT = 8765
MAX_ROWS = 1000                   # default cap on a query's rows (the request may ask for fewer, or up to HARD_MAX)
HARD_MAX = 10000
TIMEOUT = 5.0                     # seconds a query may run
BLOB_PREVIEW = 24                 # bytes of a BLOB shown as hex
TEXT_MAX = 2000                   # characters of a text value shown

CATEGORIES = ['Normals', 'Ticks & frames', 'Boxes & damage', 'Hit & block', 'Knockdown & wakeup', 'Specials & meter', 'ROM & addresses', 'vsavjx ports', 'Palettes & sprites', 'The wiki & evidence', 'Gaps']

# The starter queries: (category, title, one line on why it is interesting, sql). `python3 tools/db_serve.py
# --examples` runs them all; each was checked to return rows in well under two seconds on the full database.
EXAMPLES = [
    ('Normals',
     "Close normals: the ROM's decode against the community wiki",
     "Which standing normals have a close version, decoded from each character's normal-attack handler, beside what the wiki seed lists. agrees = 0 marks the two open disagreements.",
     "SELECT ch.name, v.rom_close, v.wiki_close, v.rom_command, v.agrees\n"
     "FROM normal_variant_wiki v JOIN character ch ON ch.game = v.game AND ch.char_id = v.char_id\n"
     "WHERE v.game = 'vsav' ORDER BY v.agrees, ch.name"),
    ('Normals',
     'Where the measurement and the wiki seed disagree',
     'Every normal whose measured frame data differs from the community wiki, cell by cell. The seed is right far more often than not; these are the exceptions.',
     "SELECT name, notation, startup_wiki, startup_measured, recovery_wiki, recovery_measured,\n"
     "       on_block_adv_wiki, on_block_adv_measured, disagreements\n"
     "FROM move_compare WHERE game = 'vsav' AND disagreements IS NOT NULL ORDER BY name, notation"),
    ('Normals',
     "Each character's fastest ground normals",
     'Measured startup of the quickest standing or crouching normal per character (ties listed together), with its advantage on block.',
     "WITH g AS (SELECT * FROM normal_measured WHERE game = 'vsav' AND kind = 'ground' AND startup IS NOT NULL),\n"
     "     m AS (SELECT char_id, min(startup) AS s FROM g GROUP BY char_id)\n"
     "SELECT ch.name, m.s AS startup,\n"
     "       group_concat(CASE g.stance WHEN 'crouching' THEN '2' ELSE '5' END || g.button ||\n"
     "                    CASE WHEN g.variant IN ('near','far') THEN ' (' || g.variant || ')' ELSE '' END, ', ') AS normals,\n"
     "       max(g.on_block_adv) AS best_on_block\n"
     "FROM m JOIN g ON g.char_id = m.char_id AND g.startup = m.s\n"
     "JOIN character ch ON ch.game = 'vsav' AND ch.char_id = m.char_id\n"
     "GROUP BY m.char_id ORDER BY m.s, ch.name"),
    ('Normals',
     'Plus on block: normals that leave the attacker ahead',
     "Ground normals with positive measured advantage on block (against Morrigan, the fixtures' defender), best first.",
     "SELECT ch.name, CASE n.stance WHEN 'crouching' THEN '2' ELSE '5' END || n.button AS normal, n.variant,\n"
     "       n.startup, n.active, n.recovery, n.on_block_adv, n.on_hit_adv, n.guard\n"
     "FROM normal_measured n JOIN character ch ON ch.game = n.game AND ch.char_id = n.char_id\n"
     "WHERE n.game = 'vsav' AND n.kind = 'ground' AND n.on_block_adv > 0\n"
     "ORDER BY n.on_block_adv DESC, n.startup LIMIT 25"),
    ('Normals',
     'Most punishable on block',
     'The ground normals that leave the attacker furthest behind when blocked -- the ones to punish.',
     "SELECT ch.name, CASE n.stance WHEN 'crouching' THEN '2' ELSE '5' END || n.button AS normal, n.variant,\n"
     "       n.startup, n.recovery, n.on_block_adv, n.blockstun\n"
     "FROM normal_measured n JOIN character ch ON ch.game = n.game AND ch.char_id = n.char_id\n"
     "WHERE n.game = 'vsav' AND n.kind = 'ground' AND n.on_block_adv IS NOT NULL\n"
     "ORDER BY n.on_block_adv LIMIT 20"),
    ('Normals',
     'Lows: normals a standing guard does not block',
     'Measured against both guards: these hit a standing guard and are blocked crouching. Also the one ground normal that hits a crouching guard (an overhead).',
     "SELECT ch.name, CASE n.stance WHEN 'crouching' THEN '2' ELSE '5' END || n.button AS normal, n.variant,\n"
     "       n.guard, n.guard_standing, n.guard_crouching, n.startup, n.on_block_adv, n.hit_kind\n"
     "FROM normal_measured n JOIN character ch ON ch.game = n.game AND ch.char_id = n.char_id\n"
     "WHERE n.game = 'vsav' AND n.kind = 'ground' AND (n.guard_standing = 'hit' OR n.guard_crouching = 'hit')\n"
     "ORDER BY n.guard_crouching = 'hit' DESC, n.startup, ch.name"),
    ('Normals',
     'Close vs far: what changes with distance',
     'Standing normals with a real close version (the ROM decode says the two animations differ), close and far measured side by side.',
     "SELECT ch.name, c.button, v.versions, c.startup AS close_startup, f.startup AS far_startup,\n"
     "       c.active AS close_active, f.active AS far_active,\n"
     "       c.on_block_adv AS close_on_block, f.on_block_adv AS far_on_block, v.threshold AS close_within\n"
     "FROM normal_measured c\n"
     "JOIN normal_measured f ON f.game = c.game AND f.char_id = c.char_id AND f.button = c.button\n"
     "                      AND f.stance = c.stance AND f.variant = 'far'\n"
     "JOIN normal_variant v ON v.game = c.game AND v.char_id = c.char_id AND v.button = c.button\n"
     "                     AND v.kind = 'distance' AND v.versions IN ('different', 'timing')\n"
     "JOIN character ch ON ch.game = c.game AND ch.char_id = c.char_id\n"
     "WHERE c.game = 'vsav' AND c.stance = 'standing' AND c.variant = 'near'\n"
     "ORDER BY ch.name, instr('LPMPHPLKMKHK', c.button)"),
    ('Normals',
     "One character's normals, as a frame-data sheet",
     'Every measured ground normal of one character (Morrigan, char_id 5 -- change it) with startup, active, recovery and advantage.',
     "SELECT CASE stance WHEN 'crouching' THEN '2' ELSE '5' END || button AS normal, variant, startup, active, recovery,\n"
     "       on_hit_adv, on_block_adv, hitstun, blockstun, guard, hit_kind\n"
     "FROM normal_measured WHERE game = 'vsav' AND char_id = 5 AND kind = 'ground'\n"
     "ORDER BY stance DESC, instr('LPMPHPLKMKHK', button), variant"),
    ('Ticks & frames',
     "Startup in ticks, and in frames at every menu speed",
     "The game counts ticks; frames depend on the operator's GAME SPEED setting. Each measured ground normal's startup, converted through the ROM's frameskip patterns (fewest-most frames over the 32-tick cycle).",
     "SELECT ch.name, CASE n.stance WHEN 'crouching' THEN '2' ELSE '5' END || n.button AS normal, n.variant,\n"
     "       n.startup AS ticks,\n"
     "       max(CASE WHEN f.speed_byte = 6 THEN f.frames_min || '-' || f.frames_max END) AS frames_speed6,\n"
     "       max(CASE WHEN f.speed_byte = 7 THEN f.frames_min || '-' || f.frames_max END) AS frames_speed7,\n"
     "       max(CASE WHEN f.speed_byte = 8 THEN f.frames_min || '-' || f.frames_max END) AS frames_turbo3\n"
     "FROM normal_measured n\n"
     "JOIN frames_at_speed f ON f.game = n.game AND f.ticks = n.startup\n"
     "JOIN character ch ON ch.game = n.game AND ch.char_id = n.char_id\n"
     "WHERE n.game = 'vsav' AND n.kind = 'ground'\n"
     "GROUP BY n.char_id, n.stance, n.button, n.variant ORDER BY ch.name, n.stance DESC, instr('LPMPHPLKMKHK', n.button)"),
    ('Boxes & damage',
     'Demitri close 5HP, frame by frame: boxes and damage',
     'Each frame of the animation at 0x12D40A with its duration, hurt and push box ids, and the attack box with its damage levels where one is out -- the measured active frames are the ones with an attack_id.',
     "SELECT ordinal, duration, hurt0, hurt1, hurt2, push, attack_id, x, y, rx, ry, red_level, white_level\n"
     "FROM move_box WHERE game = 'vsav' AND char_id = 1 AND anim_addr = 0x12D40A ORDER BY ordinal"),
    ('Boxes & damage',
     'Biggest attack boxes among the normals',
     "The measured normals joined to the ROM's attack boxes on their animation: the widest reach first, with the damage levels the box carries.",
     "SELECT ch.name, CASE n.stance WHEN 'crouching' THEN '2' WHEN 'jumping' THEN 'j.' ELSE '5' END || n.button AS normal,\n"
     "       n.variant, max(b.rx) AS half_width, max(b.ry) AS half_height, max(b.x + b.rx) AS reach,\n"
     "       max(b.red_level) AS red_level, max(b.white_level) AS white_level\n"
     "FROM normal_measured n\n"
     "JOIN move_box b ON b.game = n.game AND b.char_id = n.char_id AND b.anim_addr = n.anim AND b.attack_id > 0\n"
     "JOIN character ch ON ch.game = n.game AND ch.char_id = n.char_id\n"
     "WHERE n.game = 'vsav' GROUP BY n.char_id, n.stance, n.button, n.variant ORDER BY reach DESC LIMIT 20"),
    ('Hit & block',
     'What happens on the hit tick, in order',
     'Every routine run and field write on the tick a hit lands, in the order the game does them, with the PC that wrote each field (measured by a census, not inferred).',
     "SELECT ord, kind, player, label, printf('0x%06X', pc) AS pc, value\n"
     "FROM hit_event WHERE game = 'vsav' AND leg = 'hit' AND t = 0 ORDER BY ord"),
    ('Knockdown & wakeup',
     "Get-up length per character, beside the ROM's animation",
     "Measured get-up ticks (16 for Q-Bee to 34 for Bulleta) next to the get-up animation's own length read from the ROM, and the tick a reversal is first accepted counted from the hand-off.",
     "SELECT name, getup_ticks, anim_ticks, over_anim, reversal_first_tick, reversal_after_handoff, hit_types\n"
     "FROM getup_compare WHERE game = 'vsav' ORDER BY getup_ticks"),
    ('Knockdown & wakeup',
     'Knockdowns and launches from a normal',
     'Ground and air normals whose measured hit result is a knockdown or a launch rather than plain hitstun.',
     "SELECT ch.name, CASE n.stance WHEN 'crouching' THEN '2' WHEN 'jumping' THEN 'j.' ELSE '5' END || n.button AS normal,\n"
     "       n.variant, n.hit_kind, n.startup, n.on_block_adv\n"
     "FROM normal_measured n JOIN character ch ON ch.game = n.game AND ch.char_id = n.char_id\n"
     "WHERE n.game = 'vsav' AND n.hit_kind IN ('knockdown', 'launch') ORDER BY n.hit_kind, ch.name"),
    ('Specials & meter',
     'Moves that spend meter, decoded from their handlers',
     "Every special with a non-zero meter cost read from its handler in the ROM, with its ES version's cost and the gate it tests.",
     "SELECT name, move, input, cost_stocks, es_cost_stocks, gate\n"
     "FROM special_moves WHERE game = 'vsav' AND cost_stocks > 0 ORDER BY cost_stocks DESC, name"),
    ('ROM & addresses',
     'Everything known about one ROM address',
     "One address (0x0290B2) across the hand labels, the vsavjx ports' hand methods, the move table, Python tables and every wiki claim that cites it. Change the first line to ask about another.",
     "WITH a(addr) AS (SELECT 0x0290B2), h(hex) AS (SELECT printf('0x%06X', addr) FROM a)\n"
     "SELECT 'label' AS what, l.label AS detail, l.source_path AS source FROM label l, a\n"
     "  WHERE l.game = 'vsav' AND l.addr = a.addr\n"
     "UNION ALL SELECT 'port hand method', p.port || ' ' || p.method, p.source_path\n"
     "  FROM port_hand_method p, a WHERE p.game = 'vsav' AND p.target_addr = a.addr\n"
     "UNION ALL SELECT 'move handler', m.char_id || ' #' || m.n, m.source_path\n"
     "  FROM move m, a WHERE m.game = 'vsav' AND m.handler = a.addr\n"
     "UNION ALL SELECT 'python table', ct.name, ct.file FROM code_table ct, h WHERE ct.source LIKE '%' || h.hex || '%'\n"
     "UNION ALL SELECT 'claim', cl.tiddler, cl.path || ':' || cl.line FROM claim cl, h\n"
     "  WHERE cl.text LIKE '%' || h.hex || '%'"),
    ('ROM & addresses',
     'Read the ROM directly: the two views disagree',
     'rom_u16(game, view, address) reads the program ROM. Below the encryption bound the code and data views are different bytes, and neither errors on the wrong pick -- which is why the view is always required.',
     "SELECT view, hex(substr(bytes, 0x1F87E + 1, 6)) AS bytes_at_0x01F87E,\n"
     "       printf('0x%04X', rom_u16('vsav', view, 0x1F87E)) AS u16,\n"
     "       printf('0x%04X', rom_u16('vsav', view, 0x028BE0)) AS u16_at_0x028BE0\n"
     "FROM rom WHERE game = 'vsav'"),
    ('vsavjx ports',
     "The vsavjx ports: Donovan, Huitzil and Pyron's animations",
     "The three characters the vsavjx hack ports in from vsav2, by the slot it gives them: animations, frames and sprite lists, at their runtime addresses in the hack's mirror.",
     "SELECT printf('0x%02X', a.char_id) AS slot,\n"
     "       CASE a.char_id WHEN 0x1A THEN 'Donovan' WHEN 0x1D THEN 'Huitzil' WHEN 0x1E THEN 'Pyron' END AS port,\n"
     "       count(DISTINCT a.id) AS animations, count(f.anim) AS frames,\n"
     "       count(DISTINCT f.sprite_list) AS sprite_lists,\n"
     "       printf('0x%06X', min(a.addr)) AS first_anim, printf('0x%06X', min(a.donor_addr)) AS first_donor_addr\n"
     "FROM animation a LEFT JOIN frame f ON f.anim = a.id\n"
     "WHERE a.game = 'vsav' AND a.hack = 'vsavjx' GROUP BY a.char_id ORDER BY a.char_id"),
    ('Palettes & sprites',
     'Palettes drawn in attract mode but never in a fight',
     'Palette owners whose colours the 30,000-frame boot census saw on screen but no fight fixture ever drew.',
     "SELECT p.owner, count(DISTINCT p.id) AS palettes\n"
     "FROM census_line l\n"
     "JOIN content_palette cp ON cp.game = 'vsav' AND cp.ram_words = json_extract(l.fields, '$[1]')\n"
     "JOIN palette p          ON p.game = cp.game AND p.id = cp.palette_id\n"
     "WHERE l.run_name = 'boot-30000' AND l.kind = 'P'\n"
     "  AND p.id NOT IN (SELECT cp2.palette_id FROM census_line l2\n"
     "                   JOIN content_palette cp2 ON cp2.game = 'vsav' AND cp2.ram_words = json_extract(l2.fields, '$[1]')\n"
     "                   WHERE l2.run_name = 'fixtures' AND l2.kind = 'P')\n"
     "GROUP BY p.owner ORDER BY palettes DESC"),
    ('The wiki & evidence',
     "The wiki's claims, by evidence level",
     'Every evidence badge in every tiddler, counted by level: how much of what this project says is read from the ROM or measured, and how much is still open.',
     "SELECT level, count(*) AS claims, count(DISTINCT tiddler) AS tiddlers,\n"
     "       sum(malformed IS NOT NULL) AS malformed\n"
     "FROM claim WHERE level IN ('ROM','MEASURED','OBSERVED','VERIFIED','ANNOTATION','SOURCE','WIKI','OPEN')\n"
     "GROUP BY level ORDER BY claims DESC"),
    ('Gaps',
     'What is still to measure',
     'The gap list: what the tables cannot answer yet, by priority, and which table and column each item would fill. Until then those cells stay empty -- absent, never zero.',
     "SELECT priority, domain, item, fills FROM to_measure WHERE game = 'vsav' ORDER BY priority"),
]

ALLOWED_ACTIONS = {getattr(sqlite3, n) for n in ("SQLITE_SELECT", "SQLITE_READ", "SQLITE_FUNCTION",
                                                    "SQLITE_RECURSIVE")}
FIRST_WORD = re.compile(r"^\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*([A-Za-z]+)", re.S)
FILTER = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(!=|<=|>=|=|<|>|~)\s*(.*?)\s*$", re.S)
NUMBER = re.compile(r"^-?(?:0[xX][0-9a-fA-F]+|\d+)$")


class Refused(Exception):
    """the request is not allowed (a write, an unknown table, a bad parameter) -- HTTP 400, said plainly."""


def authorizer(action, *_):
    return sqlite3.SQLITE_OK if action in ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def check_sql(sql: str) -> str:
    """one SELECT/WITH statement, or Refused. The authorizer and mode=ro stand behind this; it only words the error."""
    if not isinstance(sql, str) or not sql.strip():
        raise Refused("empty query")
    m = FIRST_WORD.match(sql)
    word = m.group(1).upper() if m else ""
    if word not in ("SELECT", "WITH"):
        raise Refused("only a single SELECT or WITH statement is allowed (this one starts with %s)" % (word or "?"))
    body = sql.strip()
    # a second statement after a `;` is refused by sqlite3 itself ("You can only execute one statement at a time")
    # before anything runs, and the authorizer would refuse it if it wrote; nothing to parse here
    return body


def cell(v):
    if isinstance(v, (bytes, bytearray, memoryview)):
        b = bytes(v)
        return {"$blob": len(b), "hex": b[:BLOB_PREVIEW].hex()}
    if isinstance(v, str) and len(v) > TEXT_MAX:
        return {"$text": len(v), "head": v[:TEXT_MAX]}
    return v


class Database:
    """the read-only database, plus what is worth computing once: names, row counts, column docs."""

    def __init__(self, path: Path, timeout: float = TIMEOUT, max_rows: int = MAX_ROWS):
        self.path = Path(path)
        self.timeout = timeout
        self.max_rows = max_rows
        self._local = threading.local()
        self._lock = threading.Lock()
        self._counts: dict[str, int | None] = {}
        self._docs = None
        c = self.conn()
        self.objects = {n: t for t, n in c.execute(
            "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'")}

    def conn(self) -> sqlite3.Connection:
        """one connection per server thread (sqlite3 connections are not shared across threads)."""
        c = getattr(self._local, "c", None)
        if c is None:
            c = self._local.c = query.connect(self.path, readonly=True)
        return c

    def run(self, sql: str, params=(), limit: int | None = None, user: bool = False) -> dict:
        c = self.conn()
        limit = max(1, min(int(limit or self.max_rows), HARD_MAX))
        deadline = time.monotonic() + self.timeout
        c.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 20000)
        if user:
            c.set_authorizer(authorizer)
        t0 = time.monotonic()
        try:
            cur = c.execute(sql, params)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(limit + 1)
        except sqlite3.OperationalError as e:
            if "user-defined function raised exception" in str(e):
                raise Refused("a reader function refused its arguments: rom_u8/u16/s16/u32 take (game, view, address) "
                              "with view 'code' or 'data' (CLAUDE.md rule 2)")
            if "interrupted" in str(e):
                raise Refused("stopped after %.1f s (the time limit); narrow the query or add a LIMIT" % self.timeout)
            raise
        finally:
            c.set_progress_handler(None, 0)
            c.set_authorizer(None)
        ms = (time.monotonic() - t0) * 1000
        return {"columns": cols, "rows": [[cell(v) for v in r] for r in rows[:limit]],
                "truncated": len(rows) > limit, "row_count": min(len(rows), limit), "limit": limit,
                "elapsed_ms": round(ms, 1)}

    def user_query(self, sql: str, limit=None) -> dict:
        return self.run(check_sql(sql), limit=limit, user=True)

    # ---- tables ---------------------------------------------------------------------------------------------
    def name(self, name: str) -> str:
        if name not in self.objects:
            raise Refused("no table or view named %r" % name)
        return name

    def columns(self, name: str) -> list[str]:
        return [r[1] for r in self.conn().execute('PRAGMA table_info("%s")' % self.name(name))]

    def count(self, name: str) -> int | None:
        with self._lock:
            if name in self._counts:
                return self._counts[name]
        try:
            n = self.run('SELECT count(*) FROM "%s"' % self.name(name))["rows"][0][0]
        except Refused:
            n = None                               # too slow to count inside the time limit: unknown, not zero
        with self._lock:
            self._counts[name] = n
        return n

    def tables(self) -> list[dict]:
        docs = self.docs()
        return [{"name": n, "type": t, "rows": self.count(n), "builder": docs.get(n, {}).get("builder"),
                 "about": docs.get(n, {}).get("about", "")}
                for n, t in sorted(self.objects.items(), key=lambda kv: (kv[1] != "table", kv[0]))]

    def docs(self) -> dict:
        """column comments and view notes, read the way docs/db-schema.html reads them (tools/db_schema.py)."""
        if self._docs is None:
            out = {}
            try:
                import db_schema
                schema = db_schema.read_schema(self.conn())
                vcom = db_schema.view_comments(self.conn())
                for t, d in schema["tables"].items():
                    out[t] = {"builder": d["builder"], "pk": d["pk"],
                              "cols": {c["name"]: {"type": c["type"], "comment": c["comment"]} for c in d["cols"]}}
                for v, d in schema["views"].items():
                    out[v] = {"builder": None, "pk": [], "about": vcom.get(v, ""), "sql": d["sql"],
                              "cols": {c: {"type": "", "comment": ""} for c in d["cols"]}}
            except Exception as e:                  # a database without layer2_table (a test, an old build)
                out = {"$error": str(e)}
            self._docs = out
        return self._docs

    def browse(self, name: str, offset=0, limit=100, order=None, filters=()) -> dict:
        name = self.name(name)
        cols = self.columns(name)
        where, params = [], []
        for f in filters:
            m = FILTER.match(f)
            if not m:
                raise Refused("filter %r is not <column><op><value>" % f)
            col, op, val = m.groups()
            if col not in cols:
                raise Refused("%s has no column %r" % (name, col))
            if op == "~":
                where.append('"%s" LIKE ?' % col)
                params.append("%" + val + "%")
            else:
                if val.upper() == "NULL" and op in ("=", "!="):
                    where.append('"%s" IS %sNULL' % (col, "NOT " if op == "!=" else ""))
                    continue
                where.append('"%s" %s ?' % (col, op))
                params.append(int(val, 0) if NUMBER.match(val) and not re.match(r"^-?0\d", val) else val)
        sql = 'SELECT * FROM "%s"' % name
        if where:
            sql += " WHERE " + " AND ".join(where)
        if order:
            desc = order.startswith("-")
            col = order.lstrip("-")
            if col not in cols:
                raise Refused("%s has no column %r to order by" % (name, col))
            sql += ' ORDER BY "%s"%s' % (col, " DESC" if desc else "")
        offset, limit = max(0, int(offset)), max(1, min(int(limit), 1000))
        res = self.run(sql + " LIMIT ? OFFSET ?", params + [limit, offset], limit=limit)
        res["offset"] = offset
        if where:
            try:
                res["total"] = self.run("SELECT count(*) FROM (%s)" % sql, params)["rows"][0][0]
            except Refused:
                res["total"] = None
        else:
            res["total"] = self.count(name)
        d = self.docs().get(name, {})
        res["schema"] = {"type": self.objects[name], "builder": d.get("builder"), "pk": d.get("pk", []),
                         "about": d.get("about", ""), "sql": d.get("sql"),
                         "cols": [{"name": c, **d.get("cols", {}).get(c, {"type": "", "comment": ""})} for c in cols]}
        return res

    def info(self) -> dict:
        st = self.path.stat()
        build = {}
        if "build_info" in self.objects:
            build = dict(self.conn().execute("SELECT key, value FROM build_info"))
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return {"path": str(self.path), "size": st.st_size,
                "mtime": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
                "build": build, "repo_head": head or None,
                "current": (build.get("head") == head) if build.get("head") and head else None,
                "limits": {"max_rows": self.max_rows, "hard_max": HARD_MAX, "timeout_s": self.timeout}}


def examples() -> list[dict]:
    return [{"category": c, "title": t, "why": w, "sql": s} for c, t, w, s in EXAMPLES]


class Handler(BaseHTTPRequestHandler):
    db: Database = None            # set by make_server
    quiet = False

    def log_message(self, fmt, *args):
        if not self.quiet:
            super().log_message(fmt, *args)

    def send(self, code: int, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def guarded(self, fn):
        try:
            self.send(200, fn())
        except Refused as e:
            self.send(400, {"error": str(e)})
        except (sqlite3.Error, ValueError) as e:
            self.send(400, {"error": "%s: %s" % (type(e).__name__, e)})
        except Exception as e:     # noqa: BLE001 -- the page shows it; the server keeps serving
            self.send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/info":
            return self.guarded(self.db.info)
        if u.path == "/api/tables":
            return self.guarded(lambda: {"tables": self.db.tables()})
        if u.path == "/api/examples":
            return self.guarded(lambda: {"examples": examples()})
        if u.path.startswith("/api/table/"):
            name = unquote(u.path[len("/api/table/"):])
            one = lambda k, d=None: q.get(k, [d])[0]  # noqa: E731
            return self.guarded(lambda: self.db.browse(name, one("offset", 0), one("limit", 100), one("order"),
                                                       q.get("filter", [])))
        self.send(404, {"error": "not found: %s" % u.path})

    def do_POST(self):
        if urlparse(self.path).path != "/api/query":
            return self.send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            return self.send(413, {"error": "query too large"})
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError as e:
            return self.send(400, {"error": "body is not JSON: %s" % e})
        self.guarded(lambda: self.db.user_query(req.get("sql", ""), req.get("limit")))


def make_server(db: Database, port: int = DEFAULT_PORT, quiet: bool = False) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"db": db, "quiet": quiet})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.daemon_threads = True
    return srv


def run_examples(db: Database) -> int:
    bad = 0
    for cat, title, _, sql in EXAMPLES:
        try:
            r = db.user_query(sql, HARD_MAX)
            flag = "" if r["row_count"] and r["elapsed_ms"] < 2000 else "  <-- %s" % (
                "no rows" if not r["row_count"] else "slow")
            bad += bool(flag)
            print("%6d rows %8.1f ms  [%s] %s%s" % (r["row_count"], r["elapsed_ms"], cat, title, flag))
        except (Refused, sqlite3.Error) as e:
            bad += 1
            print("        ERROR      %s: %s" % (title, e))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=ROOT / DEFAULT_PATH, help="the database (default .cache/gouki.sqlite)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--timeout", type=float, default=TIMEOUT, help="seconds a query may run (default %(default)s)")
    ap.add_argument("--max-rows", type=int, default=MAX_ROWS, help="default row cap (default %(default)s)")
    ap.add_argument("--examples", action="store_true", help="run the starter queries, print rows and time, exit")
    a = ap.parse_args(argv)
    if not a.db.exists():
        print("db_serve: no database at %s -- build it with python3 tools/db_build.py --write" % a.db)
        return 1
    db = Database(a.db, a.timeout, a.max_rows)
    if a.examples:
        return run_examples(db)
    srv = make_server(db, a.port)
    print("db_serve: %s (read-only) on http://127.0.0.1:%d/  -- Ctrl+C to stop" % (a.db, srv.server_address[1]))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

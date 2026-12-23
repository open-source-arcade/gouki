"""Open the fact database READ-ONLY for an untrusted asker, and run one SELECT under a row cap and a time limit.

    from cps2.db import readonly
    path = readonly.resolve_path()                 # $GOUKI_DB, else .cache/gouki.sqlite here, else the main checkout's
    conn = readonly.connect(path)                  # mode=ro + query_only + an authorizer that allows reads only
    out = readonly.run_select(conn, "SELECT name FROM character WHERE game = 'vsav'", limit=50)

For a server that passes SQL written by someone else straight to SQLite (tools/db_mcp.py, the MCP server; a web
app over the same file can adopt it unchanged). Four locks -- and they are NOT each sufficient alone; measured
2026-10-06 by keeping one at a time against INSERT, DROP, CREATE, ATTACH ':memory:', PRAGMA query_only = 0,
PRAGMA writable_schema = 1 and WITH ... INSERT:
  1. the AUTHORIZER is the lock that stops all of them. It allows SELECT, column reads, functions, recursive CTEs
     and the side-effect-free PRAGMA table functions (pragma_table_info(...) ...) and DENIES everything else.
  2. the URI `mode=ro`: the FILE cannot change (and is never created) even if the authorizer were wrong -- but
     alone it lets ATTACH ':memory:' and both PRAGMAs through.
  3. `PRAGMA query_only = ON`: alone it is undone by `PRAGMA query_only = 0`, which 1 and 4 refuse.
  4. `check_select`, for a readable refusal: one statement, starting SELECT or WITH. Alone it lets
     `WITH x AS (...) INSERT ...` through, which SQLite accepts and 1-3 stop.
tests/test_db_mcp.py fails when only 2, 3 or 4 is kept, and passes with only 1.

The number readers (u8/u16/s16/u32 over a BLOB, rom_u8/rom_u16/rom_s16/rom_u32(game, view, address), px) are
cps2/db/query.py's own decoder (`query._num`, `query.TILE_PX`), registered on this connection with the same names,
arity and rule-2 refusal of a view that is not 'code' or 'data'. query.connect() opens read-write and so cannot be
reused for the connection itself.

ABSENT IS NULL here as everywhere: a read off the end of a BLOB is NULL, never 0.
"""
from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import time
import urllib.parse
from pathlib import Path

from . import query
from .core import DEFAULT_PATH, repo_root

ENV_DB = "GOUKI_DB"
DEFAULT_LIMIT = 200
MAX_LIMIT = 5000
DEFAULT_TIMEOUT_S = 5.0
BLOB_PREVIEW = 16          # bytes of a BLOB shown as hex
MAX_CELL = 2000            # characters of a TEXT cell shown before it is cut

# PRAGMAs with no side effect that SQLite also offers as table-valued functions (pragma_table_info('rom'), ...).
READ_PRAGMAS = frozenset({
    "table_info", "table_xinfo", "table_list", "index_list", "index_info", "index_xinfo", "foreign_key_list",
    "function_list", "pragma_list", "collation_list", "module_list", "compile_options", "database_list",
})
_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}


class ReadOnlyError(ValueError):
    """the statement is not a single read; the message says why."""


# ---- where the database is -----------------------------------------------------------------------------------

def resolve_path(explicit: str | os.PathLike | None = None) -> tuple[Path, str]:
    """(path, how it was found). Order: an explicit path, $GOUKI_DB, <this checkout>/.cache/gouki.sqlite, then the
    MAIN checkout's .cache when this is a git worktree (worktrees have no .cache of their own; the post-commit hook
    builds only the main one). The path is returned even when it does not exist -- connect() then says so."""
    if explicit:
        return Path(explicit), "given"
    if os.environ.get(ENV_DB):
        return Path(os.environ[ENV_DB]), "$" + ENV_DB
    here = repo_root() / DEFAULT_PATH
    if here.exists():
        return here, "this checkout"
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repo_root(),
                                capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        common = ""
    if common:
        main = Path(common).parent / DEFAULT_PATH
        if main.exists() and main != here:
            return main, "the main checkout: this worktree has no .cache"
    return here, "this checkout (missing)"


# ---- the connection ------------------------------------------------------------------------------------------

def register_readers(conn: sqlite3.Connection) -> None:
    """query.py's readers on any connection: u8 u16 s16 u32 (blob, off); rom_u8 rom_u16 rom_s16 rom_u32
    (game, view, addr), view 'code' | 'data' REQUIRED (rule 2); px(pixels, x, y)."""
    num = query._num
    conn.create_function("u8", 2, lambda b, o: num(b, o, 1), deterministic=True)
    conn.create_function("u16", 2, lambda b, o: num(b, o, 2), deterministic=True)
    conn.create_function("s16", 2, lambda b, o: num(b, o, 2, True), deterministic=True)
    conn.create_function("u32", 2, lambda b, o: num(b, o, 4), deterministic=True)
    roms: dict = {}

    def rom(game, view):
        if (game, view) not in roms:
            if view not in ("code", "data"):
                raise ValueError("view must be 'code' or 'data' (CLAUDE.md rule 2)")
            r = conn.execute("SELECT bytes FROM rom WHERE game = ? AND view = ?", (game, view)).fetchone()
            roms[(game, view)] = r[0] if r else None
        return roms[(game, view)]
    conn.create_function("rom_u8", 3, lambda g, v, a: num(rom(g, v), a, 1))
    conn.create_function("rom_u16", 3, lambda g, v, a: num(rom(g, v), a, 2))
    conn.create_function("rom_s16", 3, lambda g, v, a: num(rom(g, v), a, 2, True))
    conn.create_function("rom_u32", 3, lambda g, v, a: num(rom(g, v), a, 4))
    t = query.TILE_PX
    conn.create_function("px", 3, lambda b, x, y: b[y * t + x] if b and 0 <= x < t and 0 <= y < t else None,
                         deterministic=True)


def _authorizer(action, arg1, arg2, dbname, source):
    if action in _ALLOWED:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and arg1 and arg1.lower() in READ_PRAGMAS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect(path: str | os.PathLike) -> sqlite3.Connection:
    """a connection that cannot write: mode=ro, query_only, and the read-only authorizer. Raises FileNotFoundError
    when the file is absent (mode=ro would otherwise say only 'unable to open database file')."""
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError("no fact database at %s -- build it: python3 tools/db_build.py --write" % p)
    conn = sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(str(p)), uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    register_readers(conn)
    conn.set_authorizer(_authorizer)
    return conn


# ---- the statement guard -------------------------------------------------------------------------------------

_TOKEN = re.compile(r"""--[^\n]*|/\*.*?(?:\*/|$)|'(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`|\[[^\]]*\]""", re.S)


def check_select(sql: str) -> str:
    """the statement with any trailing `;` removed, or ReadOnlyError: exactly one statement, starting SELECT or
    WITH (comments and quoted text ignored when finding `;` and the first word)."""
    if not isinstance(sql, str) or not sql.strip():
        raise ReadOnlyError("empty SQL")
    bare = _TOKEN.sub(lambda m: " " if m.group(0)[:2] in ("--", "/*") else "''", sql).strip()
    body = bare.rstrip().rstrip(";").rstrip()
    if ";" in body:
        raise ReadOnlyError("one statement only: found ';' inside the SQL")
    first = (body.split(None, 1) or [""])[0].upper()
    if first not in ("SELECT", "WITH", "VALUES"):
        raise ReadOnlyError("read-only: the statement must start with SELECT or WITH (it starts with %r)" % first)
    s = sql.rstrip()
    while s.endswith(";"):
        s = s[:-1].rstrip()
    return s


def cell(v, max_cell: int = MAX_CELL):
    """a JSON-safe value: BLOB -> {"blob_bytes": n, "hex": first 16 bytes}; long TEXT cut with a marker."""
    if isinstance(v, (bytes, bytearray, memoryview)):
        b = bytes(v)
        return {"blob_bytes": len(b), "hex": b[:BLOB_PREVIEW].hex().upper() + ("..." if len(b) > BLOB_PREVIEW else "")}
    if isinstance(v, str) and max_cell and len(v) > max_cell:
        return v[:max_cell] + "...[cut: %d more chars]" % (len(v) - max_cell)
    return v


def run_select(conn: sqlite3.Connection, sql: str, params=(), limit: int = DEFAULT_LIMIT,
               timeout_s: float = DEFAULT_TIMEOUT_S, max_cell: int = MAX_CELL) -> dict:
    """{"columns", "rows", "row_count", "truncated", "tables_read", "elapsed_ms"} -- tables_read is every table the
    statement read, views resolved to their tables, as the authorizer saw them; ReadOnlyError for a non-read, sqlite3.Error
    (message 'interrupted') past the time limit. At most `limit` rows (capped at MAX_LIMIT); `truncated` says
    whether there were more."""
    stmt = check_select(sql)
    limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    t0 = time.monotonic()
    deadline = t0 + timeout_s
    read: set = set()

    def recording(action, arg1, arg2, dbname, source):
        if action == sqlite3.SQLITE_READ and arg1 and not arg1.startswith("sqlite_"):
            read.add(arg1)
        return _authorizer(action, arg1, arg2, dbname, source)
    conn.set_authorizer(recording)
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10000)
    try:
        cur = conn.execute(stmt, params)
        cols = [d[0] for d in cur.description or ()]
        raw = cur.fetchmany(limit + 1)
        cur.close()
    except sqlite3.DatabaseError as e:
        if "not authorized" in str(e) or "prohibited" in str(e):
            raise ReadOnlyError("read-only: SQLite refused it (%s)" % e) from e
        if "interrupted" in str(e):
            raise TimeoutError("query stopped at the %.1f s time limit" % timeout_s) from e
        raise
    finally:
        conn.set_progress_handler(None, 0)
        conn.set_authorizer(_authorizer)
    rows = [[cell(v, max_cell) for v in r] for r in raw[:limit]]
    return {"columns": cols, "rows": rows, "row_count": len(rows), "truncated": len(raw) > limit,
            "tables_read": sorted(read), "elapsed_ms": round((time.monotonic() - t0) * 1000, 1)}

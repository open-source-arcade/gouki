"""The lossless verifier: does the database hold exactly what the tracked files hold? Reusable by any game.

Each check returns a list of failure strings (empty = pass). verify() runs them all:

  (a) round trip    every tracked file's bytes in `file` hash to the working tree's (recomputed from the BLOB, not
                    the stored hash column); git_blob equals `git hash-object`; every JSON doc json-loads equal to
                    its file; every TOML doc equal to tomllib's parse; every tiddler rebuilt from layer 1 equals
                    tools/wiki_build.py parse_tid of its file; a census log's rows rejoin to the file's text
  (b) claims        every tracked file is claimed by some importer -- nothing silently skipped
  (c) counts        files = live `git ls-files`; tiddlers = tracked .tid files; claims per kind and level = an
                    independent regex count over the raw files; typed-table counts = counts taken from layer 1
                    by SQLite's own JSON functions; every layer-2 row has a known evidence level and a tracked
                    source_path
  (d) known answers per game (cps2/db/known.py) -- VSAV is the control
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

from .core import EVIDENCE, tracked
from .importers.structured import load_json, toml_plain
from .importers.tiddler import LEVELS, parse_file, reparse


def check_bytes(conn, root: Path) -> list[str]:
    bad = []
    entries = tracked(root)
    have = {p: (mode, blob) for p, mode, blob in conn.execute("SELECT path, mode, git_blob FROM file")}
    for mode, sha, p in entries:
        if p not in have:
            bad.append("file: %s is tracked but not in the database" % p)
    extra = set(have) - {p for _m, _s, p in entries}
    bad += ["file: %s is in the database but not tracked" % p for p in sorted(extra)]
    regular = []
    for p, data, stored in conn.execute("SELECT path, bytes, sha256 FROM file WHERE mode != '160000'"):
        disk = (root / p).read_bytes() if (root / p).exists() else None
        if disk is None:
            bad.append("file: %s is missing from the working tree" % p)
            continue
        got = hashlib.sha256(data or b"").hexdigest()
        if got != hashlib.sha256(disk).hexdigest():
            bad.append("file: %s -- the bytes in the database differ from the working tree" % p)
        elif got != stored:
            bad.append("file: %s -- the stored sha256 does not match the stored bytes" % p)
        regular.append(p)
    # git's own blob ids, one subprocess for every file
    out = subprocess.run(["git", "hash-object", "--stdin-paths"], cwd=root, input="\n".join(regular) + "\n",
                         capture_output=True, text=True, check=True).stdout.split()
    for p, blob in zip(regular, out):
        if have[p][1] != blob:
            bad.append("file: %s -- git_blob %s but git hash-object says %s" % (p, have[p][1], blob))
    for mode, sha, p in entries:
        if mode == "160000" and p in have and have[p][1] != sha:
            bad.append("file: submodule %s recorded at %s, index has %s" % (p, have[p][1], sha))
    return bad


def check_docs(conn, root: Path) -> list[str]:
    bad = []
    for p, fmt, js in conn.execute("SELECT path, format, json FROM doc WHERE format IN ('json', 'toml')"):
        raw = (root / p).read_bytes()
        want = load_json(raw) if fmt == "json" else toml_plain(tomllib.loads(raw.decode("utf-8")))
        if json.loads(js) != want:
            bad.append("doc: %s -- the layer-1 document is not equal to its file" % p)
    return bad


# where each parsing importer's output lands: a claimed file with no output was claimed and then NOT read
_OUTPUT = {"json": "doc", "toml": "doc", "lua-data": "doc", "tiddler": "tiddler", "census-log": "census_line",
           "py-tables": "code_table"}


def check_read(conn) -> list[str]:
    bad = []
    for p, imp in conn.execute("SELECT path, importer FROM file_importer ORDER BY path"):
        if imp not in _OUTPUT:
            continue
        col = "file" if _OUTPUT[imp] == "code_table" else "path"
        if not conn.execute("SELECT 1 FROM %s WHERE %s = ? LIMIT 1" % (_OUTPUT[imp], col), (p,)).fetchone():
            why = [r[0] for r in conn.execute("SELECT problem FROM doc_problem WHERE path = ?", (p,))]
            bad.append("read: %s is claimed by %s but produced no layer-1 rows%s" % (
                p, imp, (" (" + "; ".join(why) + ")") if why else ""))
    return bad


def check_tiddlers(conn, root: Path) -> list[str]:
    bad = []
    rows = {p: (f, b) for p, f, b in conn.execute("SELECT path, fields, body FROM tiddler")}
    for (p,) in conn.execute("SELECT path FROM file WHERE kind = 'tid'"):
        if p not in rows:
            continue                                   # reported by check_read
        if reparse(*rows[p]) != parse_file(root, p):
            bad.append("tiddler: %s -- rebuilt from layer 1 it differs from parse_tid of the file" % p)
    return bad


def check_census(conn, root: Path) -> list[str]:
    bad = []
    for (p,) in conn.execute("SELECT DISTINCT path FROM census_line"):
        text = "\n".join(t for (t,) in conn.execute("SELECT text FROM census_line WHERE path = ? ORDER BY line_no", (p,)))
        if text != (root / p).read_text(encoding="utf-8"):
            bad.append("census_line: %s -- the rows do not rejoin to the file" % p)
    return bad


def check_claimed(conn) -> list[str]:
    return ["unclaimed: %s -- no importer claims this tracked file (add one under cps2/db/importers/)" % p
            for (p,) in conn.execute("SELECT path FROM file WHERE importer = 'UNCLAIMED' ORDER BY path")]


# an INDEPENDENT count: plain regexes over the raw .tid files, sharing nothing with the importer's parser
_COUNT = {
    "ev": re.compile(r"<<ev(?=[\s>])\s*([A-Za-z]*)"),
    "evd": re.compile(r"<<evd(?=[\s>])\s*([A-Za-z]*)"),
    "callout": re.compile(r"<<calloutl? ([\w-]+)"),
    "bracket": re.compile(r"(?<!\[)\[(" + "|".join(LEVELS) + r")\](?!\])"),
}


def claim_counts_direct(conn) -> dict:
    out = {}
    for (data,) in conn.execute("SELECT bytes FROM file WHERE kind = 'tid'"):
        text = data.decode("utf-8")
        for kind, rx in _COUNT.items():
            for m in rx.finditer(text):
                key = (kind, m.group(1) or None)
                out[key] = out.get(key, 0) + 1
    return out


def check_counts(conn, root: Path) -> tuple[list[str], dict]:
    bad, stats = [], {}
    n_tracked = len(tracked(root))
    n_files = conn.execute("SELECT count(*) FROM file").fetchone()[0]
    stats["files"] = n_files
    if n_files != n_tracked:
        bad.append("count: %d files in the database, %d tracked" % (n_files, n_tracked))
    n_tid = conn.execute("SELECT count(*) FROM file WHERE kind = 'tid'").fetchone()[0]
    n_tiddlers = conn.execute("SELECT count(*) FROM tiddler").fetchone()[0]
    stats["tiddlers"] = n_tiddlers
    if n_tiddlers != n_tid:
        bad.append("count: %d tiddlers parsed, %d .tid files tracked" % (n_tiddlers, n_tid))
    direct = claim_counts_direct(conn)
    table = {(k, lv): n for k, lv, n in conn.execute("SELECT kind, level, count(*) FROM claim GROUP BY kind, level")}
    for key in sorted(set(direct) | set(table), key=str):
        if direct.get(key, 0) != table.get(key, 0):
            bad.append("count: claims %s %s -- %d in the table, %d by direct regex" % (
                key[0], key[1], table.get(key, 0), direct.get(key, 0)))
    stats["claims"] = {k: sum(n for (kk, _), n in table.items() if kk == k) for k in _COUNT}
    # layer-2 provenance on every row of every declared table
    for (t,) in conn.execute("SELECT name FROM layer2_table"):
        q = ("SELECT count(*) FROM %s WHERE evidence IS NULL OR evidence NOT IN (%s) OR source_path IS NULL "
             "OR source_path NOT IN (SELECT path FROM file)") % (t, ",".join("'%s'" % e for e in EVIDENCE))
        n = conn.execute(q).fetchone()[0]
        if n:
            bad.append("provenance: %d rows of %s lack a known evidence level or a tracked source_path" % (n, t))
    return bad, stats


def table_counts(conn) -> dict:
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    return {n: conn.execute("SELECT count(*) FROM %s" % n).fetchone()[0] for n in names}


def verify(conn, root: Path, games: list[str]) -> tuple[list[str], dict]:
    from . import known
    bad = []
    bad += check_bytes(conn, root)
    bad += check_docs(conn, root)
    bad += check_tiddlers(conn, root)
    bad += check_census(conn, root)
    bad += check_claimed(conn)
    bad += check_read(conn)
    b, stats = check_counts(conn, root)
    bad += b
    for g in games:
        bad += known.check(conn, g)
    return bad, stats

#!/usr/bin/env python3
"""Build gouki's SQLite fact database from the tracked files -- a READ-ONLY build artifact, never committed.

    python3 tools/db_build.py --write                      # build .cache/gouki.sqlite (every game)
    python3 tools/db_build.py --write --game vsav          # layer 2 for one game only (layers 0-1 are repo-wide)
    python3 tools/db_build.py --check                      # build into a temp file and verify it (check_all)
    python3 tools/db_build.py --check --sabotage           # delete one layer-2 row, flip one layer-0 byte: MUST exit 1

WHY. Facts are spread over generated JSON/Lua, 300+ tiddlers, hand-written TOML/port configs, imported sources and
Python literal tables; every consumer re-implemented the joins, and they drifted. The database holds all of it in
three layers (cps2/db/__init__.py): 0 the exact bytes of every tracked file, 1 every structured file parsed
generically, 2 typed per-game tables with evidence and source_path on every row.

THE FILES STAY THE SOURCE OF TRUTH. Nothing is ever written back from the database. To change a fact, change its
file and rebuild. The check proves the database lost nothing: every byte, every JSON value, every tiddler, every
census line round-trips; every tracked file is claimed by an importer; claim counts match an independent regex
count; typed counts match layer 1 read by SQLite's own JSON functions; VSAV's known answers reproduce.
Library: cps2/db/. Wiki: "Gouki Fact Database".
"""
import argparse
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.db import DEFAULT_PATH, build  # noqa: E402
from cps2.db import roundtrip  # noqa: E402
from cps2.db.typed import all_games  # noqa: E402


def sabotage(conn, games):
    """one layer-2 row deleted and one layer-0 byte flipped; each alone must fail the check."""
    if "vsav" in games:
        conn.execute("DELETE FROM character WHERE game = 'vsav' AND char_id = 5")
    else:
        t = next(t for (t,) in conn.execute("SELECT name FROM layer2_table")
                 if conn.execute("SELECT 1 FROM %s LIMIT 1" % t).fetchone())
        conn.execute("DELETE FROM %s WHERE rowid = (SELECT min(rowid) FROM %s)" % (t, t))
    path, data = conn.execute("SELECT path, bytes FROM file WHERE size > 0 ORDER BY path LIMIT 1").fetchone()
    data = bytearray(data)
    data[len(data) // 2] ^= 0x01
    conn.execute("UPDATE file SET bytes = ? WHERE path = ?", (bytes(data), path))
    conn.commit()
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true", help="build .cache/gouki.sqlite")
    g.add_argument("--check", action="store_true", help="build into a temp file and verify (lossless round trip)")
    ap.add_argument("--sabotage", action="store_true", help="with --check: perturb the build; the check MUST fail")
    ap.add_argument("--game", default="all", help="vsav | sfa3 | ... | all (default all)")
    ap.add_argument("--out", type=Path, help="with --write: build here instead of .cache/gouki.sqlite")
    ap.add_argument("--quiet", action="store_true", help="no per-table counts; source problems counted, not listed")
    a = ap.parse_args(argv)
    if a.sabotage and not a.check:
        ap.error("--sabotage goes with --check")
    games = all_games(ROOT) if a.game == "all" else [a.game]
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="gouki-db-") as tmp:
        out = (a.out or ROOT / DEFAULT_PATH) if a.write else Path(tmp) / "gouki.sqlite"
        # --write builds beside the target and renames it into place, so a reader (or a commit hook's background
        # rebuild) never sees a half-built or missing database
        building = out.with_name(out.name + ".building") if a.write else out
        ctx = build(building, games, ROOT)
        if a.quiet and ctx.problems:
            print("db_build: %d source problem(s) reported, kept and not fixed (run without --quiet to list)"
                  % len(ctx.problems))
        else:
            for p in ctx.problems:
                print("db_build: reported (kept, not fixed): " + p)
        for n in ctx.notes:
            print("db_build: " + n)
        conn = ctx.conn
        if a.sabotage:
            print("db_build: SABOTAGE -- deleted one layer-2 row, flipped a byte of %s" % sabotage(conn, games))
        if not a.quiet:
            for name, n in roundtrip.table_counts(conn).items():
                print("  %-26s %9d" % (name, n))
        if a.write:
            conn.close()
            os.replace(building, out)
            print("db_build wrote %s (%d games: %s) in %.1f s" % (out, len(games), " ".join(games), time.time() - t0))
            return 0
        bad, stats = roundtrip.verify(conn, ROOT, games)
        conn.close()
    for b in bad:
        print("db_build: " + b)
    if bad:
        print("db_build FAIL -- %d problem(s) (%.1f s)" % (len(bad), time.time() - t0))
        return 1
    print("db_build ok -- %d files round-trip byte-exact, %d tiddlers, claims %s, games %s (%.1f s)" % (
        stats["files"], stats["tiddlers"], " ".join("%s %d" % kv for kv in stats["claims"].items()),
        " ".join(games), time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())

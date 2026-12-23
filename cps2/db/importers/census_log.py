"""census-log: a probe's line log (games/<id>/sources/*census*.txt) one row per line, run boundaries kept.

A census file is several RUNS concatenated (`probe| R <name>` starts one); inside a run, a content `P <n> <words>`
is numbered from 1 again, so a content number means nothing outside its run. Rows keep the run (ordinal and
name) and the line's own fields as written; the typed layer keys contents by their ram words, never the number.
`text` is the line exactly as written: the file is the rows' texts joined by newlines (the round trip checks it).
"""
import json
import re

from . import importer

CENSUS_SCHEMA = """
CREATE TABLE census_line (
    path     TEXT NOT NULL,
    line_no  INTEGER NOT NULL,           -- 1-based line in the file
    run      INTEGER NOT NULL,           -- 1-based run ordinal (0 = before the first R line)
    run_name TEXT,                       -- the R line's name; NULL before the first R
    ordinal  INTEGER NOT NULL,           -- 1-based line within its run
    kind     TEXT,                       -- R P T L F DONE ...; NULL for a line that is not `probe| ...`
    fields   TEXT NOT NULL,              -- JSON array of the whitespace-separated fields after the kind
    text     TEXT NOT NULL,
    PRIMARY KEY (path, line_no)
);
CREATE INDEX census_line_run_kind ON census_line (run_name, kind);
"""
CLAIM = re.compile(r"^games/[^/]+/sources/[^/]*census[^/]*\.txt$")


@importer("census-log", claims=lambda p, m: bool(CLAIM.match(p)), order=30)
def run(ctx, paths):
    ctx.conn.executescript(CENSUS_SCHEMA)
    for p in paths:
        run_no, run_name, ordinal, rows = 0, None, 0, []
        for i, line in enumerate(ctx.data[p].decode("utf-8").split("\n"), 1):
            parts = line.split()
            kind = parts[1] if len(parts) >= 2 and parts[0] == "probe|" else None
            if kind == "R":
                run_no, run_name, ordinal = run_no + 1, " ".join(parts[2:]) or None, 0
            ordinal += 1
            rows.append((p, i, run_no, run_name, ordinal, kind, json.dumps(parts[2:] if kind else parts), line))
        ctx.conn.executemany("INSERT INTO census_line VALUES (?,?,?,?,?,?,?,?)", rows)

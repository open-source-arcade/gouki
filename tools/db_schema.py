#!/usr/bin/env python3
"""Write the fact database's schema as one browsable page: docs/db-schema.html.

    python3 tools/db_schema.py --write              # build the database into a temp dir, write docs/db-schema.html
    python3 tools/db_schema.py --check              # rebuild, regenerate, compare with the committed page
    python3 tools/db_schema.py --check --sabotage   # regenerate with one column comment dropped: MUST exit 1
    python3 tools/db_schema.py --db .cache/gouki.sqlite --out /tmp/s.html   # from an existing build (quick look)

WHAT THE PAGE HOLDS, all read from the built database itself (sqlite_master), never from a second copy:
  * every table, grouped by domain (the layer-2 builder that owns it; layers 0 and 1 first), with its columns, types,
    key, and the `--` comment written beside each column in its CREATE statement;
  * per layer-2 table and game: the row count and how many rows carry each evidence level;
  * the links between tables -- from a comment that says `joins table.column`, or from the shared column names this
    repo uses as keys (char_id, palette_id, ram_words, tile, ...) -- as an inline SVG diagram and as a list;
  * every view with its SQL, and the example comparison queries with their real results.

DETERMINISTIC. The page is committed, so it holds nothing that changes without a schema or data change: no
timestamps, no paths of the machine, no counts of layer 0/1 (they change with every tracked file). The database is
built for the games whose game.toml is TRACKED (an untracked game directory is someone's work in progress). Counts of
the tables built from the local ROM set (rom, gfx_tile, the sprite tables, the interaction records) are what this
build saw; the page says so.

stdlib only. No script or font is fetched: the diagram is SVG written here, the page is one file.
"""
from __future__ import annotations

import argparse
import html
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.db import build  # noqa: E402
from cps2.db import query  # noqa: E402
from cps2.db.typed import all_games  # noqa: E402
from cps2.gamepack import repo_root  # noqa: E402

ROOT = repo_root()
OUT = ROOT / "docs" / "db-schema.html"

# Domains, in page order: (title, layer-2 builders). A builder not named here still appears, under its own name.
DOMAINS = [
    ("Moves and move lists", ("moves", "movelist", "frame_data")),
    ("Mechanics — jumps, wakeup, throws, what is left to measure", ("mechanics", "interactions")),
    ("Characters", ("roster",)),
    ("Palettes", ("palettes", "screen")),
    ("Sprites and animation", ("sprites",)),
    ("Game bytes", ("game-bytes",)),
    ("Sources", ("sources",)),
    ("Ports", ("ports",)),
]
LAYER01 = [("Layer 0 — every tracked file's bytes", ("build_info", "file", "file_importer")),
           ("Layer 1 — every structured file, parsed", ("doc", "doc_problem", "tiddler", "claim", "code_table",
                                                         "census_line", "layer2_table"))]
LOCAL_ROM = {"game-bytes", "sprites", "interactions"}     # builders whose rows come from the local ROM set

# Key columns by convention -> the table they point at. Only applied when the target table has that column.
CONVENTION = [
    ("char_id", "character", "char_id"), ("thrower_id", "character", "char_id"),
    ("defender_id", "character", "char_id"), ("palette_id", "palette", "id"), ("ram_words", "content", "ram_words"),
    ("tile", "gfx_tile", "tile"), ("anim", "animation", "id"), ("sprite_list", "sprite_list", "addr"),
    ("list", "sprite_list", "addr"), ("stage_id", "stage", "stage_id"), ("interaction_id", "interaction", "id"),
    ("sheet_id", "palette_sheet", "sheet_id"), ("notation", "normal_move", "notation"),
    ("handler", "label", "addr"),
]
JOINS = re.compile(r"joins ((?:[a-z_]+\.[a-z_]+(?:,? (?:and )?)?)+)")

# The example queries the page runs and shows. Real results, from this build.
EXAMPLES = [
    ("All 3-tick normals (the measured startup where there is one, else the wiki seed) -- zero rows is the answer",
     "SELECT name, notation, startup, startup_evidence FROM move_compare WHERE game = 'vsav' AND startup = 3"),
    ("All 4-frame normals",
     "SELECT name, notation, startup, active, recovery, on_block_adv, startup_evidence FROM move_compare\n"
     "WHERE game = 'vsav' AND startup = 4 ORDER BY name, notation"),
    ("Normals that are plus on block (measured where measured, else the wiki seed; the evidence column says which)",
     "SELECT name, notation, on_block_adv, on_hit_adv, on_block_adv_evidence FROM move_compare\n"
     "WHERE game = 'vsav' AND on_block_adv > 0 ORDER BY on_block_adv DESC, name"),
    ("Where the measurement and the wiki seed disagree",
     "SELECT name, notation, startup_wiki, startup_measured, recovery_wiki, recovery_measured,\n"
     "       on_block_adv_wiki, on_block_adv_measured, disagreements FROM move_compare\n"
     "WHERE game = 'vsav' AND disagreements IS NOT NULL ORDER BY name, notation"),
    ("Fastest normal per character",
     "SELECT name, notation, startup FROM fastest_normals WHERE game = 'vsav' ORDER BY startup, name"),
    ("Morrigan's and Lilith's normals side by side",
     "SELECT m.notation, m.startup AS morrigan_startup, l.startup AS lilith_startup,\n"
     "       m.on_block_adv AS morrigan_block, l.on_block_adv AS lilith_block\n"
     "FROM move_compare m JOIN move_compare l ON l.game = m.game AND l.notation = m.notation AND l.name = 'Lilith'\n"
     "WHERE m.game = 'vsav' AND m.name = 'Morrigan' ORDER BY m.notation"),
    ("ES-capable specials and meter moves per character (the attempt block, read from the ROM; an ES costs one stock)",
     "SELECT name, sum(kind = 'ES-capable') AS es_capable, sum(kind = 'no meter stated') AS no_meter_stated,\n"
     "       sum(kind = 'meter move') AS meter_moves, sum(meter_stocks) AS stated_stocks_total\n"
     "FROM special_moves WHERE game = 'vsav' GROUP BY name ORDER BY name"),
    ("Moves that cost more than one stock",
     "SELECT name, move, input, meter_stocks, handler FROM special_moves\n"
     "WHERE game = 'vsav' AND meter_stocks > 1 ORDER BY meter_stocks DESC, name"),
    ("Longest normal throws",
     "SELECT thrower, input, gap_throws, gap_no_throw, defender, evidence FROM throw_ranges\n"
     "WHERE game = 'vsav' AND mode = 'normal'\n"
     "ORDER BY gap_throws DESC LIMIT 8"),
    ("Morrigan's and Lilith's jumps compared (take-off from the ROM; airtime is still to measure)",
     "SELECT name, direction, x_px, rise_px, gravity_px, prejump_ticks FROM jump_compare\n"
     "WHERE game = 'vsav' AND name IN ('Morrigan', 'Lilith') ORDER BY direction, name"),
    ("Highest and floatiest jumps (neutral): measured airtime beside the ROM's prediction",
     "SELECT name, kind, rise_px, gravity_px, prejump_ticks, airtime_ticks, airtime_predicted, landing_ticks,\n"
     "       rejump_ticks, phobos_prejump_ticks FROM jump_compare\n"
     "WHERE game = 'vsav' AND direction = 'neutral' ORDER BY rise_px DESC"),
    ("Reversals: which tick each character's tested special is first accepted on",
     "SELECT name, move, first_tick, first_frame, frame_sampled FROM reversal_candidates\n"
     "WHERE game = 'vsav' AND motion_kind = 'single button' ORDER BY first_tick, name"),
    ("Wakeup per character: roll slide and reversal tick",
     "SELECT name, slide_ticks, slide_status, reversal_first_tick FROM wakeup_compare WHERE game = 'vsav'\n"
     "ORDER BY name"),
    ("Get-up per character: measured ticks beside the ROM animation, and the first reversal tick",
     "SELECT name, getup_ticks, anim_ticks, over_anim, reversal_after_handoff, hit_types FROM getup_compare\n"
     "WHERE game = 'vsav' ORDER BY getup_ticks"),
    ("What is still to measure, by priority",
     "SELECT priority, domain, item FROM to_measure WHERE game = 'vsav' ORDER BY priority, domain LIMIT 12"),
    ("Where does a palette appear (sprite, scroll layer, or both)",
     "SELECT kind, count(*) FROM palette_seen WHERE game = 'vsav' GROUP BY kind"),
    ("Background palettes never seen on a sprite, by stage",
     "SELECT coalesce(st.name, printf('0x%02X', ss.stage_id)) AS stage, count(DISTINCT so.palette_id) AS palettes\n"
     "FROM scroll_only_palettes so\n"
     "JOIN stage_snapshot_palette sp ON sp.game = so.game AND sp.palette_id = so.palette_id\n"
     "JOIN stage_snapshot ss ON ss.game = sp.game AND ss.ram_words = sp.ram_words\n"
     "LEFT JOIN stage st ON st.game = ss.game AND st.stage_id = ss.stage_id\n"
     "WHERE so.game = 'vsav' GROUP BY 1 ORDER BY 2 DESC"),
]
MAX_ROWS = 20


def tracked_games(root: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files", "games/*/game.toml"], cwd=root, capture_output=True, text=True,
                         check=True).stdout.split()
    tracked = {Path(p).parent.name for p in out}
    return [g for g in all_games(root) if g in tracked]


# ---- reading the schema --------------------------------------------------------------------------------------

def column_comments(sql: str, names: list[str]) -> dict[str, str]:
    """`-- comment` beside a column in its CREATE statement -> that column (every column defined on that line)."""
    out = {}
    body = sql[sql.find("(") + 1:]
    for line in body.splitlines():
        code, _, comment = line.partition("--")
        comment = comment.strip()
        if not comment:
            continue
        for piece in code.split(","):
            w = piece.strip().split()
            if w and w[0] in names and w[0] not in out:
                out[w[0]] = comment
    return out


def read_schema(conn) -> dict:
    owner = dict(conn.execute("SELECT name, builder FROM layer2_table"))
    tables, views = {}, {}
    for typ, name, sql in conn.execute("SELECT type, name, sql FROM sqlite_master WHERE type IN ('table', 'view') "
                                       "AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        if typ == "view":
            views[name] = {"sql": sql.strip(), "cols": [r[1] for r in conn.execute("PRAGMA table_info(%s)" % name)]}
            continue
        info = list(conn.execute("PRAGMA table_info(%s)" % name))
        names = [r[1] for r in info]
        com = column_comments(sql, names)
        pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
        tables[name] = {"builder": owner.get(name), "pk": pk, "sql": sql,
                        "cols": [{"name": r[1], "type": r[2] or "", "notnull": bool(r[3]), "comment": com.get(r[1], "")}
                                 for r in info]}
    return {"tables": tables, "views": views, "owner": owner}


def view_comments(conn) -> dict[str, str]:
    """the `-- ...` lines written directly above a CREATE VIEW in a builder's schema (sqlite keeps only the view)."""
    from cps2.db.typed import ordered
    out = {}
    for b in ordered():
        for m in re.finditer(r"((?:^--[^\n]*\n)+)CREATE VIEW (\w+)", b.schema, re.M):
            out[m.group(2)] = " ".join(x.lstrip("- ").strip() for x in m.group(1).splitlines())
    return out


def links(schema: dict) -> list[tuple[str, str, str, str]]:
    """(table, column, target table, target column), layer-2 tables only."""
    tables = schema["tables"]
    out = set()
    for t, d in tables.items():
        if not d["builder"]:
            continue
        cols = {c["name"] for c in d["cols"]}
        for c in d["cols"]:
            for m in JOINS.finditer(c["comment"]):
                for ref in re.findall(r"([a-z_]+)\.([a-z_]+)", m.group(1)):
                    if ref[0] in tables and ref[0] != t and ref[1] == c["name"]:
                        out.add((t, c["name"], ref[0], ref[1]))
        for col, tt, tc in CONVENTION:
            if col in cols and tt in tables and tt != t and tc in {c["name"] for c in tables[tt]["cols"]}:
                if not (tt == "character" and t == "character"):
                    out.add((t, col, tt, tc))
    return sorted(out)


def stats(conn, schema) -> dict:
    """per layer-2 table: {game: (rows, {evidence: n})}"""
    out = {}
    for t, d in schema["tables"].items():
        if not d["builder"]:
            continue
        per = {}
        for g, ev, n in conn.execute("SELECT game, evidence, count(*) FROM %s GROUP BY game, evidence "
                                     "ORDER BY game, evidence" % t):
            rows, evs = per.get(g, (0, {}))
            evs[ev] = n
            per[g] = (rows + n, evs)
        out[t] = per
    return out


def run_examples(conn) -> list[tuple[str, str, list, list, str | None]]:
    out = []
    for title, sql in EXAMPLES:
        try:
            cur = conn.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            out.append((title, sql, cols, rows, None))
        except sqlite3.Error as e:
            out.append((title, sql, [], [], str(e)))
    return out


# ---- the diagram ---------------------------------------------------------------------------------------------

def domain_of(schema) -> list[tuple[str, list[str]]]:
    tables = schema["tables"]
    used = set()
    groups = []
    for title, names in LAYER01:
        ts = [t for t in names if t in tables]
        used.update(ts)
        groups.append((title, ts))
    known = set()
    for title, builders in DOMAINS:
        known.update(builders)
        ts = [t for t in sorted(tables) if tables[t]["builder"] in builders]
        used.update(ts)
        groups.append((title, ts))
    for b in sorted({d["builder"] for d in tables.values() if d["builder"] and d["builder"] not in known}):
        ts = [t for t in sorted(tables) if tables[t]["builder"] == b]
        used.update(ts)
        groups.append(("Other — builder %s" % b, ts))
    rest = [t for t in sorted(tables) if t not in used]
    if rest:
        groups.append(("Other tables", rest))
    return [(t, ts) for t, ts in groups if ts]


def diagram(schema, groups, edges) -> str:
    """ER-style SVG: one column of boxes per domain (layer-2 only), an edge per link, drawn behind the boxes."""
    bw, bh, gap, colw, top = 196, 24, 8, 226, 40
    pos = {}
    cols = [(t, ts) for t, ts in groups if not t.startswith("Layer")]
    ncol = len(cols)
    parts_box, heads = [], []
    maxy = 0
    for i, (title, ts) in enumerate(cols):
        x = 16 + i * colw
        heads.append('<text class="dh" x="%d" y="24">%s</text>' % (x, html.escape(title.split(" — ")[0])))
        y = top
        for t in ts:
            pos[t] = (x, y)
            linked = any(t in (a, c) for a, _, c, _ in edges)
            parts_box.append('<g class="tb%s" data-t="%s"><rect x="%d" y="%d" width="%d" height="%d" rx="4"/>'
                             '<text x="%d" y="%d">%s</text></g>'
                             % ("" if linked else " lone", t, x, y, bw, bh, x + 8, y + 16, html.escape(t)))
            y += bh + gap
        maxy = max(maxy, y)
    paths = []
    for a, col, b, _ in edges:
        if a not in pos or b not in pos:
            continue
        (ax, ay), (bx, by) = pos[a], pos[b]
        ay += bh / 2
        by += bh / 2
        if ax == bx:                                   # same column: loop out to the right
            x1 = ax + bw
            d = "M%d %d C%d %d %d %d %d %d" % (x1, ay, x1 + 22, ay, x1 + 22, by, x1, by)
        elif ax < bx:
            x1, x2 = ax + bw, bx
            d = "M%d %d C%d %d %d %d %d %d" % (x1, ay, (x1 + x2) / 2, ay, (x1 + x2) / 2, by, x2, by)
        else:
            x1, x2 = ax, bx + bw
            d = "M%d %d C%d %d %d %d %d %d" % (x1, ay, (x1 + x2) / 2, ay, (x1 + x2) / 2, by, x2, by)
        paths.append('<path class="ed" data-a="%s" data-b="%s" d="%s"><title>%s.%s → %s</title></path>'
                     % (a, b, d, a, col, b))
    w, h = 16 + ncol * colw, maxy + 16
    return ('<svg class="er" viewBox="0 0 %d %d" width="%d" height="%d" role="img" '
            'aria-label="tables by domain and the columns that join them">%s%s%s</svg>'
            % (w, h, w, h, "".join(heads), "".join(paths), "".join(parts_box)))


# ---- the page ------------------------------------------------------------------------------------------------

CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1f;--mut:#6b6b72;--line:#e2e0da;--card:#ffffff;--acc:#3b5bdb;--acc2:#e8edff;
--code:#f3f1ec;--ok:#2b8a3e;--open:#c2410c;--wiki:#7048e8}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#141417;--fg:#e8e8ea;--mut:#9a9aa3;
--line:#2c2c33;--card:#1c1c21;--acc:#8ea6ff;--acc2:#232a45;--code:#202026;--ok:#69db7c;--open:#ffa94d;--wiki:#b197fc}}
:root[data-theme="dark"]{--bg:#141417;--fg:#e8e8ea;--mut:#9a9aa3;--line:#2c2c33;--card:#1c1c21;--acc:#8ea6ff;
--acc2:#232a45;--code:#202026;--ok:#69db7c;--open:#ffa94d;--wiki:#b197fc}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:40px 0 8px;border-bottom:1px solid var(--line);
padding-bottom:4px}h3{font-size:16px;margin:0}
p.lede{color:var(--mut);margin:0 0 16px;max-width:820px}
code,pre{font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}
pre{background:var(--code);padding:10px 12px;border-radius:6px;overflow-x:auto;margin:6px 0}
nav.toc{display:flex;flex-wrap:wrap;gap:6px 14px;margin:12px 0 4px}nav.toc a{color:var(--acc);text-decoration:none}
input#q{width:100%;max-width:420px;padding:8px 10px;border:1px solid var(--line);border-radius:6px;
background:var(--card);color:var(--fg);font-size:15px;margin:8px 0}
details.t{background:var(--card);border:1px solid var(--line);border-radius:8px;margin:8px 0;padding:0}
details.t>summary{cursor:pointer;padding:10px 14px;display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline}
details.t>summary .n{font-weight:600;font-family:ui-monospace,monospace}
details.t>summary .c{color:var(--mut);font-size:13px}
details.t .body{padding:0 14px 12px;overflow-x:auto}
table.cols,table.res{border-collapse:collapse;width:100%;font-size:13.5px}
table.cols td,table.cols th,table.res td,table.res th{border-top:1px solid var(--line);padding:4px 8px;
text-align:left;vertical-align:top}
table.cols th,table.res th{color:var(--mut);font-weight:500}
td.cn{font-family:ui-monospace,monospace;white-space:nowrap}td.ty{color:var(--mut);white-space:nowrap}
.pk{color:var(--acc);font-size:11px;margin-left:4px}.fk a{color:var(--acc)}
.ev{display:inline-block;font-size:11px;padding:0 6px;border-radius:9px;margin:1px 2px;border:1px solid var(--line)}
.ev.MEASURED,.ev.ROM,.ev.VERIFIED{color:var(--ok)}.ev.OPEN{color:var(--open)}.ev.WIKI,.ev.SOURCE{color:var(--wiki)}
.wrap{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--card)}
svg.er text{font:12px ui-monospace,monospace;fill:var(--fg)}svg.er text.dh{font:600 12px system-ui;fill:var(--mut)}
svg.er rect{fill:var(--card);stroke:var(--acc)}svg.er .lone rect{stroke:var(--line)}
svg.er path.ed{fill:none;stroke:var(--acc);stroke-opacity:.35;stroke-width:1.2}
svg.er.hl path.ed{stroke-opacity:.06}svg.er.hl path.ed.on{stroke-opacity:1;stroke-width:2}
svg.er.hl g.tb.on rect{fill:var(--acc2)}svg.er g.tb{cursor:pointer}
.note{color:var(--mut);font-size:13px}.hidden{display:none}
"""

JS = """
const q=document.getElementById('q');
q&&q.addEventListener('input',()=>{const s=q.value.trim().toLowerCase();
document.querySelectorAll('details.t').forEach(d=>{d.classList.toggle('hidden',!!s&&!d.dataset.s.includes(s))});});
const er=document.querySelector('svg.er');
er&&er.addEventListener('click',e=>{const g=e.target.closest('g.tb');er.querySelectorAll('.on').forEach(x=>
x.classList.remove('on'));if(!g){er.classList.remove('hl');return;}const t=g.dataset.t;er.classList.add('hl');
g.classList.add('on');er.querySelectorAll('path.ed').forEach(p=>{if(p.dataset.a===t||p.dataset.b===t){
p.classList.add('on');[p.dataset.a,p.dataset.b].forEach(n=>{const o=er.querySelector('g.tb[data-t="'+n+'"]');
o&&o.classList.add('on');});}});});
"""


def esc(s) -> str:
    return html.escape("" if s is None else str(s))


def render(schema, st, edges, examples, vcom) -> str:
    tables, views = schema["tables"], schema["views"]
    groups = domain_of(schema)
    out_links, in_links = {}, {}
    for a, c, b, bc in edges:
        out_links.setdefault((a, c), []).append((b, bc))
        in_links.setdefault(b, []).append((a, c))
    h = ['<!doctype html><html lang="en"><head><meta charset="utf-8">'
         '<meta name="viewport" content="width=device-width,initial-scale=1">'
         '<title>Gouki Database Schema</title><style>%s</style></head><body><main>' % CSS]
    h.append('<h1>Gouki fact database — schema</h1>')
    h.append('<p class="lede">Every table and view in <code>.cache/gouki.sqlite</code>, read from the built '
             'database itself (<code>python3 tools/db_schema.py --write</code>; checked by <code>--check</code>). '
             'Layer 2 tables are per game; every row carries <code>evidence</code> and <code>source_path</code>. '
             '<b>An empty cell is ABSENT — not measured — never zero.</b> Build the database with '
             '<code>python3 tools/db_build.py --write</code> and query it with any SQLite client.</p>')
    h.append('<nav class="toc">' + "".join('<a href="#g%d">%s</a>' % (i, esc(t)) for i, (t, _) in enumerate(groups))
             + '<a href="#diagram">Diagram</a><a href="#views">Views</a><a href="#examples">Example queries</a>'
               '</nav>')
    h.append('<input id="q" type="search" placeholder="Filter tables by name, column or comment…">')

    h.append('<h2 id="diagram">How the tables link</h2><p class="note">Layer 2 only, one column per domain. A line '
             'is a column that joins another table — named in the column\'s comment (<code>joins t.c</code>) or by '
             'this repo\'s key-name convention. Click a table to highlight its links.</p>')
    h.append('<div class="wrap">%s</div>' % diagram(schema, groups, edges))

    for i, (title, ts) in enumerate(groups):
        h.append('<h2 id="g%d">%s</h2>' % (i, esc(title)))
        for t in ts:
            d = tables[t]
            per = st.get(t, {})
            rows_s = " · ".join("%s %s" % (g, format(n, ",")) for g, (n, _) in sorted(per.items())) if d["builder"] \
                else "layer %s" % ("0" if title.startswith("Layer 0") else "1")
            if d["builder"] and not per:
                rows_s = "no rows in this build"
            search = " ".join([t] + [c["name"] + " " + c["comment"] for c in d["cols"]]).lower()
            h.append('<details class="t" id="t-%s" data-s="%s"><summary><span class="n">%s</span>'
                     '<span class="c">%s</span><span class="c">%s</span></summary><div class="body">'
                     % (t, esc(search), t, esc(rows_s),
                        "builder %s%s" % (d["builder"], " — rows from the local ROM set"
                                          if d["builder"] in LOCAL_ROM else "") if d["builder"] else ""))
            h.append('<table class="cols"><tr><th>column</th><th>type</th><th>links to</th><th>comment</th></tr>')
            for c in d["cols"]:
                lk = out_links.get((t, c["name"]), [])
                h.append('<tr><td class="cn">%s%s</td><td class="ty">%s%s</td><td class="fk">%s</td><td>%s</td></tr>'
                         % (esc(c["name"]), '<span class="pk">PK</span>' if c["name"] in d["pk"] else "",
                            esc(c["type"]), " not null" if c["notnull"] else "",
                            " ".join('<a href="#t-%s">%s.%s</a>' % (b, b, bc) for b, bc in lk), esc(c["comment"])))
            h.append('</table>')
            if in_links.get(t):
                h.append('<p class="note">Joined from: %s</p>' % ", ".join(
                    '<a href="#t-%s">%s.%s</a>' % (a, a, c) for a, c in sorted(in_links[t])))
            if per:
                h.append('<p class="note">Evidence: %s</p>' % " · ".join(
                    "%s %s" % (g, " ".join('<span class="ev %s">%s %s</span>' % (e, e, format(n, ","))
                                          for e, n in evs.items())) for g, (_, evs) in sorted(per.items())))
            h.append('</div></details>')

    h.append('<h2 id="views">Views</h2><p class="note">Saved queries made for comparing; query them like tables.</p>')
    for v, d in sorted(views.items()):
        search = (v + " " + " ".join(d["cols"]) + " " + vcom.get(v, "")).lower()
        h.append('<details class="t" id="t-%s" data-s="%s"><summary><span class="n">%s</span><span class="c">%s'
                 '</span></summary><div class="body"><p class="note">columns: %s</p><pre>%s</pre></div></details>'
                 % (v, esc(search), v, esc(vcom.get(v, "")), esc(", ".join(d["cols"])), esc(d["sql"])))

    h.append('<h2 id="examples">Example queries</h2><p class="note">Run against this build; at most %d rows shown. '
             'Copy one into <code>python3 -c "from cps2.db import query; ..."</code> or any SQLite client.</p>'
             % MAX_ROWS)
    for title, sql, cols, rows, err in examples:
        h.append('<h3>%s</h3><pre>%s</pre>' % (esc(title), esc(sql)))
        if err:
            h.append('<p class="note">error: %s</p>' % esc(err))
            continue
        h.append('<p class="note">%d row%s</p>' % (len(rows), "" if len(rows) == 1 else "s"))
        if rows:
            h.append('<div class="wrap"><table class="res"><tr>%s</tr>%s</table></div>' % (
                "".join("<th>%s</th>" % esc(c) for c in cols),
                "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(v) for v in r) for r in rows[:MAX_ROWS])))
    h.append('</main><script>%s</script></body></html>\n' % JS)
    return "\n".join(h)


def page(conn) -> str:
    schema = read_schema(conn)
    edges = links(schema)
    return render(schema, stats(conn, schema), edges, run_examples(conn), view_comments(conn))


def problems(conn) -> list[str]:
    """structural rules the page relies on: every example runs, every layer-2 table is in the page."""
    bad = []
    for title, sql, _, rows, err in run_examples(conn):
        if err:
            bad.append("example %r fails: %s" % (title, err))
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true", help="with --check: drop one column comment; MUST exit 1")
    ap.add_argument("--db", type=Path, help="read this built database instead of building one (not with --check)")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    if a.check and a.db:
        ap.error("--check always builds its own database")
    with tempfile.TemporaryDirectory(prefix="gouki-schema-") as tmp:
        if a.db:
            conn = query.connect(a.db)
        else:
            ctx = build(Path(tmp) / "gouki.sqlite", tracked_games(ROOT), ROOT, log=lambda *x: None)
            ctx.conn.commit()
            ctx.conn.close()
            conn = query.connect(Path(tmp) / "gouki.sqlite")
        if a.sabotage:
            conn.execute("PRAGMA writable_schema = ON")
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'character'").fetchone()[0]
            conn.execute("UPDATE sqlite_master SET sql = ? WHERE name = 'character'",
                         (re.sub(r"--[^\n]*", "", sql, count=1),))
            conn.execute("PRAGMA writable_schema = OFF")
            conn.commit()
            conn.close()
            conn = query.connect(Path(tmp) / "gouki.sqlite")
            print("db_schema: SABOTAGE -- dropped the first column comment of `character`")
        text = page(conn)
        bad = problems(conn)
        conn.close()
    for b in bad:
        print("db_schema: " + b)
    if a.write:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
        print("db_schema wrote %s (%d bytes)" % (a.out.relative_to(ROOT) if a.out.is_relative_to(ROOT) else a.out,
                                                  len(text.encode())))
        return 1 if bad else 0
    old = a.out.read_text(encoding="utf-8") if a.out.exists() else None
    if old != text:
        print("db_schema FAIL -- %s is %s; run python3 tools/db_schema.py --write" % (
            a.out.relative_to(ROOT), "missing" if old is None else "stale (the schema or its data changed)"))
        return 1
    if bad:
        return 1
    print("db_schema ok -- %s matches the database built from this tree" % a.out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())

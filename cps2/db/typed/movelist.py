"""Move lists and per-move values: what each character can do, with every number's provenance beside it.

  normal_move   one row per normal, command normal and normal throw in games/<id>/frames/*.json, keyed by its
                notation (the wiki's own name for it: 2LP, CL.5HP, 9J.HP, 6MP or 6HP ...). [WIKI seed today]
  move_value    one row per (normal, value): startup, active, recovery, damage, guard, cancel, on-hit / on-block
                advantage ... -- the frames file's cell, its status and its evidence. A cell is taken from the
                row of the interaction that defines it: advantage on hit from the `hit` row, on block from the
                `block` row, everything else from `whiff` (then `hit`, then `block` when the move has no whiff row).
                `value_num` is the number when the cell holds a single number; a multi-hit '3,3' or '6+6' stays
                text in `value_text` with value_num NULL -- never a sum or a guess.
  normal_measured  one row per normal MEASURED on the tick clock (games/<id>/frame-data-measured.json, the pack's
                [frame_data] measured file): per (button, stance, variant) -- startup, active, recovery, advantage,
                hitstun, blockstun, hitstop, guard. A cell the probe could not measure is NULL with its reason in
                `absent` (never 0). [MEASURED, probes/nbneo/frame-data.lua]
  move_measured one row per (seed notation, cell): the measured value the notation maps to BESIDE the wiki seed's
                value and the verdict (agree / disagree / no wiki number / measured absent / not measured). The
                seeds in move_value are never overwritten.
  move_meter    the attempt block's specials (`move`), with their meter cost two ways. DECODED (cost_stocks,
                es_cost_stocks, gate ...): read from each handler's code by tools/meter_costs.py into
                games/<id>/meter-costs.json -- a number for every row, 0 = decoded: spends none. TEXT (es_capable,
                meter_stocks, kind): parsed from the move-priority data's `move` text (tools/attempt_block_wiki.py),
                kept for comparison; it states a cost for only some rows. A game with no meter-costs.json leaves
                the decoded columns NULL (absent, never 0).

The VIEWS prefer the MEASURED value and show both: move_compare's startup/active/recovery/on_hit_adv/on_block_adv
are the measured number where there is one (else the seed), with *_wiki and *_measured beside them. The VIEWS
(move_compare, fastest_normals, special_moves, throw_ranges) are the comparison surface; see SCHEMA.
"""
import json
import re

from . import builder, insert

SCHEMA = """
CREATE TABLE normal_move (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    notation TEXT NOT NULL,             -- the move's name in the source (2LP, CL.5HP, J.HK, 6MP or 6HP ...): the key
    move_group TEXT,                    -- Standing / Crouching / Close / Air Normals, Normal Throws (the source's group)
    stance TEXT, button TEXT, variant TEXT,                 -- the frames file's key fields
    is_throw INTEGER, crouch_only INTEGER,
    interactions TEXT NOT NULL,         -- which rows the file has for it: whiff,hit,block
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, notation));
CREATE TABLE move_value (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, notation TEXT NOT NULL,   -- joins normal_move.notation
    cell TEXT NOT NULL,                 -- startup active recovery on_hit_adv on_block_adv damage_total ...
    value_num INTEGER,                  -- the single number, when the cell is one; NULL for '3,3', text, or absent
    value_text TEXT,                    -- the value exactly as its source wrote it ('3,3', 'H: 10 G: 9', 'mid')
    unit TEXT,                          -- tick | hp | NULL
    from_interaction TEXT NOT NULL,     -- the frames row it came from: whiff | hit | block
    status TEXT,                        -- the file's: 'unmeasured' (a seed the probe has not confirmed) | 'ok' ...
    src TEXT,                           -- the file's: wiki | probe | ...
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, notation, cell));
CREATE TABLE normal_measured (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    button TEXT NOT NULL, stance TEXT NOT NULL,   -- standing | crouching | jumping
    variant TEXT NOT NULL,              -- standing: near | far | one (one animation at every distance); jumping: neutral | back
    kind TEXT NOT NULL,                 -- ground | air
    anim INTEGER,                       -- +0x1C on the move's first tick (its first animation frame, a ROM address)
    distance INTEGER,                   -- P2.x - P1.x the legs ran at (pixels); NULL for air
    startup INTEGER,                    -- first active tick - read tick + 1 (the read tick is 1); whiff leg, no hitstop
    active INTEGER,                     -- ticks with a non-zero attack-box id (anim+0x0A); whiff leg, no hitstop
    active_runs TEXT,                   -- active split where the box id changes ('3,3')
    hits INTEGER,                       -- separate contacts on the hit leg
    recovery INTEGER,                   -- free tick - last active tick (the free tick counts: nothing starts on it)
    on_hit_adv INTEGER, on_block_adv INTEGER,   -- defender free tick - attacker free tick (positive = attacker first)
    hitstun INTEGER, blockstun INTEGER, -- defender: free tick - final contact - hitstop
    hitstun_total INTEGER, blockstun_total INTEGER,   -- defender: free tick - first contact (freezes included)
    hitstop INTEGER,                    -- the defender's +0x5C at the final contact (table 0x0195A2)
    hit_kind TEXT,                      -- hitstun | knockdown | launch (the defender's +0x140)
    guard TEXT,                         -- mid | low | high, from a standing and a crouching guarding leg; NULL = undecided
    guard_standing TEXT, guard_crouching TEXT,  -- each leg's outcome: guarded | hit | whiff
    pushback_strength INTEGER, pushback_ticks INTEGER,   -- the guarding leg's +0x59 and the +0x164 cursor reached
    absent TEXT,                        -- JSON {cell: why it is NULL}
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, button, stance, variant));
CREATE TABLE move_measured (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, notation TEXT NOT NULL,   -- joins normal_move.notation
    cell TEXT NOT NULL,                 -- startup active recovery on_hit_adv on_block_adv
    value_num INTEGER,                  -- the measured number; NULL = absent (see why) or not measured
    wiki_text TEXT,                     -- the seed's value exactly as the wiki wrote it
    verdict TEXT NOT NULL,              -- agree | disagree | no wiki number | measured absent | not measured
    measured_row TEXT,                  -- BUTTON/stance/variant of the normal_measured row it maps to
    why TEXT,                           -- why value_num is NULL, when it is
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, notation, cell));
CREATE TABLE move_meter (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, n INTEGER NOT NULL,       -- joins move.n (with game, char_id)
    name TEXT,                          -- the move text before its meter note; NULL where it says no name is known
    es_capable INTEGER NOT NULL,        -- 1 = the text says "(ES: two buttons + a stock)"
    meter_stocks INTEGER,               -- stocks the text says it needs; NULL = the text states none (not 0)
    kind TEXT NOT NULL,                 -- 'meter move' | 'ES-capable' | 'no meter stated' -- from the TEXT; 'no meter
                                        -- stated' is NOT 'free' (see cost_stocks for the decoded number)
    cost_stocks INTEGER,                -- DECODED: stocks the move as normally input spends; 0 = decoded, spends none.
                                        -- NULL only when the game has no meter-costs.json (not decoded)
    es_cost_stocks INTEGER,             -- DECODED: its ES version's cost; NULL when es_capable_rom = 0 (no ES version)
    es_capable_rom INTEGER,             -- DECODED: 1 = reads the button strength and reaches START_SPECIAL 0x02984C
    gate TEXT,                          -- 'meter check' | 'sequence super' | 'inline' | 'ES via START_SPECIAL' |
                                        -- 'ES only' | 'none'
    gate_addr INTEGER,                  -- the gate routine called (0x02923A / 0x02924C / 0x02918A / 0x02984C), or the
                                        -- handler itself for an inline stock test; NULL for 'none'
    required_stocks INTEGER,            -- DECODED: the fewest stocks the handler accepts with (equals cost_stocks)
    cost_how TEXT,                      -- the decode in words, with addresses
    cost_evidence TEXT,                 -- ROM (the decode); a live confirmation is in the wiki, not here
    cost_source TEXT,                   -- games/<id>/meter-costs.json
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, n));

-- one row per normal: its frame values side by side. The MEASURED value is preferred where there is one (the
-- probe's, games/<id>/frame-data-measured.json); the wiki seed and the measured value are both shown beside it.
CREATE VIEW move_compare AS
SELECT nm.game, nm.char_id, ch.name, nm.notation, nm.move_group, nm.stance, nm.button,
  coalesce(max(CASE WHEN m.cell = 'startup' THEN m.value_num END),
           max(CASE WHEN v.cell = 'startup' THEN v.value_num END)) AS startup,
  coalesce(max(CASE WHEN m.cell = 'active' THEN CAST(m.value_num AS TEXT) END),
           max(CASE WHEN v.cell = 'active' THEN v.value_text END)) AS active,
  coalesce(max(CASE WHEN m.cell = 'recovery' THEN m.value_num END),
           max(CASE WHEN v.cell = 'recovery' THEN v.value_num END)) AS recovery,
  coalesce(max(CASE WHEN m.cell = 'on_hit_adv' THEN m.value_num END),
           max(CASE WHEN v.cell = 'on_hit_adv' THEN v.value_num END)) AS on_hit_adv,
  coalesce(max(CASE WHEN m.cell = 'on_block_adv' THEN m.value_num END),
           max(CASE WHEN v.cell = 'on_block_adv' THEN v.value_num END)) AS on_block_adv,
  max(CASE WHEN v.cell = 'damage_total' THEN v.value_text END) AS damage,
  max(CASE WHEN v.cell = 'guard' THEN v.value_text END) AS guard,
  max(CASE WHEN v.cell = 'cancellable' THEN v.value_text END) AS cancellable,
  max(CASE WHEN v.cell = 'invuln' THEN v.value_text END) AS invuln,
  CASE WHEN max(CASE WHEN m.cell = 'startup' THEN m.value_num END) IS NOT NULL THEN 'MEASURED'
       ELSE max(CASE WHEN v.cell = 'startup' THEN v.evidence || ' ' || v.status END) END AS startup_evidence,
  CASE WHEN max(CASE WHEN m.cell = 'recovery' THEN m.value_num END) IS NOT NULL THEN 'MEASURED'
       ELSE max(CASE WHEN v.cell = 'recovery' THEN v.evidence || ' ' || v.status END) END AS recovery_evidence,
  CASE WHEN max(CASE WHEN m.cell = 'on_hit_adv' THEN m.value_num END) IS NOT NULL THEN 'MEASURED'
       ELSE max(CASE WHEN v.cell = 'on_hit_adv' THEN v.evidence || ' ' || v.status END) END AS on_hit_adv_evidence,
  CASE WHEN max(CASE WHEN m.cell = 'on_block_adv' THEN m.value_num END) IS NOT NULL THEN 'MEASURED'
       ELSE max(CASE WHEN v.cell = 'on_block_adv' THEN v.evidence || ' ' || v.status END) END AS on_block_adv_evidence,
  max(CASE WHEN v.cell = 'startup' THEN v.value_num END) AS startup_wiki,
  max(CASE WHEN m.cell = 'startup' THEN m.value_num END) AS startup_measured,
  max(CASE WHEN v.cell = 'active' THEN v.value_text END) AS active_wiki,
  max(CASE WHEN m.cell = 'active' THEN m.value_num END) AS active_measured,
  max(CASE WHEN v.cell = 'recovery' THEN v.value_num END) AS recovery_wiki,
  max(CASE WHEN m.cell = 'recovery' THEN m.value_num END) AS recovery_measured,
  max(CASE WHEN v.cell = 'on_hit_adv' THEN v.value_num END) AS on_hit_adv_wiki,
  max(CASE WHEN m.cell = 'on_hit_adv' THEN m.value_num END) AS on_hit_adv_measured,
  max(CASE WHEN v.cell = 'on_block_adv' THEN v.value_num END) AS on_block_adv_wiki,
  max(CASE WHEN m.cell = 'on_block_adv' THEN m.value_num END) AS on_block_adv_measured,
  (SELECT group_concat(x.cell || ':' || x.verdict, ' ') FROM move_measured x WHERE x.game = nm.game
     AND x.char_id = nm.char_id AND x.notation = nm.notation AND x.verdict = 'disagree') AS disagreements,
  nm.source_path
FROM normal_move nm
JOIN character ch ON ch.game = nm.game AND ch.char_id = nm.char_id
LEFT JOIN move_value v ON v.game = nm.game AND v.char_id = nm.char_id AND v.notation = nm.notation
LEFT JOIN move_measured m ON m.game = nm.game AND m.char_id = nm.char_id AND m.notation = nm.notation
  AND m.cell = v.cell
GROUP BY nm.game, nm.char_id, nm.notation;

-- each character's fastest normal(s) by startup, throws left out (ties kept)
CREATE VIEW fastest_normals AS
SELECT mc.game, mc.char_id, mc.name, mc.notation, mc.startup, mc.startup_evidence FROM move_compare mc
JOIN normal_move nm ON nm.game = mc.game AND nm.char_id = mc.char_id AND nm.notation = mc.notation
WHERE mc.startup IS NOT NULL AND coalesce(nm.is_throw, 0) = 0
  AND mc.startup = (SELECT min(x.startup) FROM move_compare x
                    JOIN normal_move y ON y.game = x.game AND y.char_id = x.char_id AND y.notation = x.notation
                    WHERE x.game = mc.game AND x.char_id = mc.char_id AND coalesce(y.is_throw, 0) = 0);

-- the attempt block's specials with their handler and meter cost (decoded; the text-parsed columns beside it)
CREATE VIEW special_moves AS
SELECT m.game, m.char_id, ch.name, m.n AS priority, m.input, mm.name AS move, mm.cost_stocks, mm.es_cost_stocks,
       mm.gate, mm.kind, mm.es_capable, mm.meter_stocks, printf('0x%06X', m.handler) AS handler, l.label AS handler_label, m.refused, m.evidence, m.source_path
FROM move m
JOIN character ch ON ch.game = m.game AND ch.char_id = m.char_id
LEFT JOIN move_meter mm ON mm.game = m.game AND mm.char_id = m.char_id AND mm.n = m.n
LEFT JOIN label l ON l.game = m.game AND l.addr = m.handler;

-- throw range, thrower vs defender, measured and checked against the ROM's boxes
CREATE VIEW throw_ranges AS
SELECT te.game, te.thrower_id, t.name AS thrower, te.defender_id, d.name AS defender, te.mode, i.input,
       te.gap_throws, te.gap_no_throw, te.box_id, te.rom_agrees, te.evidence, te.interaction_id
FROM throw_edge te
LEFT JOIN character t ON t.game = te.game AND t.char_id = te.thrower_id
LEFT JOIN character d ON d.game = te.game AND d.char_id = te.defender_id
LEFT JOIN interaction i ON i.game = te.game AND i.id = te.interaction_id;
"""
TABLES = ("normal_move", "move_value", "normal_measured", "move_measured", "move_meter")

ORDER = ("whiff", "hit", "block")
FROM = {"on_hit_adv": ("hit",), "on_block_adv": ("block",)}
_NUM = re.compile(r"^-?\d+$")


def _ev(cell):
    if cell.get("status") == "measured" or cell.get("src") in ("probe", "tour", "nb.tour"):
        return "MEASURED"
    return {"wiki": "WIKI", "derived": "WIKI", "phobos": "SOURCE", "rom": "ROM"}.get(cell.get("src"), "OPEN")


def value(cell):
    """(value_num, value_text): the number only when the cell is one number; the text as written otherwise."""
    t = cell.get("t")
    wiki = ((cell.get("cross") or {}).get("wiki") or {}).get("v")
    if isinstance(t, bool):
        return None, ("yes" if t else "no")
    if isinstance(t, int):
        return t, str(t)
    if isinstance(t, str):
        return (int(t) if _NUM.match(t.strip()) else None), t
    if wiki is not None:                                   # t absent / null: keep what the source wrote, no number
        w = str(wiki).strip()
        return (int(w) if _NUM.match(w) else None), w
    return None, None


def meter_text(text):
    """(name, es_capable, meter_stocks) from a move-priority `move` string."""
    es = "(ES: two buttons + a stock)" in text
    m = re.search(r"needs (a|\d+) meter stocks?", text)
    stocks = None if not m else (1 if m.group(1) == "a" else int(m.group(1)))
    name = re.split(r" \(ES: | — needs ", text)[0].strip()
    return (None if name == "(no name in phobos)" else name), es, stocks


@builder("movelist", SCHEMA, TABLES, order=45)
def build(conn, pack, ctx):
    g = pack.id
    moves, values = [], []
    for path, doc in ctx.docs("games/%s/frames/%%.json" % g):
        by = {}
        for r in doc["rows"]:
            note = (r.get("source") or {}).get("wiki_move")
            if note is None:
                continue
            by.setdefault(note, []).append(r)
        cid = doc["character_id"]
        for note, rows in by.items():
            k, flags, src = rows[0]["key"], rows[0].get("flags") or {}, rows[0].get("source") or {}
            inter = {r["key"].get("interaction"): r for r in rows}
            moves.append({"game": g, "char_id": cid, "notation": note, "move_group": src.get("wiki_group"),
                          "stance": k.get("stance"), "button": k.get("button"), "variant": k.get("variant"),
                          "is_throw": None if "is_throw" not in flags else int(flags["is_throw"]),
                          "crouch_only": None if "crouch_only" not in flags else int(flags["crouch_only"]),
                          "interactions": ",".join(i for i in ORDER if i in inter),
                          "evidence": "WIKI" if all((r.get("_prov") or {}).get("src") == "wiki" for r in rows)
                          else "MEASURED", "source_path": path})
            cells = sorted({c for r in rows for c in r.get("cells", {})})
            for c in cells:
                pick = next((i for i in FROM.get(c, ORDER) if i in inter and c in inter[i].get("cells", {})), None)
                if pick is None:
                    continue
                cell = inter[pick]["cells"][c]
                num, text = value(cell)
                values.append({"game": g, "char_id": cid, "notation": note, "cell": c, "value_num": num,
                               "value_text": text, "unit": cell.get("unit"), "from_interaction": pick,
                               "status": cell.get("status"), "src": cell.get("src"), "evidence": _ev(cell),
                               "source_path": path})
    insert(conn, "normal_move", moves)
    insert(conn, "move_value", values)

    # MEASURED frame data (probes/nbneo/frame-data.lua -> tools/vsav_frame_data.py), beside the seeds, never over them
    mpath = pack.opt("frame_data.measured")
    mdoc = ctx.doc(mpath) if mpath else None
    if mdoc:
        nrows = []
        for r in mdoc["rows"]:
            pb = r.get("pushback") or {}
            nrows.append({"game": g, "char_id": r["char_id"], "button": r["button"], "stance": r["stance"],
                          "variant": r["variant"], "kind": r["kind"],
                          "anim": int(r["anim"], 16) if r.get("anim") else None, "distance": r.get("distance"),
                          **{c: r.get(c) for c in ("startup", "active", "active_runs", "hits", "recovery",
                                                   "on_hit_adv", "on_block_adv", "hitstun", "blockstun",
                                                   "hitstun_total", "blockstun_total", "hitstop", "hit_kind",
                                                   "guard", "guard_standing", "guard_crouching")},
                          "pushback_strength": pb.get("strength_59"), "pushback_ticks": pb.get("cursor_164"),
                          "absent": json.dumps(r.get("absent") or {}, sort_keys=True),
                          "evidence": "MEASURED", "source_path": mpath})
        insert(conn, "normal_measured", nrows)
        known_notes = {(m["char_id"], m["notation"]) for m in moves}
        mrows = []
        for o in mdoc["comparison"]:
            if (o["char_id"], o["notation"]) not in known_notes:
                ctx.problems.append("%s: %s compares %r (char %d), not a notation of the frames files"
                                    % (g, mpath, o["notation"], o["char_id"]))
                continue
            mrows.append({"game": g, "char_id": o["char_id"], "notation": o["notation"], "cell": o["cell"],
                          "value_num": o["measured"], "wiki_text": o["wiki"], "verdict": o["verdict"],
                          "measured_row": o["measured_row"], "why": o["why"],
                          "evidence": "MEASURED" if o["measured_row"] else "OPEN", "source_path": mpath})
        insert(conn, "move_measured", mrows)

    cpath = "games/%s/meter-costs.json" % g
    costs = {(r["char_id"], r["n"]): r for r in ((ctx.doc(cpath) or {}).get("rows") or [])}
    meter = []
    for cid, n, text, path, handler in conn.execute("SELECT char_id, n, move, source_path, handler FROM move "
                                                    "WHERE game = ? ORDER BY char_id, n", (g,)):
        name, es, stocks = meter_text(text or "")
        kind = "meter move" if stocks else ("ES-capable" if es else "no meter stated")
        row = {"game": g, "char_id": cid, "n": n, "name": name, "es_capable": int(es),
               "meter_stocks": stocks, "kind": kind, "evidence": "ROM", "source_path": path}
        row.update(dict.fromkeys(("cost_stocks", "es_cost_stocks", "es_capable_rom", "gate", "gate_addr",
                                  "required_stocks", "cost_how", "cost_evidence", "cost_source")))   # absent = NULL
        c = costs.get((cid, n))
        if c is not None and int(c["handler"], 16) != handler:
            ctx.problems.append("%s: %s row (0x%02X, #%d) is handler %s, the move table says 0x%06X -- regenerate it"
                                % (g, cpath, cid, n, c["handler"], handler))
            c = None
        if c is not None:
            row.update({"cost_stocks": c["cost_stocks"], "es_cost_stocks": c["es_cost_stocks"],
                        "es_capable_rom": int(c["es_cost_stocks"] is not None), "gate": c["gate"],
                        "gate_addr": None if c["gate_addr"] is None else int(c["gate_addr"], 16),
                        "required_stocks": c["required_stocks"], "cost_how": c["how"],
                        "cost_evidence": c["evidence"], "cost_source": cpath})
        meter.append(row)
    insert(conn, "move_meter", meter)

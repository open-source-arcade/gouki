"""Hit and block, as they happen: the event order when an attack connects, and which bytes tell hit stun from block
stun -- typed from the two MEASURED census logs (wiki "VSAV Frame Data -- Measured at Normal Speed").

  hit_leg         one row per leg of probes/nbneo/hit-order.lua (hit / block / airblock): contact tick, the press,
                  each player's free write
  hit_event       every EXEC (routine ran) and WRITE (field written, with the writing PC and value) of those legs, in
                  the order they happened; t counts MainGameLoop tops from the tick the defender first shows +0x05 = 2
                  (t = -1 is the tick the collision registered the hit); `ord` keeps the within-tick order
  stun_scenario   probes/nbneo/hitstun-field.lua scenarios: hit / block stun ticks, guard-initialiser ticks
  stun_tick       per stun tick the defender's fields (+0x05 +0x06 +0x07 +0x140 +0x54 +0x59 +0x5C +0x164 +0x165
                  +0x158 +0x1AB +0x144) and the ground-truth label (block = the guard initialiser 0x02393A ran)
  stun_candidate  each candidate byte against "non-zero on every hit tick, zero on every block tick"
  stun_write      the writers of +0x144 / +0x10B per scenario: tick, field, PC, value

Rows are copied from the census bytes held in layer 0 (`file`), never re-measured here, so they carry MEASURED and
the census path. The conclusions (block stun = +0x05 == 2 and +0x140 in {0x02, 0x12}, +0x54 = 0xFF on the contact
tick; +0x144 the one separating byte) are checked as known answers in cps2/db/known.py, against these rows.

  -- which field separates hit stun from block stun
  SELECT printf('0x%03X', field), verdict FROM stun_candidate WHERE verdict = 'SEPARATES';
  -- what happened, in order, on the hit leg at the contact tick
  SELECT t, ord, kind, player, label, printf('0x%06X', pc), value FROM hit_event
    WHERE game = 'vsav' AND leg = 'hit' AND t BETWEEN -1 AND 0 ORDER BY t, ord;
"""
from . import builder, insert

HIT_ORDER = "games/%s/sources/hit-order-census.txt"
HIT_FIELD = "games/%s/sources/hitstun-field-census.txt"

SCHEMA = """
CREATE TABLE hit_leg (
    game TEXT NOT NULL, leg TEXT NOT NULL, contact_tick INTEGER, press_from INTEGER,
    p1_free_write INTEGER, p2_free_write INTEGER, ticks INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, leg));
CREATE TABLE hit_event (
    game TEXT NOT NULL, leg TEXT NOT NULL, t INTEGER NOT NULL, ord INTEGER NOT NULL,
    kind TEXT NOT NULL,                 -- EXEC (a routine ran) | WRITE (a field was written)
    player TEXT,                        -- P1 | P2 | NULL for a machine-wide routine
    label TEXT NOT NULL,                -- the routine or field as the probe names it (e.g. '+0x5C', 'collision (step 12)')
    pc INTEGER NOT NULL,                -- the routine's address, or the WRITING instruction's
    value TEXT,                         -- WRITE only: the value written, hex as logged
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, leg, t, ord));
CREATE INDEX hit_event_label ON hit_event (game, label);
CREATE TABLE stun_scenario (
    game TEXT NOT NULL, scenario TEXT NOT NULL, hit_ticks INTEGER, block_ticks INTEGER, guard_init_ticks TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, scenario));
CREATE TABLE stun_tick (
    game TEXT NOT NULL, scenario TEXT NOT NULL, tick INTEGER NOT NULL,
    label TEXT,                         -- hit | block | '-' (the probe's ground truth)
    guard_init INTEGER NOT NULL,        -- 1 when the guard initialiser 0x02393A ran this tick
    f005 INTEGER, f006 INTEGER, f007 INTEGER, f140 INTEGER, f054 INTEGER, f059 INTEGER, f05c INTEGER,
    f164 INTEGER, f165 INTEGER, f158 INTEGER, f1ab INTEGER, f144 INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, scenario, tick));
CREATE TABLE stun_candidate (
    game TEXT NOT NULL, field INTEGER NOT NULL, hit_ticks_zero INTEGER NOT NULL, block_ticks_nonzero INTEGER NOT NULL,
    verdict TEXT NOT NULL,              -- SEPARATES | fails
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, field));
CREATE TABLE stun_write (
    game TEXT NOT NULL, scenario TEXT NOT NULL, ord INTEGER NOT NULL, tick INTEGER NOT NULL, field INTEGER NOT NULL,
    pc INTEGER NOT NULL, value INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, scenario, ord));
"""
TABLES = ("hit_leg", "hit_event", "stun_scenario", "stun_tick", "stun_candidate", "stun_write")
TICK_COLS = ("f005", "f006", "f007", "f140", "f054", "f059", "f05c", "f164", "f165", "f158", "f1ab", "f144")


def _lines(conn, path, tag):
    r = conn.execute("SELECT bytes FROM file WHERE path = ?", (path,)).fetchone()
    if not r or r[0] is None:
        return None
    out = []
    for line in r[0].decode("utf-8", "replace").splitlines():
        if line.startswith(tag):
            out.append(line[len(tag):].strip())
    return out


def _int_or_none(s):
    return None if s in (None, "nil", "") else int(s)


@builder("hit-events", SCHEMA, TABLES, order=60)
def build(conn, pack, ctx):
    g = pack.id
    src = HIT_ORDER % g
    lines = _lines(conn, src, "ho|")
    if lines is not None:
        legs, events, ords = [], [], {}
        for ln in lines:
            p = ln.split()
            if not p or p[0] == "done":
                continue
            if p[0] == "leg":
                kv = dict(x.split("=", 1) for x in p[2:])
                legs.append({"game": g, "leg": p[1], "contact_tick": _int_or_none(kv.get("contact_tick")),
                             "press_from": _int_or_none(kv.get("press_from")),
                             "p1_free_write": _int_or_none(kv.get("P1_free_write")),
                             "p2_free_write": _int_or_none(kv.get("P2_free_write")),
                             "ticks": _int_or_none(kv.get("ticks")), "evidence": "MEASURED", "source_path": src})
                continue
            # "<leg> t=<n> EXEC|WRITE <P1|P2|-> <label ...> pc=<hex> [<value>]"
            leg, t, kind, who = p[0], int(p[1][2:]), p[2], p[3]
            pcx = next(i for i, x in enumerate(p) if x.startswith("pc="))
            label = " ".join(p[4:pcx])
            value = p[pcx + 1] if kind == "WRITE" and len(p) > pcx + 1 else None
            k = (leg, t)
            ords[k] = ords.get(k, -1) + 1
            events.append({"game": g, "leg": leg, "t": t, "ord": ords[k], "kind": kind,
                           "player": None if who == "-" else who, "label": label, "pc": int(p[pcx][3:], 16),
                           "value": value, "evidence": "MEASURED", "source_path": src})
        insert(conn, "hit_leg", legs)
        insert(conn, "hit_event", events)

    src = HIT_FIELD % g
    lines = _lines(conn, src, "hs|")
    if lines is None:
        return
    scen, ticks, cands, writes, cols = [], [], [], [], None
    for ln in lines:
        p = ln.split()
        if not p:
            continue
        if p[0] == "cols":
            cols = ["f" + c.lower() for c in p[1:]]
            if tuple(cols) != TICK_COLS:
                ctx.problems.append("%s: tick columns %s, expected %s" % (src, cols, TICK_COLS))
        elif p[0] == "scenario":
            kv = dict(x.split("=", 1) for x in p[2:])
            scen.append({"game": g, "scenario": p[1], "hit_ticks": int(kv["hit_ticks"]),
                         "block_ticks": int(kv["block_ticks"]), "guard_init_ticks": kv.get("guard_init_ticks") or None,
                         "evidence": "MEASURED", "source_path": src})
        elif p[0] == "tick":
            vals = p[4:4 + len(TICK_COLS)]
            row = {"game": g, "scenario": p[1], "tick": int(p[2]), "label": p[3],
                   "guard_init": int(len(p) > 4 + len(TICK_COLS) and p[-1] == "G")}
            row.update({c: int(v, 16) for c, v in zip(TICK_COLS, vals)})
            row.update({"evidence": "MEASURED", "source_path": src})
            ticks.append(row)
        elif p[0] == "candidate":
            kv = dict(x.split("=", 1) for x in p[2:4])
            cands.append({"game": g, "field": int(p[1], 16), "hit_ticks_zero": int(kv["hit_ticks_zero"]),
                          "block_ticks_nonzero": int(kv["block_ticks_nonzero"]), "verdict": p[4],
                          "evidence": "MEASURED", "source_path": src})
        elif p[0] == "writes":
            for i, w in enumerate(p[2:]):
                parts = w.split(":")
                writes.append({"game": g, "scenario": p[1], "ord": i, "tick": int(parts[0]), "field": int(parts[1], 16),
                               "pc": int(parts[2], 16), "value": int(parts[3], 16) if len(parts) > 3 else None,
                               "evidence": "MEASURED", "source_path": src})
    insert(conn, "stun_scenario", scen)
    insert(conn, "stun_tick", ticks)
    insert(conn, "stun_candidate", cands)
    insert(conn, "stun_write", writes)

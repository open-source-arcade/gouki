"""interaction, throw_edge, input_rule: the interaction dictionary, from its PYTHON source.

games/<id>/interactions/*.lua is GENERATED from tools/interaction_dictionary.py, so the records are taken from that
module's families() -- importing it has no side effects (module level is constants and imports of throw_reach /
vsav_names, which are constants too); families() reads the ROM's box tables and REFUSES any record whose ROM edge
differs from the measured one, so every row here is an agreed edge. The dictionary belongs to the game whose
directory it writes into (its OUT path), so no game id is written here.

  interaction  one row per record: id (string key), family, who, input, edge, whole record JSON
  throw_edge   the throw-range records' boundary pair: the last gap that throws and the first that does not
  input_rule   the measured input-timing rules (INPUT_RULES)
"""
import json

from . import builder, evidence_from, insert

SCHEMA = """
CREATE TABLE interaction (
    game TEXT NOT NULL, id TEXT NOT NULL, family TEXT NOT NULL, claim TEXT, thrower_id INTEGER, defender_id INTEGER,
    input TEXT, input_kind TEXT, fixture TEXT, edge TEXT, measured_gap INTEGER, record TEXT NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, id));
CREATE TABLE throw_edge (
    game TEXT NOT NULL, interaction_id TEXT NOT NULL, thrower_id INTEGER NOT NULL, defender_id INTEGER NOT NULL,
    mode TEXT NOT NULL, box_id INTEGER, defender_push_box INTEGER, edge TEXT NOT NULL,
    gap_throws INTEGER NOT NULL, gap_no_throw INTEGER NOT NULL, measured_gap INTEGER, rom_agrees INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, interaction_id));
CREATE TABLE input_rule (
    game TEXT NOT NULL, id TEXT NOT NULL, rule TEXT NOT NULL, evidence_as_written TEXT, where_learned TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, id));
"""
SOURCE = "tools/interaction_dictionary.py"


@builder("interactions", SCHEMA, ("interaction", "throw_edge", "input_rule"), order=50)
def build(conn, pack, ctx):
    from tools import interaction_dictionary as ID
    if ID.OUT.parent.name != pack.id:
        return
    fams = ID.families()
    rows, edges = [], []
    for fam, recs in fams.items():
        if fam == "input-rules":
            insert(conn, "input_rule", [{
                "game": pack.id, "id": r["id"], "rule": r["rule"], "evidence_as_written": r.get("evidence"),
                "where_learned": r.get("where"), "evidence": evidence_from(r.get("evidence"), "OPEN"),
                "source_path": SOURCE} for r in recs])
            continue
        for r in recs:
            ev = r.get("evidence", {})
            level = evidence_from(ev.get("kind"), "OPEN")
            rows.append({"game": pack.id, "id": r["id"], "family": r["family"], "claim": r.get("claim"),
                         "thrower_id": r.get("thrower_id"), "defender_id": r.get("defender_id"),
                         "input": r.get("input"), "input_kind": r.get("input_kind"), "fixture": r.get("fixture"),
                         "edge": r.get("edge"), "measured_gap": r.get("measured_gap"),
                         "record": json.dumps(r, ensure_ascii=False), "evidence": level, "source_path": SOURCE})
            if fam == "throw-range":
                legs = {leg["expected"]: leg["gap"] for leg in r["legs"]}
                edges.append({"game": pack.id, "interaction_id": r["id"], "thrower_id": r["thrower_id"],
                              "defender_id": r["defender_id"], "mode": ev.get("mode"),
                              "box_id": r["witness"]["trigger"].get("d0"),
                              "defender_push_box": r["witness"].get("defender_push_box"), "edge": r["edge"],
                              "gap_throws": legs["throws"], "gap_no_throw": legs["no throw"],
                              "measured_gap": r.get("measured_gap"),
                              "rom_agrees": None if ev.get("rom_agrees") is None else int(ev["rom_agrees"]),
                              "evidence": level, "source_path": SOURCE})
    insert(conn, "interaction", rows)
    insert(conn, "throw_edge", edges)

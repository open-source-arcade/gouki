"""frame_data: games/<id>/frames/*.json, one row per (row, cell) -- startup, active, recovery, advantage, ...

Every cell keeps its own status and provenance: a wiki seed is evidence WIKI (and `status` 'unmeasured' says the
probe has not confirmed it), a probe measurement MEASURED. `t` is the value as the file holds it (JSON: a number,
a string such as "H: 9 G: 8", or a boolean). The row's key fields are columns; flags/source/_prov stay JSON.
"""
import json

from . import builder, insert

SCHEMA = """
CREATE TABLE frame_data (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, row_no INTEGER NOT NULL, cell TEXT NOT NULL,
    stance TEXT, button TEXT, variant TEXT, interaction TEXT, spacing TEXT, defender_id INTEGER,
    status TEXT, t TEXT, unit TEXT, instrument TEXT, src TEXT, conf TEXT, note TEXT, cross_check TEXT,
    flags TEXT, row_source TEXT, prov TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, row_no, cell));
"""


def _ev(cell):
    if cell.get("status") == "measured" or cell.get("src") in ("probe", "tour", "nb.tour"):
        return "MEASURED"
    return {"wiki": "WIKI", "derived": "WIKI", "phobos": "SOURCE", "rom": "ROM"}.get(cell.get("src"), "OPEN")


@builder("frame_data", SCHEMA, ("frame_data",), order=60)
def build(conn, pack, ctx):
    rows = []
    for path, doc in ctx.docs("games/%s/frames/%%.json" % pack.id):
        for i, r in enumerate(doc["rows"]):
            k = r.get("key", {})
            for name, c in r.get("cells", {}).items():
                rows.append({"game": pack.id, "char_id": doc["character_id"], "row_no": i, "cell": name,
                             "stance": k.get("stance"), "button": k.get("button"), "variant": k.get("variant"),
                             "interaction": k.get("interaction"), "spacing": k.get("spacing"),
                             "defender_id": k.get("defender_id"), "status": c.get("status"),
                             "t": json.dumps(c.get("t"), ensure_ascii=False) if "t" in c else None,
                             "unit": c.get("unit"), "instrument": c.get("instrument"), "src": c.get("src"),
                             "conf": c.get("conf"), "note": c.get("note"),
                             "cross_check": json.dumps(c["cross"], ensure_ascii=False) if "cross" in c else None,
                             "flags": json.dumps(r.get("flags"), ensure_ascii=False),
                             "row_source": json.dumps(r.get("source"), ensure_ascii=False),
                             "prov": json.dumps(r.get("_prov"), ensure_ascii=False),
                             "evidence": _ev(c), "source_path": path})
    insert(conn, "frame_data", rows)

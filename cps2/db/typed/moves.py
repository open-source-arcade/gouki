"""move: each character's special moves in the order the game checks them (the attempt block), one row per entry.

Source: the move-priority DATA tiddlers ($:/gouki/move-priority/data/<slug>, JSON bodies, generated from the ROM
by tools/attempt_block_wiki.py), selected for this game by their `gouki-game` field = the pack's wiki tag.
`record` keeps the whole entry as JSON, so a key this table has no column for is still here.
"""
import json

from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE move (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, n INTEGER NOT NULL, input TEXT, keys TEXT, move TEXT,
    handler INTEGER, refused TEXT, resume TEXT, record TEXT NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, n));
"""
PREFIX = "$:/gouki/move-priority/data/"


@builder("moves", SCHEMA, ("move",), order=40)
def build(conn, pack, ctx):
    tag = pack.opt("wiki.tag")
    if not tag:
        return
    rows = []
    q = "SELECT t.path, t.fields, d.json FROM tiddler t JOIN doc d ON d.path = t.path WHERE t.title LIKE ? ORDER BY t.path"
    for path, fields, body in conn.execute(q, (PREFIX + "%",)):
        f = json.loads(fields)
        if tag not in f.get("gouki-game", "").split():
            continue
        cid = hexint(f["char-id"])
        for r in json.loads(body)["rows"]:
            rows.append({"game": pack.id, "char_id": cid, "n": r["n"], "input": r.get("input"), "keys": r.get("keys"),
                         "move": r.get("move"), "handler": hexint(r.get("handler")), "refused": r.get("refused"),
                         "resume": None if r.get("resume") is None else str(r["resume"]),
                         "record": json.dumps(r, ensure_ascii=False), "evidence": "ROM", "source_path": path})
    insert(conn, "move", rows)

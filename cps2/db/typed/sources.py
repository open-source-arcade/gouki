"""Imported sources: community tweets, hand ROM labels, and human answers.

  tweet         games/<id>/sources/*tweets*.json      a community source, quoted -- evidence SOURCE
  label         games/<id>/<rom.set>-labels.json      hand labels on ROM addresses -- evidence ANNOTATION
  human_answer  games/<id>/sources/human-*.json       one row per task; the answer columns NULL when unanswered.
                The answerer's e-mail (`answered_by`) is deliberately NOT a column: personal data stays in layer 0
                only. The stimulus images (base64 PNGs) stay in layer 1.
"""
import json

from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE tweet (
    game TEXT NOT NULL, status_id TEXT NOT NULL, url TEXT, handle TEXT, date TEXT, text TEXT, notes TEXT,
    media TEXT, found_in TEXT, record TEXT NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, status_id));
CREATE TABLE label (
    game TEXT NOT NULL, addr INTEGER NOT NULL, label TEXT, comment TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, addr));
CREATE TABLE human_answer (
    game TEXT NOT NULL, task_id TEXT NOT NULL, topic TEXT, task_kind TEXT, prompt TEXT, candidates TEXT,
    priority INTEGER, status TEXT, value TEXT, confidence TEXT, answered_at TEXT, note TEXT,
    evidence_hash TEXT, shown_hash TEXT, generated_by TEXT, generated_at TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, task_id));
"""


def _j(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


@builder("sources", SCHEMA, ("tweet", "label", "human_answer"), order=70)
def build(conn, pack, ctx):
    g = pack.id
    rows = []
    for path, doc in ctx.docs("games/%s/sources/%%tweets%%.json" % g):
        for t in doc:
            rows.append({"game": g, "status_id": t["status_id"], "url": t.get("url"), "handle": t.get("handle"),
                         "date": t.get("date"), "text": t.get("text"), "notes": t.get("notes"),
                         "media": _j(t.get("media")), "found_in": _j(t.get("found_in")),
                         "record": _j(t), "evidence": "SOURCE", "source_path": path})
    insert(conn, "tweet", rows)

    rom_set = pack.opt("rom.set")
    if rom_set:
        path = "games/%s/%s-labels.json" % (g, rom_set)
        doc = ctx.doc(path)
        if doc:
            insert(conn, "label", [{"game": g, "addr": hexint(a), "label": e.get("label"), "comment": e.get("comment"),
                                    "evidence": "ANNOTATION", "source_path": path} for a, e in doc.items()])

    rows = []
    for path, doc in ctx.docs("games/%s/sources/human-%%.json" % g):
        for t in doc.get("tasks", []):
            a = t.get("answer") or {}
            rows.append({"game": g, "task_id": t["id"], "topic": doc.get("_topic"), "task_kind": t.get("task_kind"),
                         "prompt": t.get("prompt"), "candidates": _j(t.get("candidates")),
                         "priority": t.get("priority"), "status": t.get("status"), "value": a.get("value"),
                         "confidence": a.get("confidence"), "answered_at": a.get("answered_at"),
                         "note": a.get("note"), "evidence_hash": t.get("evidence_hash"),
                         "shown_hash": a.get("shown_hash"), "generated_by": t.get("generated_by"),
                         "generated_at": t.get("generated_at"),
                         "evidence": "OBSERVED" if a else "OPEN", "source_path": path})
    insert(conn, "human_answer", rows)

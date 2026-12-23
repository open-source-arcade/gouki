"""json and toml: whole documents into layer-1 `doc`, queryable with SQLite's JSON functions (json_extract,
json_each, json_tree) without a schema per file.

LOSSLESS AS DATA. JSON is stored as json.dumps(json.loads(file)): key order kept, every value equal (the round trip
checks json.loads(doc) == json.loads(file)); hex STRINGS stay strings exactly as written. Formatting (indentation,
the hand-aligned _engine-vsavj.json) is not data and lives in layer 0's bytes. A duplicate key -- which json.loads
would silently collapse -- is reported as a doc_problem.

TOML via tomllib: a hex INTEGER literal (0x382) becomes a number here; the literal as written, and every comment,
is in layer 0. Dates become ISO strings.
"""
import datetime
import json
import tomllib

from . import importer


def _pairs(path, problems):
    def hook(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                problems.append("%s: duplicate JSON key %r (json.loads keeps the last)" % (path, k))
            out[k] = v
        return out
    return hook


def load_json(data: bytes, path: str = "", problems=None):
    problems = problems if problems is not None else []

    def const(name):
        problems.append("%s: non-standard JSON constant %s" % (path, name))
        return float(name.replace("Infinity", "inf"))
    return json.loads(data.decode("utf-8"), object_pairs_hook=_pairs(path, problems), parse_constant=const)


def toml_plain(v):
    """tomllib's result as JSON-able data (dates and times -> ISO strings)."""
    if isinstance(v, dict):
        return {k: toml_plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [toml_plain(x) for x in v]
    if isinstance(v, (datetime.date, datetime.time, datetime.datetime)):
        return v.isoformat()
    return v


def _store(ctx, name, path, fmt, obj, problems):
    ctx.conn.execute("INSERT INTO doc VALUES (?,?,?)", (path, fmt, json.dumps(obj, ensure_ascii=False)))
    for pr in problems:
        ctx.conn.execute("INSERT INTO doc_problem VALUES (?,?,?)", (path, name, pr))
        ctx.problems.append(pr)


@importer("json", claims=lambda p, m: p.endswith(".json"), order=10)
def run_json(ctx, paths):
    for p in paths:
        problems = []
        try:
            obj = load_json(ctx.data[p], p, problems)
        except ValueError as e:
            ctx.conn.execute("INSERT INTO doc_problem VALUES (?,?,?)", (p, "json", "unparseable: %s" % e))
            ctx.problems.append("%s: unparseable JSON (%s) -- kept as layer-0 bytes only" % (p, e))
            continue
        _store(ctx, "json", p, "json", obj, problems)


@importer("toml", claims=lambda p, m: p.endswith(".toml"), order=10)
def run_toml(ctx, paths):
    for p in paths:
        try:
            obj = toml_plain(tomllib.loads(ctx.data[p].decode("utf-8")))
        except (ValueError, tomllib.TOMLDecodeError) as e:
            ctx.conn.execute("INSERT INTO doc_problem VALUES (?,?,?)", (p, "toml", "unparseable: %s" % e))
            ctx.problems.append("%s: unparseable TOML (%s) -- kept as layer-0 bytes only" % (p, e))
            continue
        _store(ctx, "toml", p, "toml", obj, [])

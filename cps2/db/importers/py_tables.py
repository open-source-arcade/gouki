"""py-tables: literal tables inside Python tools, read with `ast` -- NEVER by importing the module.

Several tools do real work at import time (tools/attempt-table.py reads ROM images and parses sys.argv at module
level), so importing them to read a table would run them. Instead every module-level UPPER_CASE assignment, and
every UPPER_CASE attribute of a module-level class (tools/vsav_names.py's PLAYER, ROUTINE, ...), is evaluated by a
small literal evaluator: constants, containers, arithmetic, names defined earlier in the same file, attributes of
those classes, and names imported from another tracked first-party module (evaluated the same way). Anything else
(a call, a comprehension, a Path) is NOT guessed: the row is kept with value NULL and `error` saying why, and
`source` -- the exact source text -- always holds the table as written, comments of the lines included.

value encoding: JSON; tuples become arrays; a dict whose keys are not all strings becomes
{"__pairs__": [[key, value], ...]} so integer keys (char ids, addresses) stay integers; a set becomes
{"__set__": [...]}.
"""
import ast
import json
import re

from . import importer

CODE_TABLE_SCHEMA = """
CREATE TABLE code_table (
    file          TEXT NOT NULL,
    name          TEXT NOT NULL,         -- NAME, or Class.NAME for a class attribute, or Class for the whole class
    line          INTEGER NOT NULL,
    value         TEXT,                  -- JSON (see the encoding above); NULL when it could not be evaluated
    error         TEXT,                  -- why value is NULL; NULL when evaluated
    comment_above TEXT,                  -- the comment lines directly above (and on) the assignment's first line
    source        TEXT NOT NULL,         -- the assignment exactly as written
    PRIMARY KEY (file, name)
);
"""

# The files read, and the tables in each the check REQUIRES to evaluate (every other UPPER_CASE table in these
# files is recorded too). Add a file here to bring its tables into the database.
TARGETS = {
    "tools/throw_reach.py": ["MEASURED", "COMMAND", "AIR", "MINIMUM", "ROSTER", "STANDING_PUSH_ID"],
    "tools/substate_writers.py": ["PINNED_COUNTS", "PINNED_ES"],
    "tools/attempt-table.py": ["ENGINES", "STUB_NAMES", "NUMPAD", "INLINE_CHECKS", "PRECONDITIONS"],
    "tools/attempt_block_wiki.py": ["IRREGULAR", "PROLOGUES", "NAMES_ELSEWHERE"],
    "tools/interaction_dictionary.py": ["INPUT_RULES", "INPUT_TIMING", "SLUG"],
    "tools/human_tasks.py": ["SFA3_CHAR_ID_SEED", "SFA3_ENTITY_CLASS_FLAGS", "SFA3_ROSTER_CANDIDATES",
                             "SFA3_DISPLAY_TO_PALMOD_CHARACTER"],
    "cps2/anim.py": ["SLOT_TABLES", "SPRITE_VIEWER_TABLES", "PAGE_PICK", "ANIM_SET_HEADER", "BODY_PALETTE_TABLE"],
    "tools/vsav_names.py": ["PLAYER", "ROUTINE", "TABLE", "SUB_STATE", "GLOBAL"],
    "cps2/names.py": ["ALIASES"],
}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


class Unevaluable(Exception):
    pass


class Namespace(dict):
    """a class body's evaluated attributes."""


_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.FloorDiv: lambda a, b: a // b, ast.Div: lambda a, b: a / b, ast.Mod: lambda a, b: a % b,
        ast.BitOr: lambda a, b: a | b, ast.BitAnd: lambda a, b: a & b, ast.BitXor: lambda a, b: a ^ b,
        ast.LShift: lambda a, b: a << b, ast.RShift: lambda a, b: a >> b, ast.Pow: lambda a, b: a ** b}
_UN = {ast.USub: lambda a: -a, ast.UAdd: lambda a: +a, ast.Invert: lambda a: ~a, ast.Not: lambda a: not a}


class ModuleEval:
    """evaluates one file's literal tables; imports resolved through `loader` (another ModuleEval, by module)."""

    def __init__(self, path, text, loader):
        self.path, self.text, self.loader = path, text, loader
        self.tree = ast.parse(text, filename=path)
        self.env, self.rows = {}, []

    def ev(self, n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, (ast.Tuple, ast.List)):
            out = [self.ev(e) for e in n.elts]
            return tuple(out) if isinstance(n, ast.Tuple) else out
        if isinstance(n, ast.Set):
            return {self.ev(e) for e in n.elts}
        if isinstance(n, ast.Dict):
            out = {}
            for k, v in zip(n.keys, n.values):
                if k is None:
                    out.update(self.ev(v))
                else:
                    out[self.ev(k)] = self.ev(v)
            return out
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            return _BIN[type(n.op)](self.ev(n.left), self.ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
            return _UN[type(n.op)](self.ev(n.operand))
        if isinstance(n, ast.Name):
            if n.id in self.env:
                return self.env[n.id]
            if n.id in ("True", "False", "None"):
                return {"True": True, "False": False, "None": None}[n.id]
            raise Unevaluable("name %s is not a literal table defined earlier" % n.id)
        if isinstance(n, ast.Attribute):
            base = self.ev(n.value)
            if isinstance(base, Namespace) and n.attr in base:
                return base[n.attr]
            raise Unevaluable("attribute %s is not a literal" % ast.unparse(n))
        if isinstance(n, ast.JoinedStr):
            raise Unevaluable("f-string")
        raise Unevaluable("%s expression (%s)" % (type(n).__name__, ast.unparse(n)[:60]))

    def comment_above(self, lineno):
        lines = self.text.split("\n")
        out, i = [], lineno - 2
        while i >= 0 and lines[i].lstrip().startswith("#"):
            out.insert(0, lines[i].strip())
            i -= 1
        first = lines[lineno - 1]
        if "#" in first:
            out.append(first[first.index("#"):].strip())
        return "\n".join(out) or None

    def record(self, name, node, value=None, error=None):
        if error is None and EMAIL.search(json.dumps(encode(value), ensure_ascii=False)):
            value, error = None, "contains an e-mail address: personal data is kept in layer 0 only"
        self.rows.append((name, node.lineno, None if error else json.dumps(encode(value), ensure_ascii=False),
                          error, self.comment_above(node.lineno), ast.get_source_segment(self.text, node)))

    def run(self):
        for st in self.tree.body:
            if isinstance(st, ast.ImportFrom) and st.module and st.level == 0:
                mod = self.loader(st.module)
                if mod is not None:
                    for a in st.names:
                        if a.name in mod.env:
                            self.env[a.asname or a.name] = mod.env[a.name]
            elif isinstance(st, (ast.Assign, ast.AnnAssign)):
                targets = st.targets if isinstance(st, ast.Assign) else [st.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
                if not names or st.value is None:
                    continue
                try:
                    v = self.ev(st.value)
                    for nm in names:
                        self.env[nm] = v
                    err = None
                except Unevaluable as e:
                    v, err = None, str(e)
                except Exception as e:                       # arithmetic on the wrong types, etc.
                    v, err = None, "%s: %s" % (type(e).__name__, e)
                for nm in names:
                    if nm.isupper() or nm.lstrip("_").isupper():
                        self.record(nm, st, v, err)
            elif isinstance(st, ast.ClassDef):
                ns = Namespace()
                for sub in st.body:
                    if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                        nm = sub.targets[0].id
                        try:
                            ns[nm] = self.ev(sub.value)
                        except Exception:
                            continue
                fields = {k: v for k, v in ns.items() if k.isupper()}
                self.env[st.name] = ns
                if fields:
                    self.record(st.name, st, dict(fields))
        return self


def encode(v):
    if isinstance(v, dict):
        if all(isinstance(k, str) for k in v):
            return {k: encode(x) for k, x in v.items()}
        return {"__pairs__": [[encode(k), encode(x)] for k, x in v.items()]}
    if isinstance(v, (list, tuple)):
        return [encode(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return {"__set__": sorted((encode(x) for x in v), key=repr)}
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return repr(v)


def evaluate_files(texts: dict[str, str], wanted) -> dict[str, ModuleEval]:
    """path -> evaluated module for each path in `wanted` (and what they import); `from a.b import X` resolves
    a/b.py from `texts` when it is there."""
    done: dict[str, ModuleEval] = {}

    def load(path):
        if path not in done and path in texts:
            done[path] = None                                  # cycle guard
            try:
                done[path] = ModuleEval(path, texts[path], loader).run()
            except SyntaxError:
                done[path] = None
        return done.get(path)

    def loader(module):
        return load(module.replace(".", "/") + ".py")
    for p in wanted:
        load(p)
    return done


@importer("py-tables", claims=lambda p, m: p in TARGETS, order=30)
def run(ctx, paths):
    ctx.conn.executescript(CODE_TABLE_SCHEMA)
    # every tracked first-party .py is available for import resolution; only the claimed files are recorded
    texts = {p: b.decode("utf-8") for p, b in ctx.data.items() if p.endswith(".py")}
    mods = evaluate_files(texts, paths)
    for p in paths:
        m = mods.get(p)
        if m is None:
            ctx.problems.append("%s: could not be read for tables" % p)
            continue
        ctx.conn.executemany("INSERT OR REPLACE INTO code_table VALUES (?,?,?,?,?,?,?)", [(p,) + r for r in m.rows])
        got = {r[0]: r for r in m.rows}
        for want in TARGETS[p]:
            if want not in got:
                ctx.problems.append("%s: required table %s not found" % (p, want))
            elif got[want][3]:
                ctx.problems.append("%s: required table %s could not be evaluated (%s)" % (p, want, got[want][3]))

"""lua-data: Lua files that are DATA (a `return { ... }` table, or `N.X = { ... }` assignments) into layer-1 `doc`.

Claimed: games/**/*.lua (generated interaction records) and the probes' shared name table. Probe SCRIPTS are code
and stay raw-only. The parser below reads only literal tables -- constants, strings, nested tables, `name = v`,
`[k] = v`, positional entries, unary minus, and a bare name already assigned in the same file -- and refuses the
rest, so a data file that grows code is reported, not half-read. Comments are not data; they are in layer 0.

Table encoding: positional-only -> array; named-only -> object (order kept); otherwise
{"__array__": [...], "__pairs__": [[key, value], ...]} -- integer keys stay integers.
"""
import json
import re

from . import importer

CLAIMED = re.compile(r"^(games/.+\.lua|probes/nbneo/vsav-names\.lua)$")
TOKEN = re.compile(r"""
    (?P<ws>\s+) | (?P<lcomment>--\[(?P<eq>=*)\[.*?\](?P=eq)\]) | (?P<comment>--[^\n]*)
  | (?P<num>0[xX][0-9a-fA-F]+|\d+\.\d*(?:[eE][-+]?\d+)?|\d+(?:[eE][-+]?\d+)?)
  | (?P<str>'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*) | (?P<op>[{}\[\]=,;.\-()])
""", re.S | re.X)
_ESC = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"', "0": "\0"}


class LuaDataError(ValueError):
    pass


def tokens(text):
    pos, out = 0, []
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise LuaDataError("unexpected character %r at offset %d" % (text[pos], pos))
        pos = m.end()
        k = m.lastgroup
        if k in ("ws", "lcomment", "comment", "eq"):
            continue
        out.append((k, m.group(k)))
    return out


class Parser:
    def __init__(self, text):
        self.t, self.i, self.env = tokens(text), 0, {}

    def peek(self, o=0):
        return self.t[self.i + o] if self.i + o < len(self.t) else (None, None)

    def take(self, val=None):
        tok = self.peek()
        if val is not None and tok[1] != val:
            raise LuaDataError("expected %r, got %r" % (val, tok[1]))
        self.i += 1
        return tok

    def value(self):
        k, v = self.peek()
        if v == "{":
            return self.table()
        if v == "-":
            self.take()
            x = self.value()
            if not isinstance(x, (int, float)):
                raise LuaDataError("unary minus on a non-number")
            return -x
        self.take()
        if k == "num":
            return int(v, 16) if v[:2] in ("0x", "0X") else (float(v) if any(c in v for c in ".eE") else int(v))
        if k == "str":
            return re.sub(r"\\(.)", lambda m: _ESC.get(m.group(1), m.group(1)), v[1:-1])
        if k == "name":
            if v in ("true", "false"):
                return v == "true"
            if v == "nil":
                return None
            if v in self.env:
                return self.env[v]
        raise LuaDataError("not a literal: %r" % v)

    def table(self):
        self.take("{")
        arr, pairs = [], []
        while self.peek()[1] != "}":
            k, v = self.peek()
            if k == "name" and self.peek(1)[1] == "=":
                self.take(), self.take("=")
                pairs.append((v, self.value()))
            elif v == "[":
                self.take()
                key = self.value()
                self.take("]"), self.take("=")
                pairs.append((key, self.value()))
            else:
                arr.append(self.value())
            if self.peek()[1] in (",", ";"):
                self.take()
            elif self.peek()[1] != "}":
                raise LuaDataError("expected , or } got %r" % (self.peek()[1],))
        self.take("}")
        if pairs and not arr and all(isinstance(k, str) for k, _ in pairs):
            return dict(pairs)
        if arr and not pairs:
            return arr
        if not arr and not pairs:
            return {}
        return {"__array__": arr, "__pairs__": [[k, v] for k, v in pairs]}

    def chunk(self):
        result = None
        while self.peek()[0] is not None:
            k, v = self.take()
            if v == "local":
                k, v = self.take()
            if v == "return":
                result = self.value()
                continue
            if k != "name":
                raise LuaDataError("statement starts with %r" % v)
            path = [v]
            while self.peek()[1] == ".":
                self.take()
                path.append(self.take()[1])
            self.take("=")
            val = self.value()
            if len(path) == 1:
                self.env[path[0]] = val
            else:
                node = self.env.setdefault(path[0], {})
                for part in path[1:-1]:
                    node = node.setdefault(part, {})
                if not isinstance(node, dict):
                    raise LuaDataError("assignment into a non-table")
                node[path[-1]] = val
        return result


def parse(text: str):
    return Parser(text).chunk()


@importer("lua-data", claims=lambda p, m: bool(CLAIMED.match(p)), order=30)
def run(ctx, paths):
    for p in paths:
        try:
            obj = parse(ctx.data[p].decode("utf-8"))
        except LuaDataError as e:
            ctx.conn.execute("INSERT INTO doc_problem VALUES (?,?,?)", (p, "lua-data", str(e)))
            ctx.problems.append("%s: not a literal Lua data file (%s) -- kept as layer-0 bytes only" % (p, e))
            continue
        ctx.conn.execute("INSERT INTO doc VALUES (?,?,?)", (p, "lua", json.dumps(obj, ensure_ascii=False)))

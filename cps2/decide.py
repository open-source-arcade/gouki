"""Reads a decision out of 68000 code: from one routine on, which checks lead to which call? No emulator is needed.

decide(program, start, leaf, given) walks every path from `start`, keeps for each memory field it meets the values it can still have, splits only where a
branch or a jump table goes different ways for them, and ends a path at a call that `leaf` names. A split whose sides come out the same is dropped, so
what is left are the checks that matter. A tree is one of
    ("leaf", what)    ("split", field, [(the values, tree), ...])    ("either", why, [tree, ...])        the last: the check could not be worked out
A field is (address register, offset, bytes), as (6, 0xB6, 2) for the word at %a6@(182). Not worked out: anything that compares two fields, and long words.
Which game, which routine and what the fields mean is the caller's: tools/xmcota_decisions.py, whose --check holds the trees against the game itself.
"""
import re

from cps2 import dasm, image

BYTES = {"b": 1, "w": 2, "l": 4}
MASK = {1: 0xFF, 2: 0xFFFF, 4: 0xFFFFFFFF}
CONDITIONS = {"eq": lambda a, b, s: a == b, "ne": lambda a, b, s: a != b, "cs": lambda a, b, s: a < b, "cc": lambda a, b, s: a >= b, "hi": lambda a, b, s: a > b, "ls": lambda a, b, s: a <= b,
              "mi": lambda a, b, s: signed(a - b & MASK[s], s) < 0, "pl": lambda a, b, s: signed(a - b & MASK[s], s) >= 0, "lt": lambda a, b, s: signed(a, s) < signed(b, s),
              "ge": lambda a, b, s: signed(a, s) >= signed(b, s), "gt": lambda a, b, s: signed(a, s) > signed(b, s), "le": lambda a, b, s: signed(a, s) <= signed(b, s)}
MOST = 100_000                                                # instructions, over all paths


def signed(v, size):
    return v - (1 << 8 * size) if v >> 8 * size - 1 & 1 else v


class Value:
    """a function of one field; a number when field is None. key: the same for the same function, so that it is tried on all values of the field only once.
    table: where it was read from, for how long that table can be"""
    __slots__ = ("field", "of", "key", "table")

    def __init__(self, field, of, key, table=None):
        self.field, self.of, self.key, self.table = field, of, key, table


def number(n):
    return Value(None, lambda _: n, n)


class Program:
    def __init__(self, pack):
        self.pack, self.insns = pack, {}
        self.code, self.data = image.load(pack, "code"), image.load(pack, "data")

    def at(self, pc):
        if pc not in self.insns:
            some = dasm.disassemble(self.pack, pc, 400, view="code")
            for i, then in zip(some, some[1:]):              # where the next one begins: raw_bytes has only the first six bytes of a longer one
                if i.addr in self.insns:
                    break
                self.insns[i.addr] = (i, then.addr)
        return self.insns[pc]

    def read(self, view, at, size):
        return int.from_bytes(getattr(self, view)[at:at + size], "big")


class State:
    def __init__(self, pc):
        self.pc, self.regs, self.fields, self.domains, self.flags, self.calls, self.seen = pc, {"a%d" % n: ("base", n, 0) for n in (5, 6)}, {}, {}, None, (), {}

    def copy(self):
        o = State(self.pc)
        o.regs, o.fields, o.domains, o.flags, o.calls, o.seen = dict(self.regs), dict(self.fields), dict(self.domains), self.flags, self.calls, dict(self.seen)
        return o


def merged(kind, what, sides):
    """the tree of a check, without it when it does not matter"""
    out = []
    for values, tree in sides:
        same = next((o for o in out if o[1] == tree), None)
        if same and kind == "split":
            same[0] = same[0] | values
        elif not same:
            out.append([values, tree])
    if len(out) == 1:
        return out[0][1]
    return ("split", what, [tuple(o) for o in out]) if kind == "split" else ("either", what, [t for _, t in out])


class Walk:
    def __init__(self, program, leaf, given, skip=()):
        self.p, self.leaf, self.skip, self.left, self.sorted = program, leaf, skip, MOST, {}
        self.given = {f: frozenset(v) for f, v in given.items()}

    # values
    def domain(self, s, field):
        if field not in s.domains:
            s.domains[field] = self.given.get(field) or (frozenset(range(1 << 8 * field[2])) if field[2] < 4 else None)
        return s.domains[field]

    def known(self, s, v):
        """the number, when only one is left"""
        if v is None:
            return None
        if v.field is None:
            return v.of(0)
        d = self.domain(s, v.field)
        if d is None:
            return None
        seen = None
        for n in d:
            r = v.of(n)
            if r is None or seen is not None and r != seen:
                return None
            seen = r
        return seen

    def join(self, s, a, b, how, size, kind):
        if a is None or b is None or a.field and b.field and a.field != b.field:
            return None
        m, fa, fb = MASK[size], a.of, b.of

        def of(n):
            x, y = fa(n), fb(n)
            return None if x is None or y is None else how(x & m, y & m) & m
        return Value(a.field or b.field, of, (kind, size, a.key, b.key))

    # operands
    def address(self, s, op):
        """("base", register, offset), a number, or None; what it does to the register is done"""
        m = re.fullmatch(r"%(fp|sp|a\d|pc)@(\+|-)?(?:\((-?(?:0x)?[0-9a-f]+)(?:,%(d\d|a\d):([wl]))?\))?", op)
        if not m:
            return int(op, 16) if re.fullmatch(r"0x[0-9a-f]+", op) else None
        name, step, off, index, _ = m.groups()
        name = {"fp": "a6", "sp": "a7"}.get(name, name)
        if name == "pc":
            base, off = int(off, 16), 0
        else:
            base, off = s.regs.get(name), int(off or "0", 0)
        if step:
            s.regs[name] = None
        if base is None or isinstance(base, Value) and index:
            return None
        if index:
            i = s.regs.get(index)
            if not isinstance(base, int) or not isinstance(i, Value):
                return None
            f = i.of
            return Value(i.field, lambda n: None if f(n) is None else base + off + signed(f(n) & 0xFFFF, 2), ("at", base + off, i.key), base + off)
        if isinstance(base, tuple):
            return ("base", base[1], base[2] + off)
        if isinstance(base, Value):
            f = base.of
            return Value(base.field, lambda n: None if f(n) is None else f(n) + off, ("plus", off, base.key))
        return base + off

    def load(self, s, op, size):
        if op.startswith("#"):
            return number(int(op[1:], 0) & MASK[size])
        if re.fullmatch(r"%[da]\d|%fp", op):
            v = s.regs.get(op[1:].replace("fp", "a6"))
            return v if isinstance(v, Value) else number(v) if isinstance(v, int) else None
        view, a = "code" if "%pc" in op else "data", self.address(s, op)
        if isinstance(a, tuple):
            field = (a[1], a[2], size)
            return s.fields[field] if field in s.fields else Value(field, lambda n: n, field)
        if isinstance(a, int):
            return number(self.p.read(view, a, size)) if a + size <= len(self.p.data) else Value((0, a, size), lambda n: n, (0, a, size))
        if isinstance(a, Value):
            f, rom = a.of, self.p
            return Value(a.field, lambda n: None if f(n) is None or not 0 <= f(n) < len(rom.data) - size else rom.read(view, f(n), size), (view, size, a.key), a.table if view == "code" else None)
        return None

    def store(self, s, op, size, v):
        if re.fullmatch(r"%[da]\d|%fp", op):
            name = op[1:].replace("fp", "a6")
            if name[0] == "a" and v is not None:
                k = v.of(0) if v.field is None else None
                v = k if k is not None else v
            s.regs[name] = v
            return
        a = self.address(s, op)
        if isinstance(a, tuple):
            for f in [f for f in s.fields if f[0] == a[1] and f[1] < a[2] + size and a[2] < f[1] + f[2]]:
                s.fields[f] = None
            s.fields[(a[1], a[2], size)] = v

    # the walk
    def split(self, s, v, why, go):
        """go(state, what v is there) for every different value of v; a value of None is one that cannot be"""
        d = self.domain(s, v.field) if v is not None and v.field else None
        if v is not None and v.field is None:
            return go(s, v.of(0))
        if d is None:
            return None
        if (v.key, d) not in self.sorted:
            by = {}
            for n in d:
                by.setdefault(v.of(n), set()).add(n)
            by.pop(None, None)
            self.sorted[v.key, d] = [(r, frozenset(ns)) for r, ns in sorted(by.items(), key=lambda x: min(x[1]))]
        sides = []
        for r, ns in self.sorted[v.key, d]:
            o = s.copy()
            o.domains[v.field] = ns
            sides.append((ns, go(o, r)))
        return merged("split", v.field, sides)

    def goto(self, s, target, call=None):
        """target: a number or a Value"""
        if call is not None:
            s.calls += (call,)
        if isinstance(target, Value) and target.field and target.table is not None:      # a jump table ends where the first of its own targets begins
            d, table, keep = self.domain(s, target.field), target.table, set()
            end, step = 1 << 32, 1
            for n in sorted(d or ()):
                t = target.of(n)
                if n % 2 or t is None or table + n >= end:
                    continue
                keep.add(n)
                end = min(end, t if t > table else end)
            s.domains[target.field] = frozenset(keep)
        if isinstance(target, Value):
            def go(o, r):
                o.pc = r
                return self.run(o)
            return self.split(s, target, "jump", go) or ("leaf", "a jump that could not be followed, 0x%06X" % s.pc)
        if target is None:
            return ("leaf", "a jump that could not be followed, 0x%06X" % s.pc)
        s.pc = target
        return self.run(s)

    def run(self, s):
        while True:
            self.left -= 1
            if self.left < 0:
                raise RuntimeError("more than %d instructions" % MOST)
            i, after = self.p.at(s.pc)
            s.seen[s.pc] = s.seen.get(s.pc, 0) + 1
            if s.seen[s.pc] > 8:
                return ("leaf", "a loop, 0x%06X" % s.pc)
            name, ops = i.mnemonic, [o for o in re.split(r",(?![^(]*\))", i.operands) if o]
            if name == "rts":
                if not s.calls:
                    return ("leaf", None)
                s.pc, s.calls = s.calls[-1], s.calls[:-1]
                continue
            if name in ("jsr", "jmp") or re.fullmatch(r"b[rs][ra][swb]?|bsr[swb]?", name):
                call, op = after if name[:3] in ("jsr", "bsr") else None, ops[0]
                a = int(op, 16) if name[0] == "b" else self.address(s, op)
                if isinstance(a, tuple):
                    a = None
                if isinstance(a, int) and a in self.leaf:
                    return ("leaf", self.leaf[a](lambda r: self.known(s, s.regs.get(r)) if isinstance(s.regs.get(r), Value) else None))
                if isinstance(a, int) and a in self.skip:
                    if call is None:
                        if not s.calls:
                            return ("leaf", None)
                        s.pc, s.calls = s.calls[-1], s.calls[:-1]
                    else:
                        s.pc = after
                    s.flags = None
                    continue
                if isinstance(a, Value) and a.table is not None and "%pc" in op:      # jmp %pc@(T,%d1:w) with %d1 out of T: the table is T
                    d1 = s.regs.get(re.search(r"%(d\d):", op)[1])
                    a.table = d1.table if isinstance(d1, Value) else None
                return self.goto(s, a, call)
            m = re.fullmatch(r"b(eq|ne|cs|cc|hi|ls|mi|pl|lt|ge|gt|le)[swb]?", name)
            if m:
                target, flags = int(ops[0], 16), s.flags

                def go(o, taken):
                    o.pc = target if taken else after
                    return self.run(o)
                if flags is not None:
                    a, b, size, carry = flags
                    if carry or m[1] in ("eq", "ne", "mi", "pl"):
                        fa, fb, c = a.of, b.of, CONDITIONS[m[1]]

                        def of(n):
                            x, y = fa(n), fb(n)
                            return None if x is None or y is None else c(x & MASK[size], y & MASK[size], size)
                        tree = self.split(s, Value(a.field or b.field, of, (m[1], size, a.key, b.key)), "branch", go)
                        if tree:
                            return tree
                return merged("either", "0x%06X" % s.pc, [(None, go(s.copy(), True)), (None, go(s, False))])
            self.step(s, name, ops)
            s.pc = after

    def step(self, s, name, ops):
        """everything that does not jump"""
        size = BYTES.get(name[-1], 2)
        root = name[:-1] if name[-1] in "bwl" and name not in ("swap", "sub", "tas") else name
        flags = lambda v, w=None, carry=True: (v, w or number(0), size, carry) if v is not None and (w is not None or True) else None
        if name == "moveq":
            s.regs[ops[1][1:]] = v = number(int(ops[0][1:], 0) & MASK[4])
            size = 4
            s.flags = flags(v)
        elif root in ("move", "movea"):
            v = self.load(s, ops[0], size)
            if root == "move" and re.fullmatch(r"%d\d", ops[1]) and size < 4 and v is not None:
                v = Value(v.field, (lambda f, m: lambda n: None if f(n) is None else f(n) & m)(v.of, MASK[size]), ("low", size, v.key), v.table)
            base = s.regs.get(ops[0][1:].replace("fp", "a6")) if re.fullmatch(r"%a\d|%fp", ops[0]) else None
            if isinstance(base, tuple) and re.fullmatch(r"%a\d", ops[1]):
                s.regs[ops[1][1:]] = base
            else:
                self.store(s, ops[1], size, v)
            if root == "move":
                s.flags = flags(v)
        elif root == "lea":
            a = self.address(s, ops[0])
            s.regs[ops[1][1:].replace("fp", "a6")] = a
        elif root == "clr":
            self.store(s, ops[0], size, number(0))
            s.flags = flags(number(0))
        elif root == "tst":
            s.flags = flags(self.load(s, ops[0], size))
        elif root in ("cmp", "cmpi", "cmpa", "cmpm"):
            b, a = self.load(s, ops[0], size), self.load(s, ops[1], size)
            s.flags = None if a is None or b is None or a.field and b.field and a.field != b.field else flags(a, b)
        elif root == "btst" and ops[0][0] == "#":
            wide = 4 if ops[1].startswith("%d") else 1
            v = self.load(s, ops[1], wide)
            s.flags = None if v is None else (self.join(s, v, number(1 << int(ops[0][1:], 0) % (8 * wide)), lambda a, b: a & b, wide, "and"), number(0), wide, False)
        elif re.fullmatch(r"(and|or|eor|add|sub)[iqa]?", root):
            kind = re.match(r"and|or|eor|add|sub", root)[0]
            how = {"and": lambda a, b: a & b, "or": lambda a, b: a | b, "eor": lambda a, b: a ^ b, "add": lambda a, b: a + b, "sub": lambda a, b: a - b}[kind]
            to = ops[1]
            if re.fullmatch(r"%a\d|%fp", to):
                k, r = self.load(s, ops[0], size), to[1:].replace("fp", "a6")
                base = s.regs.get(r)
                if isinstance(base, tuple):
                    n = self.known(s, k)
                    s.regs[r] = None if n is None else ("base", base[1], base[2] + (signed(n, size) if kind == "add" else -signed(n, size)))
                else:
                    self.store(s, to, 4, self.join(s, number(base) if isinstance(base, int) else base, k, lambda a, b: a + signed(b & MASK[size], size) if kind == "add" else a - signed(b & MASK[size], size), 4, (kind, "address", size)))
                return
            v = self.join(s, self.load(s, to, size), self.load(s, ops[0], size), how, size, kind)
            self.write_back(s, to, size, v)
            s.flags = flags(v, carry=kind in ("and", "or", "eor"))
        elif re.fullmatch(r"(ls|as)[lr]", root) and len(ops) == 2 and ops[0][0] == "#":
            k, left, arith = int(ops[0][1:], 0), root[2] == "l", root[0] == "a"
            v = self.join(s, self.load(s, ops[1], size), number(k), lambda a, b: a << b if left else signed(a, size) >> b if arith else a >> b, size, root)
            self.store(s, ops[1], size, v)
            s.flags = flags(v, carry=False)
        elif root == "neg":
            v = self.join(s, self.load(s, ops[0], size), number(0), lambda a, b: -a, size, "neg")
            self.write_back(s, ops[0], size, v)
            s.flags = flags(v, carry=False)
        elif root == "ext":
            v = self.load(s, ops[0], 4)
            half = size // 2
            v = None if v is None else Value(v.field, (lambda f: lambda n: None if f(n) is None else signed(f(n) & MASK[half], half) & MASK[size])(v.of), ("ext", size, v.key))
            s.regs[ops[0][1:]] = v
            s.flags = flags(v)
        elif name not in ("nop",):                             # not worked out: whatever it writes is not known from here on
            s.flags = None
            for o in ops[-1:]:
                if re.fullmatch(r"%[da]\d", o):
                    s.regs[o[1:]] = None
                else:
                    self.store(s, o, 4, None)

    def write_back(self, s, op, size, v):
        self.store(s, op, size, v)


def decide(program, start, leaf, given=None, fields=None, skip=()):
    """leaf: {address: function(known), whose known("d0") gives the number in a register or None}; given: {field: the values it can have}; fields: {field: its number}"""
    w, s = Walk(program, leaf, given or {}, skip), State(start)
    s.fields = {f: number(n) for f, n in (fields or {}).items()}
    return w.run(s)


def follow(tree, value):
    """what the tree says when value(field) is what is in memory; None = it has no way for that, or could not be worked out"""
    while tree[0] != "leaf":
        if tree[0] == "either":
            return None
        n = value(tree[1])
        tree = next((t for ns, t in tree[2] if n in ns), None)
        if tree is None:
            return None
    return tree


def questions(tree):
    """the fields it asks for"""
    if tree[0] == "leaf":
        return set()
    return ({tree[1]} if tree[0] == "split" else set()).union(*(questions(t[1] if tree[0] == "split" else t) for t in tree[2]))

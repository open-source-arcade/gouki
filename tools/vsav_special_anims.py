#!/usr/bin/env python3
"""Which animations each VSAV special move plays, followed through the game's code -> games/vsav/special-anims.json.

    python3 tools/vsav_special_anims.py                     # print every move and its animations
    python3 tools/vsav_special_anims.py --write             # (re)write games/vsav/special-anims.json
    python3 tools/vsav_special_anims.py --names [--phobos ~/dev/anita/phobos]
                                                            # refresh games/vsav/sources/special-move-names.json
    python3 tools/vsav_special_anims.py --check             # exit 0 = a fresh trace equals the file AND the tests below hold
    python3 tools/vsav_special_anims.py --check --sabotage  # follow each move id as if it were the next one: MUST exit 1

THE CHAIN [ROM, opcode view unless said]
  * a move's handler (games/vsav/meter-costs.json) writes the move id to +0x106 and the strength (+0x102: 0 light,
    2 medium, 4 heavy, 6 ES) and enters the special state, 0x02000E00 / 0x02001000 / 0x02001200 in +0x04.
  * that state runs the character's own routine: 0x0BD1FA + 4 * char id (data view). It switches on +0x106, one
    routine per move, and each of those on its phase (+0x07).
  * those routines load an animation by number: d0, then 0x027EB8 / 0x027E86 (Attacks), 0x027EC8 (Main table) or
    0x027EC0 (Getting hit).
HOW. The routine is run on paper once per move id and strength: +0x102, +0x106 and the char id are known, everything
else is not (the spare byte +0x0A is, once the same pass has written it and until a shared routine is called), so an
undecided branch goes both ways and a jump table read with an unknown index goes to every entry (a
table ends where its first target begins). d0 at a loader is then a number, or not known.
NOT KNOWN IS NOT NONE. A load whose number depends on something else (facing, a counter) is listed under `unknown`.
Only the character's own code (0x02D000-0x055000) is followed: what a shared routine loads and what the opponent plays
are not here, so a move may have more animations than its list.
PROJECTILES. A move takes an object (0x016F8E, a4) and writes its type +0x02, subtype +0x03 and strength +0x9A; the
object's routine is 0x054484 + 4 * type (opcode view) and loads by number through 0x05459A, from the table of the
character in +0x9C. The same trace follows it, and the objects it creates. `object_unknown` = a load not decided there.
FROM = where the move's handler accepts it, by its own tests: ground, air, guard (out of a block), close (in throw range).
OPENS WITH = the one animation loaded while the phase is still 0, by strength; absent when there is not exactly one.
TESTS (--check)
  * 42 of phobos's hand labels on Demitri's attack table name one of his moves: every one the trace reaches must be
    reached from that move and no other (LABELS below), and at least MIN_LABELS must be reached.
  * every special handler's own `move.b #id,(0x106,a6)` names an id this trace has a routine for.
STDLIB ONLY.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools.attempt_block_wiki import BRANCH, DBCC, HEX, Code, block_address, walk  # noqa: E402
from tools.meter_costs import handler_code  # noqa: E402

GAME = ROOT / "games" / "vsav"
OUT, NAMES, COSTS, HAND = GAME / "special-anims.json", GAME / "sources" / "special-move-names.json", GAME / "meter-costs.json", GAME / "sources" / "anim-labels.json"
ROUTINES = 0x0BD1FA                      # [ROM] 32 pointers, by char id
OBJECT_ROUTINES = 0x054484               # [ROM] opcode view: 32-bit pointers by object type (+0x02), read at 0x054470
NEW_OBJECT = 0x016F8E                    # [ROM] takes a free object from the projectile pool; a4 = the object
STRENGTH, MOVE_ID, CHAR_ID = "m258", "m262", "m898"
TYPE, SUBTYPE, OBJ_STRENGTH, OBJ_CHAR = "m2", "m3", "m154", "m156"      # the same facts inside an object


class Program(NamedTuple):
    """one kind of code to follow."""
    own: range                           # the code that is followed; anything else is a shared routine
    loaders: dict                        # routine -> the animation table that d0 is a number in
    fixed: tuple                         # object bytes whose value is given and stays
    spare: tuple                         # bytes the code parks a number in: known once the same pass has written it


MOVES = Program(range(0x02D000, 0x055000), {0x027EB8: "attacks", 0x027E86: "attacks", 0x027EC8: "index", 0x027EC0: "hurt",
                                                     0x027ECE: None, 0x027EE8: None, 0x015092: None},     # None = by address, no number
                (STRENGTH, MOVE_ID, CHAR_ID), ("m10",))
PHASE = "m7"                             # +0x07: 0 on the first tick of a move
OPENING = MOVES._replace(fixed=MOVES.fixed + (PHASE,))
OBJECTS = Program(range(0x054776, 0x060000), {0x05459A: "projectile", 0x0545BE: None}, (TYPE, SUBTYPE, OBJ_STRENGTH, OBJ_CHAR), ())
STRENGTHS = {0: "light", 2: "medium", 4: "heavy", 6: "ES"}
PROBE, CASES, STANCES = (ROOT / "probes" / "nbneo" / n for n in ("special-travel.lua", "move-census-cases.lua", "special-travel-stances.lua"))
MORE = {"Oboro Bishamon": (0x18, "Bishamon"), "Dark Gallon": (0x12, "Gallon")}     # hidden characters: whose names they use
SIZE, BUDGET, DEPTH, REPEATS = {"b": 1, "w": 2, "l": 4}, 60000, 5, 200
UNUSED = re.compile(r"crash|not allocated|unlisted|incomplete|unknown", re.I)
# a hand label on Demitri's attack table starts with -> the move id it must be reached from
LABELS = {"Chaos Flare": 0x00, "Air Chaos Flare": 0x02, "Demon Cradle": 0x04, "Dash Demon Cradle": 0x06, "Negative Stolen": 0x08,
          "Bat Spin": 0x0C, "Demon Billion": 0x0E, "Midnight Bliss": 0x10, "Midnight Pleasure": 0x14}
MIN_LABELS = 40


def split(operands):
    out, depth, cur = [], 0, ""
    for ch in operands:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and not depth:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur] if operands else []


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


class Tracer:
    def __init__(self, pack):
        self.done = {}
        self.code, self.ops, self.data = Code(pack), image.load(pack, "opcode"), image.load(pack, "data")

    def word(self, a):
        return s16(int.from_bytes(self.ops[a:a + 2], "big"))

    def routine(self, cid):
        return int.from_bytes(self.data[ROUTINES + 4 * cid:][:4], "big")

    def entries(self, table, base):
        """targets of a PC-relative jump table; it ends where its first target begins."""
        out, a, end = [], table, 1 << 30
        while a < end and len(out) < 64:
            t = base + self.word(a)
            if t <= table or t & 1:
                break
            out.append(t)
            end, a = min(end, t), a + 2
        return out

    def move_ids(self, cid):
        a = self.routine(cid)
        for _ in range(4):
            i, a = self.code.get(a)
            m = re.fullmatch(r"%pc@\((0x[0-9a-f]+),%d0:w\),%d1", i.operands or "")
            if m:
                return [2 * k for k in range(len(self.entries(int(m[1], 16), int(m[1], 16))))]
        raise SystemExit("char id 0x%02X: 0x%06X is not a switch on the move id" % (cid, self.routine(cid)))

    def move(self, cid, move, strength):
        return self.trace(MOVES, self.routine(cid), {STRENGTH: strength, MOVE_ID: move, CHAR_ID: cid})

    def opening(self, cid, move, strength):
        """the one animation the move's first tick loads, or None: none, several, or not known"""
        loads, unknown, lost, _ = self.trace(OPENING, self.routine(cid), {STRENGTH: strength, MOVE_ID: move, CHAR_ID: cid, PHASE: 0})
        return next(iter(loads)) if len(loads) == 1 and not unknown and not lost else None

    def object(self, cid, kind, sub, strength):
        """what an object plays; a subtype or strength of None is not known"""
        at = int.from_bytes(self.ops[OBJECT_ROUTINES + 4 * kind:][:4], "big")
        if at not in OBJECTS.own:
            return set(), set(), {at}, set()
        return self.trace(OBJECTS, at, {k: v for k, v in ((TYPE, kind), (SUBTYPE, sub), (OBJ_STRENGTH, strength), (OBJ_CHAR, cid)) if v is not None})

    def trace(self, prog, entry, given):
        """-> ({(table, number)}, {loader call with an unknown number}, {indirect jump not followed},
        {(type, subtype, strength) of an object it creates})"""
        key = (prog.own, entry, tuple(given.items()))
        if key not in self.done:
            self.done[key] = self._trace(prog, entry, given)
        return self.done[key]

    def _trace(self, prog, entry, given):
        LOADERS, OWN = prog.loaders, prog.own
        loads, unknown, lost, made, seen, visits = set(), set(), set(), set(), set(), Counter()
        work = [(entry, dict(given), ())]

        def finish(st):                                              # the new object is complete: note it
            if "o2" in st:
                made.add((st["o2"], st.get("o3"), st.get("o154")))
        while work:
            a, st, stack = work.pop()
            st = dict(st)
            while a is not None:
                visits[a, stack] += 1
                if visits[a, stack] > REPEATS:                       # an open-ended loop: its registers can be anything
                    st = {k: v for k, v in st.items() if k in prog.fixed or k[0] == "o"}
                key = (a, frozenset(st.items()), stack)
                if key in seen:
                    break
                seen.add(key)
                if len(seen) > BUDGET:
                    raise SystemExit("0x%06X with %r: more than %d steps" % (entry, given, BUDGET))
                i, nxt = self.code.get(a)
                m, o = i.mnemonic, i.operands or ""
                if m in ("rts", "rte", "jmp"):
                    finish(st)
                if m in ("rts", "rte"):
                    a, stack = (stack[-1], stack[:-1]) if stack else (None, ())
                elif m in ("jsr", "jmp") or m.startswith(("bsr", "bra")):
                    call = m == "jsr" or m.startswith("bsr")
                    via = re.fullmatch(r"%pc@\((0x[0-9a-f]+),%(d\d):w\)", o)
                    if HEX.fullmatch(o):
                        t = int(o, 16)
                        if t in LOADERS:
                            if "d0" in st and LOADERS[t]:
                                loads.add((LOADERS[t], st["d0"] & 0xFF))
                            else:
                                unknown.add(a)
                        if t in LOADERS or t not in OWN or (call and len(stack) >= DEPTH):      # not followed: registers are lost
                            if t in OWN and t not in LOADERS:
                                lost.add(a)
                            st = {k: v for k, v in st.items() if k in prog.fixed or k[0] == "o"}
                            if t == NEW_OBJECT:
                                finish(st)
                                st = {**{k: v for k, v in st.items() if k[0] != "o"}, "object": 1}
                            a, stack = (nxt, stack) if call else (stack[-1], stack[:-1]) if stack else (None, ())
                            continue
                    elif via and via[2] in st:
                        t = int(via[1], 16) + s16(st[via[2]])
                    else:
                        lost.add(a)
                        break
                    if call:
                        stack += (nxt,)
                    a = t
                elif DBCC.match(m):                                  # a counted loop: count when the counter is known
                    t, n = int(HEX.findall(o)[-1], 16), split(o)[0][1:]
                    left = (st[n] - 1) & 0xFFFF if n in st else None
                    if left is None or m not in ("dbf", "dbra"):
                        st.pop(n, None)
                        work.append((t, dict(st), stack))
                    else:
                        st[n] = st[n] & ~0xFFFF | left
                    a = t if left not in (None, 0xFFFF) and m in ("dbf", "dbra") else nxt
                elif BRANCH.match(m):
                    t, f = int(HEX.findall(o)[-1], 16), st.get("flags")
                    x, y = f or (0, 0)
                    go = {"beq": x == y, "bne": x != y, "bcs": x < y, "bcc": x >= y, "bhi": x > y, "bls": x <= y}.get(m[:3]) if f else None
                    if go is None:
                        work.append((t, dict(st), stack))
                    a = t if go else nxt
                else:
                    more = self.step(prog, m, split(o), st, nxt)
                    if more is None:
                        a = nxt
                    else:                                            # a jump table with an unknown index
                        targets, back = more
                        work += [(t, st, stack + back) for t in targets]
                        a = None
        return loads, unknown, lost, made

    def step(self, prog, m, ops, st, nxt):
        """run one instruction on what is known. -> None, or (targets, return address) when it reads a jump table."""
        base, size = (m[:-1], SIZE[m[-1]]) if m[-1] in SIZE and m not in ("sub", "swab") else (m, 2)
        mask = (1 << 8 * size) - 1

        def value(x):
            if x[0] == "#":
                return int(x[1:], 0) & mask
            if re.fullmatch(r"%d\d", x):
                return st[x[1:]] & mask if x[1:] in st else None
            k = re.fullmatch(r"%fp@\((\d+)\)", x)
            if k:
                return st.get("m" + k[1]) if size == 1 else None
            k = re.fullmatch(r"%pc@\((0x[0-9a-f]+),%(d\d):w\)", x)          # PC-relative: the opcode view
            if k and k[2] in st:
                at = int(k[1], 16) + s16(st[k[2]])
                return int.from_bytes(self.ops[at:at + size], "big")
            k = re.fullmatch(r"%(a\d)@\((-?\d+),%(d\d):w\)", x)             # through an address register: the data view
            if k and k[1] in st and k[3] in st:
                at = st[k[1]] + int(k[2]) + s16(st[k[3]])
                return int.from_bytes(self.data[at:at + size], "big")
            return None

        dst = ops[-1] if ops else ""
        reg, mem = re.fullmatch(r"%([ad]\d)", dst), re.fullmatch(r"%fp@\((\d+)\)", dst)
        if base.startswith("cmp") or base in ("tst", "btst"):
            st.pop("flags", None)
            x, y = (value(ops[1]), value(ops[0])) if base in ("cmp", "cmpi") else (value(ops[0]), 0) if base == "tst" else (None, None)
            if x is not None and y is not None:
                st["flags"] = (x, y)
            return None
        if base.startswith("movem") or base == "exg":
            for k in [k for k in st if k[0] in "da"]:
                del st[k]
            return None
        if base not in ("movea", "lea"):
            st.pop("flags", None)
        if reg and reg[1] == "a4" and base in ("movea", "lea"):           # a4 is something else now
            for k in [k for k in st if k[0] == "o"]:
                del st[k]
        new = re.fullmatch(r"%a4@(?:\((\d+)\))?", dst)
        if new and "object" in st and base in ("move", "clr", "st", "sf"):   # a byte of the object being made
            v = {"clr": 0, "sf": 0, "st": 0xFF}.get(base)
            v = value(ops[0]) if v is None else v
            for k in range(size if base not in ("st", "sf") else 1):
                at = "o%d" % (int(new[1] or 0) + k)
                st.pop(at, None)
                if v is not None and at in ("o2", "o3", "o154"):
                    st[at] = v >> 8 * (size - 1 - k) & 0xFF if base not in ("st", "sf") else v
            return None
        name = reg[1] if reg else "m" + mem[1] if mem else None
        if name is None:
            return None
        if name[0] == "m" and size > 1:
            for k in prog.spare:
                if int(name[1:]) <= int(k[1:]) < int(name[1:]) + size:
                    st.pop(k, None)
        if name[0] == "m" and (name not in prog.fixed + prog.spare or name in prog.spare and size > 1):
            return None
        x, whole = None, base == "moveq"
        jump = re.fullmatch(r"%pc@\((0x[0-9a-f]+),%d\d:w\)", ops[0])
        if base in ("move", "moveq"):
            x = value(ops[0])
            if x is None and jump and size == 2 and reg:
                j, after = self.code.get(nxt)
                k = re.fullmatch(r"%pc@\((0x[0-9a-f]+),%(d\d):w\)", j.operands or "")
                if j.mnemonic in ("jmp", "jsr") and k and k[2] == name:
                    st.pop(name, None)
                    return self.entries(int(jump[1], 16), int(k[1], 16)), (after,) if j.mnemonic == "jsr" else ()
        elif base in ("movea", "lea"):
            k = re.fullmatch(r"#(\d+)", ops[0]) if base == "movea" else HEX.fullmatch(ops[0])
            x, whole = (int(ops[0].lstrip("#"), 0) & 0xFFFFFF if k else None), True
        elif base in ("clr", "sf"):
            x = 0
        elif base == "ext" and size == 2:
            x = (st[name] & 0xFF) | (0xFF00 if st[name] & 0x80 else 0) if name in st else None
        elif len(ops) == 2 or base in ("lsl", "lsr", "asl", "asr"):
            q, old = (value(ops[0]) if len(ops) == 2 else 1), value(dst)
            verb = {"addi": "add", "addq": "add", "subi": "sub", "subq": "sub", "andi": "and", "ori": "or"}.get(base, base)
            if q is not None and old is not None:
                x = {"add": old + q, "sub": old - q, "and": old & q, "or": old | q, "lsl": old << (q & 31), "asl": old << (q & 31),
                     "lsr": old >> (q & 31), "asr": None if old >> (8 * size - 1) else old >> (q & 31)}.get(verb)
                x = None if x is None else x & mask
        if x is None:
            st.pop(name, None)
        elif name[0] == "m" or whole or size == 4:
            st[name] = x
        elif name in st:
            st[name] = st[name] & ~mask | x
        else:                                        # the upper part is not known; every use below reads the low byte or word
            st[name] = x
        return None


def handler_ids(code, pack, rows):
    """char -> move id -> the meter-costs rows whose handler writes it"""
    out, blocks = {}, {}
    for r in rows:
        cid = r["char_id"]
        if cid not in blocks:
            b = block_address(cid)
            blocks[cid] = (b, walk(pack, b)[1])
        for a in sorted(handler_code(code, int(r["handler"], 16), *blocks[cid])):
            m = re.fullmatch(r"#(\d+),%fp@\(262\)", code.get(a)[0].operands or "")
            if m:
                here = out.setdefault(r["char"], {}).setdefault(int(m[1]), [])
                if r not in here:
                    here.append(r)
    return out


AIR = "%fp@(56)"                        # +0x38: non-zero while the character is airborne
GUARD = "%fp@(344)"                     # +0x158: the block-stun timer, non-zero while guarding
IN_RANGE = 0x029406                     # the throw test: refuses unless the opponent can be thrown from here


def stances(code, h, lo, hi):
    """[ROM] move id -> where handler `h` accepts it: {"ground", "air", "guard"}, and "close" if every way in needs
    the throw test.

    Every path is walked three times: standing, airborne (+0x38 set) and guarding (+0x158 set). A `tst.b` of either
    byte decides the branch after it; a called gate is judged the same way (its first instruction is the test:
    0x0290B2 refuses in the air, 0x0290BC on the ground, 0x0290C4 has none); any other branch goes both ways, and a
    branch back into [lo, hi] is a refusal. "guard" counts only the paths that asked for the block stun."""
    def gate(t, air):
        i, nxt = code.get(t)
        if i.mnemonic != "tstb" or i.operands != AIR:
            return True
        b = code.get(nxt)[0].mnemonic
        return not (b.startswith("bne") and air or b.startswith("beq") and not air)

    out, far = {}, set()
    for mode in ("ground", "air", "guard"):
        air, guard = mode == "air", mode == "guard"
        stack, seen = [(h, None, None, False, False)], set()
        while stack:
            a, move, zero, asked, close = stack.pop()        # zero: what the next beq / bne sees, when it is known
            while (a, move, zero, asked, close) not in seen:
                seen.add((a, move, zero, asked, close))
                i, nxt = code.get(a)
                m, o = i.mnemonic, i.operands or ""
                k = re.fullmatch(r"#(\d+),%fp@\(262\)", o)
                if k and m.startswith("move"):
                    move = int(k[1])
                if m in ("jsr", "jmp", "bsrw", "bsrs") and HEX.fullmatch(o):
                    if not gate(int(o, 16), air):
                        break
                    close = close or int(o, 16) == IN_RANGE
                if m in ("rts", "rte", "jmp"):
                    if move is not None and (asked or not guard):
                        out.setdefault(move, set()).add(mode)
                        far |= set() if close else {move}
                    break
                if BRANCH.match(m) or DBCC.match(m):
                    t = int(HEX.findall(o)[-1], 16)
                    taken = True if m.startswith("bra") else (m.startswith("beq") == zero if zero is not None and m[:3] in ("beq", "bne") else None)
                    zero = None
                    if taken is not False and not lo <= t <= hi:
                        if taken:
                            a = t
                            continue
                        stack.append((t, move, None, asked, close))
                    if taken:
                        break
                else:
                    zero = not air if m == "tstb" and o == AIR else not guard if m == "tstb" and o == GUARD else None
                    asked = asked or m == "tstb" and o == GUARD
                a = nxt
    return {i: w | (set() if i in far else {"close"}) for i, w in out.items()}


def where_from(code, pack, rows):
    """char -> move id -> the stances every handler that writes it accepts"""
    out, blocks = {}, {}
    for r in rows:
        cid = r["char_id"]
        if cid not in blocks:
            b = block_address(cid)
            blocks[cid] = (b, walk(pack, b)[1])
        for i, w in stances(code, int(r["handler"], 16), *blocks[cid]).items():
            out.setdefault(r["char"], {}).setdefault(i, set()).update(w)
    return out


def generate(shift=0):
    pack = load_pack("vsav")
    t = Tracer(pack)
    rows = json.loads(COSTS.read_text())["rows"]
    ids, names, problems = handler_ids(t.code, pack, rows), json.loads(NAMES.read_text())["characters"], []
    where = where_from(t.code, pack, rows)
    chars = {r["char"]: (r["char_id"], r["char"]) for r in rows}
    out = {}
    for char, (cid, like) in {**chars, **MORE}.items():
        have = t.move_ids(cid)
        problems += ["%s: a handler writes move id 0x%02X, which has no routine" % (char, i) for i in ids.get(char, {}) if i not in have]
        moves = []
        for i in have:
            loads, unknown, lost, ounknown, olost = {}, set(), set(), set(), set()
            for s in STRENGTHS:
                got, u, x, made = t.move(cid, (i + shift) % (2 * len(have)), s)
                got, unknown, lost = set(got), unknown | u, lost | x
                todo, met = list(made), set()
                while todo:                                          # what it creates, and what that creates
                    o = todo.pop()
                    if o in met:
                        continue
                    met.add(o)
                    g, u, x, more = t.object(cid, *o)
                    got |= g
                    ounknown |= {(o[0], a) for a in u}
                    olost |= {(o[0], a) for a in x}
                    todo += more
                for k in got:
                    loads.setdefault(k, []).append(STRENGTHS[s])
            opens = {STRENGTHS[s]: "%s-%d" % o for s in STRENGTHS for o in [t.opening(cid, (i + shift) % (2 * len(have)), s)] if o}
            by = ids[like].get(i, [])
            theirs = names[like].get("%02X" % i)
            alone = [r for r in by if sum(r in v for v in ids[like].values()) == 1 and r["move"] and not (theirs and " / " in r["move"])]
            name = " / ".join(dict.fromkeys(r["move"] for r in alone)) or (None if theirs and UNUSED.search(theirs) else theirs)
            moves.append({"id": i, "name": name and name.replace("~~", ""), "input": " / ".join(dict.fromkeys(r["input"] for r in by if not r["input"].startswith("("))) or None,
                          "stocks": by[0]["cost_stocks"] if by else None, "es_stocks": by[0]["es_cost_stocks"] if by else None,
                          "anims": [{"table": g, "index": n, **({} if len(v) == 4 else {"strengths": v})} for (g, n), v in sorted(loads.items())],
                          "opens_with": opens,
                          **({"from": sorted(where[like][i], reverse=True)} if i in where.get(like, {}) else {}),
                          **({"unknown": ["0x%06X" % a for a in sorted(unknown)]} if unknown else {}),
                          **({"not_followed": ["0x%06X" % a for a in sorted(lost)]} if lost else {}),
                          **({"object_unknown": ["type 0x%02X at 0x%06X" % a for a in sorted(ounknown | olost)]} if ounknown | olost else {})})
        out[char] = {"char_id": cid, "routine": "0x%06X" % t.routine(cid), "moves": moves}
    return {"_generator": "tools/vsav_special_anims.py", "evidence": "ROM: followed through each move's own code; `unknown` = a load whose number is not decided there",
            "characters": out}, problems


def labels_agree(doc):
    """(problems, how many hand labels were reached) for Demitri"""
    anims = json.loads((GAME / "anims.json").read_text())["characters"]["Demitri"]["animations"]
    labels = json.loads(HAND.read_text())["labels"]
    want = {}
    for a in anims:
        text = labels.get(a["addr"][2:], "")
        k = next((k for k in sorted(LABELS, key=len, reverse=True) if text.startswith(k)), None)
        if a["table"] == "anim-attacks" and k:
            want[a["index"]] = (LABELS[k], text)
    bad, reached = [], 0
    for i, (move, text) in sorted(want.items()):
        got = [m["id"] for m in doc["characters"]["Demitri"]["moves"] if any(a["table"] == "attacks" and a["index"] == i for a in m["anims"])]
        reached += bool(got)
        if got and got != [move]:
            bad.append("Demitri attacks-%d is labelled %r but was reached from move %s" % (i, text, ["0x%02X" % g for g in got]))
    if reached < MIN_LABELS:
        bad.append("only %d of %d hand labels were reached, expected at least %d" % (reached, len(want), MIN_LABELS))
    return bad, "%d of %d" % (reached, len(want))


def names_from(phobos):
    out = {}
    chars = {re.sub("[^a-z]", "", r["char"].lower()): r["char"] for r in json.loads(COSTS.read_text())["rows"]}
    for f in sorted((phobos / "scripts/state/char-moves").glob("*.lua")):
        if f.stem in chars:
            text = f.read_text()
            got = {m[1].upper(): m[2].strip() for m in re.finditer(r"^-- ([0-9A-F]{2}) = (.+)$", text, re.M)}
            got.update({"%02X" % int(m[1], 16): m[2] for m in re.finditer(r'\{\s*value\s*=\s*(0x[0-9A-Fa-f]+)\s*,\s*name\s*=\s*"([^"]+)"', text)})
            out[chars[f.stem]] = dict(sorted(got.items()))
    if len(out) != len(chars):
        raise SystemExit("no move list for %s in %s" % (sorted(set(chars.values()) - set(out)), phobos))
    return {"_generator": "tools/vsav_special_anims.py --names", "_evidence": "LABEL: phobos scripts/state/char-moves/*.lua, named by a person", "characters": out}


def text(doc):
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def summary(doc):
    ms = [m for c in doc["characters"].values() for m in c["moves"] if m["name"]]
    return "%d characters, %d named moves, %d with an animation, %d animation links, %d moves with a load that is not known" % (
        len(doc["characters"]), len(ms), sum(bool(m["anims"]) for m in ms), sum(len(m["anims"]) for m in ms), sum("unknown" in m for m in ms))


def stance_list(doc):
    """probes/nbneo/special-travel-stances.lua: which ways the recorder should try each input of its case list"""
    probe = CASES.read_text(), PROBE.read_text()
    inputs = {k for s in probe for k in re.findall(r"slug = '([^']+)'.*?input = '([^']+)'", s)}
    out = []
    for char, c in doc["characters"].items():
        slug, ways = char.lower().replace("-", ""), {}
        for m in c["moves"]:
            for i in (m["input"] or "").split(" / "):
                ways.setdefault(i, set()).update(m.get("from", []))
        out += ["  ['%s %s'] = '%s'," % (slug, i, "+".join(sorted(ways.get(i) or {"ground"}))) for s, i in sorted(inputs) if s == slug and char not in MORE]
    return ("-- GENERATED by tools/vsav_special_anims.py --write from games/vsav/special-anims.json (`from`): where each input's\n"
            "-- handlers accept a move [ROM].\nreturn {\n" + "\n".join(out) + "\n}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in ("write", "names", "check", "sabotage"):
        ap.add_argument("--" + f, action="store_true")
    ap.add_argument("--phobos", type=Path, default=Path.home() / "dev/anita/phobos")
    a = ap.parse_args()
    if a.names:
        NAMES.write_text(text(names_from(a.phobos)))
        print("wrote %s" % NAMES.relative_to(ROOT))
        return 0
    doc, bad = generate(2 if a.sabotage else 0)
    more, reached = labels_agree(doc)
    bad += more
    if a.write and not bad:
        OUT.write_text(text(doc))
        STANCES.write_text(stance_list(doc))
        print("wrote %s, %s" % (OUT.relative_to(ROOT), STANCES.relative_to(ROOT)))
    if a.check and (not OUT.exists() or OUT.read_text() != text(doc)):
        bad.append("%s is not what the ROM gives now (run --write)" % OUT.relative_to(ROOT))
    if a.check and (not STANCES.exists() or STANCES.read_text() != stance_list(doc)):
        bad.append("%s does not match the moves (run --write)" % STANCES.relative_to(ROOT))
    if not (a.write or a.check):
        for char, c in doc["characters"].items():
            print("\n%s (%s)" % (char, c["routine"]))
            for m in c["moves"]:
                print("  %02X %-34s %-16s %s%s" % (m["id"], m["name"], m["input"] or "", " ".join("%s-%d%s" % (
                    x["table"], x["index"], "(" + ",".join(s[0] for s in x["strengths"]) + ")" if "strengths" in x else "") for x in m["anims"]),
                    " +%d unknown" % len(m["unknown"]) if "unknown" in m else ""))
    for b in bad[:12]:
        print("FAIL " + b)
    print("vsav_special_anims %s: %s; Demitri's hand labels reached %s" % ("FAIL" if bad else "ok", summary(doc), reached))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

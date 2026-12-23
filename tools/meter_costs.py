#!/usr/bin/env python3
"""What every VSAV special move costs in meter stocks, decoded from each handler's code -- a number for every row.

    python3 tools/meter_costs.py                    # print the table
    python3 tools/meter_costs.py --write            # (re)write games/vsav/meter-costs.json
    python3 tools/meter_costs.py --check            # regenerate in memory; must equal the committed file, every
                                                    # text-stated cost must agree, and the spend-site census must hold
    python3 tools/meter_costs.py --check --sabotage # perturb one decoded cost: MUST exit 1
    python3 tools/meter_costs.py --callers          # every jsr/jmp/bsr to each gate entry in the program, and the
                                                    # spend-site classes -- which callers are attempt-block handlers

WHY. The move-priority pages say a move's meter cost only where their text parser found one; 36 of 150 rows said
nothing, which is ABSENT, not free (Q-Bee's QJ and +B were among them -- they call a third meter-check entry,
0x02924C, the page generator did not know). This tool reads the cost from the handler itself, so every row gets a
number, and 0 means "decoded: spends nothing", never "not looked at".

HOW, per handler [ROM, opcode view -- handlers are code]:
  * Every ACCEPTING path is enumerated: from the handler's entry, both sides of each conditional branch, through
    bra; a branch back into the character's attempt block is a REFUSAL (the path is dropped); rts / jmp end it.
  * Along each path: `cmpi.b #n,(0x109,a6)` / `tst.b (0x109,a6)` = the stocks REQUIRED; `subq.b #n,(0x109,a6)` =
    spent here; a call to the meter check (0x02923A ground, 0x029244 air, 0x02924C either) requires one and
    spends one (`subq.b #1` at 0x029304 / 0x02933E); 0x02918A (the button-sequence supers) has no stock test.
  * ES: a path that reads the button strength (0x02904A / 0x029062) and then reaches START_SPECIAL (0x02984C)
    is ES-capable -- two or three buttons with a stock give strength 6, and START_SPECIAL then spends one
    (0x029864). es_cost = the path's own cost + 1.
  * Every OTHER routine a path calls is explored (all branches, into its own calls) and must not touch +0x109;
    one that does stops the tool -- an unknown gate is never silently priced at 0.
  * All accepting paths of a handler must agree (Zabel's Death Voltage has two -- ground through 0x02923A, air
    through 0x02924C -- both 1); required must equal spent. Anything else stops the tool.
  * PINNED (below) holds the one handler the walk cannot price alone: Anakaris's Guard Cancel requires two
    punches itself, so its only version IS the ES one.

WHAT THE HANDLER WALK DOES NOT SEE, AND WHY THAT IS COVERED. A move's own state code runs after the handler, so a
stock could in principle be spent there. SPEND_SITES pins EVERY instruction in the program (opcode view,
0x000000-0x0C0000) that writes a player's +0x109, each classified; --check fails if the scan finds one more or one
fewer, or if a site classed `handler` is not on some row's accepting path, or a row's path reaches one classed
otherwise. Five a5-relative writes are the round timer (GLOBAL.ROUND_TIMER = a5+0x109), not a player's stocks.

The rows are the move-priority DATA tiddlers' (wiki/tiddlers/vsav/move-priority-data-*.tid, tools/attempt_block_wiki.py)
-- the same 150 the fact database's `move` table holds. The text-stated cost (cps2/db/typed/movelist.meter_text)
is carried beside the decoded one and must agree wherever the text states one.
STDLIB ONLY.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.db.typed.movelist import meter_text  # noqa: E402
from tools.attempt_block_wiki import BRANCH, DBCC, HEX, Code, block_address, walk  # noqa: E402
from tools.vsav_names import PLAYER, ROUTINE  # noqa: E402

OUT = ROOT / "games" / "vsav" / "meter-costs.json"
DATA = ROOT / "wiki" / "tiddlers" / "vsav"
GENERATOR = "tools/meter_costs.py"
STK = "%%fp@(%d)" % PLAYER.METER_STOCKS                      # objdump: (0x109,a6)
METER = {ROUTINE.METER_CHECK: "meter check (ground)", ROUTINE.METER_CHECK_AIR: "meter check (air)",
         ROUTINE.METER_CHECK_ANY: "meter check (no airborne test)"}
SEQ = ROUTINE.SEQUENCE_SUPER_CHECK
STRENGTH = {ROUTINE.BUTTON_STRENGTH, ROUTINE.BUTTON_STRENGTH_KICK}
START = ROUTINE.START_SPECIAL
PATH_BUDGET = 400          # accepting paths per handler; exceeding it is an error, not a truncation
EXPLORE_BUDGET = 6000      # instructions explored below one called routine

# [ROM] the one handler the path walk cannot price on its own. Guarded on its bytes' disassembly.
PINNED = {
    0x03BBA2: {
        "cost": 1, "es": 1, "gate": "ES only", "gate_addr": START,
        "guard": [("tstb", STK), ("andiw", "#1792,%d0"), ("jsr", "0x2904a"), ("jmp", "0x2984c")],
        "how": "Anakaris's Guard Cancel requires a stock itself (`tst.b (0x109,a6)` at 0x03BBAE) and two or three "
               "punches (+0x126 & 0x700 must be 0x300 / 0x500 / 0x600 / 0x700), so 0x02904A always returns strength "
               "6 and START_SPECIAL spends the stock (0x029864): its only version is the ES one, costing 1.",
    },
}

# [ROM 2026-10-05] every instruction that writes a player's METER_STOCKS, classified. `handler` sites must lie on
# some row's accepting path; every other class must not be reached by any row's path.
SPEND_SITES = {
    0x027020: ("dark force", "Dark Force activation: sets +0x110/+0x111, sub-state 0x16, spends one"),
    0x02797C: ("second start path", "0x027954: sub-state 0x12 when +0x199, else 0x10 on strength 6 -- entered at "
                                    "0x027940 behind `btst #0,(0x243,a6)`, not from any attempt-block handler"),
    0x029304: ("gate", "the meter check's spend (grounded / no-airborne-test entries)"),
    0x02933E: ("gate", "the meter check's spend (the 0x02020400 state's branch)"),
    0x029864: ("gate", "START_SPECIAL: the ES spend when +0x102 == 6"),
    0x029A6C: ("gauge", "meter gauge overflow: a full bar becomes one more stock"),
    0x029A7E: ("gauge", "clamp to 3 (when +0x3B2)"),
    0x029A92: ("gauge", "clamp to 99"),
    0x029A9E: ("gauge", "gauge underflow: one stock back into the bar"),
    0x029AAA: ("gauge", "clear"),
    0x02C0DA: ("second start path", "common code behind a +0x241 jump table: requires a stock, 0x02CE30, 0x10, spends"),
    0x02C5EC: ("second start path", "the same shape, 0x12, spends one"),
    0x030122: ("handler", "Demitri's Midnight Pleasure"),
    0x03102A: ("second start path", "a local copy of START_SPECIAL's tail, entered at 0x030E3C behind +0x3B4"),
    0x031EBC: ("handler", "Gallon's LP MP 6 LK MK super"),
    0x0359F8: ("second start path", "a local copy, entered at 0x0359CC behind `btst #0,(0x243,a6)`"),
    0x0398DA: ("handler", "Morrigan's Finishing Shower"),
    0x039990: ("handler", "Morrigan's Darkness Illusion"),
    0x0399BE: ("handler", "Morrigan's Cryptic Needle"),
    0x0399E4: ("handler", "Morrigan's Valkyrie Turn"),
    0x03B7C2: ("precheck table", "Anakaris's move-id check table (before the attempt block): needs 2, spends 2, +0x199"),
    0x03B7EE: ("precheck table", "the same table: spends 3"),
    0x03BA94: ("handler", "Anakaris's Pharaoh Magic"),
    0x03BAD0: ("handler", "Anakaris's Pharaoh Salvation"),
    0x03BB0C: ("handler", "Anakaris's Pharaoh Decoration"),
    0x03BB48: ("unlisted handler", "0x03BB12: a 3-stock sequence super writing move id 0x1E -- on no attempt list; no "
                                   "absolute reference to it found"),
    0x044A9C: ("precheck table", "Aulbath's move-id check table: needs 3, spends 2"),
    0x044DE6: ("handler", "Aulbath's Direct Scissors"),
    0x046D80: ("handler", "Sasquatch's Big Banana"),
    0x048BDA: ("second start path", "CHAR_ID 0x0B's copy of 0x027954, behind `btst #0,(0x243,a6)`"),
    0x04B4E6: ("handler", "Lei-Lei's Tenraiha"),
    0x04C6AA: ("second start path", "Lei-Lei's copy of 0x027954 (spends d0 = 1 or 0), behind +0x3B4 / +0x243"),
    0x04DCD8: ("precheck table", "Lilith's move-id check table: needs 2, spends 1"),
    0x04DD92: ("handler", "Lilith's LI"),
    0x04DDD2: ("handler", "Lilith's Puppet Show"),
}
# [ROM] the one indirect jump a called routine makes: SPELL_OUT_CHECK (0x03E626, Anakaris's Spell of Turn - OUT)
# `jmp pc@(0x03E684,d1:w)` with d1 = the word at 0x03E684 + (byte at TABLE.SPITTABLE 0x03E644 + the spat object's
# id). Both tables are PC-relative reads, so the CODE view. Indices used by the byte table: 4, 6, 10, 16, 36.
JUMP_TABLES = {0x03E638: (0x03E684, (4, 6, 10, 16, 36))}
WRITES = re.compile(r"^(subq|subi|sub|addq|addi|add|move|clr|st|sf|neg|not)[bwl]?$")


def rows_from_data():
    """(char_id, slug, char name, n, handler, move text, input) for every row of every move-priority data tiddler."""
    out = []
    for f in sorted(DATA.glob("move-priority-data-*.tid")):
        head, body = f.read_text().split("\n\n", 1)
        fld = dict(re.findall(r"^([\w-]+): (.*)$", head, re.M))
        for r in json.loads(body)["rows"]:
            out.append((int(fld["char-id"], 16), fld["slug"], fld["char-name"], r["n"], int(r["handler"], 16),
                        r.get("move") or "", r.get("input") or ""))
    return out


class Explorer:
    """[ROM] does a routine (or anything it calls) touch METER_STOCKS? Cached per entry. -> (hits, unresolved)"""

    def __init__(self, code):
        self.code, self.memo = code, {}
        self.cc = (ROOT / ".cache" / "vsav" / "program-code.bin").read_bytes()     # CODE view: PC-relative tables

    def touches(self, entry):
        if entry in self.memo:
            return self.memo[entry]
        seen, work, hits, unresolved = set(), [entry], [], []
        while work:
            a = work.pop()
            while a not in seen:
                if len(seen) > EXPLORE_BUDGET:
                    raise SystemExit("0x%06X: exploration exceeded %d instructions" % (entry, EXPLORE_BUDGET))
                seen.add(a)
                i, nxt = self.code.get(a)
                m, o = i.mnemonic, i.operands or ""
                if o.endswith("@(265)") and not o.startswith("%a5") and "%a5@" not in o:
                    hits.append(a)
                if m in ("rts", "rte", "rtr"):
                    break
                if m in ("jsr", "jmp", "bsrw", "bsrs") or BRANCH.match(m) or DBCC.match(m):
                    if not HEX.fullmatch(o.split(",")[-1]):
                        if a in JUMP_TABLES:        # a pinned PC-relative jump table: explore every target
                            base, idx = JUMP_TABLES[a]
                            work += [base + int.from_bytes(self.cc[base + k:base + k + 2], "big", signed=True) for k in idx]
                        else:
                            unresolved.append(a)    # jmp (a0) / unpinned jump table: cannot follow statically
                        break
                    t = int(o.split(",")[-1], 16)
                    if t in STRENGTH:               # read-only use of +0x109 (ES or downgrade): known, not a gate
                        if m.startswith(("jmp", "bra")):
                            break
                        a = nxt
                        continue
                    if t in METER or t == START or t == SEQ:
                        hits.append(a)              # a gate reached through a callee: the caller must say so
                    if m.startswith("jmp") or m.startswith("bra"):
                        a = t
                        continue
                    work.append(t)
                a = nxt
        self.memo[entry] = (hits, unresolved)
        return self.memo[entry]


def accepting_paths(code, h, lo, hi):
    """[ROM] every path from handler entry `h` that does not branch back into [lo, hi] -> list of dicts."""
    done, stack = [], [(h, frozenset(), dict(need=0, spent=0, gates=(), strength=False, start=False, calls=()))]
    while stack:
        a, seen, st = stack.pop()
        while True:
            if a in seen:
                raise SystemExit("handler 0x%06X: a loop at 0x%06X -- the path walk does not price loops" % (h, a))
            seen = seen | {a}
            i, nxt = code.get(a)
            m, o = i.mnemonic, i.operands or ""
            mm = re.fullmatch(r"#(\d+)," + re.escape(STK), o)
            if mm and m.startswith("cmpi"):
                st = dict(st, need=max(st["need"], int(mm.group(1))))
            elif o == STK and m.startswith("tst"):
                st = dict(st, need=max(st["need"], 1))
            elif mm and m.startswith("subq"):
                st = dict(st, spent=st["spent"] + int(mm.group(1)))
            elif STK in o and WRITES.match(m):
                raise SystemExit("handler 0x%06X: %s %s at 0x%06X -- a stock write the walk does not price" % (h, m, o, a))
            if m in ("rts", "rte"):
                done.append(st)
                break
            if m in ("jsr", "jmp", "bsrw", "bsrs"):
                if not HEX.fullmatch(o):
                    raise SystemExit("handler 0x%06X: %s %s at 0x%06X -- indirect, not followed" % (h, m, o, a))
                t = int(o, 16)
                if t in METER:
                    st = dict(st, need=max(st["need"], 1), spent=st["spent"] + 1, gates=st["gates"] + (t,))
                elif t == SEQ:
                    st = dict(st, gates=st["gates"] + (t,))
                elif t in STRENGTH:
                    st = dict(st, strength=True)
                elif t == START:
                    st = dict(st, start=True)
                else:
                    st = dict(st, calls=st["calls"] + (t,))
                if m == "jmp":
                    done.append(st)
                    break
                a = nxt
                continue
            if BRANCH.match(m) or DBCC.match(m):
                t = int(HEX.findall(o)[-1], 16)
                back = lo <= t <= hi
                if m.startswith("bra"):
                    if back:
                        break                       # refusal
                    a = t
                    continue
                if not back:
                    stack.append((t, seen, st))
                    if len(stack) + len(done) > PATH_BUDGET:
                        raise SystemExit("handler 0x%06X: more than %d paths" % (h, PATH_BUDGET))
            a = nxt
    return done


def decode(pack, code, ex, cid, h, lo, hi):
    """[ROM] -> (cost, es_cost or None, gate kind, gate addr, required, how, paths, sites reached)."""
    paths = accepting_paths(code, h, lo, hi)
    if not paths:
        raise SystemExit("handler 0x%06X: no accepting path" % h)
    for p in paths:
        for t in p["calls"]:
            hits, unres = ex.touches(t)
            if unres:
                raise SystemExit("handler 0x%06X calls 0x%06X, which jumps indirectly at %s -- not followed; pin it "
                                 "in JUMP_TABLES" % (h, t, ", ".join("0x%06X" % x for x in unres)))
            if hits:
                raise SystemExit("handler 0x%06X calls 0x%06X, which touches +0x109 at %s -- an unknown gate"
                                 % (h, t, ", ".join("0x%06X" % x for x in hits)))
    if h in PINNED:
        pin = PINNED[h]
        got = [(i.mnemonic, i.operands) for i in dasm.iter_disassembly(pack, h, h + 0x60, view="opcode")]
        if not all(g in got for g in pin["guard"]):
            raise SystemExit("PINNED 0x%06X: the instructions it was decoded from are not there" % h)
        return pin["cost"], pin["es"], pin["gate"], pin["gate_addr"], pin["cost"], pin["how"], len(paths)
    kinds = {(p["need"], p["spent"], p["strength"] and p["start"]) for p in paths}
    if len(kinds) != 1:
        raise SystemExit("handler 0x%06X: accepting paths disagree %s" % (h, sorted(kinds)))
    need, spent, es = kinds.pop()
    if need != spent:
        raise SystemExit("handler 0x%06X: requires %d stocks but spends %d" % (h, need, spent))
    gates = sorted({g for p in paths for g in p["gates"]})
    meter = [g for g in gates if g in METER]
    if meter:
        kind, addr = "meter check", meter[0]
        how = "%s; %s" % (", ".join("%s 0x%06X" % (METER[g], g) for g in meter),
                          "requires and spends one" if spent == 1 else
                          "the handler requires %d (cmpi.b) and spends %d more itself" % (spent, spent - 1))
    elif SEQ in gates:
        kind, addr = "sequence super", SEQ
        how = "0x02918A (no stock test); the handler requires and spends %d itself" % spent
    elif spent:
        kind, addr = "inline", h
        how = "the handler requires and spends %d itself, with no shared check" % spent
    elif es:
        kind, addr = "ES via START_SPECIAL", START
        how = "free with one button; two or three of the family with a stock -> strength 6, START_SPECIAL spends one"
    else:
        kind, addr = "none", None
        how = "no path reads or spends a stock" + (
            " (it reads the button strength, but no path reaches START_SPECIAL)" if any(p["strength"] for p in paths) else "")
    return spent, (spent + 1 if es else None), kind, addr, need, how, len(paths)


def reached_sites(code, h, lo, hi):
    """the stock-write addresses on the handler's own accepting paths (no callees)."""
    return {a for a in handler_code(code, h, lo, hi)
            if STK in (code.get(a)[0].operands or "") and WRITES.match(code.get(a)[0].mnemonic)
            and (code.get(a)[0].operands or "").endswith(STK)}


def handler_code(code, h, lo, hi):
    """every instruction address the handler's own control flow reaches (refusal branches and callees excluded)."""
    seen, work = set(), [h]
    while work:
        a = work.pop()
        while a not in seen:
            seen.add(a)
            i, nxt = code.get(a)
            m, o = i.mnemonic, i.operands or ""
            if m in ("rts", "rte") or m == "jmp":
                break
            if BRANCH.match(m) or DBCC.match(m):
                t = int(HEX.findall(o)[-1], 16)
                if lo <= t <= hi:
                    if m.startswith("bra"):
                        break
                elif m.startswith("bra"):
                    a = t
                    continue
                else:
                    work.append(t)
            a = nxt
    return seen


def spend_scan(pack):
    """[ROM] every instruction in 0x000000-0x0C0000 (opcode view) that WRITES some register's +0x109, a5 excluded."""
    out = []
    for i in dasm.iter_disassembly(pack, 0x000000, 0x0C0000, view="opcode"):
        o = i.operands or ""
        if o.endswith("@(265)") and "%a5@" not in o and WRITES.match(i.mnemonic):
            out.append(i.addr)
    return out


def generate():
    pack = load_pack("vsav")
    code, ex = Code(pack), Explorer(Code(pack))
    rows, blocks, problems = [], {}, []
    for cid, slug, cname, n, h, move, inp in rows_from_data():
        if cid not in blocks:
            b = block_address(cid)
            _, end, _, _ = walk(pack, b)
            blocks[cid] = (b, end)
        lo, hi = blocks[cid]
        cost, es, kind, addr, need, how, npaths = decode(pack, code, ex, cid, h, lo, hi)
        name, t_es, t_stocks = meter_text(move)
        rows.append({"char_id": cid, "char": cname, "slug": slug, "n": n, "handler": "0x%06X" % h, "move": name,
                     "input": inp, "cost_stocks": cost, "es_cost_stocks": es, "gate": kind,
                     "gate_addr": None if addr is None else "0x%06X" % addr, "required_stocks": need,
                     "accepting_paths": npaths, "how": how, "evidence": "ROM",
                     "sites": sorted("0x%06X" % s for s in reached_sites(code, h, lo, hi)),
                     "text_stocks": t_stocks, "text_es": t_es})
        if t_stocks is not None and t_stocks != cost:
            problems.append("#%d %s %s: text says %d stocks, decoded %d" % (n, cname, name, t_stocks, cost))
        if t_es != (es is not None):
            problems.append("#%d %s %s: text ES %s, decoded ES %s" % (n, cname, name, t_es, es is not None))
    # the census: every stock write in the program, classified
    scan = spend_scan(pack)
    if set(scan) != set(SPEND_SITES):
        problems.append("spend-site census differs from SPEND_SITES: extra %s, missing %s" % (
            sorted("0x%06X" % x for x in set(scan) - set(SPEND_SITES)),
            sorted("0x%06X" % x for x in set(SPEND_SITES) - set(scan))))
    on_rows = {int(s, 16) for r in rows for s in r["sites"]}
    for a, (cls, _) in SPEND_SITES.items():
        if cls == "handler" and a not in on_rows:
            problems.append("SPEND_SITES 0x%06X is classed `handler` but no row's path reaches it" % a)
        if cls != "handler" and a in on_rows:
            problems.append("SPEND_SITES 0x%06X is classed `%s` but a row's path reaches it" % (a, cls))
    from collections import Counter
    summary = {"rows": len(rows),
               "cost_stocks": {str(k): v for k, v in sorted(Counter(r["cost_stocks"] for r in rows).items())},
               "es_capable": sum(r["es_cost_stocks"] is not None for r in rows),
               "es_cost_stocks": {str(k): v for k, v in sorted(Counter(r["es_cost_stocks"] for r in rows
                                                                        if r["es_cost_stocks"] is not None).items())},
               "gate": dict(sorted(Counter(r["gate"] for r in rows).items())),
               "text_states_cost": sum(r["text_stocks"] is not None for r in rows)}
    doc = {"_generator": GENERATOR, "game": "vsav",
           "about": "Meter cost of every attempt-block special, decoded from its handler (opcode view). cost_stocks = "
                    "stocks the move as normally input spends (0 = decoded: spends none); es_cost_stocks = its ES "
                    "version's cost, null when the handler has no ES version (not unknown). See " + GENERATOR + ".",
           "summary": summary,
           "spend_sites": [{"addr": "0x%06X" % a, "class": c, "what": w} for a, (c, w) in sorted(SPEND_SITES.items())],
           "rows": rows}
    return doc, problems


def callers(doc):
    """[ROM] program-wide callers of each gate entry (opcode view, 0x000000-0x0C0000), split by whether the call
    sits inside a decoded row's handler (between its entry and the instruction after its last accepting exit)."""
    from collections import Counter, defaultdict
    pack = load_pack("vsav")
    entries = dict(METER)
    entries.update({SEQ: "sequence super check", START: "START_SPECIAL"})
    entries.update({t: "button strength" for t in STRENGTH})
    hits = defaultdict(list)
    for i in dasm.iter_disassembly(pack, 0x000000, 0x0C0000, view="opcode"):
        if i.mnemonic in ("jsr", "jmp", "bsrw", "bsrs") and HEX.fullmatch(i.operands or ""):
            t = int(i.operands, 16)
            if t in entries:
                hits[t].append(i.addr)
    code, inside, blocks = Code(pack), set(), {}
    for r in doc["rows"]:
        cid = r["char_id"]
        if cid not in blocks:
            b = block_address(cid)
            blocks[cid] = (b, walk(pack, b)[1])
        inside |= handler_code(code, int(r["handler"], 16), *blocks[cid])
    on_row = inside.__contains__
    for t in sorted(entries):
        v = hits.get(t, [])
        out = [a for a in v if not on_row(a)]
        print("0x%06X %-32s %3d callers, %3d inside a row's handler; elsewhere: %s" % (
            t, entries[t], len(v), len(v) - len(out), " ".join("0x%06X" % a for a in out) or "-"))
    print("spend sites by class: %s" % json.dumps(dict(sorted(Counter(c for c, _ in SPEND_SITES.values()).items()))))
    return 0


def text(doc):
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    ap.add_argument("--callers", action="store_true")
    a = ap.parse_args(argv)
    if not (ROOT / ".cache" / "vsav" / "program-code.bin").exists():
        print("meter_costs SKIP -- no .cache/vsav image")
        return 0
    doc, problems = generate()
    if a.callers:
        return callers(doc)
    if a.sabotage:
        doc["rows"][0]["cost_stocks"] += 1
        doc["rows"][0]["text_stocks"] = doc["rows"][0]["text_stocks"] or 1
        problems += ["SABOTAGE: %s" % p for p in [
            "#%d %s: text %s, decoded %s" % (r["n"], r["move"], r["text_stocks"], r["cost_stocks"])
            for r in doc["rows"][:1] if r["text_stocks"] != r["cost_stocks"]]]
    if a.write:
        if problems:
            for p in problems:
                print("meter_costs: " + p)
            return 1
        OUT.write_text(text(doc))
        print("wrote %s -- %s" % (OUT.relative_to(ROOT), json.dumps(doc["summary"])))
        return 0
    if a.check:
        if not OUT.exists() or OUT.read_text() != text(doc):
            problems.append("%s differs from a fresh generation (run --write)" % OUT.relative_to(ROOT))
        for p in problems:
            print("meter_costs: " + p)
        print("meter_costs %s -- %s" % ("ok" if not problems else "FAIL", json.dumps(doc["summary"])))
        return 1 if problems else 0
    for r in doc["rows"]:
        print("%-9s #%-2d %s %-28s %-16s cost %d  ES %-4s %-22s %s" % (
            r["slug"], r["n"], r["handler"], (r["move"] or "-")[:28], r["input"][:16], r["cost_stocks"],
            "-" if r["es_cost_stocks"] is None else r["es_cost_stocks"], r["gate"], r["how"]))
    for p in problems:
        print("PROBLEM " + p)
    print(json.dumps(doc["summary"]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

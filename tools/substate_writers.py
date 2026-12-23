#!/usr/bin/env python3
"""Every instruction that puts a player into sub-state 0x0E / 0x10 / 0x12 -- why none of them is exclusive.

    python3 tools/substate_writers.py            # list the writers, grouped by sub-state
    python3 tools/substate_writers.py --check    # the scan must reproduce PINNED exactly (counts and the 0x10 list)
    python3 tools/substate_writers.py --check --sabotage   # drop one 0x10 writer from the scan: MUST exit 1

[ROM] PLAYER.SUB_STATE (+0x06) values SUB_STATE.SPECIAL (0x0E), ES_SPECIAL (0x10) and METER_MOVE (0x12) are each
written in many places, not only by the special-move paths that gave them their names. The scan disassembles the
program (opcode view, 0x000000-0x0C0000, linearly) and keeps two shapes, either address register:
    move.l #0x02xxSS00,(0x4,An)     -- the whole state long, sub-state SS
    move.b #SS,(0x6,An)             -- the sub-state byte alone
So a witness may read `sub == 0x10` as "an ES special" only right after a special attempt -- a predicate, not a
constant (wiki "How the Game Chooses a Special Move"). The pinned 0x10 list is classified below: every long write
is meter-gated (an ES-type path); the four byte writes change +0x06 inside a move already under way.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools.vsav_names import SUB_STATE  # noqa: E402

VALUES = (SUB_STATE.SPECIAL, SUB_STATE.ES_SPECIAL, SUB_STATE.METER_MOVE)
LONG = re.compile(r"#(\d+),%(?:fp|a[0-6])@\(4\)")
BYTE = re.compile(r"#(\d+),%(?:fp|a[0-6])@\(6\)")
SCAN_END = 0x0C0000

# [ROM 2026-10-04] the scan's result. Counts per sub-state, and every 0x10 writer with what it is.
PINNED_COUNTS = {0x0E: 53, 0x10: 12, 0x12: 55}
PINNED_ES = {
    0x027962: "shared ES path (sibling entry of START_SPECIAL; stock spent at 0x02797C when +0x102 == 6)",
    0x02985C: "shared ES path, ROUTINE.START_SPECIAL (stock spent at 0x029864)",
    0x02C0BE: "meter-gated, no strength check: requires a stock (+0x109), calls 0x02CE30, spends one; generic meter action, not identified",
    0x031022: "character-local copy of the START_SPECIAL tail: 0x0E, then 0x10 if +0x102 == 6, stock spent at 0x03102A",
    0x0359FC: "character-local copy of the START_SPECIAL tail: 0x10 if +0x102 == 6, stock spent at 0x0359F8",
    0x038ED4: "character-local copy of the START_SPECIAL tail: 0x10 if +0x102 == 6 (no spend at this site)",
    0x042020: "meter-gated, no strength check: requires a stock, writes 0x10 (Bishamon's region; no spend at this site)",
    0x048BBE: "copy of the 0x027954 shape: 0x12 first; +0x199 routes to 0x10 when +0x102 == 6, stock spent at 0x048BDA",
    0x033E8E: "byte write, no stock spend near -- a move's internal step? (Victor's region)",
    0x033EE8: "byte write, no stock spend near (Victor's region)",
    0x033EFE: "byte write, no stock spend near (Victor's region)",
    0x038218: "byte write, no stock spend near (Morrigan's region)",
}


def scan():
    pack = load_pack("vsav")
    hits = {v: [] for v in VALUES}
    for i in dasm.iter_disassembly(pack, 0x000000, SCAN_END, view="opcode"):
        o = i.operands or ""
        m = LONG.fullmatch(o)
        if i.mnemonic == "movel" and m:
            v = int(m.group(1))
            if v >> 24 == 0x02 and (v >> 8) & 0xFF in hits:
                hits[(v >> 8) & 0xFF].append((i.addr, "move.l #0x%08X" % v))
        m = BYTE.fullmatch(o)
        if i.mnemonic == "moveb" and m and int(m.group(1)) in hits:
            hits[int(m.group(1))].append((i.addr, "move.b #0x%02X" % int(m.group(1))))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    hits = scan()
    if a.sabotage:
        hits[SUB_STATE.ES_SPECIAL] = hits[SUB_STATE.ES_SPECIAL][1:]
    if not a.check:
        for v in VALUES:
            print("sub-state 0x%02X: %d writers" % (v, len(hits[v])))
            for addr, what in hits[v]:
                note = PINNED_ES.get(addr, "") if v == SUB_STATE.ES_SPECIAL else ""
                print("  0x%06X  %-22s %s" % (addr, what, note))
        return 0
    bad = []
    for v, n in PINNED_COUNTS.items():
        if len(hits[v]) != n:
            bad.append("sub-state 0x%02X: %d writers, pinned %d" % (v, len(hits[v]), n))
    got = {addr for addr, _ in hits[SUB_STATE.ES_SPECIAL]}
    if got != set(PINNED_ES):
        bad.append("0x10 writers differ: extra %s, missing %s" % (
            sorted("0x%06X" % x for x in got - set(PINNED_ES)), sorted("0x%06X" % x for x in set(PINNED_ES) - got)))
    for b in bad:
        print("substate_writers: " + b)
    print("substate_writers %s -- 0x0E %d, 0x10 %d, 0x12 %d writers" % (
        "ok" if not bad else "FAIL", len(hits[0x0E]), len(hits[0x10]), len(hits[0x12])))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Every throw of Street Fighter Alpha 3 with its box: found in the ROM's code, and checked against throws made in the running game.

    python3 tools/sfa3_throws.py --gather <outputs of probes/nbneo/sfa3-throws.lua>     # -> games/sfa3/sources/throws.txt
    python3 tools/sfa3_throws.py                                                        # check
    python3 tools/sfa3_throws.py --list

[ROM] A throw is no part of a frame here. Its own code calls one of the routines from 0x02E3E0 to 0x02E714 with a row of the attack table in d0; the
box in that row has to meet the opponent's PUSH box (0x024936, by no more than touching, and on the ground or in the air as the routine asks).
So the box a throw looks for is the push box, and it says nothing about the picture the thrower is on.

PASS: exit 0. Every throw tried came out exactly when the boxes meet, and every row the game used was found in that character's code.
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import anim_from_rom as A  # noqa: E402

SOURCE = ROOT / "games/sfa3/sources/throws.txt"
CODE_TABLE = 0x0DCB92           # character -> its code
GROUND, AIR, EITHER = "ground", "air", ""
# routine: whom it takes. By +0x31, "off the ground", of the opponent [ROM]
ROUTINES = {0x02E3E0: GROUND, 0x02E3FE: GROUND, 0x02E5D4: EITHER, 0x02E5F0: AIR, 0x02E614: AIR, 0x02E636: AIR, 0x02E6EC: EITHER, 0x02E700: GROUND, 0x02E714: EITHER}


def rows_before(code, at):
    """the attack rows d0 can hold at `at`, read backwards from the instructions that set it; () = worked out by the code"""
    w = lambda k: int.from_bytes(code[at - k:at - k + 2], "big")
    if w(2) >> 8 == 0x70:                                         # moveq #b,d0
        if w(4) == 0x6702 and w(10) >> 8 == 0x70 and w(8) == 0x4A2E:       # moveq #a,d0; tst.b (d16,a6); beq over the second one
            return (w(10) & 255, w(2) & 255)
        return (w(2) & 255,)
    if w(4) == 0x303C:                                            # move.w #b,d0
        return (w(2) & 255,)
    if w(6) == 0x203C:                                            # move.l #b,d0, perhaps after the same choice
        if w(8) == 0x6706 and w(18) == 0x203C:
            return (w(14) & 255, w(2) & 255)
        return (w(2) & 255,)
    if w(4) == 0x0600 and w(6) == 0xE208 and w(10) == 0x102E and w(8) == 0x0082:      # d0 = strength / 2 + b
        return tuple((w(2) & 255) + k for k in range(3))
    return ()


def throws(code, data):
    """{character number: [(address of the call, whom it takes, rows)]}. Characters that share code share its throws"""
    long = lambda a: int.from_bytes(data[a:a + 4], "big")
    start = {n: long(CODE_TABLE + 4 * n) for n in range(32)}
    ends = sorted(set(start.values()))
    out = {}
    for n, a in start.items():
        end = next((e for e in ends if e > a), a + 0x3800)
        out[n] = [(at, ROUTINES[r], rows_before(code, at)) for at in range(a, end, 2)
                  if code[at:at + 2] == b"\x4e\xb9" and (r := int.from_bytes(code[at + 2:at + 6], "big")) in ROUTINES]
    both = out[17] + out[19]                                      # one character in two styles: the first number's code ends in the second's
    return {**out, 17: both, 19: both}


def meets(data, one, row, turned, other, push, faces, x, y, more=0):
    t, o = A.box_tables_for_char(data, one, 0), A.box_tables_for_char(data, other, 0)
    ax, ay, arx, ary = A.box_entry(data, t["attack"], row, "attack")
    bx, by, brx, bry = A.box_entry(data, o["push_throw"], push, "push_throw")
    return abs(x + (-bx if faces else bx) - (-ax if turned else ax)) <= arx + brx + more and abs(y + by - ay) <= ary + bry


def tried(text):
    """(character, opponent, input, row, x, y, threw, turned, push box id, turned) of every recorded test"""
    for line in text.splitlines():
        f = line.split("|")
        yield int(f[0]), int(f[1]), f[2], int(f[3]), *map(int, f[4].split(",")), f[5] == "yes", int(f[6]), *map(int, f[7].split(","))


def main():
    if sys.argv[1:2] == ["--gather"]:
        lines = [x.removeprefix("throw|") for p in sys.argv[2:] for x in Path(p).read_text().splitlines()]
        assert not any("ERR" in x for x in lines), "a probe failed"
        SOURCE.write_text("\n".join(sorted((x for x in lines if x.count("|") > 5), key=lambda x: (int(x.split("|")[0]), x))) + "\n")
        return 0
    code, data = A._buf("sfa3", "code"), A._buf("sfa3", "data")
    found = throws(code, data)
    if "--list" in sys.argv:
        for n, calls in found.items():
            for at, whom, rows in calls:
                print("%2d 0x%06X %-6s %s" % (n, at, whom or "either", rows or "worked out by the code"))
        return 0
    n = wrong = loose = 0
    used = defaultdict(set)
    for who, other, what, row, x, y, threw, turned, push, faces in tried(SOURCE.read_text()):
        n += 1
        wrong += threw != meets(data, who, row, turned, other, push, faces, x, y)
        loose += threw != meets(data, who, row, turned, other, push, faces, x, y, 1)
        used[who].add(row)
    unknown = {w: sorted(r - {q for c in found[w] for q in c[2]}) for w, r in used.items() if r - {q for c in found[w] for q in c[2]}}
    ok = n > 3000 and not wrong and loose >= 40 and not unknown
    print("%d tests by %d characters, %d not as the boxes say (with boxes a pixel wider: %d); rows not found in the code: %s -- %s" % (n, len(used), wrong, loose, unknown or "none", "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

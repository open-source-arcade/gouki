#!/usr/bin/env python3
"""Street Fighter Alpha 3 in the air: the game's rules, as functions, held against what probes/nbneo/sfa3-air.lua recorded in the running game.

    python3 tools/sfa3_air.py                                    # PASS: "... all as the rules say" and exit 0; a line for every difference otherwise
    python3 tools/sfa3_air.py --gather <part>-<ism>,<ism>.txt ... # makes games/sfa3/sources/air.txt out of recordings, the files named by PROBE_PART and PROBE_ISM
    python3 tools/sfa3_air.py --blocks                           # needs the ROM: which attacks can be blocked standing, crouching, in the air

Rules [ROM], P = a player's data (0xFF8400, 0xFF8800). wiki/tiddlers/sfa3/sfa3-in-the-air-hits-recovery-and-juggles.tid explains them.
"""
from __future__ import annotations

import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SOURCE = ROOT / "games/sfa3/sources/air.txt"
A, V, X = 0, 1, 255                                    # P+0x132
FULL = 144                                             # P+0x11E, the meter
DAMAGE = 0x0241B8                                      # in the code: what V-ism loses and X-ism gains, by the damage of the hit


def recovers(buttons):
    """buttons: 1 to 6. [0x02B350] two punches or more, pressed or let go on the same tick"""
    return len({1, 2, 3} & set(buttons)) >= 2


def high_enough(pixels, sideways):
    """[0x02B3A4] The code also has 32 for one of the two sides, but asks a register that is 0 at that point: it is 16 for both"""
    return pixels > (16 if sideways else 48)


UNTOUCHED = {"no": 12, "left": 10, "right": 14}        # ticks P+0x25D begins with [0x02B4BA]; the opponent is on the left here, so right is away


def custom_combo(meter):
    """(ticks the V-ism mode lasts, ticks nobody can hit its owner at the start), or None. [0x02E096, 0x02F796, 0x027CEC]"""
    if meter < FULL // 2:
        return None
    return (462, 18) if meter == FULL else (3 * meter, meter // 16 + 8)


def rolls(buttons, pixels):
    """[0x029894] two kicks or more on this very tick"""
    return len({4, 5, 6} & set(buttons)) >= 2 and 0 <= pixels < 80


def air_block(ism, attack):
    """attack: "ground" = a normal from the ground, "air" = one from a jump. [0x02AB54, and bit 2 of byte 0x15 of an attack's row at 0x023E26]"""
    return ism != X and attack == "air"


def fields(text):
    return {k: v if k in "sa" else int(v) for k, v in (q.split("=") for q in text.split())}


def recordings(text):
    """{(part, attacker's ism, victim's ism): {case: [(tick, {name: value})] or [text, ...]}}"""
    out = {}
    for line in text.splitlines():
        if line.startswith("#") or not line:
            continue
        where, case, *rest = line.split("|")
        part, a, v = re.fullmatch(r"(\w+)-(\d+),(\d+)", where).groups()
        cases = out.setdefault((part, int(a), int(v)), collections.defaultdict(list))
        if len(rest) == 2 and "=" in rest[1]:
            cases[case].append((int(rest[0]), fields(rest[1])))
        elif rest[0] != "-":
            cases[case].append(rest)
        else:
            cases[case]
    return out


def check(R):
    """-> (how many facts agreed, by rule; the differences)"""
    good, bad = collections.Counter(), []

    def want(rule, case, is_, should):
        if is_ == should:
            good[rule] += 1
        else:
            bad.append("%s: %s is %s, the rule says %s" % (rule, case, is_, should))

    recovered = lambda l: [(t, f) for t, f in l if f["s"] == "02000610"]
    for (part, a, v), cases in R.items():
        for case, l in cases.items():
            q = case.split(",")
            if part == "hits" and l:
                f = l[min(2, len(l) - 1)][1]
                want("a normal flips a jumper upright, a counter hit makes a long fall", case, (f["c"], f["j"]), (13, 1) if f["k"] else (12, 0))
                if f["c"] == 12:
                    want("flipped upright: cannot be hit again on the way down", case, any(g["n"] for _, g in l), True)
            elif part == "inputs" and l:
                pressed = [int(c) for c in re.findall(r"\d", q[1])] if q[1].startswith("press") else None
                want("two punches", case, bool(recovered(l)), recovers(pressed) if pressed else q[1] != "early 2" and int((q[1].split() + ["99"])[1] if q[1].startswith("early") else 99) >= 13)
            elif part == "exact" and case.startswith("tested"):
                heights = [int(h) for h in l[0][0].split()]
                side = q[1] in ("left", "right")
                if heights:
                    other = cases["exact" + case[6:]]
                    want("how high", case, bool(recovered(other)), any(high_enough(h, side) for h in heights))
                    want("how high", case + ", tries", len([h for h in heights if high_enough(h, side)]), int(any(high_enough(h, side) for h in heights)))
                    if recovered(other):
                        want("untouched while recovering", case, 0 <= UNTOUCHED.get(q[1], 12) - max(f["i"] for _, f in recovered(other)) <= 1, True)
            elif part == "floor":
                buttons, at = [int(c) for c in q[2].split("+")], int(q[3])
                rolled = any(f["s"].startswith("0210") for _, f in l)
                if len(buttons) == 1 or 1 in buttons:
                    want("a roll takes two kicks", case, rolled, False)
                elif rolled:
                    before = [f["h"] for t, f in l if f["s"].startswith("0210")][0]
                    want("a roll begins near the floor", case, rolls(buttons, before), True)
                    want("a roll is up sooner", case, l[-1][0] < 120, True)
            elif part in ("juggle", "corner", "custom") and not case.startswith("running"):
                for (t, f), (_, g) in zip(l, l[1:]):
                    if f["w"] == 2 and g["u"] > f["u"] and not f["n"]:
                        want("the wall: one more hit counts as the last", case + " tick %d" % t, g["w"], 3)
                    if f["w"] == 3 and g["w"] < 3:
                        want("the wall: after it nobody can hit", case + " tick %d" % t, g["n"], 1)
                    if f["n"] and g["n"]:
                        want("who cannot be hit is not", case + " tick %d" % t, g["u"] <= f["u"], True)
            elif part == "block" and l:
                kind = q[1].split()[0]
                f = l[min(1, len(l) - 1)][1]
                if f["h"] > 0 and kind != "fireball" or kind == "fireball" and len(q) > 2 and f["h"] > 0:
                    want("blocking in the air", "%s, ism %d" % (case, v), f["c"] == 255, air_block(v, "air" if kind in ("air", "fireball") else "ground"))
            elif part == "timer":
                meter = int(re.search(r"\d+", case)[0])
                b, on, lasts, timer, safe, still, after = l[0]
                same = b in ("1+4", "2+5", "3+6")
                rule = custom_combo(meter) if a == V and same else None
                got = None if on == "on nil" else (int(lasts.split()[1]) - 1, int(safe.split()[-1]))
                close = got and rule and all(abs(x - y) <= 1 for x, y in zip(got, rule))          # looked at once a frame: one tick more or less at an end
                want("the V-ism mode", "%s %s ism %d" % (case, b, a), rule if close else got, rule)
    table = {b: b // 5 for b in range(40)}
    base, weak, strong, soft = (R.get(k) for k in (("damage", A, A), ("damage", V, A), ("damage", X, A), ("damage", A, X)))
    if base and weak and strong and soft:
        health = lambda cases, case: int(cases[case][0][0].split()[1])
        for case in ("hit 1", "hit 2", "hit 4", "hit 5", "fireball hit"):                        # Ryu's two hard ones are other attacks in the other isms
            n = health(base, case)
            want("V-ism hits for less, X-ism for more", case, (health(weak, case) < n < health(strong, case), abs(health(strong, case) - n - table[n]) <= 1), (True, True))
        for case in base:
            if case.startswith("hit"):
                want("X-ism has the bigger guard meter", case, (int(soft[case][0][2].split()[2][:-1]), int(base[case][0][2].split()[2][:-1])), (76, 60))
    return good, bad


def blocks():
    """{kind of table: Counter((normal, special or super, the bits)))}: bit 0 cannot be blocked standing, 1 crouching, 2 in the air"""
    from cps2 import anim
    from tools import anim_from_rom
    rom = anim_from_rom._buf("sfa3", "data")
    long, word = (lambda a: int.from_bytes(rom[a:a + 4], "big")), (lambda a: int.from_bytes(rom[a:a + 2], "big"))
    out = collections.defaultdict(collections.Counter)
    for t in anim.build_tables(rom, anim.viewer_tables(rom))[0]:
        if t["metaCharId"] is None:
            continue
        lists = long(long(0x0DD012 + 4 * t["metaCharId"]) + (4 if t["ism"] == "X" else 0))      # by character, then by ism: A, X, V [0x02AD46]
        for e in t["entries"]:
            for r in {rom[f["addr"] + 9] for f in e["frames"]} - {0}:
                row = lists + word(lists + 8) + 32 * r
                out[t["columnLabelLong"]][("normal", "special", "super")[min(rom[row + 19], 2)], rom[row + 21] & 7] += 1
    return out


def gather(paths):
    keep = ["# Alpha 3 in the air and its isms: probes/nbneo/sfa3-air.lua, the parts and isms (attacker's, victim's) at the start of each line; Akuma against Akuma (id 2). Made by tools/sfa3_air.py --gather"]
    for p in sorted(map(Path, paths)):
        last, lines = None, p.read_text().splitlines()
        short = p.stem.startswith(("exact", "floor", "inputs"))              # of these only the first line of a case, the recovery or roll, and the last
        for k, line in enumerate(lines):
            assert "ERR" not in line, p
            q = line.split("|")[1:]
            if q[0] in ("who", "done", "damage", "timer"):
                if q[0] in ("damage", "timer"):
                    keep.append("|".join([p.stem, *q[1:]]))
                continue
            if len(q) == 3 and "=" in q[2]:
                f = fields(q[2])
                now = (q[0], f["s"], f["n"], f["w"], f["u"], f["L"] > 0, f["i"] > 0)
                ends = k + 1 == len(lines) or lines[k + 1].split("|")[1:2] != q[:1]
                if now == last and not ends or short and last and last[0] == q[0] and not ends and f["s"] not in ("02000610", "02100000", "02100400"):
                    continue
                last = now
            keep.append("|".join([p.stem, *q]))
    SOURCE.write_text("\n".join(keep) + "\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--gather"]:
        gather(argv[1:])
    if argv == ["--blocks"]:
        for table, c in blocks().items():
            for (kind, bits), n in sorted(c.items()):
                print("%-26s %-8s not blocked %-28s %d" % (table, kind, ", ".join(w for k, w in enumerate(("standing", "crouching", "in the air")) if bits >> k & 1) or "-", n))
        return 0
    good, bad = check(recordings(SOURCE.read_text()))
    for rule, n in sorted(good.items()):
        print("%5d  %s" % (n, rule))
    print("\n".join(bad[:40]))
    print("%d facts, %s" % (sum(good.values()) + len(bad), "%d not as the rules say" % len(bad) if bad else "all as the rules say"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Chain combos and renda in Vampire Savior, read from the ROM and held against the game.

    python3 tools/vsav_chains.py [--wrong]        # check, about 1 s. PASS: exit 0

A chain [ROM 0x028E66 to 0x028ED0] needs that the attack touched (+0x39) and that +0x1B2 is 0, and goes to a button of the running attack's mask: six numbers in the
code at 0x028F36, the same for every character. Renda [ROM 0x028FB0] is the same button again, on the ground, on a frame that allows it, touched or not.
games/vsav/sources/chain-census.txt is what probes/nbneo/vsav-chains.lua saw: every pair of buttons, seven ways, after a touch and after a miss, 15 characters.
Attacks from a dash are counted apart: most of them do not chain, and the ROM has not been read for why.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

BIT = {"LP": 8, "MP": 9, "HP": 10, "LK": 12, "MK": 13, "HK": 14}
CENSUS = ROOT / "games/vsav/sources/chain-census.txt"
# HP into HK that did not come out although the mask has it [OPEN]
NOT_YET = {("aulbath", "stand"), ("aulbath", "stand>crouch"), ("felicia", "crouch"), ("felicia", "crouch>stand"), ("leilei", "jump"), ("qbee", "crouch"), ("qbee", "crouch>stand")}


def masks():
    """{button: the buttons it chains into}, from the immediates of 0x028F36"""
    code = dasm._image_path(load_pack("vsav"), "code").read_bytes()

    def imm(at, op):
        assert code[at:at + 2] == bytes.fromhex(op), "%06X" % at
        return int.from_bytes(code[at + 2:at + 4], "big")
    light, medium, heavy = imm(0x28F4A, "323c"), imm(0x28F5A, "323c"), imm(0x28F72, "323c")
    m = {"LP": light | imm(0x28F54, "0041"), "LK": light, "MP": medium | imm(0x28F64, "0041"), "MK": medium, "HP": heavy, "HK": 0}
    return {a: {b for b, n in BIT.items() if v >> n & 1} for a, v in m.items()}


def seen():
    for line in CENSUS.read_text().splitlines():
        p = line.split("|")
        f = p[6].split(":")
        yield p[1], p[2], p[3], p[4], p[5], ("not tried" if f[0] in ("none", "nothing") else f[1] if f[0] != "-" else "-"), f[-1] == "1"


def score(m, touch_matters=True):
    c, wrong = Counter(), []
    for who, how, a, b, touch, came, lock in seen():
        if came == "not tried":
            c[came] += 1
            continue
        if came == "renda":
            c["renda", a[0]] += a == b                      # a different button: the second attack had come out by itself and was repeated
            if a == b:
                c["renda", touch] += 1
                c["renda in the air"] += "jump" in how or how == "airdash"
        chained = came == "chain"
        if lock:
            c["locked, chained" if chained else "locked"] += 1
            c["locks", who] += 1
        elif how in ("dash", "airdash"):
            c[how, who, "chained" if chained else "did not"] += b in m[a] and touch == "touch"
        else:
            says = b in m[a] and (touch == "touch" or not touch_matters) and not (a + b == "HPHK" and (who, how) in NOT_YET)
            c["right" if says == chained else "wrong"] += 1
            if says != chained:
                wrong.append((who, how, a, b, touch, came))
    return c, wrong


def main():
    m = masks()
    c, wrong = score(m)
    if "--wrong" in sys.argv:
        for w in wrong:
            print(*w)
    kicks_up = score({a: set(BIT) - {a} for a in BIT})[0]["wrong"]
    blind = score(m, False)[0]["wrong"]
    who = {k[1] for k in c if isinstance(k, tuple) and k[0] == "locks"}
    ok = c["right"] > 4500 and not wrong and kicks_up > 500 and blind > 500 and who == {"zabel", "leilei"} and not c["locked, chained"]
    ok &= c["renda", "L"] > 100 and not c["renda", "M"] and not c["renda", "H"] and c["renda", "miss"] > 30 and not c["renda in the air"]
    print("%d pairs on the ground and in a jump, %d wrong. With every button allowed %d wrong, without asking for a touch %d. Renda: %d with lights, %d after a miss, none with others. "
          "Chains forbidden in an air dash: %s -- %s" % (c["right"] + c["wrong"], c["wrong"], kicks_up, blind, c["renda", "L"], c["renda", "miss"], ", ".join(sorted(who)), "ok" if ok else "WRONG"))
    for how in ("dash", "airdash"):
        for say in ("chained", "did not"):
            print("  %s, %s: %s" % (how, say, ", ".join(sorted("%s %d" % (k[1], n) for k, n in c.items() if isinstance(k, tuple) and k[0] == how and k[-1] == say and n))))
    return not ok


if __name__ == "__main__":
    sys.exit(main())

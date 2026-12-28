#!/usr/bin/env python3
"""Chain combos in X-Men: Children of the Atom and X-Men vs. Street Fighter: which normal attack may be cancelled into which, read from the ROM and held against the game.

    python3 tools/marvel_chains.py [--game xmcota|xmvsf]       # check, about 1 s. PASS: exit 0
    python3 tools/marvel_chains.py --game xmvsf --show         # the series of every fighter
    python3 tools/marvel_chains.py --game xmvsf --wrong        # every pair where the game did something else

Every attack has a rank: one byte per fighter, stance (standing, crouching, jump, super jump), punch or kick, and strength [ROM xmcota table 0x0C2014, read at 0x00BF48;
xmvsf 0x08BF52, read at 0x013234]. While an attack runs, another comes out when its rank is HIGHER than the running one's (+0xA7). The stance is the one of the
attack that runs; the new attack then takes its own stance's rank. What else is asked:
  xmcota: the frame that shows has bit 7 of its flags (+0x40) [ROM 0x00BD0E to 0x00BD20]. Whether anything was touched is not asked.
          A jump that is not a super jump has one punch and one kick in it (+0x107) [ROM 0x00BD80 to 0x00BDA8].
  xmvsf:  the attack has touched (+0x84) [ROM 0x01304C], and the frame's flags (+0x64) are neither 0x60 nor 0xA0 in their upper three bits [ROM 0x013038 to 0x013048].
games/<game>/sources/marvel-chains.txt is what probes/nbneo/marvel-chains.lua saw: every pair of buttons, six ways, after a touch and after a miss.
Apocalypse (xmvsf 8) cannot be picked, so nobody has played those; the ranks are in the ROM.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

BUTTONS = ("LP", "MP", "HP", "LK", "MK", "HK")
STANCES = {"stand": 0, "crouch": 12, "jump": 24, "super": 36}
TABLE = {"xmcota": (0x0C2014, 13), "xmvsf": (0x08BF52, 18)}


def ranks(game):
    """{fighter: {stance: {button: rank}}}"""
    d = dasm._image_path(load_pack(game), "data").read_bytes()
    at, n = TABLE[game]
    out = {}
    for who in range(n):
        t = int.from_bytes(d[at + 4 * who:at + 4 * who + 4], "big")
        out[who] = {s: {b: d[t + o + 2 * i] for i, b in enumerate(BUTTONS)} for s, o in STANCES.items()}
    return out


def allowed(game, r, how, a, b, touch, ask_touch=True):
    """may a be cancelled into b? r = the ranks of the fighter"""
    s = r[how.split(">")[0]]
    if s[b] <= s[a]:
        return False
    if game == "xmcota":
        return not (how == "jump" and a[1] == b[1])
    return touch == "touch" or not ask_touch


def both(game, who, a, b):
    """Storm's Lightning Attack and Iceman's Avalanche are punch and kick of one strength: pressed within a few ticks of each other that comes out, and no chain"""
    return game == "xmcota" and who in (4, 5) and a[0] == b[0] and a[1] + b[1] == "PK"


def seen(game):
    for line in (ROOT / "games" / game / "sources/marvel-chains.txt").read_text().splitlines():
        p = line.split("|")
        yield int(p[1]), p[2], p[3], p[4], p[5], p[6]


def series(s):
    """the ranks as a player would say them: LP > LK > MP ..., or groups that lead to groups"""
    by = {}
    for b in ("LP", "LK", "MP", "MK", "HP", "HK"):
        by.setdefault(s[b], []).append(b)
    groups = [by[k] for k in sorted(by)]
    return " > ".join("/".join(g) for g in groups) if len(groups) > 1 else "none"


def score(game, table, shift=0, ask_touch=True):
    c, wrong = Counter(), []
    for who, how, a, b, touch, what in seen(game):
        if what in ("none", "nothing", "touched"):
            c["not tried"] += 1
            continue
        says, did = allowed(game, table[(who + shift) % len(table)], how, a, b, touch, ask_touch), what != "-"
        if says and not did and both(game, who, a, b):
            c["special"] += 1
            continue
        c["right" if says == did else "missing" if says else "extra"] += 1
        c[touch, "came out"] += did
        c["who", who] += 1
        if did:      # what the game had in +0xA7 before and after
            before, after = map(int, what.split(":")[1].split(">"))
            to = how.split(">")[-1]
            c["rank right" if (before, after) == (table[who][how.split(">")[0]][a], table[who][to][b]) else "rank wrong"] += 1
        if says != did:
            wrong.append((who, how, a, b, touch, what, "should" if says else "should not"))
    return c, wrong


def main():
    arg = sys.argv[1:]
    games = [arg[arg.index("--game") + 1]] if "--game" in arg else list(TABLE)
    bad = 0
    for game in games:
        table, names = ranks(game), load_pack(game).get("viewer.characters")
        if "--show" in arg:
            for who, r in table.items():
                print("%-16s" % names[who] + "   ".join("%s: %s" % (s, series(r[s])) for s in STANCES))
            continue
        c, wrong = score(game, table)
        if "--wrong" in arg:
            for w in wrong:
                print(names[w[0]], *w[1:])
        other, _ = score(game, table, 1)
        blind, _ = score(game, table, 0, False)
        n = c["right"] + len(wrong)
        ok = c["right"] == n > 5000 and not c["rank wrong"] and [w for w in table if c["who", w] < 250] == ([8] if game == "xmvsf" else []) and other["extra"] + other["missing"] > 200
        ok &= c["miss", "came out"] == 0 and blind["missing"] > 500 if game == "xmvsf" else c["miss", "came out"] > 500
        bad += not ok
        print("%s: %d pairs tried, the ROM's ranks say what happened in %d; %d came out that should not, %d did not that should. Special moves instead: %d. Chains after a miss: %d. With the next fighter's ranks %d wrong%s -- %s"
              % (game, n, c["right"], c["extra"], c["missing"], c["special"], c["miss", "came out"], other["extra"] + other["missing"],
                 "; without asking for a touch %d" % (blind["extra"] + blind["missing"]) if game == "xmvsf" else "", "ok" if ok else "WRONG"))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())

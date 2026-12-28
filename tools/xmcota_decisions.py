#!/usr/bin/env python3
"""Which normal attack comes out in X-Men: Children of the Atom, and what it depends on, read from the program (cps2/decide.py) and held against the game.

    python3 tools/xmcota_decisions.py --show [fighter ...]      # the trees in words
    python3 tools/xmcota_decisions.py --fields                  # the fields they ask for, for probes/nbneo/xmcota-picks.lua
    python3 tools/xmcota_decisions.py                           # check, under 10 s

Every normal attack is chosen by one routine [ROM 0x00BE8A], which goes on to the fighter's own; the animation is begun by 0x009ED8 with its group and number.
PASS: exit 0. games/xmcota/sources/picks.txt has what the fields held each time two players pressed random buttons, and what came out. The trees name the
same attack for all of them, except where a check compares two fields (some of Cyclops' and Sentinel's in the air), which the tree says; and Akuma's limits are the measured ones of
xmcota_travel.py. The control asks every fighter's tree for the next fighter's attacks, and with the distance limits left out.
"""
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2 import decide  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import xmcota  # noqa: E402
from cps2.viewer.xmvsf import _spans  # noqa: E402

CHOOSES, BEGINS, SOUND = 0x00BE8A, 0x009ED8, (0x07A530, 0x07A848, 0x07A8CC)
PICKS = ROOT / "games/xmcota/sources/picks.txt"
WHO = (6, 0x50, 2)
# what a field is, and some of its values, in words
FIELDS = {(6, 0x4F, 1): ("strength", {0: "light", 2: "medium", 4: "heavy"}), (6, 0xA4, 1): ("button", {0: "punch", 2: "kick"}), (6, 0xA8, 1): ("stance", {0: "standing", 2: "crouching", 1: "landing, down held"}),
          (6, 0xA6, 1): ("where", {0: "on the ground", 2: "in a jump", 4: "in the air, another state", 6: "landing or taking off"}), (6, 0xA1, 1): ("jump", {255: "straight up", 0: "back or forward", 1: "back or forward"}),
          (6, 0xC6, 2): ("the stick", {}), (6, 0xC7, 1): ("the stick", {}), (6, 0xB6, 2): ("pixels to the opponent's nearest edge", {}), (6, 0x107, 1): ("attacks left in this jump, punches in the low four bits, kicks in the high ones", {})}


def tree(who):
    known = {(6, 0x4F, 1): (0, 2, 4), (6, 0xA4, 1): (0, 2), (6, 0xA6, 1): (0, 2, 4, 6)}          # what [ROM 0x00BDAA to 0x00BDD4, 0x00BDFA to 0x00BE88] writes into them
    asked = lambda reg: tuple(None if v is None else v >> 1 for v in (reg("d0"), reg("d1")))
    return decide.decide(decide.Program(load_pack("xmcota")), CHOOSES, {BEGINS: asked}, known, {WHO: 2 * who}, SOUND)


def trees(numbers=range(13)):
    with ProcessPoolExecutor(8) as pool:
        return dict(zip(numbers, pool.map(tree, numbers)))


def bit(ns, size):
    """what one bit of the stick says, when that is all that these values share"""
    if len(ns) == 1 << 8 * size - 1:
        for b, way in enumerate(("back", "forward", "down", "up")):
            seen = {n >> b & 1 for n in ns}
            if len(seen) == 1:
                return way if seen.pop() else "not " + way


def words(t, indent=0):
    pad = "  " * indent
    if t[0] == "leaf":
        return ["%s%s" % (pad, "nothing" if t[1] is None else "-> %s-%s" % t[1] if isinstance(t[1], tuple) else t[1])]
    if t[0] == "either":
        return ["%sa check that was not worked out, %s:" % (pad, t[1])] + [w for x in t[2] for w in words(x, indent + 1)]
    name, values = FIELDS.get(t[1], ("+0x%X" % t[1][1], {}))
    out = []
    for ns, x in t[2]:
        l = sorted(ns)
        say = " or ".join(dict.fromkeys(values[n] for n in l if n in values)) if any(n in values for n in l) and (len(l) < 5 or t[1][2] == 1) else bit(ns, t[1][2]) or spans(l)
        below = words(x, 0)
        out += ["%s%s: %s  %s" % (pad, name, say, below[0])] if len(below) == 1 else ["%s%s: %s" % (pad, name, say)] + words(x, indent + 1)
    return out


def spans(l):
    return _spans(l) if l[-1] < 0xFFFF else "%d and more" % l[0] if l[-1] - l[0] == len(l) - 1 else _spans(l)


def picks():
    for line in PICKS.read_text().splitlines():
        _, who, held, came, n = line.split("|")
        yield int(who), {(6, int(at, 16), int(size)): int(v) for at, size, v in re.findall(r"(\w+)\.(\d)=(\d+)", held)}, None if came == "none" else tuple(map(int, came.split("-"))), int(n)


def score(all_trees, shift=0, without=None):
    c, wrong = Counter(), []
    for who, held, came, _ in picks():
        got = decide.follow(all_trees[(who + shift) % 13], lambda f: 0 if f == without else held.get(f))
        r = "not worked out" if got is None or isinstance(got[1], str) else "right" if got[1] == came else "wrong"
        c[r] += 1
        c[who, r] += 1
        if r == "wrong":
            wrong.append((who, came, got[1], held))
    return c, wrong


def limits(t, found=None):
    """the numbers at which it asks how far away the opponent is"""
    found = set() if found is None else found
    if t[0] != "leaf":
        for x in t[2]:
            if t[0] == "split" and t[1] == (6, 0xB6, 2) and 0 in x[0]:
                found.add(max(x[0]))
            limits(x[1] if t[0] == "split" else x, found)
    return found


def main():
    arg = sys.argv[1:]
    if arg[:1] == ["--show"]:
        names = load_pack("xmcota").get("viewer.characters")
        for who, t in trees([int(a) for a in arg[1:]] or range(13)).items():
            print(names[who] + "\n" + "\n".join(words(t, 1)))
        return 0
    all_trees = trees()
    if arg[:1] == ["--fields"]:
        print(" ".join("%X.%d" % f[1:] for f in sorted(set().union(*map(decide.questions, all_trees.values())))))
        return 0
    c, wrong = score(all_trees)
    other, _ = score(all_trees, 1)
    blind, _ = score(all_trees, without=(6, 0xB6, 2))
    near = {who: sorted(limits(t)) for who, t in all_trees.items() if limits(t)}
    ok = c["right"] > 1000 and not wrong and c["not worked out"] < .05 * c["right"] and all(c[w, "right"] > 40 for w in range(13)) and near == {12: sorted(set(xmcota.CLOSE.values()))}
    ok &= other["wrong"] > .1 * c["right"] and blind["wrong"] > 10
    print("%d different situations: the tree names the attack that came out in %d, another one in %d, cannot say in %d" % (sum(c[k] for k in ("right", "wrong", "not worked out")), c["right"], len(wrong), c["not worked out"]))
    print("wrong with the next fighter's tree: %d; with everybody up close: %d. Fighters who ask for the distance: %s -- %s" % (other["wrong"], blind["wrong"], near, "ok" if ok else "WRONG"))
    for w in wrong[:10]:
        print("  ", w)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

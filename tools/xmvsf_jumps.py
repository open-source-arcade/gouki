#!/usr/bin/env python3
"""X-Men vs. Street Fighter: when to press a button in a jump, and whether the recorded jumping attacks follow the plain jump.

    python3 tools/xmvsf_jumps.py --names    # writes games/xmvsf/sources/jump-names.txt, the list the probes play (PROBE_TRAVEL, with PROBE_NORMALS=0)
    python3 tools/xmvsf_jumps.py --distinct # once those are recorded: takes out of both files the special moves that go the same way whatever the jump
    python3 tools/xmvsf_jumps.py            # checks jump-travel.txt against jumps.txt, 1 s

"late" is timed for every button: it first hits 4 to 7 ticks before the landing. What needs over 14 ticks to hit is timed as if it took 14, and a
special move that holds up the fall begins 8 ticks before the plain jump would land. The others are
pressed near the top of the jump. A line's motion is <direction of the jump>/<tick, two before the button goes down>[/<motion>]. Chun-Li's second entry
(18) has no lines: the probes give it those of the first (11), and the two jump alike.
PASS: exit 0; every attack begins at the height the plain jump has on that tick, on the tick after the button, within a pixel. With the plain jump a
tick earlier or later (the control) fewer than a third do.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2.viewer import xmvsf  # noqa: E402

SOURCES = ROOT / "games/xmvsf/sources"
WAYS = {"8": "", "9": " forward", "7": " back"}


def specials(runs, plain):
    """the lines for the special moves in the air that can hit"""
    out = []
    for line in xmvsf.TRAVEL.with_name("move-names.txt").read_text().splitlines():
        if line.startswith("#") or line.split("|")[3] == "ground":
            continue
        who, name, kind, _, motions, buttons, *_ = line.split("|")
        first, plain_up = {}, plain[int(who), "8"]
        for r in runs.get((int(who), name), []):
            if r[0] == "air" and r[4]:
                first[r[1]] = min(h[0] for h in r[4])
                stays = next((i for i, p in enumerate(r[5]) if i > 3 and p[1] >= 0), len(r[5])) - (xmvsf.top_and_landing(plain_up)[1] - 24 - length(motions.split()[0]) % 4)
                if stays > 6:
                    first[r[1]] = 5                                # it holds up the fall
        for way, to in WAYS.items():
            top, lands = xmvsf.top_and_landing(plain[int(who), way])
            for button, hits in sorted(first.items()):
                for motion in motions.split():
                    if way != "8":
                        out.append("%s|%s, jump%s|%s|air|%s/%d/%s|%s|" % (who, name, to, kind, way, 20 + length(motion), motion, button))
                    out.append("%s|%s%s, late|%s|air|%s/%d/%s|%s|" % (who, name, to and ", jump" + to, kind, way, lands - min(hits, 14) - 4, motion, button))
    return out


def distinct(names_text, text):
    """both without the special moves in a jump that go the same way, from nearly the same height, as another version of that move"""
    kept, gone = {}, set()
    base = xmvsf.travels(xmvsf.TRAVEL.read_text())
    runs = xmvsf.travels(text)
    for who, name in sorted((k for k in runs if k[1] not in xmvsf.JUMPS), key=lambda k: xmvsf.AIRS.index(k[1][k[1].index(", "):])):
        rs, move = runs[who, name], name.split(", ")[0]
        for r in rs:
            have = kept.setdefault((who, move, r[1]), [q for q in base[who, move] if q[0] == "air" and q[1] == r[1]])
            if any(alike(q, r) for q in have):
                gone.add((who, name, r[1]))
            else:
                have.append(r)
    line = lambda f, who, name, button: (int(f[who]), f[name], f[button]) not in gone
    return ("".join(x + "\n" for x in names_text.splitlines() if (lambda f: line(f, 0, 1, 5))(x.split("|"))),
            "".join(x + "\n" for x in text.splitlines() if (lambda f: line(f, 1, 2, 5))(x.split("| ", 1)[1].split("|"))))


def alike(a, b):
    if abs(a[5][0][1] - b[5][0][1]) > 8 or a[4][0][:2] != b[4][0][:2] and a[4][0][0] != b[4][0][0]:
        return False
    down = min(next((i for i, p in enumerate(r[5]) if i > 3 and p[1] >= 0), len(r[5])) for r in (a, b))
    return all(abs(p[0] - q[0]) <= 1 for p, q in zip(a[5][:down], b[5][:down]))


def length(motion):
    """ticks the probes take for it before the button"""
    return {"360": 7, "x5": 18}.get(motion, 2 * len(motion))


def names():
    first = {}
    for (who, move), runs in xmvsf.travels(xmvsf.TRAVEL.read_text()).items():
        if move == "Jumping":
            first.update({(who, r[1]): r[4][0][0] for r in runs if r[4]})
    out, plain = [], xmvsf.jumps((SOURCES / "jumps.txt").read_text())
    for (who, way), path in plain.items():
        if who == 18:
            continue
        top, lands = xmvsf.top_and_landing(path)
        if way != "8":
            out.append("%d|Jumping%s|normal|air|%s/%d|P K|" % (who, WAYS[way], way, min(22, top)))
        for (n, button), hits in sorted(first.items()):
            if n == who:
                out.append("%d|Jumping%s, late|normal|air|%s/%d|%s|" % (who, WAYS[way], way, max(lands - hits - 4, 8), button))
    return "\n".join(out + specials(xmvsf.travels(xmvsf.TRAVEL.read_text()), plain)) + "\n"


def check(shift=0):
    """[late attacks, of them at the height of the plain jump], the same for the others"""
    plain, out = xmvsf.jumps((SOURCES / "jumps.txt").read_text()), {True: [0, 0], False: [0, 0]}
    for line in (SOURCES / "jump-travel.txt").read_text().splitlines():
        f = line.split("| ", 1)[1].split("|")
        if f[4].count("/") > 1:
            continue                                                # a special move: its motion can begin during another attack
        way, tick = f[4].split("/")
        high = -int(f[9].split(":")[1])
        near = abs(plain[int(f[1]), way][int(tick) + 1 + shift][1] - high)
        count = out["late" in f[2]]
        count[0] += 1
        count[1] += near <= 1
    return out


def main():
    if "--names" in sys.argv:
        (SOURCES / "jump-names.txt").write_text(names())
        return 0
    if "--distinct" in sys.argv:
        for path, text in zip((SOURCES / "jump-names.txt", xmvsf.JUMPING), distinct((SOURCES / "jump-names.txt").read_text(), xmvsf.JUMPING.read_text())):
            path.write_text(text)
        return 0
    result = check()
    ok = all(n > 150 and same == n for n, same in result.values())
    print("late %d of %d, others %d of %d begin at the height of the plain jump -- %s" % (*result[True][::-1], *result[False][::-1], "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

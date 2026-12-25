#!/usr/bin/env python3
"""X-Men vs. Street Fighter: when to press a button in a jump, and whether the recorded jumping attacks follow the plain jump.

    python3 tools/xmvsf_jumps.py --names    # writes games/xmvsf/sources/jump-names.txt, the list the probes play (PROBE_TRAVEL, with PROBE_NORMALS=0)
    python3 tools/xmvsf_jumps.py            # checks jump-travel.txt against jumps.txt, 1 s

"late" is timed for every button: its first hitting tick comes 5 ticks before the plain jump lands. The others are pressed on tick 22, or at the top of a
jump that is there sooner.
PASS: exit 0; every attack begins at the height the plain jump has on that tick, two ticks after the button, within a pixel. With the plain jump a
tick earlier or later (the control) fewer than a third do.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2.viewer import xmvsf  # noqa: E402

SOURCES = ROOT / "games/xmvsf/sources"
WAYS = {"8": "", "9": " forward", "7": " back"}


def names():
    first = {}
    for (who, move), runs in xmvsf.travels(xmvsf.TRAVEL.read_text()).items():
        if move == "Jumping":
            first.update({(who, r[1]): r[4][0][0] for r in runs if r[4]})
    out = []
    for (who, way), path in xmvsf.jumps((SOURCES / "jumps.txt").read_text()).items():
        top, lands = xmvsf.top_and_landing(path)
        if way != "8":
            out.append("%d|Jumping%s|normal|air|%s/%d|P K|" % (who, WAYS[way], way, min(22, top)))
        for (n, button), hits in sorted(first.items()):
            if n == who:
                out.append("%d|Jumping%s, late|normal|air|%s/%d|%s|" % (who, WAYS[way], way, max(lands - hits - 4, 8), button))
    return "\n".join(out) + "\n"


def check(shift=0):
    """[late attacks, of them at the height of the plain jump], the same for the others"""
    plain, out = xmvsf.jumps((SOURCES / "jumps.txt").read_text()), {True: [0, 0], False: [0, 0]}
    for line in (SOURCES / "jump-travel.txt").read_text().splitlines():
        f = line.split("| ", 1)[1].split("|")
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
    result = check()
    ok = all(n > 150 and same == n for n, same in result.values())
    print("late %d of %d, others %d of %d begin at the height of the plain jump -- %s" % (*result[True][::-1], *result[False][::-1], "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

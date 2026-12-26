#!/usr/bin/env python3
"""X-Men: Children of the Atom: jumping attacks from every jump, early and late: what to record, and does what was recorded follow the plain jump?

    python3 tools/xmcota_jumps.py --list <file>             # what the probes play (PROBE_TRAVEL): 5 versions of every button besides the one in xmcota_travel.py's list
    python3 tools/xmcota_jumps.py --gather <outputs of probes/nbneo/xmcota-specials.lua for it>...      # -> jump-travel.txt, and more of stances.txt, objects.txt and leads.txt
    python3 tools/xmcota_jumps.py                           # check, 1 s

First probes/nbneo/xmcota-jumps.lua: jumps.txt, the plain jumps, and jump-timing.txt, when a button can go down in them and what comes out. As for X-Men vs.
Street Fighter (tools/xmvsf_jumps.py): "late" first hits 4 to 7 ticks before the landing, the others are pressed near the top. A motion is
<direction of the jump>/<tick, two before the button goes down>.
PASS: exit 0; every attack begins at the place and height the plain jump has on that tick, within a pixel. With the plain jump a tick later (the control) few do.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2.viewer import xmcota, xmvsf  # noqa: E402
from tools.xmvsf_jumps import WAYS  # noqa: E402

SOURCES = ROOT / "games/xmcota/sources"
NAME = {"8": "up", "9": "forward", "7": "back"}


def plain():
    return xmvsf.jumps((SOURCES / "jumps.txt").read_text())


def listing():
    """character|move|air|motion|button|what it begins with, for the probes"""
    came = {}
    for line in (SOURCES / "jump-timing.txt").read_text().splitlines():
        f = line.split("|")
        came[int(f[1]), f[2], f[3]] = " ".join(sorted(set(f[8].removeprefix("came=").split(","))))
    first = {(who, r[1]): r[4][0][0] for (who, move), runs in xmvsf.travels(xmcota.TRAVEL.read_text()).items() if move == "Jumping" for r in runs if r[4]}
    out = []
    for (who, way), path in sorted(plain().items()):
        top, lands = xmvsf.top_and_landing(path)
        for button in ("LP", "MP", "HP", "LK", "MK", "HK"):
            line = lambda late, tick: "%d|Jumping%s%s|air|%s/%d|%s|%s" % (who, WAYS[way], late, way, tick, button, came[who, NAME[way], button])
            out += [line("", min(22, top))] if way != "8" else []
            out += [line(", late", max(lands - first[who, button] - 4, 8))] if (who, button) in first else []
    return "\n".join(out) + "\n"


def gather(files):
    """adds to what xmcota_travel.py gathered; the same line twice is one"""
    lines = [x for f in files for x in Path(f).read_text(errors="replace").splitlines()]
    xmcota.JUMPING.write_text("\n".join(sorted(x for x in lines if x.startswith("xmcota| travel|"))) + "\n")
    for what, name in (("lead", "leads.txt"), ("stance", "stances.txt"), ("object", "objects.txt")):
        path = SOURCES / name
        mine = {x if what != "stance" else x.split("| ", 1)[1] for x in lines if x.startswith("xmcota| %s|" % what)}
        old = path.read_text().splitlines()
        path.write_text("\n".join(old + sorted(mine - set(old))) + "\n")


def check(shift=0):
    """(attacks, of them where the plain jump is on the tick after the button)"""
    jumps, n, same = plain(), 0, 0
    for line in xmcota.JUMPING.read_text().splitlines():
        f = line.split("| ", 1)[1].split("|")
        way, tick = f[4].split("/")
        across, high = jumps[int(f[1]), way][int(tick) + 1 + shift]
        n += 1
        same += abs(high + int(re.match(r"-?\d+:(-?\d+)", f[9])[1])) <= 1
    return n, same


def main():
    if sys.argv[1:2] == ["--list"]:
        Path(sys.argv[2]).write_text(listing())
        return 0
    if sys.argv[1:2] == ["--gather"]:
        gather(sys.argv[2:])
        return 0
    (n, same), (_, late) = check(), check(1)
    asked = listing().count("\n")
    ok = n == asked and same == n and late < n / 3
    print("%d of %d attacks recorded, %d begin at the height of the plain jump, %d with that a tick later -- %s" % (n, asked, same, late, "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

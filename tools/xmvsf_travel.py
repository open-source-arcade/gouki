#!/usr/bin/env python3
"""Check games/xmvsf/sources/travel.txt, what probes/nbneo/xmvsf-specials.lua recorded with PROBE_TRAVEL, against the ROM.

    python3 tools/xmvsf_travel.py                                # check
    python3 tools/xmvsf_travel.py --stances <probe output> ...   # gather its stance lines into games/xmvsf/sources/stances.txt

PASS: exit 0. 676 performances, every record a frame of that character, and over 98% of the frames that were shown from start to end
lasted as many ticks as the ROM says. The freeze a super begins with, and moves that wait for the ground, are the rest. At the game's
own speed, 11 ticks in 10 frames, this fails: that is the control for "one tick a frame".
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import xmvsf  # noqa: E402


def gather(paths):
    seen = defaultdict(Counter)
    for p in paths:
        for who, stance, records in re.findall(r"stance\|(\d+)\|(\d+)\|(.*)", Path(p).read_text()):
            for r in records.split():
                seen[int(who), int(stance)][r[:6]] += int(r[7:])
    return "".join("stance|%d|%d|%s\n" % (w, s, " ".join("%s+%d" % x for x in sorted(c.items()))) for (w, s), c in sorted(seen.items()))


def check(text, rom):
    """(performances, records that are no frame of the character, frames shown whole, those as long as the ROM says)"""
    n = strange = whole = right = 0
    for (who, _), runs in xmvsf.travels(text).items():
        ticks = {}
        for starts in rom.groups(who):
            for at in starts:
                for r in rom.walk(at)[0]:
                    ticks[r[0]] = r[1]
        for *_, path, _ in runs:
            n += 1
            spans = []
            for p in path:
                if spans and spans[-1][0] == p[2]:
                    spans[-1][1] += 1
                else:
                    spans.append([p[2], 1])
            strange += sum(r not in ticks for r, _ in spans)
            for (r, k), (after, _) in zip(spans, spans[1:]):
                if after == r + 16 and r in ticks:                # it went on to the next frame by itself
                    whole, right = whole + 1, right + (k == ticks[r])
    return n, strange, whole, right


def main():
    if "--stances" in sys.argv:
        xmvsf.STANCES.write_text(gather(sys.argv[sys.argv.index("--stances") + 1:]))
        return 0
    n, strange, whole, right = check(xmvsf.TRAVEL.read_text(), xmvsf.Rom(load_pack("xmvsf")))
    ok = n == 676 and not strange and right > 0.98 * whole
    print("%d performances, %d records that are no frame of the character, %d of %d frames as long as the ROM says -- %s" % (n, strange, right, whole, "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

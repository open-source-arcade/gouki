#!/usr/bin/env python3
"""Check games/xmvsf/sources/travel.txt, what probes/nbneo/xmvsf-specials.lua recorded with PROBE_TRAVEL, against the ROM.

    python3 tools/xmvsf_travel.py                                # check
    python3 tools/xmvsf_travel.py --stances <probe output> ...   # gather its stance lines into games/xmvsf/sources/stances.txt

--objects <probe output> ... gathers its object lines into games/xmvsf/sources/objects.txt.

--varies <outputs with PROBE_WAIT=53 and with PROBE_GAP=60, 90, 120 and 300, a file each> lists the moves that went another way then: games/xmvsf/sources/varies.txt.
--near <directory of outputs with PROBE_TRAVEL=/dev/null PROBE_GAP=36 to 110, named <character>-<gap>.txt> finds up to which distance the plain attacks
of Dhalsim and Cammy are other ones: games/xmvsf/sources/near.txt. The other 16 had the same ones at 40, 55, 70, 85 and 100 pixels.

PASS: exit 0. All 1,486 frames of objects have the sprite list and boxes that the ROM's frame says, but one: a frame that ended on that tick.
676 performances, every record a frame of that character, and over 98% of the frames that were shown from start to end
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


def objects(text, rom):
    """(objects' frames, those with the sprite list the ROM says, those with the boxes it says)"""
    n = lists = boxes = 0
    for who, records in xmvsf.objects(text).items():
        ticks = {r[0]: r[3] for starts in rom.groups(who) for at in starts for r in rom.walk(at)[0]}
        for at, (sl, _, ids) in records.items():
            sets = rom.u32(rom.table["box_sets"] + 4 * who)
            n, lists = n + 1, lists + (sl == rom.u32(at + 4))
            boxes += ids == ([rom.u16(sets + 16 * ticks[at] + 2 * k) for k in range(8)] if at in ticks else [0] * 8)
    return n, lists, boxes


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


def varies(usual, others):
    """character|move|stance|button of what went another way in one of the other recordings: the body, or a thing while it can hit. Things that only
    end elsewhere at 300 pixels do not count: they left the screen, which had scrolled, at another time. Sabretooth's birds begin at its edge, and do"""
    runs = lambda text: {(w, m, r[0], r[1]): r for (w, m), rs in xmvsf.travels(text).items() for r in rs}
    way, hot = lambda path: [p[:3] for p in path], lambda r: [(f, p) for f, p in r[6] if any(not q[3] for q in p)]
    out, base, close = set(), runs(usual), xmvsf.near(xmvsf.NEAR.read_text())
    for other in others:
        far = "gap=300,300" in other
        for k, r in runs(other).items():
            u = base[k]
            if r[3][0] and not u[3][0] or (k[0], k[1], k[3]) in close:     # a throw that caught them, or another attack: not another way
                continue
            pairs = list(zip(hot(u), hot(r)))
            if way(u[5]) != way(r[5]) or any(a[0] == b[0] and a[1][0][:3] != b[1][0][:3] for a, b in pairs) or not far and (len(hot(u)) != len(hot(r)) or any(a[0] != b[0] or any(x != y for x, y in zip(way(a[1]), way(b[1]))) for a, b in pairs)):
                out.add(k)
    return "".join("%d|%s|%s|%s\n" % k for k in sorted(out))


def near(directory):
    """<the last distance>|<the line of the recording at 40 pixels>, of each attack that is not the same one at 36 and 110"""
    out = []
    for who in (12, 17):
        text = {g: (directory / ("%d-%d.txt" % (who, g))).read_text() for g in range(36, 111)}
        starts = {g: {(m, r[1]): tuple(p[2] for p in r[5][:4]) for (_, m), rs in xmvsf.travels(t).items() for r in rs} for g, t in text.items()}
        for k, first in starts[36].items():
            close = [g for g in starts if starts[g][k] == first]
            assert close == list(range(36, close[-1] + 1)), "%s: not one distance" % (k,)
            if close[-1] < 110:
                out += ["%d|%s\n" % (close[-1], line) for line in text[40].splitlines() if "|%s|" % k[0] in line and "|%s|F=" % k[1] in line]
    return "".join(out)


def main():
    if "--stances" in sys.argv:
        xmvsf.STANCES.write_text(gather(sys.argv[sys.argv.index("--stances") + 1:]))
        return 0
    if "--varies" in sys.argv:
        xmvsf.VARIES.write_text(varies(xmvsf.TRAVEL.read_text(), [Path(p).read_text() for p in sys.argv[sys.argv.index("--varies") + 1:]]))
        return 0
    if "--near" in sys.argv:
        xmvsf.NEAR.write_text(near(Path(sys.argv[sys.argv.index("--near") + 1])))
        return 0
    if "--objects" in sys.argv:
        lines = [x for p in sys.argv[sys.argv.index("--objects") + 1:] for x in Path(p).read_text().splitlines() if "object|" in x]
        xmvsf.OBJECTS.write_text("\n".join(sorted(lines, key=lambda x: (int(x.split("|")[2]), x))) + "\n")
        return 0
    seen, lists, boxes = objects(xmvsf.OBJECTS.read_text(), xmvsf.Rom(load_pack("xmvsf")))
    print("%d frames of objects, %d with the sprite list and %d with the boxes the ROM says" % (seen, lists, boxes))
    n, strange, whole, right = check(xmvsf.TRAVEL.read_text(), xmvsf.Rom(load_pack("xmvsf")))
    ok = n == 676 and not strange and right > 0.98 * whole and lists >= seen - 1 and boxes == seen
    print("%d performances, %d records that are no frame of the character, %d of %d frames as long as the ROM says -- %s" % (n, strange, right, whole, "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

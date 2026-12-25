#!/usr/bin/env python3
"""What follows a contact in X-Men vs. Street Fighter: condense what probes/nbneo/xmvsf-contacts.lua recorded, and check it.

    python3 tools/xmvsf_contacts.py --gather <directory of contact outputs> <directory of PROBE_PRESS=1 outputs> ...
    python3 tools/xmvsf_contacts.py                # check

PASS: exit 0. Of over 1,000 buttons on each side, 94 in 100 worked on the very tick the page goes by, 98 within one of it, and nine blocks in ten
end 13 ticks after the freeze. With every press a tick later (shift=1) fewer than one in ten is right: that is the control.
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.viewer import xmvsf  # noqa: E402


def trimmed(tokens, last):
    """'2A*3 0*7' without what comes after the tick `last` (counted from 1)"""
    out = []
    for word, n in xmvsf.tokens(tokens):
        n = min(n, last)
        last -= n
        if n:
            out.append(word + ("*%d" % n if n > 1 else ""))
    return " ".join(out)


def gather(contacts, presses):
    """the text of contacts.txt: contact lines, each distance with the same outcome on the same tick in one, and press lines"""
    seen, lines = {}, []
    for p in sorted(Path(contacts).glob("*.txt")):
        for line in p.read_text().splitlines():
            if not line.startswith("contact|"):
                raise SystemExit("%s: %s" % (p, line))
            _, who, move, stance, _, button, how, at, d, own, other = line.split("|")
            land = xmvsf.landed(own)
            key = (int(who), move, stance, button, how, int(at[3:]), trimmed(own, max(xmvsf.stuck(own, False), land)), trimmed(other, xmvsf.stuck(other, True)))
            seen.setdefault(key, []).append(int(d[2:]))
    lines += ["contact|%d|%s|%s|%s|%s|%d|%s|%s|%s" % (*k[:6], ",".join(map(str, sorted(set(ds)))), k[6], k[7]) for k, ds in sorted(seen.items())]
    tests = defaultdict(Counter)
    for directory in presses:
        for p in sorted(Path(directory).glob("*.txt")):
            for line in p.read_text().splitlines():
                if line.startswith("press|"):
                    _, who, move, stance, button, how, *sides = line.split("|")
                    tests[int(who), move, stance, button, how][tuple(tuple(x.split(",")[:2]) for x in sides)] += 1
    lines += ["press|%d|%s|%s|%s|%s|%s" % (*k, " ".join("%s:%s/%s:%s" % (*a, *b) for (a, b) in sorted(c))) for k, c in sorted(tests.items())]
    return "\n".join(lines) + "\n"


def check(text, shift=0):
    """{side: [presses, on the very tick the page goes by, within one of it]}, blocks, those that end 13 ticks after the freeze. The page's tick is
    worked out without the press it is compared with"""
    data, out = xmvsf.Contacts(text), {"attacker": [0, 0, 0], "other": [0, 0, 0]}
    for key, pairs in data.presses.items():
        for pair in pairs:
            for who, (last, shows) in zip(out, pair):
                other = who == "other"
                like = next((c for c in data.contacts.get(key, ()) if xmvsf.stuck(c[3 if other else 2], other) == last), None)
                if like and shows is not None:
                    off = abs(shows + shift - (data.other_free(like[3]) if other else data.free(key, like[2], (key, last))))
                    out[who] = [n + x for n, x in zip(out[who], (1, off == 0, off <= 1))]
    ends = ["24g*13" in c[3].split()[-1] for k, l in data.contacts.items() if k[4] == "block" for c in l]
    return out, len(ends), sum(ends)


def main():
    if "--gather" in sys.argv:
        a = sys.argv[sys.argv.index("--gather") + 1:]
        xmvsf.CONTACTS.write_text(gather(a[0], a[1:]))
    sides, blocks, ends = check(xmvsf.CONTACTS.read_text())
    ok = all(n > 1000 and exact >= .94 * n and near >= .98 * n for n, exact, near in sides.values()) and ends >= .9 * blocks
    for who, (n, exact, near) in sides.items():
        print("%s: %d buttons, %d worked on the tick the page goes by, %d within one of it" % (who, n, exact, near))
    print("%d blocks, %d end 13 ticks after the freeze -- %s" % (blocks, ends, "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

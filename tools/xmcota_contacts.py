#!/usr/bin/env python3
"""What follows a contact in X-Men: Children of the Atom: condense what probes/nbneo/xmcota-contacts.lua recorded, and check it.

    python3 tools/xmcota_contacts.py --gather <directory of its outputs> <directory of its PROBE_PRESS=1 outputs>     # -> games/xmcota/sources/contacts.txt
    the same with --add at the end                        # those too: Akuma's up close (xmcota_travel.py --list <file> near)
    python3 tools/xmcota_contacts.py                                                                                  # check

The states are this game's own; cps2/viewer/xmcota.py's contacts() turns them into those of X-Men vs. Street Fighter, whose rules then say who is free when.
PASS: exit 0. Buttons were pressed around the tick each side is free on; the numbers it asks for are in main(). With every press a tick later (the
control) next to none is right.
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.viewer import xmcota, xmvsf  # noqa: E402
from tools.xmvsf_contacts import trimmed  # noqa: E402


def gather(contacts, presses):
    seen, tests = {}, defaultdict(Counter)
    lines = lambda d: (x for p in sorted(Path(d).glob("*.txt")) for x in p.read_text().splitlines())
    for line in lines(contacts):
        assert not line.startswith("ERR"), line
        if line.startswith("contact|"):
            _, who, move, stance, motion, button, how, at, d, own, other = line.split("|")
            own2, other2 = xmcota.common(own), xmcota.common(other)
            key = (int(who), move, stance, button, how, int(at[3:]), trimmed(own, max(xmvsf.stuck(own2, False), xmvsf.landed(own2))), trimmed(other, xmvsf.stuck(other2, True)))
            seen.setdefault(key, []).append(int(d[2:]))
    for line in lines(presses):
        if line.startswith("press|"):
            _, who, move, stance, button, how, *sides = line.split("|")
            tests[int(who), move, stance, button, how][tuple(tuple(x.split(",")) for x in sides)] += 1
    out = ["contact|%d|%s|%s|%s|%s|%d|%s|%s|%s" % (*k[:6], ",".join(map(str, sorted(set(ds)))), k[6], k[7]) for k, ds in sorted(seen.items())]
    out += ["press|%d|%s|%s|%s|%s|%s" % (*k, " ".join("%s:%s/%s:%s" % (*a, *b) for (a, b) in sorted(c))) for k, c in sorted(tests.items())]
    return "\n".join(out) + "\n"


def check(data, shift=0):
    """{side: Counter of (tick a press showed - tick it was said to be free)}; the press looked at is left out of what says so"""
    out = {"attacker": Counter(), "other": Counter()}
    for key, pairs in data.presses.items():
        for pair in pairs:
            for who, (last, shows) in zip(out, pair):
                other = who == "other"
                like = next((c for c in data.contacts.get(key, ()) if xmvsf.stuck(c[3 if other else 2], other) == last), None)
                if like and shows is not None and (other or shows >= (last + 2 if key[1].startswith("Jumping") else last)):                      # sooner is a punch that chains: see chains()
                    out[who][shows + shift - (data.other_free(like[3]) if other else data.free(key, like[2], (key, last)))] += 1
    return out


def chains(data, shift=0):
    """({(fighter, button): True when a light punch can follow it at once}, Counter of (tick crouching worked - tick the page has the attacker free)), of chains.txt:
    probes/nbneo/xmcota-contacts.lua with PROBE_PRESS=early and PROBE_PRESS=down. Crouching works a tick sooner than a new attack, but on the same one after a landing, and after some crouching attacks"""
    seen = {"early": defaultdict(set), "down": defaultdict(set)}
    for line in (xmcota.CONTACTS.with_name("chains.txt")).read_text().splitlines():
        what, who, move, stance, button, how, sides = line.split("|")
        last, shows = sides.split(",")
        if shows != "-" and move != "Throw":
            seen[what][int(who), move, stance, button, how, int(last)].add(int(shows))
    follows, right = {}, Counter()
    for key, crouch in seen["down"].items():
        own = next((c[2] for c in data.contacts.get(key[:5], ()) if xmvsf.stuck(c[2], False) == key[5]), None)
        if own:
            d = min(crouch) + (key[2] == "ground") + shift - data.free(key[:5], own)
            right[0 if key[1] == "Crouching" and d == 1 and not shift else d] += 1
        if key in seen["early"]:
            follows.setdefault((key[0], key[3]), []).append(min(seen["early"][key]) < min(crouch) - 2)
    return follows, right


def main():
    if "--gather" in sys.argv:
        a = sys.argv[sys.argv.index("--gather") + 1:]
        if a[2:] == ["--add"]:
            old = xmcota.CONTACTS.read_text().splitlines()
            new = [x for x in gather(a[0], a[1]).splitlines() if x not in old]
            key = lambda x: (x[0] != "c", int(x.split("|")[1]), x.split("|")[2:6], int(x.split("|")[6]) if x[0] == "c" else 0)
            xmcota.CONTACTS.write_text("\n".join(sorted(old + new, key=key)) + "\n")
            return 0
        xmcota.CONTACTS.write_text(gather(a[0], a[1]))
    data = xmcota.contacts(xmcota.CONTACTS.read_text())
    ok = True
    for (who, c), late in zip(check(data).items(), check(data, 1).values()):
        n, near = sum(c.values()), sum(v for k, v in c.items() if abs(k) <= 1)
        good = n > 500 and c[0] >= .9 * n and near >= .97 * n and late[0] < .1 * n
        ok &= good
        print("%s: %d buttons, %d worked on the tick the page goes by, %d within one of it, %d with every press a tick later%s" % (who, n, c[0], near, late[0], "" if good else "   %s" % sorted(c.items())))
    (follows, crouch), (_, late) = chains(data), chains(data, 1)
    n = sum(crouch.values())
    ok &= n > 150 and crouch[0] >= .9 * n and late[0] < .1 * n
    print("%d times crouched instead, %d on the tick the page goes by, %d with that a tick later   %s" % (n, crouch[0], late[0], sorted(crouch.items())))
    print("a light punch follows at once: %s" % ", ".join("%d %s" % k for k, v in sorted(follows.items()) if sum(v) > len(v) / 2))
    blocks = [c[3].split() for k, l in data.contacts.items() if k[4] == "block" for c in l]
    ends = sum("24g*12" in b[-1] for b in blocks)
    ok &= ends >= .9 * len(blocks)
    print("%d blocks, %d end 12 ticks after the freeze -- %s" % (len(blocks), ends, "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

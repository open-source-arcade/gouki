#!/usr/bin/env python3
"""How far throws reach in X-Men: Children of the Atom and X-Men vs. Street Fighter, from the ROM, against every throw tried in the running game.

    python3 tools/marvel_throws.py --gather <xmcota or xmvsf> <outputs of probes/nbneo/marvel-throws.lua>     # -> games/<game>/sources/throws.txt
    python3 tools/marvel_throws.py                                                                          # check both

[ROM xmcota 0x0153BE to 0x0154BA, 0x015538; xmvsf 0x07CBBA to 0x07CCD2, 0x07CD4E] A frame's second box id has bit 15 set when it is how far a throw reaches (standing,
walking and jumping frames have one all the time). It has to overlap the opponent's box 7, or their box 8, which only throws look at: the distance of the centres, across and up, is LESS than the
sum of the radii. Refused besides: somebody without a hurt byte (just got up, thrown, in a flash), hit, or who only just left the ground.

PASS: exit 0. For every character the throw came out at every distance the boxes meet, and at none where they do not. The control: with boxes a
pixel wider, a hundred and more tries go wrong.
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import xmcota, xmvsf  # noqa: E402

GAMES = {"xmcota": xmcota, "xmvsf": xmvsf}
BUTTON = ["LP", "MP", "HP", "LK", "MK", "HK"]


def ids(rom, number, record):
    """the 8 box ids of a frame"""
    if isinstance(rom, xmcota.Rom):
        at = (rom.u32(record) & 0xFFFFFF) + xmcota.IDS
    else:
        at = rom.u32(rom.table["box_sets"] + 4 * number) + 16 * rom.frame_sets(number)[record]
    return [rom.u16(at + 2 * k) for k in range(8)]


def meets(rom, one, first, other, second, x, y, more=0):
    """does the throw box of `one` on the frame `first` = (record, turned) reach `other` on `second`, x and y pixels away?"""
    reach = ids(rom, one, first[0])[1]
    if not reach & 0x8000:
        return False
    box = lambda who, i: [f(rom.u32(rom.table["boxes"] + 4 * who) + 8 * (i & 0x1FFF) + 2 * k) for k, f in enumerate((rom.s16, rom.u16, rom.s16, rom.u16))]
    ax, arx, ay, ary = box(one, reach)
    for k in (6, 7):
        i = ids(rom, other, second[0])[k]
        if not i or k == 7 and i & 0x8000:
            continue
        bx, brx, by, bry = box(other, i)
        if arx and ary and abs(x + (-bx if second[1] else bx) - (-ax if first[1] else ax)) < arx + brx + more and abs(y + by - ay) < ary + bry:
            return True
    return False


def gather(lines):
    """the tries of every input that throws at some distance, those that differ by the button alone on one line, and "never" lines for the other inputs"""
    by, never, out = defaultdict(list), defaultdict(list), defaultdict(list)
    for f in (x.split("|") for x in lines):
        by[int(f[0]), f[2], f[3]].append(f)
    for (who, stance, what), tries in by.items():
        if any(f[5] == "yes" for f in tries):
            for f in tries:
                out[(who, f[1], stance, what[:-2], *f[4:9])].append(what[-1])
        else:
            never[who, stance].append(what)
    text = ["never|%d|%s|%s" % (*k, ",".join(sorted(v))) for k, v in sorted(never.items())]
    return "\n".join(text + ["|".join([str(k[0]), *k[1:3], k[3] + " " + "".join(sorted(set(v))), *k[4:]]) for k, v in sorted(out.items())]) + "\n"


def rows(text):
    for line in text.splitlines():
        f = line.split("|")
        if len(f) > 6:
            at = lambda s: (int(s.split(",")[0], 16), s.endswith(",1"))
            for button in f[3].split()[1]:
                yield int(f[0]), int(f[1]), f[2], f[3].split()[0] + " " + button, *map(int, f[4].split(",")), f[5] == "yes", at(f[6]), at(f[7]), f[8]


def main():
    if sys.argv[1:2] == ["--gather"]:
        lines = [x.removeprefix("throw|") for p in sys.argv[3:] for x in Path(p).read_text().splitlines()]
        assert not any("ERR" in x for x in lines), "a probe failed"
        (ROOT / "games" / sys.argv[2] / "sources/throws.txt").write_text(gather(x for x in lines if "|done" not in x))
        return 0
    ok = True
    for game, module in GAMES.items():
        pack = load_pack(game)
        rom, names = module.Rom(pack), pack.get("viewer.characters")
        by = defaultdict(list)
        path = ROOT / "games" / game / "sources/throws.txt"
        if not path.exists():
            continue
        for who, other, stance, what, x, y, yes, a, b, played in rows(path.read_text()):
            by[who, stance, what].append((x, y, yes, meets(rom, who, a, other, b, x, y), played, meets(rom, who, a, other, b, x, y, 1)))
        n = wrong = loose = 0
        for (who, stance, what), tries in sorted(by.items()):
            if any(t[2] for t in tries):
                bad = [t for t in tries if t[2] != t[3]]
                n, wrong, loose = n + len(tries), wrong + len(bad), loose + sum(t[2] != t[5] for t in tries)
                far = [t[0] for t in tries if t[2]]
                print("%-7s %-16s %-7s %-9s from %d to %d, plays %s%s" % (game, names[who], stance, what[:-1] + BUTTON[int(what[-1]) - 1], min(far), max(far), "/".join(sorted({t[4] for t in tries if t[2]})), "; wrong: %s" % bad[:6] if bad else ""))
        print("%s: %d tries of the inputs that throw, %d not as the boxes say (with boxes a pixel wider: %d) -- %s" % (game, n, wrong, loose, "ok" if n > 9000 and not wrong and loose > 100 else "WRONG"))
        ok = ok and n > 9000 and not wrong and loose > 100
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

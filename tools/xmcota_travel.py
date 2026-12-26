#!/usr/bin/env python3
"""The moves of X-Men: Children of the Atom tick by tick: what to record, and is what was recorded what the ROM says?

    python3 tools/xmcota_travel.py --list <file>              # every performance to make, for probes/nbneo/xmcota-specials.lua
    python3 tools/xmcota_travel.py --gather <probe output>    # -> games/xmcota/sources/travel.txt, stances.txt, objects.txt
    python3 tools/xmcota_travel.py --varies <output with PROBE_WAIT=53> <output with PROBE_GAP=120>      # -> varies.txt
    python3 tools/xmcota_travel.py --list <file> near         # Akuma's standing attacks up close, recorded the same way with PROBE_GAP=40
    python3 tools/xmcota_travel.py --near <that output>       # -> near.txt, and more of stances.txt
    python3 tools/xmcota_travel.py                            # check

PASS: exit 0. 450 performances (Cyclops' Dashing Tackle only begins when his dash reaches somebody, and here nobody is reached), no frame that is
not the character's own, and every frame that is followed by the next one lasted as many ticks as the ROM says, except for: the first frame of an
animation, which may lose ticks to what came before, frames cut one tick short by the move, and Akuma's Zankuu Gou Hadouken, which waits
for the ground. Of 1,111 pictures of objects 33 have other boxes than the ROM's picture record at times: Omega Red's coil, Iceman's ice, Cyclops'
beams, Juggernaut's fists [OPEN: what writes them]; the viewer shows what was there most. Reading after the emulator's frame instead of inside the
tick gave 3,902 of 5,314 frames: that was the wrong clock, and this check is what showed it.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import xmcota, xmvsf  # noqa: E402

GAME = ROOT / "games/xmcota"
SOURCES = GAME / "sources"
BUTTONS = {"P": ["LP", "MP", "HP"], "K": ["LK", "MK", "HK"]}
STANCES = (("Standing", "ground", "5"), ("Crouching", "ground", "2"), ("Jumping", "air", "5"))
CLOSE = {"LP": "7-0", "MP": "7-1", "HP": "7-2", "MK": "8-1", "HK": "8-2"}
NEVER = {("3", "Dashing Tackle")}


def listed(lines, near):
    """the same list with Akuma's standing attacks up close: `near`, only those; `both`, whichever of the two comes out"""
    out = []
    for line in lines.splitlines():
        *key, begins = line.split("|")
        close = CLOSE.get(key[4]) if key[:2] == ["12", "Standing"] else None
        if close or near == "both":
            out.append("|".join(key + [close if near == "near" else " ".join(filter(None, (begins, close)))]))
    return "\n".join(out) + "\n"


def limits(text, rom):
    """(measured limits, those that the edge of the opponent's boxes does not explain), of near-limits.txt (probes/nbneo/xmcota-near.lua)"""
    n, wrong = 0, []
    for line in text.splitlines():
        _, who, other, button, spans = line.split("|")
        spans, limit = [(w[0], int(w[2]), int(w[4])) for w in (s.split(" ") for s in spans.split(", "))], xmcota.CLOSE.get(button)
        body = xmcota.edge(rom, int(other), rom.walk(rom.groups(int(other))[0][0])[0][0][3])
        n += 1
        says = [spans[0][1:]] if limit is None or limit + body >= 110 else [(50, limit + body), (limit + body + 1, 110)]
        if [s[1:] for s in spans] != says or limit and spans[0][0] != CLOSE[button]:
            wrong.append(line)
    return n, wrong


def listing(rom, names):
    """character|move|stance|motion|button|what it begins with: animations, or frames where the game leaves the animation's number as it was"""
    special, first = json.loads((GAME / "special-anims.json").read_text())["characters"], {}
    for line in (SOURCES / "normals.txt").read_text().splitlines():
        f = line.split("|")
        if f[1] == " press":
            first[f[2], f[3], int(f[4])] = f[6].split(":")[0]
    out = []
    for line in (SOURCES / "move-names.txt").read_text().splitlines():
        if line.startswith("#"):
            continue
        n, name, _, where, motions, buttons, _ = line.split("|")
        if (n, name) in NEVER:
            continue
        begins = [a for a, _ in next(m for m in special[names[int(n)]] if m["name"] == name)["anims"]]
        for a in list(begins):
            g, i = map(int, a.split("-"))
            if g in (11, 12):
                begins += ["%06X" % r[0] for r in rom.walk(rom.groups(int(n))[g][i])[0]]
        for stance in ("ground", "air"):
            if where in ("both", stance):
                for motion in [motions] if re.match("after|hurt|LP", motions) else motions.split():
                    out += ["|".join((n, name, stance, motion, b, " ".join(begins))) for w in buttons.split() for b in BUTTONS.get(w, [w])]
    for n, name in enumerate(names):
        for label, stance, motion in STANCES:
            for k, b in enumerate(BUTTONS["P"] + BUTTONS["K"]):
                out.append("|".join((str(n), label, stance, motion, b, first[str(n), {"Standing": "stand", "Crouching": "crouch", "Jumping": "jump"}[label], k + 1])))
    return "\n".join(out) + "\n"


def check(text, rom):
    """(performances, frames that are not the character's, frames followed by the next one, those as long as the ROM says, [the rest])"""
    n = strange = whole = right = 0
    rest = Counter()
    for (who, move), runs in xmvsf.travels(text).items():
        ticks = {r[0]: r[1] for g in rom.groups(who) for a in g for r in rom.walk(a)[0]}
        for *_, path, _ in runs:
            n, spans = n + 1, []
            for p in path:
                if spans and spans[-1][0] == p[2]:
                    spans[-1][1] += 1
                else:
                    spans.append([p[2], 1])
            strange += sum(r not in ticks for r, _ in spans)
            for i, ((r, k), (after, _)) in enumerate(zip(spans, spans[1:])):
                if after == r + rom_record and r in ticks:
                    whole, right = whole + 1, right + (k == ticks[r])
                    if k != ticks[r]:
                        begins = i == 0 or spans[i - 1][0] != r - rom_record
                        rest["first frame" if begins else "a tick short" if k == ticks[r] - 1 else "waits" if move == "Zankuu Gou Hadouken" else "%d %s %06X: %d, not %d" % (who, move, r, k, ticks[r])] += 1
    return n, strange, whole, right, rest


rom_record = xmcota.RECORD


def objects(text, rom):
    """(pictures of objects, those with the boxes the ROM says). By picture, not by frame: Omega Red's coil shows one for its angle, whatever its frame says"""
    seen = {}
    for line in text.splitlines():
        *_, state, ticks = line.split("|")
        picture, _, ids = state.split(":")
        at = int(picture, 16)
        if at:
            says = [int(i, 16) for i in ids.split(",")][:6] == [rom.u16(at + xmcota.IDS + 2 * k) for k in range(6)]
            a = seen.setdefault(at, [0, 0])
            a[not says] += int(ticks)
    return len(seen), {p: a for p, a in seen.items() if a[1]}


def varies(usual, others):
    """character|move|stance|button of what went another way when it began 13 ticks later, or 120 pixels away: the body, when it was free, or a thing while it can hit"""
    runs = lambda text: {(w, m, r[0], r[1]): r for (w, m), rs in xmvsf.travels(text).items() for r in rs}
    way = lambda r: (r[2], [p[:3] for p in r[5]], sorted((f, [(q[:2], q[3]) for q in p]) for f, p in r[6] if any(not q[3] for q in p)))
    base, out = runs(usual), set()
    for o in others:
        out |= {k for k, r in runs(o).items() if way(base[k]) != way(r)}
    return "".join("%d|%s|%s|%s\n" % k for k in sorted(out))


def main():
    pack = load_pack("xmcota")
    rom, arg = xmcota.Rom(pack), sys.argv[1:]
    if arg[:1] == ["--list"]:
        text = listing(rom, pack.get("viewer.characters"))
        Path(arg[1]).write_text(listed(text, arg[2]) if arg[2:] else text)
        return 0
    if arg[:1] == ["--gather"]:
        lines = Path(arg[1]).read_text().splitlines()
        for what in ("travel", "stance", "object"):
            mine = [x if what != "stance" else x.split("| ", 1)[1] for x in lines if x.startswith("xmcota| %s|" % what)]
            (SOURCES / {"travel": "travel.txt", "stance": "stances.txt", "object": "objects.txt"}[what]).write_text("\n".join(sorted(mine)) + "\n")
        return 0
    if arg[:1] == ["--near"]:
        lines = [x for x in Path(arg[1]).read_text().splitlines() if x.startswith("xmcota| ")]
        xmcota.NEAR.write_text("".join(sorted("%d|%s\n" % (xmcota.CLOSE[x.split("|")[6]], x) for x in lines if "| travel|" in x)))
        old = (SOURCES / "stances.txt").read_text().splitlines()
        (SOURCES / "stances.txt").write_text("\n".join(sorted({*old, *(x.split("| ", 1)[1] for x in lines if "| stance|" in x)})) + "\n")
        return 0
    text = (SOURCES / "travel.txt").read_text()
    if arg[:1] == ["--varies"]:
        (SOURCES / "varies.txt").write_text(varies(text, ["\n".join(x for x in Path(p).read_text().splitlines() if "| travel|" in x) for p in arg[1:]]))
        return 0
    n, strange, whole, right, rest = check(text, rom)
    seen, boxes = objects((SOURCES / "objects.txt").read_text(), rom)
    known = {"first frame", "a tick short", "waits"}
    ok = n == listing(rom, pack.get("viewer.characters")).count("\n") and not strange and right > 0.95 * whole and set(rest) <= known and rest["a tick short"] < 12 and seen == 1111 and len(boxes) == 33
    print("%d performances, %d frames that are not the character's, %d of %d as long as the ROM says, the others: %s" % (n, strange, right, whole, ", ".join("%d %s" % (v, k) for k, v in rest.items())))
    m, wrong = limits((SOURCES / "near-limits.txt").read_text(), rom)
    ok &= m == 42 and not wrong
    print("%d limits of attacks up close, %d not at the edge of the opponent's boxes %s" % (m, len(wrong), wrong or ""))
    print("%d pictures of objects, all but %d with the boxes the ROM says -- %s" % (seen, len(boxes), "ok" if ok else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

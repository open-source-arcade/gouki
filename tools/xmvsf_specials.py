#!/usr/bin/env python3
"""Join what probes/nbneo/<game>-specials.lua recorded with the move names, into games/<game>/special-anims.json.

    python3 tools/xmvsf_specials.py            # write it; all of these take --game xmcota, without it the game is xmvsf
    python3 tools/xmvsf_specials.py --check    # the committed file is what the recording and the names give
    python3 tools/xmvsf_specials.py --left     # animations of groups 14 and up that no move and no normal plays

PASS: 18 characters, 130 or so moves (xmcota: 13 and 70), exit 0. It refuses (exit 1) when a listed move played no animation of its own, when a super
used no meter or a special did, when a frame seen is in neither the animation the game said it was playing nor the one before it, or when two moves of a
character play the same animations.

Left out of a move: what the character also plays without one (standing, walking, jumping, crouching, groups 0 to 13, and the
named normals), objects that are there most of the time (a hat, a cape), and the partner's animations after a tag.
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

SOURCE, LIST = ROOT / "games/xmvsf/sources/specials.txt", ROOT / "games/xmvsf/sources/move-names.txt"
OUT, NORMALS = ROOT / "games/xmvsf/special-anims.json", ROOT / "games/xmvsf/normal-anims.json"
FIRST_SPECIAL, ALTERNATE, TAGS_OUT = 14, {18: 11}, (25, 0)
COTA = ROOT / "games/xmcota"                          # there the first attack group is 7, nobody has a stand-in, nobody tags, and the meter is a byte that a super needs not empty
STRENGTH = {"LP": "light", "LK": "light", "MP": "medium", "MK": "medium", "HP": "heavy", "HK": "heavy"}
BUTTONS = {"P": ["LP", "MP", "HP"], "K": ["LK", "MK", "HK"]}
ORDER = ["light", "medium", "heavy"]


def listed(text):
    for line in text.splitlines():
        if line and line[0] != "#":
            number, name, kind, where, motion, buttons, published = line.split("|")
            yield int(number), name, kind, where, motion.split(" ") if motion[0] in "46" and motion[1:2] != "P" and " " in motion else [motion], buttons, published


def recorded(text, rom, tags_out=TAGS_OUT, frames=False):
    """frames: some moves show frames without changing the animation's number, so the frame decides which one it is.
    ({(character, stance, motion, button): (levels, [own animations], [objects' animations])}, frames seen, lines that are wrong)"""
    out, seen, wrong, holds, walked = {}, 0, [], {}, {}
    for line in text.splitlines():
        f = line.split("| ", 1)[1].split("|")
        if f[0] == "ready" and f[2] != "true":
            wrong.append(line)
        if f[0] != "special":
            continue
        who = int(f[1])
        if who not in holds:
            holds[who], walked[who] = {}, {}
            for g, starts in enumerate(rom.groups(who)):
                for i, at in enumerate(starts):
                    walked[who][g, i] = [r[0] for r in rom.walk(at)[0]]
                    for k, a in enumerate(walked[who][g, i]):
                        holds[who].setdefault(a, []).append((k, g, i))
        own, things, before = [], [], ()
        for g, i, record in re.findall(r"(\d+)-(\d+):(\w+)", f[6]):
            g, i, record = int(g), int(i), int(record, 16)
            seen += 1
            if frames and record not in walked[who].get((g, i), ()) and record not in before and record in holds[who]:
                _, g, i = min(holds[who][record])
            if record not in walked[who].get((g, i), ()) and record not in before:     # the number can change a tick before the frame does
                wrong.append(line)
            elif (g, i) not in own:
                own.append((g, i))
            before = walked[who].get((g, i), ())
            if (g, i) == tags_out:                                     # from here on it is the partner
                break
        for record in f[7].split():
            if int(record, 16) in holds[who]:
                _, g, i = min(holds[who][int(record, 16)])             # the animation that starts there, else the first with it
                if (g, i) not in things:
                    things.append((g, i))
        out[who, f[2], f[3], f[4]] = (int(f[5]), own, things)
    return out, seen, wrong


def join(moves, rows, normals, characters, first=FIRST_SPECIAL, alternate=ALTERNATE):
    """({character: [move]}, [what is wrong])"""
    out, wrong = {}, []
    always = {}                                                         # objects in more than a third of everything a character did
    for who in {k[0] for k in rows}:
        mine = [r for k, r in rows.items() if k[0] == who]
        n = Counter(x for r in mine for x in r[2])
        always[who] = {x for x, c in n.items() if 3 * c > len(mine)}
    moves = list(moves) + [(new, *m[1:]) for new, old in alternate.items() for m in moves if m[0] == old]
    for who, name, kind, where, motions, buttons, published in moves:
        known = {tuple(map(int, k.split("-"))) for k in normals.get(characters[who], {})}
        plain = lambda x: x[0] < first or x in known
        plays, shot, levels, met = {}, {}, set(), {}
        keys = [(s, m, b) for m in motions for b in (x for b in buttons.split(" ") for x in BUTTONS.get(b, [b]))
                for s in {"ground": ("ground", "near"), "air": ("air",), "both": ("ground", "near", "air")}[where]]
        for stance, motion, button in keys:
            row = rows.get((who, stance, motion, button))
            if row is None:
                if stance != "near":
                    wrong.append("%s: %s was never tried as %s %s %s" % (characters[who], name, stance, motion, button))
                continue
            own = [x for x in row[1] if not plain(x)]
            if not own:
                wrong.append("%s: %s did not come out of %s %s %s" % (characters[who], name, stance, motion, button))
            levels.add(row[0])
            met[stance, motion, button] = own
            for store, found in ((plays, own), (shot, [x for x in row[2] if not plain(x) and x not in always[who] and x not in row[1]])):
                for x in found:
                    store.setdefault(x, []).append((stance, button))
        if (kind != "special") != (0 not in levels) or first == FIRST_SPECIAL and kind == "super" and levels != {1}:
            wrong.append("%s: %s is listed as a %s and used %s levels" % (characters[who], name, kind, sorted(levels)))
        tried = {("air" if s == "air" else "ground", b) for s, m, b in met}
        out.setdefault(who, []).append({"name": name, "kind": kind, "where": where, "input": " or ".join("%s + %s" % (m, buttons) if m != "5" else buttons for m in motions) if buttons != "-" else motions[0],
                                        **({"meter": [min(levels), max(levels)]} if first != FIRST_SPECIAL and kind != "special" else {}),
                                        **({"published": published} if published else {}),
                                        "anims": [["%d-%d" % x, when(set(by), tried)] for x, by in plays.items()],
                                        "objects": [["%d-%d" % x, when(set(by), tried)] for x, by in shot.items() if x not in plays]})
    for who, ms in out.items():
        for a in ms:
            for b in ms:
                if a is not b and a["anims"] and a["kind"] == b["kind"] and a["name"] < b["name"] and {x for x, _ in a["anims"]} == {x for x, _ in b["anims"]}:
                    wrong.append("%s: %s and %s play the same animations" % (characters[who], a["name"], b["name"]))
    return {characters[w]: out[w] for w in sorted(out)}, wrong


def when(by, tried):
    """which of the ways to do a move play it: "" = all of them"""
    by = {("air" if s == "air" else "ground", b) for s, b in by}
    strength = lambda pairs: {STRENGTH[b] for _, b in pairs if b in STRENGTH}
    words, mine, all_ = [], strength(by), strength(tried)
    if mine and mine != all_:
        words.append(" or ".join(x for x in ORDER if x in mine))
    sides = {s for s, _ in by}
    if sides != {s for s, _ in tried}:
        words.append("in the air" if sides == {"air"} else "from the ground")
    return ", ".join(words)


def left(got, rom, normals):
    total = named = 0
    for who, name in enumerate(rom.pack.get("viewer.characters")):
        used = {x for m in got.get(name, []) for x, _ in m["anims"] + m["objects"]} | set(normals.get(name, {}))
        ids = ["%d-%d" % (g, i) for g, starts in enumerate(rom.groups(who)) for i in range(len(starts)) if g >= FIRST_SPECIAL and g != 19]
        if name in got:
            total, named = total + len(ids), named + sum(x in used for x in ids)
            print("%-20s %s" % (name, " ".join(x for x in ids if x not in used and x.split("-")[0] in ("21", "22", "23", "27"))))
    print("groups 14 and up: %d of %d animations belong to a move or a normal" % (named, total))


def cota(rom):
    """(moves, frames seen, what is wrong)"""
    rows, seen, wrong = recorded((COTA / "sources/specials.txt").read_text(), rom, None, True)
    got, more = join(list(listed((COTA / "sources/move-names.txt").read_text())), rows, json.loads((COTA / "normal-anims.json").read_text())["characters"],
                     rom.pack.get("viewer.characters"), 7, {})
    return got, seen, wrong + more


def main():
    game = sys.argv[sys.argv.index("--game") + 1] if "--game" in sys.argv else "xmvsf"
    out = ROOT / "games" / game / "special-anims.json"
    if game == "xmcota":
        rom, more, normals = xmcota.Rom(load_pack(game)), [], json.loads((COTA / "normal-anims.json").read_text())["characters"]
        got, seen, wrong = cota(rom)
    else:
        rom, normals = xmvsf.Rom(load_pack("xmvsf")), json.loads(NORMALS.read_text())["characters"]
        rows, seen, wrong = recorded(SOURCE.read_text(), rom)
        got, more = join(list(listed(LIST.read_text())), rows, normals, rom.pack.get("viewer.characters"))
    for w in (wrong + more)[:40]:
        print(w[:260])
    if wrong or more:
        print("%d things wrong" % len(wrong + more))
        return 1
    if "--left" in sys.argv:
        left(got, rom, normals)
        return 0
    text = '{"source": "tools/xmvsf_specials.py from games/%s/sources/specials.txt and move-names.txt", "characters": {\n%s\n}}\n' % (game, ",\n".join(
        ' "%s": [\n%s\n ]' % (who, ",\n".join("  " + json.dumps(m) for m in ms)) for who, ms in got.items()))
    if "--check" in sys.argv:
        if not out.exists() or out.read_text() != text:
            print("%s is stale: run tools/xmvsf_specials.py" % out.relative_to(ROOT))
            return 1
    else:
        out.write_text(text)
    print("%d characters, %d moves, %d animations and %d of their objects; all %d frames seen are where the table says" % (
        len(got), sum(map(len, got.values())), sum(len({x for m in ms for x, _ in m["anims"]}) for ms in got.values()),
        sum(len({x for m in ms for x, _ in m["objects"]}) for ms in got.values()), seen))
    return 0


if __name__ == "__main__":
    sys.exit(main())

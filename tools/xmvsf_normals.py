#!/usr/bin/env python3
"""games/xmvsf/sources/normals.txt (printed by probes/nbneo/xmvsf-normals.lua) -> games/xmvsf/normal-anims.json: names for animations.

    python3 tools/xmvsf_normals.py            # write it
    python3 tools/xmvsf_normals.py --check    # exit 1 unless the committed file is what the source gives

Fails if a frame the game showed is not in the animation it named: then the table reading in cps2/viewer/xmvsf.py is wrong.
PASS: "18 characters, ... names, every one of the ... frames seen is where the table says".
A press that changed nothing, or only the character's movement, gives no name. Absent, not guessed.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import xmvsf  # noqa: E402

SOURCE, OUT = ROOT / "games/xmvsf/sources/normals.txt", ROOT / "games/xmvsf/normal-anims.json"
BUTTONS = ("LP", "MP", "HP", "LK", "MK", "HK")
FIRST_ATTACK = 8            # the groups before it are movement and blocking
MOVES = {"stand": "Standing", "crouch": "Crouching", "jump": "Jumping straight up", "jump forward": "Jumping forward", "jump back": "Jumping back",
         "hold forward": "Walking forward", "hold back": "Walking back"}


def names(press, before):
    """{animation: [names]} of one character; press {(stance, button): animation}"""
    out = {}

    def add(anim, name):
        if anim and name not in out.setdefault(anim, []):
            out[anim].append(name)
    for stance, name in MOVES.items():
        add(before[stance], name)
    for b, key in enumerate(BUTTONS, 1):
        at = lambda stance: press.get((stance, b))
        for far, near, name in (("stand", "near", "Standing "), ("crouch", "near crouch", "Crouching ")):
            split = at(near) and at(near) != at(far)
            add(at(far), name + key + (" (far)" if split else ""))
            if split:
                add(at(near), name + key + " (close)")
        for way in ("forward", "back"):
            if at("hold " + way) != at("stand"):
                add(at("hold " + way), "%s + %s" % (way.capitalize(), key))
        air = [at(s) for s in ("jump", "jump forward", "jump back")]
        if len(set(air)) == 1:
            add(air[0], "Jumping " + key)
        else:
            add(air[0], "Jumping %s (straight up)" % key)
            for a, way in zip(air[1:], (" (forward)", " (back)")):
                add(a, "Jumping " + key + (" (forward or back)" if air[1] == air[2] else way))
    return out


def reduce(text, rom):
    press, before, seen, wrong = {}, {}, 0, []
    for line in text.splitlines():
        f = line.split("| ", 1)[1].split("|")
        if f[0] == "ready" and f[2] != "true" or f[0].startswith("ERR"):
            wrong.append(line)
        if f[0] != "press":
            continue
        who = int(f[1])
        before.setdefault(who, {})[f[2]] = f[4]
        for g, i, record in re.findall(r"(\d+)-(\d+):(\w+)", f[5]):
            seen += 1
            group = rom.groups(who)[int(g)]
            if int(i) >= len(group) or int(record, 16) not in {r[0] for r in rom.walk(group[int(i)])[0]}:
                wrong.append(line)
            if int(g) >= FIRST_ATTACK:
                press.setdefault(who, {}).setdefault((f[2], int(f[3])), "%s-%s" % (g, i))
    return {rom.pack.get("viewer.characters")[who]: names(press[who], before[who]) for who in sorted(press)}, seen, wrong


def main():
    got, seen, wrong = reduce(SOURCE.read_text(), xmvsf.Rom(load_pack("xmvsf")))
    if wrong:
        print("%d lines do not agree with the ROM, first: %s" % (len(wrong), wrong[0]))
        return 1
    body = ",\n".join(' "%s": %s' % (who, json.dumps(a)) for who, a in got.items())
    text = '{"source": "tools/xmvsf_normals.py from games/xmvsf/sources/normals.txt", "characters": {\n%s\n}}\n' % body
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("%s is stale: run tools/xmvsf_normals.py" % OUT.relative_to(ROOT))
            return 1
    else:
        OUT.write_text(text)
    print("%d characters, %d names, every one of the %d frames seen is where the table says" % (len(got), sum(len(n) for a in got.values() for n in a.values()), seen))
    return 0


if __name__ == "__main__":
    sys.exit(main())

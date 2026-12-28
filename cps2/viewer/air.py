"""data/air/<game>.js: situations recorded in the running game, tick by tick, for the page that plays them (renderScene in docs/viewer/viewer.js). The page knows no
words of its own: the section's name, what can be chosen and every sentence come from here. Source: games/sfa3/sources/air-page.txt, made by

    python3 -m cps2.viewer.air --gather <output of probes/nbneo/sfa3-air.lua with PROBE_PART=page, one file for each pair of isms>      # prints how many cases it kept

{game, section, phases: [[name, colour]], who: [character ids], groups: [{id, title, choices: [[label, [[id, label]]]]}], tables: [{title, head, rows, note}], notes,
 cases: {"group.choice...": {say, more, sides: [{x, y, r, p}] of runs [value, ticks], r = frame record, negative: faces left, p = index into phases,
         shots: [[first tick, xs, ys, rs]], all the attacker's, steps: [[from, to, title, text]], bar: [label, [[from, to]]] or null, touch: [ticks, of the hits on either side], back: [those on the attacker], wall: x or null}}}
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "games/sfa3/sources/air-page.txt"
WHO = ("ryu", "ken-masters")
STATE, RECORD, X, HIGH, TURNED, FREEZE, ATTACKING, SAFE, UNTOUCHED, LOCK, CLASS, WALL, HEALTH, METER, MODE, TIMER, HITS, JUGGLED = range(18)
ISM = {"a": "0", "x": "255", "v": "1"}
PHASES = [("free", None), ("in the air", "#8fb8de"), ("attacking", "#ff6b5e"), ("frozen", "#b9b4c7"), ("falling, cannot recover yet", "#e0554b"), ("falling, could recover", "#f0a03c"),
          ("falling, too low to recover", "#a8742e"), ("cannot be hit", "#5fd38a"), ("blocking", "#6fa0ff"), ("down", "#7d6a8f"), ("rolling", "#c9a3ff"), ("taking off or landing", "#6b7280"), ("starting the mode", "#d8c24a")]
NAMES = [n for n, _ in PHASES]
RECORDED = {                                            # case on the page: the recorder's isms and case. Why these: tests/test_air_page.py has what each has to show
    **{"hit.%s.%s" % (h, a): ("0,0", "hit,%s,%s" % (h, a)) for h in ("plain", "counter") for a in ("nothing", "neutral", "forward", "back", "roll") if (h, a) != ("plain", "roll")},
    **{"juggle.%s.%s" % (w, m): ("%d,0" % (m == "mode"), "juggle,%s,%s" % (w, m)) for w in ("open", "wall") for m in ("none", "mode")},
    **{"guard.%s.%s" % (a, i): ("0," + n, "guard,%s,26" % a) for a in ("air", "ground", "shot") for i, n in ISM.items()},
    **{"mode.%d.%s" % (m, k): ("1,0", "mode,%d,%s" % (m, c)) for m, early in ((144, 48), (72, 44)) for k, c in (("nothing", "nothing,0"), ("early", "punch,%d" % early), ("late", "punch,60"))}}


def runs(values):
    out = []
    for v in values:
        if out and out[-1][0] == v:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return out


def phase(f):
    """what one fighter is doing on a tick. [ROM] for all but the names: +0xD6 and +0x25D nobody can hit them, +0x26A the lock on the recovery, 48 pixels for the recovery straight up"""
    state, high = f[STATE], int(f[HIGH])
    if f[FREEZE] != "0":
        return "frozen"
    if state.startswith("021000") or state.startswith("021004"):
        return "rolling"
    if f[UNTOUCHED] == "0" and state.startswith("020010"):
        return "starting the mode"
    if f[SAFE] != "0" or f[UNTOUCHED] != "0":
        return "cannot be hit"
    if state.startswith("0202") and f[CLASS] == "255":
        return "blocking"
    if state.startswith("0202"):
        if state[4:6] == "04" or high <= 0:
            return "down"
        return "falling, cannot recover yet" if f[LOCK] != "0" else "falling, could recover" if high > 48 else "falling, too low to recover"
    if state.startswith("0210"):
        return "rolling"
    if f[ATTACKING] != "0":
        return "attacking"
    return "in the air" if high > 0 else "taking off or landing" if state.startswith("020006") else "free"


def recordings(text):
    """{(isms, case): (the ticks of the two sides as lists of fields, [shots of each tick as (record, x, y, turned)])}"""
    out = {}
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        ism, case, a, b, shots = line.split("|")
        sides = []
        for side in (a, b):
            columns = [[v for q in column.split(" ") for v, n in [(q.split("*") + ["1"])[:2]] for _ in range(int(n))] for column in side.split(",")]
            sides.append(list(zip(*columns)))
        made = [[] for _ in sides[0]]
        for shot in filter(None, shots.split(";")):
            t, r, x, y, turned = shot.split(":")
            made[int(t)].append((int(r, 16), int(x), int(y), int(turned)))
        out[ism, case] = (sides, made)
    return out


def gather(paths):
    seen = {}
    for p in map(Path, paths):
        ism = p.stem.split("-")[-1]
        for line in p.read_text().splitlines():
            assert "ERR" not in line, p
            q = line.split("|")
            if q[1] == "page":
                seen.setdefault((ism, q[2]), []).append([f.split(",") for f in q[4:6]] + [q[6]])
    lines = ["# Alpha 3 in the air, every tick: probes/nbneo/sfa3-air.lua, PROBE_PART=page PROBE_IDS=0,1. isms (attacker's, victim's)|case|attacker|victim|shots, tick:record:x:y:turned. A side is",
             "# a column for each field, runs of value*ticks: %s" % ", ".join(k.lower() for k in ("STATE RECORD X HIGH TURNED FREEZE ATTACKING SAFE UNTOUCHED LOCK CLASS WALL HEALTH METER MODE TIMER HITS JUGGLED".split()))]
    for key in dict.fromkeys(RECORDED.values()):
        ticks = seen[key]
        side = lambda i: ",".join(" ".join(v if n == 1 else "%s*%d" % (v, n) for v, n in runs([t[i][c] for t in ticks])) for c in range(18))
        lines.append("|".join([*key, side(0), side(1), ";".join("%d:%s" % (t, s) for t, row in enumerate(ticks) for s in row[2].split(";") if s)]))
    SOURCE.write_text("\n".join(lines) + "\n")
    return len(lines) - 2


def ticks(n):
    return "%d tick%s" % (n, "" if n == 1 else "s")


class Case:
    """a recording and what can be read off it. Ticks count from 1, as the page shows them"""
    def __init__(self, sides, made):
        self.sides, self.made = sides, made
        self.p = [[phase(f) for f in s] for s in sides]
        for p in self.p:                                 # they bounce off the floor once: all of that is being down
            if "down" in p:
                k = p.index("down")
                p[k:] = ["down" if q.startswith("falling") else q for q in p[k:]]
        self.touch = [t + 1 for t in range(1, len(sides[1])) if int(sides[1][t][FREEZE]) > int(sides[1][t - 1][FREEZE]) and sides[1][t][STATE].startswith("0202")]
        self.back = [t + 1 for t in range(1, len(sides[0])) if int(sides[0][t][FREEZE]) > int(sides[0][t - 1][FREEZE]) and sides[0][t][STATE].startswith("0202")]

    def first(self, side, name, after=1):
        return next((t + 1 for t in range(after - 1, len(self.p[side])) if self.p[side][t] == name), None)

    def free(self, side):
        """the first tick from which that side is free to the end"""
        n = len(self.p[side])
        while n and self.p[side][n - 1] == "free":
            n -= 1
        return n + 1

    def long(self, side, name):
        return sum(p == name for p in self.p[side])

    def value(self, side, field, tick):
        return int(self.sides[side][tick - 1][field])


STEP = {"in the air": ("Jumping", ""), "frozen": ("Frozen by the hit", "Both stand still for a moment."), "falling, cannot recover yet": ("Falling, no way out yet", "The recovery is locked until the attacker can act again."),
        "falling, could recover": ("Falling, could recover", "Two punches would recover here. Without them any attack that reaches still hits."), "falling, too low to recover": ("Too low to recover", "Straight up it takes 48 pixels of height. With a direction, 16."),
        "cannot be hit": ("Cannot be hit", "Every attack goes through."), "blocking": ("Blocking", ""), "down": ("Down", "Landing, lying and getting up."), "rolling": ("Rolling", "Along the floor, and up sooner than by lying there."),
        "taking off or landing": ("Taking off or landing", ""), "attacking": ("Attacking", ""), "starting the mode": ("Starting the mode", "Punch and kick together.")}


def steps(c, side, said=()):
    """what that side goes through, one step for each phase; short ones between two alike are left out"""
    out, at, said = [], 1, dict(said)
    for name, n in runs(c.p[side]):
        if name != "free":
            title, text = STEP[name]
            out.append([at, at + n - 1, title, said.get(name, text)])
        at += n
    return out


def _hit(c, kind, answer):
    touch, free = c.touch[0], c.free(1)
    after = "Free again %s after the hit." % ticks(free - touch)
    if kind == "plain":
        safe = c.first(1, "cannot be hit")
        return ("An ordinary hit: they flip upright and cannot be hit on the way down.",
                "%s From tick %d on nothing can touch them, so there is no juggle.%s" % (after, safe, "" if answer == "nothing" else " The buttons do nothing here: there is nothing to recover from."), None,
                steps(c, 1, {"cannot be hit": "They turn upright by themselves. Every attack goes through until they land."}))
    could = [t + 1 for t, p in enumerate(c.p[1]) if p == "falling, could recover"]
    bar = ["Two punches recover", [[could[0], could[-1]]]]
    rows = steps(c, 1, {"cannot be hit": "The recovery. Every attack goes through for %s." % ticks(c.long(1, "cannot be hit"))})
    if answer == "nothing":
        return "A counter hit, and no answer: they fall all the way and lie there.", "%s They could have recovered from tick %d on, and could be hit again all the way down." % (after, could[0]), bar, rows
    if answer == "roll":
        rolled = c.first(1, "rolling")
        moved = abs(c.value(1, X, free) - c.value(1, X, rolled))
        return "Two kicks near the floor: they roll instead of lying there.", "%s The roll went %d pixels, toward the attacker." % (after, moved), bar, rows
    way = {"neutral": "", "forward": ", the stick held toward the attacker", "back": ", the stick held away from the attacker"}[answer]
    moved = c.value(1, X, free) - c.value(1, X, c.first(1, "cannot be hit"))
    return ("Two punches%s: they recover in the air." % way, "%s Nothing can hit them for %s, and they land %s." % (
        after, ticks(c.long(1, "cannot be hit")), "about where they were" if abs(moved) < 12 else "%d pixels %s" % (abs(moved), "further away" if moved > 0 else "closer, or on the other side")), bar, rows)


def _mode(c):
    on = [t + 1 for t, f in enumerate(c.sides[0]) if f[MODE] != "0"]
    return on and ["The mode runs", [[on[0], on[-1]]]]


def _juggle(c, place, mode):
    n, lost, rows = len(c.touch), c.value(1, HEALTH, 1) - c.value(1, HEALTH, len(c.sides[1])), []
    walls = [f[WALL] for f in c.sides[1]]
    bar = _mode(c) if mode == "mode" else ["Two punches recover", [[a, b] for a, b in _spans(c.p[1], "falling, could recover")]]
    for k, t in enumerate(c.touch):
        end = c.touch[k + 1] - 1 if k + 1 < n else c.free(1) - 1
        rows.append([t, end, "Hit %d%s" % (k + 1, ", a counter hit" if not k else ""), "%d pixels up, %d of 144 health." % (c.value(1, HIGH, t), c.value(1, HEALTH, max(1, t - 1)) - c.value(1, HEALTH, t))])
    safe = c.first(1, "cannot be hit", c.touch[-1])
    assert bool(safe and "3" in walls) == ((place, mode) != ("open", "mode")), "the wall rule did not come, or came where it should not"
    if place == "wall":
        rows.append([safe, safe + _span(c.p[1], safe) - 1, "Cannot be hit", "The wall was touched and they were hit once more: as soon as the attacker is free, everything goes through."])
        say = "At the wall the juggle ends by itself after %d hits." % n
        more = "Somebody who touched the wall can be hit once more. Then nothing can hit them until they are up."
    elif mode == "mode":
        say = "In the open it goes on until the mode runs out: %d hits here." % n
        more = "%d of 144 health. The mode's own hits are never counter hits: it needs one before, or it only flips them upright." % lost
    else:
        say = "In the open it goes on until the hits have pushed them to the wall: %d here." % n
        more = "%d of 144 health. Any tick marked below would have been enough to get out with two punches." % lost
    return say, more, bar, rows


def _spans(p, name):
    at, out = 1, []
    for v, n in runs(p):
        if v == name:
            out.append((at, at + n - 1))
        at += n
    return out


def _span(p, tick):
    return next(b - tick + 1 for a, b in _spans(p, p[tick - 1]) if a <= tick <= b)


def _guard(c, attack, ism):
    t, blocked = c.touch[0], c.sides[1][c.touch[0] - 1][CLASS] == "255"
    what = {"air": "a jumping attack", "ground": "an attack from the ground", "shot": "a fireball"}[attack]
    if blocked:
        return "Blocked: %s can be blocked in the air." % what, "They hold back and come down guarding. Free %s after the touch." % ticks(c.free(1) - t), None, steps(c, 1, {"blocking": "Holding back was enough. They fall while they guard."})
    if attack == "ground":
        return "Not blocked: nobody blocks a normal attack from the ground in the air.", "Holding back did nothing. This is the same in every ism.", None, steps(c, 1)
    return "Not blocked: X-ism has no guard in the air.", "The same button at the same moment is a block in the two other isms.", None, steps(c, 1)


def _mode_case(c, meter, other):
    bar, start = _mode(c), c.first(0, "starting the mode")
    a, b = bar[1][0]
    safe = _spans(c.p[0], "cannot be hit")
    rows = [[start, safe[0][0] - 1, "Punch and kick together", "%s is spent. The other side freezes for a moment." % ("All of the meter" if meter == "144" else "The half that was there")],
            [safe[0][0], safe[-1][1], "Cannot be hit", "%s." % ticks(safe[-1][1] - safe[0][0] + 1).capitalize()]]
    if other == "late":
        t = c.back[0]
        rows += [[safe[-1][1] + 1, t - 1, "The mode runs", "Now attacks hit as usual."], [t, c.free(0) - 1, "Hit: the mode is over", "One hit ends it, whatever was left."]]
        return "The mode ends with the first hit its owner takes.", "It would have gone on for %s." % ("462 ticks" if meter == "144" else "216 ticks"), bar, rows
    rows.append([safe[-1][1] + 1, b, "The mode runs", "%s in all, three for each unit of meter%s." % (ticks(b - a + 1), "; a full meter counts for a little more" if meter == "144" else "")])
    if other == "early":
        return "The punch goes through: starting the mode makes you untouchable.", "For %s after it starts nothing can hit. It is longer with more meter." % ticks(safe[-1][1] - safe[0][0] + 1), bar, rows
    return "%s of meter: %s of the mode." % ("A full bar" if meter == "144" else "Half a bar", ticks(b - a + 1)), "It costs all the meter there is, and takes a half at least. Nothing can hit its owner for the first %s." % ticks(safe[-1][1] - safe[0][0] + 1), bar, rows


SAY = {"hit": _hit, "juggle": _juggle, "guard": _guard, "mode": _mode_case}
GROUPS = [
    {"id": "hit", "title": "Hit out of a jump", "choices": [["The hit", [["counter", "Counter hit"], ["plain", "Ordinary hit"]]], ["The one who falls", [["nothing", "Does nothing"], ["neutral", "Two punches"], ["forward", "Two punches, forward"], ["back", "Two punches, back"], ["roll", "Two kicks at the floor"]]]]},
    {"id": "juggle", "title": "Hit again while falling", "choices": [["Where", [["open", "In the open"], ["wall", "At the wall"]]], ["The attacker", [["none", "Without the mode"], ["mode", "In the V-ism mode"]]]]},
    {"id": "guard", "title": "Blocking in the air", "choices": [["Against", [["air", "A jumping attack"], ["ground", "An attack from the ground"], ["shot", "A fireball"]]], ["The one who blocks", [["a", "A-ism"], ["v", "V-ism"], ["x", "X-ism"]]]]},
    {"id": "mode", "title": "The V-ism mode", "choices": [["Meter", [["144", "Full"], ["72", "Half"]]], ["The other side", [["nothing", "Stands there"], ["early", "Punches as it starts"], ["late", "Punches after that"]]]]}]
TABLES = [
    {"title": "The three isms", "head": ["", "A-ism", "V-ism", "X-ism"], "rows": [
        ["A medium punch of Ryu, against Ryu", "14", "12", "14"], ["A medium punch of Akuma, against Akuma", "13", "11", "15"], ["The same punch of Akuma, taken by it", "13", "13", "14"], ["Guard meter of Akuma", "60", "60", "76"],
        ["Blocks in the air", "yes", "yes, but not in the mode", "no"], ["Meter for a super", "48, 96 or 144", "none: it has the mode", "144"], ["Meter to counter out of a block", "48", "72", "cannot"]],
     "note": "A full meter is 144, full health as well."},
    {"title": "How long the V-ism mode lasts", "head": ["Meter", "The mode", "Cannot be hit at the start"], "rows": "mode", "note": "It takes 72 at least and spends all of it."}]
NOTES = ["Every tick was recorded in the game: Ryu against Ken. The falls of other fighters were not recorded.",
         "The attacker was kept beside the falling one so that the attacks reach. How many of these hits somebody could really follow up with was not tried.",
         "Recovering takes two punches on the same tick, once the attacker can act again. The direction held decides where it goes.",
         "A hit from a special or a super makes the long fall too, not only a counter hit.",
         "Nobody blocks in the air while their own V-ism mode runs, or after their guard was broken.",
         "The after-images of the V-ism mode are drawn paler. How far behind they are and what they hit with is not known yet.",
         "Hit sparks were not recorded."]


def _shots(made):
    """the shots of all ticks as things that go on: the same thing is the one nearest to where it was"""
    going, out = [], []
    for t, row in enumerate(made):
        left = list(row)
        for g in going[:]:
            near = min(left, key=lambda s: abs(s[1] - g[1][-1][1]) + abs(s[2] - g[1][-1][2]), default=None)
            if near and abs(near[1] - g[1][-1][1]) < 24:
                g[1].append(near); left.remove(near)
            else:
                going.remove(g); out.append(g)
        going += [[t + 1, [s]] for s in left]
    return [[first, runs([s[1] for s in l]), runs([s[2] for s in l]), runs([s[0] if s[3] else -s[0] for s in l])] for first, l in sorted(out + going, key=lambda g: g[0])]


def cases():
    R = recordings(SOURCE.read_text())
    return {page: Case(*R[key]) for page, key in RECORDED.items()}


def shot_records():
    """every frame record a shot was seen with"""
    return {s[0] for _, made in recordings(SOURCE.read_text()).values() for row in made for s in row}


def doc(pack):
    """None for a game nobody recorded this in."""
    if pack.id != "sfa3":
        return None
    from tools import sfa3_air
    out = {}
    for page, c in cases().items():
        group, *chosen = page.split(".")
        say, more, bar, rows = SAY[group](c, *chosen)
        out[page] = {"say": say, "more": more, "bar": bar, "steps": rows, "touch": c.touch + c.back, "back": c.back, "shots": _shots(c.made), "wall": max(int(f[X]) for f in c.sides[1]) if chosen[0] == "wall" else None,
                     "sides": [{"x": runs([int(f[X]) for f in s]), "y": runs([int(f[HIGH]) for f in s]), "r": runs([int(f[RECORD], 16) * (1 if f[TURNED] != "0" else -1) for f in s]), "p": runs([NAMES.index(q) for q in p])}
                               for s, p in zip(c.sides, c.p)]}
    tables = [dict(t, rows=[[name, ticks(sfa3_air.custom_combo(m)[0]), ticks(sfa3_air.custom_combo(m)[1])] for name, m in (("72, half", 72), ("108", 108), ("143", 143), ("144, full", 144))] if t["rows"] == "mode" else t["rows"]) for t in TABLES]
    return {"game": pack.id, "section": "Air and isms", "phases": PHASES, "who": WHO, "groups": GROUPS, "tables": tables, "notes": NOTES, "cases": out}


if __name__ == "__main__":
    assert sys.argv[1:2] == ["--gather"], __doc__
    print(gather(sys.argv[2:]), "cases")

"""What guarding looks like: games/vsav/sources/guard-census.txt (probes/nbneo/special-travel.lua, PROBE_CLASH=guard), both sides on every tick, and the
three numbers of the game's rules that the page explains it with, read from the ROM.

    python3 -m unittest tests.test_guard
"""
from __future__ import annotations

import functools
from dataclasses import dataclass, field
from pathlib import Path

from cps2 import image
from cps2.viewer import PHASE

SOURCES = Path(__file__).resolve().parents[2] / "games" / "vsav" / "sources"
CENSUS, CORNER = SOURCES / "guard-census.txt", SOURCES / "guard-corner-census.txt"      # in the open, and with the back of the one who guards to the wall
JUMPS = SOURCES / "guard-jump-census.txt"      # every other way to jump, attacks and specials in the air, and guarding in the air (PROBE_GUARD=jumps)
SPECIAL, SPECIAL_CORNER = SOURCES / "guard-special-census.txt", SOURCES / "guard-special-corner-census.txt"      # the same for specials, supers and throws
WORDS = {"lp": "light", "lk": "light", "mp": "medium", "mk": "medium", "hp": "heavy", "hk": "heavy", "es": "ES"}
KINDS = {"jump-early": "early", "jump-up": "up", "jump-over": "over", "jump-dash": "dash", "jump-twice": "twice", "jump-float": "float", "jump-super": "super", "jump-special": "airspecial", "jump-superspecial": "superspecial"}      # the recorder's words -> stances here, without hyphens
WITH = "morrigan"                       # one side of every recording
ART = "hit-sparks-fire-dust"             # the entry of the viewer that has the pictures of sparks and flashes
FIRST = "demitri"                       # who the page opens with
WINDOW, ODDS, PUSHES = 0x023960, 0x028D50, 0x02871C      # code; 8 masks of 32 bits; 3 curves
SOONEST = 4                            # ticks after the first touch a push block came at the earliest [MEASURED: 3 to 6 presses, one a tick, 4,773 push blocks]
SURE = 6                                # presses
FALLS = {"airborne": "in the air", "falling": "in the air", "downtime": "down", "getup": "getting up", "roll_slide": "getting up", "roll_recovery": "getting up", "reversal": "getting up", "thrown": "held"}

# what the page says below: what was recorded, and what was not
NOTES = [
    'One side is always the same character, because that is how it was recorded. How long a block lasts depends on the attack, not on who guards.',
    'A jumping attack is pressed as late as it can be and still touch, or for "Forward, early" as early as that. "Landing" on the strip means that a jumper can already attack or guard, but not walk yet.',
    'Missing under a kind of jump: the attack did not touch that way from the distances that were tried. A cross-up is only here when holding the old direction gets you hit.',
    'The kinds of jump, special moves from a jump, and guarding in the air were recorded in the open only.',
    'Guarding in the air was recorded in a jump straight up, against normal attacks. When you can act again after that was not measured.',
    'For normal attacks the two start 50 pixels apart, or closer when the attack does not reach. From further away the guarding side ends up further off, and hitting back reaches less.',
    'Special moves and supers are here from the ground and from a forward jump, and one throw for each character. Moves that only come out of a guard, those done by holding a direction first and then jumping, and jumps backward are not recorded yet.',
    'A special move that is missing does not touch someone who guards from 20 to 175 pixels away, or did not come out.',
    'Special moves are done from 50 pixels when they touch from there, otherwise from as near to that as they do. A shot from further away gives the attacker more time to recover than you see here.',
    'The attacker does one attack and then stands still, or keeps pressing the same button. In a match they would mix it with throws and other attacks.',
    'Push blocks press one new button every tick, faster than most people can. How many presses it took is luck, and is what happened in that recording.',
    'It was recorded at the slowest game speed, where every tick is drawn. Other speeds have the same ticks and draw fewer of them: choose one under the strip.',
    'Hit sparks, flashes and shots are where the game had them.',
    'Boxes are those of the picture on screen. The game can ignore them for a while: during the first part of a guard cancel, for example, nothing can hit.',
]


@dataclass
class Exchange:
    attacker: str
    defender: str
    stance: str
    button: str
    apart: int
    act: str                            # what the defender does: crouch, stand, push-l, push-m, push-h, cancel, strike; stay = does not change direction when jumped over; air = jumps too, and guards there; air-super = the same out of a super jump; air-push = and taps for a push block
    again: bool                         # the attacker keeps pressing the same button
    at: int                             # tick of the first contact; tick 1 = the first of the attack
    press: tuple | None                 # (presses it took, tick) of a push block
    cancel: int | None                  # tick a guard cancel came
    met: list                           # [(tick, "a" or "d": who was touched, "block", "hit" or "grab")]
    sides: list = field(default_factory=list)       # attacker, defender: {"x", "y", "r": [(record, turned round)], "w": words}, one entry a tick
    go: int = 1                         # first tick of the attack itself: later than 1 when a jump comes first
    corner: bool = False
    loose: list = field(default_factory=list)       # sparks, flashes, shots: (first tick, type, kind, [x], [height], [(record, turned round)])
    window: list = field(default_factory=list)      # ticks left to answer with a push block or a guard cancel
    move: tuple | None = None           # (id, strength) of a special that came out
    ready: int | None = None            # tick an attack from the air is over: a normal can start, though the landing goes on
    turn: int | None = None             # jumped over: the last tick to change direction on that still blocks


def _spread(text, make=str):
    out = []
    for part in text.split(","):
        value, _, n = part.partition("*")
        out += [make(value)] * int(n or 1)
    return out


def _record(v):
    return int(v.lstrip("~"), 16), v[0] == "~"


@functools.cache
def exchanges():
    """({(attacker, defender): [Exchange]}, [(attacker, defender, stance, button, corner) that does not reach])"""
    out, short = {}, []
    for corner, path, line in ((path in (CORNER, SPECIAL_CORNER), path, line) for path in (CENSUS, CORNER, SPECIAL, SPECIAL_CORNER, JUMPS) for line in path.read_text().splitlines()):
        w = line.split()
        if w[0] != "guard":
            continue
        w[3] = KINDS.get(w[3], w[3])
        w = ["do=air-push" if path == JUMPS and w[3] == "jump" and v == "do=push-l" else v for v in w]      # tapped for a push block while guarding in the air
        if w[5] == "none":
            short.append((*w[1:5], corner))
            continue
        if w[-1] == "none":                              # this answer only: a jumping attack that passes over a crouching guard, or nothing that touches somebody in the air
            continue
        kv = dict(p.split("=", 1) for p in w[5:])
        sides = [{"x": _spread(kv[s + "x"], int), "y": _spread(kv[s + "y"], int), "r": _spread(kv[s + "r"], _record), "w": _spread(kv[s + "w"])} for s in "ad"]
        n = [int(v) for v in kv["press"].split("/")] if kv["press"] != "-" else None
        met = [(int(t), who, how) for t, who, how in (m.split(":") for m in kv["met"].split(",") if m)]
        if (int(kv["at"]), "d") not in [m[:2] for m in met]:      # a touch that freezes nobody is only in at=
            met = sorted(met + [(int(kv["at"]), "d", kv["how"])])
        clock = _spread(kv["w"], lambda v: int(v.split("/")[0]))
        # a touch while the last one still freezes them, or one that freezes nobody, is not in met=: the clock starts over at 14 on the tick after it
        met = sorted(met + [(k, "d", "block") for k in range(1, len(clock)) if clock[k] > clock[k - 1] and not any(t == k and who == "d" for t, who, _ in met)])
        loose = []
        for part in kv["fx"].split("|") if kv.get("fx", "-") != "-" else ():
            first, kind, runs = part.split(":")
            x, y, r = runs.split(";")
            loose.append((int(first), *(int(v, 16) for v in kind.split(".")), _spread(x, int), _spread(y, int), _spread(r, _record)))
        out.setdefault((w[1], w[2]), []).append(Exchange(w[1], w[2], w[3], w[4], int(kv["d"]), kv["do"], kv["again"] == "1", int(kv["at"]), tuple(n) if n else None,
                                                         None if kv["cancel"] == "-" else int(kv["cancel"]), met, sides, int(kv.get("go", 1)), corner, loose, clock, tuple(int(v, 16) for v in kv["move"].split("/")) if "move" in kv else None,
                                                         int(kv["ready"]) if "ready" in kv and not any(who == "a" and t <= int(kv["ready"]) for t, who, _ in met) and kv["cancel"] == "-" else None, int(kv["turn"]) + 1 if "turn" in kv else None))
    return out, short


def phases(words, met, touches=0, go=1, ready=None):
    """the recorder's words of one side -> indexes into PHASES. met: {tick: "block" or "hit"} of the contacts it took. touches: the first tick it
    touches the other one; until then it starts up, also when the words know no attack box, as when something it throws or carries does the touching. go: the first tick of its attack, after a jump.
    ready: the tick it can attack again after that, while the words still know a landing to finish."""
    out, last = [], "hit"
    active = [w == "active" for w in words]
    fighting = [w.lstrip("+") in ("startup", "active", "recovery", "busy") or w == "+active" for w in words]
    for k, w in enumerate(words):
        last = met.get(k + 1, last)
        word = w.lstrip("+")
        if k + 1 < go:
            name = "in the air"
        elif ready and k + 1 >= ready and word != "free" and not any(v.lstrip("+") in ("startup", "active") for v in words[ready - 1:k + 1]) and (word == "recovery" or w[0] == "?"):
            name = "landing"
        elif word == "free":
            name = "free"
        elif w[0] == "+":
            name = "freeze"
        elif word in ("hurt", "pushback", "blockstun", "reacting"):
            name = "block stun" if last == "block" else "hit stun"
        elif word in FALLS:
            name = FALLS[word]
        elif word == "recovery" and k + 1 < touches and not any(active[:k]):
            name = "startup"
        elif word in ("active", "recovery", "startup"):
            name = word
        else:                                            # it cannot say: between two parts of a move, or the last tick of anything
            j = k + 1
            while j < len(words) and (fighting[j] or words[j][0] == "?"):
                if active[j]:
                    break
                j += 1
            more = j < len(words) and active[j]
            name = "startup" if more or not out else out[-1] if out[-1] != "free" else "recovery"
        out.append(name)
    return [PHASE[n] for n in out]


def _runs(values):
    out = []
    for v in values:
        if out and out[-1][0] == v:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return out


def rules(pack):
    """{"soonest": SOONEST, "window": ticks after the contact in which a push block or guard cancel is possible, "odds": chance of the nth press in 32nds, "push": pixels for a
    light, medium and heavy press}"""
    code, data = image.load(pack, "code"), image.load(pack, "data")
    if code[WINDOW:WINDOW + 2] != b"\x1d\x7c":
        raise ValueError("no move.b #n,d16(a6) at 0x%06X" % WINDOW)
    push = []
    for k in range(3):
        a = PUSHES + int.from_bytes(data[PUSHES + 2 * k:PUSHES + 2 * k + 2], "big", signed=True)
        n = 0
        while data[a] < 0x80:
            n, a = n + data[a], a + 1
        push.append(n)
    return {"window": code[WINDOW + 3], "soonest": SOONEST, "odds": [bin(int.from_bytes(data[ODDS + 4 * n:ODDS + 4 * n + 4], "big")).count("1") for n in range(1, SURE + 1)], "push": push, "notes": NOTES}


def specials(pair, names):
    """{(button of the census, corner): {"button", "name", "strength", "needs"}} of the specials one side does at the other. Two inputs or buttons that bring out
    the very same move are given once. needs: the guard it has to be met with, "stand" or "crouch", "nothing" when it beats both, "unknown" when it
    beats one and never touched the other; "" = either."""
    out, first, words, how = {}, {}, {}, {}
    for e in pair:
        if e.move:
            how.setdefault((e.button, e.corner), {}).setdefault(e.act, e.met[0][2])
            if not e.button.startswith("Throw"):
                words.setdefault(e.move, set()).add(e.button.rsplit("/", 1)[1])
    for e in pair:
        if not e.move or (e.button, e.corner) in out:
            continue
        thrown = e.button.startswith("Throw")
        if first.setdefault(("throw" if thrown else e.move, e.corner), e.button) != e.button:
            continue
        low, high = (how[e.button, e.corner].get(a, how.get((e.button, not e.corner), {}).get(a)) for a in ("crouch", "stand"))      # not touched here, but in the other place
        needs = "" if low == high == "block" or None in (low, high) and "block" in (low, high) else "crouch" if low == "block" else "stand" if high == "block" else "unknown" if None in (low, high) and "hit" in (low, high) else "nothing"
        key = e.button.rsplit("/", 1)[1]
        out[e.button, e.corner] = {"button": "throw", "name": "Throw", "strength": "", "needs": needs} if thrown else {
            "button": "%02X.%s" % (e.move[0], key) if key != "-" else "%02X" % e.move[0],      # no hyphen: links and buttons of the page join stance and button with one
             "name": names[e.move[0]], "strength": WORDS.get(key, "") if len(words[e.move]) == 1 else "", "needs": needs}
    return out


def docs(ids, names):
    """{character id: what its page of exchanges holds}, for each id the census has, which has no hyphens. names: {character id: {number of a move: its name}}"""
    named = {cid.replace("-", ""): n for cid, n in names.items()}
    out = {}
    both, short = exchanges()
    for cid in ids:
        slug = cid.replace("-", "")
        rows = []
        for attacks, pair in ((1, (slug, WITH)), (0, (WITH, slug))):
            if slug == WITH and not attacks:
                continue
            special = {st: specials([e for e in both.get(pair, ()) if e.stance == st], named.get(pair[0], {})) for st in ("special", "airspecial", "superspecial")}
            for e in both.get(pair, ()):
                about = special[e.stance].get((e.button, e.corner)) if e.move else {"button": e.button}
                if about is None:
                    continue
                if e.act == "air-push" or e.act.startswith("push") and not e.press or e.act == "cancel" and not e.cancel:
                    continue                             # it never came: a character who has none, or the guard was beaten
                met = [{t: how for t, who, how in e.met if who == s} for s in "ad"]
                rows.append({"attacks": attacks, "stance": e.stance, **about, "apart": e.apart, **({"go": e.go} if e.go > 1 else {}), **({"turn": e.turn} if e.turn else {}), **({"corner": 1} if e.corner else {}), "act": e.act, "again": int(e.again), "at": e.at, "press": e.press, "cancel": e.cancel, "met": e.met, "fx": [[first, _runs(x), _runs(y), _runs([-a if t else a for a, t in r])] for first, _, _, x, y, r in e.loose],
                             "sides": [{"x": _runs(s["x"]), "y": _runs(s["y"]), "r": _runs([-a if t else a for a, t in s["r"]]), "p": _runs(phases(s["w"], m, touches, go, ready))} for s, m, touches, go, ready in zip(e.sides, met, (e.at, 0), (e.go, 1), (e.ready, None))]})
        if rows:
            out[cid] = {"id": cid, "with": WITH, "rows": rows}
    return out

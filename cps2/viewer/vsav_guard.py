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
WITH = "morrigan"                       # one side of every recording
ART = "hit-sparks-fire-dust"             # the entry of the viewer that has the pictures of sparks and flashes
FIRST = "demitri"                       # who the page opens with
WINDOW, ODDS, PUSHES = 0x023960, 0x028D50, 0x02871C      # code; 8 masks of 32 bits; 3 curves
SURE = 6                                # presses
FALLS = {"airborne": "in the air", "falling": "in the air", "downtime": "down", "getup": "getting up", "roll_slide": "getting up", "roll_recovery": "getting up", "reversal": "getting up", "thrown": "held"}


@dataclass
class Exchange:
    attacker: str
    defender: str
    stance: str
    button: str
    apart: int
    act: str                            # what the defender does: crouch, stand, push-l, push-m, push-h, cancel, strike
    again: bool                         # the attacker keeps pressing the same button
    at: int                             # tick of the first contact; tick 1 = the first of the attack
    press: tuple | None                 # (presses it took, tick) of a push block
    cancel: int | None                  # tick a guard cancel came
    met: list                           # [(tick, "a" or "d": who was touched, "block" or "hit")]
    sides: list = field(default_factory=list)       # attacker, defender: {"x", "y", "r": [(record, turned round)], "w": words}, one entry a tick
    go: int = 1                         # first tick of the attack itself: later than 1 when a jump comes first
    corner: bool = False
    loose: list = field(default_factory=list)       # sparks, flashes, shots: (first tick, type, kind, [x], [height], [(record, turned round)])
    window: list = field(default_factory=list)      # ticks left to answer with a push block or a guard cancel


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
    for corner, line in ((path == CORNER, line) for path in (CENSUS, CORNER) for line in path.read_text().splitlines()):
        w = line.split()
        if w[0] != "guard":
            continue
        if w[5] == "none":
            short.append((*w[1:5], corner))
            continue
        if w[-1] == "none":                              # this answer only: a jumping attack that passes over a crouching guard
            continue
        kv = dict(p.split("=", 1) for p in w[5:])
        sides = [{"x": _spread(kv[s + "x"], int), "y": _spread(kv[s + "y"], int), "r": _spread(kv[s + "r"], _record), "w": _spread(kv[s + "w"])} for s in "ad"]
        n = [int(v) for v in kv["press"].split("/")] if kv["press"] != "-" else None
        met = [(int(t), who, how) for t, who, how in (m.split(":") for m in kv["met"].split(","))]
        clock = _spread(kv["w"], lambda v: int(v.split("/")[0]))
        # a touch while the last one still freezes them is not in met=: the clock starts over at 14 on the tick after it
        met = sorted(met + [(k, "d", "block") for k in range(1, len(clock)) if clock[k] > clock[k - 1] > 0 and not any(t == k and who == "d" for t, who, _ in met)])
        loose = []
        for part in kv["fx"].split("|") if kv.get("fx", "-") != "-" else ():
            first, kind, runs = part.split(":")
            x, y, r = runs.split(";")
            loose.append((int(first), *(int(v, 16) for v in kind.split(".")), _spread(x, int), _spread(y, int), _spread(r, _record)))
        out.setdefault((w[1], w[2]), []).append(Exchange(w[1], w[2], w[3], w[4], int(kv["d"]), kv["do"], kv["again"] == "1", int(kv["at"]), tuple(n) if n else None,
                                                         None if kv["cancel"] == "-" else int(kv["cancel"]), met, sides, int(kv.get("go", 1)), corner, loose, clock))
    return out, short


def phases(words, met, touches=0, go=1):
    """the recorder's words of one side -> indexes into PHASES. met: {tick: "block" or "hit"} of the contacts it took. touches: the first tick it
    touches the other one; until then it starts up, also when the words know no attack box, as when something it throws or carries does the touching. go: the first tick of its attack, after a jump."""
    out, last = [], "hit"
    active = [w == "active" for w in words]
    fighting = [w.lstrip("+") in ("startup", "active", "recovery", "busy") or w == "+active" for w in words]
    for k, w in enumerate(words):
        last = met.get(k + 1, last)
        word = w.lstrip("+")
        if k + 1 < go:
            name = "in the air"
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
    """{"window": ticks after the contact in which a push block or guard cancel is possible, "odds": chance of the nth press in 32nds, "push": pixels for a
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
    return {"window": code[WINDOW + 3], "odds": [bin(int.from_bytes(data[ODDS + 4 * n:ODDS + 4 * n + 4], "big")).count("1") for n in range(1, SURE + 1)], "push": push}


def docs(ids):
    """{character id: what its page of exchanges holds}, for each id the census has. The names there have no hyphens."""
    out = {}
    both, short = exchanges()
    for cid in ids:
        slug = cid.replace("-", "")
        rows = []
        for attacks, pair in ((1, (slug, WITH)), (0, (WITH, slug))):
            if slug == WITH and not attacks:
                continue
            for e in both.get(pair, ()):
                if e.act.startswith("push") and not e.press or e.act == "cancel" and not e.cancel:
                    continue                             # it never came: a character who has none, or the guard was beaten
                met = [{t: how for t, who, how in e.met if who == s} for s in "ad"]
                rows.append({"attacks": attacks, "stance": e.stance, "button": e.button, "apart": e.apart, **({"go": e.go} if e.go > 1 else {}), **({"corner": 1} if e.corner else {}), "act": e.act, "again": int(e.again), "at": e.at, "press": e.press, "cancel": e.cancel, "met": e.met, "fx": [[first, _runs(x), _runs(y), _runs([-a if t else a for a, t in r])] for first, _, _, x, y, r in e.loose],
                             "sides": [{"x": _runs(s["x"]), "y": _runs(s["y"]), "r": _runs([-a if t else a for a, t in s["r"]]), "p": _runs(phases(s["w"], m, touches, go))} for s, m, touches, go in zip(e.sides, met, (e.at, 0), (e.go, 1))]})
        if rows:
            out[cid] = {"id": cid, "with": WITH, "rows": rows}
    return out

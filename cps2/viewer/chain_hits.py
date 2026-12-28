"""What docs/viewer/chains.js plays a route with: every normal attack touching somebody who stands there, on both sides, and the ticks on which the next
button may be pressed. Recorded by probes/nbneo/chain-hits.lua into games/<game>/sources/chain-hits.txt.

    python3 -m cps2.viewer.chain_hits --gather <game> <file of each fighter ...>      # writes the source; python3 -m unittest tests.test_chain_hits checks it

hits(game) -> {who: {way: {button: [version]}}}, one or a close and a far version: [first tick it touched, gap, me, it, [from, to pixels apart], every tick it touched]; way: stand, crouch, air. A side is [x, height, record, frozen, reeling] as runs [value, ticks];
    x from where the attacker began, a negative record is turned round. Tick 1 = the first of the attack. The first is None where nothing touched
least(game) -> {who: {way: pixels apart at the least}}
pairs(game) -> {who: {way: {first: {second: [[press after the touch, ticks from the game's word to the true beginning of the second, or less than 0: so many of its ticks are skipped]]}}}}
windows(game) -> {who: {way: {button: [first tick it touched, [[first press, last press, tick the next one was called, 0 = always that tick, 1 = a tick later for every tick later]]]}}}      way+ = the first one's far version
"""
import functools
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def source(game):
    return ROOT / "games" / game / "sources/chain-hits.txt"


def _runs(text, make=int):
    return [[make(v), int(n or 1)] for v, _, n in (p.partition("*") for p in text.split())]


def _record(v):
    return -int(v[1:], 16) if v[0] == "~" else int(v, 16)


def _side(text):
    x, y, r, f, k = text.split(",")
    return [_runs(x), _runs(y, lambda v: int(v.replace("-0", "0") if v == "-0" else v)), _runs(r, _record), _runs(f), _runs(k)]


def _presses(text):
    out = []
    for p, t in (map(int, w.split(":")) for w in text.split()):
        if out and p == out[-1][1] + 1:
            a, b, first, slope = out[-1]
            if a == b and t - first in (0, 1):
                out[-1] = [a, p, first, t - first]
                continue
            if a != b and t == first + slope * (p - a):
                out[-1][1] = p
                continue
        out.append([p, p, t, 0])
    return out


def began(records, versions):
    """on which of these ticks an attack really began: the recorded pictures are laid over the ones seen, and what counts is where the later ones fit. None: they do not"""
    seen, best = _spread(records), (0, None)
    for h in versions:
        if h[0] is not None:
            frozen, r = _spread(h[2][3]), _spread(h[2][2])
            own = [v for v, f in zip(r, frozen) if not f][:h[0] + 6]
            for s in range(-6, 5):
                fit = [k for k in range(1, len(seen)) if 0 <= k - s < len(own) and own[k - s] == seen[k]]
                turns = [k for k in fit if k - 1 in fit and seen[k - 1] != seen[k]]
                best = max(best, (len(turns) * 20 + len(fit), s), key=lambda v: (v[0], -abs((v[1] or 0) - 1)))
    return best[1]


@functools.cache
def _read(game):
    out = {k: {} for k in ("hits", "windows", "pairs", "who", "least")}
    lines = [x.split("|") for x in source(game).read_text().splitlines() if x[0] != "#"]
    for who, kind, *w in sorted(lines, key=lambda x: x[1] == "pairs"):                      # the pairs need the hits
        mine = out[kind].setdefault(who, {}) if kind != "who" else None
        if kind == "who":
            out["who"][w[0]] = w[1]
        elif kind == "least":
            mine[w[0]] = int(w[1])
        elif kind == "hits":
            way, button, gap, touch, a, d, apart, *every = w
            mine.setdefault(way, {}).setdefault(button, []).append([None if touch == "none" else int(touch), int(gap), a and _side(a), d and _side(d), list(map(int, apart.split("-"))), [int(t) for t in " ".join(every).split()]])
        elif kind == "windows":
            way, a, _, touch, presses = w
            mine.setdefault(way, {})[a] = [None if touch == "-" else int(touch), _presses(presses)]
        else:
            way, a, b, touch, seen = w
            to = "air" if way in ("jump", "super") else way.rstrip("+").split(">")[-1]
            for one in seen.split(","):
                press, _, records = one.split(":")
                s = began(_runs(records, _record), out["hits"][who][to][b])
                if s is not None:
                    mine.setdefault(way, {}).setdefault(a, {}).setdefault(b, []).append([int(press) - int(touch) + 1, s])
    return out


def hits(game):
    return _read(game)["hits"]


def windows(game):
    return _read(game)["windows"]


def pairs(game):
    return _read(game)["pairs"]


def least(game):
    return _read(game)["least"]


def other(game):
    """the one who gets hit: the number the game has for them"""
    (it,) = set(_read(game)["who"].values())
    return int(it)


def _spread(runs):
    return [v for v, n in runs for _ in range(n)]


def _pack(values):
    out = []
    for v in values:
        if out and out[-1][0] == v:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return out


def card(h, trip=None):
    """one attack as the page plays it, its freezes taken out, ticks counted from 0:
    {at: the tick it touches, apart: pixels between the two then, touches: [[own tick, where in `it` that begins, ticks it freezes the attacker]], me: [x, height, record],
    before: the other one's records until the touch, from, to: pixels apart at the start this version is for, it: [x, height, record, reeling] from the first touch on, x from where they
    were on the tick before, falls: they are thrown off their feet}"""
    touch, gap, me, it, (low, high), every = h
    if touch is None:
        return {"from": low, "to": high, "none": True}
    x, y, r, frozen, _ = map(_spread, me)
    dx, dy, dr, _, reels = map(_spread, it)
    at, last, every = touch - 1, max(touch - 2, 0), [t - 1 for t in every]
    own, when = [], []                                             # when: the own tick of every tick of the recording
    for k, f in enumerate(frozen):
        if not f or not k or not frozen[k - 1]:
            own.append(k)
        when.append(len(own) - 1)
    touches = []
    for n, t in enumerate(every):
        end = every[n + 1] if n + 1 < len(every) else len(frozen)
        touches.append([when[t], t - at, next((k - t for k in range(t, end) if not frozen[k]), end - t)])
    return {"from": low, "to": high, "at": at, "apart": dx[last] - x[last], "touches": touches, "falls": dr[at] == trip or dy[last] == dy[0] and max(dy[at:]) > dy[last] + 20,
            "me": [_pack([v[k] for k in own]) for v in (x, y, r)], "before": _pack(dr[:max(at, 1)]),
            "it": [_pack([v - dx[last] for v in dx[at:]]), _pack(dy[at:]), _pack(dr[at:]), _pack(reels[at:])]}


def trip(game):
    """the picture somebody who is swept off their feet begins with: what most crouching HK do"""
    seen = Counter(_spread(h[3][2])[h[0] - 1] for ways in hits(game).values() for h in ways["crouch"]["HK"] if h[0] is not None)
    return seen.most_common(1)[0][0]


def pages(game, name):
    """for data/chains/<game>.js; name: what the recording calls a fighter -> the id"""
    swept = trip(game)
    low = lambda ways, f: {way: {b.lower(): f(v) for b, v in bs.items()} for way, bs in ways.items()}      # noqa: E731
    return {"hits": {name(w): low(ways, lambda v: [card(h, swept) for h in v]) for w, ways in hits(game).items()},
            "windows": {name(w): {way: {b.lower(): v for b, v in bs.items() if v[0] is not None} for way, bs in ways.items()} for w, ways in windows(game).items()},
            "begins": {name(w): low(ways, lambda v: {b.lower(): x if len({s for _, s in x}) > 1 else x[:1] for b, x in v.items()}) for w, ways in pairs(game).items()},
            "least": {name(w): v for w, v in least(game).items()}}


def gather(game, files):
    out = ["# Normal attacks touching somebody who stands there, and when the next button may be pressed: probes/nbneo/chain-hits.lua, the fighter in front of each line. Made by python3 -m cps2.viewer.chain_hits --gather"]
    for f in sorted(files):
        who = re.match(r"\w+?-(\w+)-(hits|windows|pairs|least)", Path(f).name)[1]
        lines = [x.split("|", 1)[1] for x in Path(f).read_text().splitlines()]
        assert lines[-1:] == ["done"], f
        out += [who + "|" + x for x in lines[:-1]]
    source(game).write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    gather(sys.argv[2], sys.argv[3:])

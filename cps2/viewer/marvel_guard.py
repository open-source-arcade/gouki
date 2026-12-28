"""The Guarding page of the two Marvel games: both sides on every tick, as probes/nbneo/lib/marvel-guard.lua wrote them, in the rows docs/viewer/guard.js reads.
xmcota_guard.py and xmvsf_guard.py say what each game's states mean, and what its page says.
"""
from __future__ import annotations

import functools
import re

from cps2.viewer import PHASE, Anim, Character, Frame, Palette
from cps2.viewer.vsav_guard import Exchange, _record, _runs, _spread, specials

SPARKS = "sparks"
SHARED = 32                             # from here on the colour lines are not a fighter's own
ART = "hit-sparks-and-dust"             # the entry of the viewer that has the pictures of sparks
NEAR = 0x400                            # bytes from a picture of theirs
NORMAL = ("stand", "crouch", "jump")


def code(word):
    return int(re.match("[0-9A-F]+", word)[0], 16)


class Recording:
    """path: the recording. known: number of the character on one side of all of it. kinds(code) -> what a state is: "attack", "hit", "held", "down", "getting up", "falling" (after a
    hit), "landing" (before an attack from the air it is the crouch before the jump), or None. ground: states done on the ground, where some hover a little above it.
    aura: the records of the glow around somebody with meter, which has nothing to do with a hit: not on the page"""

    def __init__(self, path, known, kinds, ground, jumps=False, short=None, aura=()):
        self.path, self.known, self.kind, self.ground, self.jumps, self.short = path, known, functools.cache(kinds), ground, jumps, short
        self.aura = aura

    def about_hits(self, loose):
        """the loose things without the aura. One place in memory can hold an aura and then something else, so it goes by the tick"""
        for first, a, b, x, y, r in loose:
            on = [q not in self.aura for q, _ in r]
            for k, here in enumerate(on):
                if here and (k == 0 or not on[k - 1]):
                    end = next((j for j in range(k, len(on)) if not on[j]), len(on))
                    yield first + k, a, b, x[k:end], y[k:end], r[k:end]

    def attacks(self, word):
        return self.kind(code(word)) == "attack"

    def aloft(self, word):
        return "^" in word and code(word) not in self.ground

    def phases(self, words, go=1):
        """the recorder's words of one side -> names of PHASES, "?" for an attack whose box is not out; and where it attacks. go: the tick its attack begins on, after a jump"""
        acts = [self.attacks(w) for w in words]
        out = []
        for k, w in enumerate(words):
            kind, air = self.kind(code(w)), self.aloft(w)
            if kind == "hit":
                name = "freeze" if "f" in w else "in the air" if air else "hit stun"
            elif kind in ("held", "down", "getting up"):
                name = kind
            elif "g" in w:
                name = "freeze" if "f" in w else "block stun"
            elif acts[k]:
                name = "freeze" if "f" in w else "active" if "a" in w else "?"
            elif "f" in w:
                name = "freeze"                            # the flash of the other one's super
            elif air or kind == "landing" and k + 1 < go:
                name = "in the air"
            elif k and (acts[k - 1] or self.aloft(words[k - 1])) and self.kind(code(words[k - 1])) not in ("falling", "hit"):
                name = "recovery"                          # a new attack shows on the second tick of standing, crouching, getting up from that, or landing [MEASURED, the recordings]
            elif kind == "landing":
                name = "landing"
            else:
                name = "free"
            out.append(name)
        return out, acts

    @functools.cached_property
    def both(self):
        """[Exchange] in the order recorded; {record: graphics bank} of the sparks and shots"""
        out, banks = [], {}
        for line in self.path.read_text().splitlines():
            f = line.split("|")
            if f[0] == "guard-art":
                banks.update((int(r, 16), int(b, 16)) for r, b in (v.split(":") for v in f[1].split()))
            if f[0] != "guard":
                continue
            a, d, stance, move, button, act, again, corner, apart, go, at, met, aw, dw, ax, dx, ay, dy, ar, dr, fx, answer = f[1:]
            sides = [{"x": _spread(x, int), "y": _spread(y, int), "r": _spread(r, _record), "w": _spread(w)} for x, y, r, w in ((ax, ay, ar, aw), (dx, dy, dr, dw))]
            loose = []
            for part in fx.split("/") if fx else ():
                first, x, y, r = part.split(":")
                loose.append((int(first), 0, 0, _spread(x, int), _spread(y, int), _spread(r, _record)))
            normal, tick, by = stance in NORMAL, None, None
            if answer != "-":
                tick, _, by = answer.partition(":")
                tick = int(tick)
            e = Exchange(int(a), int(d), stance, button.lower() if normal else "Throw/hp" if move == "Throw" else "%s/%s" % (move, button.lower()), int(apart), act, again == "1", int(at),
                         (1, tick) if act == "push" else None, tick if act == "cancel" else None,
                         [(int(t), who, how) for t, who, how in (m.split(":") for m in met.split(","))], sides, int(go), corner == "1", loose, move=None if normal else (move, button.lower()))
            e.by = by if act == "cancel" else None         # what came out: a move, or the number of a partner
            out.append(e)
        guards = {code(e.sides[1]["w"][e.press[1] - 1]) for e in out if e.act == "push"}
        poses = {}                                         # of a guard that nothing has touched yet
        for e in out:
            s = e.sides[1]
            poses.setdefault(e.defender, set()).update(q for (q, _), w in zip(s["r"][:e.at - 1], s["w"]) if "g" not in w and code(w) in guards)
        for e in out:
            if e.act == "push":                            # back in that pose while the attack is still out: the game leaves its mark standing, but nothing holds them
                w, r = e.sides[1]["w"], e.sides[1]["r"]
                k = next((k for k in range(e.press[1] - 1, len(w)) if r[k][0] in poses[e.defender]), len(w))
                while k < len(w) and "f" not in w[k]:
                    w[k] = w[k].replace("g", "")
                    k += 1
        return out, banks

    def exchanges(self):
        return self.both

    def begins(self, e):
        """the places in the attacker's words where an attack starts: its first picture shows again"""
        r, w = e.sides[0]["r"], e.sides[0]["w"]
        first = r[e.go - 1]
        return [e.go - 1] + [k for k in range(e.at, len(r)) if e.again and r[k] == first and r[k - 1] != first and self.attacks(w[k])]

    def side(self, e, i, follows=None):
        """the phases of one side, a tick each. follows: what Compare knows of contacts; with it the attacker is free on the tick it says there"""
        words = e.sides[i]["w"]
        out, acts = self.phases(words, e.go if i == 0 else 1)
        if i:                                                # their only attack is hitting back; what touches can be a thing, as with Storm
            return settled(out, acts, [], next((t for t, who, _ in e.met if who == "a"), len(words)))
        settled(out, acts, self.begins(e), e.at)
        names = {"stand": "Standing", "crouch": "Crouching", **({"jump": "Jumping"} if self.jumps else {})}
        key = (e.attacker, names.get(e.stance) or e.move and e.move[0], "air" if e.stance == "jump" or self.jumps and e.stance == "airspecial" else "ground", (e.move[1] if e.move else e.button).upper(), e.met[0][2])
        if follows and key in follows.contacts and (self.jumps or e.stance != "airspecial") and not e.again and not any(who == "a" for _, who, _ in e.met):
            start = e.at - (0 if self.jumps else -1) - 1
            own = " ".join(re.sub(r"^[0-9A-F]+", lambda m: "%X" % getattr(follows, "state", int)(int(m[0], 16)), w) for w in words[start:])
            free = start + follows.free(key, own) - 1
            for k in range(start, len(out)):
                if k >= free and out[k] == "recovery" or k < free and out[k] in ("free", "landing"):
                    out[k] = "free" if k >= free else "recovery"
        return out

    def docs(self, ids, moves, follows, own=None):
        """{character id: what its page holds}. ids: by character number. moves: {number: [names of its special moves]}. own: a set of the frames of each, for the tick on which a partner is seen:
        the one who leaves is still on screen for a while"""
        both = {}
        for e in self.both[0]:
            both.setdefault((e.attacker, e.defender), []).append(e)
        out = {}
        for n, cid in enumerate(ids):
            rows = []
            for attacks, pair in ((1, (n, self.known)), (0, (self.known, n))):
                if n == self.known and not attacks:
                    continue
                place = {name: k for k, name in enumerate(moves[pair[0]])}
                es = both.get(pair, [])
                about = {}
                for st in ("special", "airspecial"):
                    mine = [e for e in es if e.stance == st]
                    keep = [e.move for e in mine]
                    for e in mine:
                        e.move = (place.get(e.move[0], 0xFF), e.move[1])
                    about[st] = specials(mine, {**{k: name for name, k in place.items()}, 0xFF: "Throw"})
                    for e, m in zip(mine, keep):
                        e.move = m
                for e in es:
                    row = about[e.stance].get((e.button, e.corner)) if e.move else {"button": e.button}
                    if row is None:
                        continue
                    by = {} if e.by is None else {"sub": [next((k + 1 for k, (q, _) in enumerate(e.sides[1]["r"]) if k + 1 >= e.cancel and q in own[int(e.by)] and q not in own[e.defender]), len(e.sides[1]["r"]) + 1), ids[int(e.by)]]} if e.by.isdigit() else {"by": e.by}
                    rows.append({"attacks": attacks, "stance": e.stance, **row, "apart": e.apart, **({"go": e.go} if e.go > 1 else {}), **({"corner": 1} if e.corner else {}), "act": e.act, "again": int(e.again), "at": e.at,
                                 "press": e.press, "cancel": e.cancel, **by, "met": e.met, "fx": [[first, _runs(x), _runs(y), _runs([-a if t else a for a, t in r])] for first, _, _, x, y, r in self.about_hits(e.loose)],
                                 "sides": [{"x": _runs(s["x"]), "y": _runs(s["y"]), "r": _runs([-a if t else a for a, t in s["r"]]), "p": _runs([PHASE[p] for p in self.side(e, i, follows)])} for i, s in enumerate(e.sides)]})
            if rows:
                out[cid] = {"id": cid, "with": ids[self.known], "rows": rows}
        return out

    def art(self, rom, chars):
        """the pictures around a hit that nobody's animations lead to: a fighter's own, told by where the ROM has them, are given to that fighter; what everybody
        shares is the entry returned"""
        es, banks = self.both
        of = [sorted(f.addr for a in c.anims for f in a.frames) for c in chars]
        own, there = [set(l) for l in of], {}
        for e in es:
            here = {e.attacker, e.defender} | ({int(e.by)} if e.by and e.by.isdigit() else set())
            for q in {q for r in (*(r for *_, r in e.loose), *(s["r"] for s in e.sides)) for q, _ in r} - set().union(*(own[n] for n in here)):      # dust can be in the list of a third one
                there[q] = there.get(q, here) & here
        seen = set(there)
        body = {q for e in es for s in e.sides for q, _ in s["r"]}
        walk = lambda q: rom.walk(q, self.short) if self.short and q not in body else rom.walk(q)
        after = {f[0] for q in seen for f in walk(q)[0][1:]}
        anims, shown = [], set()
        for q in sorted(seen - after) + sorted(seen & after):
            if q in shown:
                continue
            owner = next((n for n, l in enumerate(of) if n in there[q] and any(l[0] < q < l[-1] and abs(q - k) < NEAR for k in l)), None)
            if owner is None and any(q in l for l in own):   # another fighter's, in the colours of the one who makes it here
                owner = max(there[q], key=lambda n: n != self.known, default=None)
            walked, end = walk(q)
            if owner is None and any(p.line < SHARED for a, _, sl, _ in walked for p in rom.pieces(0, sl, banks.get(a, banks.get(q)))[0]):      # in a fighter's own colours
                owner = max(there[q], key=lambda n: n != self.known, default=None)
            frames = []
            for a, ticks, sl, _ in walked:
                pieces, note = rom.pieces(owner or 0, sl, banks.get(a, banks.get(q)))
                frames.append(Frame(a, ticks, pieces, note=note))
            shown |= {f.addr for f in frames}
            to = anims if owner is None else chars[owner].anims
            to.append(Anim(SPARKS, sum(a.group == SPARKS for a in to), q, frames, end))
        first = next((a.id for a in anims if a.frames[0].pieces), None)
        return Character("Hit sparks and dust", anims, [Palette("As seen in play", "Colours", {})], first, section="Shared art",
                         source="Pictures that were on screen around a hit or a block while the Guarding page was recorded, and that belong to no character's animations.")


def settled(out, acts, begins, touch):
    """what an attack does while its box is not out: starts up while it still comes, up to the next attack that begins"""
    ends = sorted(b for b in begins) + [len(out)]
    for k, name in enumerate(out):
        if name != "?":
            continue
        stop = next(e for e in ends if e > k)
        end = next((j for j in range(k, stop) if not acts[j]), stop)
        start = max([b for b in begins if b <= k] or [0])
        out[k] = "startup" if "active" in out[k:end] or "active" not in out[start:k] and k + 1 < touch else "recovery"
    return out

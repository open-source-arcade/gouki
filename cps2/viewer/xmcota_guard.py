"""What guarding looks like in X-Men: Children of the Atom: games/xmcota/sources/guard.txt (probes/nbneo/xmcota-guard.lua), both sides on every tick, in the
rows docs/viewer/guard.js reads. This game has neither push blocks nor guard cancels that anybody has seen, so the page says nothing of them.

    python3 -m unittest tests.test_xmcota_guard
"""
from __future__ import annotations

import functools
import re
from pathlib import Path

from cps2.viewer import PHASE, Anim, Character, Frame, Palette
from cps2.viewer.xmvsf import SPARKS
from cps2.viewer.vsav_guard import Exchange, _record, _runs, _spread, specials

GUARD = Path(__file__).resolve().parents[2] / "games/xmcota/sources/guard.txt"
WITH = 1                                # Psylocke, one side of every recording
ART = "hit-sparks-and-dust"             # the entry of the viewer that has the pictures of sparks
NEAR = 0x400                            # bytes from a picture of theirs
NOTES = [
    "One side is always the same character, because that is how it was recorded. How long a block lasts depends on the attack, not on who guards.",
    "Everything was read a moment before the game looks for contacts, so a freeze shows on the tick after the touch.",
    "A jumping attack is from a jump forward, pressed as late as it can be and still touch. \"Landing\" on the strip means that a jumper can already attack or guard, but not walk yet.",
    "Special moves are done from 50 pixels when they touch from there, otherwise from as near to that as they do. One that is missing did not touch someone who guards from 50 to 175 pixels away, did not come out, or was not over within 7 seconds.",
    "Special moves from a jump, and guarding in the air, were recorded in the open only. Guarding in the air is a jump straight up against normal attacks from the ground.",
    "Moves that follow another one, jumps backward or straight up, and attacks from super jumps are not recorded yet.",
    "The attacker does one attack and then stands still, or presses the same button again as soon as it works. In a match they would mix it with throws and other attacks.",
    "Hitting back is a crouching light kick, pressed on the first tick on which it comes out.",
    "No push block and no guard cancel is shown, because none has been found in this game. Whether it has something like them was not searched for in its code.",
    "Armour holds or breaks as it did in that one exchange, begun with the armour fresh.",
    "Up close at least one fighter has other standing punches than from further away. Here are the ones that come out at the distance shown.",
    "Both had a full meter all the time. The coloured flames around them are from that.",
    "Hit sparks, flashes and shots are where the game had them.",
]
LESSONS = {
    "Grabs": "A throw comes out up close, before there is anything to guard. Holding back does not stop it: jump, stay out of reach, or hit first. Whoever is already guarding cannot be thrown, though.",
    "Jumping in": "An attack from the air has to be guarded standing. The attacker can press again on the second tick after they land, often while you are still stuck. Here a low kick follows, so you guard high, then low.",
    "Guarding in the air": "In a jump you can guard too, and here it also works against someone who stands on the ground. Not against everything, though: some low attacks get through. The block goes on after you land.",
    "Early or late": None, "Cross-ups": None, "Push block": None, "Guard cancel": None}
THROWS = "Holding back does nothing against a throw from nearby: there is no attack to guard yet, so nobody is in the guard pose. Somebody who already is cannot be thrown."      # [ROM 0x0153BE to 0x0154BA: the test refuses the states 0x1C and 0x1E]
RULES = {"tight": 1, "throws": THROWS, "notes": NOTES, "lessons": LESSONS}


GROUND = {0x00, 0x02, 0x06, 0x08, 0x0A, 0x1C}      # done on the ground, where Storm and Magneto hover a little above it


def _aloft(word):
    return "^" in word and _code(word) not in GROUND


def _code(word):
    return int(re.match("[0-9A-F]+", word)[0], 16)


def phases(words, go=1, touch=0):
    """the recorder's words of one side -> indexes into PHASES. go: the tick its attack begins on, after a jump. touch: the first contact, for an attack that throws
    something: until then it starts up"""
    acts = [0x20 <= _code(w) < 0x800 for w in words]
    out = []
    for k, w in enumerate(words):
        c, air = _code(w), _aloft(w)
        if c >= 0xC00:
            name = "freeze" if "f" in w else "in the air" if air else "hit stun"
        elif c >= 0x800:
            name = "held"
        elif c in (0x28, 0x1A):
            name = "down" if c == 0x28 else "getting up"
            acts[k] = False
        elif "g" in w:
            name = "freeze" if "f" in w else "block stun"
        elif acts[k]:
            name = "freeze" if "f" in w else "active" if "a" in w else "?"
        elif air or c == 4 and k + 1 < go:
            name = "in the air"
        elif k and (acts[k - 1] or _aloft(words[k - 1])) and _code(words[k - 1]) not in (0x16, 0xC00):
            name = "recovery"                          # a new attack shows on the second tick of standing, crouching, getting up from that, or landing [MEASURED, sources/guard.txt]
        elif c == 4:
            name = "landing"
        else:
            name = "free"
        out.append(name)
    return out, acts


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


@functools.cache
def exchanges(text=None):
    """[Exchange] in the order recorded; {record: graphics bank} of the sparks and shots"""
    out, banks = [], {}
    for line in (text or GUARD.read_text()).splitlines():
        f = line.split("|")
        if f[0] == "guard-art":
            banks.update((int(r, 16), int(b, 16)) for r, b in (v.split(":") for v in f[1].split()))
        if f[0] != "guard":
            continue
        a, d, stance, move, button, act, again, corner, apart, go, at, met, aw, dw, ax, dx, ay, dy, ar, dr, fx = f[1:]
        sides = [{"x": _spread(x, int), "y": _spread(y, int), "r": _spread(r, _record), "w": _spread(w)} for x, y, r, w in ((ax, ay, ar, aw), (dx, dy, dr, dw))]
        loose = []
        for part in fx.split("/") if fx else ():
            first, x, y, r = part.split(":")
            loose.append((int(first), 0, 0, _spread(x, int), _spread(y, int), _spread(r, _record)))
        normal = stance in ("stand", "crouch", "jump")
        out.append(Exchange(int(a), int(d), stance, button.lower() if normal else "Throw/hp" if move == "Throw" else "%s/%s" % (move, button.lower()), int(apart), act, again == "1", int(at), None, None,
                            [(int(t), who, how) for t, who, how in (m.split(":") for m in met.split(","))], sides, int(go), corner == "1", loose,
                            move=None if normal else (move, button.lower())))
    return out, banks


def begins(e):
    """the places in the attacker's words where an attack starts: its first picture shows again"""
    r, w = e.sides[0]["r"], e.sides[0]["w"]
    first = r[e.go - 1]
    return [e.go - 1] + [k for k in range(e.at, len(r)) if e.again and r[k] == first and r[k - 1] != first and 0x20 <= _code(w[k]) < 0x800]


def side(e, i, follows=None):
    """the phases of one side, a tick each. follows: what Compare knows of contacts (xmcota.py's Followed); with it the attacker is free on the tick it says there"""
    words = e.sides[i]["w"]
    out, acts = phases(words, e.go if i == 0 else 1)
    if i:                                                # their only attack is hitting back; what touches can be a thing, as with Storm
        return settled(out, acts, [], next((t for t, who, _ in e.met if who == "a"), len(words)))
    settled(out, acts, begins(e), e.at)
    key = (e.attacker, {"stand": "Standing", "crouch": "Crouching"}.get(e.stance) or e.move and e.move[0], "ground", (e.move[1] if e.move else e.button).upper(), e.met[0][2])
    if follows and key in follows.contacts and e.stance != "airspecial" and not e.again and not any(who == "a" for _, who, _ in e.met):
        own = " ".join(re.sub(r"^[0-9A-F]+", lambda m: "%X" % follows.state(int(m[0], 16)), w) for w in words[e.at:])
        free = e.at + follows.free(key, own) - 1
        for k in range(e.at, len(out)):
            if k >= free and out[k] == "recovery" or k < free and out[k] == "free":
                out[k] = "free" if k >= free else "recovery"
    return out


def docs(ids, moves, follows):
    """{character id: what its page holds}. ids: by character number. moves: {number: [names of its special moves]}"""
    both = {}
    for e in exchanges()[0]:
        both.setdefault((e.attacker, e.defender), []).append(e)
    out = {}
    for n, cid in enumerate(ids):
        rows = []
        for attacks, pair in ((1, (n, WITH)), (0, (WITH, n))):
            if n == WITH and not attacks:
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
                rows.append({"attacks": attacks, "stance": e.stance, **row, "apart": e.apart, **({"go": e.go} if e.go > 1 else {}), **({"corner": 1} if e.corner else {}), "act": e.act, "again": int(e.again), "at": e.at,
                             "press": None, "cancel": None, "met": e.met, "fx": [[first, _runs(x), _runs(y), _runs([-a if t else a for a, t in r])] for first, _, _, x, y, r in e.loose],
                             "sides": [{"x": _runs(s["x"]), "y": _runs(s["y"]), "r": _runs([-a if t else a for a, t in s["r"]]), "p": _runs([PHASE[p] for p in side(e, i, follows)])} for i, s in enumerate(e.sides)]})
        if rows:
            out[cid] = {"id": cid, "with": ids[WITH], "rows": rows}
    return out


def art(rom, chars):
    """the pictures around a hit that nobody's animations lead to: a fighter's own, told by where the ROM has them, are given to that fighter; what everybody
    shares is the entry returned"""
    es, banks = exchanges()
    of = [sorted(f.addr for a in c.anims for f in a.frames) for c in chars]
    own, there = [set(l) for l in of], {}
    for e in es:
        for q in {q for *_, r in e.loose for q, _ in r} - own[e.attacker] - own[e.defender]:      # dust can be in the list of a third one
            there[q] = there.get(q, {e.attacker, e.defender}) & {e.attacker, e.defender}
    seen = set(there)
    after = {f[0] for q in seen for f in rom.walk(q)[0][1:]}
    anims, shown = [], set()
    for q in sorted(seen - after) + sorted(seen & after):
        if q in shown:
            continue
        owner = next((n for n, l in enumerate(of) if n in there[q] and any(l[0] < q < l[-1] and abs(q - k) < NEAR for k in l)), None)
        if owner is None and any(q in l for l in own):   # another fighter's, in the colours of the one who makes it here
            owner = max(there[q], key=lambda n: n != WITH, default=None)
        walked, end = rom.walk(q)
        frames = []
        for a, ticks, sl, _ in walked:
            pieces, note = rom.pieces(owner or 0, sl, banks.get(a, banks[q]))
            frames.append(Frame(a, ticks, pieces, note=note))
        shown |= {f.addr for f in frames}
        to = anims if owner is None else chars[owner].anims
        to.append(Anim(SPARKS, sum(a.group == SPARKS for a in to), q, frames, end))
    first = next((a.id for a in anims if a.frames[0].pieces), None)
    return Character("Hit sparks and dust", anims, [Palette("As seen in play", "Colours", {})], first, section="Shared art",
                     source="Pictures that were on screen around a hit or a block while the Guarding page was recorded, and that belong to no character's animations.")

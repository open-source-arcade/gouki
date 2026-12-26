"""Adapter: X-Men: Children of the Atom -> the neutral viewer shape (cps2/viewer/__init__.py).

Every address comes from games/xmcota/game.toml. The tables, sprite lists, boxes and stages are read as in X-Men vs. Street Fighter
(cps2/viewer/xmvsf.py), with three differences.
The distances to groups and animations are SIGNED [ROM 0x009EF4, 0x009EFA: adda.w]: a group can name an animation that lies before it.
A sprite list has its tiles in total first and its type second [ROM 0x0139D8, 0x0139F0].
A frame is 8 bytes [ROM 0x001806]: a long whose low 24 bits lead to a PICTURE RECORD, flags
(word), ticks (word). Bit 15 of the ticks: the long after it is the next frame. A picture record is a sprite list (long), 12 bytes not
decoded, and 8 box ids (words) that number the character's boxes directly: there are no box sets.

tests/test_xmcota.py says how this was checked and what a pass is.
"""
from __future__ import annotations

import functools
import json
import re
from collections import Counter
from pathlib import Path

from cps2 import gfx, roms
from cps2.viewer import speeds
from cps2.viewer import PHASES, Anim, Box, Character, Frame, Game, Move, Name, Palette, Performance, leads, slug, xmcota_guard, xmvsf_stages
from cps2.viewer.xmvsf import GREYS, Contacts, JUMP, MAX_FRAMES, SHARED, SPARKS, THROW, UNKNOWN, Rom as Successor, _own, _other, _risen, _solo, _spans, _spread, _throws, JUMPS, presses, pressing, stances, stuck, tokens, travels, varies, version, near as nearby

RECORD, IDS = 8, 16
MOVES = Path(__file__).resolve().parent.parent.parent / "games/xmcota/special-anims.json"      # tools/xmvsf_specials.py --game xmcota
KINDS = {"special": "Special moves", "ability": "X-abilities", "super": "Super moves"}
BEFORE = {"after 236": "with the swords out, 236", "hurt 214": "214"}      # the list's motions that need something first
NO_BOX = ("Omega Destroyer", "Gou Shoryu Counter", "Tornado, pulling", "Tornado, pushing")      # they hit or move somebody, and no attack box was seen. The others without one touched nobody: about 370 times in
# matchups.txt, and at all distances of contacts.txt
LOOSE = ("Carbonadium Coil", "Sentinel Force")      # they do not always touch where the recorded one is: 9 of 60 matchups were wrong [OPEN: how they are placed]
GETS_UP = {0: 35, 6: 28, 7: 23, 9: 39}              # ticks of +0xA0 = 0x1A after a crouching HK; the others take 31 [MEASURED], the last two of them can be cut short. Juggernaut's armour kept them up
METER = 0x8E                                          # a full one [MEASURED +0x195]
TRAVEL, STANCES, OBJECTS, VARIES = (MOVES.parent / "sources" / n for n in ("travel.txt", "stances.txt", "objects.txt", "varies.txt"))      # tools/xmcota_travel.py
JUMPING, PRESSES = (TRAVEL.with_name(n) for n in ("jump-travel.txt", "jump-timing.txt"))      # tools/xmcota_jumps.py: jumping attacks from every jump, and when they can be pressed
NEAR = TRAVEL.with_name("near.txt")                    # tools/xmcota_travel.py --near: Akuma's standing attacks up close
# "up to so many pixels", from the middle of the attacker to the nearest edge of the other one's hurt boxes (the word +0xB6 [ROM 0x00A880 to 0x00A97C]): LP, MP and MK, HP, HK of
# Akuma are other ones there [ROM 0x034636, 0x034690, 0x0346EA, 0x034834, 0x03488E]. Nothing else in the program compares that word. Checked against 7 opponents: near-limits.txt
CLOSE = {"LP": 36, "MP": 48, "HP": 64, "MK": 48, "HK": 55}
NORMALS = {"Standing": "standing", "Crouching": "crouching", "Jumping": "jump straight up"}
NAMES = Path(__file__).resolve().parent.parent.parent / "games/xmcota/normal-anims.json"      # tools/xmvsf_normals.py --game xmcota


class Rom(Successor):
    TABLES = ("animations", "pages", "boxes", "palettes", "push", "attacks")

    KIND, TOTAL = 2, 0

    def groups(self, number):
        """[[address of every animation] of every group]. Nothing says how long a row is: it ends where another group, a character's table or something
        it leads to begins, or at the first distance that leads to no frame"""
        tops = [self.u32(self.table["animations"] + 4 * n) for n in range(len(self.pack.get("viewer.characters")))]
        top, starts = tops[number], []
        while top + 2 * len(starts) < min(starts, default=len(self.data)):
            starts.append(top + self.s16(top + 2 * len(starts)))
        out = []
        for g in starts:
            row, end = [], min(a for a in (*starts, *tops, len(self.data)) if a > g)
            while g + 2 * len(row) < end:
                at = g + self.s16(g + 2 * len(row))
                if not self.opens(at):
                    break
                row.append(at)
                end = min([end] + [at] * (at > g))
            out.append(row)
        return out

    def opens(self, at):
        """does a frame begin here?"""
        picture = self.u32(at) & 0xFFFFFF if not at & 1 and 0 < at < len(self.data) - RECORD else 1
        return not picture & 1 and 0 < picture < len(self.data) - IDS - 16 and isinstance(self.sprite_list(self.u32(picture)), list)

    def walk(self, at, size=RECORD):
        """([(record, ticks, sprite list, picture record)], how it ends)"""
        out, seen = [], {}
        while len(out) < MAX_FRAMES:
            if at in seen:
                k = seen[at]
                return out, ("hold",) if k == len(out) - 1 else ("loop", k)
            picture, ticks = self.u32(at) & 0xFFFFFF, self.u16(at + 6)
            sl = self.u32(picture) if not picture & 1 and picture + IDS + 16 <= len(self.data) else 1
            if sl & 1 or sl + 10 > len(self.data):
                return out, ("broken", "record 0x%06X names no sprite list" % at)
            seen[at] = len(out)
            out.append((at, ticks & ~JUMP, sl, picture))
            at = self.u32(at + size) if ticks & JUMP else at + size
            if at & 1 or at + size > len(self.data):
                return out, ("broken", "the frame after 0x%06X is outside the ROM" % out[-1][0])
        return out, ("broken", "no end within %d frames" % MAX_FRAMES)

    def pieces(self, number, sl, page=None):
        """the graphics bank is stored where the sprite memory wants it, 12 bits further up than in the successor"""
        return super().pieces(number, sl, (self.u16(self.table["pages"] + 2 * number) if page is None else page) >> 12)

    def boxes(self, number, picture, ids=None):
        base, out, attack = self.u32(self.table["boxes"] + 4 * number), [], []
        for part in ("hurt", "attack", "throwable"):
            for k in self.pack.get("box_set." + part):
                v = ids[k] if ids else self.u16(picture + IDS + 2 * k)
                role = "throw" if part == "attack" and v & THROW else part
                if not v or part == "throwable" and v & THROW:      # [ROM 0x015466] with that bit the throw test passes over it
                    continue
                a = base + 8 * (v & 0x1FFF)
                box = Box(role, self.s16(a), self.s16(a + 4), self.u16(a + 2), self.u16(a + 6))
                if part != "throwable" and role != "throw" or box.rx and box.ry:
                    out.append(box)
                if role == "attack":
                    attack.append("box 0x%02X" % (v & 0x1FFF))
        return tuple(out), ", ".join(attack) or None

    def attack(self, number, n):
        """as in the successor; two kinds of attack go through any armour [ROM 0x00D394: the kind, 0x030E98, 0x030EA0]"""
        row = super().attack(number, n)
        kind = self.data[self.u32(self.table["attacks"] + 4 * number) + 32 * n + 3] & 63
        return {**row, "armour damage": 255} if kind in (10, 12) else row

    def palettes(self, number):
        at, span = self.u32(self.table["palettes"] + 4 * number), self.span(number)
        return [Palette("Colours %d" % (k + 1), "Colours", {n: self.colours(at + 0x20 * (span * k + n)) for n in range(span)}) for k in range(2)]


def objects(text):
    """{character number: {picture record: (graphics page, the box ids it had most)}} of the things a character made in the recording"""
    seen = {}
    for line in text.splitlines():
        *_, who, _, state, ticks = line.split("|")
        picture, page, ids = state.split(":")
        if int(picture, 16):
            seen.setdefault(int(who), {}).setdefault(int(picture, 16), Counter())[int(page, 16), tuple(int(i, 16) for i in ids.split(","))] += int(ticks)
    return {who: {p: c.most_common(1)[0][0] for p, c in ps.items()} for who, ps in seen.items()}



CONTACTS = NAMES.parent / "sources/contacts.txt"
# this game's states (probes/nbneo/xmcota-contacts.lua: the word +0x06 * 256 + the byte +0xA0) as those of its successor, whose rules xmvsf.py has.
# [MEASURED with buttons, tools/xmcota_contacts.py]: 0x16, falling after a hit, is free to act; 0x28 lies down, 0x1A gets up. 0x0A stands up from a crouch: free, a new attack
# shows on its second tick as after standing, and walking or crouching on its first [MEASURED, 7 crouching normals of 4 fighters]
STATES = {0x00: 0x00, 0x02: 0x02, 0x04: 0x0E, 0x06: 0x06, 0x08: 0x08, 0x0A: 0x00, 0x0C: 0x10, 0x0E: 0x10, 0x16: 0x1E, 0x1A: 0x22, 0x1C: 0x24, 0x28: 0x2E, 0x800: 0x30, 0xC00: 0x36}
BUSY = 0x2A                     # anything else: attacking, or throwing somebody


# How the screen follows and holds two fighters: its successor's rules, but for how an odd pixel is shared when they push each other. [ROM 0x06EBA6] follows,
# [ROM 0x00A30C] holds them 21 pixels inside, [ROM 0x00A00C] bodies, [ROM 0x0154BC] boxes that only touch do not meet. The stages are 768 wide [MEASURED, climb.txt]
SCREEN = {"width": 384, "body": 21, "hold": [80, 303], "centre": 192, "ease": [3, 7], "push": [32, 16], "odd": True, "strict": True, "stage": 768, "step": [0, 0], "floor": 0, "beyond": 64}

# Juggernaut's armour: the sum has to go over 8 [ROM 0x0303F2, 0x030EB8], and loses 1 every 65 ticks [ROM 0x02F046]. On the ground and in the air, and nobody
# freezes longer for it [MEASURED]. Colossus has one without a sum while Super Armor is on [ROM 0x01D624]: not in here
ARMOUR = {10: [9, 0, 1]}


def common(ticks):
    """a list of ticks in the successor's states"""
    return re.sub(r"(?<!\S)[0-9A-F]+", lambda m: "%X" % STATES.get(int(m[0], 16), BUSY), ticks)


class Followed(Contacts):
    """who is free when, where this game differs [MEASURED, tools/xmcota_contacts.py]"""
    @staticmethod
    def state(code):
        return STATES.get(code, BUSY)

    def free(self, key, own, without=None):
        last = stuck(own, False)
        if not last:
            return 1
        if key[1].startswith("Jumping"):                         # on the second tick on the ground, also after a fall. What works sooner is a chain [MEASURED, chains.txt]
            ground = next((i for i, w in enumerate((w for w, n in tokens(own) for _ in range(n)), 1) if i > last and "^" not in w), None)
            if ground:
                return ground + 1
        if key[1] == "Standing" and key[3] == "LP" and any(s is not None and s < l for (l, s), _ in self.presses.get(key, ())):
            return last                                          # one light punch after another; crouching works on the tick before [MEASURED, chains.txt]
        twin = key[:4] + ("block" if key[4] == "hit" else "hit",)
        tests = [(k != key, abs(l - last), s - l) for k in (key, twin) for (l, s), _ in self.presses.get(k, ()) if s is not None and (k, l) != without and 0 <= s - l <= 3]      # sooner: a punch that chains from this one, which is not free yet
        if tests:                                                # how long after its last tick a move is free is the move's own
            return last + min(tests)[2]
        then = [w for w, n in tokens(own) for _ in range(n)][last:last + 1]
        hops, lands = (then and then[0].startswith(c) for c in (common("C"), common("4")))
        return last + (1 if hops or key[4] == "throw" and not lands else 2)

    @staticmethod
    def other_free(other):
        return Contacts.other_free(other) - (2 if other.split()[-1].startswith(common("1A")) else 0)      # the end of getting up can be cut short


def contacts(text):
    out = []
    for line in text.splitlines():
        f = line.split("|")
        out.append("|".join(f[:-2] + [common(f[-2]), common(f[-1])]) if f[0] == "contact" else line)
    return Followed("\n".join(out))


def _placed(first, path):
    """a thing without the ticks it waits at its owner's feet, where it is made: it cannot hit then, and is far from there from one tick to the next"""
    away = lambda k: max(abs(path[k][0] - path[0][0]), abs(path[k][1] - path[0][1]))
    n = next((k for k in range(1, len(path)) if away(k) > 8), len(path))
    if n < len(path) and away(n) > 32 and all(q[3] for q in path[:n]):
        return first + n, path[n:]
    return first, path


def gains(follows, key, seen=lambda d: True):
    """how much sooner the attacker is free than the other one: [ticks] for every way this contact was seen to go. key without the last part"""
    return {how: [follows.other_free(other) - follows.free((*key, how), own) for _, ds, own, other in follows.contacts[(*key, how)] if any(map(seen, ds))]
            for how in ("hit", "block", "throw") if any(seen(d) for _, ds, _, _ in follows.contacts.get((*key, how), ()) for d in ds)}


SOONER = {"hit": "free before the other one, when it hits", "block": "the same, when it is blocked", "throw": "free before the other one, when it throws"}


@functools.cache
def _leads():
    return leads.load(TRAVEL.with_name("leads.txt"))


def _meets(rom, number, things):
    """what a thing does that touches one of the other side's"""
    out = {}
    for k, (_, path) in enumerate(things):
        if any({"attack", "hurt"} <= {b.role for b in rom.boxes(number, q[2])[0]} for q in path if q[2]):
            out[k] = {"as": "once"}
    return out


def edge(rom, number, picture):
    """from the middle of somebody to the edge of their hurt boxes that is nearest to the one they look at"""
    return max(b.rx - b.cx for b in rom.boxes(number, picture)[0] if b.role == "hurt")


def _performed(rom, number, runs, several, everybodys, varying, frames_of, move, follows, seen=lambda d: True):
    """seen(distance): do the contacts recorded there belong to this one? The other one of a pair begins with the same button"""
    out = []
    for stance, button, free, (touched, stops), hits, path, things in sorted(runs, key=lambda r: (r[0] != "ground", "LMH".find(r[1][0]), r[1])):
        facts = [("free again", "after %d ticks" % free if free else "not in the 400 ticks recorded")]
        if hits:
            rows = [rom.attack(number, n) for n in dict.fromkeys(h[2] for h in sorted(hits))]
            facts.append(("first able to hit", "tick %d" % min(h[0] for h in hits)))
            facts.append(("damage", ", then ".join(str(r["damage"]) for r in rows) + " of 144, before the game's own adjustments"))
            guard = dict.fromkeys(r["block"] for r in rows)
            if any(guard):
                facts.append(("has to be blocked", " and ".join(g or "either way" for g in guard)))
        facts += [(SOONER[how], "%s ticks" % _spread(l)) for how, l in gains(follows, (number, move, stance, button), seen).items()]
        safe = [i + 1 for i, p in enumerate(path) if p[3]]
        if safe:
            facts.append(("cannot be hit", "ticks " + _spans(safe)))
        if (stance, button) in varying:
            facts.append(("not always the same", "the distance, or chance, changes it: this is one time"))
        mine = [(first, [(x, y, frames_of.get(q), s, t) for x, y, q, s, t in p]) for first, p in (_placed(*thing) for thing in things)
                if not {q[2] for q in p} <= everybodys and (first <= len(path) + 1 or any(not q[3] for q in p))]      # later and harmless: a sword that burns from now on
        after = {}                                       # what a contact does to somebody is read a tick after it (probes/nbneo/xmcota-contacts.lua reads as the hit pass starts)
        for how in ("hit", "block"):
            key = (number, move, stance, button, how)
            for at, ds, own, other in follows.contacts.get(key, ()):
                ds = [d for d in ds if seen(d)]
                if not ds:
                    continue
                after.setdefault(how, []).append([at - 1, ds, _own(own, follows.free(key, own)), _other(other, follows.other_free(other))])
        out.append(Performance(version(stance, button, several), path, things=mine, facts=facts, where=stance, lead=leads.before(_leads(), (number, move, stance, button), path), touched=touched, stops=stops, unseen=not hits and move in NO_BOX, varies=(stance, button) in varying or move in LOOSE,
                               phases=_solo(path, hits, free, 2), after=after, wears=[[a, b, row["armour damage"], row["freeze"], int(thing), row["push"]] for a, b, n, thing in sorted(hits) for row in [rom.attack(number, n)]], meets=_meets(rom, number, mine)))
    labels = [p.label for p in out]
    for k, p in enumerate(out):                          # two motions for one move, as a teleport forward and back
        if labels.count(p.label) > 1:
            p.label += " (%d)" % (1 + labels[:k].count(labels[k]))
    return out


def _moves(c, rows, normals, rom, number, runs, everybodys, varying, frames_of, follows, near, body, pressed):
    """give a character its special moves, and name the animations that only one or two of them play"""
    users = {}
    for m in rows:
        text = m["input"]
        for a, b in BEFORE.items():
            text = text.replace(a, b)
        facts = [("input", text)]
        if m["where"] != "ground":
            facts.append(("where", "only in the air" if m["where"] == "air" else "on the ground and in the air"))
        if "hurt" in m["input"]:
            facts.append(("only comes out", "with less than full health"))
        if "meter" in m:
            low, high = m["meter"]
            facts.append(("uses", "%s of the %d points of a full meter" % (low if low == high else "%d to %d" % (low, high), METER)))
        if "published" in m:
            facts.append(("a published move list says", m["published"]))
        c.moves.append(Move(m["name"], [("g" + i, when) for i, when in m["anims"] + m["objects"]], facts, group=KINDS[m["kind"]],
                            performed=_performed(rom, number, runs.get((number, m["name"]), []), m["where"] == "both", everybodys, varying.get((number, m["name"]), ()), frames_of, m["name"], follows)))
        for kind in ("anims", "objects"):
            labels = [m["name"] + (" (%s)" % when if when else "") + (": projectile or effect" if kind == "objects" else "") for _, when in m[kind]]
            for k, (i, _) in enumerate(m[kind]):
                part = ", part %d" % (labels[:k].count(labels[k]) + 1) if labels.count(labels[k]) > 1 else ""
                users.setdefault("g" + i, []).append(labels[k] + part)
    by_record = {f.addr: a.id for a in reversed(c.anims) if a.id[1:] in normals for f in a.frames}
    for stance, label in NORMALS.items():
        for run in runs.get((number, stance), []):
            shown = _performed(rom, number, [run], False, everybodys, varying.get((number, stance), ()), frames_of, stance, follows)
            shown[0].label = label
            limit, close = near.get((number, stance, run[1]), (0, None))
            if close:                                                         # contacts.txt is against somebody who stood still, whose edge is `body` pixels from their middle
                parts = [((limit + 1, 9999), "at a distance", run, lambda d: d > limit + body), ((0, limit), "up close", close, lambda d: d <= limit + body)]
                shown = [p for _, _, r, seen in parts for p in _performed(rom, number, [r], False, everybodys, (), frames_of, stance, follows, seen)]
                for p, (p.apart, p.label, _, _) in zip(shown, parts):
                    p.edge = True
            played = [run, close]
            for move in JUMPS if stance == "Jumping" else ():
                late = [r for r in runs.get((number, move), ()) if r[1] == run[1] and r[4]] if move != stance else [run]                 # without a hit: pressed too late, no version
                if move != stance:
                    shown += _performed(rom, number, late, False, everybodys, (), frames_of, move, follows)
                    played += late
                for p in shown[-len(late):] if late else ():
                    p.label, timing = JUMPS[move], pressed.get((number, JUMPS[move].removeprefix("jump ").removesuffix(", late").replace("straight up", "up"), run[1]))
                    if timing and timing[1]:
                        p.facts.insert(2, pressing(timing))
            c.moves.append(Move("%s %s" % (stance, run[1]), [(i, "") for i in dict.fromkeys(by_record[p[2]] for r in played if r for p in r[5] if p[2] in by_record)], [], shown, "Normals"))
    for a in c.anims:
        if a.id in users and len(users[a.id]) <= 2:
            a.names.append(Name(" / ".join(users[a.id]), "MEASURED", "the input was made in the emulator, and the game played this; the move's name is from a published move list"))


def load(pack) -> Game:
    rom, chars, most, titles = Rom(pack), [], 0, dict(pack.get("viewer.groups"))
    named, special = (json.loads(p.read_text())["characters"] for p in (NAMES, MOVES))
    stance_of, runs, varying, made = stances(STANCES.read_text()), _risen(rom, travels(TRAVEL.read_text() + JUMPING.read_text()), 4, 0), varies(VARIES.read_text()), objects(OBJECTS.read_text())
    follows = contacts(CONTACTS.read_text())
    close, body = nearby(NEAR.read_text()), edge(rom, 1, rom.walk(rom.groups(1)[0][0])[0][0][3])                # 1: the one of contacts.txt
    pressed = presses(PRESSES.read_text(), lambda who, record: rom.boxes(who, rom.u32(record) & 0xFFFFFF)[0])
    users = {}
    for (who, _), rs in runs.items():
        for q in {q[2] for r in rs for _, p in r[6] for q in p}:
            users.setdefault(q, set()).add(who)
    for number, name in enumerate(pack.get("viewer.characters")):
        c = Character(name, [], rom.palettes(number))
        for g, starts in enumerate(rom.groups(number)):
            most = max(most, g + 1)
            for i, at in enumerate(starts):
                walked, end = rom.walk(at)
                pages = {made[number][w[3]][0] for w in walked if w[3] in made.get(number, {})}                    # some things are in another bank than their owner
                page = pages.pop() if len(pages) == 1 else None
                frames = []
                for a, ticks, sl, picture in walked:
                    pieces, note = rom.pieces(number, sl, page)
                    boxes, attack = rom.boxes(number, picture)
                    if a in stance_of.get(number, {}):
                        boxes = (rom.push_box(number, stance_of[number][a]), *boxes)
                    frames.append(Frame(a, ticks, pieces, boxes, attack, note=note))
                if frames and end == ("hold",):
                    frames[-1].hold = True
                names = [Name(n, "MEASURED", "the button was pressed in the emulator, and the game played this") for n in named[name].get("%d-%d" % (g, i), [])]
                c.anims.append(Anim("g%d" % g, i, at, frames, end, names))
        frames_of = {rom.u32(f.addr) & 0xFFFFFF: f.addr for a in reversed(c.anims) for f in reversed(a.frames)}      # a thing's picture -> a frame that shows it
        everybodys = {q for q, who in users.items() if len(who) > 1 and q not in frames_of}                       # dust, flashes
        for q in sorted(q for q, who in users.items() if who == {number} and q not in frames_of):                # in none of the character's tables: found because the game showed it
            page, ids = made[number][q]
            pieces, note = rom.pieces(number, rom.u32(q), page)
            frames_of[q] = q
            c.anims.append(Anim(SPARKS, sum(a.group == SPARKS for a in c.anims), q, [Frame(q, 1, pieces, *rom.boxes(number, q, ids), note=note, hold=True)], ("hold",), []))
        _moves(c, special.get(name, []), named[name], rom, number, runs, everybodys, varying, frames_of, follows, close, body, pressed)
        _throws(c, number, (NAMES.parent / "sources/throws.txt").read_text(), pack.get("viewer.characters"),
                lambda where, buttons: [(SOONER["throw"], "%s ticks" % _spread([n for b in buttons for n in gains(follows, (number, "Throw", where, b)).get("throw", [])]))]
                if any("throw" in gains(follows, (number, "Throw", where, b)) for b in buttons) else [])
        c.armour = ARMOUR.get(number)
        c.lasts = {PHASES.index(next(p for p in PHASES if p[0] == "getting up")): GETS_UP.get(number, 31) - 2}
        c.start = next((a.id for a in c.anims if a.frames and a.frames[0].pieces and a.frames[0].boxes), None)
        chars.append(c)
    ids = [slug(c.name) for c in chars]
    guards = {"rules": xmcota_guard.RULES, "first": ids[0], "art": xmcota_guard.ART, "docs": xmcota_guard.docs(ids, [[m.name for m in c.moves] for c in chars], follows)}
    chars.append(xmcota_guard.art(rom, chars))
    pixels = gfx.build_pixel_nibbles(pack.id, roms.rom_zip(pack), pack.get("rom.set"))
    return Game(pack.id, pack.get("game.title"), pack.get("viewer.tick_hz"), [("g%d" % g, titles.get(str(g), "Group %d" % g)) for g in range(most)] + [(SPARKS, "Sparks and trails")], chars,
                {**{SHARED + n: rom.colours(a) for n, a in rom.shared.items()}, UNKNOWN: GREYS},
                pack.get("viewer.notes"), pixels, xmvsf_stages.load(rom, lambda t: gfx.tile_pixels(pixels, t), len(pixels) // 256), floor=pack.get("viewer.floor"),
                climb=xmvsf_stages.climb(468), screen=SCREEN, phases=PHASES, phases_from="against a Psylocke who stood still or guarded", move_groups=[(k, 0) for k in KINDS.values()] + [("Normals", 6), ("Throws", 0)], guards=guards, speeds=speeds.of(pack))

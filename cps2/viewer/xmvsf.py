"""Adapter: X-Men vs. Street Fighter -> the neutral viewer shape (cps2/viewer/__init__.py).

Every address comes from games/xmvsf/game.toml. A character's table is a row of words, one per group, each the distance
to a row of words, one per animation, each the distance from there to its first frame [ROM 0x01039A]. A row ends with a 0.
A FRAME is 16 bytes [ROM 0x001AE6]: flags (word), ticks (word), sprite list (long), 4 bytes and a word not decoded, box
set (word). Bit 15 of the ticks: the long after this frame is the next one, instead of the 16 bytes that follow.

A SPRITE LIST starts with its type (word) [ROM 0x01DDE2..0x01E4FF]:
    0   +2 pieces, +4 size/flips/palette for all of them, +6 long: where the positions are, +0xA one tile word each
    4   draws nothing
    any other: +2 tiles in total, +4 last piece, +6 long: positions, +0xA tile word and size/flips/palette for each
Positions start with a word that names their form, then the first piece's x and y as words. Every later piece is a STEP
from the one before it: two words if the form is 0, else two signed bytes. (vsav stores positions, not steps.)

tests/test_xmvsf.py says how this was checked and what a pass is.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

from cps2 import gfx, image, roms
from cps2.viewer import speeds
from cps2.viewer import PHASE, PHASES, Anim, Box, Character, Frame, Game, Move, Name, Palette, Performance, Piece, phase_runs as _runs, leads, slug, xmvsf_guard, xmvsf_stages

NAMES = Path(__file__).resolve().parent.parent.parent / "games/xmvsf/normal-anims.json"
MOVES = NAMES.with_name("special-anims.json")
TRAVEL, STANCES, OBJECTS, NEAR, VARIES, CONTACTS, VICTIMS, JUMPING, MOVING, AIR_GUARD, PRESSES = (NAMES.parent / "sources" / n for n in ("travel.txt", "stances.txt", "objects.txt", "near.txt", "varies.txt", "contacts.txt", "victims.txt", "jump-travel.txt", "air-moves.txt", "air-guard.txt", "jump-timing.txt"))
JUMPS = {"Jumping" + way + late: "jump " + (way.strip() or "straight up") + late for way in ("", " forward", " back") for late in ("", ", late")}      # the versions of a jumping attack
SECOND, AGAIN = 24, 60                                 # the input a second jump or a dash in the air was begun with; pixels it has to go further to be one: steering and the landing of a dash move 10 at most
MOVEMENTS = {"Dash": {"ground-dash-forward": "forward", "ground-dash-back": "back"}, "Jump": {"up": "straight up", "forward": "forward", "back": "back"},
             "Super jump": {"super": "straight up", "super-forward": "forward", "super-back": "back"}, "Second jump": {"twice": "straight up", "twice-forward": "forward"},
             "Third jump": {"thrice": "straight up"}, "Dash in the air": {"dash-forward": "forward", "dash-back": "back"}}
AIRS = [", late", ", jump forward", ", jump forward, late", ", jump back", ", jump back, late"]          # of a special move in the air, besides the one straight up
SPARKS, SHORT = "sparks", 8                       # the frames of 8 bytes
# [ROM 0x0702BE] once a tick: with somebody left of 80, or right of 303, the screen goes an eighth of the way (rounded away from where it is for
# "right"); to the middle of the two when both are true. [ROM 0x01080A] it holds them 21 pixels inside. [ROM 0x01059A] bodies. [ROM 0x07CD0E] boxes that only
# touch do not meet. The stage is 768 wide [MEASURED on 3 of the 11, in their own limits: -64 to 320]. How it follows upwards is left out: nothing in a comparison needs it.
SCREEN = {"width": 384, "body": 21, "hold": [80, 303], "centre": 192, "ease": [3, 7], "push": [32, 16], "strict": True, "stage": 768, "step": [0, 0], "floor": 0, "beyond": 64,
          # who takes a hit with the armour on slides for 5 ticks once the freeze is over [ROM 0x016296]: "by" the attack's push plus lighter[weight - the
          # other's weight + 7] it begins at 5 + that many pixels a tick and loses "slow" before each one, 19 at most. The speed of the attacker is added [ROM 0x0160A6]
          # who blocks in the air is pushed away as fast as that at first, without getting slower: twice a tick for 12 ticks after the freeze [ROM 0x00D15A,
          # 0x00D176], then once; a rise goes on at 1/16 [ROM 0x015A1C]. The phases: standing still, stuck, falling, landing, free. "early": the guard is not up yet that many ticks after leaving the ground
          "air": {"ticks": 12, "early": 2, "phases": [PHASE[n] for n in ("freeze", "block stun", "in the air", "landing", "free")]},
          "slide": {"ticks": 5, "least": 5, "slow": 304 / 256, "most": 19, "lighter": [3, 3, 2, 2, 1, 1, 0, 0, 0, -1, -1, -2, -2, -3, -3, -3]}}
LEVEL = {"L": "light", "M": "medium", "H": "heavy"}
GUARD = {2: "standing", 4: "crouching"}          # [ROM 0x0158AC] the low 4 bits of an attack record's byte 4: how it has to be blocked; 0 = either way

THROWS = NAMES.parent / "sources/throws.txt"
THROW = 0x8000          # this box is a throw's reach. It is there on standing frames too, so it says nothing about the frame
RECORD, JUMP, MAX_FRAMES = 0x10, 0x8000, 600
SHARED_ATTRIBUTE, NOTHING, MAX_PIECES = 0, 4, 256
SHARED, UNKNOWN = 32, 64            # the page's numbers for the lines everybody shares, and for those nobody knows
GREYS = "".join("%X" % v * 3 for v in [0] + list(range(15, 0, -1)))


class Rom:
    TABLES = ("animations", "pages", "boxes", "box_sets", "palettes", "push", "attacks")

    def __init__(self, pack):
        self.pack, self.data, self.sets = pack, image.load(pack, "data"), {}
        self.table = {k: pack.get("character_tables." + k) for k in self.TABLES}
        self.shared = {int(n): a for n, a in pack.get("viewer.shared_lines").items()}

    def span(self, number):
        """how many palette lines a colour set of this character has"""
        return self.pack.get("viewer.long_sets").get(str(number), self.pack.get("viewer.palette_lines"))

    def colours(self, a):
        """a line's 16 colours by pixel value. It is stored as the palette memory holds it: last word first, that one see-through"""
        return "".join("%03X" % (self.u16(a + 2 * (15 - v)) & 0xFFF) for v in range(16))

    def u8(self, a): return self.data[a]
    def u16(self, a): return int.from_bytes(self.data[a:a + 2], "big")
    def s16(self, a): return int.from_bytes(self.data[a:a + 2], "big", signed=True)
    def u32(self, a): return int.from_bytes(self.data[a:a + 4], "big")

    def row(self, at, stop=None):
        """the distances in a row of words: up to the first thing they lead to, a 0, or `stop`"""
        out, end = [], stop if stop is not None else len(self.data)
        while at + 2 * len(out) < end:
            v = self.u16(at + 2 * len(out))
            if v == 0:
                break
            out.append(v)
            end = min(end, at + v)
        return out

    def groups(self, number):
        """[[address of every animation] of every group]"""
        top = self.u32(self.table["animations"] + 4 * number)
        starts = [top + v for v in self.row(top)]
        return [[g + v for v in self.row(g, min([o for o in starts if o > g], default=None))] for g in starts]

    def walk(self, at, size=RECORD):
        """([(record, ticks, sprite list, box set)], how it ends). Sparks and trails have frames of 8 bytes, without a box set [ROM 0x001BC6]"""
        out, seen = [], {}
        while len(out) < MAX_FRAMES:
            if at in seen:
                k = seen[at]
                return out, ("hold",) if k == len(out) - 1 else ("loop", k)
            sl, ticks = self.u32(at + 4), self.u16(at + 2)
            if sl & 1 or sl + 10 > len(self.data):
                return out, ("broken", "record 0x%06X names no sprite list" % at)
            seen[at] = len(out)
            out.append((at, ticks & ~JUMP, sl, self.u16(at + 14) if size == RECORD else None))
            at = self.u32(at + size) if ticks & JUMP else at + size
            if at & 1 or at + RECORD > len(self.data):
                return out, ("broken", "the frame after 0x%06X is outside the ROM" % out[-1][0])
        return out, ("broken", "no end within %d frames" % MAX_FRAMES)

    def boxes(self, number, box_set):
        """(boxes, what the page prints while an attack box is out)"""
        ids = self.u32(self.table["box_sets"] + 4 * number) + 16 * box_set
        base = self.u32(self.table["boxes"] + 4 * number)
        out, attack = [], []
        for part in ("hurt", "attack", "throwable"):
            for k in self.pack.get("box_set." + part):
                v = self.u16(ids + 2 * k)
                role = "throw" if part == "attack" and v & THROW else part
                if not v or part == "throwable" and v & THROW:      # [ROM 0x07CC7E] with that bit the throw test passes over it
                    continue
                a = base + 8 * (v & 0x1FFF)
                box = Box(role, self.s16(a), self.s16(a + 4), self.u16(a + 2), self.u16(a + 6))
                if part != "throwable" and role != "throw" or box.rx and box.ry:
                    out.append(box)
                if role == "attack":
                    attack.append("box 0x%02X" % (v & 0x1FFF))
        return tuple(out), ", ".join(attack) or None

    def frame_sets(self, number):
        """{frame record: number of its box set} of every frame in the character's tables"""
        if number not in self.__dict__.setdefault("_sets", {}):
            self._sets[number] = {r[0]: r[3] for starts in self.groups(number) for at in starts for r in self.walk(at)[0]}
        return self._sets[number]

    def boxes_of(self, number, record):
        """the boxes of a frame in the character's tables, () for any other"""
        if number not in self.sets:
            self.sets[number] = {r[0]: self.boxes(number, r[3])[0] for starts in self.groups(number) for at in starts for r in self.walk(at)[0]}
        return self.sets[number].get(record, ())

    def push_box(self, number, stance):
        """the body in a stance (+0xA4), which the game keeps apart from the frames [ROM 0x010508]"""
        a = self.u32(self.table["push"] + 2 * stance) + 8 * number
        return Box("push", self.s16(a), self.s16(a + 4), self.u16(a + 2), self.u16(a + 6))

    def attack(self, number, n):
        """an attack record, the parts whose meaning is known [ROM 0x014BD6 on]: damage before the game's adjustments, how to block it, ticks both freeze,
        and what it adds to the meter of an armour [ROM 0x02DB08]"""
        a = self.u32(self.table["attacks"] + 4 * number) + 32 * n
        return {"damage": self.data[a], "block": GUARD.get(self.data[a + 4] & 15), "freeze": self.data[a + 7], "armour damage": self.data[a + 17], "push": self.data[a + 11]}

    def pieces(self, number, sl, page=None):
        """(pieces, note). page: the byte at +0x47, when it is not the character's own"""
        got = self.sprite_list(sl)
        if isinstance(got, str):
            return (), "sprite list 0x%06X: %s" % (sl, got)
        page, first, span = ((self.u16(self.table["pages"] + 2 * number) if page is None else page) << 12 & 0x6000) << 3, self.pack.get("viewer.first_line"), self.span(number)
        line = lambda n: n - first if 0 <= n - first < span else SHARED + n if n in self.shared else UNKNOWN
        return tuple(Piece(page + tile, (attr >> 8 & 15) + 1, (attr >> 12) + 1, x, y, attr >> 5 & 3, line(attr & 31)) for tile, attr, x, y in got), None

    KIND, TOTAL = 0, 2                                    # where a sprite list has its type and its tiles in total

    def sprite_list(self, sl):
        """[(tile word, attribute word, x, y)], or a string saying why not"""
        kind, total = self.u16(sl + self.KIND), self.u16(sl + self.TOTAL)
        if kind == NOTHING and self.KIND == 0:
            return []
        n = total if kind == SHARED_ATTRIBUTE else self.u16(sl + 4) + 1
        at, wide = self.u32(sl + 6), 2
        if not 0 < n <= MAX_PIECES or at & 1 or at + 6 + 4 * n > len(self.data):
            return "not a sprite list"
        narrow = self.u16(at) != 0
        x, y, at = self.s16(at + 2), self.s16(at + 4), at + 6
        out = []
        for i in range(n):
            if i:
                step = [self.data[at + k] - (self.data[at + k] & 128) * 2 for k in (0, 1)] if narrow else [self.s16(at), self.s16(at + 2)]
                x, y, at = x + step[0], y + step[1], at + (2 if narrow else 4)
            out.append((self.u16(sl + 10 + 2 * i), self.u16(sl + 4), x, y) if kind == SHARED_ATTRIBUTE else (self.u16(sl + 10 + 4 * i), self.u16(sl + 12 + 4 * i), x, y))
        if kind != SHARED_ATTRIBUTE and sum(((a >> 8 & 15) + 1) * ((a >> 12) + 1) for _, a, _, _ in out) != total:
            return "its pieces do not add up to its own total"
        return out

    def palettes(self, number):
        at, span = self.u32(self.table["palettes"] + 4 * self.pack.get("viewer.alternate").get(str(number), number)), self.span(number)
        return [Palette("Colours %d" % (k + 1), "Colours", {n: self.colours(at + 0x20 * (span * k + n)) for n in range(span)}) for k in range(1 if span > 3 else 2)]


def stances(text):
    """{character number: {frame record: stance}}, for the records seen in one stance only"""
    seen = {}
    for line in text.splitlines():
        _, who, stance, records = line.split("|")
        for r in records.split():
            seen.setdefault(int(who), {}).setdefault(int(r[:6], 16), set()).add(int(stance))
    return {who: {r: next(iter(s)) for r, s in rs.items() if len(s) == 1} for who, rs in seen.items()}


@functools.cache
def _leads():
    return leads.load(TRAVEL.with_name("leads.txt"))


def travels(text):
    """{(character number, move): [(stance, button, ticks until free or None, (whether the opponent was caught, [[first tick, ticks] in which they stood still]), [(first, last tick, attack, projectile's)], path, [(first tick, path)])]}"""
    def path(s):
        out = []
        for x, y, record, safe, turned, n in re.findall(r"(-?\d+):(-?\d+):(\w{6})(s?)(~?)\*(\d+)", s):
            out += [(-int(x), int(y), int(record, 16), int(bool(safe)), bool(turned))] * int(n)
        return out
    out = {}
    for line in text.splitlines():
        f = line.split("| ", 1)[1].split("|")
        hits = [(int(a), int(b), int(n), bool(p)) for a, b, n, p in re.findall(r"(\d+)-(\d+):(\d+)(p?)", f[8])]
        things = [(int(t.split(";")[0]), path(t)) for t in f[10].split(",") if t]
        out.setdefault((int(f[1]), f[2]), []).append((f[3], f[5], None if f[6] == "F=-" else int(f[6][2:]), (",touched" in f[7], [[int(a), int(b) - int(a) + 1] for a, b in re.findall(r"halt=(\d+)-(\d+)", f[7])]), hits, path(f[9]), things))
    return out


def _risen(rom, runs, group, index):
    """misses without the standing up from a crouch at their end, in which they are free. group, index: that animation. [MEASURED, both games: a button works on its first or second tick]"""
    out = {}
    for (number, move), rs in runs.items():
        rise = {f[0] for f in rom.walk(rom.groups(number)[group][index])[0]}
        for stance, button, free, *rest in rs:
            path = rest[2]
            while free and free <= len(path) and path[free - 1][2] in rise:
                free -= 1
            out.setdefault((number, move), []).append((stance, button, free, *rest))
    return out


# What a character does on a tick, as probes/nbneo/xmvsf-contacts.lua writes it: the byte +0xA0, with f (frozen by the contact), a (an attack box is
# out), ^ (off the ground), g (guarding for good). [MEASURED with a button on every tick]
LOOSE = {0x00, 0x02, 0x06, 0x08, 0x0E, 0x10, 0x1C, 0x1E}           # standing, walking, falling, landing, turning, jumping, falling after a hit: on the way to being free
HELD = {0x36: "hit stun", 0x2E: "down", 0x22: "getting up", 0x30: "held", 0x32: "held", 0x34: "held"}


def tokens(s):
    """'36f*4 36' -> [('36f', 4), ('36', 1)]"""
    return [(w.split("*")[0], int(w.split("*")[1]) if "*" in w else 1) for w in s.split()]


def _code(word):
    return int(re.match("[0-9A-F]+", word)[0], 16)


def _last(s, test):
    at = last = 0
    for word, n in tokens(s):
        at += n
        last = at if test(word) else last
    return last


def stuck(s, other):
    """the last tick, counted from 1, on which this side cannot act by itself. other: the one who was touched"""
    if other:
        return _last(s, lambda w: _code(w) in HELD or "g" in w)
    return _last(s, lambda w: _code(w) not in LOOSE)


def landed(s):
    """the last tick before the attacker stands"""
    return _last(s, lambda w: _code(w) != 0)


class Contacts:
    """contacts.txt. contacts: {(character number, move, stance, button, "hit" or "block"): [(tick of the move, [distances], the attacker's ticks, the
    other one's)]}; presses: {the same: [((the attacker's last stuck tick, the first one a new move showed on), the same of the other one)]}"""
    airborne = {}                                            # air_guards()

    def __init__(self, text):
        self.contacts, self.presses = {}, {}
        num = lambda t: None if t == "-" else int(t)
        for line in text.splitlines():
            what, who, *key, rest = line.split("|", 6)
            key = (int(who), *key)
            if what == "contact":
                at, ds, own, other = rest.split("|")
                self.contacts.setdefault(key, []).append((int(at), [int(d) for d in ds.split(",")], own, other))
            else:
                self.presses[key] = [tuple(tuple(num(v) for v in side.split(":")) for side in pair.split("/")) for pair in rest.split()]

    def _stands(self, key, last):
        return next((landed(own) for _, _, own, _ in self.contacts.get(key, ()) if stuck(own, False) == last), None)

    def free(self, key, own, without=None):
        """the first tick from the contact on, counted from 1, on which a new move of the attacker can show"""
        last, stands = stuck(own, False), landed(own)
        if not last and not stands:
            return 1
        twin = key[:4] + ("block" if key[4] == "hit" else "hit",)
        tests = [(k, l, s) for k in (key, twin) for (l, s), _ in self.presses.get(k, ()) if s is not None and (k, l) != without]
        for k, l, s in sorted(tests, key=lambda t: (t[0] != key, abs(t[1] - last))):
            if s - l <= 3:                                   # so many ticks after the last one
                return last + s - l
            z = self._stands(k, l)                           # not before it stands again
            if z:
                return stands + s - z
        return last + 2 if stands <= last + 1 else stands + 2

    @staticmethod
    def other_free(other):
        """the same for the one who was touched: the next tick, or the one after when that is still in the air"""
        last = stuck(other, True)
        words = [w for w, n in tokens(other) for _ in range(n)]
        return last + (2 if last and "^" in words[last - 1] else 1)


def _own(own, free):
    """the attacker's phases from the contact on, until free"""
    words = [w for w, n in tokens(own) for _ in range(n)][:free - 1]
    words += ["28"] * (free - 1 - len(words))
    out = []
    for k, w in enumerate(words):
        out.append("freeze" if "f" in w and _code(w) else "active" if "a" in w else "startup" if any("a" in v for v in words[k:]) else "recovery")
    return _runs(out)


def _other(other, free):
    words = [w for w, n in tokens(other) for _ in range(n)][:free - 1]
    words += words[-1:] * (free - 1 - len(words))
    out = []
    for w in words:
        c = _code(w)
        what = "block stun" if "g" in w else "in the air" if c == 0x36 and "^" in w else HELD.get(c, "free")
        out.append("freeze" if "f" in w and what != "free" else what)
    return _runs(out)


def gets_up(text):
    """{character number: ticks it takes to get up} of those who take another time than Ryu. The probe has them as player one, who needs one tick less"""
    ticks = {int(w): sum(n for t, n in tokens(s) if _code(t) == 0x22) for _, w, what, s in (x.split("|") for x in text.splitlines()) if what == "cHK"}
    return {who: n + 1 for who, n in ticks.items() if n != ticks[9]}


def jumps(text):
    """{(character number, direction on the numeric pad): [(pixels across, height) of every tick]} of the plain jumps"""
    return {(int(w), way): [tuple(int(n) for n in q.split(",")) for q in path.split()] for _, w, way, path in (x.split("|") for x in text.splitlines())}


def top_and_landing(path):
    """the tick a plain jump is highest on and the one it lands on, counted from 1"""
    high = [y for _, y in path]
    top = high.index(max(high))
    return top + 1, next(i for i in range(top, len(high)) if high[i] <= 0) + 1


def movements(text):
    """{(character number, what): (the tick it leaves the plain jump on, or None when it is one itself, [(across, height, record) of every tick])} of games/xmvsf/sources/air-moves.txt
    (probes/nbneo/xmvsf-air.lua). A second jump or a dash that a character does not have is not in it: what was recorded then is the plain jump."""
    seen = {}
    for line in text.splitlines():
        _, who, what, at, path = line.split("|")
        ticks = []
        for q in path.split():
            q, _, n = q.partition("*")
            place, record = q.split(":")
            ticks += [(*(int(v) for v in place.split(",")), int(record, 16))] * int(n or 1)
        seen[int(who), what, int(at)] = ticks
    out = {}
    for (who, what, at), ticks in seen.items():
        if not at:
            out[who, what] = (None, ticks)
        elif at == SECOND:
            plain = seen[who, "forward" if what.endswith("-forward") and what.startswith("twice") else "up", 0]
            than = seen[who, "twice", at] if what == "thrice" else plain
            up, across = max(y for _, y, _ in ticks) - max(y for _, y, _ in than), max(abs(x) for x, _, _ in ticks) - max(abs(x) for x, _, _ in than)
            if (across if what in ("dash-forward", "dash-back") else up) >= AGAIN:
                out[who, what] = (next(k + 1 for k, (a, b) in enumerate(zip(ticks, plain)) if a[:2] != b[:2]), ticks)
    return out


def near(text):
    """{(character number, stance, button): (up to how many pixels apart, what comes out then, as travels() has it)}"""
    out = {}
    for line in text.splitlines():
        limit, rest = line.split("|", 1)
        for (who, stance), (run,) in travels(rest).items():
            out[who, stance, run[1]] = (int(limit), run)
    return out


def varies(text):
    """{(character number, move): {(stance, button)}} of the moves that did not go the same way each time"""
    out = {}
    for who, move, stance, button in (line.split("|") for line in text.splitlines()):
        out.setdefault((int(who), move), set()).add((stance, button))
    return out


def objects(text):
    """{character number: {frame record: (sprite list, graphics page, [box ids])}} of the things a character made in the recording"""
    out = {}
    for line in text.splitlines():
        _, _, who, record, state, _ = line.split("|")
        sl, page, _, _, ids = state.split(":")
        out.setdefault(int(who), {})[int(record, 16)] = (int(sl, 16), int(page, 16), [int(i, 16) for i in ids.split(",")])
    return out


# Hits do not stun these until the armour damage of the hits, none more than 50 ticks after the one before, adds up to 60: Juggernaut at any time on the
# ground [ROM 0x02DAD6], Zangief in two moves [ROM 0x03B014: +0xA0 is 0x2A and +0xD6 is 8 or 10; which moves those are is MEASURED]. Such a
# hit freezes them for 6 ticks more than the attacker [ROM 0x02D9C4, 0x03AF9A]
ARMOUR = [60, 6]
WEIGHTS = 0x08AFEC          # a word per character, copied to +0xAB [ROM 0x01005E]
ARMOURED = {6: (), 13: ("Siberian Bear Crusher", "Final Atomic Buster")}


def _spans(ticks):
    """[3, 4, 5, 9] -> "3 to 5, 9"""
    out = []
    for t in ticks:
        if out and out[-1][1] == t - 1:
            out[-1][1] = t
        else:
            out.append([t, t])
    return ", ".join("%d to %d" % (a, b) if a != b else str(a) for a, b in out)


def version(stance, button, several):
    """what a performance is called; several: the move exists on the ground and in the air"""
    strength = LEVEL.get(button[0]) if len(button) == 2 and button[0] != button[1] else None
    return ", ".join(x for x in (strength, ("in the air" if stance == "air" else "from the ground") if several else None) if x) or button


def presses(text, boxes_of):
    """{(character number, jump, button): (first press, last one whose attack box is out before the landing, or None, tick of the landing when nothing is pressed)}
    of games/xmvsf/sources/jump-timing.txt (probes/nbneo/xmvsf-jump-timing.lua). The first is None when what came out was no jumping attack: Ryu's and Akuma's
    MK with forward held hops off the ground by itself."""
    out = {}
    for line in text.splitlines():
        _, who, jump, button, *w = line.split("|")
        land, early, late, last = (x.split("=")[1] for x in w[:4])
        seen = [int(late) - k for k, x in enumerate(last.split()) if any(b.role == "attack" for b in boxes_of(int(who), int(x.split(":")[1], 16)))]
        out[int(who), jump, button] = (int(early) if int(early) > 1 else None, max(seen, default=None), int(land))
    return out


def pressing(timing):
    """the fact that a version of a jumping attack says about it"""
    first, last, land = timing
    return ("can be pressed", "%stick %d of the jump to still hit: %d tick%s before the landing on tick %d" % ("from tick %d to " % first if first else "up to ", last, land - last, "s" * (land - last > 1), land))


def in_jump(label, late):
    """'heavy, in the air' and ', jump forward, late' -> 'heavy, jump forward, late'"""
    return (label.removesuffix("in the air").removesuffix(", ") + late).removeprefix(", ") if "jump" in late else label + late


def _meets(rom, number, things, strong):
    """what each thing does that touches one of the other side's: it is used up [MEASURED in 390 matchups of projectiles]. Who wins against a super is not worked out"""
    out = {}
    for k, (_, path) in enumerate(things):
        kinds = {b.role for q in path for b in rom.boxes_of(number, q[2])}
        if {"attack", "hurt"} <= kinds:
            out[k] = {"as": "once", **({"unsure": True} if strong else {})}
    return out


def _solo(path, hits, free, wait):
    """the phases of a move that touches nobody: until its attack, while it can hit, and after. Something it throws begins to count when it is out"""
    end = (free or len(path)) + wait - 1
    out, body = [False] * end, [(a, b) for a, b, _, thing in hits if not thing]
    for a, b in body:
        out[a - 1:b] = [True] * len(out[a - 1:b])
    begins = None if body else min((a for a, *_ in hits), default=None)
    return _runs("active" if x else "startup" if any(out[k:]) or begins and k + 1 < begins else "recovery" for k, x in enumerate(out))


def _loose(rom, path):
    """the ticks whose frame has bit 7 of its second byte set: a freeze does not hold them like others; with bit 0 it only starts a tick late [MEASURED on five
    normals of Juggernaut, hit on every tick]"""
    out = []
    for k, p in enumerate(path):
        flag = rom.data[p[2] + 1] if p[2] else 0
        if flag & 0x80:
            if out and out[-1][1] == k and out[-1][2] == (flag & 1):
                out[-1][1] = k + 1
            else:
                out.append([k + 1, k + 1, flag & 1])
    return out


def _spread(values):
    lo, hi = min(values), max(values)
    return "%+d" % lo if lo == hi else "%+d to %+d" % (lo, hi)


SPEED, HIGH_SPEED, HIGH_FALL, FALL = 0x08C590, 0x08C7A4, 0x08C7F0, 0x08C3CA      # words in 1/256 pixel: speeds in the air per character (forward, back), after a super jump; what a fall gains a tick
GUARDS = "g6-2"                                        # the picture of a block in the air [ROM 0x015A4C]
CROSSING = 5                                           # pixels: somebody this near may be on the other side a tick later


def air_guards(text):
    """{(character number, move, stance, button): (touches blocked, hits through the guard pose, hits outside of it, whether those
    through it were from right above or below)} against somebody who jumps straight up and holds away"""
    out = {}
    for line in text.splitlines():
        what, who, *w = *line.split("|"), "", "done"
        if what == "airguard" and w[0] not in ("rule", "press", "again", "done"):
            key = (int(who), w[0], w[1], w[3])
            *old, crossed = out.get(key, (0, 0, 0, True))
            if int(w[5]):                                    # "height pose apart: ticks"
                crossed = crossed and abs(int(w[8].split(":")[0].split()[-1])) <= CROSSING
            out[key] = (*(a + int(b) for a, b in zip(old, w[4:7])), crossed)
    return out


def _threat(rom, path, things):
    """Performance.threat: when byte 10 of the frame on screen says so. Whoever holds away in the air takes the guard pose then, at any distance [ROM 0x0123AC, 0x01234A]"""
    out = []
    for k, p in enumerate([path] + [q for _, q in things]):
        on = [i for i, q in enumerate(p) if q[2] and rom.data[q[2] + 10] & 0xE0 in (0x80, 0xA0)]
        for i in on:
            if out and out[-1][2] == k and out[-1][1] == i - 1:
                out[-1][1] = i
            else:
                out.append([i, i, k])
        if k and on and on[-1] == len(p) - 1:
            out[-1][1] = 9999                                    # and as long as it flies
    return out


def _performed(rom, number, runs, several, common, strong=False, varying=(), move=None, contacts=None, limit=None):
    runs = sorted(runs, key=lambda r: (r[0] != "ground", "LMH".find(r[1][0]), r[1]))         # what is done most first
    out = []
    for stance, button, free, (touched, stops), hits, path, things in runs:
        label = version(stance, button, several)
        facts = [("free again", "after %d ticks" % free if free else "not in the 400 ticks recorded")]
        if hits:
            facts.append(("first able to hit", "tick %d" % min(h[0] for h in hits)))
            rows = [rom.attack(number, n) for n in dict.fromkeys(h[2] for h in hits)]
            facts.append(("damage", ", then ".join(str(r["damage"]) for r in rows) + " of 144, before the game's own adjustments"))
            guard = dict.fromkeys(r["block"] for r in rows)
            if any(guard):
                facts.append(("has to be blocked", " and ".join(g or "either way" for g in guard)))
        safe = [i + 1 for i, p in enumerate(path) if p[3]]
        if safe:
            facts.append(("cannot be hit", "ticks " + _spans(safe)))
        mine = [(first, p) for first, p in things if not {q[2] for q in p} & common]
        after, wait = {}, 2
        for how in ("hit", "block"):
            key = (number, move, stance, button, how)
            for at, ds, own, other in contacts.contacts.get(key, ()) if contacts else ():
                ds = [d for d in ds if limit is None or (d <= limit) == bool(out)]                # `limit`: the second of the two is the one up close
                if ds:
                    f, g = contacts.free(key, own), contacts.other_free(other)
                    after.setdefault(how, []).append([at, ds, _own(own, f), _other(other, g)])
            if how in after:
                gains = [sum(n for _, n in b) - sum(n for _, n in a) for _, _, a, b in after[how]]
                facts.append(("free before the other one, when it hits" if how == "hit" else "the same, when it is blocked", "%s ticks" % _spread(gains)))
        held, through, outside, crossed = contacts.airborne.get((number, move, stance, button), (0, 0, 0, True)) if contacts else (0, 0, 0, True)
        if held or through or outside > 3:                    # a few outside of the pose are only touches before it was up
            facts.append(("against a guard in the air", "hits anyway" if not held else "blocked" if not through else "blocked, unless it crosses over right then" if crossed else "blocked, but it gets through on one tick"))
        tests = [s - l for how in ("hit", "block") for (l, s), _ in (contacts.presses.get((number, move, stance, button, how), ()) if contacts else ()) if s is not None]
        if tests and tests[0] in (1, 2, 3):
            wait = tests[0]
        out.append(Performance(label, path, things=mine, facts=facts, where=stance, lead=leads.before(_leads(), (number, move, stance, button), path), touched=touched, stops=stops, unseen=not hits, varies=(stance, button) in varying, meets=_meets(rom, number, mine, strong),
                               phases=_solo(path, hits, free, wait), after=after,
                               wears=[[a, b, row["armour damage"], row["freeze"], int(thing), row["push"]] for a, b, n, thing in sorted(hits) for row in [rom.attack(number, n)]],
                               grips=not held and not through and outside > 3, threat=_threat(rom, path, mine), loose=_loose(rom, path), armour=ARMOUR if move in ARMOURED.get(number, ()) else None))
    labels = [p.label for p in out]
    for p, run in zip(out, runs):                      # two motions for one move, as a teleport forward and back
        if labels.count(p.label) > 1:
            p.label += " (%d)" % (1 + [q.label for q in out[:out.index(p)]].count(p.label) + sum(q.label.startswith(p.label + " (") for q in out[:out.index(p)]))
    return out


LAUNCH, STEER = 0x08C5DC, 0x08C816                    # a super jump: per character straight up, forward, back: (speed up, gravity, speed across, what that gains a tick); what a held direction adds a tick: (toward, away)
TERMINAL = 0x08BC46                                   # word per character: the fastest fall, 1/256 pixels a tick [ROM 0x010C0C]
STEERS_AFTER = 7                                      # ticks in the air before a held direction counts [ROM 0x010B3E]


LEAPS = ("up", "forward", "back", "super", "super-forward", "super-back")


def _steer(rom, number, what):
    """[speed across when it leaves the ground, what that gains a tick, what holding away gains, the most, ticks before that counts, speed down when it leaves
    the ground, gravity on the way up, on the way down, the fastest fall, what holding forward gains], 1/256 pixels, forward and down positive [ROM 0x010B36, 0x010BA2]"""
    k = ("super", "super-forward", "super-back").index(what)
    word = lambda at: (rom.u16(at) + 0x8000) % 0x10000 - 0x8000
    at = LAUNCH + 24 * number + 8 * k
    return [-word(at + 4), -word(at + 6), -word(STEER + 12 * number + 4 * k + 2), word(HIGH_SPEED + 4 * number + 2), STEERS_AFTER, word(at), word(at + 2), word(HIGH_FALL + 2 * number), word(TERMINAL + 2 * number), -word(STEER + 12 * number + 4 * k)]


DRIFTS = {2: 0x026490}                               # who is moved by a direction held in the air on top of all that, [ROM 0x026412]: right, left (1/256 pixels a tick), and 10 further on the same after a super jump


def _leap(rom, c, number, what, turn):
    """Performance.leap [ROM 0x010BA2: speeds, 0x010B1E: gravity after a super jump]"""
    high = what.startswith("super")
    pose = next(a for a in c.anims if a.id == GUARDS).frames[0].addr
    out = {"fall": (rom.u16(HIGH_FALL + 2 * number) if high else rom.u16(FALL + 24 * number)) / 256, "back": rom.u16((HIGH_SPEED if high else SPEED) + 4 * number + 2) / 256, "guard": pose}
    return {**out, **({"again": True, "steer": _steer(rom, number, what)} if high else {}), **({"drift": rom.u16(DRIFTS[number] + 10 * high)} if number in DRIFTS and what in LEAPS else {}), **({"dash": turn} if what.startswith("dash") else {})}


def _movements(c, number, runs, rom):
    """the dashes and jumps, with the frames the game showed"""
    holds = {f.addr: a for a in reversed(c.anims) for f in a.frames}
    rest = {f.addr for a in c.anims if a.id.startswith("g0-") for f in a.frames}
    for name, versions in MOVEMENTS.items():
        shown, plays = [], []
        for what, label in versions.items():
            if (number, what) not in runs:
                continue
            turn, ticks = runs[number, what]
            off = next((k for k, t in enumerate(ticks) if t[1] > 0 or t[0]), 0)
            down = next((k for k in range(off + 5, len(ticks)) if ticks[k][1] <= 0), len(ticks) - 1)      # and up to the first tick of standing there again
            ticks = ticks[:next((k for k in range(down, len(ticks)) if ticks[k][2] in rest), len(ticks) - 1) + 1]
            facts = [("highest", "%d pixels" % max(t[1] for t in ticks))] if name[:4] != "Dash" or "air" in name else []
            facts += [("goes", "%d pixels" % abs(ticks[-1][0]))] if label != "straight up" else []
            facts += [("it begins", "on tick %d here, which was chosen" % turn)] if turn else []
            shown.append(Performance(label, [(-x, -max(y, 0), r if r in holds else None, 0, False) for x, y, r in ticks], facts=facts, harmless=True, leap=None if name == "Dash" else _leap(rom, c, number, what, turn), phases=[[PHASE["moving"], len(ticks) - 1]]))
            plays += [holds[t[2]].id for t in ticks if t[2] in holds]
        if shown:
            c.moves.append(Move(name, [(i, "") for i in dict.fromkeys(plays)], [], shown, "Movement"))


def _moves(c, rows, normals, rom, number, runs, near, varying, contacts, pressed):
    """give a character its special moves, and name the animations that only one or two of them play"""
    sparks = {f.addr: a.id for a in c.anims if a.group == SPARKS for f in a.frames}
    users, all_runs = {}, [r for (who, _), rs in runs.items() if who == number for r in rs]
    seen = [{q[2] for _, p in r[6] for q in p} for r in all_runs]
    common = {x for s in seen for x in s if 3 * sum(x in t for t in seen) > len(seen)}       # a hat, a cape: there whatever the character does
    during, late = ({q[2] for r in all_runs for first, p in r[6] if (first > len(r[5])) == after for q in p} for after in (False, True))
    common |= late - during                             # a glint of the visor, sparkles: what somebody standing does, seen only once a move was over
    for m in rows:
        facts = [("input", m["input"])] + ([("uses", "one level of the super meter")] if m["kind"] == "super" else [])
        if m["where"] != "ground":
            facts.append(("where", "only in the air" if m["where"] == "air" else "on the ground and in the air"))
        if "published" in m:
            facts.append(("a published move list says", m["published"]))
        plays = [("g" + i, when) for i, when in m["anims"] + m["objects"]]
        made = {sparks[q[2]] for r in runs.get((number, m["name"]), []) for _, p in r[6] if not {q[2] for q in p} & common for q in p if q[2] in sparks}
        plays += [(i, "") for i in sorted(made, key=lambda i: int(i.split("-")[1]))]
        for i in made:
            users.setdefault(i, []).append(m["name"] + ": spark or trail")
        shown = _performed(rom, number, runs.get((number, m["name"]), []), m["where"] == "both", common, m["kind"] == "super", varying.get((number, m["name"]), ()), m["name"], contacts)
        in_jumps = [(r, late) for late in AIRS for r in runs.get((number, m["name"] + late), ())]
        for r, late in sorted(in_jumps, key=lambda x: ("LMH".find(x[0][1][0]), x[0][1], AIRS.index(x[1]))):
            shown += _performed(rom, number, [r], m["where"] == "both", common, m["kind"] == "super", varying.get((number, m["name"]), ()), m["name"] + late, contacts)
            shown[-1].label = in_jump(shown[-1].label, late)
        c.moves.append(Move(m["name"], plays, facts, group="Super moves" if m["kind"] == "super" else "Special moves",
                            performed=shown))
        for kind in ("anims", "objects"):
            labels = [m["name"] + (" (%s)" % when if when else "") + (": projectile or effect" if kind == "objects" else "") for _, when in m[kind]]
            for k, (i, _) in enumerate(m[kind]):
                part = ", part %d" % (labels[:k].count(labels[k]) + 1) if labels.count(labels[k]) > 1 else ""
                users.setdefault("g" + i, []).append(labels[k] + part)
    by_record = {f.addr: a.id for a in reversed(c.anims) if a.id[1:] in normals for f in a.frames}
    for stance in ("Standing", "Crouching", "Jumping"):
        for first in runs.get((number, stance), []):
            shown, plays = [], []
            for move in JUMPS if stance == "Jumping" else (stance,):
                for run in runs.get((number, move), ()):
                    if run[1] != first[1] or move != stance and not run[4]:                              # too late to hit before the landing: no version
                        continue
                    limit, close = near.get((number, move, run[1]), (0, None))
                    pair = _performed(rom, number, [run] + ([close] if close else []), False, common, varying=varying.get((number, move), ()), move=move, contacts=contacts, limit=limit or None)
                    for p, apart in zip(pair, ((limit + 1, 9999), (0, limit))):
                        p.label = {"Standing": "at a distance", "Crouching": "crouching"}.get(move) or JUMPS[move]
                        if limit:
                            p.apart = apart
                            if not apart[0]:
                                p.label = "up close" if move == "Standing" else p.label + ", up close"
                    timing = pressed.get((number, JUMPS.get(move, "").removeprefix("jump ").replace("straight up", "up"), run[1]))
                    if timing and timing[1]:
                        for p in pair:
                            p.facts.insert(2, pressing(timing))
                    shown += pair
                    plays += [by_record[p[2]] for r in (run, close) if r for p in r[5] if p[2] in by_record]
            c.moves.append(Move("%s %s" % (stance, first[1]), [(i, "") for i in dict.fromkeys(plays)], [], shown, "Normals"))
    for a in c.anims:
        if a.id in users and len(users[a.id]) <= 2:
            a.names.append(Name(" / ".join(users[a.id]), "MEASURED", "the input was made in the emulator, and the game played this; the move's name is from a published move list"))


def _throws(c, number, text, names, gain=None):
    """the throws as moves, and the names of what they play: throws.txt (probes/nbneo/marvel-throws.lua, tools/marvel_throws.py). gain(button) -> facts"""
    seen = {}
    for f in (line.split("|") for line in text.splitlines()):
        if f[0] == str(number) and f[5] == "yes":
            for b in f[3].split()[1]:
                far = seen.setdefault((f[2], f[8]), {}).setdefault("LP MP HP LK MK HK".split()[int(b) - 1], [])
                far.append((int(f[4].split(",")[0]), int(f[1]), f[3].split()[0]))
    for (where, anim), by in sorted(seen.items(), key=lambda x: (x[0][0] != "ground", x[0][1])):
        name = ("Throw, " if where == "ground" else "Air throw, ") + " or ".join(sorted(by, key=lambda b: ("LMH".find(b[0]), b)))
        ways = {w for far in by.values() for *_, w in far}
        d, other, _ = max(far for by_button in by.values() for far in by_button)
        facts = [("input", "%s and the button, up close%s" % (" or ".join(sorted(ways, reverse=True)), ", both in the air" if where == "air" else "")),
                 ("reaches", "%d pixels from middle to middle, against %s" % (d, names[other]))]
        c.moves.append(Move(name, [("g" + anim, "")], facts + (gain(where, sorted(by)) if gain else []), group="Throws"))
        for a in c.anims:
            if a.id == "g" + anim and not a.names:
                a.names.append(Name(name, "MEASURED", "the button was pressed up close in the emulator, and the game played this"))


def load(pack) -> Game:
    rom, chars, most, titles = Rom(pack), [], 0, dict(pack.get("viewer.groups"))
    named, special = (json.loads(p.read_text())["characters"] for p in (NAMES, MOVES))
    parts = pack.get("viewer.in_parts")
    stance_of, runs, made = stances(STANCES.read_text()), _risen(rom, travels(TRAVEL.read_text() + JUMPING.read_text()), 3, 2), objects(OBJECTS.read_text())
    close, varying = near(NEAR.read_text()), varies(VARIES.read_text())
    moving = movements(MOVING.read_text())
    contacts, up = Contacts(CONTACTS.read_text()), gets_up(VICTIMS.read_text())
    pressed = presses(PRESSES.read_text(), rom.boxes_of)
    contacts.airborne = air_guards(AIR_GUARD.read_text())
    for number, name in enumerate(pack.get("viewer.characters")):
        c = Character(name, [], rom.palettes(number))
        for g, starts in enumerate(rom.groups(number)):
            most = max(most, g + 1)
            for i, at in enumerate(starts):
                walked, end = rom.walk(at)
                frames = []
                for a, ticks, sl, box_set in walked:
                    pieces, note = rom.pieces(number, sl, made[number][a][1] if a in made.get(number, {}) else None)
                    boxes, attack = rom.boxes(number, box_set)
                    if a in stance_of.get(number, {}):
                        boxes = (rom.push_box(number, stance_of[number][a]), *boxes)
                    frames.append(Frame(a, ticks, pieces, boxes, attack, note=note))
                if frames and end == ("hold",):
                    frames[-1].hold = True
                names = [Name(n, "MEASURED", "the button was pressed in the emulator, and the game played this") for n in named.get(name, {}).get("%d-%d" % (g, i), [])]
                c.anims.append(Anim(("part%d" if number in parts else "g%d") % g, i, at, frames, end, names))
        held = {f.addr for a in c.anims for f in a.frames}
        for at in sorted(made.get(number, {})):
            if at not in held:                          # in no table: found because the game showed it
                walked, end = rom.walk(at, SHORT)
                i = sum(a.group == SPARKS for a in c.anims)
                frames = [Frame(a, ticks, *(lambda got: (got[0], (), None))(rom.pieces(number, sl))) for a, ticks, sl, _ in walked]
                if end == ("hold",):
                    frames[-1].hold = True
                c.anims.append(Anim(SPARKS, i, at, frames, end, []))
                held |= {a for a, *_ in walked}
        _moves(c, special.get(name, []), named.get(name, {}), rom, number, runs, close, varying, contacts, pressed)
        _throws(c, number, THROWS.read_text(), pack.get("viewer.characters"))
        _movements(c, number, moving, rom)
        c.weight = rom.u16(WEIGHTS + 2 * number)
        if number in ARMOURED and not ARMOURED[number]:
            c.armour = ARMOUR
            for p in (p for m in c.moves for p in m.performed):
                p.bare = [k + 1 for k, q in enumerate(p.path) if q[1] >= 0 and stance_of.get(number, {}).get(q[2]) == 4]
        if number in up:
            c.lasts = {PHASE["getting up"]: up[number]}
        c.start = next((a.id for a in c.anims if a.frames and a.frames[0].pieces and a.frames[0].boxes), None)
        chars.append(c)
    ids = [slug(c.name) for c in chars]
    guards = {"rules": xmvsf_guard.RULES, "first": ids[0], "art": xmvsf_guard.ART, "docs": xmvsf_guard.docs(ids, [[m.name for m in c.moves] for c in chars], contacts, [{f.addr for a in c.anims for f in a.frames} for c in chars])}
    chars.append(xmvsf_guard.art(rom, chars))
    pixels = gfx.build_pixel_nibbles(pack.id, roms.rom_zip(pack), pack.get("rom.set"))
    return Game(pack.id, pack.get("game.title"), pack.get("viewer.tick_hz"), [("g%d" % g, titles.get(str(g), "Group %d" % g)) for g in range(most)] + [("part%d" % g, "Group %d" % g) for g in range(most)] + [(SPARKS, "Sparks and trails")], chars,
                {**{SHARED + n: rom.colours(a) for n, a in rom.shared.items()}, UNKNOWN: GREYS},
                pack.get("viewer.notes"), pixels, xmvsf_stages.load(rom, lambda t: gfx.tile_pixels(pixels, t), len(pixels) // 256),
                climb=xmvsf_stages.climb(472), screen=SCREEN, move_groups=[("Special moves", 0), ("Super moves", 0), ("Normals", 6), ("Throws", 0), ("Movement", 0)], phases=PHASES, phases_from="against a Ryu who stood still or guarded", guards=guards, speeds=speeds.of(pack))

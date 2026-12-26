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

import json
from pathlib import Path

from cps2 import gfx, roms
from cps2.viewer import Anim, Box, Character, Frame, Game, Move, Name, Palette, xmvsf_stages
from cps2.viewer.xmvsf import GREYS, JUMP, MAX_FRAMES, SHARED, THROW, UNKNOWN, Rom as Successor

RECORD, IDS = 8, 16
MOVES = Path(__file__).resolve().parent.parent.parent / "games/xmcota/special-anims.json"      # tools/xmvsf_specials.py --game xmcota
KINDS = {"special": "Special moves", "ability": "X-abilities", "super": "Super moves"}
BEFORE = {"after 236": "with the swords out, 236", "hurt 214": "214"}      # the list's motions that need something first
METER = 0x8E                                          # a full one [MEASURED +0x195]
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
        return super().pieces(number, sl, self.u16(self.table["pages"] + 2 * number) >> 12)

    def boxes(self, number, picture):
        base, out, attack = self.u32(self.table["boxes"] + 4 * number), [], []
        for role in ("hurt", "attack"):
            for k in self.pack.get("box_set." + role):
                v = self.u16(picture + IDS + 2 * k)
                if v and not (role == "attack" and v & THROW):
                    a = base + 8 * (v & 0x1FFF)
                    out.append(Box(role, self.s16(a), self.s16(a + 4), self.u16(a + 2), self.u16(a + 6)))
                    if role == "attack":
                        attack.append("box 0x%02X" % (v & 0x1FFF))
        return tuple(out), ", ".join(attack) or None

    def palettes(self, number):
        at, span = self.u32(self.table["palettes"] + 4 * number), self.span(number)
        return [Palette("Colours %d" % (k + 1), "Colours", {n: self.colours(at + 0x20 * (span * k + n)) for n in range(span)}) for k in range(2)]


def _moves(c, rows):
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
        c.moves.append(Move(m["name"], [("g" + i, when) for i, when in m["anims"] + m["objects"]], facts, group=KINDS[m["kind"]]))
        for kind in ("anims", "objects"):
            labels = [m["name"] + (" (%s)" % when if when else "") + (": projectile or effect" if kind == "objects" else "") for _, when in m[kind]]
            for k, (i, _) in enumerate(m[kind]):
                part = ", part %d" % (labels[:k].count(labels[k]) + 1) if labels.count(labels[k]) > 1 else ""
                users.setdefault("g" + i, []).append(labels[k] + part)
    for a in c.anims:
        if a.id in users and len(users[a.id]) <= 2:
            a.names.append(Name(" / ".join(users[a.id]), "MEASURED", "the input was made in the emulator, and the game played this; the move's name is from a published move list"))


def load(pack) -> Game:
    rom, chars, most, titles = Rom(pack), [], 0, dict(pack.get("viewer.groups"))
    named, special = (json.loads(p.read_text())["characters"] for p in (NAMES, MOVES))
    for number, name in enumerate(pack.get("viewer.characters")):
        c = Character(name, [], rom.palettes(number))
        for g, starts in enumerate(rom.groups(number)):
            most = max(most, g + 1)
            for i, at in enumerate(starts):
                walked, end = rom.walk(at)
                frames = []
                for a, ticks, sl, picture in walked:
                    pieces, note = rom.pieces(number, sl)
                    boxes, attack = rom.boxes(number, picture)
                    frames.append(Frame(a, ticks, pieces, boxes, attack, note=note))
                if frames and end == ("hold",):
                    frames[-1].hold = True
                names = [Name(n, "MEASURED", "the button was pressed in the emulator, and the game played this") for n in named[name].get("%d-%d" % (g, i), [])]
                c.anims.append(Anim("g%d" % g, i, at, frames, end, names))
        _moves(c, special.get(name, []))
        c.start = next((a.id for a in c.anims if a.frames and a.frames[0].pieces and a.frames[0].boxes), None)
        chars.append(c)
    pixels = gfx.build_pixel_nibbles(pack.id, roms.rom_zip(pack), pack.get("rom.set"))
    return Game(pack.id, pack.get("game.title"), pack.get("viewer.tick_hz"), [("g%d" % g, titles.get(str(g), "Group %d" % g)) for g in range(most)], chars,
                {**{SHARED + n: rom.colours(a) for n, a in rom.shared.items()}, UNKNOWN: GREYS},
                pack.get("viewer.notes"), pixels, xmvsf_stages.load(rom, lambda t: gfx.tile_pixels(pixels, t), len(pixels) // 256),
                move_groups=[(k, 0) for k in KINDS.values()])

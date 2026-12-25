"""Characters of the VSAV engine read straight from a program ROM, for the ones games/vsav/anims.json does not hold:
Vampire Savior 2's Donovan, Huitzil and Pyron, and the two hidden characters of Vampire Savior.

Every address comes from the [character_tables] section of the ROM's own game.toml. A table is a row of s16 offsets
from its own start, one per animation [ROM 0x027EE0]; an animation is a run of 24-byte frame records.

tests/test_viewer.py holds this reader to both committed exports: it must give every animation of all 15 characters in
games/vsav/anims.json and of the three in games/vsav/anims-vsavjx-ports.json, record for record.
"""
from __future__ import annotations

from cps2 import boxes, image, sprites

RECORD, GOTO, END, MAX_FRAMES = 0x18, 0x80, 0x40, 512
LIST_HEADERS = (0x0000, 0x0002, 0x000A)     # the first word of a sprite list, as hacks/vsavjx/tools/anim_walk.py
GROUPS = {"index": "main", "attacks": "attacks", "hurt": "hurt", "throw": "throw", "projectile": "projectile"}


class Tables:
    def __init__(self, pack):
        self.pack, self.rom, code = pack, image.load(pack, "data"), image.load(pack, "code")
        t = lambda k: pack.get("character_tables." + k)
        self.anim, self.colours = {g: t(k) for g, k in GROUPS.items()}, t("palettes")
        self.page_word = lambda cid: int.from_bytes(code[t("pages") + 2 * cid:][:2], "big")   # read PC-relative
        self.lists, self.boxes = sprites.layout_from_pack(pack), boxes.layout_from_pack(pack)

    def u8(self, a): return self.rom[a]
    def u16(self, a): return int.from_bytes(self.rom[a:a + 2], "big")
    def s16(self, a): return int.from_bytes(self.rom[a:a + 2], "big", signed=True)
    def u32(self, a): return int.from_bytes(self.rom[a:a + 4], "big")

    def page(self, cid):
        return (self.page_word(cid) & 0x6000) << 3

    def is_list(self, a):
        return 0 < a < len(self.rom) - 16 and not a & 1 and self.u16(a) in LIST_HEADERS

    def starts(self, group, cid):
        """[(index, address)]. The table ends where its first record begins, or at the character's next table."""
        row = self.u32(self.anim[group] + 4 * cid)
        others = [self.u32(b + 4 * cid) for b in self.anim.values()]
        end = min([r for r in others if r > row] or [len(self.rom)])
        out, i = [], 0
        while row + 2 * i < end:
            at = row + self.s16(row + 2 * i)
            if at > row and not at & 1:
                end = min(end, at)
            if at != row and not at & 1 and row + 2 * i < end and self.is_list(self.u32(at + 4) & 0xFFFFFF):
                out.append((i, at))
            i += 1
        return out

    def walk(self, start):
        """([(record, ticks, sprite list)], how it ends) -- the record with the jump flag is shown too [ROM 0x027F70]."""
        out = []
        for k in range(MAX_FRAMES):
            at = start + RECORD * k
            sl = self.u32(at + 4) & 0xFFFFFF
            if not self.is_list(sl):
                return out, ("broken", "record 0x%06X names no sprite list" % at)
            out.append((at, self.u8(at), sl))
            if self.u8(at + 1) & GOTO:
                to = self.u32(at + RECORD) & 0xFFFFFF
                inside = start <= to <= at and (to - start) % RECORD == 0
                return out, (("loop", (to - start) // RECORD) if inside else ("goto", to))
            if self.u8(at + 1) & END:
                return out, ("hold",)
        return out, ("broken", "no end record in %d frames" % MAX_FRAMES)

    def pieces(self, sl):
        """(pieces, whether it adds up). Format 2 is a list of blocks, format 0 of single tiles that share one attribute, and format 10 draws nothing [ROM 0x01AFBA:
        the table of the drawing code; 0x01AFC6, 0x01B234, 0x01B7CC]. MEASURED: tools/vsav_object_art.py."""
        kind = self.u16(sl)
        if kind == 10:
            return [], True
        if kind:
            return sprites.decode_sprite_list(self.u8, self.u16, self.u32, sl, self.lists)
        n, attr, at = self.u16(sl + 2), self.u16(sl + 4), self.u32(sl + 6) & 0xFFFFFF
        if not 0 < n <= 512 or at + 4 * n > len(self.rom):
            return [], False
        return [sprites.Piece(self.u16(sl + 10 + 2 * k), 1, 1, self.s16(at + 4 * k), self.s16(at + 4 * k + 2), attr & 0x7F) for k in range(n)], True

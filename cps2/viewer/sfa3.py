"""Adapter: SFA3 -> the neutral viewer shape (cps2/viewer/__init__.py). All decoding is cps2/anim.py's; this only
renames and re-shapes it. Names: nobody has named an SFA3 animation yet, so none has one -- its group (movement,
reactions, specials, normals) is what the ROM's own table layout says.
"""
from __future__ import annotations

from cps2 import anim, gfx, roms
from cps2.viewer import speeds
from cps2.viewer import Anim, Box, Character, Frame, Game, Palette, Name, Piece, Reach, stages
from tools import anim_from_rom as A
from tools import sfa3_throws

FIREBALL = 0x14B09E                                     # Ryu's, the first of ten frame records; the last goes back to the third
ROLE = {"vuln": "hurt", "push": "push", "atk": "attack"}


def _lines(rom, addr, span):
    """the lines of one colour set. A piece's ctrl & 0x1F counts on from the set's first line [ROM 0x0211C2-0x0211DC:
    obj+0x0C zero = the piece's line as it is, positive = obj+0x0D, negative = obj+0x0D + the piece's line]."""
    return {n: anim.rom_palette_hex(rom, addr + 0x20 * n) for n in range(span)}


def _throws(code, rom):
    """{character number: its throws}: each row of the attack table its code hands to a throw test, the normal throws first. Which input makes a normal
    throw was measured; of the others only whom they take is known [ROM]"""
    pressed, out = {}, {}
    for who, _, what, row, *_ in sfa3_throws.tried(sfa3_throws.SOURCE.read_text()):
        pressed.setdefault((who, row), set()).add(what)
    for who, calls in sfa3_throws.throws(code, rom).items():
        tables = A.box_tables_for_char(rom, who, 0)
        if not tables:
            continue
        names = {}
        for row in sorted(r for w, r in pressed if w == who):
            names[row] = "Throw, two " + " or two ".join(sorted(pressed[who, row], reverse=True))
        for _, whom, rows in calls:
            for row in rows:
                names.setdefault(row, "%s, box %d" % ({"ground": "Grab in a move", "air": "Takes somebody in the air", "": "Grab, standing or in the air"}[whom], row))
        boxes = [(label, A.box_entry(rom, tables["attack"], row, "attack")) for row, label in names.items()]
        out[who] = [Reach(label, Box("throw", x, -y, rx, ry)) for label, (x, y, rx, ry) in boxes if rx and ry]
    return out


def _pieces(page, sprites):
    return tuple(Piece(page + tile, (size & 15) + 1, (size >> 4) + 1, x, y, (k >> 5) & 3, k & 0x1F) for tile, size, x, y, k in sprites)


def _fireball(c, tables, rom):
    """the one projectile that was recorded [MEASURED, games/sfa3/sources/air-page.txt]: no table points to its frames. Its obj+0x0C is negative and obj+0x0D 0: the thrower's own colours"""
    page = next(t["page"] for t in tables if t["character"] == "Ryu")
    frames = [Frame(f["addr"], f["duration"], _pieces(page, [[p[k] for k in ("tile", "size", "x", "y", "ctrl")] for p in f["sprite_list_decoded"]["pieces"]])) for f in A.decode_animation(rom, FIREBALL)]
    c.anims.append(Anim("projectiles", 0, FIREBALL, frames, ("loop", 2), names=[Name("Fireball", "MEASURED", "seen in the running game")]))


def load(pack) -> Game:
    span, first = pack.get("viewer.palette_lines"), pack.get("viewer.first_palette")
    rom = A._buf(pack.id, "data")
    tables, _tiles = anim.build_tables(rom, anim.viewer_tables(rom))
    rows = anim.build_palettes(rom)
    box_sets, _stats = anim.attach_boxes(tables, rom)
    groups, chars, throws = {}, {}, _throws(A._buf(pack.id, "code"), rom)
    for t in tables:
        name = t["character"]
        label = (name[0].upper() + name[1:]) if name else "Unidentified table 0x%06X" % t["addr"]
        ism = t["ism"]
        gid = t["columnLabel"] + ("" if ism == "A" else "-" + ism.lower())
        groups[gid] = (t["column"], ism != "A", t["columnLabelLong"].capitalize() + ("" if ism == "A" else " (%s-ism)" % ism))
        c = chars.setdefault(label, Character(label, [], []))
        c.throws = c.throws or throws.get(t["charId"], [])
        if not c.palettes:
            ids = anim.character_palette_ids(name, rows) if name else []
            if ids:
                c.palettes = [Palette(rows[i][0].rsplit(" - ", 1)[1], "Colours", _lines(rom, rows[i][1], span)) for i in ids]
                c.palettes.sort(key=lambda p: p.label != first)
            else:
                c.palettes = [Palette(rows[0][0], "Colours", _lines(rom, rows[0][1], span))]
                c.note = "Nobody has identified this character, so the colours are borrowed and wrong."
        for e in t["entries"]:
            frames = []
            for f in e["frames"]:
                fr = Frame(f["addr"], f["dur"], hold=f["dur"] == anim.HOLD_DURATION)
                if "bs" in f:
                    fr.boxes = tuple(Box(ROLE[r], cx, cy, rx, ry) for r, cx, cy, rx, ry in box_sets[f["bs"]])
                if f["atk"]:
                    fr.attack = "box 0x%02X" % f["atk"]
                if f["undecoded"]:
                    fr.note = "sprite list 0x%06X has another format (header 0x%04X), not decoded" % (f["sl"], f["hdr"])
                elif not f["pieces"]:
                    fr.note = "this frame draws nothing"
                else:
                    fr.pieces = _pieces(t["page"], f["pieces"])
                frames.append(fr)
            end = ("hold",)
            if e["decodeError"] or not frames:
                end = ("broken", "the frame chain runs past the end of the ROM")
            elif frames and e["frames"][-1]["loop"] is not None:
                to = e["frames"][-1]["loop"]
                k = next((i for i, f in enumerate(frames) if f.addr == to), None)
                end = ("goto", to) if k is None else ("loop", k)
            elif not e["frames"][-1]["end"]:
                end = ("broken", "the walk found no end record")
            c.anims.append(Anim(gid, e["i"], e["addr"], frames, end))
    _fireball(chars["Ryu"], tables, rom)
    groups["projectiles"] = (99, False, "Projectiles")
    for c in chars.values():
        c.start = next((a.id for a in c.anims if a.frames and a.frames[0].pieces and a.frames[0].boxes), None) \
            or next((a.id for a in c.anims if a.frames and a.frames[0].pieces), None)
    order = [(g, v[2]) for g, v in sorted(groups.items(), key=lambda kv: (kv[1][1], kv[1][0], kv[0]))]
    ordered = sorted(chars.values(), key=lambda c: c.note is not None)
    pixels = gfx.build_pixel_nibbles(pack.id, roms.rom_zip(pack), pack.get("rom.set"))
    return Game(pack.id, pack.get("game.title"), pack.get("viewer.tick_hz"), order, ordered, {},
                pack.get("viewer.notes"), pixels, stages.load(pack), speeds=speeds.of(pack))

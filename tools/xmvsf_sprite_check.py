#!/usr/bin/env python3
"""X-Men vs. Street Fighter: does our reading of a sprite list predict what the game puts in sprite memory?

    python3 tools/xmvsf_sprite_check.py <frames.bin>      # from probes/nbneo/xmvsf-sprites.lua

For every fighter on every frame: take the sprite list the game says it shows (+0x40), read it from the ROM as cps2/viewer/xmvsf.py
does, place it at the fighter's position less the camera, mirror it by the facing byte, and look for every piece (place, tile,
size, flips, colour line) in sprite memory of that frame or the next two. A fighter no piece of whom is there was not drawn.
PASS: at least 99% of the drawn fighters have ALL their pieces, both facings, exit 0. The control moves everything one pixel to the
side. It must stay under 10%, not 0: a fighter walking a pixel a frame is truly there two frames later.
"""
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import xmvsf  # noqa: E402

FRAME, HALF, CAMERA = 0x20000, 0x10000, 0xFA96          # work RAM, then sprite memory; the camera's x and y words


def swapped(b):
    b = bytearray(b)
    b[0::2], b[1::2] = b[1::2], b[0::2]
    return bytes(b)


def objects(mem):
    """{(x, y, tile, attribute)} of one bank of sprite memory, the 4 unused entries at its start left out"""
    out = set()
    for at in range(32, 0x2000, 8):
        x, y, tile, attr = (int.from_bytes(mem[at + k:at + k + 2], "big") for k in (0, 2, 4, 6))
        if (x, y) == (0x8000, 0x8080):
            break
        out.add((x & 0x3FF, y & 0x3FF, (y >> 13 & 3) << 16 | tile, attr & 0xFF7F))
    return out


def predicted(rom, work, player, nudge=0):
    """(character, facing, {pieces}), or None if this fighter has no sprite list"""
    word = lambda a: int.from_bytes(work[a:a + 2], "big")
    number, address, face, add = word(player + 0x52) // 2, word(player + 0x40) << 16 | word(player + 0x42), work[player + 0x4B], work[player + 0x48]
    if not address or address > len(rom.data) or isinstance(pieces := rom.sprite_list(address), str) or not pieces:
        return None
    page = (rom.u16(rom.table["pages"] + 2 * number) << 12 & 0x6000) << 3
    x0, y0, out = word(player + 12) - word(CAMERA) + nudge, word(player + 16) - word(CAMERA + 2), set()
    for tile, attr, x, y in pieces:
        if face & 1:
            x, attr = -x - 16 * ((attr >> 8 & 15) + 1), attr ^ 0x20
        if face & 2:
            y, attr = -y - 16 * ((attr >> 12) + 1), attr ^ 0x40
        if work[player + 0x4A] & 0x80:                  # the other side's and the partners' colours are further lines [ROM 0x01DFBE, 0x01E53A]
            attr = attr & 0xFF00 | attr + add & 0xFF
        out.add((x0 + x & 0x3FF, y0 + y & 0x3FF, page + tile, attr & 0xFF7F))
    return number, face & 1, out


def main():
    data, rom = Path(sys.argv[1]).read_bytes(), xmvsf.Rom(load_pack("xmvsf"))
    count = len(data) // FRAME
    work = [swapped(data[k * FRAME:k * FRAME + HALF]) for k in range(count)]
    shown = [[objects(swapped(data[k * FRAME + HALF + h:k * FRAME + HALF + h + 0x2000])) for h in (0, 0x8000)] for k in range(count)]
    whole, drawn, absent, control, who = 0, 0, 0, 0, collections.Counter()
    for k in range(count - 2):
        near = [s for d in range(3) for s in shown[k + d]]
        for player in (0x4000, 0x4400, 0x4800, 0x4C00):
            got = predicted(rom, work[k], player)
            if not got:
                continue
            best = max(len(got[2] & s) for s in near)
            if not best:
                absent += 1
                continue
            drawn, whole = drawn + 1, whole + (best == len(got[2]))
            who[got[0], got[1]] += 1
            control += any(predicted(rom, work[k], player, 1)[2] <= s for s in near)
    names = rom.pack.get("viewer.characters")
    print("%d frames: %d of %d drawn fighters have every piece where the ROM says, %d fighters not drawn; moved one pixel: %d" % (count, whole, drawn, absent, control))
    print("  " + ", ".join("%s facing %s %d" % (names[n], "right" if f else "left", c) for (n, f), c in sorted(who.items())))
    return 0 if drawn > 500 and whole >= 0.99 * drawn and control < 0.1 * drawn and len({f for _, f in who}) == 2 else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""The names as the games draw them beside the life bars: games/<id>/sources/name-plates.txt, from what probes/nbneo/name-plates.lua recorded.

    python3 tools/name_plates.py --game xmcota <directory of recordings>      # writes the file. A recording is <game>-<character number, or the slug of the name>.txt
    python3 tools/name_plates.py --check [--sheet names.png]                  # PASS: exit 0; every file reads, every name draws something, and a wrong tile is noticed

Writing it draws every name from the ROM and compares it with the emulator's own picture, pixel by pixel: one that differs in more than
20 of 100 is refused (a portrait lies over the end of two of them; one pixel off already differs in 40).
VSAV has them in a table, 8 bytes a character {tile, size and palette, x, y}: 0x0898C4 for the left side, 0x089944 for the right one [ROM; the seven recorded with
three tiles agree, and all 15 agree with the picture]. VSAV2 has its own at 0x09910E, whose tiles count from 0x14200 instead of 0x13800 [ROM]. Its rows 16, 17 and 19
are the three characters VSAV does not have; the colours are VSAV's, and nobody recorded them there.
name-plates.txt: "colours|<rrggbb of decoded pixel 1 to 15, or - when no name uses it>", taken from the pictures, then "<name on the page>|<tile>|<tiles wide>|<per cent of its pixels that were seen>[|<another game's graphics>]".
"""
import argparse
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cps2 import gfx, png, sprites      # noqa: E402
from cps2.gamepack import load_pack              # noqa: E402

GAMES = ("sfa3", "vsav", "xmcota", "xmvsf")
# which entry of the sprite list is the name on the left: (x, y, palette slot) -> yes or no
WHERE = {"sfa3": lambda x, y, s: x < 81 and y == 35 and s == 22, "vsav": lambda x, y, s: 140 <= x <= 160 and y in (39, 40) and s == 2,
         "xmcota": lambda x, y, s: x < 240 and y == 51 and s == 3, "xmvsf": lambda x, y, s: 80 < x < 100 and y == 32 and s == 4}
LARGER = {"vsav": 2}                             # handwriting with lines one pixel thick: the page never shows it smaller than this, where there is room
OUTSIDE = 64, 16                                 # the sprite position of the top left corner of the picture
UNSEEN = {"xmvsf": 0x007C58}                       # where a game keeps a word for each character, the low half of the tile: for a name nobody recorded [ROM, and all recorded ones agree]. 0x007C32 is the same for Japan
GUESTS = ("vsav2", 0x09910E, 0x14200, {"Huitzil": 16, "Pyron": 17, "Donovan": 19})


def path(game):
    return ROOT / "games" / game / "sources/name-plates.txt"


def read(game):
    """-> (16 colours, {name: (tile, width, pack id of the graphics)}); ({}, {}) when nobody recorded this game."""
    colours, names = [], {}
    if not path(game).is_file():
        return colours, names
    for line in path(game).read_text().splitlines():
        if line.startswith("colours|"):
            colours = [None] + [bytes.fromhex(c) if c != "-" else None for c in line.split("|")[1].split()]
        elif line and not line.startswith("#"):
            name, tile, width, _seen, *other = line.split("|")
            names[name] = int(tile, 16), int(width), other[0] if other else game
    return colours, names


def draw(tile, width, pixels, colours):
    """{(x, y): (r, g, b)}"""
    px = sprites.compose([sprites.Piece(tile, width, 1, 0, 0, 0)], 0, lambda t: gfx.tile_pixels(pixels, t))
    return {at: colours[v] for at, v in px.items()}


def pictures(game):
    """{name: (width, height, RGBA rows)}, cut to what is drawn."""
    colours, names = read(game)
    out = {}
    for name, (tile, width, other) in names.items():
        px = draw(tile, width, gfx.pixel_nibbles_for(load_pack(other)), colours)
        if not px:
            raise ValueError("%s: the name of %s draws nothing" % (game, name))
        xs, ys = [x for x, _ in px], [y for _, y in px]
        out[name] = (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1,
                     [[px.get((x, y)) for x in range(min(xs), max(xs) + 1)] for y in range(min(ys), max(ys) + 1)])
    return out


def recorded(file):
    entries, picture = set(), {}
    done = False
    for line in file.read_text().splitlines():
        kind, *f = line.split("|")[1:]
        if kind == "O" and f[7] == "0":
            entries.add((int(f[0]), int(f[1]), int(f[2], 16), int(f[3]), int(f[6])))
        elif kind == "X":
            picture[int(f[0])] = bytes.fromhex(f[1])
        elif kind == "done":
            done = True
    if not done:
        raise ValueError("%s: not a whole recording" % file)
    return entries, picture


def against(px, x, y, picture):
    """[(value of px, colour the emulator shows there)]"""
    out = []
    for (dx, dy), v in px.items():
        at, row = x - OUTSIDE[0] + dx, y - OUTSIDE[1] + dy
        if 0 <= at < 384 and row in picture:
            out.append((v, picture[row][3 * at:3 * at + 3]))
    return out


def who(game):
    """{what a recording is called: name on the page}"""
    pack = load_pack(game)
    if game == "sfa3":
        from cps2 import anim
        from tools import anim_from_rom as A
        last = {n: i for i, n in enumerate(anim.char_id_names(A._buf(game, "data"))) if n}      # a number before it that has the same name is somebody's double
        return {str(i): n[0].upper() + n[1:] for n, i in last.items()}
    if game == "vsav":
        import json
        return {n.lower().replace("-", ""): n for n in json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"]}
    return {str(k): v for k, v in enumerate(pack.get("viewer.characters"))}


def write(game, folder):
    pixels, names, rows, looks, missing, bad = gfx.pixel_nibbles_for(load_pack(game)), who(game), [], [], [], []
    for key, name in names.items():
        file = folder / ("%s-%s.txt" % (game, key))
        if not file.is_file():
            missing.append((int(key), name))
            continue
        entries, picture = recorded(file)
        mine = sorted(e for e in entries if WHERE[game](e[0], e[1], e[4]))
        if not mine:
            print("%s: the game draws no name" % name)
        elif len(mine) > 1:
            bad.append("%s: %d entries where the name should be" % (name, len(mine)))
        else:
            x, y, tile, width, _ = mine[0]
            looks.append((name, tile, width, against(draw(tile, width, pixels, range(16)), x, y, picture)))
    count = [collections.Counter(c for *_, pairs in looks for v, c in pairs if v == i) for i in range(16)]
    colours = [c.most_common(1)[0][0] if c else None for c in count]
    for name, tile, width, pairs in looks:
        share = 100 * sum(colours[v] == c for v, c in pairs) // len(pairs)
        if share < 80:
            bad.append("%s: only %d%% of it is in the picture" % (name, share))
        rows.append("%s|%X|%d|%d" % (name, tile, width, share))
    if game in UNSEEN:
        from tools import anim_from_rom as A
        rom, number = A._buf(game, "data"), {n: int(k) for k, n in names.items()}
        at = lambda n: 0x10000 | rom[UNSEEN[game] + 2 * n] << 8 | rom[UNSEEN[game] + 2 * n + 1]      # noqa: E731
        bad += ["%s: the table says tile %X, the machine drew %X" % (n, at(number[n]), t) for n, t, _, _ in looks if at(number[n]) != t]
        for n, name in missing:
            tile, taken = at(n), sorted(t for _, t, _, _ in looks)
            if tile not in taken:                         # as wide as there is room before the next name in the same row of 16
                rows.append("%s|%X|%d|" % (name, tile, min([t for t in taken if t > tile] + [(tile | 15) + 1]) - tile))
    else:
        for _, name in missing:
            print("%s has no recording, and stays without" % name)
    if game == "vsav":
        from cps2.viewer.vsav import Tables
        other, table, base, more = GUESTS
        rom = Tables(load_pack(other))
        rows += ["%s|%X|%d||%s" % (n, base + rom.u16(table + 8 * i), (rom.u16(table + 8 * i + 2) >> 8) + 1, other) for n, i in more.items()]
    for b in bad:
        print(game, b)
    if not bad:
        path(game).write_text("# the names beside the life bars, by tools/name_plates.py from probes/nbneo/name-plates.lua\ncolours|%s\n%s\n" % (" ".join(c.hex() if c else "-" for c in colours[1:]), "\n".join(rows)))
        print("%s: %d names" % (path(game), len(rows)))
    return bool(bad)


def sheet(out, scale=2):
    rows = []
    for game in GAMES:
        for i, (name, (w, h, px)) in enumerate(pictures(game).items()):
            if i % 5 == 0:
                rows += [[(21, 14, 38)] * 500 for _ in range(18)]
            for y in range(h):
                for x in range(w):
                    if px[y][x]:
                        rows[-17 + y][100 * (i % 5) + 2 + x] = px[y][x]
    big = [[c for c in r for _ in range(scale)] for r in rows for _ in range(scale)]
    out.write_bytes(png.encode_png_rgb(500 * scale, len(big), bytes(v for r in big for c in r for v in c)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recordings", nargs="?", type=Path)
    ap.add_argument("--game", choices=GAMES)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sheet", type=Path)
    a = ap.parse_args()
    if a.recordings:
        return write(a.game, a.recordings)
    bad = 0
    for game in GAMES:
        n = pictures(game)
        looks = {str(p[2]) for p in n.values()}
        print("%s: %d names, %d different" % (game, len(n), len(looks)))
        bad += not n or len(looks) != len(n)
    if a.sheet:
        sheet(a.sheet)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())

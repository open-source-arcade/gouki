"""How fast each layer of a stage of the two Marvel games follows the screen upwards, from a super jump on every stage.

    python3 tools/marvel_climb.py          # PASS: exit 0, "ok" for both games; the control (every speed 1/16 more) puts most layers out of place
    python3 tools/marvel_climb.py --list   # the speeds, as parts of the camera's
    python3 tools/marvel_climb.py --top <game> <dirs with stage-<n>.bin from PROBE_DUMP=368>   # writes games/<game>/sources/tops.txt: with the screen as high as it goes,
                                           # is every tile in video RAM the one of the map, and is there nothing outside of it? The check reads that file, and needs no ROM

Input: games/<game>/sources/climb.txt, from probes/nbneo/marvel-climb.lua (its header has the command). The speeds go into the viewer through
cps2/viewer/xmvsf_stages.py. A layer that also moves by itself (a lift, a train) is told by its misses: its speed is what is left once that is taken off.
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYERS = ("scroll1", "scroll2", "scroll3")
WHOLE = 240                       # sixteenths and thirds are both whole numbers of 240ths


def read(game):
    """{stage: [(how far the screen has climbed, [the same of each layer]), ...]}. Where no layer is the camera, the same jump on the other stages says how far it climbed: at its top"""
    at, camera = defaultdict(list), {}
    for line in (ROOT / "games" / game / "sources/climb.txt").read_text().splitlines():
        kind, stage, *rest = line.split("|")
        if kind == "limits":
            camera[int(stage)] = tuple(map(int, rest[1].split(","))) if any(map(int, rest[1].split(",")[2:])) or int(rest[1].split(",")[1]) else None
        else:
            at[int(stage)].append([int(p.split(",")[1]) for p in rest])
    out = {}
    for stage, rows in at.items():
        up = [[(rows[0][k] - r[k] + 0x8000 & 0xFFFF) - 0x8000 for k in range(4)] for r in rows]
        out[stage] = [(u[3], u[:3]) for u in up] if camera[stage] else (None, [u[:3] for u in up])
    tops = sorted(max(c for c, _ in rows) for rows in out.values() if isinstance(rows, list))
    top = tops[len(tops) // 2]
    for stage, rows in out.items():
        if isinstance(rows, tuple):
            highest = max(rows[1], key=sum)
            out[stage] = [(0, [0, 0, 0]), (top, highest)]
    return out


def speeds(game):
    """{stage: {layer: (its speed in 240ths of the camera's, the most it was off by)}}"""
    out = {}
    for stage, rows in sorted(read(game).items()):
        out[stage] = {}
        for k, name in enumerate(LAYERS):
            best = min((max(abs(c * s / WHOLE - u[k]) for c, u in rows), s) for s in sorted({*range(0, 241, 15), 80, 160}))
            if best[0] > 2:                                        # moves by itself as well, so many pixels a line of the recording: both slopes at once
                n = len(rows); cs, us, ts = ([x - sum(l) / n for x in l] for l in ([c for c, _ in rows], [u[k] for _, u in rows], range(n)))
                dot = lambda a, b: sum(x * y for x, y in zip(a, b))
                slope = (dot(cs, us) * dot(ts, ts) - dot(ts, us) * dot(cs, ts)) / (dot(cs, cs) * dot(ts, ts) - dot(cs, ts) ** 2)
                best = (best[0], min((0, 60, 80, 120, 160, 180, 240), key=lambda s: abs(s / WHOLE - slope)))
            out[stage][name] = (best[1], best[0])
    return out


def tops(game, dirs):
    """top|stage|layer|first row of its map on screen|rows|tiles as in the map|other tiles|empty places outside the map|other places there"""
    import functools
    sys.path.insert(0, str(ROOT))
    from cps2 import gfx, roms, scroll
    from cps2.gamepack import load_pack
    from cps2.viewer import xmcota, xmvsf, xmvsf_stages
    pack, out = load_pack(game), []
    rom, px = {"xmcota": xmcota, "xmvsf": xmvsf}[game].Rom(pack), gfx.build_pixel_nibbles(pack.id, roms.rom_zip(pack), pack.get("rom.set"))
    tile = scroll.tile_reader(lambda t: gfx.tile_pixels(px, t), pack.get("stage.gfx_scroll_off"), len(px) // 256)
    blank, signed = functools.cache(lambda name, n: not any(tile(name, n))), lambda v: (v + 0x8000 & 0xFFFF) - 0x8000
    for path in sorted((p for d in dirs for p in Path(d).glob("stage-*.bin")), key=lambda p: int(p.stem[6:])):
        b, stage = path.read_bytes(), int(path.stem[6:])
        regs, video, work = b[:256], b[256:256 + 0x30000], b[256 + 0x30000:]
        for name, at in pack.get("stage.work").items():
            size, base, n = scroll.TILE_PX[name], scroll.map_base(regs, name) - scroll.VIDEO_BASE, [0] * 4
            wide, high, found, _ = xmvsf_stages.cells(rom, name, stage)
            x0, y0 = (signed(scroll.word(work, at + k) + more) for k, more in ((12, scroll.SCREEN_OFFSET_X), (16, scroll.SCREEN_OFFSET_Y)))
            for y in range(0, scroll.SCREEN_H, size):
                for x in range(0, scroll.SCREEN_W, size):
                    tx, ty = (x0 + x) // size, (y0 + y) // size
                    e = base + 4 * scroll.SWIZZLE[name](tx % 64, ty % 64)
                    now, map_ = (scroll.word(video, e), scroll.word(video, e + 2)), found.get((tx % wide, ty))
                    inside, empty = 0 <= ty < high, blank(name, now[0])
                    n[(0 if now == map_ or empty and (map_ is None or blank(name, map_[0])) else 1) if inside else 2 if empty else 3] += 1
            out.append("top|%d|%s|%d|%d|%s" % (stage, name, y0, high * size, "|".join(map(str, n))))
    (ROOT / "games" / game / "sources/tops.txt").write_text("\n".join(out) + "\n")
    print("%s: %d layers written" % (game, len(out)))
    return 0


def edges(game):
    """(stages, tiles as in the map, other tiles, empty places outside, others there), without the layers that game.toml [stage] says the game fills in another way"""
    rows = [r.split("|")[1:] for r in (ROOT / "games" / game / "sources/tops.txt").read_text().splitlines()]
    apart = {"xmcota": {("3", "scroll2")}, "xmvsf": {("0", "scroll2"), ("4", "scroll1")}}[game]
    return (len({r[0] for r in rows}), *(sum(int(r[k]) for r in rows if tuple(r[:2]) not in apart) for k in range(4, 8)))


def main():
    if "--top" in sys.argv:
        return tops(sys.argv[2], sys.argv[3:])
    ok = True
    for game in ("xmcota", "xmvsf"):
        got, rows = speeds(game), read(game)
        if "--list" in sys.argv:
            for stage, l in got.items():
                print(game, stage, {n: "%.3f" % (s / WHOLE) + ("" if off <= 2 else " (%d off: moves by itself)" % off) for n, (s, off) in l.items()})
        plain = [(st, k) for st, l in got.items() for k, n in enumerate(LAYERS) if l[n][1] <= 2]
        off = lambda more: sum(max(abs(c * (got[st][LAYERS[k]][0] + more) / WHOLE - u[k]) for c, u in rows[st]) > 2 for st, k in plain)
        good = not off(0) and off(15) > .9 * len(plain) and len(plain) >= 3 * len(got) - 6
        ok &= good
        print("%s: %d stages, %d of %d layers within 2 pixels all the way (control: %d out of place) -- %s" % (game, len(got), len(plain), 3 * len(got), off(15), "ok" if good else "WRONG"))
        stages, same, other, empty, more = edges(game)
        good = same > 100 * other and more == 0 and stages == len(got)
        ok &= good
        print("%s: at the top, %d of %d tiles as in the maps, and outside of them %d places, %d with something in them -- %s" % (game, same, same + other, empty + more, more, "ok" if good else "WRONG"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

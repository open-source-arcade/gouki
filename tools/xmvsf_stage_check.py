#!/usr/bin/env python3
"""X-Men vs. Street Fighter: hold the stage reading (cps2/viewer/xmvsf_stages.py) against the emulator, and keep what only play shows.

    python3 tools/xmvsf_stage_check.py [--game xmcota] <dirs with stage-<n>.bin> [--write] [--pictures <dir>]

Input: probes/nbneo/xmvsf-stages.lua (its header has the command). For each stage and layer it compares every tile the camera
sees with the tile in video RAM, and every colour line the camera sees with palette RAM (the stage's own page, or a frame of its
colour animation, stored behind it). --write puts layer order, camera and
these counts in games/xmvsf/stage-captures.json. --pictures draws each stage as the viewer would, to look at next to the screenshots.
PASS: "... of ... tiles, ... of ... colour lines as in the ROM", at least 90% each, exit 0. Tiles that differ are animated ones, and
the layers listed in games/xmvsf/game.toml [stage] sheets and swapped, which the game fills in another way.
The control: the same comparison one stage off. It must fall under 25%, or this proves nothing.
"""
import argparse
import functools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, png, roms, scroll  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import stages, xmcota, xmvsf, xmvsf_stages  # noqa: E402



def read(path):
    b = path.read_bytes()
    return b[:256], b[256:256 + 0x30000], b[256 + 0x30000:]


def end(rom, name, start):
    """where the next stage's colours begin: a stage keeps the frames of its colour animations behind its page"""
    table = rom.pack.get("stage.colours." + name)
    return min([a for a in (rom.u32(table + 4 * n) for n in range(rom.pack.get("stage.count"))) if a > start], default=start + 0x400)


def compare(rom, stage, dump, blank=lambda name, tile: False):
    objects = rom.pack.get("stage.work")
    """{layer: (tiles equal, tiles, lines equal, lines)}, {layer: camera}, {layer: lines that were on a later frame of their animation}"""
    regs, video, work = dump
    out, camera, moving = {}, {}, {}
    for name, at in objects.items():
        size, base = scroll.TILE_PX[name], scroll.map_base(regs, name) - scroll.VIDEO_BASE
        x0, y0 = scroll.word(work, at + 12) + scroll.SCREEN_OFFSET_X, scroll.word(work, at + 16) + scroll.SCREEN_OFFSET_Y
        camera[name] = [x0 & 0xFFFF, y0 & 0xFFFF]
        found, same, seen, lines = xmvsf_stages.cells(rom, name, stage)[2], 0, 0, set()
        for y in range(0, scroll.SCREEN_H, size):
            for x in range(0, scroll.SCREEN_W, size):
                tx, ty = (x0 + x & 0xFFFF) // size, (y0 + y & 0xFFFF) // size
                e = base + 4 * scroll.SWIZZLE[name](tx % 64, ty % 64)
                now = scroll.word(video, e), scroll.word(video, e + 2)
                seen, same = seen + 1, same + (found.get((tx, ty)) == now or blank(name, now[0]) and ((tx, ty) not in found or blank(name, found[tx, ty][0])))
                lines.add(now[1] & scroll.LINE_MASK)
        page = 0x14000 + scroll.PALETTE_PAGE_BYTES * scroll.PALETTE_PAGE[name]
        stored = rom.u32(rom.pack.get("stage.colours." + name) + 4 * stage)
        live = lambda n: [scroll.word(video, page + 32 * n + 2 * k) & 0xFFF for k in range(15)]
        first = [live(n) == [rom.u16(stored + 32 * n + 2 * k) & 0xFFF for k in range(15)] for n in lines]
        later = [any(live(n) == [rom.u16(a + 2 * k) & 0xFFF for k in range(15)] for a in range(stored, end(rom, name, stored), 2)) for n in lines]
        good, moving[name] = sum(later), sum(later) - sum(first)
        out[name] = (same, seen, good, len(lines))
    return out, camera, moving


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+"); ap.add_argument("--write", action="store_true"); ap.add_argument("--pictures"); ap.add_argument("--game", default="xmvsf")
    a = ap.parse_args()
    pack = load_pack(a.game)
    rom, dumps = xmvsf.Rom(pack) if a.game == "xmvsf" else xmcota.Rom(pack), {int(p.stem.split("-")[1]): read(p) for d in a.dirs for p in Path(d).glob("stage-*.bin")}
    count = pack.get("stage.count")
    wanted = [i for i in range(count) if i not in pack.get("stage.not_captured")]
    if sorted(dumps) != wanted:
        print("dumps for stages %s, wanted %s" % (sorted(dumps), wanted))
        return 1
    apart = {(s, "scroll2") for s in pack.get("stage.sheets")} | {(s, "scroll1") for s in pack.get("stage.swapped")}
    kept, total, off = [], [0] * 4, [0] * 4
    px = gfx.build_pixel_nibbles(pack.id, roms.rom_zip(pack), pack.get("rom.set"))
    read_tile = scroll.tile_reader(lambda t: gfx.tile_pixels(px, t), pack.get("stage.gfx_scroll_off"), len(px) // 256)
    blank = functools.cache(lambda name, tile: not any(read_tile(name, tile)))      # nothing on screen where the map has nothing, or ends: as good as the same tile
    for i in wanted:
        regs, video, _ = dumps[i]
        got, camera, moving = compare(rom, i, dumps[i], blank)
        other = compare(rom, (i + 5) % count, dumps[i])[0]      # the same tile only: two empty places say nothing here
        for n in got:
            if (i, n) not in apart:
                total, off = [p + q for p, q in zip(total, got[n])], [p + q for p, q in zip(off, other[n])]
        print("%2d %s" % (i, "  ".join("%s %d/%d tiles %d/%d lines" % ((n,) + got[n]) for n in got)))
        kept.append({"stage": i, "order": scroll.draw_order(regs, *scroll.layers_from_pack(pack)), "camera": camera,
                     "tiles": {n: list(got[n][:2]) for n in got}, "colours_moving": moving, "row_shift": scroll.row_offsets(video, regs), "frame": 0})
    print("%d of %d tiles, %d of %d colour lines as in the ROM; one stage off: %d tiles, %d lines" % (*total, off[0], off[2]))
    if total[0] < 0.9 * total[1] or total[2] < 0.9 * total[3] or off[0] > 0.25 * total[1]:
        return 1
    if a.write:
        rows = ",\n".join("  " + json.dumps(k) for k in kept)
        (ROOT / "games" / a.game / "stage-captures.json").write_text('{"source": "tools/xmvsf_stage_check.py", "evidence": "MEASURED", "stages": [\n%s\n]}\n' % rows)
    if a.pictures:
        for s in xmvsf_stages.load(rom, lambda t: gfx.tile_pixels(px, t), len(px) // 256):
            if s.number not in wanted:
                continue
            flat = bytes(v for row in stages.screen(s) for c in row for v in (c or (0, 0, 0)))
            (Path(a.pictures) / ("stage-%02d.png" % s.number)).write_bytes(png.encode_png_rgb(scroll.SCREEN_W, scroll.SCREEN_H, flat))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""See every stage of a game in the emulator, and hold the ROM-only stage model (cps2/viewer/stages.py) to it.

    python3 tools/stage_capture.py --game vsav --write      # ~25 s for both games: capture, compare, write games/<id>/stage-captures.json
    python3 tools/stage_capture.py --game sfa3 --write      # sfa3.zip must be in --roms
    python3 tools/stage_capture.py --game vsav              # capture and compare only
    python3 tools/stage_capture.py --game vsav --sabotage   # draw every stage with its layers upside down: it must fail

Each stage is a fresh run of probes/nbneo/stage-force.lua: the attract-mode demo fight, with the stage id replaced.
The file holds what the ROM alone does not say -- layer order, camera, row shift, colours changed in play -- and no art.
PASS = `captured N of N`, the visible tiles equal but for the few a stage animates, and `background pixels equal` well
above `with the layers reversed`. The rest of a frame is fighters, energy bars and stage objects, which are sprites.
Needs nbneo-rr built and the ROMs (--roms). Not in check_all: it needs an emulator.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import scroll  # noqa: E402
from cps2.anim import rom_palette_hex  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import stages  # noqa: E402
from tools import render_stage as R  # noqa: E402

VIDEO_BYTES, PALETTE_AT, PALETTE_BYTES = 0x30000, 0xC000, 0x1800
MIN_EQUAL, MIN_LEAD = 0.5, 0.05     # the background must explain most of a typical frame, and its order must matter


def run(job):
    stage, cfg, a, tmp = job
    env = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
    env.update(SDL_VIDEODRIVER="offscreen", SDL_AUDIODRIVER="dummy", NBNEO_AUDIO="off", NBNEO_RECORD_ON_ARRIVAL="1",
               PROBE_DIR=str(ROOT / "probes/nbneo"), PROBE_STAGE=str(stage), PROBE_FROM=str(cfg["from"]),
               PROBE_AT=str(cfg["at"]), PROBE_ID=str(cfg["id_offset"]), PROBE_AFTER=",".join(map(str, cfg["after"])))
    nb, own = Path(a.nbneo).expanduser(), tmp / str(stage)
    own.mkdir()
    cmd = [str(nb / "build/nbneo-gui"), "--set", cfg["set"], "--rom-dir", str(Path(a.roms).expanduser()), "--config",
           str(own / "conf"), "--state-dir", str(own), "--script", str(ROOT / "probes/nbneo/stage-force.lua")]
    try:
        p = subprocess.run(cmd, cwd=nb, env=env, capture_output=True, text=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        return stage, []
    return stage, [x[7:] for x in (p.stdout + p.stderr).splitlines() if x.startswith("probe| ")]


def parse(rows):
    regs, pal, vid, frame, head = bytearray(0x100), bytearray(PALETTE_BYTES), bytearray(VIDEO_BYTES), {}, None
    for t in map(str.split, rows):
        if t[0] == "C":
            head = int(t[2]), int(t[3], 16)
        elif t[0] in "GQV":
            at, data = int(t[2], 16), bytes.fromhex(t[3])
            buf, at = {"G": (regs, at), "Q": (pal, at - PALETTE_AT), "V": (vid, at)}[t[0]]
            buf[at:at + len(data)] = data
        elif t[0] == "X":
            frame[int(t[2])] = bytes.fromhex(t[3])
    return head, bytes(regs), bytes(pal), bytes(vid), frame


def judge(job):
    """(capture row, pixels compared, equal, equal with the layers reversed) of one stage, or an error text."""
    game, stage, rows = job
    p = R.Pack(game)
    if not rows or not rows[-1].startswith("DONE"):
        return "stage 0x%02X: the run did not finish" % stage
    (at, seen), regs, pal, vid, frame = parse(rows)
    if seen != stage:
        return "stage 0x%02X: the game was on 0x%02X" % (stage, seen)
    row = {"stage": "0x%02X" % stage, "frame": at, "order": scroll.draw_order(regs, *scroll.layers_from_pack(p.pack)),
           "map": {}, "scroll": {}, "cells": {}, "colours_changed": {}, "row_shift": scroll.row_offsets(vid, regs)}
    for n in scroll.LAYERS:
        base, T = scroll.map_base(regs, n), scroll.TILE_PX[n]
        cols, nrows, cells = R.stage_cells(p, n, stage // 2, int(bool(base & stages.SECOND_MAP_BIT)))
        x = (scroll.reg(regs, scroll.REG_SCROLL_X[n]) + scroll.SCREEN_OFFSET_X) % (64 * T)
        y = (scroll.reg(regs, scroll.REG_SCROLL_Y[n]) + scroll.SCREEN_OFFSET_Y) % (64 * T)
        view = [(i, j) for j in range(y // T, (y + 223) // T + 1) for i in range(x // T, (x + 383) // T + 1)]

        def equal(add):
            def live(i, j):
                o = base - scroll.VIDEO_BASE + 4 * scroll.SWIZZLE[n](i & 63, j & 63)
                return scroll.word(vid, o), scroll.word(vid, o + 2)
            return sum(cells.get(((i + add) % cols, j % nrows)) == live(i, j) for i, j in view)
        add = max(range(0, cols, 64), key=equal)        # a wide map: which half the camera is in
        row["map"][n], row["scroll"][n], row["cells"][n] = "0x%06X" % base, [x + add * T, y], [equal(add), len(view)]
        stored = stages.lines(p, "colours", n, stage // 2)
        page = pal[scroll.PALETTE_PAGE[n] * scroll.PALETTE_PAGE_BYTES:]
        # RAM entry k = ROM word k + 1, so a line read "one word early" has the ROM's own layout; its word 0 is not colour
        live_lines = [rom_palette_hex(b"\0\0" + page[32 * k:32 * k + 30], 0) for k in range(32)]
        row["colours_changed"][n] = {str(k): h for k, h in enumerate(live_lines) if h[3:] != stored[k][3:]}
    s = stages.stage(p, stage // 2, row, "x")
    which = len(s.palettes) > 1 and s.palettes[1][0] == stages.SEEN
    good = [stages.screen(s, int(which), o) for o in ([y.id for y in s.layers], [y.id for y in s.layers][::-1])]
    total, eq = 0, [0, 0]
    for j, line in frame.items():
        for i in range(scroll.SCREEN_W):
            want = tuple(line[3 * i:3 * i + 3])
            total += 1
            for k in (0, 1):
                eq[k] += (good[k][j][i] or (0, 0, 0)) == want
    return row, total, eq[0], eq[1]


def dump(doc):
    head = json.dumps({k: v for k, v in doc.items() if k != "stages"}, indent=1)[:-2]
    return head + ',\n "stages": [\n' + ",\n".join("  " + json.dumps(s) for s in doc["stages"]) + "\n ]\n}\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True); ap.add_argument("--write", action="store_true"); ap.add_argument("--sabotage", action="store_true")
    ap.add_argument("--nbneo", default="~/dev/anita/nbneo-rr"); ap.add_argument("--roms", default=os.environ.get("GOUKI_ROMS", "~/ROMs"))
    ap.add_argument("--jobs", type=int, default=6); ap.add_argument("--timeout", type=int, default=60)
    a = ap.parse_args()
    pack = load_pack(a.game)
    cfg, ids = pack.get("stage.capture"), [2 * i for i in range(pack.get("stage.count"))]
    R.Pack(a.game)                                      # fills the pixel cache once, before the workers want it
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as ex:
        runs = list(ex.map(run, [(i, cfg, a, Path(t)) for i in ids]))
    with ProcessPoolExecutor(a.jobs) as ex:
        done = list(ex.map(judge, [(a.game, i, rows) for i, rows in runs]))
    failed, rows, share = 0, [], []
    for r in done:
        if isinstance(r, str):
            print("FAIL " + r); failed += 1
            continue
        row, total, good, reverse = r
        if a.sabotage:
            good, reverse = reverse, good
        rows.append(row); share.append((good / total, reverse / total))
        cells = " ".join("%d/%d" % tuple(row["cells"][n]) for n in scroll.LAYERS)
        changed = " ".join(str(len(row["colours_changed"][n])) for n in scroll.LAYERS)
        print("%s  %s  tiles %-28s colour lines changed %-8s background pixels equal %3d%%  with the layers reversed %3d%%" % (
            row["stage"], ">".join(n[-1] for n in row["order"]), cells, changed, 100 * good / total, 100 * reverse / total))
    n = len(share) or 1
    mean, back = sum(g for g, _ in share) / n, sum(b for _, b in share) / n
    print("captured %d of %d; background pixels equal %.1f%%, with the layers reversed %.1f%%" % (len(rows), len(ids), 100 * mean, 100 * back))
    failed += mean < MIN_EQUAL or mean - back < MIN_LEAD
    if a.write and not failed and not a.sabotage:
        out = ROOT / "games" / a.game / "stage-captures.json"
        out.write_text(dump({"source": "tools/stage_capture.py --game %s --write" % a.game, "evidence": "MEASURED",
                             "background_pixels_equal": round(mean, 3), "with_layers_reversed": round(back, 3), "stages": rows}))
        print("wrote %s" % out.relative_to(ROOT))
    print("ok" if not failed else "FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

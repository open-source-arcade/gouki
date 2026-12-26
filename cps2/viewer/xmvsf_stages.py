"""X-Men vs. Street Fighter's stages -> the viewer's Stage. The tables are in games/xmvsf/game.toml [stage].

What the ROM does not say (which layer covers which, where the camera stands in a match) comes from
games/xmvsf/stage-captures.json, written by tools/xmvsf_stage_check.py, which also holds this reading against video RAM.
"""
from __future__ import annotations

import json

from cps2 import gamepack, scroll
from cps2.viewer import Layer, Stage
from cps2.viewer.stages import LABELS, STORED

BLOCK_PX = 256
SHAPE = {"scroll1": (8, 4), "scroll2": (8, 2), "scroll3": (4, 2)}       # squares across a block, tiles across a square


def climb(floor):
    """[ROM COTA 0x06EC7A to 0x06ED52, XvSF 0x070466] the screen goes to 144 pixels above whoever is higher, a quarter of the way a tick (up: rounded up), 24 pixels at most.
    It stands at 256, and 256 up is where it ends [MEASURED, games/*/sources/climb.txt]. floor: the y of a standing character"""
    return {"above": floor - 256 - 144, "part": 2, "step": 24, "most": 256}


def captures(game="xmvsf") -> dict:
    p = gamepack.repo_root() / "games" / game / "stage-captures.json"
    return {s["stage"]: s for s in json.loads(p.read_text())["stages"]} if p.exists() else {}


def cells(rom, name: str, stage: int):
    """(columns, rows, {(column, row): (tile, attribute)}, camera) of a layer's whole map, in tiles"""
    at = rom.pack.get("stage.tables." + name) + 16 * stage
    where, blocks, squares = rom.u32(at), rom.u32(at + 4), rom.u32(at + 8)
    wide, high = rom.u8(where + 4), rom.u8(where + 5)
    across, side = SHAPE[name]
    per, turned, bits = across * side, name in rom.pack.get("stage.by_column"), 6 if side == 4 else 4                    # tiles across a block; a square is 1 << bits bytes
    out = {}
    for n in range(wide * high):
        block = blocks + 2 * across * across * rom.u8(where + 6 + n)
        for k in range(across * across):
            square = squares + (rom.u16(block + 2 * k) << bits & 0xFFFF)
            for t in range(side * side):                                # row by row, or column by column [stage] by_column
                i, j = (t // side, t % side) if turned else (t % side, t // side)
                x, y = (n % wide * across + k % across) * side + i, (n // wide * across + k // across) * side + j
                out[x, y] = (rom.u16(square + 4 * t), rom.u16(square + 4 * t + 2))
    return wide * per, high * per, out, (rom.u16(where), rom.u16(where + 2))


def load(rom, tile_pixels, tiles: int) -> list[Stage]:
    read, caps, names, out = scroll.tile_reader(tile_pixels, rom.pack.get("stage.gfx_scroll_off"), tiles), captures(rom.pack.id), rom.pack.get("stage.names"), []
    from tools import marvel_climb
    speeds = marvel_climb.speeds(rom.pack.id)
    for i in range(rom.pack.get("stage.count")):
        layers, cap = [], caps.get(i)
        apart = {n: rom.pack.get("stage.%s_note" % kind) for kind, n in (("sheets", "scroll2"), ("swapped", "scroll1")) if i in rom.pack.get("stage." + kind)}
        for name in scroll.LAYERS:
            cols, rows, found, _ = cells(rom, name, i)
            size, images, kept = scroll.TILE_PX[name], {}, {}
            for xy, (code, attr) in found.items():
                if code not in images:
                    images[code] = read(name, code)
                if any(images[code]):
                    kept[xy] = (code, attr >> 5 & 3, attr & scroll.LINE_MASK)
            used = {c[0] for c in kept.values()}
            layers.append(Layer(name, size, cols, rows, kept, {k: v for k, v in images.items() if k in used}, label=LABELS[name]))
        lines = {n: [rom.colours(rom.u32(rom.pack.get("stage.colours." + n) + 4 * i) + scroll.PALETTE_LINE_BYTES * k) for k in range(32)] for n in scroll.LAYERS}
        notes = []
        if cap:
            layers.sort(key=lambda y: cap["order"].index(y.id) if y.id in cap["order"] else -1)
            for y in layers:
                y.x, y.y, y.ends = *cap["camera"][y.id], True            # nothing above and below a map [MEASURED tools/marvel_climb.py --top]
                y.rows_shift = cap["row_shift"] if y.id == "scroll2" else None
                y.rise = speeds[i][y.id][0] / marvel_climb.WHOLE if i in speeds else None
                y.shown = y.id in cap["order"] and apart.get(y.id) is None
            if any(cap["colours_moving"].values()):
                notes.append("In play %d of the colour lines on screen were in the middle of an animation. This shows each one's first frame." % sum(cap["colours_moving"].values()))
        else:
            notes.append("Nobody has captured this stage, so the order of the layers and the camera are unknown.")
        notes += [text for text in apart.values() if text]
        out.append(Stage(names[i], i, layers, [(STORED, lines)], notes, cap["frame"] if cap else None))
    return out

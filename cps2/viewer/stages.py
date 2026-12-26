"""Stages for the sprite viewer, any game whose pack has [stage], [stage.colours] and a committed stage-captures.json.

    which tile sits where   tools/render_stage.py `stage_cells`, from the ROM
    colours                 [stage.colours] in game.toml: where each plane's page of 32 lines is in the ROM
    what no ROM read gives  games/<id>/stage-captures.json (tools/stage_capture.py): which layer covers which, where the
                            camera stood, the floor's row-by-row shift, and any colours that play had changed

`screen` puts the layers together as the capture's camera saw them; tools/stage_capture.py compares that with the
emulator's own picture of the same frame, so the model the page draws is the thing that is tested.
"""
from __future__ import annotations

import json

from cps2 import gamepack, scroll
from cps2.anim import rom_palette_hex
from cps2.viewer import Layer, Stage

STORED, SEEN = "As the ROM stores them", "As captured in play"
SECOND_MAP_BIT = 0x10000        # a plane's map in the second half of video RAM = its second list of superblocks
FLASH = "flash"                 # the flat block a game scrolls over the whole screen, split off its layer: [stage.flash]
SECOND = "scroll2-second"       # that map as a layer of its own
LABELS = {"scroll1": "8 px tiles", "scroll2": "16 px tiles", "scroll3": "32 px tiles", SECOND: "16 px tiles, second map", FLASH: "Screen flash, not scenery"}


def captures(game: str) -> dict:
    p = gamepack.repo_root() / "games" / game / "stage-captures.json"
    return {int(s["stage"], 16): s for s in json.loads(p.read_text())["stages"]}


def page_address(p, colours: str, layer: str, stage: int) -> int:
    c = p.pack.get("stage.%s.%s" % (colours, layer))
    return c["base"] + c["stride"] * stage if "base" in c else c["offsets"] + p.w(c["offsets"] + 2 * stage)


def lines(p, colours: str, layer: str, stage: int) -> list[str]:
    at = page_address(p, colours, layer, stage) - 2          # the page starts at RAM entry 0 = the line's second word
    return [rom_palette_hex(p.data, at + scroll.PALETTE_LINE_BYTES * n) for n in range(32)]


def layer(p, name: str, stage: int, bank: int = 0) -> Layer:
    from tools import render_stage as R
    ident = SECOND if bank else name
    cols, rows, cells = R.stage_cells(p, name, stage, bank)
    size, images, out = scroll.TILE_PX[name], {}, {}
    for xy, (code, attr) in cells.items():
        if code not in images:
            images[code] = R.tile_values(p, name, code)
        if images[code] is not None and any(images[code]):
            out[xy] = (code, (attr >> 5) & 3, attr & scroll.LINE_MASK)
    used = {c[0] for c in out.values()}
    return Layer(ident, size, cols, rows, out, {k: v for k, v in images.items() if k in used}, label=LABELS[ident])


def stage(p, index: int, capture: dict | None, name: str) -> Stage:
    layers = [layer(p, n, index) for n in scroll.LAYERS]
    second = layer(p, "scroll2", index, 1)
    both = bool(second.cells) and second.cells != layers[1].cells
    if both:
        layers.insert(2, second)
    flash = p.pack.get("stage.flash") if p.pack.has("stage.flash.layer") else None
    if flash:
        is_flash = lambda xy, c: c[2] == flash["line"] and c[0] == flash.get("tile", c[0]) and xy[1] < flash.get("rows", y.rows)
        for y in [y for y in layers if y.id in (flash["layer"], SECOND)]:
            block = {xy: c for xy, c in y.cells.items() if is_flash(xy, c)}
            y.cells = {xy: c for xy, c in y.cells.items() if xy not in block}
            if y.id == flash["layer"] and block:
                layers.append(Layer(FLASH, y.tile, y.cols, y.rows, block, {c[0]: y.images[c[0]] for c in block.values()}, label=LABELS[FLASH], shown=False))
            left = {c[0] for c in y.cells.values()}
            y.images = {k: v for k, v in y.images.items() if k in left}
    pals = [(STORED, {n: lines(p, "colours", n, index) for n in scroll.LAYERS})]
    notes = []
    if capture:
        order = capture["order"] + [n for n in scroll.LAYERS if n not in capture["order"]]
        plane = lambda y: "scroll2" if y.id == SECOND else flash["layer"] if y.id == FLASH else y.id
        layers.sort(key=lambda y: order.index(plane(y)))
        for y in layers:
            y.x, y.y = capture["scroll"][plane(y)]
            y.rows_shift = capture["row_shift"] if plane(y) == "scroll2" else None
        if both:
            on = int(capture["map"]["scroll2"], 16) & SECOND_MAP_BIT
            layers[[y.id for y in layers].index("scroll2" if on else SECOND)].shown = False
        changed = {n: {k: h for k, h in ls.items() if not flash or (n, int(k)) != (flash["layer"], flash["line"])}
                   for n, ls in capture["colours_changed"].items()}
        if any(changed.values()):
            seen = {n: list(pals[0][1][n]) for n in scroll.LAYERS}
            for n, ls in changed.items():
                for k, h in ls.items():
                    seen[n][int(k)] = h
            pals.append((SEEN, seen))
            notes.append("The game had changed %d colour lines in the captured moment, mostly by animating them." % sum(map(len, changed.values())))
        moved = {n: b - a for n, (a, b) in capture["cells"].items() if a != b}
        if moved:
            notes.append("%d tiles on screen were different in the captured moment; this shows them as first loaded." % sum(moved.values()))
    else:
        notes.append("Nobody has captured this stage, so the order of the layers and the camera are unknown.")
    if p.pack.has("stage.colours_variant.label"):
        pals.append((p.pack.get("stage.colours_variant.label"), {n: lines(p, "colours_variant", n, index) for n in scroll.LAYERS}))
    if flash:
        notes.append(flash["note"])
        for _, by in pals:
            by[FLASH] = by[flash["layer"]]
    if both:
        layers[[y.id for y in layers].index(SECOND)].shown &= bool(capture)
        if flash and "second_note" in flash:
            layers[[y.id for y in layers].index(SECOND)].label = flash["second_label"]
            notes.append(flash["second_note"])
        else:
            notes.append("The 16 px layer has two whole maps in the ROM. The captured moment showed the %s one; what the other is for has not been checked." % (
            "second" if capture and int(capture["map"]["scroll2"], 16) & SECOND_MAP_BIT else "first"))
        for _, by in pals:
            by[SECOND] = by["scroll2"]
    return Stage(name, 2 * index, layers, pals, notes, capture["frame"] if capture else None)


def load(pack) -> list[Stage]:
    """every different stage once, in id order; ids that load the same maps and colours are named together."""
    from tools import render_stage as R
    p, caps, names = R.Pack(pack.id), captures(pack.id), pack.get("stage.names")
    first, out = {}, []
    for i in range(p.count):
        key = tuple(tuple(R.superblock_ids(p, n, i)[0]) + (page_address(p, "colours", n, i),) for n in scroll.LAYERS)
        if key in first:
            first[key][1].append(i)
        else:
            first[key] = (i, [i])
    for i, ids in first.values():
        named = [names[k] or "0x%02X" % (2 * k) for k in ids if names[k] or k != i]
        s = stage(p, i, caps.get(2 * i), names[i] or "Unidentified stage 0x%02X" % (2 * i))
        s.also = named[1:] if names[i] else named
        out.append(s)
    for s in out:
        if sum(o.name == s.name for o in out) > 1:
            raise ValueError("%s: two stages are called %s" % (pack.id, s.name))
    return out


def screen(s: Stage, palette: int = 0, order: list[str] | None = None) -> list:
    """the captured camera's 384 x 224 picture, no sprites: rows of (r, g, b) or None where no layer draws."""
    out = [[None] * scroll.SCREEN_W for _ in range(scroll.SCREEN_H)]
    for y in sorted((y for y in s.layers if y.shown), key=lambda y: (order or [z.id for z in s.layers]).index(y.id)):
        T, W, H = y.tile, y.cols * y.tile, y.rows * y.tile
        rgb = [[tuple(int(c, 16) * 17 for c in h[3 * v:3 * v + 3]) for v in range(16)] for h in s.palettes[palette][1][y.id]]
        for sy in range(scroll.SCREEN_H):
            py, row = sy + (y.y + 0x8000 & 0xFFFF) - 0x8000 if y.ends else (sy + y.y) % H, out[sy]
            if not 0 <= py < H:
                continue
            shift = y.x + (y.rows_shift[sy] if y.rows_shift else 0)
            for sx in range(scroll.SCREEN_W):
                px = (sx + shift) % W
                cell = y.cells.get((px // T, py // T))
                if cell is None:
                    continue
                cx, cy = px % T, py % T
                if cell[1] & 1:
                    cx = T - 1 - cx
                if cell[1] & 2:
                    cy = T - 1 - cy
                v = y.images[cell[0]][cy * T + cx]
                if v:
                    row[sx] = rgb[cell[2]][v]
    return out

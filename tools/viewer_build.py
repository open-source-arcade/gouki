#!/usr/bin/env python3
"""Build the sprite viewer's data for every game that has a [viewer] section, then open docs/viewer/index.html.

    python3 tools/viewer_build.py                        # every game
    python3 tools/viewer_build.py --game vsav            # one game (the others stay as built)
    python3 tools/viewer_build.py --check                # validate only, write nothing; exit 0 = every dataset is sound
    python3 tools/viewer_build.py --check --sabotage     # break each dataset in five ways: every one must be caught

Writes docs/viewer/data/ (git-ignored: pixels decoded from the ROMs, so never commit it; the user publishes it at fractal.mom/gouki/). The page itself is
committed and knows no game -- see cps2/viewer/__init__.py for the shape and for how to add one.
PASS: one `<game>: ... ok` line per game and exit 0. A dataset with a problem is never written.
Needs the ROMs (cps2/roms.py says where it looks, or set GOUKI_ROMS) and mbdcps2 on first use.
"""
import argparse
import base64
import copy
import importlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import atlas, gfx, png, sprites, viewer  # noqa: E402
from cps2.viewer import air, chains, stages  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools import name_plates, viewer_frame  # noqa: E402

DATA = ROOT / "docs" / "viewer" / "data"
THUMB_BG = (22, 15, 32)
STAGE_DIR, STAGE_THUMB_STEP, STAGE_IMAGES_ACROSS = "stages", 3, 32
GAME = None         # set before the pool forks, so workers share it


def packs():
    ids = sorted(p.parent.name for p in (ROOT / "games").glob("*/game.toml"))
    return [p for p in map(load_pack, ids) if p.has("viewer.adapter")]


def load(pack):
    return importlib.import_module("cps2.viewer." + pack.get("viewer.adapter")).load(pack)


def verdict(game):
    """(problems, one-line summary). The box test needs the right way up to win clearly, or the page draws nonsense."""
    bad = viewer.problems(game)
    ev = viewer.box_evidence(game)
    if not ev["frames"] or ev["inside"] < 0.9 * ev["frames"] or ev["inside"] < 4 * ev["inside_if_upside_down"]:
        bad.append("%s: %s boxes do not sit on the sprites: %r" % (game.id, ev["role"], ev))
    anims = [a for c in game.characters for a in c.anims]
    frames = [f for a in anims for f in a.frames]        # a list nobody can read is a note, not a problem; most of a game being one is
    if 10 * sum(bool(f.note) for f in frames) > len(frames):
        bad.append("%s: over a tenth of the frames could not be read, such as: %s" % (game.id, next(f.note for f in frames if f.note)))
    return bad, "%d entries, %d animations (%d named), %d frames, %d moves, %s boxes on the sprite %d of %d (upside down %d), %d stages" % (
        len(game.characters), len(anims), sum(bool(a.names) for a in anims), sum(len(a.frames) for a in anims), sum(len(c.moves) for c in game.characters), ev["role"],
        ev["inside"], ev["frames"], ev["inside_if_upside_down"], len(game.stages))


def _pixels(game, c):
    return game.pixels if c.pixels is None else c.pixels


def _tile(px, t):
    return gfx.tile_pixels(px, t)


def thumbnail(game, c):
    """the start animation's first frame in the first colour set, as a PNG data URI; None if it draws nothing."""
    a = next((a for a in c.anims if a.id == c.start), None)
    if a is None or not a.frames[0].pieces:
        return None
    used = sorted({p.line for p in a.frames[0].pieces})[:32]      # a sprite piece has room for 32 lines, the page's numbers go on
    pieces = [sprites.Piece(p.tile, p.w, p.h, p.x, p.y, p.flips << 5 | used.index(p.line)) for p in a.frames[0].pieces if p.line in used]
    px = sprites.compose(pieces, 0, lambda t: _tile(_pixels(game, c), t), with_line=True)
    if not px:
        return None
    xs, ys = [k[0] for k in px], [k[1] for k in px]
    colours = {**game.shared_lines, **c.palettes[0].lines}
    out = bytearray()
    for y in range(min(ys), max(ys) + 1):
        for x in range(min(xs), max(xs) + 1):
            v = px.get((x, y))
            out += bytes(int(ch, 16) * 17 for ch in colours[used[v >> 4]][3 * (v & 15):][:3]) if v else bytes(THUMB_BG)
    return atlas.data_uri(png.encode_png_rgb(max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, bytes(out)))


def character_doc(i):
    """(id, json text, thumbnail) for character i of GAME."""
    game, c = GAME, GAME.characters[i]
    lists, sets, keys, box_keys, tiles, anims = [], [], {}, {}, set(), []
    for a in c.anims:
        frames = []
        for f in a.frames:
            pk = (f.pieces, f.note)
            if pk not in keys:
                keys[pk] = len(lists)
                lists.append({"p": [[p.tile, p.w, p.h, p.x, p.y, p.flips, p.line] for p in f.pieces],
                              **({"note": f.note} if f.note else {})})
                for p in f.pieces:
                    tiles.update(sprites.block_tiles(p.tile, p.w, p.h))
            if f.boxes not in box_keys:
                box_keys[f.boxes] = len(sets)
                sets.append([[b.role, b.cx, b.cy, b.rx, b.ry] for b in f.boxes])
            frames.append([keys[pk], f.ticks, box_keys[f.boxes], f.addr, int(f.hold), f.attack])
        anims.append({"id": a.id, "group": a.group, "index": a.index, "addr": a.addr, "end": list(a.end), "frames": frames,
                      "names": [[n.text, n.level, n.source] for n in a.names], "facts": [list(x) for x in a.facts]})
    blob, index = atlas.build_atlas(_pixels(game, c), tiles)
    probes = []
    for n in range(4):                                   # pixels the page re-checks after its own decode
        t = index["tiles"][(len(index["tiles"]) - 1) * n // 3]
        block = _tile(_pixels(game, c), t)
        at = next((k for k, v in enumerate(block) if v), 0)
        probes.append([t, at % 16, at // 16, block[at]])
    index["probes"] = probes
    shows = {f[3]: [f[0], f[2]] for a in anims for f in a["frames"]}
    if () not in box_keys:                               # a tick whose frame nobody knows: no picture and no box
        box_keys[()] = len(sets)
        sets.append([])

    def runs(path):                                      # [x, y, sprite list or -1, box set, ticks, cannot be hit, faces the other way]: equal ticks together
        out = []
        for x, y, addr, safe, turned in path:
            now = [x, y] + (shows[addr] if addr is not None else [-1, box_keys[()]]), [int(safe), int(turned)]
            if out and (out[-1][:4], out[-1][5:]) == now:
                out[-1][4] += 1
            else:
                out.append(now[0] + [1] + now[1])
        return out

    def roam(w):                                         # the same with [sprite list, box set] for every record
        return {**w, "fly": [shows[a] for a in w["fly"]], **{k: [[out] + shows[a] for out, a in w[k]] for k in ("side", "top")}}
    doc = {"game": game.id, "id": c.id, "name": c.name, "note": c.note, "source": c.source, "start": c.start, **({"lasts": c.lasts} if c.lasts else {}), **({"armour": c.armour} if c.armour else {}), **({"weight": c.weight} if c.weight is not None else {}), "lists": lists, "boxes": sets, **({"throws": [[t.label, t.box.cx, t.box.cy, t.box.rx, t.box.ry] for t in c.throws]} if c.throws else {}),
           "palettes": [{"label": p.label, "group": p.group, "lines": p.lines} for p in c.palettes], "anims": anims,
           "moves": [{"id": m.id, "name": m.name, "group": m.group, "anims": [list(x) for x in m.anims], "facts": [list(x) for x in m.facts],
                      "performed": [{"label": p.label, "facts": [list(x) for x in p.facts], "where": p.where, "touched": p.touched, "apart": p.apart, **({"body": True} if p.edge else {}), **({"lead": runs(p.lead)} if p.lead else {}), "path": runs(p.path),
                                     "things": [[first, runs(path)] + ([roam(p.roams[k])] if k in p.roams else []) for k, (first, path) in enumerate(p.things)],
                                     **({"edge": p.to_edge} if p.to_edge else {}), **({"harmless": True} if p.harmless else {}), **({"arc": p.arc} if p.arc else {}), **({"goes": p.goes_on} if p.goes_on else {}), **({"meets": p.meets} if p.meets else {}), **({"wears": p.wears} if p.wears else {}), **({"loose": p.loose} if p.loose else {}), **({"leap": {**p.leap, "guard": shows[p.leap["guard"]]}} if p.leap else {}), **({"grips": True} if p.grips else {}), **({"threat": p.threat} if p.threat else {}), **({"armour": p.armour} if p.armour else {}), **({"bare": p.bare} if p.bare else {}), **({"grabs": p.grabs} if p.grabs else {}), **({"unseen": True} if p.unseen else {}), **({"stops": p.stops} if p.stops else {}), **({"varies": True} if p.varies else {}), **({"phases": p.phases} if p.phases else {}), **({"after": p.after} if p.after else {}), **({"camera": p.camera} if p.camera else {}), **({"crosses": p.crosses} if p.crosses else {}), **({"swings": p.swings} if p.swings else {})} for p in m.performed]} for m in c.moves],
           "atlas": index, "png": base64.b64encode(blob).decode("ascii")}
    return c.id, json.dumps(doc, separators=(",", ":")), thumbnail(game, c)


def stage_doc(i):
    """(id, json text, thumbnail) for stage i of GAME. Each layer carries its own pictures: one grid of tile-sized ones."""
    s = GAME.stages[i]
    layers = []
    for y in s.layers:
        keys = sorted(y.images)
        slot, across, T = {k: n for n, k in enumerate(keys)}, STAGE_IMAGES_ACROSS, y.tile
        width, height = across * T, max(1, -(-len(keys) // across)) * T
        px = bytearray(width * height)
        for k, n in slot.items():
            for r in range(T):
                at = (n // across * T + r) * width + n % across * T
                px[at:at + T] = y.images[k][r * T:r * T + T]
        cells = [-1] * (y.cols * y.rows)
        for (cx, cy), (k, flips, line) in y.cells.items():
            cells[cy * y.cols + cx] = slot[k] << 7 | flips << 5 | line
        layers.append({"id": y.id, "label": y.label, "tile": T, "cols": y.cols, "rows": y.rows, "cells": cells, "shown": y.shown,
                       "x": y.x, "y": y.y, "shift": y.rows_shift, **({} if y.rise is None else {"rise": round(y.rise, 4)}), **({"ends": 1} if y.ends else {}), "across": across, "width": width, "height": height,
                       "sum": sum(px), "png": base64.b64encode(png.encode_png_indexed4(width, height, bytes(px))).decode("ascii")})
    doc = {"game": GAME.id, "id": s.id, "name": s.name, "number": s.number, "also": s.also, "notes": s.notes, "frame": s.frame,
           "layers": layers, "palettes": [{"label": n, "lines": p} for n, p in s.palettes]}
    thumb = None
    if s.frame is not None:
        rows = stages.screen(s)[::STAGE_THUMB_STEP]
        flat = [c or THUMB_BG for r in rows for c in r[::STAGE_THUMB_STEP]]
        thumb = atlas.data_uri(png.encode_png_rgb(len(flat) // len(rows), len(rows), bytes(v for c in flat for v in c)))
    return s.id, json.dumps(doc, separators=(",", ":")), thumb


def write(game, jobs):
    global GAME
    GAME = game
    out = DATA / game.id
    out.mkdir(parents=True, exist_ok=True)
    (out / STAGE_DIR).mkdir(exist_ok=True)
    for old in [*out.glob("*.js"), *(out / STAGE_DIR).glob("*.js")]:
        old.unlink()
    roster, places = [], []
    with ProcessPoolExecutor(jobs) as ex:
        for c, (cid, text, thumb) in zip(game.characters, ex.map(character_doc, range(len(game.characters)))):
            (out / (cid + ".js")).write_text("SpriteViewer.character(%s);\n" % text)
            roster.append({"id": cid, "name": c.name, "anims": len(c.anims), "named": sum(bool(a.names) for a in c.anims),
                           "thumb": thumb, "identified": c.note is None, "section": c.section,
                           "performed": sum(any(not p.touched and p.where in ("ground", "air") for p in m.performed) for m in c.moves)})
        for s, (sid, text, thumb) in zip(game.stages, ex.map(stage_doc, range(len(game.stages)))):
            (out / STAGE_DIR / (sid + ".js")).write_text("SpriteViewer.stage(%s);\n" % text)
            places.append({"id": sid, "name": s.name, "number": s.number, "thumb": thumb})
    if game.guards:
        (out / "guard").mkdir(exist_ok=True)
        for old in (out / "guard").glob("*.js"):
            old.unlink()
        for cid, one in game.guards["docs"].items():
            (out / "guard" / (cid + ".js")).write_text("SpriteViewer.guard(%s);\n" % json.dumps({"game": game.id, **one}, separators=(",", ":")))
    doc = {"id": game.id, **({"guards": {**game.guards["rules"], "first": game.guards["first"], "art": game.guards["art"], "with": sorted(game.guards["docs"])}} if game.guards else {}), "title": game.title, "tickHz": game.tick_hz, "floor": game.floor, "screen": game.screen, "climb": game.climb, "speeds": game.speeds, "phases": game.phases, "phasesFrom": game.phases_from, "moveGroups": game.move_groups, "groups": [list(g) for g in game.groups],
           "sharedLines": game.shared_lines, "notes": game.notes, "characters": roster, "stages": places}
    (out / "game.js").write_text("SpriteViewer.game(%s);\n" % json.dumps(doc, separators=(",", ":")))


def lent(built, titles):
    """data/palettes.js: every character's own colour sets, for the others to borrow: [game, title, [[character, name, [[number, label, lines]]]]].
    Read back from the built files, so that a game that was not built this time is still in it. The same set twice under one name is kept once."""
    out = []
    for g in built:
        who = []
        for c in json.loads((DATA / g / "game.js").read_text().split("(", 1)[1].rsplit(");", 1)[0])["characters"]:
            text = (DATA / g / (c["id"] + ".js")).read_text()
            sets, seen = [], set()
            for n, p in enumerate(json.JSONDecoder().raw_decode(text[text.index('"palettes":') + 11:].lstrip())[0]):
                lines = [p["lines"][k] for k in sorted(p["lines"], key=int)]
                if lines and p["group"] == "Colours" and tuple(lines) not in seen:
                    seen.add(tuple(lines))
                    sets.append([n, p["label"], lines])
            if sets:
                who.append([c["id"], c["name"], sets])
        out.append([g, titles.get(g, g), who])
    return out


def linked(g):
    """write data/chains/<game>.js; what the page has to know of it before it is loaded: 1 = there is one"""
    doc = chains.doc(load_pack(g))
    if doc:
        (DATA / "chains").mkdir(exist_ok=True)
        (DATA / "chains" / (g + ".js")).write_text("SpriteViewer.chains(%s);\n" % json.dumps(doc, separators=(",", ":")))
    return int(bool(doc))


def scenes(g):
    """write data/air/<game>.js; the name of its section, or "" when there is none"""
    doc = air.doc(load_pack(g))
    if doc:
        (DATA / "air").mkdir(exist_ok=True)
        (DATA / "air" / (g + ".js")).write_text("SpriteViewer.scenes(%s);\n" % json.dumps(doc, separators=(",", ":")))
    return doc["section"] if doc else ""


def index():
    built = sorted(p.parent.name for p in DATA.glob("*/game.js"))
    titles = {p.id: p.get("game.title") for p in packs()}
    (DATA / "games.js").write_text("SpriteViewer.games(%s);\n" % json.dumps([[g, titles.get(g, g), linked(g), scenes(g)] for g in built]))
    drawn = {g: {n: [atlas.data_uri(viewer_frame.png([["%02x%02x%02x" % tuple(c) if c else None for c in r] for r in rows])), w, h, name_plates.LARGER.get(g, 1)]
                 for n, (w, h, rows) in name_plates.pictures(g).items()} for g in built if name_plates.path(g).is_file()}
    (DATA / "names.js").write_text("Plates.add(%s);\n" % json.dumps(drawn, separators=(",", ":")))
    (DATA / "palettes.js").write_text("SpriteViewer.palettes(%s);\n" % json.dumps(lent(built, titles), separators=(",", ":")))


def sabotage(game):
    """five deliberate faults; returns the ones the validator missed."""
    missed = []
    c = game.characters[0]
    a = next(a for a in c.anims if a.frames and a.frames[0].pieces)
    keep_end, f, keep = a.end, a.frames[0], a.frames[0].pieces
    a.end = ("loop", len(a.frames))
    missed += [] if verdict(game)[0] else ["a loop past the last frame"]
    a.end = keep_end
    f.pieces = (viewer.Piece(keep[0].tile, 1, 1, 0, 0, 0, 31),)
    missed += [] if verdict(game)[0] else ["a palette line with no colours"]
    f.pieces = keep
    c.moves.append(viewer.Move("sabotage", [("nowhere-1", "")]))
    missed += [] if verdict(game)[0] else ["a move that plays nothing we have"]
    c.moves.pop()
    m = next((m for m in c.moves if m.performed), None)
    if m:
        p = m.performed[0]
        p.path.append((0, 0, 1, False, False))
        missed += [] if verdict(game)[0] else ["a performance showing a frame that does not exist"]
        p.path.pop()
    if game.stages:
        y = game.stages[0].layers[0]
        kept, y.cells = y.cells, {**y.cells, (y.cols, 0): next(iter(y.cells.values()))}
        missed += [] if verdict(game)[0] else ["a stage tile off the map"]
        y.cells = kept
    flipped = copy.copy(game)
    flipped.characters = [copy.copy(c) for c in game.characters]
    for c in flipped.characters:
        c.anims = [copy.copy(a) for a in c.anims]
        for a in c.anims:
            a.frames = [copy.copy(f) for f in a.frames]
            for f in a.frames:
                f.boxes = tuple(viewer.Box(b.role, b.cx, -b.cy, b.rx, b.ry) for b in f.boxes)
    missed += [] if verdict(flipped)[0] else ["boxes drawn upside down"]
    return missed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", help="only this game")
    ap.add_argument("--check", action="store_true"); ap.add_argument("--sabotage", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    chosen = [p for p in packs() if a.game in (None, p.id)]
    if not chosen:
        ap.error("no game %r with a [viewer] section" % a.game)
    if a.sabotage and not a.check:
        ap.error("--sabotage goes with --check")
    failed = 0
    for pack in chosen:
        game = load(pack)
        if a.sabotage:
            missed = sabotage(game)
            print("%s: sabotage %s" % (game.id, "all caught" if not missed else "MISSED: " + "; ".join(missed)))
            failed += bool(missed)
            continue
        bad, text = verdict(game)
        for line in bad[:10]:
            print("  " + line)
        print("%s: %s -- %s" % (game.id, text, "ok" if not bad else "%d PROBLEMS, not written" % len(bad)))
        failed += bool(bad)
        if not bad and not a.check:
            write(game, a.jobs)
    if not a.check and not failed:
        index()
        print("open %s" % (DATA.parent / "index.html"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

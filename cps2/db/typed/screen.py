"""Palettes on screen: where each ROM palette was SEEN, as a sprite and as a background (scroll-layer) line.

  stage                    stage id (the byte at 0xFF8101) -> name, from the stage tiddler's measured table (the
                           pack's [stage] names_source); ids its [OPEN] line says attract mode never reached are rows
                           with name NULL and reached 0 -- absent, not guessed
  sprite_snapshot          games/<id>/palette-snapshots.json: per palette CONTENT (its 16 RAM words), one on-screen
                           sprite snapshot -- the frame where entries drawn with it covered the most tiles  [MEASURED]
  sprite_snapshot_palette  the ROM palettes that content matches (several = ambiguous; none = unmatched)
  sprite_snapshot_entry    the object-list entries drawn with it: x, y, base tile, w x h blocks, flips, priority
  sprite_snapshot_tile     each entry expanded to its absolute 16x16 tiles (cps2.sprites.block_tiles, the same
                           expansion the generator draws with) -- joins gfx_tile and piece_tile
  stage_snapshot           games/<id>/stage-snapshots.json: per background palette line content, one scroll-layer
                           snapshot -- stage id, layer, palette line, pixels  [MEASURED, attract mode only]
  stage_snapshot_palette   the ROM palettes that line content matches
  palette_sheet            games/<id>/palette-sheets.json: one sheet per group of palettes with identical census tiles
  palette_sheet_candidate  the palettes that share a sheet
  palette_sheet_tile       the tiles a sheet shows, in its order

Both snapshot kinds are keyed by the content's RAM words -- the same key as `content` -- because each generator keeps
exactly one snapshot per content. A palette with no snapshot has no rows: "not seen in what was played", never
"unused".
"""
import json
import re

from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE stage (
    game TEXT NOT NULL,
    stage_id INTEGER NOT NULL,          -- the byte at 0xFF8101 (even ids)
    name TEXT,                          -- NULL when attract mode never reached this id: unnamed, not guessed
    reached INTEGER NOT NULL,           -- 1 = a capture on this stage exists (stage_snapshot rows can join)
    note TEXT,                          -- the tiddler's own caveat, verbatim (0x00 also stays on title/select)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, stage_id));
CREATE TABLE sprite_snapshot (
    game TEXT NOT NULL,
    ram_words TEXT NOT NULL,            -- the content: 16 palette RAM words as hex (joins content.ram_words)
    ambiguous INTEGER NOT NULL,         -- 1 = matches more than one ROM palette
    width INTEGER NOT NULL, height INTEGER NOT NULL,
    origin_x INTEGER NOT NULL, origin_y INTEGER NOT NULL,   -- crop's top-left on the 384x224 screen
    offscreen INTEGER NOT NULL,         -- 1 = every entry was off the visible screen
    run TEXT, run_source TEXT,          -- census run (boot-30000, a probe fixture name ...)
    frame INTEGER, half INTEGER,        -- frame number in that run; object-buffer half
    mode_words TEXT, obj_offset_x INTEGER, obj_offset_y INTEGER, tile_area INTEGER,
    rows_z TEXT NOT NULL,               -- base64(zlib(height rows of width hex digits)): tile pixel index, 0 = empty
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words));
CREATE TABLE sprite_snapshot_palette (
    game TEXT NOT NULL, ram_words TEXT NOT NULL, palette_id INTEGER NOT NULL,
    line INTEGER NOT NULL,              -- which 16-colour line of the ROM palette the content equals
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words, palette_id, line));
CREATE INDEX sprite_snapshot_palette_pid ON sprite_snapshot_palette (game, palette_id);
CREATE TABLE sprite_snapshot_entry (
    game TEXT NOT NULL, ram_words TEXT NOT NULL,
    ordinal INTEGER NOT NULL,           -- order in the file (entries are drawn in obj_index order)
    x INTEGER NOT NULL, y INTEGER NOT NULL,                 -- raw object x, y
    tile INTEGER NOT NULL,              -- base tile (absolute)
    w INTEGER NOT NULL, h INTEGER NOT NULL,                 -- block size in 16x16 tiles
    flips INTEGER NOT NULL,             -- attr & 0x60
    priority INTEGER NOT NULL,          -- word0 >> 13
    obj_index INTEGER NOT NULL,         -- index in the object list; a later entry is drawn on top
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words, ordinal));
CREATE TABLE sprite_snapshot_tile (
    game TEXT NOT NULL, ram_words TEXT NOT NULL, ordinal INTEGER NOT NULL,
    col INTEGER NOT NULL, row INTEGER NOT NULL,
    tile INTEGER NOT NULL,              -- absolute 16x16 tile: joins gfx_tile.tile and piece_tile.tile
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words, ordinal, row, col));
CREATE INDEX sprite_snapshot_tile_tile ON sprite_snapshot_tile (game, tile);
CREATE TABLE stage_snapshot (
    game TEXT NOT NULL,
    ram_words TEXT NOT NULL,            -- the palette line's 16 RAM words as hex
    stage_id INTEGER NOT NULL,          -- joins stage.stage_id
    frame INTEGER NOT NULL,             -- frame number from power-on (attract mode)
    layer_control INTEGER,              -- CPS-B layer control word at the capture
    layer TEXT NOT NULL,                -- scroll1 | scroll2 | scroll3
    line INTEGER NOT NULL,              -- the scroll palette line this content sat in
    pixels INTEGER NOT NULL,            -- opaque pixels of this layer drawn with this line
    ambiguous INTEGER NOT NULL,
    width INTEGER NOT NULL, height INTEGER NOT NULL, origin_x INTEGER NOT NULL, origin_y INTEGER NOT NULL,
    rows_z TEXT NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words));
CREATE TABLE stage_snapshot_palette (
    game TEXT NOT NULL, ram_words TEXT NOT NULL, palette_id INTEGER NOT NULL, line INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words, palette_id, line));
CREATE INDEX stage_snapshot_palette_pid ON stage_snapshot_palette (game, palette_id);
CREATE TABLE palette_sheet (
    game TEXT NOT NULL,
    sheet_id INTEGER NOT NULL,          -- the file's key: the first palette id of the group
    pretty TEXT, palmod_name TEXT, kind TEXT, owner TEXT, cpu_address INTEGER,
    ambiguous INTEGER NOT NULL,         -- 1 = several palettes share these census tiles (see palette_sheet_candidate)
    degenerate INTEGER NOT NULL,        -- 1 = at most 2 distinct colours (a fade step): matches anything mid-fade
    frames INTEGER, tile_count INTEGER, -- census totals: tile-frames drawn, distinct tiles
    width INTEGER, height INTEGER,
    rows TEXT,                          -- JSON list of hex rows: the sheet's pixel indices (not the game's layout)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, sheet_id));
CREATE TABLE palette_sheet_candidate (
    game TEXT NOT NULL, sheet_id INTEGER NOT NULL, palette_id INTEGER NOT NULL, pretty TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, sheet_id, palette_id));
CREATE TABLE palette_sheet_tile (
    game TEXT NOT NULL, sheet_id INTEGER NOT NULL, ordinal INTEGER NOT NULL, tile INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, sheet_id, ordinal));

-- where does palette X appear: one row per (palette, kind of place), measured snapshots only
CREATE VIEW palette_appearances AS
SELECT sp.game, sp.palette_id, p.pretty, 'sprite' AS kind,
       count(DISTINCT sp.ram_words) AS contents,
       group_concat(DISTINCT s.run_source) AS place,
       (SELECT count(*) FROM sprite_snapshot_tile t WHERE t.game = sp.game
          AND t.ram_words IN (SELECT ram_words FROM sprite_snapshot_palette x
                              WHERE x.game = sp.game AND x.palette_id = sp.palette_id)) AS amount,
       'tiles in its snapshots' AS amount_unit
FROM sprite_snapshot_palette sp
JOIN sprite_snapshot s ON s.game = sp.game AND s.ram_words = sp.ram_words
LEFT JOIN palette p ON p.game = sp.game AND p.id = sp.palette_id
GROUP BY sp.game, sp.palette_id
UNION ALL
SELECT tp.game, tp.palette_id, p.pretty, 'scroll layer' AS kind,
       count(DISTINCT tp.ram_words) AS contents,
       group_concat(DISTINCT coalesce(st.name, printf('stage 0x%02X', ss.stage_id)) || ' ' || ss.layer) AS place,
       sum(ss.pixels) AS amount, 'pixels' AS amount_unit
FROM stage_snapshot_palette tp
JOIN stage_snapshot ss ON ss.game = tp.game AND ss.ram_words = tp.ram_words
LEFT JOIN stage st ON st.game = ss.game AND st.stage_id = ss.stage_id
LEFT JOIN palette p ON p.game = tp.game AND p.id = tp.palette_id
GROUP BY tp.game, tp.palette_id;

-- one row per palette with any snapshot: sprite / scroll layer / both
CREATE VIEW palette_seen AS
SELECT game, palette_id, max(pretty) AS pretty,
       CASE WHEN count(DISTINCT kind) = 2 THEN 'both' ELSE max(kind) END AS kind,
       sum(CASE WHEN kind = 'sprite' THEN contents END) AS sprite_contents,
       sum(CASE WHEN kind = 'scroll layer' THEN contents END) AS scroll_contents
FROM palette_appearances GROUP BY game, palette_id;

-- drawn on a background line and never in the sprite census (palette_usage_measured): the file's own scroll_only
-- list, recomputed by join (known.py checks the two agree)
CREATE VIEW scroll_only_palettes AS
SELECT DISTINCT tp.game, tp.palette_id, p.pretty
FROM stage_snapshot_palette tp
LEFT JOIN palette p ON p.game = tp.game AND p.id = tp.palette_id
WHERE NOT EXISTS (SELECT 1 FROM palette_usage_measured m WHERE m.game = tp.game AND m.palette_id = tp.palette_id);
"""
TABLES = ("stage", "sprite_snapshot", "sprite_snapshot_palette", "sprite_snapshot_entry", "sprite_snapshot_tile",
          "stage_snapshot", "stage_snapshot_palette", "palette_sheet", "palette_sheet_candidate", "palette_sheet_tile")

ENTRY_FIELDS = ("x", "y", "tile", "w", "h", "flips", "priority", "index")
_SECTION = re.compile(r"^!! 9b\..*?(?=^!! )", re.S | re.M)
_ROW = re.compile(r"^\|`0x([0-9A-Fa-f]{2})` \|([^|]*)\|\s*$", re.M)
_UNREACHED = re.compile(r"<<ev OPEN>> Stages ((?:`0x[0-9A-Fa-f]{2}`(?:, | and )?)+) are not reached")


def stages(body: str) -> list[tuple[int, str | None, int, str | None]]:
    """(id, name, reached, note) from section 9b: the measured table, then the [OPEN] line's unreached ids."""
    m = _SECTION.search(body)
    if not m:
        return []
    sec = m.group(0)
    out = []
    for hx, cell in _ROW.findall(sec):
        name, _, note = cell.strip().partition(" (")
        name, _, tail = name.partition(" — ")
        note = ("(" + note) if note else None
        if tail:
            note = (note + " — " if note else "") + tail
        out.append((int(hx, 16), name.strip(), 1, note))
    u = _UNREACHED.search(sec)
    if u:
        out += [(int(h, 16), None, 0, None) for h in re.findall(r"`0x([0-9A-Fa-f]{2})`", u.group(1))]
    return out


@builder("screen", SCHEMA, TABLES, order=25)
def build(conn, pack, ctx):
    from cps2.sprites import block_tiles
    g = pack.id

    src = pack.opt("stage.names_source")
    if src:
        row = conn.execute("SELECT body FROM tiddler WHERE path = ?", (src,)).fetchone()
        if row:
            insert(conn, "stage", [{"game": g, "stage_id": i, "name": n, "reached": r, "note": note,
                                    "evidence": "MEASURED" if r else "OPEN", "source_path": src}
                                   for i, n, r, note in stages(row[0])])

    src = "games/%s/palette-snapshots.json" % g
    doc = ctx.doc(src)
    if doc:
        snaps, pals, ents, tiles = [], [], [], []
        for s in doc["snapshots"]:
            w, f = s["ram_words"], s["from"]
            base = {"game": g, "ram_words": w}
            snaps.append({**base, "ambiguous": int(s["ambiguous"]), "width": s["width"], "height": s["height"],
                          "origin_x": s["origin"][0], "origin_y": s["origin"][1], "offscreen": int(s["offscreen"]),
                          "run": f.get("run"), "run_source": f.get("source"), "frame": f.get("frame"),
                          "half": f.get("half"), "mode_words": f.get("mode_words"),
                          "obj_offset_x": (f.get("obj_offset") or [None, None])[0],
                          "obj_offset_y": (f.get("obj_offset") or [None, None])[1], "tile_area": f.get("tile_area"),
                          "rows_z": s["rows_z"], "evidence": "MEASURED", "source_path": src})
            pals += [{**base, "palette_id": m["id"], "line": m["line"], "evidence": "MEASURED", "source_path": src}
                     for m in s["rom_palettes"]]
            for k, e in enumerate(s["entries"]):
                d = dict(zip(ENTRY_FIELDS, e))
                ents.append({**base, "ordinal": k, "x": d["x"], "y": d["y"], "tile": d["tile"], "w": d["w"],
                             "h": d["h"], "flips": d["flips"], "priority": d["priority"], "obj_index": d["index"],
                             "evidence": "MEASURED", "source_path": src})
                bt = block_tiles(d["tile"], d["w"], d["h"])
                tiles += [{**base, "ordinal": k, "col": c, "row": r, "tile": bt[r * d["w"] + c],
                           "evidence": "MEASURED", "source_path": src} for r in range(d["h"]) for c in range(d["w"])]
        insert(conn, "sprite_snapshot", snaps)
        insert(conn, "sprite_snapshot_palette", pals)
        insert(conn, "sprite_snapshot_entry", ents)
        insert(conn, "sprite_snapshot_tile", tiles)

    src = "games/%s/stage-snapshots.json" % g
    doc = ctx.doc(src)
    if doc:
        snaps, pals = [], []
        for s in doc["snapshots"]:
            w, f = s["ram_words"], s["from"]
            snaps.append({"game": g, "ram_words": w, "stage_id": int(f["stage"], 16), "frame": f["frame"],
                          "layer_control": hexint(f.get("layer_control")), "layer": f["layer"], "line": f["line"],
                          "pixels": f["pixels"], "ambiguous": int(s["ambiguous"]), "width": s["width"],
                          "height": s["height"], "origin_x": s["origin"][0], "origin_y": s["origin"][1],
                          "rows_z": s["rows_z"], "evidence": "MEASURED", "source_path": src})
            pals += [{"game": g, "ram_words": w, "palette_id": m["id"], "line": m["line"], "evidence": "MEASURED",
                      "source_path": src} for m in s["rom_palettes"]]
        insert(conn, "stage_snapshot", snaps)
        insert(conn, "stage_snapshot_palette", pals)

    src = "games/%s/palette-sheets.json" % g
    doc = ctx.doc(src)
    if doc:
        sheets, cands, tiles = [], [], []
        for sid, s in doc["sheets"].items():
            sheets.append({"game": g, "sheet_id": int(sid), "pretty": s.get("pretty"),
                           "palmod_name": s.get("palmod_name"), "kind": s.get("kind"), "owner": s.get("owner"),
                           "cpu_address": hexint(s.get("cpu_address")), "ambiguous": int(s["ambiguous"]),
                           "degenerate": int(s["degenerate"]), "frames": s.get("frames"),
                           "tile_count": s.get("tile_count"), "width": s.get("width"), "height": s.get("height"),
                           "rows": json.dumps(s.get("rows")), "evidence": "MEASURED", "source_path": src})
            cands += [{"game": g, "sheet_id": int(sid), "palette_id": c["id"], "pretty": c.get("pretty"),
                       "evidence": "MEASURED", "source_path": src} for c in s.get("candidates", [])]
            tiles += [{"game": g, "sheet_id": int(sid), "ordinal": k, "tile": int(t, 16), "evidence": "MEASURED",
                       "source_path": src} for k, t in enumerate(s.get("tiles_shown", []))]
        insert(conn, "palette_sheet", sheets)
        insert(conn, "palette_sheet_candidate", cands)
        insert(conn, "palette_sheet_tile", tiles)

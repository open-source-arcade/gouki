"""Palettes: the ROM's named palettes, what play measured them drawn on, and the census contents that are them.

  palette                 games/<id>/palettes.json            ROM lines, PalMod-named (SOURCE) or unnamed (ROM)
  palette_usage_measured  games/<id>/palette-usage-measured.json  per palette: line, ambiguity, totals [MEASURED]
  palette_tile            the same file's per-palette tiles: frames each tile was drawn with it [MEASURED]
  palette_usage_meta      games/<id>/palette-usage.json per_palette (BY METADATA: owner's body palette, not measured)
  palette_usage_character games/<id>/palette-usage.json per_character
  content                 games/<id>/piece-palettes.json contents: a palette slot's 16 RAM words as drawn [MEASURED]
  content_palette         content -> every ROM palette whose colours it matches (several = ambiguous)

A CONTENT IS KEYED BY ITS RAM WORDS. The number piece-palettes.json gives it (`doc_number`) is that file's own
numbering, and a census run's P numbers restart every run; neither is a key.
"""
import json

from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE palette (
    game TEXT NOT NULL, id INTEGER NOT NULL, source TEXT, palmod_name TEXT, grp TEXT, array TEXT, owner TEXT,
    button TEXT, kind TEXT, subject TEXT, stage_code TEXT, pretty TEXT,
    file_offset INTEGER, cpu_address INTEGER, colors INTEGER, words TEXT, sprite_set TEXT,
    run INTEGER, between_names TEXT,                        -- unnamed lines only: run number and the named neighbours (JSON)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, id));
CREATE INDEX palette_cpu ON palette (game, cpu_address);
CREATE TABLE palette_usage_measured (
    game TEXT NOT NULL, palette_id INTEGER NOT NULL, line INTEGER, ambiguous INTEGER, tile_count INTEGER,
    frames INTEGER, pixels_by_word TEXT, order_by_use TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, palette_id));
CREATE TABLE palette_tile (
    game TEXT NOT NULL, palette_id INTEGER NOT NULL, tile INTEGER NOT NULL, frames INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, palette_id, tile));
CREATE INDEX palette_tile_tile ON palette_tile (game, tile);
CREATE TABLE palette_usage_meta (
    game TEXT NOT NULL, palette_id INTEGER NOT NULL, basis TEXT, owner TEXT, button TEXT, tiles INTEGER,
    animations INTEGER, pixels_by_word TEXT, order_by_use TEXT, share_by_word TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, palette_id));
CREATE TABLE palette_usage_character (
    game TEXT NOT NULL, name TEXT NOT NULL, tiles INTEGER, animations INTEGER, pixels_by_word TEXT,
    order_by_use TEXT, share_by_word TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, name));
CREATE TABLE content (
    game TEXT NOT NULL, ram_words TEXT NOT NULL, doc_number INTEGER, rom_matches INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words));
CREATE TABLE content_palette (
    game TEXT NOT NULL, ram_words TEXT NOT NULL, palette_id INTEGER NOT NULL,
    lines_matched INTEGER NOT NULL,      -- how many of the palette's 16-colour lines this content equals (usually 1)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, ram_words, palette_id));
CREATE INDEX content_palette_pid ON content_palette (game, palette_id);
"""
TABLES = ("palette", "palette_usage_measured", "palette_tile", "palette_usage_meta", "palette_usage_character",
          "content", "content_palette")


def _j(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


@builder("palettes", SCHEMA, TABLES, order=20)
def build(conn, pack, ctx):
    g = pack.id
    src = "games/%s/palettes.json" % g
    doc = ctx.doc(src)
    if doc:
        insert(conn, "palette", [{
            "game": g, "id": p["id"], "source": p.get("source"), "palmod_name": p.get("palmod_name"),
            "grp": p.get("group"), "array": p.get("array"), "owner": p.get("owner"), "button": p.get("button"),
            "kind": p.get("kind"), "subject": p.get("subject"), "stage_code": p.get("stage_code"),
            "pretty": p.get("pretty"), "file_offset": hexint(p.get("file_offset")),
            "cpu_address": hexint(p.get("cpu_address")), "colors": p.get("colors"), "words": p.get("words"),
            "sprite_set": p.get("sprite_set"), "run": p.get("run"), "between_names": _j(p.get("between")),
            "evidence": "SOURCE" if p.get("source") == "palmod" else "ROM", "source_path": src}
            for p in doc["palettes"]])

    src = "games/%s/piece-palettes.json" % g
    pp = ctx.doc(src)
    if pp:
        rows, links = [], []
        for n, c in pp["contents"].items():
            rows.append({"game": g, "ram_words": c["ram_words"], "doc_number": int(n),
                         "rom_matches": len(c["rom_palette_ids"]), "evidence": "MEASURED", "source_path": src})
            ids = c["rom_palette_ids"]
            links += [{"game": g, "ram_words": c["ram_words"], "palette_id": pid, "lines_matched": ids.count(pid),
                       "evidence": "MEASURED", "source_path": src} for pid in dict.fromkeys(ids)]
        insert(conn, "content", rows)
        insert(conn, "content_palette", links)

    src = "games/%s/palette-usage-measured.json" % g
    m = ctx.doc(src)
    if m:
        rows, tiles = [], []
        for pid, e in m["per_palette"].items():
            rows.append({"game": g, "palette_id": int(pid), "line": e.get("line"),
                         "ambiguous": None if e.get("ambiguous") is None else int(e["ambiguous"]),
                         "tile_count": e.get("tile_count"), "frames": e.get("frames"),
                         "pixels_by_word": _j(e.get("pixels_by_word")), "order_by_use": _j(e.get("order_by_use")),
                         "evidence": "MEASURED", "source_path": src})
            tiles += [{"game": g, "palette_id": int(pid), "tile": int(t, 16), "frames": n, "evidence": "MEASURED",
                       "source_path": src} for t, n in e.get("tiles", {}).items()]
        insert(conn, "palette_usage_measured", rows)
        insert(conn, "palette_tile", tiles)

    src = "games/%s/palette-usage.json" % g
    u = ctx.doc(src)
    if u:
        insert(conn, "palette_usage_meta", [{
            "game": g, "palette_id": int(pid), "basis": e.get("basis"), "owner": e.get("owner"),
            "button": e.get("button"), "tiles": e.get("tiles"), "animations": e.get("animations"),
            "pixels_by_word": _j(e.get("pixels_by_word")), "order_by_use": _j(e.get("order_by_use")),
            "share_by_word": _j(e.get("share_by_word")), "evidence": "ROM", "source_path": src}
            for pid, e in u.get("per_palette", {}).items()])
        insert(conn, "palette_usage_character", [{
            "game": g, "name": name, "tiles": e.get("tiles"), "animations": e.get("animations"),
            "pixels_by_word": _j(e.get("pixels_by_word")), "order_by_use": _j(e.get("order_by_use")),
            "share_by_word": _j(e.get("share_by_word")), "evidence": "ROM", "source_path": src}
            for name, e in u.get("per_character", {}).items()])

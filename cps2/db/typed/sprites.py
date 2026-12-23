"""Sprites: animations, their frames, the ROM sprite lists the frames point at, each list's pieces in list order,
and which palette content each piece was measured drawn with.

  animation          games/<id>/anims.json  (char_id, table, index) -> address, how it ends      [ROM]
  frame              its frames in play order: record, duration, sprite list, tiles_ok           [ROM]
  sprite_list        one row per list address (the addresses the animation frames point at); piece_count from
                     the export; tile_total and rom_piece_count read from the ROM -- NULL when no ROM image
  piece              each list's pieces IN LIST ORDER (ordinal 0 = first entry): tile, w, h, x, y -- DECODED FROM
                     THE ROM BYTES (cps2/sprites.py decode_sprite_list, the pack's [sprite_list] layout) when the
                     ROM is here; the export's copy is then only checked against it (a disagreement is a reported
                     problem). Without the ROM, the export's pieces.                                  [ROM]
  piece_tile         every 16x16 GFX tile each piece draws: (col, row) in the piece, and the ABSOLUTE tile number
                     (the character's graphics page + the CPS2 block layout) -- join gfx_tile on it for pixels.
  piece_palette_obs  games/<id>/piece-palettes.json: per list, per observation, per piece: the content (by ram
                     words; NULL = that piece was not drawn on those frames), flip bits, frames      [MEASURED]

PORTED CHARACTERS (games/<id>/anims-<hack>-ports.json, hacks/vsavjx/tools/port_anim_export.py) go into the same
animation / frame / sprite_list / piece tables under the TARGET game, with char_id = the slot the hack gives them,
`hack` set, and every address in the hack's RUNTIME space (donor address + mirror, e.g. 0xA00000 for vsavjx), so a
ported list never shares a key with a stock one; donor_game / donor_addr keep the donor ROM's address. Pieces are
decoded from the DONOR's ROM with the donor pack's [sprite_list] layout, and only for blocks whose header word is
that layout (0x0000 / 0x0002); other blocks have piece_count NULL and no pieces. A row reached by several ports
(shared donor rows) gives each of them its animations; the list itself is one row, char_id NULL when shared. No
piece_tile rows for ports: their tiles are in the donor's tile space, and joining them against this game's
gfx_tile would hand back another character's pixels.
"""
from cps2 import image as cps2_image
from cps2.gamepack import load_pack
from cps2.sprites import block_tiles, decode_sprite_list, layout_from_pack

from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE animation (
    id INTEGER PRIMARY KEY, game TEXT NOT NULL, char_id INTEGER NOT NULL, tbl TEXT NOT NULL, idx INTEGER NOT NULL,
    addr INTEGER, ends TEXT, frame_count INTEGER NOT NULL,
    hack TEXT,                          -- NULL for the stock game; 'vsavjx' for a ported character (addr is then the
                                        -- runtime address in the hack's donor mirror)
    donor_game TEXT, donor_addr INTEGER,  -- a port's record in the DONOR's ROM (addr = donor_addr + mirror); NULL stock
    evidence TEXT NOT NULL, source_path TEXT NOT NULL);
CREATE INDEX animation_key ON animation (game, char_id, tbl, idx);
CREATE TABLE frame (
    anim INTEGER NOT NULL, ordinal INTEGER NOT NULL, game TEXT NOT NULL, record INTEGER, duration INTEGER,
    sprite_list INTEGER, tiles_ok INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (anim, ordinal));
CREATE INDEX frame_list ON frame (game, sprite_list);
CREATE TABLE sprite_list (
    game TEXT NOT NULL, addr INTEGER NOT NULL,
    char_id INTEGER,                    -- NULL when the list is reached by more than one ported character
    piece_count INTEGER,                -- NULL when the block is not the sprite-list layout (block_header)
    tile_sum INTEGER,                   -- sum of w*h over the exported pieces; NULL with piece_count
    tile_total INTEGER,                 -- the list's own u16 checksum, read from ROM; NULL when no ROM image
    rom_piece_count INTEGER,            -- u8 last-index + 1, read from ROM; NULL when no ROM image
    tiles_ok INTEGER,
    block_header INTEGER,               -- u16 at +0x00, read from ROM: 0x0000/0x0002 = this layout; NULL when no ROM image
    hack TEXT, donor_game TEXT, donor_addr INTEGER,   -- as in animation: a port's list, at donor_addr in the donor ROM
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, addr));
CREATE TABLE piece (
    game TEXT NOT NULL, list INTEGER NOT NULL, ordinal INTEGER NOT NULL, tile INTEGER NOT NULL, w INTEGER NOT NULL,
    h INTEGER NOT NULL, x INTEGER, y INTEGER,            -- x, y NULL when the list has no arrangement pointer
    ctrl INTEGER NOT NULL,              -- 0x20 flip X, 0x40 flip Y, 0x1F palette line (cps2/sprites.py CTRL BYTE)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, list, ordinal));
CREATE TABLE piece_tile (
    game TEXT NOT NULL, list INTEGER NOT NULL, ordinal INTEGER NOT NULL, col INTEGER NOT NULL, row INTEGER NOT NULL,
    tile INTEGER NOT NULL,              -- absolute: page + (base & ~0xF) + ((base + col) & 0xF) + 0x10 * row
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, list, ordinal, row, col));
CREATE INDEX piece_tile_tile ON piece_tile (game, tile);
CREATE TABLE piece_palette_obs (
    game TEXT NOT NULL, list INTEGER NOT NULL, obs INTEGER NOT NULL, ordinal INTEGER NOT NULL, char_id INTEGER,
    ram_words TEXT,                     -- the content drawn; NULL when this piece was not drawn in this observation
    flip INTEGER, frames INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, list, obs, ordinal));
CREATE INDEX piece_palette_obs_words ON piece_palette_obs (game, ram_words);
-- Pieces in DRAW order: list ordinal ascending, each later piece drawn OVER the earlier ones. [MEASURED] the later
-- entry is on top (probes/nbneo/obj-draw-order.lua + tools/obj_draw_order.py; cps2/sprites.py compose on_top="later").
CREATE VIEW piece_draw AS
    SELECT game, list, ordinal AS draw_order, tile, w, h, x, y, ctrl,
           ordinal = (SELECT max(q.ordinal) FROM piece q WHERE q.game = piece.game AND q.list = piece.list) AS topmost,
           evidence, source_path
    FROM piece ORDER BY game, list, ordinal;
"""
TABLES = ("animation", "frame", "sprite_list", "piece", "piece_tile", "piece_palette_obs")


def _rom(pack, ctx):
    """the data view (sprite lists are read through address registers), or None -- then the ROM columns are NULL."""
    try:
        return cps2_image.load(pack, "data"), layout_from_pack(pack)
    except Exception as e:                          # no ROM zip / no MBD on this machine / no [sprite_list]
        ctx.notes.append("%s: sprite_list ROM columns left NULL (%s: %s)" % (pack.id, type(e).__name__, e))
        return None, None


@builder("sprites", SCHEMA, TABLES, order=30)
def build(conn, pack, ctx):
    g = pack.id
    src = "games/%s/anims.json" % g
    anims = ctx.doc(src)
    if anims:
        rom, lay = _rom(pack, ctx)
        lists, frames, pieces = {}, [], []
        cur = conn.cursor()
        for name, c in anims["characters"].items():
            for a in c["animations"]:
                cur.execute("INSERT INTO animation (game, char_id, tbl, idx, addr, ends, frame_count, evidence, "
                            "source_path) VALUES (?,?,?,?,?,?,?,?,?)",
                            (g, c["char_id"], a["table"], a["index"], hexint(a.get("addr")), a.get("ends"),
                             len(a["frames"]), "ROM", src))
                aid = cur.lastrowid
                for k, f in enumerate(a["frames"]):
                    sl = hexint(f.get("sprite_list"))
                    frames.append({"anim": aid, "ordinal": k, "game": g, "record": hexint(f.get("record")),
                                   "duration": f.get("duration"), "sprite_list": sl,
                                   "tiles_ok": None if f.get("tiles_ok") is None else int(f["tiles_ok"]),
                                   "evidence": "ROM", "source_path": src})
                    if sl is None:
                        continue
                    ps = [tuple(p) for p in f.get("pieces", [])]
                    if sl in lists:
                        if lists[sl][1] != ps:
                            ctx.problems.append("%s: sprite list 0x%06X has different pieces in two frames" % (src, sl))
                        continue
                    lists[sl] = (c["char_id"], ps, f.get("tiles_ok"), hexint(c.get("page")))
        insert(conn, "frame", frames)
        lrows, tiles = [], []
        if rom is not None:
            u8 = rom.__getitem__
            u16 = lambda a: int.from_bytes(rom[a:a + 2], "big")
            u32 = lambda a: int.from_bytes(rom[a:a + 4], "big")
        for sl, (cid, ps, ok, page) in lists.items():
            total = rom_n = None
            if rom is not None:
                total = u16(sl + lay.tile_total)
                rom_n = rom[sl + lay.last_index] + 1
                decoded, _ok = decode_sprite_list(u8, u16, u32, sl, lay)
                from_rom = [(p.tile, p.w, p.h, p.x, p.y, p.ctrl) for p in decoded]
                if from_rom != ps:
                    ctx.problems.append("%s: sprite list 0x%06X -- the export's pieces differ from the ROM's" % (src, sl))
                ps = from_rom
            lrows.append({"game": g, "addr": sl, "char_id": cid, "piece_count": len(ps),
                          "tile_sum": sum(p[1] * p[2] for p in ps), "tile_total": total, "rom_piece_count": rom_n,
                          "tiles_ok": None if ok is None else int(ok),
                          "block_header": None if rom is None else u16(sl), "hack": None, "donor_game": None,
                          "donor_addr": None, "evidence": "ROM", "source_path": src})
            pieces += [{"game": g, "list": sl, "ordinal": i, "tile": p[0], "w": p[1], "h": p[2], "x": p[3],
                        "y": p[4], "ctrl": p[5], "evidence": "ROM", "source_path": src} for i, p in enumerate(ps)]
            if page is not None:
                for i, p in enumerate(ps):
                    for k, t in enumerate(block_tiles(p[0], p[1], p[2])):
                        tiles.append((g, sl, i, k % p[1], k // p[1], page + t, "ROM", src))
        if rom is not None:
            differ = sum(1 for p in ctx.problems if "the export's pieces differ from the ROM's" in p and src in p)
            ctx.notes.append("%s: pieces decoded from the ROM for %d sprite lists; the export differs on %d"
                             % (g, len(lists), differ))
        insert(conn, "sprite_list", lrows)
        insert(conn, "piece", pieces)
        conn.executemany("INSERT INTO piece_tile VALUES (?,?,?,?,?,?,?,?)", tiles)

    for path, doc in ctx.docs("games/%s/anims-%%-ports.json" % g):
        _ports(conn, g, path, doc, ctx)

    src = "games/%s/piece-palettes.json" % g
    pp = ctx.doc(src)
    if pp:
        words = {n: w for n, w in conn.execute("SELECT doc_number, ram_words FROM content WHERE game = ?", (g,))}
        rows = []
        for sl, e in pp["lists"].items():
            for k, ob in enumerate(e["observations"]):
                for i, (cn, fl) in enumerate(zip(ob["contents"], ob["flips"])):
                    rows.append({"game": g, "list": hexint(sl), "obs": k, "ordinal": i, "char_id": e.get("char_id"),
                                 "ram_words": None if cn is None else words[cn], "flip": fl, "frames": ob["frames"],
                                 "evidence": "MEASURED", "source_path": src})
        insert(conn, "piece_palette_obs", rows)


def _ports(conn, g, src, doc, ctx):
    """a hack's ported characters (see the module docstring): runtime addresses = donor address + mirror."""
    hack, donor, mirror = doc["hack"], doc["donor"], hexint(doc["mirror"])
    try:
        dpack = load_pack(donor, ctx.root)
        rom, lay = cps2_image.load(dpack, "data"), layout_from_pack(dpack)
    except Exception as e:                          # no donor ROM here: the ROM columns stay NULL, pieces from the export
        ctx.notes.append("%s: %s ROM columns left NULL (%s: %s)" % (src, donor, type(e).__name__, e))
        rom = lay = None
    if rom is not None:
        u8 = rom.__getitem__
        u16 = lambda a: int.from_bytes(rom[a:a + 2], "big")
        u32 = lambda a: int.from_bytes(rom[a:a + 4], "big")
    cur, frames = conn.cursor(), []
    for name, c in doc["characters"].items():
        for a in c["animations"]:
            d = hexint(a["addr"])
            cur.execute("INSERT INTO animation (game, char_id, tbl, idx, addr, ends, frame_count, hack, donor_game, "
                        "donor_addr, evidence, source_path) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (g, c["char_id"], a["table"], a["index"], d + mirror, a["ends"], len(a["frames"]), hack,
                         donor, d, "ROM", src))
            aid = cur.lastrowid
            for k, f in enumerate(a["frames"]):
                sl = hexint(f["sprite_list"])
                frames.append({"anim": aid, "ordinal": k, "game": g, "record": hexint(f["record"]) + mirror,
                               "duration": f["duration"], "sprite_list": sl + mirror,
                               "tiles_ok": None if doc["lists"][f["sprite_list"]]["tiles_ok"] is None
                               else int(doc["lists"][f["sprite_list"]]["tiles_ok"]),
                               "evidence": "ROM", "source_path": src})
    insert(conn, "frame", frames)
    lrows, pieces, differ = [], [], 0
    for key, e in doc["lists"].items():
        sl = hexint(key)
        ps = None if e["pieces"] is None else [tuple(p) for p in e["pieces"]]
        header = total = rom_n = None
        if rom is not None:
            header = u16(sl)
            if (ps is None) != (header not in (0x0000, 0x0002)):
                ctx.problems.append("%s: list 0x%06X -- header 0x%04X but the export %s pieces"
                                    % (src, sl, header, "has no" if ps is None else "has"))
            if ps is not None:
                total, rom_n = u16(sl + lay.tile_total), rom[sl + lay.last_index] + 1
                from_rom = [(p.tile, p.w, p.h, p.x, p.y, p.ctrl) for p in decode_sprite_list(u8, u16, u32, sl, lay)[0]]
                if from_rom != ps:
                    differ += 1
                    ctx.problems.append("%s: sprite list 0x%06X -- the export's pieces differ from %s's ROM"
                                        % (src, sl, donor))
                ps = from_rom
        ids = e["char_ids"]
        lrows.append({"game": g, "addr": sl + mirror, "char_id": ids[0] if len(ids) == 1 else None,
                      "piece_count": None if ps is None else len(ps),
                      "tile_sum": None if ps is None else sum(p[1] * p[2] for p in ps),
                      "tile_total": total, "rom_piece_count": rom_n,
                      "tiles_ok": None if e["tiles_ok"] is None else int(e["tiles_ok"]), "block_header": header,
                      "hack": hack, "donor_game": donor, "donor_addr": sl, "evidence": "ROM", "source_path": src})
        pieces += [{"game": g, "list": sl + mirror, "ordinal": i, "tile": p[0], "w": p[1], "h": p[2], "x": p[3],
                    "y": p[4], "ctrl": p[5], "evidence": "ROM", "source_path": src} for i, p in enumerate(ps or [])]
    if rom is not None:
        ctx.notes.append("%s: %s ported lists' pieces decoded from %s's ROM; the export differs on %d"
                         % (g, len(doc["lists"]), donor, differ))
    insert(conn, "sprite_list", lrows)
    insert(conn, "piece", pieces)

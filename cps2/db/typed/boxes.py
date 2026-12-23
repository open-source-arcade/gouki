"""Collision boxes per animation frame: hurt boxes, push box, attack box, and the attack box's 32-byte record (box and
damage bytes) -- from games/<id>/move-boxes.json (tools/move_boxes.py, decoded from the ROM through cps2/boxes.py).

  frame_box     one row per frame RECORD (join frame.record, with the animation's char_id): the s16 hurt-set index
                at record +0x08, the four ids it resolves to (hurt 0/1/2 and push; 0 = absent) and the u8 attack-box
                id at record +0x0A (0 = no attack box). `resolver` says which directory: 'player' (char id) or
                'projectile' (the object's +0x9C).                                                        [ROM]
  hurt_box      every hurt / push box a frame resolves to: kind 'hurt0' | 'hurt1' | 'hurt2' | 'push', the id, the
                ROM address, and the box: x offset, y offset, x radius, y radius (centre + radii, pixels; the x
                offset is negated when the owner faces right -- 0x019172).                               [ROM]
  attack_box    every attack record a frame resolves to: its box (same form), the two damage bytes as stored and
                decoded (level = byte & 0x1F, the damage-table row; flags = byte & 0xE0), the hit tag (+0x10), and
                all 32 bytes raw -- the bytes whose meaning is not established are only in `raw`.         [ROM]
  damage_level  the damage table: (level, column) -> damage. Columns 16..31 are the level itself; the column the
                game uses is the attacker's +0x3B3 (or column 0 when the byte's bit 5 is set). Which column is in
                force during play is not in the ROM tables -- OPEN.                                     [ROM]
  move_box      VIEW: animation -> frame -> frame_box -> attack_box, the join a query wants ("which box, how much
                damage, on which frame of which move").

Names follow the ROM reading only: `red` / `white` are phobos's and MBD's words for record +0x08 / +0x09 (wiki "MBD
VSAV Reversing Notes -- Cross-Checked"); the ROM shows +0x08's damage lowering both +0x50 and +0x52 and +0x09's only
+0x52 (0x018AC0 / 0x018AC8). Without the move-boxes file a game gets no rows -- absence, never zeros.
"""
from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE frame_box (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, record INTEGER NOT NULL,
    resolver TEXT NOT NULL,             -- 'player' (char-id directories) | 'projectile' (+0x9C directories)
    hurt_set INTEGER NOT NULL,          -- s16 at record +0x08; 0 = the hit test refuses this frame (0x018078)
    hurt0 INTEGER NOT NULL, hurt1 INTEGER NOT NULL, hurt2 INTEGER NOT NULL,   -- hurt-box ids, 0 = absent
    push INTEGER NOT NULL,              -- push-box id (+0x97)
    attack_id INTEGER NOT NULL,         -- u8 at record +0x0A; 0 = no attack box
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, record));
CREATE INDEX frame_box_attack ON frame_box (game, char_id, resolver, attack_id);
CREATE TABLE hurt_box (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, resolver TEXT NOT NULL,
    kind TEXT NOT NULL,                 -- hurt0 | hurt1 | hurt2 | push
    box_id INTEGER NOT NULL, addr INTEGER NOT NULL,
    x INTEGER NOT NULL, y INTEGER NOT NULL,   -- s16 centre offset (x negated when the owner faces right)
    rx INTEGER NOT NULL, ry INTEGER NOT NULL, -- u16 radii: the box is 2*rx by 2*ry
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, resolver, kind, box_id));
CREATE TABLE attack_box (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, resolver TEXT NOT NULL,
    box_id INTEGER NOT NULL, addr INTEGER NOT NULL,
    x INTEGER NOT NULL, y INTEGER NOT NULL, rx INTEGER NOT NULL, ry INTEGER NOT NULL,
    red_byte INTEGER NOT NULL,          -- record +0x08 as stored
    red_level INTEGER NOT NULL,         -- & 0x1F: damage-table row (0x018B8E); = damage at columns 16..31
    red_flags INTEGER NOT NULL,         -- & 0xE0: bit 5 = column 0 (0x018B96); bit 7 tested at 0x018ACC (OPEN)
    white_byte INTEGER NOT NULL, white_level INTEGER NOT NULL, white_flags INTEGER NOT NULL,   -- +0x09, same decode
    tag INTEGER NOT NULL,               -- +0x10: hit tag, vs the defender's +0x6C[attacker +0x70] (0x0180B8, 0x01827C)
    raw TEXT NOT NULL,                  -- all 32 bytes, hex
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, resolver, box_id));
CREATE TABLE damage_level (
    game TEXT NOT NULL, level INTEGER NOT NULL, col INTEGER NOT NULL, damage INTEGER NOT NULL,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, level, col));
CREATE VIEW move_box AS
    SELECT a.game, a.char_id, a.tbl, a.idx, a.addr AS anim_addr, f.ordinal, f.record, f.duration,
           b.resolver, b.hurt_set, b.hurt0, b.hurt1, b.hurt2, b.push, b.attack_id,
           x.x, x.y, x.rx, x.ry, x.red_level, x.white_level, x.red_flags, x.white_flags, x.tag
    FROM animation a JOIN frame f ON f.anim = a.id
    JOIN frame_box b ON b.game = a.game AND b.char_id = a.char_id AND b.record = f.record
    LEFT JOIN attack_box x ON x.game = b.game AND x.char_id = b.char_id AND x.resolver = b.resolver
                          AND x.box_id = b.attack_id
    WHERE a.hack IS NULL;
"""
TABLES = ("frame_box", "hurt_box", "attack_box", "damage_level")


@builder("boxes", SCHEMA, TABLES, order=35)
def build(conn, pack, ctx):
    g = pack.id
    src = "games/%s/move-boxes.json" % g
    doc = ctx.doc(src)
    if not doc:
        return
    fb, hb, ab = [], [], []
    for name, c in doc["characters"].items():
        cid = c["char_id"]
        for rec, (res, hs, aid) in c["records"].items():
            ids = c["schemes"][res][str(hs)]
            fb.append({"game": g, "char_id": cid, "record": hexint(rec), "resolver": res, "hurt_set": hs,
                       "hurt0": ids[0], "hurt1": ids[1], "hurt2": ids[2], "push": ids[3], "attack_id": aid,
                       "evidence": "ROM", "source_path": src})
        for res, kinds in c["hurt_boxes"].items():
            t = c["tables"][res]
            for k, bxs in kinds.items():
                base = hexint(t["push"] if k == "push" else t["hurt"][int(k)])
                for bid, (x, y, rx, ry) in bxs.items():
                    hb.append({"game": g, "char_id": cid, "resolver": res, "kind": "push" if k == "push" else "hurt" + k,
                               "box_id": int(bid), "addr": base + 8 * int(bid), "x": x, "y": y, "rx": rx, "ry": ry,
                               "evidence": "ROM", "source_path": src})
        for res, recs in c["attack_boxes"].items():
            for bid, r in recs.items():
                x, y, rx, ry = r["box"]
                ab.append({"game": g, "char_id": cid, "resolver": res, "box_id": int(bid), "addr": hexint(r["addr"]),
                           "x": x, "y": y, "rx": rx, "ry": ry,
                           "red_byte": r["red"], "red_level": r["red"] & 0x1F, "red_flags": r["red"] & 0xE0,
                           "white_byte": r["white"], "white_level": r["white"] & 0x1F, "white_flags": r["white"] & 0xE0,
                           "tag": r["tag"], "raw": r["raw"], "evidence": "ROM", "source_path": src})
    insert(conn, "frame_box", fb)
    insert(conn, "hurt_box", hb)
    insert(conn, "attack_box", ab)
    insert(conn, "damage_level", [{"game": g, "level": lv, "col": col, "damage": d, "evidence": "ROM",
                                   "source_path": src}
                                  for lv, row in enumerate(doc["damage_table"]["rows"]) for col, d in enumerate(row)])

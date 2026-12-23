"""Known answers and layer-1-vs-layer-2 counts, per game. VSAV is the control: a database that cannot reproduce
these must not be trusted for anything else.

The counts are taken from LAYER 1 with SQLite's own JSON functions (json_each over the stored documents), sharing
no code with the Python builders that filled layer 2 -- two independent readings of the same file must agree.
"""
from __future__ import annotations

import json
import re


def _one(conn, q, *a):
    r = conn.execute(q, a).fetchone()
    return r[0] if r else None


def crash_counts(conn, g: str) -> list[str]:
    """kept crash captures (cps2/db/typed/crashes.py): every table vs the capture files, read with json_each."""
    bad = []

    def same(label, typed, direct):
        if direct is not None and typed != direct:
            bad.append("%s count: %s -- layer 2 has %s, layer 1 says %s" % (g, label, typed, direct))
    p = "games/%s/crashes/%%/capture.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path LIKE ?", p):
        same("crash", _one(conn, "SELECT count(*) FROM crash WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc WHERE path LIKE ? AND json_extract(json, '$.format') = "
                        "'gouki-crash-capture/1'", p))
        same("crash_stack", _one(conn, "SELECT count(*) FROM crash_stack WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.return_candidates') WHERE d.path LIKE ?", p))
        same("crash_register", _one(conn, "SELECT count(*) FROM crash_register WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.registers') r WHERE d.path LIKE ? AND "
                        "r.key IN ('d0','d1','d2','d3','d4','d5','d6','d7','a0','a1','a2','a3','a4','a5','a6','a7',"
                        "'usp','ssp','pc','sr')", p))
        same("crash stacked PC (layer 2 vs the exception frame's text)", _one(conn,
             "SELECT group_concat(printf('%06X', stacked_pc), ',') FROM (SELECT stacked_pc FROM crash WHERE game = ? "
             "AND stacked_pc IS NOT NULL ORDER BY name)", g), _one(conn,
             "SELECT group_concat(substr(upper(json_extract(json, '$.exception_frame.pc')), -6), ',') FROM (SELECT "
             "json FROM doc WHERE path LIKE ? AND json_extract(json, '$.exception_frame.pc') IS NOT NULL ORDER BY path)", p))
    return bad


def counts(conn, g: str) -> list[str]:
    bad = []

    def same(label, typed, direct):
        if direct is None:
            return
        if typed != direct:
            bad.append("%s count: %s -- layer 2 has %s, layer 1 says %s" % (g, label, typed, direct))
    p = "games/%s/palettes.json" % g
    same("palette", _one(conn, "SELECT count(*) FROM palette WHERE game = ?", g),
         _one(conn, "SELECT json_array_length(json, '$.palettes') FROM doc WHERE path = ?", p))
    p = "games/%s/anims.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        base = ("FROM doc d, json_each(d.json, '$.characters') c, json_each(c.value, '$.animations') a "
                "%s WHERE d.path = ?")
        same("animation", _one(conn, "SELECT count(*) FROM animation WHERE game = ? AND hack IS NULL", g),
             _one(conn, "SELECT count(*) " + base % "", p))
        same("frame", _one(conn, "SELECT count(*) FROM frame f JOIN animation a ON a.id = f.anim "
                                 "WHERE f.game = ? AND a.hack IS NULL", g),
             _one(conn, "SELECT count(*) " + base % ", json_each(a.value, '$.frames') f", p))
        same("sprite_list", _one(conn, "SELECT count(*) FROM sprite_list WHERE game = ? AND hack IS NULL", g),
             _one(conn, "SELECT count(DISTINCT json_extract(f.value, '$.sprite_list')) "
                  + base % ", json_each(a.value, '$.frames') f", p))
    p = "games/%s/move-boxes.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("frame_box", _one(conn, "SELECT count(*) FROM frame_box WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.characters') c, "
                        "json_each(c.value, '$.records') r WHERE d.path = ?", p))
        same("attack_box", _one(conn, "SELECT count(*) FROM attack_box WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.characters') c, "
                        "json_each(c.value, '$.attack_boxes') r, json_each(r.value) b WHERE d.path = ?", p))
    # ported characters (games/<id>/anims-<hack>-ports.json): the same three counts, per hack file
    for (p,) in conn.execute("SELECT path FROM doc WHERE path LIKE ? ORDER BY path", ("games/%s/anims-%%-ports.json" % g,)):
        hack = _one(conn, "SELECT json_extract(json, '$.hack') FROM doc WHERE path = ?", p)
        base = ("FROM doc d, json_each(d.json, '$.characters') c, json_each(c.value, '$.animations') a "
                "%s WHERE d.path = ?")
        same("%s animation" % p, _one(conn, "SELECT count(*) FROM animation WHERE game = ? AND hack = ?", g, hack),
             _one(conn, "SELECT count(*) " + base % "", p))
        same("%s frame" % p, _one(conn, "SELECT count(*) FROM frame f JOIN animation a ON a.id = f.anim "
                                        "WHERE f.game = ? AND a.hack = ?", g, hack),
             _one(conn, "SELECT count(*) " + base % ", json_each(a.value, '$.frames') f", p))
        same("%s sprite_list" % p, _one(conn, "SELECT count(*) FROM sprite_list WHERE game = ? AND hack = ?", g, hack),
             _one(conn, "SELECT count(DISTINCT json_extract(f.value, '$.sprite_list')) "
                  + base % ", json_each(a.value, '$.frames') f", p))
        same("%s piece" % p, _one(conn, "SELECT count(*) FROM piece p JOIN sprite_list s ON s.game = p.game AND "
                                        "s.addr = p.list WHERE p.game = ? AND s.hack = ?", g, hack),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.lists') l, json_each(l.value, '$.pieces') "
                        "WHERE d.path = ? AND json_type(l.value, '$.pieces') = 'array'", p))   # null = not decoded
    p = "games/%s/piece-palettes.json" % g
    same("content", _one(conn, "SELECT count(*) FROM content WHERE game = ?", g),
         _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.contents') WHERE d.path = ?", p))
    same("piece_palette_obs", _one(conn, "SELECT count(*) FROM piece_palette_obs WHERE game = ?", g),
         _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.lists') l, json_each(l.value, '$.observations') o, "
                    "json_each(o.value, '$.contents') WHERE d.path = ?", p))
    same("human_answer", _one(conn, "SELECT count(*) FROM human_answer WHERE game = ?", g),
         _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.tasks') WHERE d.path LIKE ?",
              "games/%s/sources/human-%%.json" % g) if _one(conn, "SELECT 1 FROM doc WHERE path LIKE ?",
                                                             "games/%s/sources/human-%%.json" % g) else None)
    # palettes on screen (cps2/db/typed/screen.py): every table vs the file it came from, read with json_each
    p = "games/%s/palette-snapshots.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("sprite_snapshot", _one(conn, "SELECT count(*) FROM sprite_snapshot WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json, '$.snapshots') FROM doc WHERE path = ?", p))
        same("sprite_snapshot_entry", _one(conn, "SELECT count(*) FROM sprite_snapshot_entry WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.snapshots') s, "
                        "json_each(s.value, '$.entries') WHERE d.path = ?", p))
        same("sprite_snapshot_palette", _one(conn, "SELECT count(*) FROM sprite_snapshot_palette WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.snapshots') s, "
                        "json_each(s.value, '$.rom_palettes') WHERE d.path = ?", p))
        same("sprite_snapshot_tile (sum of w*h)", _one(conn, "SELECT count(*) FROM sprite_snapshot_tile WHERE game = ?", g),
             _one(conn, "SELECT sum(json_extract(e.value, '$[3]') * json_extract(e.value, '$[4]')) FROM doc d, "
                        "json_each(d.json, '$.snapshots') s, json_each(s.value, '$.entries') e WHERE d.path = ?", p))
        same("palettes with a sprite snapshot (by_palette keys)",
             _one(conn, "SELECT count(DISTINCT palette_id) FROM sprite_snapshot_palette WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.by_palette') WHERE d.path = ?", p))
    p = "games/%s/stage-snapshots.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("stage_snapshot", _one(conn, "SELECT count(*) FROM stage_snapshot WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json, '$.snapshots') FROM doc WHERE path = ?", p))
        same("stage_snapshot_palette", _one(conn, "SELECT count(*) FROM stage_snapshot_palette WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.snapshots') s, "
                        "json_each(s.value, '$.rom_palettes') WHERE d.path = ?", p))
        # the generator's scroll_only list vs the view's join against the sprite census: two readings, one answer
        file_ids = sorted(int(r[0]) for r in conn.execute(
            "SELECT j.value FROM doc d, json_each(d.json, '$.scroll_only') j WHERE d.path = ?", (p,)))
        view_ids = sorted(r[0] for r in conn.execute(
            "SELECT palette_id FROM scroll_only_palettes WHERE game = ?", (g,)))
        if file_ids != view_ids:
            bad.append("%s scroll_only_palettes: the view has %d, the file's list %d (differ on %s)" % (
                g, len(view_ids), len(file_ids), sorted(set(file_ids) ^ set(view_ids))[:5]))
        same("stage snapshots naming a stage the stage table lacks", _one(conn,
             "SELECT count(*) FROM stage_snapshot s LEFT JOIN stage t ON t.game = s.game AND t.stage_id = s.stage_id "
             "WHERE s.game = ? AND t.stage_id IS NULL", g), 0 if _one(conn, "SELECT count(*) FROM stage WHERE game = ?", g) else None)
    p = "games/%s/palette-sheets.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("palette_sheet", _one(conn, "SELECT count(*) FROM palette_sheet WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.sheets') WHERE d.path = ?", p))
        same("palette_sheet_candidate", _one(conn, "SELECT count(*) FROM palette_sheet_candidate WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.sheets') s, "
                        "json_each(s.value, '$.candidates') WHERE d.path = ?", p))
        same("palette_sheet_tile", _one(conn, "SELECT count(*) FROM palette_sheet_tile WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.sheets') s, "
                        "json_each(s.value, '$.tiles_shown') WHERE d.path = ?", p))
    # moves (cps2/db/typed/movelist.py): the frames files and the move-priority data, read by json_each
    p = "games/%s/frames/%%.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path LIKE ?", p):
        same("normal_move (distinct notations per file)", _one(conn, "SELECT count(*) FROM normal_move WHERE game = ?", g),
             _one(conn, "SELECT count(DISTINCT d.path || '|' || json_extract(r.value, '$.source.wiki_move')) "
                        "FROM doc d, json_each(d.json, '$.rows') r WHERE d.path LIKE ?", p))
        same("move_value (distinct notation x cell per file)", _one(conn, "SELECT count(*) FROM move_value WHERE game = ?", g),
             _one(conn, "SELECT count(DISTINCT d.path || '|' || json_extract(r.value, '$.source.wiki_move') || '|' || c.key) "
                        "FROM doc d, json_each(d.json, '$.rows') r, json_each(r.value, '$.cells') c WHERE d.path LIKE ?", p))
    p = "games/%s/frame-data-measured.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("normal_measured vs the measured file's rows", _one(conn, "SELECT count(*) FROM normal_measured WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.rows') WHERE d.path = ?", p))
        same("move_measured vs the measured file's seed comparison", _one(conn,
             "SELECT count(*) FROM move_measured WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM doc d, json_each(d.json, '$.comparison') WHERE d.path = ?", p))
        same("move_measured: one row per seed notation x 5 cells", _one(conn,
             "SELECT count(*) FROM move_measured WHERE game = ?", g),
             5 * (_one(conn, "SELECT count(*) FROM normal_move WHERE game = ?", g) or 0))
    if _one(conn, "SELECT count(*) FROM move WHERE game = ?", g):
        same("move_meter vs move", _one(conn, "SELECT count(*) FROM move_meter WHERE game = ?", g),
             _one(conn, "SELECT count(*) FROM move WHERE game = ?", g))
        same("ES-capable specials vs the data tiddlers' text", _one(conn,
             "SELECT sum(es_capable) FROM move_meter WHERE game = ?", g), _one(conn,
             "SELECT count(*) FROM move m JOIN doc d ON d.path = m.source_path, json_each(d.json, '$.rows') r "
             "WHERE m.game = ? AND json_extract(r.value, '$.n') = m.n "
             "AND json_extract(r.value, '$.move') LIKE '%(ES: two buttons + a stock)%'", g))
    p = "games/%s/meter-costs.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("move_meter decoded costs vs meter-costs.json", _one(conn,
             "SELECT count(cost_stocks) FROM move_meter WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json, '$.rows') FROM doc WHERE path = ?", p))
    p = "games/%s/jump-timing.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("jump_timing", _one(conn, "SELECT count(*) FROM jump_timing WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json, '$.rows') FROM doc WHERE path = ?", p))
        same("jump_float_phase", _one(conn, "SELECT count(*) FROM jump_float_phase WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json, '$.anakaris_float.phases') FROM doc WHERE path = ?", p))
    p = "games/%s/getup.json" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("getup_leg", _one(conn, "SELECT count(*) FROM getup_leg WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json, '$.rows') FROM doc WHERE path = ?", p))
        same("getup (characters with a measured get-up)", _one(conn, "SELECT count(*) FROM getup WHERE game = ?", g),
             _one(conn, "SELECT count(DISTINCT json_extract(r.value, '$.char_id')) FROM doc d, json_each(d.json, "
                        "'$.rows') r WHERE d.path = ? AND json_extract(r.value, '$.getup_ticks') IS NOT NULL", p))
    bad += crash_counts(conn, g)
    # the throw-range records: Python source (layer 2) vs the GENERATED Lua (layer 1) -- the two must agree
    p = "games/%s/interactions/throw-range.lua" % g
    if _one(conn, "SELECT 1 FROM doc WHERE path = ?", p):
        same("throw_edge vs generated Lua", _one(conn, "SELECT count(*) FROM throw_edge WHERE game = ?", g),
             _one(conn, "SELECT json_array_length(json) FROM doc WHERE path = ?", p))
    return bad


def vsav(conn) -> list[str]:
    bad = []

    def expect(label, got, want):
        if got != want:
            bad.append("vsav known answer: %s -- got %r, expected %r" % (label, got, want))
    expect("char_id 0x05", _one(conn, "SELECT name FROM character WHERE game='vsav' AND char_id=5"), "Morrigan")
    expect("characters (is_character=1)", _one(conn, "SELECT count(*) FROM character WHERE game='vsav' AND is_character=1"), 15)
    expect("roster ids 0x00..0x0F", [r[0] for r in conn.execute(
        "SELECT char_id FROM character WHERE game='vsav' ORDER BY char_id")], list(range(16)))
    expect("0x0B is not a character", _one(conn, "SELECT is_character || ' ' || name FROM character "
                                                 "WHERE game='vsav' AND char_id=11"), "0 Random Select")
    expect("palettes", _one(conn, "SELECT count(*) FROM palette WHERE game='vsav'"), 9103)
    expect("throw edges", _one(conn, "SELECT count(*) FROM throw_edge WHERE game='vsav'"), 49)
    # Demitri's idle sprite list: the pieces' measured contents are his LP body palette
    pretties = {r[0] for r in conn.execute(
        "SELECT DISTINCT p.pretty FROM piece_palette_obs o JOIN content_palette cp ON cp.game=o.game AND "
        "cp.ram_words=o.ram_words JOIN palette p ON p.game=cp.game AND p.id=cp.palette_id "
        "WHERE o.game='vsav' AND o.list=0x134B0A")}
    expect("Demitri idle 0x134B0A drawn with 'Demitri — colour set LP: body'",
           "Demitri — colour set LP: body" in pretties, True)
    expect("Demitri idle is anim-index 0 frame 0", _one(conn,
           "SELECT f.sprite_list FROM frame f JOIN animation a ON a.id=f.anim WHERE a.game='vsav' AND a.char_id=1 "
           "AND a.tbl='anim-index' AND a.idx=0 AND f.ordinal=0"), 0x134B0A)
    # substate writer counts, read from the tool's own pinned table (code_table, via ast)
    v = _one(conn, "SELECT value FROM code_table WHERE file='tools/substate_writers.py' AND name='PINNED_COUNTS'")
    expect("PINNED_COUNTS 0x0E/0x10/0x12", json.loads(v)["__pairs__"] if v else None, [[14, 53], [16, 12], [18, 55]])
    # Felicia's idle list: the ROM's own piece count and tile checksum agree with the exported pieces
    r = conn.execute(
        "SELECT s.piece_count, s.rom_piece_count, s.tile_sum, s.tile_total, s.tiles_ok FROM sprite_list s "
        "JOIN frame f ON f.game=s.game AND f.sprite_list=s.addr JOIN animation a ON a.id=f.anim "
        "WHERE a.game='vsav' AND a.char_id=7 AND a.tbl='anim-index' AND a.idx=0 AND f.ordinal=0").fetchone()
    if not r:
        bad.append("vsav known answer: Felicia's idle sprite list not found")
    else:
        expect("Felicia idle: pieces == u8(+5)+1", r[0] == r[1] and r[0] is not None, True)
        expect("Felicia idle: tile sum == the list's u16 tile total", r[2] == r[3] and r[2] is not None, True)
        expect("Felicia idle: tiles_ok", r[4], 1)
    # palettes on screen (cps2/db/typed/screen.py)
    expect("stage ids: 8 reached, 4 unreached (unnamed)", [tuple(r) for r in conn.execute(
        "SELECT reached, count(*), count(name) FROM stage WHERE game='vsav' GROUP BY reached ORDER BY reached")],
           [(0, 4, 0), (1, 8, 8)])
    expect("stage 0x06", _one(conn, "SELECT name FROM stage WHERE game='vsav' AND stage_id=6"), "Red Thirst")
    expect("stage 0x10", _one(conn, "SELECT name FROM stage WHERE game='vsav' AND stage_id=0x10"), "Forever Torment")
    expect("sprite snapshots", _one(conn, "SELECT count(*) FROM sprite_snapshot WHERE game='vsav'"), 793)
    expect("stage snapshots", _one(conn, "SELECT count(*) FROM stage_snapshot WHERE game='vsav'"), 257)
    expect("palette sheets", _one(conn, "SELECT count(*) FROM palette_sheet WHERE game='vsav'"), 263)
    expect("palettes seen: sprite / scroll layer / both", [tuple(r) for r in conn.execute(
        "SELECT kind, count(*) FROM palette_seen WHERE game='vsav' GROUP BY kind ORDER BY kind")],
           [("both", 1), ("scroll layer", 100), ("sprite", 468)])
    # the stage tiddler: the one palette seen both ways is Feast of the Damned's scrolling/select palette
    expect("the palette on both a sprite and a scroll layer", _one(conn,
           "SELECT pretty FROM palette_seen WHERE game='vsav' AND kind='both'"),
           "Feast of the Damned — scrolling/select palette, variant 0, frame 0")
    expect("scroll-only palettes", _one(conn, "SELECT count(*) FROM scroll_only_palettes WHERE game='vsav'"), 100)
    if _one(conn, "SELECT count(*) FROM gfx_tile WHERE game='vsav'"):
        expect("every sprite-snapshot tile has its pixels", _one(conn,
               "SELECT count(*) FROM sprite_snapshot_tile t LEFT JOIN gfx_tile g ON g.game=t.game AND g.tile=t.tile "
               "WHERE t.game='vsav' AND g.tile IS NULL"), 0)
    # moves and mechanics (cps2/db/typed/movelist.py, mechanics.py)
    expect("normal moves", _one(conn, "SELECT count(*) FROM normal_move WHERE game='vsav'"), 335)
    expect("Morrigan 2LP startup 5, a WIKI seed", tuple(conn.execute(
        "SELECT value_num, evidence, status FROM move_value WHERE game='vsav' AND char_id=5 AND notation='2LP' "
        "AND cell='startup'").fetchone() or ()), (5, "WIKI", "unmeasured"))
    # MEASURED frame data (probes/nbneo/frame-data.lua -> tools/vsav_frame_data.py), beside the seed, never over it
    expect("Morrigan CL.5LP measured: startup, active, recovery, hit / block advantage, hitstun, blockstun, hitstop",
           tuple(conn.execute(
               "SELECT startup, active, recovery, on_hit_adv, on_block_adv, hitstun, blockstun, hitstop "
               "FROM normal_measured WHERE game='vsav' AND char_id=5 AND button='LP' AND stance='standing' "
               "AND variant='near'").fetchone() or ()), (5, 3, 7, 6, 5, 15, 14, 11))
    expect("the seed is kept beside the measurement: Morrigan 2LP startup wiki 5, measured 5, MEASURED", tuple(
        conn.execute("SELECT startup_wiki, startup_measured, startup_evidence FROM move_compare WHERE game='vsav' "
                     "AND char_id=5 AND notation='2LP'").fetchone() or ()), (5, 5, "MEASURED"))
    expect("seed comparison, startup: agree / disagree", [tuple(r) for r in conn.execute(
        "SELECT verdict, count(*) FROM move_measured WHERE game='vsav' AND cell='startup' "
        "AND verdict IN ('agree', 'disagree') GROUP BY 1 ORDER BY 1")], [("agree", 291), ("disagree", 1)])
    expect("a knockdown has no on-hit advantage: Morrigan 2HK", _one(conn,
        "SELECT hit_kind || ':' || coalesce(on_hit_adv, 'NULL') FROM normal_measured WHERE game='vsav' AND char_id=5 "
        "AND button='HK' AND stance='crouching'"), "knockdown:NULL")
    expect("a multi-hit active stays text, no number", tuple(conn.execute(
        "SELECT value_num, value_text FROM move_value WHERE game='vsav' AND char_id=5 AND notation='2LP' "
        "AND cell='active'").fetchone() or ()), (None, "3,3"))
    expect("specials: ES-capable / meter / plain", [tuple(r) for r in conn.execute(
        "SELECT kind, count(*) FROM move_meter WHERE game='vsav' GROUP BY kind ORDER BY kind")],
           [("ES-capable", 70), ("meter move", 46), ("no meter stated", 34)])   # Guard Cancel: ES-capable AND a meter move
    # meter cost DECODED from each handler (tools/meter_costs.py -> games/vsav/meter-costs.json)
    expect("decoded cost agrees with every text-stated cost", [tuple(r) for r in conn.execute(
        "SELECT char_id, n, name, meter_stocks, cost_stocks FROM move_meter WHERE game='vsav' "
        "AND meter_stocks IS NOT NULL AND meter_stocks IS NOT cost_stocks")], [])
    expect("decoded ES capability agrees with the text on every row", [tuple(r) for r in conn.execute(
        "SELECT char_id, n, name FROM move_meter WHERE game='vsav' AND es_capable IS NOT es_capable_rom")], [])
    expect("every special has a decoded cost", _one(conn,
        "SELECT count(*) FROM move_meter WHERE game='vsav' AND cost_stocks IS NULL"), 0)
    expect("decoded cost: stocks -> specials", [tuple(r) for r in conn.execute(
        "SELECT cost_stocks, count(*) FROM move_meter WHERE game='vsav' GROUP BY 1 ORDER BY 1")],
           [(0, 104), (1, 41), (2, 3), (3, 2)])
    expect("ES versions: 71, each one stock", [tuple(r) for r in conn.execute(
        "SELECT es_cost_stocks, count(*) FROM move_meter WHERE game='vsav' AND es_capable_rom = 1 GROUP BY 1")],
           [(1, 71)])
    expect("Q-Bee QJ / +B / SxP (0x02924C; SxP free, no ES) -- all MEASURED live", [tuple(r) for r in conn.execute(
        "SELECT name, cost_stocks, es_cost_stocks, CASE WHEN gate_addr IS NOT NULL THEN printf('0x%06X', gate_addr) END "
        "FROM move_meter WHERE game='vsav' "
        "AND char_id=12 AND n IN (1, 4, 7) ORDER BY n")], [("QJ", 1, None, "0x02924C"), ("+B", 1, None, "0x02924C"),
                                                          ("SxP", 0, None, None)])
    expect("moves needing more than one stock", [tuple(r) for r in conn.execute(
        "SELECT name, meter_stocks FROM move_meter WHERE game='vsav' AND meter_stocks > 1 ORDER BY name")],
           [("Direct Scissors", 3), ("Midnight Pleasure", 2), ("Pharaoh Salvation", 2), ("Pharoah Decoration", 3),
            ("Puppet Show", 2)])
    # jumps: the ROM bytes vs the table the imported tiddler publishes -- two readings, parsed here independently
    if _one(conn, "SELECT count(*) FROM rom WHERE game='vsav'"):
        expect("jump kinematics rows (16 ids x 3)", _one(conn, "SELECT count(*) FROM jump_kinematics WHERE game='vsav'"), 48)
        expect("Demitri neutral jump (the VERIFIED row)", tuple(conn.execute(
            "SELECT x_vel, x_accel, y_vel, y_accel FROM jump_kinematics WHERE game='vsav' AND char_id=1 "
            "AND direction='neutral'").fetchone() or ()), (0, 0, 507904, -24576))
        body = _one(conn, "SELECT body FROM tiddler WHERE path = 'wiki/tiddlers/vsav/phobos-docs-character-move-data.tid'")
        if body:
            pub = {(int(i), d): tuple(int(v) for v in vals) for i, d, *vals in re.findall(
                r"^\|(\d+) \|[^|]+\|(neutral|forward|back) \|\s*(-?\d+)\|\s*(-?\d+)\|\s*(-?\d+)\|\s*(-?\d+)\|", body, re.M)}
            rom = {(r[0], r[1]): tuple(r[2:]) for r in conn.execute(
                "SELECT char_id, direction, x_vel, x_accel, y_vel, y_accel FROM jump_kinematics WHERE game='vsav'")}
            expect("jump kinematics: the ROM equals the published table on every row",
                   sorted(k for k in set(pub) | set(rom) if pub.get(k) != rom.get(k)), [])
    expect("prejump: Anakaris kept as written (3) but not comparable", tuple(conn.execute(
        "SELECT ticks, ticks_as_written FROM prejump WHERE game='vsav' AND char_id=6 AND evidence='SOURCE'").fetchone()
        or ()), (None, 3))
    expect("prejump: every other character 4 ticks (phobos)", [tuple(r) for r in conn.execute(
        "SELECT ticks, count(*) FROM prejump WHERE game='vsav' AND evidence='SOURCE' AND ticks IS NOT NULL "
        "GROUP BY ticks")], [(4, 14)])
    # jump timing MEASURED at normal speed (probes/nbneo/jump-timing.lua): 15 characters x 3 directions
    expect("jump timing rows: 44 jumps + Anakaris's float", [tuple(r) for r in conn.execute(
        "SELECT kind, count(*) FROM jump_timing WHERE game='vsav' GROUP BY kind ORDER BY kind")],
           [("float", 1), ("jump", 44)])
    expect("the float is Anakaris's neutral up", tuple(conn.execute(
        "SELECT char_id, direction, prejump_ticks, airtime_ticks FROM jump_timing WHERE game='vsav' "
        "AND kind='float'").fetchone() or ()), (6, "neutral", 1, 142))
    expect("measured prejump: 3 ticks for every shared-machine jump, 4 for Anakaris's diagonals", [tuple(r) for r in
           conn.execute("SELECT char_id = 6, prejump_ticks, count(*) FROM jump_timing WHERE game='vsav' "
                        "AND kind='jump' GROUP BY 1, 2 ORDER BY 1")], [(0, 3, 42), (1, 4, 2)])
    # phobos's neutral prejump vs the measurement: the same on every character up to ONE constant -- phobos counts
    # one tick more (its staged input, a tick before the game reads it). A row off that constant is the finding.
    expect("prejump: phobos - measured == 1 on all 14 neutral rows", [tuple(r) for r in conn.execute(
        "SELECT s.ticks - m.ticks, count(*) FROM prejump s JOIN prejump m ON m.game=s.game AND m.char_id=s.char_id "
        "AND m.jump=s.jump AND m.evidence='MEASURED' WHERE s.game='vsav' AND s.evidence='SOURCE' "
        "AND s.ticks IS NOT NULL AND m.ticks IS NOT NULL GROUP BY 1")], [(1, 14)])
    expect("a normal starts on the landing tick of every jump; not on the float's", [tuple(r) for r in conn.execute(
        "SELECT kind, attack_on_landing_tick, count(*) FROM jump_timing WHERE game='vsav' GROUP BY 1, 2 ORDER BY 1")],
           [("float", 0, 1), ("jump", 1, 44)])
    expect("an air jump: Bulleta only, of the 15 tested", [tuple(r) for r in conn.execute(
        "SELECT char_id, air_jump_airtime FROM jump_timing WHERE game='vsav' AND air_jump = 1")], [(0, 75)])
    expect("air jump tested on the 15 neutral rows, absent on the rest", [tuple(r) for r in conn.execute(
        "SELECT direction, count(air_jump) FROM jump_timing WHERE game='vsav' GROUP BY 1 ORDER BY 1")],
           [("back", 0), ("forward", 0), ("neutral", 15)])
    expect("landing animation: Felicia's is the longest, 19 ticks", [tuple(r) for r in conn.execute(
        "SELECT char_id, landing_ticks FROM jump_timing WHERE game='vsav' AND kind='jump' "
        "AND landing_ticks = (SELECT max(landing_ticks) FROM jump_timing WHERE game='vsav') GROUP BY 1")], [(7, 19)])
    if _one(conn, "SELECT count(*) FROM rom WHERE game='vsav'"):
        # the ROM kinematics predict airtime through 0x0273E2's integration; the measurement must agree exactly on
        # every ballistic jump -- and must NOT on the float, which never integrates (the disagreement is the finding)
        expect("airtime: ROM prediction == measured on every jump", [tuple(r) for r in conn.execute(
            "SELECT char_id, direction, airtime_ticks, airtime_predicted FROM jump_timing WHERE game='vsav' "
            "AND kind='jump' AND airtime_predicted IS NOT airtime_ticks")], [])
        expect("airtime: the float is not ballistic (measured 142, the neutral entry predicts 91)", tuple(conn.execute(
            "SELECT airtime_ticks, airtime_predicted FROM jump_timing WHERE game='vsav' AND kind='float'").fetchone()
            or ()), (142, 91))
        expect("take-off Y velocity is the ROM entry's on every row", _one(conn,
               "SELECT count(*) FROM jump_timing t JOIN jump_kinematics k USING (game, char_id, direction) "
               "WHERE t.game='vsav' AND t.takeoff_y_vel != k.y_vel"), 0)
    expect("reversal tick rule: first standing tick", [r[0] for r in conn.execute(
        "SELECT ch.name FROM reversal_test r JOIN character ch USING (game, char_id) WHERE r.game='vsav' "
        "AND r.motion_kind='single button' AND r.first_tick='first standing tick' ORDER BY ch.name")],
           ["Bishamon", "Q-Bee"])
    expect("reversal tick rule: the get-up's last tick", _one(conn,
           "SELECT count(*) FROM reversal_test WHERE game='vsav' AND motion_kind='single button' "
           "AND first_tick LIKE 'get-up last tick%'"), 12)
    expect("reversal tests: 15 single-button, 4 charge", [tuple(r) for r in conn.execute(
        "SELECT motion_kind, count(*) FROM reversal_test WHERE game='vsav' GROUP BY 1 ORDER BY 1")],
           [("charge", 4), ("single button", 15)])
    expect("roll slide: Bishamon 28, Zabel 20", [tuple(r) for r in conn.execute(
        "SELECT char_id, slide_ticks FROM roll_slide WHERE game='vsav' AND char_id IN (4, 8) ORDER BY char_id")],
           [(4, 20), (8, 28)])
    expect("roll slide: not published", [tuple(r) for r in conn.execute(
        "SELECT status, count(*) FROM roll_slide WHERE game='vsav' AND slide_ticks IS NULL GROUP BY 1 ORDER BY 1")],
           [("no phase 6", 4), ("suspect, not published", 3)])
    # get-up MEASURED at normal speed (probes/nbneo/getup-length.lua -> tools/vsav_getup.py): wiki "Knockdown -- What
    # Each Player Can Do", "How long the get-up takes". getup_ticks = the first standing tick - the hand-off (0x027D52).
    if _one(conn, "SELECT count(*) FROM getup_leg WHERE game='vsav'"):
        expect("get-up length per character (ticks, hand-off to standing)", [tuple(r) for r in conn.execute(
            "SELECT char_id, getup_ticks FROM getup WHERE game='vsav' ORDER BY char_id")],
               [(0, 34), (1, 29), (2, 30), (3, 31), (4, 23), (5, 28), (6, 28), (7, 30), (8, 24), (9, 29), (10, 24),
                (12, 16), (13, 31), (14, 28), (15, 25)])
        expect("every character's get-up measured on 5 legs over hit types 3, 5 and 17", [tuple(r) for r in conn.execute(
            "SELECT legs, hit_types, count(*) FROM getup WHERE game='vsav' GROUP BY 1, 2")], [(5, "3,5,17", 15)])
        # the hit type changes the knockdown machine's ground phase, not the get-up
        expect("no character's get-up differs between its legs", _one(conn,
               "SELECT count(*) FROM (SELECT char_id FROM getup_leg WHERE game='vsav' AND getup_ticks IS NOT NULL "
               "GROUP BY char_id HAVING count(DISTINCT getup_ticks) > 1)"), 0)
        expect("down-time per hit type (GroundRollCheck's load) and the ground phase it lasts", [tuple(r) for r in
               conn.execute("SELECT hit_type, machine, down_time, count(*) FROM getup_leg WHERE game='vsav' "
                            "AND ground_ticks IS NOT NULL GROUP BY 1, 2, 3 ORDER BY 1")],
               [(3, 4, 7, 30), (5, 4, 10, 15), (17, 14, 10, 15)])
        expect("the ground phase equals the down-time loaded on every leg", _one(conn,
               "SELECT count(*) FROM getup_leg WHERE game='vsav' AND ground_ticks IS NOT down_time"), 0)
        expect("Q-Bee alone has no 0x02020400 tick", [r[0] for r in conn.execute(
            "SELECT char_id FROM getup WHERE game='vsav' AND getup_last = 0")], [12])
        if _one(conn, "SELECT count(*) FROM rom WHERE game='vsav'"):
            # anim-driven get-ups last the ROM animation + 3 ticks: measured 1 tick at 0x02020200, the animation + 1
            # in the get-up phase (why +1 is OPEN), 1 at 0x02020400. The four that are not anim-driven are the finding
            expect("get-up = ROM animation 0x44 + 3 for exactly these 11", [r[0] for r in conn.execute(
                "SELECT char_id FROM getup WHERE game='vsav' AND getup_ticks - anim_ticks = 3 ORDER BY char_id")],
                   [2, 3, 4, 5, 6, 8, 9, 10, 13, 14, 15])
            expect("the other four: Bulleta, Demitri, Felicia (hops) and Q-Bee (animation loops)", [tuple(r) for r in
                   conn.execute("SELECT char_id, getup_ticks, anim_ticks FROM getup WHERE game='vsav' "
                                "AND getup_ticks - anim_ticks IS NOT 3 ORDER BY char_id")],
                   [(0, 34, 22), (1, 29, 31), (7, 30, 22), (12, 16, None)])
            expect("Q-Bee stands the tick after her get-up animation's flag byte goes negative (0x04A76A)", tuple(
                conn.execute("SELECT anim_ticks_to_flag + 1, getup_ticks FROM getup WHERE game='vsav' AND char_id=12"
                             ).fetchone() or ()), (16, 16))
    expect("to_measure has a first priority", _one(conn,
           "SELECT count(*) > 0 FROM to_measure WHERE game='vsav' AND priority = 1"), 1)
    # character ports (cps2/db/typed/ports.py): the loop pointer whose missing relocation crashed a Huitzil match
    # (vsav2 record 0x2512DC, 8-byte stride; anim-relocs.py's stride rule, fixed 2026-10-05). Wiki: "vsavjx Is Not
    # Invisible to Stock Play" section 8, "Crash Capture -- Every Fault, Written Down".
    if _one(conn, "SELECT count(*) FROM port_reloc WHERE game='vsav'"):
        expect("Huitzil 0x2512E4: the loop pointer of record 0x2512DC is relocated into the mirror", tuple(conn.execute(
            "SELECT old_value, new_value, kind FROM port_reloc WHERE game='vsav' AND port='huitzil' AND at=0x2512E4"
            ).fetchone() or ()), (0x2512C4, 0xC512C4, "rec+0x8 loop"))
        expect("every relocation adds the mirror base 0xA00000", _one(conn,
               "SELECT count(*) FROM port_reloc WHERE game='vsav' AND new_value - old_value != 0xA00000"), 0)
    # ported characters' sprites (games/vsav/anims-vsavjx-ports.json, hacks/vsavjx/tools/port_anim_export.py)
    if _one(conn, "SELECT 1 FROM doc WHERE path = 'games/vsav/anims-vsavjx-ports.json'"):
        expect("vsavjx ports: animations per char_id (Donovan 0x1A, Huitzil 0x1D, Pyron 0x1E)", [tuple(r) for r in conn.execute(
            "SELECT char_id, count(*) FROM animation WHERE game='vsav' AND hack='vsavjx' GROUP BY 1 ORDER BY 1")],
               [(0x1A, 1287), (0x1D, 843), (0x1E, 816)])
        # the 8-byte animation whose loop pointer crashed a match (port_reloc above): four frames, then the loop
        # record 0x2512DC -- at stride 0x10 the walk would read other frames
        expect("Huitzil fx75[5]: donor 0x2512BC, frames at 8-byte steps in the mirror, loops", tuple(conn.execute(
            "SELECT a.addr, a.donor_addr, a.ends, group_concat(printf('%06X', f.record), ' ') FROM animation a "
            "JOIN frame f ON f.anim = a.id WHERE a.game='vsav' AND a.char_id=0x1D AND a.tbl='fx75' AND a.idx=5 "
            "GROUP BY a.id").fetchone() or ()), (0xC512BC, 0x2512BC, "loop", "C512BC C512C4 C512CC C512D4 C512DC"))
        expect("Huitzil main[0] frame 0 -> list 0xC520E2 (vsav2 0x2520E2): 17 pieces, ROM count and tile total agree",
               tuple(conn.execute(
                   "SELECT s.addr, s.donor_addr, s.char_id, s.block_header, s.piece_count, s.rom_piece_count, "
                   "s.tile_sum = s.tile_total, s.tiles_ok FROM animation a JOIN frame f ON f.anim = a.id AND "
                   "f.ordinal = 0 JOIN sprite_list s ON s.game = a.game AND s.addr = f.sprite_list WHERE "
                   "a.game='vsav' AND a.char_id=0x1D AND a.tbl='main' AND a.idx=0").fetchone() or ()),
               (0xC520E2, 0x2520E2, 0x1D, 0x0002, 17, 17, 1, 1))
        expect("Huitzil main[0] list's first piece (tile 0x273A, 2x2 at -57,-68)", tuple(conn.execute(
            "SELECT tile, w, h, x, y FROM piece WHERE game='vsav' AND list=0xC520E2 AND ordinal=0").fetchone() or ()),
               (0x273A, 2, 2, -57, -68))
        expect("vsavjx ports: lists shared by 2-3 ports carry no single char_id", _one(conn,
               "SELECT count(*) FROM sprite_list WHERE game='vsav' AND hack='vsavjx' AND char_id IS NULL"), 1513)
        expect("vsavjx ports: no piece_tile rows (the tiles are vsav2's, not vsavj's)", _one(conn,
               "SELECT count(*) FROM piece_tile t JOIN sprite_list s ON s.game=t.game AND s.addr=t.list "
               "WHERE t.game='vsav' AND s.hack IS NOT NULL"), 0)
    # the game's own bytes (cps2/db/typed/game_bytes.py) -- only where the ROM set is present
    if _one(conn, "SELECT count(*) FROM rom WHERE game='vsav'"):
        expect("rom: both views, 4 MB each", [tuple(r) for r in conn.execute(
            "SELECT view, size FROM rom WHERE game='vsav' ORDER BY view")], [("code", 0x400000), ("data", 0x400000)])
        # the stage tiddler's own example of the two views disagreeing below the encryption bound
        expect("0x01F87E data view", _one(conn, "SELECT hex(substr(bytes, 0x1F87E + 1, 6)) FROM rom "
                                                "WHERE game='vsav' AND view='data'"), "000200000002")
        expect("0x01F87E code view", _one(conn, "SELECT hex(substr(bytes, 0x1F87E + 1, 6)) FROM rom "
                                                "WHERE game='vsav' AND view='code'"), "C00825C549B6")
        expect("Demitri idle 0x134B0A: u8(+5) + 1 pieces, from the ROM bytes", _one(conn,
               "SELECT unicode(substr(bytes, 0x134B0A + 5 + 1, 1)) + 1 FROM rom WHERE game='vsav' AND view='data'"),
               _one(conn, "SELECT count(*) FROM piece WHERE game='vsav' AND list=0x134B0A"))
    if _one(conn, "SELECT count(*) FROM gfx_tile WHERE game='vsav'"):
        expect("gfx tiles", _one(conn, "SELECT count(*) FROM gfx_tile WHERE game='vsav'"), 262144)
        expect("every piece tile has its pixels", _one(conn,
               "SELECT count(*) FROM piece_tile p LEFT JOIN gfx_tile g ON g.game=p.game AND g.tile=p.tile "
               "WHERE p.game='vsav' AND g.tile IS NULL"), 0)
    # hit vs block stun and the contact-tick event order (cps2/db/typed/hit_events.py; the frame-data tiddler)
    if _one(conn, "SELECT count(*) FROM stun_tick WHERE game='vsav'"):
        expect("the one byte that separates hit stun from block stun",
               [r[0] for r in conn.execute("SELECT field FROM stun_candidate WHERE game='vsav' "
                                           "AND verdict='SEPARATES'")], [0x144])
        expect("+0x144 non-zero on every strike-hit tick, zero on every block tick (throws excluded: it stays 0)",
               _one(conn, "SELECT sum((label='hit') <> (f144 <> 0)) FROM stun_tick WHERE game='vsav' "
                          "AND label IN ('hit','block') AND scenario <> 'throw'"), 0)
        # the phobos rule, recomputed per tick: block <=> +0x54 = 0xFF on a stun's first tick, else +0x140 in {2, 0x12}
        rule_bad = 0
        prev = {}
        for s, t, lab, f140, f054 in conn.execute(
                "SELECT scenario, tick, label, f140, f054 FROM stun_tick WHERE game='vsav' "
                "AND label IN ('hit','block') ORDER BY scenario, tick"):
            first = prev.get(s) != t - 1
            block = (f054 == 0xFF) if first else f140 in (0x02, 0x12)
            rule_bad += ("block" if block else "hit") != lab
            prev[s] = t
        expect("block stun <=> +0x54 = 0xFF at contact, then +0x140 in {0x02, 0x12} (every labelled tick)",
               rule_bad, 0)
    if _one(conn, "SELECT count(*) FROM hit_event WHERE game='vsav'"):
        expect("on a hit the collision tick (t = -1) writes P2 +0x144 at 0x01841C, then both hitstops (0x0188FE, "
               "0x018902)", [tuple(r) for r in conn.execute(
                   "SELECT player, pc, value FROM hit_event WHERE game='vsav' AND leg='hit' AND t=-1 AND kind='WRITE' "
                   "AND pc IN (0x01841C, 0x0188FE, 0x018902) ORDER BY ord")],
               [("P2", 0x01841C, "01"), ("P1", 0x0188FE, "0B"), ("P2", 0x018902, "0B")])
        expect("on a block the guarded branch writes +0x54 = 0xFF at 0x0183FC and never +0x144", _one(conn,
               "SELECT group_concat(printf('%06X:%s', pc, value)) FROM hit_event WHERE game='vsav' AND leg='block' "
               "AND kind='WRITE' AND pc IN (0x0183FC, 0x01841C)"), "0183FC:FF")
    if _one(conn, "SELECT count(*) FROM speed_pattern WHERE game='vsav'"):
        # cps2/db/typed/speed.py: the test menu's 7 GAME SPEED rows select pattern bytes 0 6 7 8 0 6 7 (0x00A7F0)
        expect("speed menu rows -> pattern bytes", [r[0] for r in conn.execute(
            "SELECT speed_byte FROM speed_setting WHERE game='vsav' ORDER BY menu_row")], [0, 6, 7, 8, 0, 6, 7])
        # pinned to the RULE: ticks per frame = 32 / (32 - set bits) exactly, for every pattern
        expect("ticks per frame == 32/(32-bits) for all 16 patterns", _one(conn,
            "SELECT count(*) FROM speed_pattern WHERE game='vsav' AND abs(ticks_per_frame - 32.0/(32-bits)) > 1e-6"), 0)
        expect("the four reachable ratios", [tuple(r) for r in conn.execute(
            "SELECT speed_byte, round(ticks_per_frame, 4) FROM speed_pattern WHERE game='vsav' AND reachable=1 "
            "ORDER BY speed_byte")], [(0, 1.0), (6, 1.2308), (7, 1.28), (8, 1.3333)])
        # corroboration only: nbneo-rr's MEASURED ratios over a finite window (1.0000 / 1.2297 / 1.2797 / 1.3328) land
        # slightly under the rule; each must be within 0.002 of it
        got = dict(conn.execute("SELECT speed_byte, ticks_per_frame FROM speed_pattern WHERE game='vsav' AND reachable=1"))
        meas = {0: 1.0000, 6: 1.2297, 7: 1.2797, 8: 1.3328}
        expect("ticks per frame within 0.002 of nbneo-rr's measurement", sorted(k for k in meas
               if k in got and abs(got[k] - meas[k]) <= 0.002), [0, 6, 7, 8])
        expect("normal speed: frames == ticks for every duration and start", _one(conn,
            "SELECT count(*) FROM tick_frames WHERE game='vsav' AND speed_byte=0 AND frames != ticks"), 0)
        expect("speed 6: 32 ticks are 26 frames from every start", _one(conn,
            "SELECT group_concat(DISTINCT frames) FROM tick_frames WHERE game='vsav' AND speed_byte=6 AND ticks=32"), "26")
    if _one(conn, "SELECT count(*) FROM normal_variant WHERE game='vsav'"):
        # tools/vsav_normal_variants.py: Felicia's punch thresholds are the PC-relative word table at 0x03EA86 (CODE view)
        expect("Felicia's close-punch thresholds (0x03EA74: cmp.w $130(a6),d1)", [tuple(r) for r in conn.execute(
            "SELECT button, threshold FROM normal_variant WHERE game='vsav' AND char_id=7 AND site=0x03EA74 "
            "ORDER BY slot")], [("LP", 36), ("MP", 36), ("HP", 32)])
        expect("characters whose decoded close normals equal the wiki seed's", _one(conn,
            "SELECT sum(agrees) || '/' || count(agrees) FROM normal_variant_wiki WHERE game='vsav'"), "13/15")
        expect("Zabel's normals are forward-held, all six buttons", _one(conn,
            "SELECT rom_command || '|' || rom_close FROM normal_variant_wiki WHERE game='vsav' AND char_id=4"),
            "HK,HP,LK,LP,MK,MP|")
    # collision boxes per frame (cps2/db/typed/boxes.py, tools/move_boxes.py; wiki "Move Boxes -- Hurt Boxes, Attack
    # Boxes and Damage from the ROM")
    if _one(conn, "SELECT count(*) FROM frame_box WHERE game='vsav'"):
        expect("every exported stock frame has its frame_box row", _one(conn,
               "SELECT count(*) FROM frame f JOIN animation a ON a.id = f.anim LEFT JOIN frame_box b ON "
               "b.game = a.game AND b.char_id = a.char_id AND b.record = f.record WHERE a.game='vsav' "
               "AND a.hack IS NULL AND b.record IS NULL"), 0)
        # phobos's published worked example (animation-pipeline tiddler): attack 0 0 5 6 0 0 0, hurt set 1 1 8 9 9 9 1
        expect("Demitri 5HP (near, 0x12D40A): attack ids and hurt sets per frame", tuple(conn.execute(
            "SELECT group_concat(attack_id, ' '), group_concat(hurt_set, ' ') FROM (SELECT attack_id, hurt_set "
            "FROM move_box WHERE game='vsav' AND char_id=1 AND anim_addr=0x12D40A ORDER BY ordinal)").fetchone()),
               ("0 0 5 6 0 0 0", "1 1 8 9 9 9 1"))
        expect("Demitri attack box 5: centre (-34, 60), radii 18 x 14, damage bytes 0x0E / 0x07", tuple(conn.execute(
            "SELECT addr, x, y, rx, ry, red_byte, white_byte FROM attack_box WHERE game='vsav' AND char_id=1 "
            "AND resolver='player' AND box_id=5").fetchone() or ()), (0x093EF4 + 5 * 32, -34, 60, 18, 14, 0x0E, 0x07))
        expect("Demitri hurt set 9 -> hurt ids 7 3 3, push 1", tuple(conn.execute(
            "SELECT hurt0, hurt1, hurt2, push FROM frame_box WHERE game='vsav' AND char_id=1 AND record=0x12D452"
            ).fetchone() or ()), (7, 3, 3, 1))
        expect("damage table: columns 16..31 are the level on every row", _one(conn,
               "SELECT count(*) FROM damage_level WHERE game='vsav' AND col >= 16 AND damage != level"), 0)
        expect("Morrigan's standing push box (id 1) is throw_reach's", tuple(conn.execute(
            "SELECT x, y, rx, ry FROM hurt_box WHERE game='vsav' AND char_id=5 AND resolver='player' AND kind='push' "
            "AND box_id=1").fetchone() or ()), (2, 36, 18, 37))
        # [MEASURED] cross-check: a frame's attack id is non-zero exactly on the measured active ticks. Recomputed
        # here from the tables (tools/move_boxes.py does the same from the files): startup and the first box id.
        # (the same animation start can sit in several tables: one animation row per start is walked)
        differ = []
        for cid, btn, stance, var, startup, anim in conn.execute(
                "SELECT char_id, button, stance, variant, startup, anim FROM normal_measured WHERE game='vsav' "
                "AND startup IS NOT NULL AND anim IS NOT NULL ORDER BY char_id, button, stance, variant").fetchall():
            aid = _one(conn, "SELECT min(id) FROM animation WHERE game='vsav' AND hack IS NULL AND char_id=? "
                             "AND addr=?", cid, anim)
            if aid is None:
                continue
            t = None
            ticks = 0
            for dur, atk in conn.execute("SELECT f.duration, b.attack_id FROM frame f JOIN frame_box b ON "
                                         "b.game = f.game AND b.char_id = ? AND b.record = f.record WHERE f.anim = ? "
                                         "ORDER BY f.ordinal", (cid, aid)):
                if atk:
                    t = ticks + 1
                    break
                ticks += dur
            if t != startup:
                differ.append((cid, btn, stance, var))
        expect("measured startup == ticks before the first frame with an attack id, + 1 (all but Aulbath 5HP)",
               differ, [(9, "HP", "standing", "one")])
    return bad


GAMES = {"vsav": vsav}


def check(conn, g: str) -> list[str]:
    return counts(conn, g) + (GAMES[g](conn) if g in GAMES else [])

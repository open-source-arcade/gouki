#!/usr/bin/env python3
"""Every exported VSAV animation frame's hurt boxes and attack box, and each attack box's 32-byte record (box and
damage bytes), decoded from the ROM -- games/vsav/move-boxes.json.

    python3 tools/move_boxes.py --write              # regenerate games/vsav/move-boxes.json
    python3 tools/move_boxes.py --check              # == a fresh generation, AND the cross-checks below hold
    python3 tools/move_boxes.py --check --sabotage   # zero one active frame's attack id: both must fail
    python3 tools/move_boxes.py --frames ANIM_ADDR   # one animation, frame by frame

WHAT IS READ [ROM; the chain and every PC are in cps2/boxes.py, the pack's [move_box] section and the wiki tiddler
"Move Boxes -- Hurt Boxes, Attack Boxes and Damage from the ROM"]. For each frame record of games/vsav/anims.json:
the s16 hurt-set index at +0x08 and the u8 attack-box id at +0x0A. The hurt set is resolved through the object's
scheme table to four ids (hurt 0/1/2, push) and each id to its 8-byte box; the attack id to its 32-byte record.
Player animations (anim-index / anim-attacks / anim-throw) resolve through the char-id directories; anim-projectile
animations through the projectile directories (the same object byte +0x9C indexes the projectile animation table
0x0BD07A at 0x0545A0 and the projectile box tables at 0x0546E0).

CROSS-CHECKS (--check fails on any change, in either direction -- the expected differences are pinned, not ignored)
  * TABLE.BOX_HEADERS (tools/vsav_names.py, measured by throw_reach) == the pack's player_dir.
  * the damage table's columns 16..31 equal the row number on all 32 rows (so a level reads as damage there).
  * every anims.json animation start == its table entry under the game's SIGNED offset (0x027EE0 movew + lea
    (0,d0:w)); any that does not is pinned in TABLE_DIFFER (none since the export resolves starts signed).
  * MEASURED: for every row of games/vsav/frame-data-measured.json whose animation was exported, the frames whose
    attack id is non-zero must give the measured startup (ticks before the first one + 1), the measured active runs
    (consecutive frames with the same id merged, durations summed) and the measured box ids. The rows that disagree
    are pinned in MEASURED_DIFFER.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import boxes, dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools.vsav_names import TABLE  # noqa: E402

ANIMS = ROOT / "games" / "vsav" / "anims.json"
MEASURED = ROOT / "games" / "vsav" / "frame-data-measured.json"
OUT = ROOT / "games" / "vsav" / "move-boxes.json"
RESOLVER = {"anim-index": "player", "anim-attacks": "player", "anim-throw": "player", "anim-projectile": "projectile"}
# the animation tables the exported animations come from, indexed by char id (player) or +0x9C (projectile)
ANIM_TABLE = {"anim-index": 0x0BCE7A, "anim-attacks": 0x0BCEFA, "anim-throw": 0x0BCFFA, "anim-projectile": 0x0BD07A}

# [ROM] anims.json animations whose start is NOT the table entry under the game's signed offset. Was Sasquatch
# anim-attacks 30 and 31 (phobos's walk read the offset unsigned: 0x1FCE26 = base 0x1EED80 + 0xE0A6; the game's
# lea (0,d0:w) lands on 0x1ECE26); tools/vsav_anim_export.py now resolves every player-table start signed, so none.
TABLE_DIFFER = set()

# [MEASURED] frame-data rows where the exported animation's attack-id frames do NOT reproduce the measurement --
# (slug, stance, button, variant). OPEN, not chased: held / looping animations (the export walks one pass) and one
# startup off by one. See the wiki tiddler.
MEASURED_DIFFER = {
    ("anakaris", "standing", "HP", "one"), ("felicia", "standing", "HK", "far"),
    ("bishamon", "crouching", "HP", "one"), ("bishamon", "jumping", "LP", "neutral"),
    ("aulbath", "standing", "HP", "one"), ("leilei", "standing", "HP", "far"), ("leilei", "crouching", "HP", "one"),
    # [MEASURED 2026-12-22 probes/nbneo/anim-pointer-trace.lua] the game switches to 0x21AA92 before this animation's
    # last record (0x219E66 is the last shown), so one active tick fewer than the animation holds.
    ("leilei", "jumping", "HP", "neutral"), ("leilei", "jumping", "HP", "back"),
}
SABOTAGE_ROW = ("demitri", "standing", "HP", "near")

FIELDS = {
    "frame record +0x08": "s16 hurt-set index: x4 into the scheme table (0x027EF0/0x027EF4); its 4 bytes go to "
                          "+0x94..+0x97 (0x027F02). The hit test refuses a defender whose record has 0 here "
                          "(0x018078 tst.w 8(a0) / beq). [ROM]",
    "frame record +0x0A": "u8 attack-box id: 0 = no attack box (0x0180AA beq); else x32 into the attack table "
                          "(0x0180AE lsl #5, 0x0180B0 movea 0x8C(a6)). [ROM]",
    "scheme entry": "4 bytes: hurt id for the +0x80 table (hit test 0x018110), +0x84 table (0x018164), +0x88 table "
                    "(0x0181BA) -- id 0 = that box absent (beq); push id (+0x97, push/throw test 0x02945C). [ROM]",
    "box": "s16 x offset, s16 y offset, u16 x radius, u16 y radius: centre + radii; x offset negated when the owner's "
           "+0x0B is set; overlap when |dx| <= rA + rB and |dy| <= rA + rB (0x019172, bhi = miss). [ROM]",
    "attack +0x00..+0x07": "the attack box, same 8-byte form, read by 0x019172 through a3. [ROM]",
    "attack +0x08": "damage byte A ('red' in phobos / MBD): low 5 bits = row of the damage table (0x018B8E); bit 5 "
                    "set = column 0 instead of the attacker's +0x3B3 column (0x018B96); bit 7 tested at 0x018ACC "
                    "(clamps +0x50 to +0x138 -- meaning OPEN). Its damage is subtracted from BOTH +0x50 and +0x52 "
                    "(0x018AC0, 0x018AC8). [ROM]",
    "attack +0x09": "damage byte B ('white'): same decode (0x018A1E -> 0x018B8C); skipped when the defender's +0x11C "
                    "is set (0x018A18); subtracted from +0x52 only (0x018AC8). [ROM]",
    "attack +0x10": "hit tag: compared with the defender's +0x6C[attacker +0x70] -- equal = no hit (0x0180B8..0x0180D0) "
                    "-- and stored there on a hit (0x01827C). [ROM]",
    "attack, other bytes": "kept raw (the record's `raw`). Read sites in the hit routine, meaning OPEN: +0x0C (0x01828E "
                           "-> bsr 0x018968), +0x0D (0x018402, 0x018816), +0x0E (0x018854), +0x0F (-> defender +0x5A, "
                           "0x018288), +0x11 (-> the spawned hit-spark object's +0x59, 0x018F42), +0x12 (spark kind "
                           "table index, 0x018EFC), +0x13 (0x0188BC), +0x14 (0x018984), +0x16 (0x0186B0), +0x17 "
                           "(compared with many constants from 0x0180DC; -> defender +0x54 0x01868C), +0x18 (0x018FC2), "
                           "+0x19 (-> defender +0x56, 0x018282), +0x1A (0x018C36), +0x1B (0x018954), +0x1C (added to "
                           "defender +0x161, 0x0182B4), +0x1D (0x018314), +0x1E (-> defender +0x1A4, 0x018426), +0x1F "
                           "(0x01914E). [ROM read sites]",
}


def load_rom(pack):
    p = dasm._image_path(pack, "data")
    if not p.exists():
        return None
    return p.read_bytes()


def build(rom, lay, anims):
    out = {}
    for name, c in anims["characters"].items():
        cid = c["char_id"]
        tabs, records, schemes, hurt, attack = {}, {}, {}, {}, {}
        for a in c["animations"]:
            res = RESOLVER[a["table"]]
            if res not in tabs:
                t = boxes.tables(rom, lay, cid, res)
                tabs[res] = t
                schemes[res], hurt[res], attack[res] = {}, {k: {} for k in ("0", "1", "2", "push")}, {}
            t = tabs[res]
            for f in a["frames"]:
                rec = int(f["record"], 16)
                key = "0x%06X" % rec
                hs, aid = boxes.frame_ids(rom, lay, rec)
                prev = records.get(key)
                if prev is not None and prev[0] != res:
                    raise SystemExit("move_boxes: record %s of %s reached by both resolvers" % (key, name))
                records[key] = [res, hs, aid]
                ids = boxes.scheme(rom, lay, t, hs)
                schemes[res][str(hs)] = list(ids)
                for k, bid in zip(("0", "1", "2", "push"), ids):
                    if bid and str(bid) not in hurt[res][k]:
                        base = t.push if k == "push" else t.hurt[int(k)]
                        hurt[res][k][str(bid)] = list(boxes.box(rom, base + lay.hurt_stride * bid))
                if aid and str(aid) not in attack[res]:
                    ad = t.attack + lay.attack_stride * aid
                    raw = rom[ad:ad + lay.attack_stride]
                    attack[res][str(aid)] = {"addr": "0x%06X" % ad, "box": list(boxes.box(rom, ad)),
                                             "red": raw[8], "white": raw[9], "tag": raw[0x10], "raw": raw.hex().upper()}
        out[name] = {
            "char_id": cid,
            "tables": {r: {"directory": "0x%06X" % t.directory, "schemes": "0x%06X" % t.schemes,
                           "hurt": ["0x%06X" % h for h in t.hurt], "push": "0x%06X" % t.push,
                           "attack": "0x%06X" % t.attack} for r, t in sorted(tabs.items())},
            "records": dict(sorted(records.items())),
            "schemes": {r: dict(sorted(v.items(), key=lambda kv: int(kv[0]))) for r, v in sorted(schemes.items())},
            "hurt_boxes": {r: {k: dict(sorted(v.items(), key=lambda kv: int(kv[0]))) for k, v in hv.items()}
                           for r, hv in sorted(hurt.items())},
            "attack_boxes": {r: dict(sorted(v.items(), key=lambda kv: int(kv[0]))) for r, v in sorted(attack.items())},
        }
    return out


def table_differ(rom, anims):
    bad = set()
    for name, c in anims["characters"].items():
        for a in c["animations"]:
            t = boxes.u32(rom, ANIM_TABLE[a["table"]] + 4 * c["char_id"])
            if t + boxes.s16(rom, t + 2 * a["index"]) != int(a["addr"], 16):
                bad.add((name, a["table"], a["index"]))
    return bad


def measured_differ(chars, anims, measured):
    """-> (rows compared, set of differing row keys)."""
    by = {}
    for name, c in anims["characters"].items():
        for a in c["animations"]:
            by.setdefault((c["char_id"], int(a["addr"], 16)), (name, a))
    n, bad = 0, set()
    for r in measured["rows"]:
        hit = by.get((r["char_id"], int(r["anim"], 16))) if r.get("anim") else None
        if hit is None:
            continue
        name, a = hit
        recs = chars[name]["records"]
        t, first, runs, prev = 0, None, [], 0
        for f in a["frames"]:
            aid = recs[f["record"] if f["record"].startswith("0x") else "0x" + f["record"]][2]
            if aid:
                if first is None:
                    first = t
                if aid == prev:
                    runs[-1][1] += f["duration"]
                else:
                    runs.append([aid, f["duration"]])
            prev = aid
            t += f["duration"]
        n += 1
        got = (None if first is None else first + 1, ",".join(str(d) for _, d in runs) or None,
               ",".join("%02X" % i for i, _ in runs) or None)
        if got != (r.get("startup"), r.get("active_runs"), r.get("box_ids")):
            bad.add((r["slug"], r["stance"], r["button"], r.get("variant")))
    return n, bad


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--frames", metavar="ANIM_ADDR")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    pack = load_pack("vsav")
    rom = load_rom(pack)
    if rom is None:
        print("move_boxes: no vsav data-view image (.cache/vsav/program-data.bin); SKIP")
        return 77
    lay = boxes.layout_from_pack(pack)
    anims = json.loads(ANIMS.read_text())
    measured = json.loads(MEASURED.read_text())
    chars = build(rom, lay, anims)

    if a.frames:
        want = int(a.frames, 16)
        for name, c in anims["characters"].items():
            for an in c["animations"]:
                if int(an["addr"], 16) != want:
                    continue
                print("%s %s[%d] %s" % (name, an["table"], an["index"], an["addr"]))
                ch = chars[name]
                for k, f in enumerate(an["frames"]):
                    res, hs, aid = ch["records"][f["record"]]
                    ids = ch["schemes"][res][str(hs)]
                    ab = ch["attack_boxes"][res].get(str(aid))
                    print("  %2d %s dur %2d  hurt set %3d -> ids %s  attack %3d %s" % (
                        k, f["record"], f["duration"], hs, ids, aid,
                        "" if ab is None else "box %s red 0x%02X white 0x%02X" % (ab["box"], ab["red"], ab["white"])))
                return 0
        print("move_boxes: no exported animation at %s" % a.frames)
        return 1

    if a.sabotage:   # zero the attack id of the first active frame of one measured normal
        row = next(r for r in measured["rows"] if (r["slug"], r["stance"], r["button"], r.get("variant")) == SABOTAGE_ROW)
        for name, c in anims["characters"].items():
            for an in c["animations"]:
                if c["char_id"] == row["char_id"] and int(an["addr"], 16) == int(row["anim"], 16):
                    recs = chars[name]["records"]
                    k = next(f["record"] for f in an["frames"] if recs[f["record"]][2])
                    recs[k] = [recs[k][0], recs[k][1], 0]
                    print("move_boxes: SABOTAGE -- %s record %s attack id set to 0" % (name, k))
    doc = {"_generator": "tools/move_boxes.py", "fields": FIELDS,
           "damage_table": {"addr": "0x%06X" % lay.damage_table, "rows": boxes.damage_rows(rom, lay)},
           "characters": chars}
    text = json.dumps(doc, separators=(",", ":")) + "\n"
    if a.write:
        OUT.write_text(text)
    bad = []
    if TABLE.BOX_HEADERS != lay.player_dir:
        bad.append("TABLE.BOX_HEADERS 0x%06X != [move_box] player_dir 0x%06X" % (TABLE.BOX_HEADERS, lay.player_dir))
    rows = doc["damage_table"]["rows"]
    ident = [r for r, row in enumerate(rows) if row[16:] != [r] * 16]
    if ident:
        bad.append("damage table: columns 16..31 are not the row number on rows %s" % ident)
    td = table_differ(rom, anims)
    if td != TABLE_DIFFER:
        bad.append("animation starts off the signed table entry: %s (pinned %s)" % (sorted(td), sorted(TABLE_DIFFER)))
    n, md = measured_differ(chars, anims, measured)
    if md != MEASURED_DIFFER:
        bad.append("measured frame data: differing rows %s, pinned %s" % (sorted(md - MEASURED_DIFFER),
                                                                         sorted(MEASURED_DIFFER - md)))
    if a.check and (not OUT.exists() or OUT.read_text() != text):
        bad.append("%s differs from a fresh generation (run --write)" % OUT.relative_to(ROOT))
    nrec = sum(len(c["records"]) for c in chars.values())
    natk = sum(len(v) for c in chars.values() for v in c["attack_boxes"].values())
    nhurt = sum(len(b) for c in chars.values() for hv in c["hurt_boxes"].values() for b in hv.values())
    for b in bad:
        print("move_boxes: " + b)
    print("move_boxes %s -- %d frame records, %d attack records, %d hurt/push boxes; measured rows: %d compared, "
          "%d agree, %d pinned as differing" % ("ok" if not bad else "FAIL", nrec, natk, nhurt, n, n - len(md),
                                                 len(MEASURED_DIFFER)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""How far a VSAV throw reaches, computed from the ROM: the thrower's throw box against the opponent's push box.

    python3 tools/throw_reach.py                       # every measured normal throw vs every standing opponent
    python3 tools/throw_reach.py --box 0x05 78         # one throw box (char id, box id), vs every opponent
    python3 tools/throw_reach.py --check               # the ROM reach must equal every measured edge (see MEASURED)

[ROM] ROUTINE.THROW_TEST (0x029406) looks the throw's box id up in the thrower's PLAYER.MOVE_DATA_TABLE
(entry = id * 32) and tests it against the opponent's push box (PLAYER.PUSH_BOX_TABLE, id PLAYER.PUSH_BOX_ID,
entry = id * 8) with ROUTINE.BOX_OVERLAP (0x019172). A box is four words: x offset, y offset, x radius, y radius;
the x offset is negated when the owner faces right (PLAYER.FACING set). The test passes when, in x and in y,
the gap between the two box centres is no more than the sum of the radii (`bhi` = refuse only when greater).
Both tables come from the character's box header (0x028DF0): header = long at TABLE.BOX_HEADERS + 4 * char id;
the push table is header + signed word at header+6, the attack/throw table header + signed word at header+8.

Reach, for a thrower at x1 facing right (offset negated) and the opponent at x2 = x1 + dx facing left (offset as
stored), both on the ground: the throw box's centre is x1 - throw.xo, the push box's x2 + push.xo, so
    throws  <=>  |dx + push.xo + throw.xo| <= throw.xr + push.xr   (and the y test)
and the largest dx that throws is   throw.xr + push.xr - throw.xo - push.xo   (a forward box has a NEGATIVE
stored xo). Mirrored, the same holds the other way round.
The data view is used throughout: every one of these reads is through an address register, not PC-relative.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools.vsav_names import TABLE  # noqa: E402

ROSTER = {0x00: "Bulleta", 0x01: "Demitri", 0x02: "Gallon", 0x03: "Victor", 0x04: "Zabel", 0x05: "Morrigan",
          0x06: "Anakaris", 0x07: "Felicia", 0x08: "Bishamon", 0x09: "Aulbath", 0x0A: "Sasquatch", 0x0C: "Q-Bee",
          0x0D: "Lei-Lei", 0x0E: "Lilith", 0x0F: "Jedah"}
STANDING_PUSH_ID = 1    # [MEASURED] PLAYER.PUSH_BOX_ID while standing idle, all 15 (probes/nbneo/throw-box-tables.lua)

# [MEASURED] probes/nbneo/throw-range.lua: (thrower char id, button) -> (throw box id the game passed to THROW_TEST,
# largest gap that threw vs a standing Morrigan, read inside THROW_TEST). Sweep of 2026-10-04 (forward + HP / HK,
# normal speed); --check compares each with the ROM reach. Absent pairs never reached THROW_TEST (see the wiki).
MEASURED = {
    (0x00, 'hp'): (45, 44),
    (0x01, 'hk'): (58, 44),
    (0x01, 'hp'): (60, 44),
    (0x02, 'hk'): (49, 52),
    (0x02, 'hp'): (48, 52),
    (0x03, 'hk'): (80, 55),
    (0x03, 'hp'): (64, 55),
    (0x04, 'hk'): (71, 52),
    (0x04, 'hp'): (75, 52),
    (0x05, 'hk'): (98, 44),
    (0x05, 'hp'): (78, 44),
    (0x07, 'hk'): (41, 52),
    (0x07, 'hp'): (38, 52),
    (0x08, 'hp'): (38, 56),
    (0x09, 'hp'): (59, 55),
    (0x0A, 'hp'): (45, 60),
    (0x0C, 'hp'): (32, 44),
    (0x0D, 'hk'): (43, 50),
    (0x0D, 'hp'): (43, 50),
    (0x0E, 'hp'): (43, 44),
    (0x0F, 'hp'): (33, 54),
}


# [MEASURED] command throws (probes/nbneo/throw-range.lua PROBE_CMD=1, 2026-10-04): the special-move handlers that
# call THROW_TEST themselves with the box id below (read from each handler); same shape as MEASURED.
COMMAND = {
    (0x00, 'Sentimental Typhoon 6324+HP'): (49, 48),
    (0x01, 'Negative Stolen 360+HP'): (62, 48),
    (0x02, 'Wild Circular 6324+HK'): (51, 56),
    (0x04, 'Skull Punish 6324+HP'): (73, 56),
    (0x05, 'Vector Drain 6324+HP'): (91, 48),
    (0x07, 'Hell Cat 6324+HK'): (44, 56),
    (0x08, 'Command Throw 360+HP'): (43, 60),
    (0x09, 'Crystal Lancer 6324+HP'): (44, 59),
    (0x09, "Gem's Anger 6324+HK"): (41, 59),
    (0x0C, 'OM 6324+HP'): (37, 48),
    (0x0D, 'Houtengeki 6324+HP'): (50, 54),
    (0x0F, 'San Bassale 6324+HK'): (35, 62),
    (0x03, 'Gerdenheim 3 720+LK+MK'): (118, 79),
    (0x0A, 'Big Sledge 720+LK+MK'): (40, 80),
}

# [MEASURED] air throws (probes/nbneo/throw-range.lua PROBE_AIR=1): (thrower char id, button) -> (box id passed to
# ROUTINE.AIR_THROW_TEST, the DEFENDER's push-box id at the test -- an airborne Morrigan presents a different push
# box from the standing one -- and the largest gap that threw). Sweep of 2026-10-04: forward + HP / HK at the
# top of a straight jump, both players jumping together, P2 held at P1's height.
AIR = {
    (0x00, 'hp'): (47, 3, 43),
    (0x01, 'hp'): (61, 3, 43),
    (0x02, 'hp'): (50, 3, 51),
    (0x04, 'hp'): (72, 3, 51),
    (0x05, 'hp'): (85, 3, 43),
    (0x07, 'hp'): (42, 3, 51),
    (0x08, 'hp'): (39, 3, 55),
    (0x09, 'hp'): (48, 3, 54),
    (0x0C, 'hp'): (35, 3, 43),
    (0x0D, 'hp'): (44, 3, 49),
    (0x0E, 'hp'): (45, 3, 43),
    (0x0F, 'hp'): (34, 3, 52),
    (0x0A, 'hp'): (69, 3, 60),
}

# [MEASURED] the SMALLEST gap that throws, where the ROM says there is one (a narrow box centred well ahead):
# (thrower, label) -> (box id, defender push id, smallest gap). Sasquatch's air throw: 11 refuses, 12 throws.
MINIMUM = {
    (0x0A, "air hp"): (69, 3, 12),
}

class Rom:
    def __init__(self):
        self.pack = load_pack("vsav")
        self.data = dasm._image_path(self.pack, "data").read_bytes()

    def word(self, a, signed=True):
        return int.from_bytes(self.data[a:a + 2], "big", signed=signed)

    def long(self, a):
        return int.from_bytes(self.data[a:a + 4], "big")

    def header(self, cid):
        return self.long(TABLE.BOX_HEADERS + 4 * cid)

    def push_table(self, cid):
        h = self.header(cid)
        return h + self.word(h + 6)

    def throw_table(self, cid):
        h = self.header(cid)
        return h + self.word(h + 8)

    def box(self, a):
        return {"xo": self.word(a), "yo": self.word(a + 2), "xr": self.word(a + 4, False), "yr": self.word(a + 6, False)}

    def throw_box(self, cid, bid):
        return self.box(self.throw_table(cid) + 32 * bid)

    def push_box(self, cid, pid=STANDING_PUSH_ID):
        return self.box(self.push_table(cid) + 8 * pid)


def reach_min(t, p):
    """smallest dx that passes the x test (<= 0: no minimum -- the defender can be as close as push boxes allow)."""
    return -t["xo"] - p["xo"] - (t["xr"] + p["xr"])


def reach(t, p):
    """largest dx that passes the x test, and whether the y test passes with both on the ground (same y)."""
    return t["xr"] + p["xr"] - t["xo"] - p["xo"], abs(t["yo"] - p["yo"]) <= t["yr"] + p["yr"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", nargs=2, metavar=("CHAR_ID", "BOX_ID"))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    rom = Rom()
    if a.box:
        cid, bid = int(a.box[0], 0), int(a.box[1], 0)
        t = rom.throw_box(cid, bid)
        print("%s throw box %d: %s" % (ROSTER[cid], bid, t))
        for oc, on in ROSTER.items():
            dx, y = reach(t, rom.push_box(oc))
            print("  vs %-9s push %s  max dx %d%s" % (on, rom.push_box(oc), dx, "" if y else "  (y test FAILS)"))
        return 0
    bad = 0
    rows = [(k, (b, STANDING_PUSH_ID, m)) for k, (b, m) in sorted(MEASURED.items()) + sorted(COMMAND.items())]
    rows += [((c, "air " + b), v) for (c, b), v in sorted(AIR.items())]
    for (cid, btn), (bid, pid, dx_meas) in rows:
        dx, y = reach(rom.throw_box(cid, bid), rom.push_box(0x05, pid))
        ok = dx == dx_meas and y
        bad += not ok
        if not a.check or not ok:
            print("%-9s %-28s box %3d  ROM max dx vs Morrigan %4d  measured %4s  %s" % (
                ROSTER[cid], btn, bid, dx, dx_meas, "ok" if ok else "DIFFERS"))
    for (cid, lab), (bid, pid, lo_meas) in sorted(MINIMUM.items()):
        lo = reach_min(rom.throw_box(cid, bid), rom.push_box(0x05, pid))
        ok = lo == lo_meas
        bad += not ok
        rows.append(None)
        if not a.check or not ok:
            print("%-9s %-28s box %3d  ROM min dx vs Morrigan %4d  measured %4s  %s" % (
                ROSTER[cid], lab + " (minimum)", bid, lo, lo_meas, "ok" if ok else "DIFFERS"))
    if a.check:
        if not MEASURED:
            print("throw_reach: no measurements to check")
            return 1
        print("throw_reach %s -- %d measured edge(s), %d differ from the ROM" % ("ok" if not bad else "FAIL", len(rows), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""The interaction dictionary: every measured interaction as a playable record -- the data a tour plays.

    python3 tools/interaction_dictionary.py --write            # regenerate games/vsav/interactions/*.lua
    python3 tools/interaction_dictionary.py --check            # the committed files must equal a fresh generation
    python3 tools/interaction_dictionary.py --check --sabotage # perturb one generated record: MUST exit 1

WHY. Every gouki check already has the shape of a tour step: a fixture, setup pokes, an input in notation, a
witness (a ROM address hooked + a predicate), a ROM-predicted outcome, and a BOUNDARY PAIR -- the two closest
setups that come out differently (throws at gap 44, not at 45). A tour player (nbneo-rr's, proposed 2026-10-04)
loads one record and plays the pair as two forks from one state. This file holds FACTS only: nothing here runs.

FAMILIES (one generated Lua file each, under games/vsav/interactions/):
  throw-range  -- from tools/throw_reach.py: normal, command, 720 and air throws, and measured minimum ranges.
                  expected = the ROM's edge; `measured` = the probe's, equal for every record (--check there).

Record fields (Lua table), shaped with nbneo-rr (2026-10-04):
  id, family, claim (wiki tiddler title, for the caption)
  evidence  -- PER ENTRY: kind ('measured' | 'rom'), rom_agrees, probe, mode, on, defender, speed
  thrower / defender (slug + char id), fixture
  input (notation), input_kind, input_timing (how it was entered when measured -- see INPUT_TIMING)
  setup     -- POKES (stocks, both_airborne, same_height); every gap is a poke too: caption them as constructed
  witness   -- an EDGE, not a level: {kind='edge', trigger={exec, a6, d0}, success={exec, a6, same_call_as}}
  edge ('max' | 'min'), legs = { {gap, expected='throws'}, {gap, expected='no throw'} } -- each side labelled
  cost      -- only where established (the 720s: one stock, spent even on a whiff); ABSENT means not established
  measured_gap, notes
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import throw_reach as TR  # noqa: E402
from tools.vsav_names import ROUTINE  # noqa: E402

OUT = ROOT / "games" / "vsav" / "interactions"
CLAIM = "Throw Range — Throw Boxes, Push Boxes, and the 12-Pixel Rule"
SLUG = {0x00: "bulleta", 0x01: "demitri", 0x02: "gallon", 0x03: "victor", 0x04: "zabel", 0x05: "morrigan",
        0x06: "anakaris", 0x07: "felicia", 0x08: "bishamon", 0x09: "aulbath", 0x0A: "sasquatch", 0x0C: "qbee",
        0x0D: "leilei", 0x0E: "lilith", 0x0F: "jedah"}
DEFENDER = 0x05          # every throw-range measurement was against Morrigan (the fixtures' P2)


def fixture(cid):
    return "fixtures/vsavj/vsavj_kd_%s_down.nbs" % SLUG[cid]


PROBE = "probes/nbneo/throw-range.lua"
MEASURED_ON = "2026-10-04"

# How each kind of input was entered when it was measured -- the timing the probes learned, kept beside the data
# (a tour that enters it differently may not reproduce the edge). Keys are the record's `input_kind`.
INPUT_TIMING = {
    "normal": "forward held 2 frames, then forward + the button on one frame; the thrower may walk on the held "
              "forward, so the gap is held by poke until the test runs",
    "6324": "each direction digit held 2 frames, the last digit together with the button; MP/HP or MK/HK only "
            "(LP/LK are refused before the range test)",
    "360": "ring 7 8 9 6 3 2 1 4, one frame a step, ending the frame before the button, entered while still getting "
           "up (button on the first standing frame + 1) so its up-directions cannot start a jump; MP/HP only",
    "720": "the 360 ring twice, then LK+MK together, with one stock poked; the ring must not end on up-forward "
           "(that starts a jump) and must fit before the button (a short get-up loses its first steps)",
    "air": "both players press up together for 2 frames (straight jump); 24 frames after take-off, forward held 2 "
           "frames then forward + HP; the thrower's own code requires a punch and height >= 0x40 above the floor "
           "(Morrigan's gate, 0x038AD4); P2 held at P1's height by poke",
}


def throw_records():
    rom = TR.Rom()
    recs = []

    def rec(cid, kind, label, inp, input_kind, box, pid, edge, measured, setup, test, cost, notes):
        t, p = rom.throw_box(cid, box), rom.push_box(DEFENDER, pid)
        gap = TR.reach(t, p)[0] if edge == "max" else TR.reach_min(t, p)
        if gap != measured:
            raise SystemExit("%s %s: ROM edge %d but measured %s -- the dictionary only carries agreed edges" % (SLUG[cid], label, gap, measured))
        pas, fail = (gap, gap + 1) if edge == "max" else (gap, gap - 1)
        r = {
            "id": "throw-range/%s/%s/%s" % (SLUG[cid], kind, label.lower().replace(" ", "-")),
            "family": "throw-range", "claim": CLAIM,
            # PROVENANCE, per entry: both the ROM's edge and the probe's, and they agree (generation refuses otherwise)
            "evidence": {"kind": "measured", "rom_agrees": True, "probe": PROBE, "mode": kind, "on": MEASURED_ON,
                         "defender": SLUG[DEFENDER], "speed": "normal"},
            "thrower": SLUG[cid], "thrower_id": cid, "defender": SLUG[DEFENDER], "defender_id": DEFENDER,
            "fixture": fixture(cid), "input": inp, "input_kind": input_kind, "input_timing": INPUT_TIMING[input_kind],
            "setup": setup,
            # THE WITNESS IS AN EDGE, NOT A LEVEL: the test routine is CALLED for the thrower with this box id, and in
            # that same call its success exit runs. Reading a value at an address is not a witness here.
            "witness": {"kind": "edge",
                        "trigger": {"exec": test, "a6": "thrower", "d0": box},
                        "success": {"exec": ROUTINE.THROW_TEST_ACCEPT, "a6": "thrower", "same_call_as": "trigger"},
                        "defender_push_box": pid},
            "edge": edge,
            # each leg says which side it is: a mislabelled fork pair proves the opposite of its caption
            "legs": [{"gap": pas, "expected": "throws"}, {"gap": fail, "expected": "no throw"}],
            "measured_gap": measured, "notes": notes,
        }
        if cost is not None:
            r["cost"] = cost          # absent = not established (never zero by default)
        recs.append(r)

    for (cid, btn), (box, meas) in sorted(TR.MEASURED.items()):
        rec(cid, "normal", btn, "6+" + btn.upper(), "normal", box, TR.STANDING_PUSH_ID, "max", meas, {},
            ROUTINE.THROW_TEST, None, "normal throw: 12 px past the thrower's push box")
    for (cid, label), (box, meas) in sorted(TR.COMMAND.items()):
        name, inp = label.rsplit(" ", 1)
        kind = "720" if inp.startswith("720") else ("360" if inp.startswith("360") else "6324")
        cost = {"stocks": 1, "spent_on_whiff": True, "evidence": "rom+observed"} if kind == "720" else None
        rec(cid, "command", name, inp, kind, box, TR.STANDING_PUSH_ID, "max", meas,
            {"stocks": 1} if kind == "720" else {}, ROUTINE.THROW_TEST, cost,
            "720: tested later in the move; the stock is spent even on a whiff" if kind == "720"
            else "command throw: MP/HP or MK/HK only; 16 px past the push box")
    for (cid, btn), (box, pid, meas) in sorted(TR.AIR.items()):
        rec(cid, "air", btn, "j.6+" + btn.upper(), "air", box, pid, "max", meas, {"both_airborne": True, "same_height": True},
            ROUTINE.AIR_THROW_TEST, None, "air throw: against the defender's AIR push box")
    for (cid, label), (box, pid, meas) in sorted(TR.MINIMUM.items()):
        btn = label.split()[-1]
        rec(cid, "air-minimum", btn, "j.6+" + btn.upper(), "air", box, pid, "min", meas,
            {"both_airborne": True, "same_height": True}, ROUTINE.AIR_THROW_TEST, None,
            "minimum range: too close and the defender is behind the narrow box")
    return recs


def lua(v, ind=""):
    if isinstance(v, dict):
        if not v:
            return "{}"
        inner = ind + "  "
        return "{\n" + "".join("%s%s = %s,\n" % (inner, k, lua(v[k], inner)) for k in v) + ind + "}"
    if isinstance(v, (list, tuple)):
        inner = ind + "  "
        return "{\n" + "".join("%s%s,\n" % (inner, lua(x, inner)) for x in v) + ind + "}"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return "0x%06X" % v if v > 0xFFFF else str(v)
    if v is None:
        return "nil"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def render(family, recs):
    head = ("-- GENERATED by tools/interaction_dictionary.py -- do not edit; --check fails on any difference.\n"
            "-- The %s interactions as playable records (see that tool's docstring for the fields). Data only.\n"
            "-- `setup` and the gaps are POKES: a tour must caption them as constructed situations.\n"
            "-- %d records.\n" % (family, len(recs)))
    return head + "return {\n" + "".join("  %s,\n" % lua(r, "  ") for r in recs) + "}\n"


# Input timing the probes MEASURED, beyond the throw kinds above -- the rules an input compiler must honour.
# Each: rule, evidence, where it was learned. Rendered as games/vsav/interactions/input-rules.lua.
INPUT_RULES = [
    {"id": "two-buttons-one-frame", "rule": "a two-button meter move or ES special needs both buttons pressed on "
     "the SAME frame; one button alone is refused by 0x02923A (meter moves) or gives the ordinary special (ES)",
     "evidence": "measured", "where": "probes/nbneo/meter-move-gates.lua; probes/nbneo/es-special-gates.lua"},
    {"id": "down-down-button-a-tick-later", "rule": "22 + button: the recogniser 0x02A030 takes one pattern step "
     "per tick and each needs a NEW press (+0x1AC); pattern 0x02A6A8 (data view) = down, down, button. Press the "
     "button one frame AFTER the second down -- on the same frame it satisfies only the down step",
     "evidence": "measured+rom", "where": "probes/nbneo/meter-move-gates.lua (split = true)"},
    {"id": "rotation-from-up-back", "rule": "360 / 720: start the ring at up-back (7 8 9 6 3 2 1 4) so it ends on "
     "back; a ring ending on up-forward starts a jump (sub-state 0x0A) and the button lands in pre-jump. From "
     "standing the up-steps jump -- enter the ring while still getting up",
     "evidence": "measured", "where": "probes/nbneo/meter-move-gates.lua; probes/nbneo/throw-range.lua"},
    {"id": "ring-must-fit", "rule": "a ring scheduled before frame 1 after a savestate load silently loses its "
     "first steps (Sasquatch's 29-frame get-up vs a 32-frame ring); use one frame per step or press later",
     "evidence": "measured", "where": "probes/nbneo/meter-move-gates.lua (PROBE_STEP)"},
    {"id": "charge-finishes-after-standing", "rule": "a charge move entered from a knockdown needs its charge "
     "time to complete; Thunder Break ([2]8) came out pressed 70 frames after standing, not at 6",
     "evidence": "measured", "where": "probes/nbneo/meter-move-gates.lua"},
    {"id": "command-throw-buttons", "rule": "command throws accept MP/HP or MK/HK only; the handler tests the "
     "press against 6 / 0x60 before the range test", "evidence": "rom+measured",
     "where": "probes/nbneo/throw-range.lua (PROBE_CMD=1)"},
    {"id": "press-is-two-frames", "rule": "nb.press(_all)(keys, 1) advances TWO frames (hold, then a release "
     "frame); for frame-exact input hold/unhold one frame at a time (normal-speed.lua NS.step)",
     "evidence": "measured", "where": "probes/nbneo/normal-speed.lua"},
    {"id": "normal-speed", "rule": "every timing measurement forces normal game speed after each load (fixtures "
     "may be saved faster: two ticks in one frame); check ticks == frames", "evidence": "measured",
     "where": "probes/nbneo/normal-speed.lua"},
]


def families():
    return {"throw-range": throw_records(), "input-rules": INPUT_RULES}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    fams = families()
    if a.sabotage:
        fams["throw-range"][0]["legs"][0]["gap"] += 1
    bad = 0
    for fam, recs in fams.items():
        path = OUT / (fam + ".lua")
        text = render(fam, recs)
        if a.write:
            OUT.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print("wrote %s (%d records)" % (path.relative_to(ROOT), len(recs)))
        elif not path.exists() or path.read_text() != text:
            print("interaction_dictionary: %s differs from a fresh generation (run --write)" % path.relative_to(ROOT))
            bad += 1
    if a.check:
        print("interaction_dictionary %s -- %d famil%s" % ("ok" if not bad else "FAIL", len(fams), "y" if len(fams) == 1 else "ies"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

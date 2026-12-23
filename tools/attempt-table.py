#!/usr/bin/env python3
"""A character's special-move list, sniffed from the donor ROM: the attempt block (family table 14, one
per character: straight-line `lea (slot,a6),a4 ; jsr <recogniser stub> ; bne.w <handler>` entries ending in
rts), each stub's pattern table decoded to a numpad motion + button family, and the handler address.

    python3 tools/attempt-table.py --port hacks/vsavjx/ports/huitzil.json [--id 0x10] [--lua FILE]
    python3 tools/attempt-table.py --stock --id 0x05 [--game vsav] [--lua FILE]   # a STOCK vsavj char, no port
    python3 tools/attempt-table.py --port ... --json [FILE]          # raw per-move pattern words, JSON
    python3 tools/attempt-table.py --port ... --lua-full FILE        # Lua descriptor: slot + decoded elements

`--lua FILE` writes the list as a Lua table for the tour (motion digits, button family P/K, handler), so the
tour performs what the ROM recognises rather than a hand list. `--json`/`--lua-full` additionally carry each
move's tracker `slot` (player-struct offset +0x300..+0x358) and the decoded pattern `elements` (numpad digit,
ANY-OF, FINAL) for the input-system visualizer -- the plain `--lua` output is unchanged. `--json` with no FILE
writes pure JSON to stdout (the human table is suppressed).

Precedent: phobos `tools/attempt_tables_from_rom.py` and `input_checks_from_rom.py` (vsavj, Ghidra-backed);
this reads gouki's cached images instead. Pattern words (DATA view, via a3): direction words with bit 0x10
FINAL and bit 0x80 ANY-OF, then one button word (0x0700 punches, 0x7000 kicks; 0x0800/0x8000 = two of them,
the ES family); charge engine = word 0 is the charge in ticks. A stub `lea (d16,pc),a3 ; bra.w ENGINE` picks
(pattern, engine); the engine is named by its vsavj twin (flat 0x029F4A / 0x02A128, charge 0x02A2EA).
"""
import json, struct, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT)); import importlib
sys.path.insert(0, str(ROOT / "hacks" / "vsavjx" / "tools"))   # LAYER EXCEPTION (tools/deps.py HACK_IMPORT_EXCEPTIONS): --port mode reads a hack config
from port_config import load_port
from tools.vsav_names import PLAYER

# --stock reads a STOCK character's moves straight from the TARGET ROM (vsavj), no port
# json: `--stock --id 0xNN [--game vsav]`. The decode is vsavj-native -- ENGINES is keyed
# on vsavj twins and the thunk Resolver is IDENTITY, because a stock char's engine jsrs
# are already vsavj addresses (a donor port needs the real Resolver to map vs2->vsavj).
# Family base is the engine's own vsavj family table; cache dir is the gamepack id (vsav).
if "--stock" in sys.argv:
    DON = sys.argv[sys.argv.index("--game") + 1] if "--game" in sys.argv else "vsav"
    assert "--id" in sys.argv, "--stock needs --id (a native vsavj CHAR_ID, e.g. 0x05 Morrigan)"
    DID = int(sys.argv[sys.argv.index("--id") + 1], 16)
    _ENG = json.load(open(ROOT / "hacks" / "vsavjx" / "ports" / "_engine-vsavj.json"))
    PORT = dict(_ENG.get("tables", {})); FAMKEY = "vsavj"
    class _Identity:                       # engine jsrs are already native vsavj addresses
        def resolve(self, addrs): return {a: (a,) for a in addrs}
    R = _Identity()
else:
    PORT, _ENG = load_port(sys.argv[sys.argv.index("--port") + 1])
    DON = PORT["donor"]; FAMKEY = DON
    DID = int(sys.argv[sys.argv.index("--id") + 1], 16) if "--id" in sys.argv else PORT["donor_char_id"]
    R = importlib.import_module("thunk-map").Resolver(PORT)
# QUIET when --json dumps to stdout (no file target), so stdout is pure JSON.
_ji = sys.argv.index("--json") if "--json" in sys.argv else -1
QUIET = _ji >= 0 and (_ji + 1 >= len(sys.argv) or sys.argv[_ji + 1].startswith("-"))

cc = (ROOT / ".cache" / DON / "program-code.bin").read_bytes(); cd = (ROOT / ".cache" / DON / "program-data.bin").read_bytes()
u16 = lambda im, a: struct.unpack_from('>H', im, a)[0]; u32 = lambda im, a: struct.unpack_from('>I', im, a)[0]; s16 = lambda im, a: struct.unpack_from('>h', im, a)[0]
# Recogniser routines keyed by vsavj address. Named from phobos docs/input-system-decoded.md
# where it documents them (CheckArcInput='flat', the 60-tick charge, the shared RNG window
# tail 0x02A524, Check6644Input='dash'). The remaining special/super recognisers are phobos's
# "other seven engines" -- measurably distinct (0x02A0C8/030 mask dir+button 0x770F; 0x02A1B4
# reads LANE-B input fp@916; 0x02A42E inits counters) but not individually named there, so
# labelled 'special' rather than guessed. A tour taps the decoded motion for 'flat'/'special',
# holds-then-releases for 'charge'. Finer names for the 'special' variants await phobos RE.
ENGINES = {0x029F4A: 'flat', 0x02A128: 'flat-2', 0x02A2EA: 'charge', 0x02A524: 'window', 0x02A4C8: 'dash',
           0x02A0C8: 'special', 0x02A030: 'special', 0x02A1B4: 'special', 0x02A42E: 'special'}

# The 'special' recogniser STUBS are named by Ghidra -- each is a distinct input
# check the flat direction-nibble walker above cannot decode, so it would emit a
# garbled 'n'/'?' motion. Keyed by STUB address (not engine), these give the
# measured identity: rotation throws (360/720), the down-down / charge specials
# (22/28), the button-SEQUENCE supers (their exact inputs), and Q-Bee's K-x5.
# [MEASURED 2026-10-03 via phobos tools/m68k_english.py <stub> -> Ghidra
# annotation; addresses are 0x029Exx, well below the 0x15C000 vsav/vsavj shift,
# so identical in both. A move whose stub is here gets this name + a clean motion
# label instead of the walker's guess.]
STUB_NAMES = {
    0x029E4A: 'INPUT_28_Check', 0x029E52: 'INPUT_22+P_Check', 0x029E5A: 'INPUT_22+KK_Check',
    0x029E62: 'INPUT_22+P/K_Check', 0x029E6A: 'INPUT_LP-MP-Towards-MK-MK_Check',
    0x029E72: 'INPUT_LP-MP-Towards-LK-MK_Check', 0x029E7A: 'INPUT_LP-LP-Towards-LK-HP_Check',
    0x029E82: 'INPUT_MP-LP-Away-LK-MK_Check', 0x029E8A: 'INPUT_Towards-HP-MP-LP-Towards_Check',
    0x029E92: 'INPUT_MK-LP-2-LK-MP_Check', 0x029E9A: 'INPUT_HK-MP-2-MK-HP_Check',
    0x029EA2: 'INPUT_HK-MP-LK-2-LP-MK-HP_Check', 0x029EB2: 'INPUT_LK-HK-MP-MP-Up_Check',
    0x029EC2: 'INPUT_360+P_Check', 0x029ECA: 'INPUT_360+K_Check', 0x029ED2: 'INPUT_720+K_Check',
    0x029F42: 'INPUT_K-x5_Check',
}

def _recog_label(name):
    """Ghidra recogniser name -> clean motion label (INPUT_360+P_Check -> 360+P)."""
    if name.startswith('INPUT_'): name = name[6:]
    if name.endswith('_Check'): name = name[:-6]
    return name
NUMPAD = {0x0: "n", 0x1: "4", 0x2: "6", 0x4: "2", 0x5: "1", 0x6: "3", 0x8: "8", 0x9: "7", 0xA: "9"}
fam = PORT["family"]; FS = int(fam["stride"], 16)
row = u32(cd, int(fam[FAMKEY][0], 16) + 14 * FS + 4 * DID)
if not QUIET: print("attempt block of id 0x%02X: %06X" % (DID, row))
a = row; entries = []
# Some attempt blocks open with a GUARD/BRANCH prologue before the straight-line lea/jsr
# entries: 0x06 has a Dark-Force guard (tstb fp@0x110; bne), 0x08 a stance state-branch
# (movew fp@0x122; andi #0xF; cmpi #1; b..). Skip to the first standard entry
# `lea (d16,a6),a4` (49EE) using real instruction boundaries. NOTE: this takes the
# FALL-THROUGH move set (default stance / DF off); a stance char's other branch or
# Dark-Force-only moves are NOT captured -- a generator's count check will still flag that.
if u16(cc, a) not in (0x49EE, 0x4EB9):
    from cps2 import dasm as _dasm
    from cps2.gamepack import load_pack as _lp
    for _ins in _dasm.iter_disassembly(_lp(DON), row, row + 0x80, view="opcode"):
        if u16(cc, _ins.addr) == 0x49EE: a = _ins.addr; break
    if not QUIET:
        print("  prologue skipped %06X..%06X (default move set only)" % (row, a) if a != row
              else "  WARNING: guard prologue but no lea entry found -- not decoded")
while u16(cc, a) != 0x4E75 and a < row + 0x400:
    slot = None
    if u16(cc, a) == 0x49EE: slot = u16(cc, a + 2); a += 4                     # lea (d16,a6),a4
    if u16(cc, a) != 0x4EB9:   # stderr under QUIET: it was corrupting `--json` stdout (Felicia 0x07, Aulbath 0x09 end in bra.w)
        print("  %06X: not a jsr (%04X) -- block shape ends" % (a, u16(cc, a)), file=sys.stderr if QUIET else sys.stdout); break
    stub = u32(cc, a + 2); a += 6
    handler = None
    if u16(cc, a) == 0x6600: handler = a + 2 + s16(cc, a + 2); a += 4         # bne.w
    elif (u16(cc, a) & 0xFF00) == 0x6600: handler = a + 2 + struct.unpack_from('>b', cc, a + 1)[0]; a += 2
    # the stub: lea (d16,pc),a3 ; bra.w ENGINE
    pat = eng = None
    if u16(cc, stub) == 0x47FA and u16(cc, stub + 4) == 0x6000:
        pat = stub + 2 + s16(cc, stub + 2); eng = stub + 6 + s16(cc, stub + 6)
    tw = R.resolve([eng])[eng][0] if eng else None
    kind = ENGINES.get(tw, 'engine %06X' % (tw or 0)) if eng else '?'
    motion = ''; elems = []; pat_words = []; final = 0; digits = ''
    if pat:
        w = [u16(cd, pat + 2 * k) for k in range(12)]
        i = 1 if kind == 'charge' else 0; i0 = i; dirs = []; final = 0
        while i < len(w):
            dirs.append(('[%s]' if kind == 'charge' and i == 1 else '%s') % NUMPAD.get(w[i] & 0xF, '?') + ('*' if w[i] & 0x80 else ''))
            # one direction element: raw word, its facing-normalised nibble, numpad glyph,
            # ANY-OF (bit 0x80: match if any nibble bit is held) and FINAL (bit 0x10: next word is the button).
            elems.append({"word": w[i], "nibble": w[i] & 0xF, "numpad": NUMPAD.get(w[i] & 0xF, '?'),
                          "anyof": bool(w[i] & 0x80), "final": bool(w[i] & 0x10),
                          "charge": bool(kind == 'charge' and i == 1)})
            if w[i] & 0x10: final = w[i + 1]; break
            i += 1
        btn = ('P' if final & 0x0700 else '') + ('P' if final & 0x0800 else '') + ('K' if final & 0x7000 else '') + ('K' if final & 0x8000 else '')
        pat_words = w[:i + 2]
        motion = ''.join(dirs) + '+' + btn + ('  (charge %d)' % w[0] if kind == 'charge' else '') + '   words ' + ' '.join('%04X' % x for x in pat_words)
        digits = ''.join(NUMPAD.get(x & 0xF, '?') for x in w[i0:i + 1])
    # A named special recogniser replaces the flat walker's garbled n/? guess
    # with its MEASURED label (see STUB_NAMES). The raw pattern_words/elements
    # are left untouched -- `recogniser` is the authoritative identity.
    recog = STUB_NAMES.get(stub)
    if recog:
        digits = _recog_label(recog)
        motion = (motion + '  [%s]' % recog) if motion else '[%s]' % recog
    entries.append({"slot": slot, "stub": stub, "handler": handler, "kind": kind, "motion": motion,
                    "final": final if pat else 0, "digits": digits, "family": ('P' if final & 0x0F00 else 'K'),
                    "recogniser": recog, "elements": elems, "button_word": (final if pat else 0),
                    "pattern_words": pat_words, "charge_ticks": (pat_words[0] if (pat and kind == 'charge') else None)})
    if not QUIET: print("  slot +%s  stub %06X (%s)  -> handler %s   %s" % ('%03X' % slot if slot is not None else ' -- ', stub, kind, '%06X' % handler if handler else '--', motion))

# INLINE CHECKS -- move checks the attempt block makes with HAND-WRITTEN code, no recogniser stub, so the
# entry walk above cannot see them. [ROM, decoded 2026-10-04; wiki "How the Game Chooses a Special Move"]
# All three are situational FOLLOW-UPS (they need a specific self/opponent state), not neutral specials,
# and none of their move ids has a name in phobos MOVE_MOTION. vsavj (--stock) only; each is guarded on its
# instruction bytes so a different ROM fails loudly instead of emitting a wrong row.
#   pos   'first' = checked before row 1 (from the block's prologue); 'last' = after the list (the block
#         ends in bra.w to it instead of rts, so a refused last entry lands there).
#   input the raw input condition (word/mask/eq on the player struct); NOT translated to numpad: whether
#         +0x122's direction nibble is facing-normalised is OPEN.
INLINE_CHECKS = {
    0x08: {"pos": "first", "handler": 0x041994, "move_id": 0x14,
           "input": {"held": {"word": PLAYER.INPUT_HELD, "mask": 0x000F, "eq": 0x1},
                     "press": {"words": [PLAYER.INPUT_PRESSED, PLAYER.INPUT_RELEASED], "mask": 0x0700}},
           "notes": ["prologue 0x04173C: (+0x122 & 0xF) == 1 and (+0x126 | +0x128) & 0x0700 (a punch press) -> check 0x041994",
                     "self grounded (+0x38 == 0); opponent +0x04 == 0x0202 and +0x54 == 0x1D; self +0x04 == 0x0200",
                     "self +0x06 in {14, 16}: also +0x106 == 0x08 and +0x07 == 6; otherwise jsr 0x0290B2 (canPlayerDoGroundedSpecialMove)",
                     "writes +0x106 = 0x14; any refusal resumes at row 1"]},
    0x07: {"pos": "last", "handler": 0x03F3C0, "move_id": 0x10, "input": None,
           "notes": ["reached by bra.w 0x03F240 at the end of the list; reads NO input",
                     "self +0x04 == 0x02000202 (long) and a +0x37F countdown; opponent grounded (+0x38 == 0) and +0x121 == 0",
                     "self +0x44 < 0; height window; |dx| <= 24; then 0x02947E sets the opponent into a held state",
                     "writes +0x106 = 0x10 -- an automatic proximity follow-up"]},
    0x09: {"pos": "last", "handler": 0x044B92, "move_id": 0x16,
           "input": {"held": {"word": PLAYER.INPUT_HELD, "mask": 0x7000, "eq": 0x7000}},
           "notes": ["reached by bra.w 0x044B6C at the end of the list",
                     "+0x110 != 0 and +0x190 == 0; all three kicks held ((+0x122 & 0x7000) == 0x7000); then jsr 0x0290B2",
                     "writes +0x106 = 0x16"]},
}
# A guard on the WHOLE block: no row is checked unless it holds. [ROM] Anakaris 0x03B854:
# tst.b (0x110,a6) ; bne.w -> the block's own rts.
PRECONDITIONS = {0x06: {"word": PLAYER.IN_DARK_FORCE, "must_be": 0,
                        "why": "Anakaris 0x03B854: tst.b (0x110,a6); bne.w 0x03B90E (the block's rts) -- no special is checked while +0x110 != 0"}}

def _writes_move_id(at):
    for k in range(at, at + 0x80, 2):                       # move.b #n,(0x106,a6) = 1D7C 00nn 0106
        if u16(cc, k) == 0x1D7C and u16(cc, k + 4) == PLAYER.MOVE_ID: return u16(cc, k + 2) & 0xFF
    return None

inline_rows = []; precondition = None
if "--stock" in sys.argv and DON == "vsav":
    ic = INLINE_CHECKS.get(DID)
    if ic:
        h = ic["handler"]
        if ic["pos"] == "first":
            ok = (u16(cc, row) == 0x302E and u16(cc, row + 2) == PLAYER.INPUT_HELD and u16(cc, row + 26) == 0x6600
                  and row + 28 + s16(cc, row + 28) == h)
        else:   # the walk above stopped at `a`: it must be bra.w to the inline check
            ok = u16(cc, a) == 0x6000 and a + 2 + s16(cc, a + 2) == h
        mid = _writes_move_id(h)
        if not ok or mid != ic["move_id"]:
            sys.exit("INLINE CHECK GUARD FAILED for id 0x%02X at 0x%06X (shape ok=%s, move id %s != 0x%02X) -- "
                     "the ROM differs from what INLINE_CHECKS was decoded from" % (DID, h, ok, mid, ic["move_id"]))
        inline_rows.append(dict(ic, kind="inline"))
    pc = PRECONDITIONS.get(DID)
    if pc:
        if not (u16(cc, row) == 0x4A2E and u16(cc, row + 2) == pc["word"] and u16(cc, row + 4) == 0x6600
                and u16(cc, row + 6 + s16(cc, row + 6)) == 0x4E75):
            sys.exit("PRECONDITION GUARD FAILED for id 0x%02X at 0x%06X" % (DID, row))
        precondition = pc
    if not QUIET:
        if precondition: print("  precondition: +0x%X must be %d (%s)" % (precondition["word"], precondition["must_be"], precondition["why"]))
        for r in inline_rows:
            print("  inline (%s) -> check %06X  move id 0x%02X  input %s" % (r["pos"], r["handler"], r["move_id"], r["input"]))

if "--lua" in sys.argv:
    out = sys.argv[sys.argv.index("--lua") + 1]
    with open(out, 'w') as f:
        f.write("-- generated by tools/attempt-table.py from the %s ROM, id 0x%02X: every motion the attempt block recognises\n" % (DON, DID))
        f.write("return {\n")
        for e in entries:
            if not e["digits"]: continue
            f.write("  { motion = '%s', family = '%s', handler = 0x%06X, kind = '%s' },\n" % (e["digits"], e["family"], e["handler"] or 0, e["kind"]))
        f.write("}\n")
    print("wrote", out)

# --json / --lua-full: the RAW per-move pattern, for the input-system visualizer (nbneo-rr
# PROPOSALS/scratch/input-buffer-visualizer.lua). Both carry `slot` (player-struct tracker offset,
# +0x300..+0x358) and the decoded `elements` so the overlay can label each live tracker and highlight
# the element it is currently waiting for. Additive: the plain --lua output above is unchanged.
if "--json" in sys.argv:
    import json as _json
    payload = {"donor": DON, "char_id": DID, "attempt_block": row,
               "engine_note": "flat=0x029F4A advance=0x029F84 reset=0x02A57A window_table=0x02A55A (vsavj twins)",
               "moves": ([r for r in inline_rows if r["pos"] == "first"] + [e for e in entries if e["digits"]]
                         + [r for r in inline_rows if r["pos"] == "last"])}
    if precondition: payload["precondition"] = precondition
    idx = sys.argv.index("--json")
    dst = sys.argv[idx + 1] if idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("-") else None
    if dst:
        open(dst, "w").write(_json.dumps(payload, indent=2)); print("wrote", dst)
    else:
        print(_json.dumps(payload, indent=2))

if "--lua-full" in sys.argv:
    out = sys.argv[sys.argv.index("--lua-full") + 1]
    def _luastr(e):
        els = []
        for el in e["elements"]:
            els.append("{ numpad='%s', nibble=0x%X, anyof=%s, final=%s%s }" % (
                el["numpad"], el["nibble"], str(el["anyof"]).lower(), str(el["final"]).lower(),
                ", charge=true" if el["charge"] else ""))
        return ("  { slot = %s, motion = '%s', recogniser = %s, family = '%s', kind = '%s', handler = 0x%06X, "
                "button_word = 0x%04X, charge_ticks = %s, pattern_words = { %s }, elements = { %s } },\n") % (
            ("0x%03X" % e["slot"]) if e["slot"] is not None else "nil", e["digits"],
            ("'%s'" % e["recogniser"]) if e.get("recogniser") else "nil", e["family"], e["kind"],
            e["handler"] or 0, e["button_word"], ("%d" % e["charge_ticks"]) if e["charge_ticks"] is not None else "nil",
            ", ".join("0x%04X" % x for x in e["pattern_words"]), ", ".join(els))
    def _luaq(t): return "'" + t.replace("\\", "\\\\").replace("'", "\\'") + "'"
    def _luainput(i):
        if i is None: return "nil"
        parts = []
        if "held" in i: parts.append("held = { word = 0x%03X, mask = 0x%04X, eq = 0x%04X }" % (i["held"]["word"], i["held"]["mask"], i["held"]["eq"]))
        if "press" in i: parts.append("press = { words = { %s }, mask = 0x%04X }" % (", ".join("0x%03X" % w for w in i["press"]["words"]), i["press"]["mask"]))
        return "{ " + ", ".join(parts) + " }"
    def _luainline(r):
        return "  { kind = 'inline', handler = 0x%06X, move_id = 0x%02X, input = %s, notes = { %s } },\n" % (
            r["handler"], r["move_id"], _luainput(r["input"]), ", ".join(_luaq(n) for n in r["notes"]))
    with open(out, "w") as f:
        f.write("-- GENERATED by tools/attempt-table.py --lua-full from the %s ROM, id 0x%02X.\n" % (DON, DID))
        f.write("-- Per-move tracker descriptor for the input-system visualizer: slot is the player-struct\n")
        f.write("-- offset (+0x300..+0x358) the recogniser's tracker lives at; elements are the pattern the\n")
        f.write("-- matcher walks (numpad digit, ANY-OF and FINAL flags). Do not edit; re-generate.\n")
        f.write("-- kind = 'inline' rows are situational follow-ups the ROM checks with hand-written code (no\n")
        f.write("-- recogniser, no neutral input): a driver that performs rows should SKIP them by default.\n")
        f.write("return {\n")
        if precondition:
            f.write("  precondition = { word = 0x%03X, must_be = %d, why = %s },\n" % (
                precondition["word"], precondition["must_be"], _luaq(precondition["why"])))
        for r in [r for r in inline_rows if r["pos"] == "first"]: f.write(_luainline(r))
        for e in entries:
            if not e["digits"]: continue
            f.write(_luastr(e))
        for r in [r for r in inline_rows if r["pos"] == "last"]: f.write(_luainline(r))
        f.write("}\n")
    print("wrote", out)

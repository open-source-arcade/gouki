#!/usr/bin/env python3
"""A character's GROUND command normals (DIRECTION+BUTTON unique attacks, e.g. Huitzil 6+MP), decoded from
the donor ROM. Unlike specials, command normals are NOT in the special-attempt block (see attempt-table.py):
they are recognised INLINE in the per-character normal-attack handler (family table 6, one code pointer per
CHAR_ID). Each standing punch / kick dispatch computes an animation index

    index = strength(0/2/4) + variant + base(punch 0 / kick 6)

and the `variant` (+1, the ADJACENT animation slot) is selected by ONE discriminator instruction:

    cmpi.b #2, 0x103(a6)   ->  FORWARD held        ==> a COMMAND NORMAL (this tool)
    cmp.w  0x130(a6), dN   ->  distance to opponent ==> a proximity "near/far" normal (not a command normal)

+0x103 is (facing-normalised direction nibble +0x123) & 3; bit 1 = forward, so +0x103 == 2 means 6 is held.
A character therefore has command normals iff its handler keys the +1 slot on +0x103 rather than on distance.

    python3 tools/command-normals.py --port hacks/vsavjx/ports/huitzil.json [--id 0x10] [--json]

Precedent / siblings: tools/attempt-table.py (specials, family table 14); phobos docs/game-loop/09-attack-
dispatch.c + docs/dasm/attack-dispatch.asm (the proximity/near-far mechanism, and the +0x103 discriminator it
found for Zabel but left [OPEN] — this tool names it). Animation slots come from the Attacks anim master
(family table 1). AIR command normals (e.g. Pyron air 2+button) are a DIFFERENT subsystem — dispatched by
+0x106 through the per-character AIR handler (family table 7) — and are reported from the move list only,
marked [air].
"""
import json, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "hacks" / "vsavjx" / "tools"))   # LAYER EXCEPTION (tools/deps.py HACK_IMPORT_EXCEPTIONS): --port mode reads a hack config
from port_config import load_port

if "--port" not in sys.argv:
    sys.exit(__doc__)
PORT, _ENG = load_port(sys.argv[sys.argv.index("--port") + 1])
DON = PORT["donor"]
DID = int(sys.argv[sys.argv.index("--id") + 1], 16) if "--id" in sys.argv else int(PORT["donor_char_id"])

cc = (ROOT / ".cache" / DON / "program-code.bin").read_bytes()
cd = (ROOT / ".cache" / DON / "program-data.bin").read_bytes()
u16 = lambda im, a: struct.unpack_from(">H", im, a)[0]
u32 = lambda im, a: struct.unpack_from(">I", im, a)[0]

fam = PORT["family"]
FS = int(fam["stride"], 16)
FAM0 = int(fam[DON][0], 16)                       # first family base for this donor
NORMAL_TABLE = FAM0 + 6 * FS                       # table 6 = per-char normal-attack dispatch
ATTACKS_TABLE = FAM0 + 1 * FS                      # table 1 = per-char Attacks animation master

handler = u32(cd, NORMAL_TABLE + 4 * DID)          # this character's normal-attack handler entry
attacks_ptr = u32(cd, ATTACKS_TABLE + 4 * DID)     # base of this character's attack-animation offset list

# --- button labels for an animation slot -----------------------------------
# punch base 0: slot 0/1 = 5LP/6LP, 2/3 = 5MP/6MP, 4/5 = 5HP/6HP
# kick  base 6: slot 6/7 = 5LK/6LK, 8/9 = 5MK/6MK, 10/11 = 5HK/6HK
STR = {0: "L", 2: "M", 4: "H"}
def button(base, strength):
    return STR[strength] + ("P" if base == 0 else "K")

def anim_at(slot):
    off = u16(cd, attacks_ptr + slot * 2)
    return attacks_ptr + off

def anim_bytes(slot, n=128):
    a = anim_at(slot)
    return cd[a:a + n]

# --- scan the handler for the discriminators -------------------------------
FWD = b"\x0c\x2e\x00\x02\x01\x03"      # cmpi.b #2, 0x103(a6)   -> forward held
DIST = b"\x6e\x01\x30"                 # ...cmp.w 0x130(a6),dN  (low 3 bytes of b_6e 0130)
WIN = 0x1400                            # standing/crouching normals sit at the front of the handler

fwd_sites, dist_sites = [], []
i = handler
while i < handler + WIN:
    j = cc.find(FWD, i)
    if j < 0 or j >= handler + WIN:
        break
    base, loader = None, None
    k = j + 6
    while k < j + 48:
        w = u16(cc, k)
        if w == 0x0640:                # addi.w #base, d0
            base = u16(cc, k + 2); k += 4; continue
        if w == 0x4ef9:                # jmp <loader>.l
            loader = u32(cc, k + 2); break
        k += 2
    fwd_sites.append((j, base if base is not None else 0, loader))
    i = j + 2
i = handler
while i < handler + WIN:
    j = cc.find(DIST, i)
    if j < 0 or j >= handler + WIN:
        break
    dist_sites.append(j - 1)
    i = j + 2

# --- move-list ground truth ------------------------------------------------
MOVELIST = ROOT / "reference" / "vsav-boss-movelists.json"
listed = []          # (dir, button, name, is_air)
key = PORT.get("name")
try:
    ml = json.load(open(MOVELIST))["characters"].get(key, {})
    for m in ml.get("unique_attacks", []):
        inp = m.get("input", "").upper().replace(" ", "")
        air = inp.startswith("AIR") or "AIR" in m.get("input", "").upper()
        # normalise "6+MP", "AIR,2+LP", "AIR,[8]" ...
        core = inp.split(",")[-1]
        btn = next((b for b in ("LP", "MP", "HP", "LK", "MK", "HK") if b in core), None)
        d = None
        if core.startswith("6") or "6+" in core: d = 6
        elif core.startswith("2") or "2+" in core: d = 2
        elif core.startswith("4") or "4+" in core: d = 4
        listed.append((d, btn, m.get("name"), air))
except FileNotFoundError:
    ml = {}

def listed_name(d, btn):
    for ld, lb, nm, air in listed:
        if not air and ld == d and lb == btn:
            return nm
    return None

# --- report ----------------------------------------------------------------
out = {"character": key, "id": DID, "donor": DON, "handler": "%06X" % handler,
       "mechanism": None, "command_normals": [], "air_unique_from_movelist": []}

print("command normals of %s (id 0x%02X, donor %s)" % (key, DID, DON))
print("  normal-attack handler (family table 6): %06X" % handler)
print("  Attacks anim master (family table 1):   %06X -> char list %06X" % (ATTACKS_TABLE, attacks_ptr))

if not fwd_sites and dist_sites:
    out["mechanism"] = "distance/proximity (no forward-keyed normals)"
    print("  MECHANISM: distance/proximity near-far normals (cmp.w 0x130) at %s"
          % ", ".join("%06X" % s for s in dist_sites))
    print("  -> NO ground command normals: this character keys its +1 slot on distance, not on forward.")
elif not fwd_sites:
    out["mechanism"] = "direct-by-strength (no variant slot)"
    print("  MECHANISM: neither a forward (cmpi.b #2,0x103) nor a distance (cmp.w 0x130) discriminator")
    print("             is present -- this character indexes its normal animation directly by strength,")
    print("             with no near/far or command variant (the Oboro/Anakaris shape).")
    print("  -> NO ground command normals.")
else:
    out["mechanism"] = "inline forward-held (cmpi.b #2,0x103) -> +1 adjacent anim slot"
    print("  MECHANISM: inline forward test  cmpi.b #2,0x103(a6)  (+0x103 = dir&3; 2 = forward held)")
    for j, base, loader in fwd_sites:
        grp = "punch" if base == 0 else ("kick" if base == 6 else "base+%d" % base)
        print("  site %06X  %-5s base %d  loader %s" % (j, grp, base, ("%06X" % loader) if loader else "?"))
    print()
    print("  %-6s %-5s %-4s  %-8s %-8s  %-5s  %s" %
          ("input", "btn", "slot", "cmd-anim", "neut-anim", "diff?", "move-list name"))
    for j, base, loader in fwd_sites:
        for strength in (0, 2, 4):
            neu = base + strength
            cmd = base + strength + 1
            btn = button(base, strength)
            distinct = anim_bytes(cmd) != anim_bytes(neu)
            nm = listed_name(6, btn)
            row = {"input": "6+" + btn, "button": btn, "slot": cmd,
                   "cmd_anim": "%06X" % anim_at(cmd), "neutral_anim": "%06X" % anim_at(neu),
                   "distinct_anim": distinct, "movelist_name": nm}
            out["command_normals"].append(row)
            print("  6+%-4s %-5s %-4d  %06X   %06X    %-5s  %s" %
                  (btn, btn, cmd, anim_at(cmd), anim_at(neu),
                   "yes" if distinct else "SAME",
                   nm if nm else ("(ROM-only: not named in move list)" if distinct else "(= neutral)")))

# air (reported from move list; a different subsystem, see module docstring)
air_named = [(d, b, nm) for (d, b, nm, air) in listed if air]
if air_named:
    print("\n  AIR unique attacks (move list) -- separate subsystem, dispatched by +0x106 via family table 7:")
    for d, b, nm in air_named:
        out["air_unique_from_movelist"].append({"dir": d, "button": b, "name": nm})
        print("    [air] %s%s  %s" % ((str(d) + "+") if d else "", b or "?", nm))
    print("    (air down/forward -> +0x106 selection is [OPEN -- needs deeper trace / live]; not decoded here)")

# validation summary
ground_listed = [(d, b, nm) for (d, b, nm, air) in listed if not air]
if ground_listed:
    enumerated = {r["button"] for r in out["command_normals"]}
    print("\n  VALIDATION vs move list (ground):")
    for d, b, nm in ground_listed:
        ok = b in enumerated and d == 6
        print("    %-14s 6+%-3s : %s" % (nm, b, "MATCH (ROM has this forward slot)" if ok else "NOT FOUND"))
    extra = [r for r in out["command_normals"] if r["movelist_name"] is None and r["distinct_anim"]]
    if extra:
        print("    ROM also defines distinct forward-variant animations the move list does not name: %s"
              % ", ".join(r["input"] for r in extra))

if "--json" in sys.argv:
    print("\n" + json.dumps(out, indent=1))

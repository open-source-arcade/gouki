#!/usr/bin/env python3
"""Self-verifying config: re-derive the ROM facts pyron.json depends on, and assert them.

This is the "literate + verified" idea from the emacs/org spike, minus the emacs: a plain
python3 script that reads pyron.json + the engine map, disassembles the vsavj runtime, and
FAILS LOUDLY if any address the config leans on has drifted. Run it after touching the port,
after a rebase, or whenever you doubt an address.

    python3 hacks/vsavjx/tools/verify_pyron.py            # PASS/FAIL report, exit 1 on any fail
    python3 hacks/vsavjx/tools/verify_pyron.py -v         # also print each disassembly window
    python3 hacks/vsavjx/tools/verify_pyron.py --sabotage # Pyron's set-A row shifted by one: must exit 1

What it proves (all traced 2026-09-27; see the wiki tiddlers):
  * PURE-CELL selection is real: the player cursor writes the neighbour cell id straight to
    +0x382 (the highlighted CHAR_ID), so a reachable css_cell selects on plain confirm --
    which is why pyron.json has empty `hooks`.
  * the slot is FREE: past the stock ids and variants (the only built-in variant secret writes 0x12, Dark Gallon),
    inside the 32-row per-character tables, and no other port's.
  * the portrait palette is TABLE-ADDRESSED (0x38C198 + 4*id) and Pyron's donor palette block
    exists -- AND the portrait also reads bank 0x1B from the FLAT table 0x3AC000, which the repoint
    does not reach; build-port's set-A palette-formula hook at 0x05F136 serves it from the mirror
    (changed 2026-10-05 from a palette_copies overwrite; the hook arithmetic is re-derived here).
  * the css table bases the cursor actually uses match the engine map.

Requires gouki's cached images (.cache/{vsav,vsav2}/program-*.bin) and the cps2 package.
"""
import json, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # tools -> vsavjx -> hacks -> gouki
sys.path.insert(0, str(ROOT))
from cps2 import dasm, gamepack                       # noqa: E402

VERBOSE = "-v" in sys.argv
SABOTAGE = "--sabotage" in sys.argv                  # shift Pyron's set-A row by one: the check must FAIL
PORT = json.loads((ROOT / "hacks/vsavjx/ports/pyron.json").read_text())
ENG = json.loads((ROOT / "hacks/vsavjx/ports/_engine-vsavj.json").read_text())
TABLES = ENG.get("tables", ENG)
H = lambda s: int(s, 16) if isinstance(s, str) else s

vjd = (ROOT / ".cache/vsav/program-data.bin").read_bytes()
v2d = (ROOT / ".cache/vsav2/program-data.bin").read_bytes()
u32 = lambda im, a: struct.unpack_from(">I", im, a)[0]
pack = gamepack.load_pack("vsav")                     # vsavj = the runtime

def disasm_at(addr):
    """Return the single instruction decoded at addr (mnemonic, operands)."""
    for i in dasm.iter_disassembly(pack, addr, addr + 8, view="code"):
        if i.addr == addr:
            return i.mnemonic, i.operands
    return None, None

RESULTS = []
def check(name, ok, detail=""):
    RESULTS.append((ok, name, detail))

def want(addr, mnem_sub, *operand_subs, label=""):
    """Assert the instruction at addr has mnemonic containing mnem_sub and each operand_sub."""
    m, o = disasm_at(addr)
    if VERBOSE:
        print(f"    {addr:06x}: {m} {o}")
    ok = m is not None and mnem_sub in m and all(s in (o or "") for s in operand_subs)
    check(label or f"{addr:06x} is `{mnem_sub} {' '.join(operand_subs)}`", ok,
          f"got {m} {o}" if not ok else f"{m} {o}")
    return ok

# 1. PURE-CELL selection: neighbour cell id -> d0 (0x020A78), then d0 -> +0x382 (0x020A80).
want(0x020A78, "move", "d1", "d0", label="cursor reads neighbour table into d0 @0x020A78")
sel = want(0x020A80, "move", "898", "d0", label="cursor writes cell id -> +0x382 @0x020A80")
check("pure-cell is sound => pyron.json hooks are empty", sel and PORT.get("hooks") == [],
      f"hooks={PORT.get('hooks')!r}")

# 2. The css table bases the cursor actually uses match the engine map.
want(0x020A70, "lea", hex(H(TABLES["css_neighbour_base"])),   # hex() drops leading zeros, matching the disasm
     label="cursor uses css_neighbour_base %s @0x020A70" % TABLES["css_neighbour_base"])
check("css_neighbour_base == 0x0211E4", H(TABLES["css_neighbour_base"]) == 0x0211E4,
      TABLES["css_neighbour_base"])
check("css_ring_base == 0x05FAE2", H(TABLES["css_ring_base"]) == 0x05FAE2, TABLES["css_ring_base"])

# 3. the slot is FREE: the sole built-in variant secret checks Gallon (0x02) and writes 0x12.
want(0x020B9C, "cmp", "#2", "898", label="built-in secret checks highlighted==Gallon(0x02) @0x020B9C")
m, o = disasm_at(0x020BB6)
if VERBOSE: print(f"    0201bb6: {m} {o}")
writes_12 = m is not None and "move" in m and "898" in (o or "") and ("#18" in (o or ""))  # #18 == 0x12
check("built-in secret writes 0x12 (Dark Gallon), not a port id @0x020BB6", writes_12, f"{m} {o}")
slot = H(PORT["target_slot"])
others = {H(json.loads((ROOT / ("hacks/vsavjx/ports/%s.json" % n)).read_text())["target_slot"]) for n in ("donovan", "huitzil")}
check("target_slot 0x%02X is past the stock ids and variants (0x00-0x18), inside the 32-row tables, "
      "and no other port's" % slot, 0x18 < slot < 0x20 and slot not in others, "others=%s" % sorted(hex(o) for o in others))
check("css_cell targets target_slot", H(PORT["css_cell"]["slot"]) == slot, PORT["css_cell"]["slot"])

# 4. portrait palette is TABLE-ADDRESSED and Pyron's donor palette block exists.
pt = TABLES.get("palette_table") or ENG["palette_table"]
did = H(PORT["donor_char_id"])
slot_row = H(pt["vsavj"]) + 4 * slot                 # build-port repoints THIS row (0x38C210 for 0x1E)
donor_row = H(pt["vsav2"]) + 4 * did                 # 0x396BD8 -> points at Pyron's palette block
check("palette_table.vsavj == 0x38C198", H(pt["vsavj"]) == 0x38C198, pt["vsavj"])
check("slot 0x%02X palette row 0x%06X lies inside the 32-row table" % (slot, slot_row),
      slot_row < H(pt["vsavj"]) + 4 * 0x20, hex(slot_row))
block = u32(v2d, donor_row)
pal = [struct.unpack_from(">H", v2d, block + 2 * k)[0] for k in range(16)]
valid = all((w & 0xF000) == 0 for w in pal)          # CPS2 palette words are 0x0RGB
check("Pyron donor palette block (vsav2 0x%06X -> %06X) is a real 0RGB palette" % (donor_row, block), valid,
      " ".join("%04X" % w for w in pal[:6]))
# 5. ...but the VS portrait ALSO reads palette bank 0x1B, from the FLAT table 0x3AC000 that the repoint above does
#    not reach. [CHANGED 2026-10-05 with the new ids: this used to require a pyron.json palette_copies entry writing
#    Pyron's row over slot 0x15's; that was an overwrite of a stock row. build-port now hooks the loader's
#    `movea.l #0x3AC000,a0` (engine palette_formulas set A) and returns a0 pre-compensated so the generic arithmetic
#    lands on the donor's own row in the mirror -- no row written. Re-derived here: the loader, vsav2's own
#    special case, and the hook's arithmetic for every button colour.]
v2c = (ROOT / ".cache/vsav2/program-code.bin").read_bytes()
want(0x05F136, "movea", "#3850240", label="vsavj bank-0x1B portrait-palette loader loads FLAT table 0x3AC000 @0x05F136")
want(0x05F146, "cmp", "#18", label="vsavj loader special-cases only 0x12 ... @0x05F146")
want(0x05F152, "cmp", "#24", label="... and 0x18; any other id reads 0x3AC000 + (16c + id)*0x20 @0x05F152")
v2_base_ok = v2c[0x06B156:0x06B15C] == bytes.fromhex("207C003C117C")          # movea.l #0x3C117C,a0
v2_pyron_ok = (v2c[0x06B194:0x06B198] == bytes.fromhex("0C060011")            # cmpi.b #0x11,d6  (Pyron)
               and v2c[0x06B19A:0x06B19E] == bytes.fromhex("064000BC"))       # addi.w #188,d0
check("vsav2 portrait-palette table is 0x3C117C @0x06B156 and special-cases Pyron 0x11 -> +188 @0x06B194",
      v2_base_ok and v2_pyron_ok, f"base={v2c[0x06B156:0x06B15C].hex()} pyron={v2c[0x06B194:0x06B19E].hex()}")
pf = next((f for f in ENG.get("palette_formulas", []) if H(f["vj_at"]) == 0x05F136), None)
check("engine palette_formulas has the set-A hook at 0x05F136, displacing movea.l #0x3AC000,a0",
      pf is not None and pf["vj_old"].upper() == "207C003AC000", "none" if pf is None else pf["vj_old"])
r = (PORT.get("palette_rows") or {}).get(pf["set"] if pf else "A")
check("pyron.json has palette_rows for set A", r is not None, "none")
if pf is not None and r is not None:
    if SABOTAGE: r = dict(r, add=hex(H(r["add"]) + 1))                       # --sabotage: one row off -> must FAIL
    gm, grow = pf["generic_c_mul"], H(pf["generic_row"])
    K = r["c_mul"] * H(r["row"]) - gm * grow                                 # the hook, as build-port encodes it
    C = 0xA00000 + H(r["donor_base"]) + H(r["add"]) * H(r["row"]) - slot * grow
    bad = []
    for c in range(6):                                                       # LP MP HP LK MK HK
        lands = C + K * c + (gm * c + slot) * grow                           # hook a0, then vsavj's generic lea
        want_at = 0xA00000 + 0x3C117C + (c + 188) * 0x20                     # vsav2's own row, through the mirror
        if lands != want_at: bad.append("c%d: %06X != %06X" % (c, lands, want_at))
    check("the set-A hook lands on Pyron's own vs2 portrait row (0x3C117C + (c+188)*0x20, mirrored) for all 6 colours",
          not bad, "; ".join(bad) or "c0 -> %06X" % (0xA00000 + 0x3C117C + 188 * 0x20))

# --- report ----------------------------------------------------------------------------
print()
fails = 0
for ok, name, detail in RESULTS:
    tag = "\033[1;32mPASS\033[0m" if ok else "\033[1;31mFAIL\033[0m"
    print(f"  {tag}  {name}")
    if (not ok or VERBOSE) and detail:
        print(f"         {detail}")
    fails += 0 if ok else 1
print()
if fails:
    print(f"\033[1;31m{fails} check(s) FAILED\033[0m — pyron.json depends on an address that has drifted.")
    sys.exit(1)
print(f"\033[1;32mall {len(RESULTS)} checks passed\033[0m — pyron.json's ROM assumptions still hold.")

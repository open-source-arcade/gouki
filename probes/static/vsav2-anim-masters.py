#!/usr/bin/env python3
"""Find the five animation master tables in vsav2 by the CODE that loads them
(validated on vsavj: the same instruction yields 0xBCE7A), read every row,
and print Huitzil's. Stdlib; reads gouki's cached images.

    python3 probes/static/vsav2-anim-masters.py

DEAD END, recorded: a structural scan (32-longword tables whose entries point
at runs of 16-bit self-relative offsets resolving to 24-byte frame records
whose +4 points at a 0x0002-headed sprite-list block) found vsavj's family
0xBCE7A..0xBD07A as one run of candidates and found NOTHING in vsav2, even
though the record shape is byte-identical (Demitri's first offsets are the
same in both games). The scan had a bug this probe does not reproduce; the
code-reference method below needs no shape assumption and is preferred.
"""
import struct
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def img(g, v): return (ROOT / ".cache" / g / f"program-{v}.bin").read_bytes()
u32 = lambda b, a: struct.unpack_from('>I', b, a)[0]
u16 = lambda b, a: struct.unpack_from('>H', b, a)[0]
vc, cc = img("vsav", "code"), img("vsav2", "code")
vd, cd = img("vsav", "data"), img("vsav2", "data")

# 1. the Hurt/main selector: `movea.l #Hurt,a0 ; bra.s +6 ; movea.l #Main,a0 ; move.b (0x382,a6),d1`
for name, code in (("vsavj", vc), ("vsav2", cc)):
    for i in range(0, 0x100000 - 14, 2):
        if code[i:i+4] == bytes.fromhex('6006207c') and code[i+8:i+12] == bytes.fromhex('122e0382'):
            print("%s selector at 0x%06X: Hurt=%s Main=%s" % (name, i-6, code[i-4:i].hex(), code[i+4:i+8].hex()))

# 2. the masters, siblings at +0x80
NAMES = ["main", "attacks", "hurt", "throw", "projectile"]
for name, d, base in (("vsavj", vd, 0xBCE7A), ("vsav2", cd, 0xD7018)):
    print(name, "masters:")
    for k, n in enumerate(NAMES):
        t = base + 0x80*k
        rows = [u32(d, t + 4*r) for r in range(32)]
        print("  %-10s @%06X  rows 0x00-0x0F: %s" % (n, t, " ".join("%06X" % r for r in rows[:16])))
        print("  %-10s          rows 0x10-0x1F: %s" % ("", " ".join("%06X" % r for r in rows[16:])))

# 3. Huitzil (vsav2 0x10) and Oboro (vsavj 0x18)
h = [u32(cd, 0xD7018 + 0x80*k + 4*0x10) for k in range(5)]
o = [u32(vd, 0xBCE7A + 0x80*k + 4*0x18) for k in range(5)]
b = [u32(vd, 0xBCE7A + 0x80*k + 4*0x08) for k in range(5)]
print("vsav2 Huitzil rows:", ["%06X" % x for x in h], " Pyron main:", "%06X" % u32(cd, 0xD7018 + 4*0x11))
print("vsavj Oboro rows:  ", ["%06X" % x for x in o], " == Bishamon rows:", o == b)

# 4. record shape, side by side
for name, d, tbl in (("vsavj Demitri", vd, u32(vd, 0xBCE7A+4)), ("vsav2 Demitri", cd, u32(cd, 0xD7018+4)), ("vsav2 Huitzil", cd, h[0])):
    offs = [u16(d, tbl + 2*k) for k in range(6)]
    fr = tbl + offs[0]; sl = u32(d, fr+4)
    print("%s main @%06X offsets %s; record @%06X %s; sprite list @%06X header %04X pieces %d" %
          (name, tbl, [hex(x) for x in offs], fr, d[fr:fr+24].hex(' ', 4), sl, u16(d, sl), d[sl+5]))

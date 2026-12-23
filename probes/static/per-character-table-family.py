#!/usr/bin/env python3
"""The per-character pointer-table FAMILY, in vsavj and vsav2: every
32-longword table indexed by CHAR_ID, found by the loader idiom
`lsl.l #2,d0 ; movea.l #table,a0 ; movea.l (a0,d0.l),a0` (opcode bytes
`e548 207c <addr> 2070 0000`) and enumerated from the first table at 0x80
strides while 24+ of 32 rows are ROM pointers. Prints, per table, whether
Oboro (vsavj 0x18) owns a row distinct from Bishamon's (8), and Huitzil's
(vsav2 0x10) row. Stdlib; reads gouki's cached images.

    python3 probes/static/per-character-table-family.py
"""
import struct
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def img(g, v): return (ROOT / ".cache" / g / f"program-{v}.bin").read_bytes()
u32 = lambda b, a: struct.unpack_from('>I', b, a)[0]
vc, cc, vd, cd = img("vsav", "code"), img("vsav2", "code"), img("vsav", "data"), img("vsav2", "data")

def loader_targets(code):
    out = set()
    for i in range(0, 0x100000 - 12, 2):
        if code[i:i+4] == b'\xe5\x48\x20\x7c' and code[i+8:i+12] == b'\x20\x70\x00\x00':
            out.add(u32(code, i+4))
    return sorted(out)
for name, code in (("vsavj", vc), ("vsav2", cc)):
    t = loader_targets(code); print("%s loader-idiom targets (%d): %s" % (name, len(t), " ".join("%06X" % x for x in t)))

def family(d, base, maxn=100):
    out = []
    for k in range(maxn):
        t = base + 0x80*k; rows = [u32(d, t + 4*r) for r in range(32)]
        if sum(1 for r in rows if 0x1000 <= r < 0x400000) < 24: break
        out.append((t, rows))
    return out
fv, fc = family(vd, 0xBCE7A), family(cd, 0xD7018)
print("vsavj family: %d tables %06X..%06X   vsav2 family: %d tables %06X..%06X" % (len(fv), fv[0][0], fv[-1][0], len(fc), fc[0][0], fc[-1][0]))
print(" k  vsavj   Oboro  Bishamon own | vsav2   Huitzil Bulleta  r0x18  r8     own18")
for k in range(max(len(fv), len(fc))):
    a = fv[k] if k < len(fv) else None; b = fc[k] if k < len(fc) else None
    sa = "%06X  %06X %06X %s" % (a[0], a[1][0x18], a[1][8], "OWN" if a[1][0x18] != a[1][8] else "   ") if a else " " * 26
    sb = "%06X  %06X %06X  %06X %06X %s" % (b[0], b[1][0x10], b[1][0], b[1][0x18], b[1][8], "OWN" if b[1][0x18] != b[1][8] else "   ") if b else ""
    print("%2d  %s | %s" % (k, sa, sb))
hu = [b[1][0x10] for b in fc]; code_ptrs = [p for p in hu[5:] if p < 0x100000]
print("Huitzil code pointers: min %06X max %06X (%d bytes span); outliers: %s" % (min(code_ptrs), max(code_ptrs), max(code_ptrs)-min(code_ptrs),
      ["%06X" % p for p in code_ptrs if abs(p - sorted(code_ptrs)[len(code_ptrs)//2]) > 0x8000]))

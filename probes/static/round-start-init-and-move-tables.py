#!/usr/bin/env python3
"""The round-start per-character init routine, its three tables, and the
move/box-table source (player+0x8C) in both games; and the access-site
counts of the fields vsav2's engine gate reads. Stdlib; gouki's cached images.

    python3 probes/static/round-start-init-and-move-tables.py
"""
import struct
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def img(g, v): return (ROOT / ".cache" / g / f"program-{v}.bin").read_bytes()
u32 = lambda b, a: struct.unpack_from('>I', b, a)[0]
u16 = lambda b, a: struct.unpack_from('>H', b, a)[0]
vc, cc, vd, cd = img("vsav", "code"), img("vsav2", "code"), img("vsav", "data"), img("vsav2", "data")
SIG = bytes.fromhex('102e03824880d040207c')   # move.b (0x382,a6),d0 ; ext.w ; add.w d0,d0 ; movea.l #..,a0
for name, im, d, own in (("vsavj", vc, vd, 0x18), ("vsav2", cc, cd, 0x10)):
    for h in [i for i in range(0, 0x100000-44, 2) if im[i:i+10] == SIG and im[i+14:i+20] == bytes.fromhex('3d7000000132')]:
        tW, tL, tB = u32(im, h+10), u32(im, h+24), u32(im, h+36)
        print("%s init routine %06X: word table %06X -> player+0x132; long table %06X -> +0x64; base table %06X -> the setter (+0x60, +0x80/84/88/90/8C from five self-relative word offsets)" % (name, h, tW, tL, tB))
        print("   +0x132:", " ".join("%04X" % u16(d, tW+2*k) for k in range(32)))
        print("   +0x64 :", " ".join("%06X" % u32(d, tL+4*k) for k in range(32)))
        print("   base  :", " ".join("%06X" % u32(d, tB+4*k) for k in range(32)))
        print("   row 0x%02X: +0x64=%06X base=%06X | row 8 (Bishamon): %06X %06X | own rows: %s" % (own, u32(d, tL+4*own), u32(d, tB+4*own), u32(d, tL+32), u32(d, tB+32), u32(d, tB+4*own) != u32(d, tB+32)))
# setter: `movea.l a0,a1 ; move.l a1,(0x60,a6) ; move.w (a1),d1 ; lea (a1,d1.w),a0 ; move.l a0,(0x80,a6) ...`
SET = bytes.fromhex('22482d4900603211')
for name, im in (("vsavj", vc), ("vsav2", cc)):
    print("%s setter at %s" % (name, ["%06X" % i for i in range(0, 0x100000-8, 2) if im[i:i+8] == SET]))
def sites(im, disp):
    n = 0
    for i in range(0, 0x100000-4, 2):
        if u16(im, i+2) != disp: continue
        if im[i+1] == 0x2E or im[i] in (0x1D, 0x3D) or (im[i] == 0x2D and (im[i+1] & 0xC0) != 0xC0): n += 1
    return n
for f in (0x1BC, 0x1C2, 0x243, 0x245, 0x208, 0x1B2):
    print("player+0x%03X access sites: vsavj %d, vsav2 %d" % (f, sites(vc, f), sites(cc, f)))

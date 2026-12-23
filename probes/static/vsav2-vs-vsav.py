#!/usr/bin/env python3
"""VSAV2 against VSAV: kernel spine, player-struct fingerprint, graphics-bank
table, and the dev-internal roster table -- every number the tiddler
"VSAV2 vs VSAV -- Same Kernel, Same Player Struct, Relaid Image, Reordered
Roster" cites. Stdlib only; reads gouki's own cached images.

    python3 probes/static/vsav2-vs-vsav.py          # after `tools/control.py --game vsav --game vsav2` built .cache/

Not a tools/ check: it prints, it does not gate. Its output on 2026-09-19 is
quoted verbatim in the tiddler.
"""
import collections, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def img(g, view): return (ROOT / ".cache" / g / f"program-{view}.bin").read_bytes()
v, c = img("vsav", "code"), img("vsav2", "code")
vd, cd = img("vsav", "data"), img("vsav2", "data")

def sig(im):  # MainGameLoop: st.b d16(a5) then addq.b #1,d16(a5) four bytes later
    return [(hex(i), im[i+2:i+4].hex(), im[i+6:i+8].hex()) for i in range(0, 0x100000, 2)
            if im[i:i+2] == b'\x50\xed' and im[i+4:i+6] == b'\x52\x2d']
print("MainGameLoop signature  vsavj:", sig(v), " vsav2:", sig(c))

S = 64
vset = set(vd[i:i+S] for i in range(0, len(vd), S))
print("vsav2 64-byte data chunks present anywhere in vsavj: %d / %d" % (sum(1 for i in range(0, len(cd), S) if cd[i:i+S] in vset), len(cd)//S))
for p in range(8):
    a = p*0x80000
    print("  part %d 0x%06X: %4d / 8192" % (p, a, sum(1 for i in range(a, a+0x80000, S) if cd[i:i+S] in vset)))

def hist(im):  # move.b/w/l (d16,A6),Dn
    h = collections.Counter()
    for i in range(0, 0x100000-4, 2):
        b0, b1 = im[i], im[i+1]
        if b1 == 0x2E and (b0 >> 4) in (1, 2, 3) and (b0 & 0x0F) % 2 == 0:
            h[int.from_bytes(im[i+2:i+4], 'big')] += 1
    return h
hv, hc = hist(v), hist(c)
both = [k for k in hv if hc[k]]
print("A6-relative read displacements: vsavj %d, vsav2 %d, shared %d; shared with counts within 20%%: %d"
      % (len(hv), len(hc), len(both), sum(1 for k in both if abs(hv[k]-hc[k]) <= max(2, hv[k]//5))))
for k in (0x382, 0x106, 0x44, 0x26, 0x5C, 0x54, 0x1C, 0x18):
    print("  +0x%03X  vsavj %3d  vsav2 %3d" % (k, hv[k], hc[k]))
print("  vsav2-only, small displacements:", [hex(k) for k in sorted(set(hc)-set(hv)) if k < 0x400])

gsig = bytes.fromhex('7000102e0382d0403d7b00120018')
for name, im in (("vsavj", v), ("vsav2", c)):
    for h in [i for i in range(0, 0x100000-len(gsig), 2) if im[i:i+len(gsig)] == gsig]:
        tbl = h + 10 + 0x12
        print("%s SetPlayerGraphicsBank 0x%06X table 0x%06X:" % (name, h, tbl),
              [hex(int.from_bytes(im[tbl+2*k:tbl+2*k+2], 'big')) for k in range(32)])

def names(im, label):
    i = im.find(b'Akazukin'); base = i - 0x40
    offs = [int.from_bytes(im[base+2*k:base+2*k+2], 'big') for k in range(32)]
    out = []
    for o in offs:
        s = base+o; e = min(x for x in (im.find(b'\xff', s), im.find(b'\x00', s)) if x > 0)
        out.append(im[s:e].decode('latin1'))
    print("%s player-name table 0x%06X:" % (label, base), " ".join("%02X=%s" % (k, n) for k, n in enumerate(out)))
names(vd, "vsavj"); names(cd, "vsav2")

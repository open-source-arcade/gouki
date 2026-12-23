#!/usr/bin/env python3
"""Huitzil's closure in vsav2 -- tiles his sprites use, and every absolute
branch leaving his handler block (the thunk list) with a first-pass map to
vsavj by opcode-prefix signature. Stdlib; reads gouki's cached images.

    python3 probes/static/huitzil-closure.py

Rows come from probes/static/per-character-table-family.py: animation
masters 0x245872 / 24A3CE / 247EDC / 247E66 / 24FED6, handler code
0x054C9C..0x057450 (+0x800 slack for the last routine's body).
"""
import struct, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def img(g, v): return (ROOT / ".cache" / g / f"program-{v}.bin").read_bytes()
u32 = lambda b, a: struct.unpack_from('>I', b, a)[0]
u16 = lambda b, a: struct.unpack_from('>H', b, a)[0]
vc, cc, cd = img("vsav", "code"), img("vsav2", "code"), img("vsav2", "data")

# 1. tiles
tiles, blocks, frames, anims = set(), set(), 0, 0
for base in (0x245872, 0x24A3CE, 0x247EDC, 0x247E66, 0x24FED6):
    end = base + u16(cd, base); k = 0
    while base + 2*k < end:
        off = u16(cd, base + 2*k); k += 1
        if not off: continue
        anims += 1; fr = base + off
        for _ in range(400):
            sl = u32(cd, fr + 4)
            if not (0x100000 <= sl < 0x400000): break
            frames += 1; blocks.add(sl)
            if cd[fr+1] & 0x80: break
            fr += 24
for sl in blocks:
    if u16(cd, sl) in (2, 0xA):
        for p in range(cd[sl+5]): tiles.add(u16(cd, sl + 0x0A + 4*p))
print("tiles: %d anims, %d frames, %d sprite-list blocks, %d distinct tile numbers %04X..%04X (page 0x30000 -> absolute %05X..%05X)"
      % (anims, frames, len(blocks), len(tiles), min(tiles), max(tiles), 0x30000+min(tiles), 0x30000+max(tiles)))

# 2. thunk list
LO, HI = 0x054C9C, 0x057450 + 0x800
cnt, targets = collections.Counter(), set()
for a in range(LO, HI-6, 2):
    op = u16(cc, a)
    if op in (0x4EB9, 0x4EF9):
        t = u32(cc, a+2)
        if LO <= t < HI: cnt["inside"] += 1
        elif t < 0x100000: cnt["engine"] += 1; targets.add(t)
        else: cnt["other"] += 1
targets = sorted(targets)
print("absolute jsr/jmp in the block: inside %d, to engine %d, other %d; distinct engine targets %d" % (cnt["inside"], cnt["engine"], cnt["other"], len(targets)))

# 3. first-pass map: 32-byte prefix, 4-byte windows that look like ROM addresses wildcarded
def sig(im, a, n=32):
    b, m = bytearray(im[a:a+n]), bytearray(b'\xff'*n); i = 0
    while i <= n-4:
        if b[i] == 0 and b[i+1] <= 0x3F and (b[i+1] or b[i+2]):
            for k in range(4): m[i+k] = 0
            i += 4
        else: i += 2
    return bytes(b), bytes(m)
def find(im, p, m, cap=4):
    hits = []
    for i in range(0, 0x100000-len(p), 2):
        if all(not m[k] or im[i+k] == p[k] for k in range(len(p))):
            hits.append(i)
            if len(hits) >= cap: break
    return hits
res = {t: find(vc, *sig(cc, t)) for t in targets}
uniq = {t: h[0] for t, h in res.items() if len(h) == 1}
print("first-pass map: unique %d, ambiguous %d, unmatched %d" % (len(uniq), sum(1 for h in res.values() if len(h) > 1), sum(1 for h in res.values() if not h)))
print("unique (vsav2>vsavj, delta):", " ".join("%06X>%06X(%+X)" % (a, b, b-a) for a, b in sorted(uniq.items())))
print("ambiguous:", {"%06X" % a: ["%06X" % x for x in h] for a, h in res.items() if len(h) > 1})
print("unmatched:", ["%06X" % t for t, h in res.items() if not h])

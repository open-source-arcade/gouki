#!/usr/bin/env python3
"""Every object pool of the engine, in vsavj and vsav2, with its per-type
handler table: base, object count and stride, dispatcher, table, entries,
and which types' handlers differ between the games (by masked signature).
The dispatcher is one shape in every pool of both games:

    lea (base,a5),a6 ; move.b #n,(0xb5,a5) ; tst.b (a6) ; beq ; moveq #0,d0 ;
    move.b (2,a6),d0 ; add.w d0,d0 ; add.w d0,d0 ; movea.l (0x12,pc,d0.w),a0 ;
    moveq #0,d0 ; jsr (a0) ; lea (stride,a6),a6 ; subq.b #1,(0xb5,a5) ; bne

A type past the table runs the bytes after it as an address [MEASURED
2026-09-20, the vsavjx port]. Stdlib; reads gouki's cached images.

    python3 probes/static/object-pools.py
"""
import re, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def img(g): return (ROOT / ".cache" / g / "program-code.bin").read_bytes()
vc, cc = img("vsav"), img("vsav2")
u32 = lambda im, a: struct.unpack_from('>I', im, a)[0]
u16 = lambda im, a: struct.unpack_from('>H', im, a)[0]

def pools(im):
    out = []
    for m in re.finditer(rb'\x4d\xed(..)\x1b\x7c\x00(.)\x00\xb5', im):
        a = m.start(); base = struct.unpack('>H', m.group(1))[0]; n = m.group(2)[0]
        if im[a+0x18:a+0x1C] != bytes.fromhex('207B0012'): continue
        stride = u16(im, a + 0x22) if im[a+0x20:a+0x22] == b'\x4d\xee' else None
        tbl = a + 0x2C; k = 0
        while 0x1000 <= u32(im, tbl + 4*k) < 0x100000 and not u32(im, tbl + 4*k) & 1: k += 1
        out.append({'base': base, 'n': n, 'stride': stride, 'disp': a, 'table': tbl, 'entries': k})
    return out

def sig(im, a, n=32):
    b, m = bytearray(im[a:a+n]), bytearray(b'\xff'*n); i = 0
    while i <= n-4:
        if b[i] == 0 and b[i+1] <= 0x3F and (b[i+1] or b[i+2]):
            for k in range(4): m[i+k] = 0
            i += 4
        else:
            if (b[i] & 0xF0) == 0x60: m[i+1] = 0
            i += 2
    return bytes(b), bytes(m)
def match(p, m, q): return all(not m[k] or q[k] == p[k] for k in range(len(p)))

pv, pc = {p['base']: p for p in pools(vc)}, {p['base']: p for p in pools(cc)}
print("pool      objects  vsavj dispatcher/table/entries   vsav2 dispatcher/table/entries   differing types (shared range)")
for base in sorted(set(pv) | set(pc)):
    a, b = pv.get(base), pc.get(base)
    diff = []
    if a and b:
        for k in range(min(a['entries'], b['entries'])):
            p, m = sig(cc, u32(cc, b['table'] + 4*k))
            if not match(p, m, vc[u32(vc, a['table'] + 4*k):u32(vc, a['table'] + 4*k) + 32]): diff.append('%02X' % k)
    fmt = lambda p: '%06X/%06X/%-3d' % (p['disp'], p['table'], p['entries']) if p else '--'
    objs = '%d x %s' % ((a or b)['n'], ('0x%X' % (a or b)['stride']) if (a or b)['stride'] else '?')
    print("a5+%04X  %-9s %-30s %-30s %s" % (base, objs, fmt(a), fmt(b), ' '.join(diff) or '-'))

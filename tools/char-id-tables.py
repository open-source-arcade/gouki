#!/usr/bin/env python3
"""Every table the engine indexes by CHAR_ID, in both games, paired: the lookup idiom is
`move.b (0x382,aN),d0 ; <scaling> ; movea.l #table,a0`, and the scaling code is identical in the two builds, so
the tables pair by (scaling, order). The port already repoints the pointer tables (family, box rows, palette,
names); everything else is a RAW per-character record (jump physics, dash physics, walk speeds, status
palettes...) and is copied verbatim -- `char_structs` in the port config. `--write` replaces that field.

    python3 tools/char-id-tables.py --port hacks/vsavjx/ports/huitzil.json [--write]

[MEASURED 2026-09-21] the jump physics table (vsavj 0xBDB7A, 0x30 bytes a character) was the reason Huitzil's
apex was 2 px high and his hover profile off: the port had repointed 27 family tables and none of these.
"""
import json, re, struct, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT / "hacks" / "vsavjx" / "tools"))   # LAYER EXCEPTION (tools/deps.py HACK_IMPORT_EXCEPTIONS): --port mode reads a hack config
from port_config import load_port
PORT_PATH = Path(sys.argv[sys.argv.index("--port") + 1]); PORT, _ENG = load_port(PORT_PATH)
DON, TGT = PORT["donor"], {"vsavj": "vsav"}.get(PORT["target"], PORT["target"])
cc = (ROOT / ".cache" / DON / "program-code.bin").read_bytes(); vc = (ROOT / ".cache" / TGT / "program-code.bin").read_bytes()
vd = (ROOT / ".cache" / TGT / "program-data.bin").read_bytes()
H = lambda x: int(x, 16)
STRIDE = {  # scaling code (between the move.b and the movea.l) -> bytes per character
    '': 1, 'e548': 4, '4880 e548': 4, '4880 d040': 2, 'd040': 2, '4880 e748': 8, '4880 e748 d041': 8, '4880 eb48 d041': 32, 'eb48': 32,
    '4880 3400 d040 d042 e948 d041': 0x30, '0240 001f eb48 3800 d029 03b3': 32,
}
def scan(im):
    out = []
    # the player's CHAR_ID (0x382,aN), or a projectile's copy of its owner's at (0x9C,aN) [MEASURED 2026-09-21:
    # the missile's hitbox tables are looked up that way, and were Bishamon's until this idiom was scanned]
    for m in re.finditer(rb'\x10[\x28-\x2f](?:\x03\x82|\x00\x9c)', im[:0x100000]):
        a = m.start(); win = im[a:a+0x28]; k = win.find(b'\x20\x7c')
        if k < 0 or k & 1: continue
        base = struct.unpack_from('>I', im, a + k + 2)[0]
        if not (0x80000 <= base < 0x400000): continue
        out.append((a, base, win[4:k].hex(' ', 2)))
    return out
def distinct(sites):
    d = {}
    for a, b, ops in sites:
        ops = re.sub(r'4eb9 00[0-9a-f]{2} [0-9a-f]{4}', '4eb9 ADDR', ops)   # a jsr abs.l in the window (SetPlayerGraphicsBank) differs by address only
        if b in d and d[b][0] != ops: continue                                # one table, two idioms: keep the first
        d.setdefault(b, (ops, []))[1].append(a)
    return sorted(d.items())
V, D = distinct(scan(vc)), distinct(scan(cc))
assert len(V) == len(D), 'the two games do not have the same number of CHAR_ID-indexed tables (%d vs %d): pair by hand' % (len(V), len(D))
covered = set()
fam = PORT['family']; FS = H(fam['stride'])
for gi, td in enumerate(fam['vsavj']):
    for t in range(fam['tables'][gi]): covered.add(H(td) + t*FS)
for r in PORT.get('box_rows', {}).values(): covered.add(H(r['vsavj']))
covered.add(H(PORT['palette_table']['vsavj']))
for ct in PORT.get('char_tables', []): covered.add(H(ct['vsavj']))
for ht in PORT.get('hud_tables', []): covered.add(H(ht['vsavj']))
structs = []
for (bj, (opsj, sj)), (bd, (opsd, sd)) in zip(V, D):
    assert opsj == opsd, 'scaling differs at %06X/%06X: %s vs %s' % (bj, bd, opsj, opsd)
    st = STRIDE.get(opsj)
    # a table whose entries point into the donor's code region holds per-character DATA blocks (hitbox rows):
    # those are `box_rows` (pointer + mirror), never raw copies
    ptr = st == 4 and 0x1000 <= struct.unpack_from('>I', vd, bj + 4*8)[0] < 0x100000
    tag = 'covered' if bj in covered else ('stride ?' if st is None else ('POINTER table: add to box_rows' if ptr else 'raw %d' % st))
    print('%06X / %06X  %-34s x%d  %s' % (bj, bd, opsj or '(byte)', len(sj), tag))
    if bj not in covered and st is not None and not ptr:
        structs.append({'vsavj': '0x%06X' % bj, DON: '0x%06X' % bd, 'stride': st, 'why': 'CHAR_ID-indexed record, scaling `%s`, %d lookup site(s) (vsavj %06X)' % (opsj or 'none', len(sj), sj[0])})
print('\n%d raw struct tables; config has %d' % (len(structs), len(PORT.get('char_structs', []))))
if '--write' in sys.argv:
    raw = json.load(open(PORT_PATH)); raw['char_structs'] = structs   # write the RAW config, not the engine-merged view
    json.dump(raw, open(PORT_PATH, 'w'), indent=1); print('written')

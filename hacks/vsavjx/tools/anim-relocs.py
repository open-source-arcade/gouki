#!/usr/bin/env python3
"""Every ROM POINTER inside Huitzil's animation data, for the vsavjx mirror.

build-port.py's row patch points vsavj's slot-0x18
rows at the mirror (+0xA00000), but the animation data those rows lead to is
full of vsav2-ABSOLUTE longwords that the row patch never touched -- and in
vsavjx they resolve into vsavj's own image. [MEASURED 2026-09-20] Huitzil's
5LP loads its frame, the sprite-piece walker (0x01B4A4) reads the block
pointer as vsavj bytes, gets a piece count of ~0xFE39 and spins for the rest
of the match with the 68k never returning to the object loop (round clock
frozen at 0x62, no object main entered).

The walk, from phobos docs/animation-pipeline-decoded.md and the two draw
dispatchers read on 2026-09-20 (player objects 0x01AFBA, effect objects
0x01B802; every handler prologue disassembled):

  row R = table of word offsets from R, entries = min(non-zero offset)/2; 0 = none
  frame record (24 bytes; 8 for the effects row): +0x04 long -> sprite
                        block [POINTER]; +0x01 flags: bit7 -> the long at
                        +stride is the loop target [POINTER]; bit6 -> end;
                        else the next record at +stride
  sprite block header word at +0x00, then:
      00: +6 long [POINTER]     02: +6 long [POINTER]   04: no pointer
      06: +8 long [POINTER]     08: +6 long [POINTER]   0A: draws nothing

THE STRIDE RULE (detect_stride). The engine has three frame steppers -- vsavj 0x015030 (8-byte records, loop
pointer at +8), 0x01505A (24-byte, +0x18), 0x01509C (16-byte, +0x10) -- chosen per OBJECT, so the data does not
say which stride a row uses. Player rows (`fixed_stride_rows`) are pinned to 0x18. Every other animation is tried
at 8, 16 and 24: one point per record (up to three) whose +4 is a valid sprite block, plus a bonus when the walk
reaches an END record (flag 0x40) or a LOOP record (flag 0x80) first; the highest score wins, ties to the smaller
stride. A LOOP earns the bonus only if its target -- the long at +stride -- is an even address inside the SAME
animation row and is itself a frame record (valid block at +4). Why: in a run of 8-byte records, +0x10 and +0x20
often hold valid blocks too, and if +0x10*k lands on a looping record the unconstrained bonus made 16 beat the
true 8; the walk then relocated rec+0x10 (a harmless block pointer) and left the real loop pointer at rec+8 as a
vsav2 address. [MEASURED 2026-10-05] 33 relocations were missing this way across the three ports (Huitzil 8,
Donovan 15, Pyron 10: 31 loop pointers + 2 rec+4), one of them a reproducible match crash (below, and the wiki
tiddler "vsavjx Is Not Invisible to Stock Play", section 8). Running the pre-fix walker with --check against the
committed lists reports STALE (Huitzil: regenerated 7093, -8).

Prints the census and writes hacks/vsavjx/data/<name>-data-relocs.json:
[{at, old, new, kind}] with new = old + 0xA00000. Stdlib; reads gouki's
cached vsav2 image.

    python3 hacks/vsavjx/tools/anim-relocs.py --port hacks/vsavjx/ports/huitzil.json
    python3 hacks/vsavjx/tools/anim-relocs.py --port hacks/vsavjx/ports/huitzil.json --check   # exit 1 if the committed list is stale

build-port.py runs the --check form for every port before applying its list.
"""
import json, struct
from pathlib import Path
import sys
from port_config import load_port, ROOT, PORTS, DATA
PORT, _ENG = load_port(sys.argv[sys.argv.index("--port") + 1] if "--port" in sys.argv else PORTS / "huitzil.json")
im = (ROOT / ".cache" / PORT["donor"] / "program-data.bin").read_bytes()
u16 = lambda a: struct.unpack_from('>H', im, a)[0]
u32 = lambda a: struct.unpack_from('>I', im, a)[0]
MIRROR = int(PORT["mirror"], 16)
ROWS = {k: int(v, 16) for k, v in PORT["anim_roots"].items()}
# The walk rules -- block_ok, the stride rule, the row-entry count -- live in anim_walk.py, shared with
# port_anim_export.py (the fact database's copy of these animations), so the two cannot disagree. The STRIDE RULE
# and TAGGED POINTERS notes above and below are the measurements behind them.
from anim_walk import DonorAnims, TAGS, is_rom
W = DonorAnims(im, ROWS, PORT["fixed_stride_rows"])
block_ok, detect_stride = W.block_ok, W.detect_stride
BLOCK_PTR = {0x00: 6, 0x02: 6, 0x06: 8, 0x08: 6}      # header -> offset of the one pointer
NO_PTR = {0x04, 0x0A}

relocs, seen_rec, seen_blk, notes = {}, set(), set(), []
# TAGGED POINTERS. [MEASURED 2026-10-05] Donovan's projectile row 0x289EF6 entry 11 is the record 0x28A550, whose +4 is
# 0x0229D590: block 0x29D590 with 0x02 in the top byte (the 0x28C4B4 record holds the same block untagged). The draw
# reads it with `movea.l (4,a0),a0` (vsavj 0x01AFAE), and the 68000's 24-bit bus drops the 0x02, so the tag is not an
# address. The walker took only 0x100000..0x3FFFFF longwords as pointers, abandoned the animation, and its +4 stayed a
# vsav2 address: the draw read vsavj's bytes at 0x29D590, went down the donor draw and executed 0xA1F57A (ILLEGAL,
# fuzz seed 14, frame 460). A record +4 or loop pointer is now taken by its low 24 bits; the relocation adds the
# mirror to the whole longword, so the tag is kept (0x0229D590 -> 0x02C9D590). Block-internal pointers stay untagged-only.
# Only the tags 0x01 and 0x02 count: across the three ports every tagged +4 whose record also has sane flags and whose
# block has header 0x0002 carries one of them (Donovan 0x01291154.., 0x0129E8FC..; Pyron 0x01274C18..; Donovan
# 0x0229D590). Letting ANY top byte through also took 30-odd longwords of non-animation data (tags 0x10..0xAC, blocks
# that are runs of zeros) once an abandoned walk ran on, so the tag set is closed [OBSERVED 2026-10-05, this census].
TAG_KINDS = ('rec+4', 'gap rec+4')
tags = {}
def reloc(at, kind):
    old = u32(at)
    # ... and only in a record that looks like one: flag byte +1 with no bits but end/loop, word +2 zero (every genuine
    # tagged record above is 0x0100/0x0180/0x0200/0x0280/0xFF40 then 0x0000; the data the walk strays into is not)
    tagged = kind in TAG_KINDS and (old >> 24) in TAGS and not (im[at - 3] & 0x3F) and u16(at - 2) == 0
    if not is_rom(old & 0xFFFFFF if tagged else old): notes.append("%s at %06X: %08X not a vsav2 data pointer, left alone" % (kind, at, old)); return None
    if tagged: tags[old >> 24] = tags.get(old >> 24, 0) + 1
    relocs.setdefault(at, {'at': '%06X' % at, 'old': '%08X' % old, 'new': '%08X' % ((old + MIRROR) & 0xFFFFFFFF), 'kind': kind + (' tagged' if tagged else '')})
    return old & 0xFFFFFF

# Header 0x000C is a COMPOUND block, vsav2-only [ROM 2026-09-20, vsav2 player-object draw table entry 0x0C ->
# 0x01A1FC]: +2 count-1, then 8-byte entries [x.w][y.w][sub-block ptr.l], each sub-block dispatched through
# the header switch again. vsav2's effect dispatcher renders 0x0C as nothing; the player dispatcher (which
# also draws pool-0x5400 objects such as his Plasma Beam) renders it. Every sub-block pointer is relocated
# and walked; the builder's draw trampolines carry the handler for mirror objects.
def walk_block(b, player_row=False):
    if b in seen_blk: return
    seen_blk.add(b); h = u16(b)
    if h in BLOCK_PTR: reloc(b + BLOCK_PTR[h], 'block%02X+%d' % (h, BLOCK_PTR[h]))
    elif h == 0x0C:
        n = u16(b + 2) + 1
        for i in range(n):
            sb = reloc(b + 4 + 8*i + 4, 'block0C entry %d ptr' % i)
            if sb is not None: walk_block(sb, player_row)
    elif h not in NO_PTR: notes.append("block at %06X: unknown header %04X" % (b, h))

def walk_anim(rec, tag, stride=0x18):
    for _ in range(4096):
        if rec in seen_rec: return
        seen_rec.add(rec)
        if not block_ok(u32(rec + 4), rec):   # a real record's block is even, in ROM, and has a known header
            notes.append("%s: record %06X is not a frame record (+4 = %08X), animation abandoned" % (tag, rec, u32(rec + 4))); return
        b = reloc(rec + 4, 'rec+4'); walk_block(b)
        flags = im[rec + 1]
        if flags & 0x80:
            t = reloc(rec + stride, 'rec+%#x loop' % stride)
            if t is not None and t not in seen_rec: rec = t; continue
            return
        if flags & 0x40: return
        rec += stride
    notes.append("%s: animation from %06X exceeded 4096 records" % (tag, rec))

for name, row in ROWS.items():
    n = W.entry_count(name)                 # first entry's offset, capped by the next row; an earlier EVEN entry wins
    before = len(relocs)
    strides = {}
    for i in range(n):
        o = u16(row + 2*i)
        if o and not (o & 1): st = detect_stride(row + o, name); strides[st] = strides.get(st, 0) + 1
    for i in range(n):
        o = u16(row + 2*i)
        if o and not (o & 1): walk_anim(row + o, '%s[%d]' % (name, i), detect_stride(row + o, name))
    print("%-14s row %06X: %3d entries, %4d records so far, %4d new relocations, strides %s" % (name, row, n, len(seen_rec), len(relocs) - before, dict(sorted(strides.items()))))
# Tables of block pointers by CHAR_ID (the CSS/VS/win name plates): each donor entry is one block, walked as such
for ct in PORT.get('char_tables', []):
    e = u32(int(ct[PORT['donor']], 16) + 4*PORT['donor_char_id'])   # entry = base + 4*id (the loader's -4 is the record view)
    if is_rom(e) and block_ok(e): walk_block(e); print("char table %s: block %06X walked" % (ct[PORT['donor']], e))
# Gap fill. A handler can INDEX into an animation instead of stepping it: the type-0x02 effect handler adds
# sub-type*8 to its row entry [MEASURED 2026-09-20 on vsavjx: object 02/03 held anim 0x2B8198 = entry 0x2B8180
# + 3*8, whose block pointer the step walk never reached because record 1 carries the end flag; the sprite
# walker then read vsav2 pointers out of vsavj's ROM and spun for 117 frames]. So between two visited records
# of one row, and past the last, every slot at the walked stride whose +4 is a valid block is relocated too.
rec_stride = {}
for name, row in ROWS.items():
    n_ = u16(row) // 2
    # one stride per row for the gap fill: the row's majority (a record's own detection can read 16/24 off
    # a run of 8-byte records whose +8/+16 happen to hold valid blocks too)
    counts = {}
    for i in range(n_):
        o = u16(row + 2*i)
        if o and not (o & 1): st = detect_stride(row + o, name); counts[st] = counts.get(st, 0) + 1
    row_st = max(counts, key=counts.get) if counts else 0x18
    for i in range(n_):
        o = u16(row + 2*i)
        if o and not (o & 1):
            st = row_st; r = row + o
            for _ in range(4096):
                if r in rec_stride: break
                if r not in seen_rec: break
                rec_stride[r] = st; r += st
gap = 0
visited = sorted(rec_stride)
row_bounds = sorted(ROWS.values()) + [0x400000]
for k, r in enumerate(visited):
    st = rec_stride[r]; nxt = visited[k + 1] if k + 1 < len(visited) else None
    limit = min([b for b in row_bounds if b > r] or [0x400000])          # never into the next row's table
    c = r + st
    while c + 8 <= limit and (nxt is None or c < nxt):
        if c in seen_rec: c += st; continue
        if not block_ok(u32(c + 4), c): break
        seen_rec.add(c); rec_stride[c] = st
        b = reloc(c + 4, 'gap rec+4'); walk_block(b); gap += 1
        if im[c + 1] & 0x80: reloc(c + st, 'gap rec+%#x loop' % st)
        c += st
print("gap fill: %d records reached by indexing rather than stepping" % gap)
kinds = {}
for r in relocs.values(): kinds[r['kind']] = kinds.get(r['kind'], 0) + 1
print("relocations: %d  by kind: %s" % (len(relocs), kinds))
print("tagged record pointers by top byte: %s" % ({"%02X" % k: v for k, v in sorted(tags.items())} or "none"))
lo = min(int(r['old'], 16) for r in relocs.values()); hi = max(int(r['old'], 16) for r in relocs.values())
print("pointer targets span %06X..%06X; blocks %d" % (lo, hi, len(seen_blk)))
for n_ in notes[:20]: print("note:", n_)
if len(notes) > 20: print("... %d notes" % len(notes))
out = DATA / ("%s-data-relocs.json" % PORT["name"])
fresh = sorted(relocs.values(), key=lambda r: r['at'])
if "--check" in sys.argv:
    # A STALE committed list is silent: build-port applies it without complaint and the walk's missing
    # pointers resolve into vsavj's own image. [MEASURED 2026-10-03] donovan-data-relocs.json predated the
    # char_tables walk, lacked the portrait block's coord pointers (0x2A63F6, 0x2A6584, +4), and two of the
    # seven CSS portrait pieces drew off-screen. So compare, never write; exit 1 on any difference.
    have = json.load(open(out)) if out.exists() else None
    if have == fresh: print("fresh:", out.relative_to(ROOT), "(%d relocations)" % len(fresh)); sys.exit(0)
    hk = {r['at'] for r in have or []}; fk = {r['at'] for r in fresh}
    print("STALE: %s -- committed %s, regenerated %d (+%d missing, -%d extra, %d changed); rerun without --check"
          % (out.relative_to(ROOT), "absent" if have is None else len(have), len(fresh), len(fk - hk), len(hk - fk),
             sum(1 for r in have or [] if r['at'] in fk and r not in fresh)))
    sys.exit(1)
json.dump(fresh, open(out, 'w'), indent=0)
print("wrote", out.relative_to(ROOT))

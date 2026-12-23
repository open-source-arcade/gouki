#!/usr/bin/env python3
"""Derive a port's code blocks, claimed object types and animation roots from
the donor image, given only the donor CHAR_ID: the part of a port config that
was hand-listed for Huitzil. Prints them next to the config's current lists
so a difference is a finding, not a silent change; --write replaces them.

    python3 hacks/vsavjx/tools/port-closure.py --port hacks/vsavjx/ports/huitzil.json [--write]

How (all shapes measured on the Huitzil port, 2026-09-20):
  seeds      the character's code rows (family tables whose donor row is in
             code and not a shared engine routine: shared = used by >= 3 roster
             rows or has a target twin by masked signature)
  block      a character's code is CONTIGUOUS per game: the block is [lowest
             seed, first code row of another character above it), then grown by
             PC-relative branches (bsr/bra.w/bra.b) that leave it -- the tail
             stubs -- until it stops growing
  types      object types the block stamps (`move.b #t,(2,aN)`, `move.w
             #tt.ss,(2,aN)`, `move.l #$0100ttss,(aN)`) and, transitively, types
             stamped by helpers it calls and by the handlers of claimed types;
             per pool by the dispatcher census (probes/static/object-pools.py's
             shape), a claimed type's handler block = [table[t], next handler)
  roots      `movea.l #row` / `lea row.l` immediates in every block that land in
             the donor's data (0x100000..0x3FFFFF), plus the five animation
             tables' rows (tables 0-4)
"""
import json, re, struct, sys
from pathlib import Path
from port_config import load_port, ROOT, TOOLS
PORT_PATH = Path(sys.argv[sys.argv.index("--port") + 1]); PORT, ENG = load_port(PORT_PATH)
DON, TGT = PORT["donor"], {"vsavj": "vsav"}.get(PORT["target"], PORT["target"])
cc, cd = (ROOT / ".cache" / DON / "program-code.bin").read_bytes(), (ROOT / ".cache" / DON / "program-data.bin").read_bytes()
vc = (ROOT / ".cache" / TGT / "program-code.bin").read_bytes()
u16 = lambda im, a: struct.unpack_from('>H', im, a)[0]; u32 = lambda im, a: struct.unpack_from('>I', im, a)[0]; s16 = lambda im, a: struct.unpack_from('>h', im, a)[0]
H = lambda x: int(x, 16); DID = PORT["donor_char_id"]; fam = PORT["family"]; FS = H(fam["stride"])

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
def has_twin(a):
    p, m = sig(cc, a); hits = 0
    for i in range(0, 0x100000 - 32, 2):
        if all(not m[k] or vc[i+k] == p[k] for k in range(32)):
            hits += 1
            if hits > 1: return False
    return hits == 1

# 1. seeds and every other character's code rows
seeds, others = [], []
for gi, td in enumerate(fam[DON]):
    for t in range(fam["tables"][gi]):
        base = H(td) + t*FS
        rows = [u32(cd, base + 4*c) for c in range(32)]
        r = rows[DID]
        if r and r < 0x100000 and r != 0xFFFFFFFF:
            shared = sum(1 for c in range(16) if rows[c] == r)
            if shared < 3 and not has_twin(r): seeds.append(r)
        for c in range(32):
            if c != DID and 0x1000 <= rows[c] < 0x100000: others.append(rows[c])
seeds = sorted(set(seeds)); others = sorted(set(others))
lo = min(seeds); hi = min(o for o in others if o > lo)
print("seeds: %s" % ' '.join('%06X' % s for s in seeds))
print("contiguous block: %06X..%06X (next character's row at %06X)" % (lo, hi, hi))

# 2. grow by PC-relative branches leaving the block
def branch_targets(a, b):
    out = set()
    for i in range(a, b - 4, 2):
        op = u16(cc, i)
        if op in (0x6000, 0x6100): out.add(i + 2 + s16(cc, i + 2))
        elif (op & 0xFF00) in (0x6000, 0x6100) and (op & 0xFF) not in (0, 0xFF): out.add(i + 2 + struct.unpack_from('>b', cc, i + 1)[0])
        elif op == 0x4EFB and u16(cc, i + 2) == 0x1002:           # jmp (2,pc,d1.w): a self-terminating word table of arms follows
            base = i + 4; n = max(1, u16(cc, base) // 2); k = 0     # the smallest offset is the table's own length
            while k < n:
                o = u16(cc, base + 2*k)
                if o and not o & 1 and 2 <= o < 2*n: n = o // 2
                k += 1
            for k in range(n):
                t = base + s16(cc, base + 2*k)
                if 0x1000 <= t < 0x100000 and not t & 1: out.add(t)
    return out
blocks = [[lo, hi, 'handler block']]
def covered(a): return any(x <= a < y for x, y, _ in blocks)
grown = True
while grown:
    grown = False
    for x, y, _ in list(blocks):
        for t in sorted(branch_targets(x, y)):
            if not covered(t) and 0x1000 <= t < 0x100000:
                # extend to the routine: from t to the next rts (4E75) or jmp abs (4EF9) + 6, at most 0x100
                e = t
                while e < t + 0x100 and u16(cc, e) not in (0x4E75,): e += 2
                blocks.append([t, e + 2, 'reached PC-relatively from %06X..%06X' % (x, y)]); grown = True
print("blocks after PC-relative growth:", ' '.join('%06X-%06X' % (x, y) for x, y, _ in blocks))

# 2b. ENGINE ARMS: the donor's engine tests CHAR_ID == his and branches to code of his own (vsav2's jump state
# for Huitzil: the hover). The arm is the beq target; it ends where code is first entered from OUTSIDE the
# arm (another routine's start) -- the arm's own sub-state table and the switch site are its only entries.
def outside_entries(a, b):
    ins = set()
    for i in range(0x1000, 0x100000 - 6, 2):
        if a <= i < b: continue
        op = u16(cc, i); t = None
        if (op & 0xF000) == 0x6000: t = i + 2 + (s16(cc, i + 2) if (op & 0xFF) == 0 else struct.unpack_from('>b', cc, i + 1)[0])
        elif op in (0x4EB9, 0x4EF9): t = u32(cc, i + 2)
        if t is not None and a < t < b: ins.add(t)
    return ins
for arm in PORT.get('engine_arms', []):
    site = H(arm['vsav2_site']); assert u16(cc, site) == 0x0C2E and u16(cc, site + 2) == DID and u16(cc, site + 4) == 0x0382, 'not a cmpi.b #id,(0x382,a6) site'
    a = site + 8 + s16(cc, site + 8) if u16(cc, site + 6) == 0x6700 else site + 8 + struct.unpack_from('>b', cc, site + 7)[0]
    b = a + 0x2000
    while True:
        ins = outside_entries(a, b)
        if not ins: break
        nb = min(ins)
        if nb >= b: break
        b = nb
    blocks.append([a, b, 'engine arm: %s' % arm['why']]); arm['_arm'] = a
    print("engine arm %s: %06X..%06X (%d bytes)" % (arm['vsav2_site'], a, b, b - a))
leaving = sorted(t for t in branch_targets(lo, hi) if not (lo <= t < hi))
print("PC-relative targets leaving the block:", ' '.join('%06X' % t for t in leaving[:20]))

# 3. object types stamped, transitively through helpers and claimed handlers (ENG loaded via load_port)
pools = ENG["pools"]
ALLOC = {DON: {H(a[DON]): a["base"] for a in ENG["allocators"]}, TGT: {H(a[TGT]): a["base"] for a in ENG["allocators"]}}
STAMP_PATS = (rb'[\x11\x13\x15\x17\x19\x1b\x1d]\x7c\x00(.)\x00\x02', rb'[\x31\x33\x35\x37\x39\x3b\x3d]\x7c(.).\x00\x02', rb'[\x20\x22\x24\x26\x28\x2a\x2c]\xbc\x01\x00(.).')
def stamps(a, b, im=None, game=None):
    """(pool base or None, type, site) for every type stamp in [a, b): the pool is the allocator called in the 0x60 bytes before"""
    im, alloc = (cc if im is None else im), ALLOC[game or DON]; out = set()
    for pat in STAMP_PATS:
        for m in re.finditer(pat, im[a:b], re.S):
            site = a + m.start(); pool = None
            for i in range(max(a, site - 0x60), site, 2):
                if u16(im, i) == 0x4EB9 and u32(im, i + 2) in alloc: pool = alloc[u32(im, i + 2)]
            out.add((pool, m.group(1)[0], site))
    return out
def calls(a, b):
    return {u32(cc, i + 2) for i in range(a, b - 6, 2) if u16(cc, i) in (0x4EB9, 0x4EF9) and u32(cc, i + 2) < 0x100000}
def routine_end(t):
    e = t
    while e < t + 0x80 and u16(cc, e) != 0x4E75: e += 2
    return e + 2
def handler_extent(table, n, t):
    h = u32(cd if False else cc, table + 4*t)
    nxt = sorted(x for x in (u32(cc, table + 4*k) for k in range(n)) if x > h)
    return h, (nxt[0] if nxt else h + 0x400)
claimed, shared_types = {}, {}
ALL_STAMPS = None
def null_handler(p):
    """the target's placeholder handler: the one value that fills >= 3 unused slots of its table (pool 0x5400's 0x080B44)"""
    from collections import Counter
    v, n = Counter(u32(vc, H(p["vj_table"]) + 4*k) for k in range(p["vj_n"])).most_common(1)[0]
    return v if n >= 3 else None
def shared_elsewhere(pool_base, t):
    """sites in the TARGET image that stamp this type into this pool (or into an unknown pool): the type is
    live there without the port, so the donor's handler may only run for mirror-owned objects"""
    global ALL_STAMPS
    if ALL_STAMPS is None: ALL_STAMPS = stamps(0, 0x100000, vc, TGT)
    return sorted(site for pb, tt, site in ALL_STAMPS if tt == t and pb in (pool_base, None))
seen_types = set(); frontier = list(blocks)
# helpers the block calls that stamp types (e.g. a spawn helper): include them as small blocks
for x, y, _ in list(blocks):
    for t in calls(x, y):
        if not covered(t) and stamps(t, routine_end(t)):
            blocks.append([t, routine_end(t), 'spawn helper called from %06X..%06X' % (x, y)])
frontier = list(blocks)
while frontier:
    x, y, _ = frontier.pop()
    for pool_base, t, _site in stamps(x, y):
        for p in pools:
            if pool_base is not None and p["base"] != pool_base: continue
            tbl, n = H(p["v2_table"]), p["v2_n"]
            if t < n and (p["base"], t) not in seen_types:
                # is this type's DONOR handler different from the target's (only then is it "his")?
                hj = u32(vc, H(p["vj_table"]) + 4*t) if t < p["vj_n"] else None
                hd = u32(cc, tbl + 4*t)
                pj, mj = sig(cc, hd)
                same = hj is not None and all(not mj[k] or vc[hj+k] == pj[k] for k in range(32))
                seen_types.add((p["base"], t))
                if not same:
                    claimed.setdefault(p["base"], set()).add(t)
                    a, b = handler_extent(tbl, n, t)
                    if not covered(a): blocks.append([a, b, 'pool %s type 0x%02X handler' % (p["base"], t)]); frontier.append(blocks[-1])
# leaves: routines his blocks call by absolute address that the thunk map's resolver (hacks/vsavjx/tools/thunk-map.py:
# signatures, recogniser stubs, voice stubs, the port's hand map) cannot place in the target -- new donor
# helpers sitting outside the contiguous block (the projectile pool's leaf helpers, an init-child copy
# routine). They run from the mirror, so they are blocks too (their own calls are sites), and their
# hand entries (`mirror-leaf`, `copy-routine`) become redundant: in-block targets map to the mirror.
sys.path.insert(0, str(TOOLS)); import importlib
R = importlib.import_module("thunk-map").Resolver(PORT)
LEAF_METHODS = ("unresolved", "mirror-leaf", "copy-routine")
grown = True
while grown:
    grown = False
    for x, y, _ in list(blocks):
        todo = [t for t in sorted(calls(x, y)) if not covered(t) and t >= 0x1000]
        for t, (b, m, note) in R.resolve(todo, [(bx, by) for bx, by, _ in blocks]).items():
            if b is None and m in LEAF_METHODS and not covered(t):
                blocks.append([t, routine_end(t), 'leaf helper (%s) called from %06X..%06X' % (m, x, y)]); grown = True
# a claimed type the TARGET also has a handler for, stamped by code outside every block of the port, is shared:
# the donor's handler must run only for mirror-owned objects (mirror_if_owner). A type the target has no
# handler for (t >= vj_n) is his whoever stamps it.
for p in pools:
    for t in sorted(claimed.get(p["base"], set())):
        unused = t < p["vj_n"] and u32(vc, H(p["vj_table"]) + 4*t) == null_handler(p)   # the target never runs anything for it
        sites = shared_elsewhere(p["base"], t) if t < p["vj_n"] and not unused else []
        if unused: print("  pool %s type 0x%02X is an unused slot in the target (placeholder handler): his alone" % (p["base"], t))
        if sites:
            claimed[p["base"]].discard(t); shared_types.setdefault(p["base"], set()).add(t)
            print("  pool %s type 0x%02X is stamped by the target at %s" % (p["base"], t, ' '.join('%06X' % x for x in sites[:6])))
print("claimed types (his alone):", {k: sorted('0x%02X' % t for t in v) for k, v in claimed.items()})
print("shared-but-changed types (mirror_if_owner candidates):", {k: sorted('0x%02X' % t for t in v) for k, v in shared_types.items()})

# 4. data roots
roots = {}
for x, y, name in blocks:
    for i in range(x, y - 6, 2):
        if u16(cc, i) in (0x207C, 0x227C, 0x247C, 0x41F9, 0x43F9, 0x45F9):
            v = u32(cc, i + 2)
            if 0x100000 <= v < 0x400000: roots['root_%06X' % v] = v
for t, nm in enumerate(('main', 'attacks', 'hurt', 'throw', 'projectile')):
    roots[nm] = u32(cd, H(fam[DON][0]) + t*FS + 4*DID)
named = {H(v): k for k, v in PORT.get("anim_roots", {}).items()}
roots = {(named.get(v, k) if k.startswith('root_') else k): v for k, v in roots.items() if not (k.startswith('root_') and v in roots.values() and any(kk != k and vv == v for kk, vv in roots.items() if not kk.startswith('root_')))}
print("roots:", ' '.join('%s=%06X' % (k, v) for k, v in sorted(roots.items(), key=lambda kv: kv[1])))
blocks = [b for b in blocks if not any(o is not b and o[0] <= b[0] and b[1] <= o[1] for o in blocks)]   # drop blocks inside another
print("blocks:", ' '.join('%06X-%06X' % (x, y) for x, y, _ in sorted(blocks)))
for x, y, n in sorted(blocks): print("  %06X-%06X  %s" % (x, y, n))
print("\nconfig has blocks: %s" % ' '.join('%s-%s' % (a[2:], b[2:]) for a, b, _ in PORT.get("blocks", [])))
print("config has claimed_types: %s" % PORT.get("claimed_types", {}))
print("config has mirror_if_owner: %s (candidates above)" % PORT.get("mirror_if_owner"))
print("config has anim_roots: %s" % ' '.join('%s=%s' % (k, v[2:]) for k, v in sorted(PORT.get("anim_roots", {}).items(), key=lambda kv: kv[1])))
if "--write" in sys.argv:
    raw = json.load(open(PORT_PATH))   # write the RAW config, not the engine-merged view
    raw["blocks"] = [['0x%06X' % x, '0x%06X' % y, n] for x, y, n in blocks]
    raw["claimed_types"] = {k: ['0x%02X' % t for t in sorted(v)] for k, v in claimed.items()}
    raw["anim_roots"] = {k: '0x%06X' % v for k, v in roots.items()}
    # mirror_if_owner stays the config's decision: the candidates are reported beside it
    raw["mirror_if_owner_candidates"] = {k: ['0x%02X' % t for t in sorted(v)] for k, v in shared_types.items()}
    json.dump(raw, open(PORT_PATH, 'w'), indent=1); print("written")

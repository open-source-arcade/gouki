#!/usr/bin/env python3
"""Every rewrite the mirror needs so a ported character's donor-game code runs
against the target engine: hacks/vsavjx/data/<name>-thunk-patch.json, generated
from the thunk maps (hacks/vsavjx/tools/thunk-map.py, one per block of the port) rather
than kept by hand. Port-driven: --port hacks/vsavjx/ports/<name>.json.

    python3 hacks/vsavjx/tools/gen-thunk-patch.py --port hacks/vsavjx/ports/huitzil.json   # writes the JSON, prints the census
    python3 hacks/vsavjx/tools/gen-thunk-patch.py --port hacks/vsavjx/ports/huitzil.json --check   # exit 1 if the committed JSON is stale
                                                                                       # (build-port.py runs this for every port)

Sites are 4-byte longwords in the DECRYPTED vsav2 image (the mirror), each
{site, old, new, why}. Sources, in order:

1. every `jsr abs.l` / `jmp abs.l` (4EB9/4EF9) inside his blocks whose target
   is below 0x100000, resolved by the thunk maps (probes/static/
   huitzil-thunk-map.py; the handler block and the effect type-0x73 block):
     mapped            -> vsavj's routine
     voice-stub        -> a plain rts (config "voices": "mute", the default: the
                          donor's sample ids are other sounds on the target's
                          QSound) or the MIRROR copy ("voices": "mirror";
                          0x330E/0x3306, the sound-request pair, are identical
                          in both games)
     in-block          -> the mirror copy (the target is inside a block of the
                          port: his handlers, spawn helpers, leaf helpers)
     copy-routine      -> the mirror copy; its own inner call is a site too
     VSAV2-ONLY-FIELD  -> vsavj 0x001C8E, `moveq #0,d0 ; rts` (the 'not
                          allowed' answer for a +0x1C2 mechanic vsavj lacks)
     KNOWS-HUITZIL     -> 0x02D374, vsavj's analogue without his branch
     recogniser-NEW    -> the mirror stub, whose bra.w is redirected (3.)
   Anything else unresolved is an error: an unrewritten site calls whatever
   vsavj has at a vsav2 address, which [MEASURED 2026-09-20] was palette
   bytes at 0x004F14 and mid-instruction at 0x004DDC.
2. `movea.l #abs` / `lea abs.l` operands in 0x100000..0x3FFFFF inside the
   effect block -> +0xA00000 (his effect animation row 0x24EDD4; the
   walker hacks/vsavjx/tools/anim-relocs.py covers the data behind it).
3. per-object fields whose VALUE RANGE differs between the games, written as immediates in his
   blocks:
     `move.w #bank,(0x18,aN)` -> bank | 0x1000: vsav2's graphics pages sit behind the 19th tile bit
       in vsavjx (his page 0x6000 -> 0x7000, the shared page 0 -> 0x1000)
     `move.b #layer,(0x9,aN)`: vsav2 has eight draw layers (0x00..0x0E), vsavj seven; 0x0E -> 0x0C
       [MEASURED 2026-09-20: layer 0x0E indexed vsavj's table into 0x017685, a line-A in the intro]
4. the two NEW recogniser stubs 0x029184/0x02918C: their `bra.w` is pointed
   at the unused neighbour stub 0x029194, which is overwritten with
   `jmp 0x029F4A.l` -- vsavj's copy of the common routine 0x0292A4 (unique
   48-byte match). Their pattern tables stay PC-relative in the mirror.
"""
import json, struct, sys
from pathlib import Path
from port_config import ROOT, PORTS, DATA, TOOLS
PORT = json.load(open(sys.argv[sys.argv.index("--port") + 1])) if "--port" in sys.argv else json.load(open(PORTS / "huitzil.json"))
cc = (ROOT / ".cache" / PORT["donor"] / "program-code.bin").read_bytes()
u16 = lambda a: struct.unpack_from('>H', cc, a)[0]
u32 = lambda a: struct.unpack_from('>I', cc, a)[0]
M = int(PORT["mirror"], 16)
BLOCKS = [(int(lo, 16), int(hi, 16), name) for lo, hi, name in PORT["blocks"]]
maps = {}
import glob
for f in sorted(glob.glob(str(DATA / ("thunk-map-%s*.json" % PORT["name"])))):
    for e in json.load(open(f))['entries']:
        maps[int(e['vsav2'], 16)] = e
SPECIAL = {'VSAV2-ONLY-FIELD': 0x001C8E, 'KNOWS-HUITZIL': 0x02D374}
out, errors, census, low = [], [], {}, []
H = lambda x: int(x, 16)
BOX = json.load(open(PORTS / ("_engine-%s.json" % PORT["target"])))['tables']['box_rows']
# movea.l #abs,aN / lea abs.l,aN, every address register (a7 excluded); move.l #imm,(d16,aN) for a0..a6
ADDR_LOADS = {0x207C | (r << 9) for r in range(7)} | {0x41F9 | (r << 9) for r in range(7)}
IMM_STORES = {0x217C | (r << 9) for r in range(7)}
LOW_DATA, LOW_STORE = [0x8000], 0x080000
# PALETTE STATE: player+0x14E selects a palette effect; the stock dispatcher's word table (engine `palette_state`) is
# shorter in vsavj (89 states) than in vsav2 (101). A port block writing one of vsav2's extra states made vsavj jump
# into code on the next frame (Donovan 0xB2: ILLEGAL at 0x0319E2; 0xC6: ILLEGAL at 0x02A83A) [MEASURED 2026-10-05].
# Such an immediate is clamped to `clamp_to`, as the draw layer is: additive, at the cost of the donor-only flash.
ENG_PS = json.load(open(PORTS / ("_engine-%s.json" % PORT["target"]))).get('palette_state')
PS = ENG_PS is not None
if PS:
    PS_FIELD, PS_N, PS_CLAMP = H(ENG_PS['field']), ENG_PS['vsavj_n'], H(ENG_PS['clamp_to'])
    _jc = (ROOT / ".cache" / ("vsav" if PORT["target"] == "vsavj" else PORT["target"]) / "program-code.bin").read_bytes()
    for _img, _t, _n in ((_jc, H(ENG_PS['vsavj_table']), PS_N), (cc, H(ENG_PS['vsav2_table']), ENG_PS['vsav2_n'])):
        _e = [struct.unpack_from('>H', _img, _t + 2 * k)[0] for k in range(_n)]
        assert min(_e) == 2 * _n, ('palette_state table length is not what the engine map says', hex(_t), hex(min(_e)), _n)
IMM_BYTE_STORES = {0x117C | (r << 9) for r in range(7)}
_STARTS = []
def insn_starts():
    """Every instruction start in the port's blocks (objdump linear sweep), computed once on first use."""
    if not _STARTS:
        import subprocess, re as _re
        st = set()
        for lo, hi, name in BLOCKS:
            dis = subprocess.run(['m68k-linux-gnu-objdump', '-D', '-b', 'binary', '-m', 'm68k:68000', '-EB',
                                  '--start-address=%d' % lo, '--stop-address=%d' % hi,
                                  str(ROOT / ".cache" / PORT["donor"] / "program-code.bin")], capture_output=True, text=True, check=True).stdout
            st |= {int(m.group(1), 16) for m in _re.finditer(r'^\s*([0-9a-f]+):\t', dis, _re.M)}
        _STARTS.append(st)
    return _STARTS[0]
def add(site, old, new, why):
    out.append({'site': '%06X' % site, 'old': '%06X' % old, 'new': '%06X' % new, 'why': why})
for lo, hi, name in BLOCKS:
    for a in range(lo, hi - 6, 2):
        op = u16(a)
        if op in (0x4EB9, 0x4EF9):
            t = u32(a + 2)
            if t >= 0x100000: continue
            e = maps.get(t)
            if e is None: errors.append('%06X: call to %06X not in any map' % (a, t)); continue
            m = e['method']
            if e['vsavj']: add(a + 2, t, int(e['vsavj'], 16), m); census[m.split('-')[0]] = census.get(m.split('-')[0], 0) + 1
            elif m == 'voice-stub':
                if PORT.get('voices', 'mute') == 'mirror': add(a + 2, t, t + M, 'voice stub: mirror copy (0x330E/0x3306 identical in both games; the sample id is the donor\'s)')
                else: add(a + 2, t, int(PORT.get('rts', '0x027F9E'), 16), 'voice stub: MUTED (rts) -- the donor\'s sample ids mean other sounds on the target\'s QSound')
                census['voice'] = census.get('voice', 0) + 1
            elif m == 'in-block': add(a + 2, t, t + M, 'inside a block of the port: runs from the mirror'); census['in-block'] = census.get('in-block', 0) + 1
            elif m == 'copy-routine': add(a + 2, t, t + M, 'copy routine in the mirror; its inner call is a site'); census['copy'] = census.get('copy', 0) + 1
            elif m == 'mirror-leaf': add(a + 2, t, t + M, 'leaf routine, run from the mirror'); census['mirror-leaf'] = census.get('mirror-leaf', 0) + 1
            elif m == 'recogniser-NEW': add(a + 2, t, t + M, 'NEW recogniser: mirror stub, bra.w redirected to jmp 029F4A'); census['recogniser-NEW'] = census.get('recogniser-NEW', 0) + 1
            elif m in SPECIAL: add(a + 2, t, SPECIAL[m], m + ': ' + e['note'][:60]); census[m] = census.get(m, 0) + 1
            else: errors.append('%06X: call to %06X unresolved (%s)' % (a, t, m))
        elif op in (0x3D7C, 0x397C, 0x3B7C, 0x317C, 0x337C) and u16(a + 4) == 0x0018:      # move.w #imm,(0x18,aN)
            v = u16(a + 2)
            if not v & 0x1000: add(a + 2, (v << 16) | 0x0018, ((v | 0x1000) << 16) | 0x0018, 'bank immediate -> mirror GFX (19th bit)'); census['bank-imm'] = census.get('bank-imm', 0) + 1
        elif op in (0x1D7C, 0x197C, 0x1B7C, 0x117C, 0x137C) and u16(a + 4) == 0x0009 and u16(a + 2) == 0x000E:   # move.b #0x0E,(9,aN)
            add(a + 2, 0x000E0009, 0x000C0009, 'draw layer 0x0E -> 0x0C (vsavj has seven layers)'); census['draw-layer'] = census.get('draw-layer', 0) + 1
        elif op in IMM_BYTE_STORES and PS and u16(a + 4) == PS_FIELD and u16(a + 2) >= 2 * PS_N and a in insn_starts():
            v = u16(a + 2)    # move.b #state,(0x14E,aN): a palette-effect state past vsavj's dispatch table (see PALETTE STATE)
            add(a + 2, (v << 16) | PS_FIELD, (PS_CLAMP << 16) | PS_FIELD, 'palette state 0x%02X -> 0x%02X (vsavj\'s +0x14E table has %d states; the donor-only effect palette is not shown)' % (v, PS_CLAMP, PS_N))
            census['palette-state'] = census.get('palette-state', 0) + 1
        elif op in ADDR_LOADS:
            t = u32(a + 2)
            if 0x100000 <= t < 0x400000: add(a + 2, t, t + M, 'data immediate -> mirror'); census['data-imm'] = census.get('data-imm', 0) + 1
            elif 0xD7018 <= t < 0xD7018 + 20*0x80: add(a + 2, t, 0xBCE7A + (t - 0xD7018), 'vsav2 family table -> vsavj family table (same index)'); census['family-table'] = census.get('family-table', 0) + 1
            elif 0xD9238 <= t < 0xD9238 + 7*0x80: add(a + 2, t, 0xBF09A + (t - 0xD9238), 'vsav2 family table 2 -> vsavj'); census['family-table'] = census.get('family-table', 0) + 1
            elif LOW_DATA[0] <= t < 0x100000: low.append((a, t, 'address load'))
        elif op in IMM_STORES and LOW_STORE <= u32(a + 2) < 0x100000 and u32(a + 2) & 0xFFF:
            low.append((a, u32(a + 2), 'pointer store'))
# 2b. ADDRESS IMMEDIATES BELOW THE ENCRYPTION BOUND. vsav2 keeps data tables below 0x100000 too (the per-character
#     box tables at 0x0D7B18.., velocity and mask tables at 0x0D1xxx/0x0D6xxx, a byte table at 0x01901A). Read through
#     an absolute address, the donor code would get the TARGET's bytes there (0xFF padding or vsavj's own code), so
#     until 2026-10-05 these were silently left alone: Pyron's projectile box setup 0x067AAE/0x067ABA read vsavj's
#     0x0D7C18 and stored +0x8C = 0x000066FF, and a hit later used it as an attack record (fault 0x018542).
#     Each one is now resolved:
#       - inside a per-character table the port re-rows in the target (engine `tables.box_rows`): -> the target's twin
#         table, same index (the port's row at its slot holds the donor row + mirror), like the family tables above
#       - a routine the thunk maps know: an ERROR (a code pointer needs a thunk, not the mirror)
#       - otherwise DATA: -> +mirror, which the mirror serves from the donor's DATA view, as vsav2 itself reads it
#     Only sites that decode as an instruction start are taken (the scan above walks every even address), and a
#     `move.l #imm,(d16,aN)` counts as a pointer only in LOW_STORE..0x100000 and off a 0x1000 boundary: the same
#     instruction stores 16.16 velocities, and every velocity in the three ports' blocks is a multiple of 0x1000 in
#     that range (Donovan 0x05A4E6 #0x92000; 0x55555 and 0x18000 are below it), while the two pointers are not
#     (Donovan 0x0663BC #0x0D15BE, 0x0663F8 #0x0D153E) [OBSERVED 2026-10-05, the census this prints].
if low:
    starts = insn_starts()
    for a, t, kind in low:
        if a not in starts: print('  note: %06X looks like a low %s of %06X but is not an instruction start; left alone' % (a, kind, t)); continue
        twin = next((H(r['vsavj']) + (t - H(r[PORT['donor']])) for r in BOX.values() if 0 <= t - H(r[PORT['donor']]) < 0x80), None)
        if twin is not None: add(a + 2, t, twin, 'vsav2 per-character table -> target twin table (same index; the port re-rows it)'); census['box-table'] = census.get('box-table', 0) + 1
        elif t in maps: errors.append('%06X: %s of %06X, a ROUTINE (%s): a code pointer needs a thunk, not the mirror' % (a, kind, t, maps[t]['method']))
        else: add(a + 2, t, t + M, 'data %s below the encryption bound -> mirror (the donor\'s data view)' % kind); census['data-imm-low'] = census.get('data-imm-low', 0) + 1
# 2c. PC-relative EXITS of an engine arm: bra/bsr/bcc.w leaving the block land in the mirror's dead copy of the
#     shared engine; each distinct target gets a 6-byte `jmp twin.l` stub at the top of the engine scratch (8-byte
#     slots, downwards; hooks grow upwards from its start) and the displacement is re-pointed at the stub
ENG = json.load(open(PORTS / ("_engine-%s.json" % PORT["target"])))
if 'scratch' in ENG:
    import importlib; sys.path.insert(0, str(TOOLS)); R = importlib.import_module("thunk-map").Resolver(PORT)
    stubs = {}; top = int(ENG['scratch']['end'], 16)
    for lo, hi, name in BLOCKS:
        if not name.startswith('engine arm'): continue
        exits = {}
        for a in range(lo, hi - 2, 2):
            op = u16(a)
            if (op & 0xF000) == 0x6000 and (op & 0xFF) == 0:
                t = a + 2 + struct.unpack_from('>h', cc, a + 2)[0]
                if not (lo <= t < hi): exits.setdefault(t, []).append(a)
            elif (op & 0xF000) == 0x6000:
                t = a + 2 + struct.unpack_from('>b', cc, a + 1)[0]
                if not (lo <= t < hi): errors.append('%06X: .b branch leaves the engine arm (%06X): cannot be re-pointed' % (a, t))
        res = R.resolve(sorted(exits), [(x, y) for x, y, _ in BLOCKS])
        for t, sites in sorted(exits.items()):
            tw, m, note = res[t]
            if tw is None: errors.append('%06X: engine-arm exit to %06X unresolved (%s)' % (sites[0], t, m)); continue
            if t not in stubs:
                top -= 8; stubs[t] = top
                add(top, u32(top), (0x4EF9 << 16) | (tw >> 16), 'exit stub for %06X: jmp %06X (%s)' % (t, tw, m))
                add(top + 4, u32(top + 4), ((tw & 0xFFFF) << 16) | u16(top + 6), 'exit stub for %06X, low word' % t)
            for a in sites:
                d = stubs[t] - (a + 2); assert -0x8000 <= d < 0x8000
                add(a, u32(a), (u16(a) << 16) | (d & 0xFFFF), 'exit re-pointed: %06X -> stub -> %06X' % (t, tw))
            census['exit'] = census.get('exit', 0) + len(sites)
    if stubs: print('engine-arm exit stubs: %d, scratch top now %06X' % (len(stubs), top))
# 3. the two new recogniser stubs
RN = PORT.get("recogniser_new")
if RN:
    spare, common = int(RN["spare_stub"], 16), int(RN["vsavj_common"], 16)
    for stub in (int(x, 16) for x in RN["stubs"]):
        assert u16(stub + 4) == 0x6000, '%06X is not a bra.w stub' % stub
        old = u32(stub + 4); disp = spare - (stub + 6)
        add(stub + 4, old, (0x6000 << 16) | (disp & 0xFFFF), 'bra.w -> spare stub %06X (jmp %06X)' % (spare, common))
    assert u16(spare) == 0x47FA and spare not in {int(e['vsav2'], 16) for e in maps.values()}, 'spare stub is in use'
    jmp = bytes.fromhex('4EF9') + common.to_bytes(4, 'big') + bytes.fromhex('4E71')
    add(spare, u32(spare), int.from_bytes(jmp[0:4], 'big'), 'spare stub overwritten: jmp common.l')
    add(spare + 4, u32(spare + 4), int.from_bytes(jmp[4:8], 'big'), '...low half of the jmp + nop')
if errors:
    print("\n".join(errors)); sys.exit(1)
dest = DATA / ("%s-thunk-patch.json" % PORT["name"])
if "--check" in sys.argv:
    # [MEASURED 2026-10-05] the committed donovan-thunk-patch.json lacked the four recogniser-NEW stub sites
    # (0x029188..0x02919B) the generator emits for his config; a composed build got them from Huitzil's and Pyron's
    # lists, a Donovan-only build did not. A stale list applies cleanly, so compare, never write; exit 1 on a difference.
    have = json.load(open(dest)) if dest.exists() else None
    if have == out: print("fresh: %s (%d sites)" % (dest.relative_to(ROOT), len(out))); sys.exit(0)
    hk = {(e['site'], e['new']) for e in have or []}; fk = {(e['site'], e['new']) for e in out}
    print("STALE: %s -- committed %s, regenerated %d (+%d missing, -%d extra); rerun without --check"
          % (dest.relative_to(ROOT), "absent" if have is None else len(have), len(out), len(fk - hk), len(hk - fk)))
    sys.exit(1)
json.dump(out, open(dest, 'w'), indent=0)
print("sites %d: %s" % (len(out), census))

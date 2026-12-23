#!/usr/bin/env python3
"""The thunk map: every engine routine a ported character's code block calls in
the DONOR game, resolved to its equivalent in the TARGET game in four ways,
with the class of each. Port-driven: `--port hacks/vsavjx/ports/<name>.json`
carries the hand resolutions (`hand`); `--block LO-HI` picks the block
(default: the first block of the port).

    python3 hacks/vsavjx/tools/thunk-map.py --port hacks/vsavjx/ports/huitzil.json                       # table to stdout
    python3 hacks/vsavjx/tools/thunk-map.py --port hacks/vsavjx/ports/huitzil.json --block 0897CC-08A26E --json > hacks/vsavjx/data/thunk-map-huitzil-0897CC-08A26E.json

Passes: (1) 32-byte opcode-prefix signature with ROM-address operands
wildcarded, unique hit anywhere; (2) shorter signatures within the delta
bounds of the nearest mapped neighbours (the engine's delta drifts
monotonically, +0xE7C .. +0xCB6 across 0x025xxx-0x029xxx); (3) recogniser
stubs (`lea (d16,pc),a3 ; bra.w common`) aligned by the PATTERN TABLE bytes
they load, not by position -- vsav2's run is 47 stubs to vsavj's 42;
(4) voice stubs (`jsr $330E ; move.l #id,d1 ; ... ; jmp $3306`) classified
by shape: their sample ids are vsav2's and have no vsavj equivalent.
Stdlib; reads gouki's cached images.
"""
import struct, bisect, json, sys
from pathlib import Path
from port_config import ROOT, PORTS, DATA
def img(g, v): return (ROOT / ".cache" / g / f"program-{v}.bin").read_bytes()
u32 = lambda b, a: struct.unpack_from('>I', b, a)[0]
u16 = lambda b, a: struct.unpack_from('>H', b, a)[0]
s16 = lambda b, a: struct.unpack_from('>h', b, a)[0]

def sig(im, a, n):
    """n bytes with everything that legitimately differs between the two builds masked: ROM addresses
    (00 0x xx xx), branch displacements (.b: the low byte; .w: the following word) and PC-relative d16
    operands (jsr/jmp (d16,pc), lea/movea (d16,pc), move (d16,pc)) -- all of which drift with the layout"""
    b, m = bytearray(im[a:a+n]), bytearray(b'\xff'*n); i = 0
    while i <= n-2:
        if i <= n-4 and b[i] == 0 and b[i+1] <= 0x3F and (b[i+1] or b[i+2]):
            for k in range(4): m[i+k] = 0
            i += 4; continue
        op = (b[i] << 8) | b[i+1]
        if (op & 0xF000) == 0x6000:
            if (op & 0xFF) == 0:                       # bcc.w / bra.w / bsr.w: displacement word follows
                if i+3 < n: m[i+2] = m[i+3] = 0
                i += 4; continue
            m[i+1] = 0; i += 2; continue                # .b displacement
        if op in (0x4EBA, 0x4EFA) or (op & 0xF1FF) == 0x41FA or (op & 0xF03F) == 0x003A and (op & 0xC000) != 0xC000:
            if i+3 < n: m[i+2] = m[i+3] = 0             # (d16,pc) operand
            i += 4; continue
        i += 2
    return bytes(b), bytes(m)
def find(im, p, m, lo, hi, cap=8):
    hits = []
    for i in range(max(0, lo), min(hi, 0x100000-len(p)), 2):
        if all(not m[k] or im[i+k] == p[k] for k in range(len(p))):
            hits.append(i)
            if len(hits) >= cap: break
    return hits
def stubs(im, start):
    out = []; a = start
    while u16(im, a) == 0x47FA and u16(im, a+4) == 0x6000: out.append((a, a+2+s16(im, a+2), a+6+s16(im, a+6))); a += 8
    return out
def run_start(im, a):
    while u16(im, a-8) == 0x47FA and u16(im, a-4) == 0x6000: a -= 8
    return a

class Resolver:
    """the four passes + the port's hand map, over the port's donor/target images; blocks are the port's
    code blocks (every target inside one runs from the mirror and is not looked up at all)"""
    def __init__(self, port):
        self.PORT = port; self.TGT = {"vsavj": "vsav"}.get(port["target"], port["target"]); self.DON = port["donor"]
        self.vc, self.cc, self.vd, self.cd = img(self.TGT, "code"), img(self.DON, "code"), img(self.TGT, "data"), img(self.DON, "data")
        _hand = {**port.get("hand_methods", {}), **port.get("hand_manual", {}), **port.get("hand", {})}   # rec #3: generic methods + per-char residue (legacy `hand` still honoured)
        self.HAND = {int(k, 16): ((int(v["vsavj"], 16) if v["vsavj"] else None), v["method"], v["note"]) for k, v in _hand.items()}
        self.anchors = {}
        import glob
        for f in glob.glob(str(DATA / ("thunk-map-%s*.json" % port["name"]))):
            for e in json.load(open(f))["entries"]:
                if e["vsavj"] and e["method"].startswith(("signature", "delta", "allocator", "entry", "manual")): self.anchors[int(e["vsav2"], 16)] = int(e["vsavj"], 16)
        RN = port.get("recogniser_new", {})
        self.r1 = stubs(self.vc, run_start(self.vc, 0x029DC2)); self.r2 = stubs(self.cc, run_start(self.cc, int(RN.get("stubs", ["0x029104"])[0], 16)))
    def targets(self, lo, hi):
        cc = self.cc
        return sorted({u32(cc, a+2) for a in range(lo, hi-6, 2) if u16(cc, a) in (0x4EB9, 0x4EF9) and u32(cc, a+2) < 0x100000})
    def resolve(self, targets, blocks=()):
        vc, cc, vd, cd = self.vc, self.cc, self.vd, self.cd
        result = {}   # donor -> (target|None, method, note)
        for t in targets:
            if any(lo <= t < hi for lo, hi in blocks): result[t] = (None, "in-block", "inside a block of the port: runs from the mirror")
        # recogniser stubs FIRST: a stub's shape (lea (d16,pc),a3 ; bra.w common) is 47 copies, and only its
        # pattern-table bytes tell them apart -- a byte signature would align them by displacement
        r1, r2 = self.r1, self.r2
        for t in targets:
            if t in result: continue
            st = [s for s in r2 if s[0] == t]
            if not st: continue
            T = cd[st[0][1]:st[0][1]+24]; got = None
            for n in (24, 16, 12, 10, 8):
                hits = [b for b, u, _ in r1 if vd[u:u+n] == T[:n]]
                if len(hits) == 1: got = (hits[0], n); break
                if len(hits) > 1:   # the 0f00/f000 twin: pick the one whose table continues the same way
                    hits2 = [b for b in hits if vd[dict((x[0], x[1]) for x in r1)[b]:][:n+2] == T[:n+2]]
                    if len(hits2) == 1: got = (hits2[0], n+2); break
            if got: result[t] = (got[0], "recogniser-table-%d" % got[1], "pattern %s" % T[:8].hex(' ', 2))
            else: result[t] = (None, "recogniser-NEW", "pattern %s not in the target's run (47 vs 42 stubs); add stub + table, bra.w -> %06X" % (T[:8].hex(' ', 2), r1[0][2]))
        for t in targets:
            if t in result: continue
            h = find(vc, *sig(cc, t, 32), 0, 0x100000)
            if len(h) == 1: result[t] = (h[0], "signature-32", "")
        anchors = dict(self.anchors); anchors.update({a: r[0] for a, r in result.items() if r[0] is not None})
        def bounds(t):
            # the engine's delta drifts monotonically; the nearest resolved neighbours bound it. Anchors come
            # from this call's own results AND every thunk map already generated for the port, so an
            # isolated target (an engine arm's exit) still gets a window
            ak = sorted(anchors); i = bisect.bisect_left(ak, t)
            ds = [anchors[a]-a for a in ak[max(0, i-2):i+2]]
            return (min(ds)-0x400, max(ds)+0x400) if ds else (-0x2000, 0x2000)
        for t in targets:
            if t in result: continue
            for w, (dlo, dhi) in enumerate((bounds(t), (-0x4000, 0x4000), (-0x10000, 0x10000))):   # widen when the neighbours' window misses
                for n in (32, 24, 16, 12, 8):
                    p, m = sig(cc, t, n)
                    if sum(m)//255 < 4: continue
                    h = find(vc, p, m, t+dlo, t+dhi)
                    if len(h) == 1: result[t] = (h[0], "signature-%d-bounded" % n, "" if not w else "window +-0x%X" % dhi); break
                    if len(h) > 1:
                        # several copies in the window. First: the copy agreeing on the most bytes the mask
                        # hid (an immediate like `move.b #6,(7,a6)` masks as if it were an address); then,
                        # if still tied, the delta nearest the neighbours' when the runner-up is clearly further
                        ex = sorted(h, key=lambda x: -sum(1 for k in range(n) if vc[x+k] == cc[t+k]))
                        e0, e1 = (sum(1 for k in range(n) if vc[x+k] == cc[t+k]) for x in ex[:2])
                        if e0 - e1 >= 2 or (e0 == n and e1 < n):
                            result[t] = (ex[0], "signature-%d-exact" % n, "%d copies in the window; %d/%d bytes agree vs %d" % (len(h), e0, n, e1)); break
                        mid = (dlo + dhi) // 2; hs = sorted(h, key=lambda x: abs((x - t) - mid))
                        if w == 0 and n >= 16 and abs((hs[1] - t) - mid) - abs((hs[0] - t) - mid) >= 0x40:
                            result[t] = (hs[0], "signature-%d-nearest-delta" % n, "%d copies in the window, +%X nearest the neighbours' +%X" % (len(h), hs[0] - t, mid))
                        break
                if t in result: break
        # voice stubs
        for t in targets:
            if t in result: continue
            if u16(cc, t) == 0x4EB9 and u32(cc, t+2) == 0x330E and u16(cc, t+6) == 0x223C:
                result[t] = (None, "voice-stub", "sample id 0x%X: donor QSound; no target equivalent -- silence or borrow" % u32(cc, t+8))
        # hand-resolved, each with the evidence that settled it (the port config's `hand`); regeneration keeps them
        for t, r in self.HAND.items():
            if t not in targets: continue
            if t in result and result[t][0] is not None and result[t][0] != r[0]:
                r = (r[0], r[1], r[2] + ' [the automatic pass said %06X by %s; the hand entry wins]' % (result[t][0], result[t][1]))
            result[t] = r
        for t in targets:
            if t not in result: result[t] = (None, "unresolved", "")
        return result

if __name__ == "__main__":
    PORT = json.load(open(sys.argv[sys.argv.index("--port") + 1])) if "--port" in sys.argv else json.load(open(PORTS / "huitzil.json"))
    R = Resolver(PORT)
    LO, HI = int(PORT["blocks"][0][0], 16), int(PORT["blocks"][0][1], 16)
    if "--block" in sys.argv:
        lo, hi = sys.argv[sys.argv.index("--block") + 1].split("-"); LO, HI = int(lo, 16), int(hi, 16)
    BLOCKS = [(int(lo, 16), int(hi, 16)) for lo, hi, _ in PORT["blocks"]]
    result = R.resolve(R.targets(LO, HI), BLOCKS)
    if "--json" in sys.argv:
        print(json.dumps({"game": R.DON, "character": PORT["name"], "char_id": "0x%02X" % PORT["donor_char_id"], "block": "0x%06X-0x%06X" % (LO, HI), "date": "2026-09-20",
                          "method": "hacks/vsavjx/tools/thunk-map.py", "entries": [
            {"vsav2": "%06X" % t, "vsavj": ("%06X" % r[0]) if r[0] is not None else None, "method": r[1], "note": r[2]} for t, r in sorted(result.items())]}, indent=1))
    else:
        from collections import Counter
        c = Counter(r[1].split('-')[0] for r in result.values())
        print("targets %d: %s" % (len(result), dict(c)))
        for t, (b, m, n) in sorted(result.items()):
            print("  %06X -> %s  %-24s %s" % (t, ("%06X" % b) if b is not None else "  --  ", m, n))

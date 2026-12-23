#!/usr/bin/env python3
"""Static per-layer oracle of the merged vsavjx + AE 1.5 build: each layer's byte diff against the layer below,
in BOTH views of the vsavj program image, must be exactly what that layer declares.

    python3 hacks/vsavjx/tools/layer-check.py --room R.zip --ports A.zip --core B.zip --merged C.zip
    python3 hacks/vsavjx/tools/layer-check.py ... --sabotage      # flips one byte of C's image: must FAIL

  (a) ports  vs room-only: every changed byte (opcode view below 0x100000, data view everywhere) lies inside a write
             of the ports build's ledger (hacks/vsavjx/ports/donovan-huitzil-pyron.writes.json); and the bytes AE's
             Oboro code needs (changes.json oboro_relies_on) are stock.
  (b) core   vs (a): the changed bytes are EXACTLY AE 1.5's enumerated core changes (ae15_layer.expected_bytes, derived
             from games/vsavae15/changes.json before composing), plus the one declared port-hook move
             (0x020B9C -> 0x011108, engine ae15_hook_relocations); opcode-view changes also change the raw (data) bytes
             of the same words, and that is the only other difference allowed.
  (c) merged vs (b): exactly TOREMO's 20 sites.
Decrypts with mbdcps2 (-d opcode view, -c data view), set vsavj. Needs the zips; not in check_all.
"""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path
from port_config import ROOT, PORTS
import ae15_layer

BOUND = 0x100000
H = lambda x: int(x, 16)


def views(zp, tmp, tag):
    d = Path(tmp) / tag; d.mkdir()
    for flag, name in (("-d", "code.bin"), ("-c", "data.bin")):
        subprocess.run(["mbdcps2", flag, "-z", str(Path(zp).resolve()), "-n", "vsavj", "-o", name], cwd=d, check=True, capture_output=True)
    return bytearray((d / "code.bin").read_bytes()), bytearray((d / "data.bin").read_bytes())


def diff(a, b):
    """{(addr, view)} that differ: opcode view below the bound, data view everywhere."""
    (ac, ad), (bc, bd) = a, b
    out = {(i, "opcode") for i in range(BOUND) if ac[i] != bc[i]}
    out |= {(i, "data") for i in range(len(ad)) if ad[i] != bd[i]}
    return out


def words(addrs):
    return {(a & ~1) for a, _ in addrs} | {(a | 1) for a, _ in addrs}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("room", "ports", "core", "merged"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        R, A, B, C = (views(getattr(a, k), tmp, k) for k in ("room", "ports", "core", "merged"))
        if a.sabotage:
            C[1][0x2366] ^= 0x01        # a data byte inside no TOREMO site
        # (a)
        led = json.loads((PORTS / "donovan-huitzil-pyron.writes.json").read_text())["writes"]
        cover = set()
        for w in led:
            at, n = H(w["at"]), w["n"]
            for k in range(n):
                cover.add(at + k)
        cover |= {x ^ 1 for x in cover}          # an opcode word write changes both raw bytes of the word
        dA = diff(R, A)
        stray = sorted(a_ for a_, v in dA if a_ not in cover)
        print("(a) ports vs room: %d changed byte-views, %d outside the ledger" % (len(dA), len(stray)))
        if stray: bad.append("(a) %d bytes outside the ports ledger, first %06X" % (len(stray), stray[0]))
        ob = json.loads((ROOT / "games" / "vsavae15" / "changes.json").read_text())["oboro_relies_on"]["sites"]
        for s in ob:
            at, v, exp = H(s["address"]), ("opcode" if s["view"] == "opcode" else "data"), bytes.fromhex(s["expect"])
            img = A[0] if v == "opcode" else A[1]
            if bytes(img[at:at + len(exp)]) != exp:
                bad.append("(a) Oboro needs %s at %06X (%s view), the ports build has %s" % (exp.hex(), at, v, bytes(img[at:at + len(exp)]).hex()))
        print("(a) Oboro's %d stock sites: %s" % (len(ob), "all stock" if not any("Oboro" in b for b in bad) else "CHANGED"))
        # (b), (c)
        rel = {H(k): H(v) for k, v in json.loads((PORTS / "_engine-vsavj.json").read_text()).get("ae15_hook_relocations", {}).items() if not k.startswith("_")}
        for tag, lower, upper, layer in (("(b) core vs ports", A, B, "ae15"), ("(c) merged vs core", B, C, "toremo")):
            exp = ae15_layer.expected_bytes(layer)
            want_op = {(at, v) for (at, v), byte in exp.items() if v == "opcode" and lower[0][at] != byte}
            want_dt = {(at, v) for (at, v), byte in exp.items() if v == "data" and lower[1][at] != byte}
            moved = set()
            if layer == "ae15":
                for src, dst in rel.items():
                    for k in range(6):
                        moved.add((dst + k, "opcode")); want_op.discard((dst + k, "opcode"))
            got = diff(lower, upper)
            got_op = {x for x in got if x[1] == "opcode"}
            got_dt = {x for x in got if x[1] == "data"}
            op_words = words(want_op | moved)
            # data view: AE's data bytes, plus raw bytes of opcode words that changed, plus opcode view of data bytes
            ok_dt = want_dt | {(i, "data") for i in op_words}
            ok_op = want_op | moved | {(i, "opcode") for i in words(want_dt) if i < BOUND}
            missing = sorted(want_op - got_op) + sorted(want_dt - got_dt)
            extra = sorted(got_op - ok_op) + sorted(got_dt - ok_dt)
            wrong = [(at, v) for (at, v), byte in exp.items() if (at, v) not in moved
                     and (upper[0] if v == "opcode" else upper[1])[at] != byte]
            print("%s: expected %d opcode + %d data byte(s) from changes.json%s; diff has %d opcode + %d data; "
                  "missing %d, unexpected %d, wrong value %d" % (tag, len(want_op), len(want_dt),
                  " (+%d moved hook bytes)" % len(moved) if moved else "", len(got_op), len(got_dt), len(missing), len(extra), len(wrong)))
            for x in (missing[:3] + extra[:3] + wrong[:3]):
                print("    %06X %s" % x)
            if missing or extra or wrong:
                bad.append("%s: missing %d, unexpected %d, wrong %d" % (tag, len(missing), len(extra), len(wrong)))
            if moved:
                print("    moved hook at %s: %s" % (", ".join("%06X" % d for d in rel.values()),
                      " ".join(bytes(upper[0][d:d + 6]).hex() for d in rel.values())))
    if bad:
        for b in bad: print("FAIL " + b)
        return 1
    print("LAYERS OK: each layer's diff is exactly what it declares")
    return 0


if __name__ == "__main__":
    sys.exit(main())

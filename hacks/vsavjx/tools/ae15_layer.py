"""The Aesthetic Edition 1.5 layers of the merged vsavjx build, as patch lists on vsavj.

Source: games/vsavae15/changes.json (tools/vsavae15_rebase.py --check recomputes it from the ROMs) and the AE 1.5
image (.cache/vsavae15/program-{code,data}.bin, built by gouki's image cache). Two layers:

  ae15     AE 1.5's core changes, with the user's decisions of 2026-10-05 applied:
             * crash dumps: gouki's patch (0x000166: 04A2 -> 0002), NOT AE's two nops at 0x000164;
             * Victor and Bishamon censorship undos: not applicable to a Japan base, skipped (code + free-space segments);
             * service defaults retargeted to the Japan row (0x002366 = 0x12 Free Play, 0x002379 = 0x03 Turbo 3);
             * title colour retargeted to the Japan entry 0x004F12;
             * version text: option A (0x01C72A 00E0 -> 0210 points JAPAN at the Euro entry; AE's text at 0x01C93E);
             * the Abaraya dog palettes (the +0xF4 shift): HELD OUT until a behavioural check (see SKIP_IDS);
             * the 80 palette restores already in vsavj: nothing to write (asserted equal); the 2 near-restores: kept
               vsavj's own colours;
             * the colour routine's `bsr` bug at 0x011128 is reproduced as shipped.
  toremo   AE's TOREMO training mode: exactly the 20 sites of changes.json `toremo.sites`, as written (naive lift).

`patches(layer)` returns [(addr, view, old_bytes, new_bytes, label)]. `old` is vsavj's stock bytes in that view; the
caller asserts them against its image (the ports layer may already have written some address: that is a clash).
Opcode-view bytes must be re-encrypted with vsavj's key; data-view bytes are written raw.
"""
import json
from pathlib import Path
from port_config import ROOT

CHANGES = ROOT / "games" / "vsavae15" / "changes.json"
H = lambda x: int(x, 16)
CRASH_DUMP = (0x000166, "opcode", bytes.fromhex("04A2"), bytes.fromhex("0002"),
              "decision: gouki's crash-dump re-enable (wiki 'VSAV Crash-Dump Screen Re-enabled'), not AE's nops at 0x164")
SKIP_IDS = {"crash-dumps-enabled": "superseded by gouki's 0x166 patch (user decision)",
            "vi-slapchop-uncensor": "not applicable to a Japan base (user decision)",
            "bi-slapchop-uncensor": "not applicable to a Japan base (user decision)",
            "euro-palette-near-restores": "keep vsavj's own colours (rebase finding)",
            "doggo-palettes": "HELD OUT: a low-confidence (+0xF4 shift) placement, and no behavioural evidence yet that the game "
                              "reads 0x3A04A0 / 0x3A1FC0 as these palettes (the brief: low-confidence rebases ship only with "
                              "behavioural evidence). The ROM evidence: 32 identical bytes each side at +0xF4."}
HELD_OUT = ("doggo-palettes",)


def _images():
    c = ROOT / ".cache"
    return {"vsavj": {"opcode": (c / "vsav" / "program-code.bin").read_bytes(), "data": (c / "vsav" / "program-data.bin").read_bytes()},
            "ae": {"opcode": (c / "vsavae15" / "program-code.bin").read_bytes(), "data": (c / "vsavae15" / "program-data.bin").read_bytes()}}


def _view(v):
    return "opcode" if v == "opcode" else "data"


def patches(layer):
    ch = json.loads(CHANGES.read_text())
    im = _images(); J, A = im["vsavj"], im["ae"]
    out = []

    def add(at, view, new, label):
        old = J[view][at:at + len(new)]
        if old != new:
            out.append((at, view, bytes(old), bytes(new), label))

    if layer == "toremo":
        for s in ch["toremo"]["sites"]:
            at, view = H(s["vsavj"]), _view(s["view"]); new = bytes.fromhex(s["ae"])
            if "stock" in s:
                assert J[view][at:at + len(new)] == bytes.fromhex(s["stock"]), ("toremo stock bytes moved", s)
            else:
                assert all(b == 0xFF for b in J["data"][at:at + len(new)]), ("toremo free space not free", s)
            out.append((at, view, bytes(J[view][at:at + len(new)]), new, "toremo: %s" % s["change"]))
        assert len(ch["toremo"]["sites"]) == 20
        return out
    assert layer == "ae15", layer
    at, view, old, new, label = CRASH_DUMP
    assert J[view][at:at + 2] == old
    out.append(CRASH_DUMP)
    for c in ch["changes"]:
        if c["group"] in ("toremo",) or c["id"] in SKIP_IDS:
            continue
        m = c["vsavj"]["mapping"]; view = _view(c["view"]); lab = "ae15: %s" % c["id"]
        if m == "same":
            for lo, hi in c["ranges"]:
                lo, hi = H(lo), H(hi)
                add(lo, view, A[view][lo:hi + 1], lab)
        elif m == "shift":
            sh = H(c["vsavj"]["shift"])
            for lo, hi in c["ranges"]:
                lo, hi = H(lo), H(hi)
                assert J[view][lo + sh:hi + 1 + sh] != A[view][lo:hi + 1]
                add(lo + sh, view, A[view][lo:hi + 1], lab + " (+0x%X)" % sh)
        elif m == "already-in-vsavj":
            sh = H(c["vsavj"]["shift"])
            for lo, hi in c["ranges"]:
                lo, hi = H(lo), H(hi)
                assert J[view][lo + sh:hi + 1 + sh] == A[view][lo:hi + 1], ("not already in vsavj", hex(lo))
        elif m == "retarget":
            if c["id"] == "version-screen-text":
                p = c["vsavj"]["patches"][0]                              # option A
                assert H(p["address"]) == 0x01C72A and p["to"] == "0210"
                add(0x01C72A, "data", bytes.fromhex("0210"), lab + " (option A: JAPAN -> the EURO entry)")
                for lo, hi in c["ranges"]:
                    lo, hi = H(lo), H(hi)
                    add(lo, "data", A["data"][lo:hi + 1], lab + " (AE's text at the EURO entry)")
            else:
                for p in c["vsavj"]["patches"]:
                    a, v = H(p["address"]), _view(p["view"]); nb = bytes.fromhex(p["to"])
                    assert J[v][a:a + len(nb)] == bytes.fromhex(p["expect"]), (c["id"], p)
                    add(a, v, nb, lab + " (retargeted to the Japan entry)")
        elif m == "free-space":
            for s in c["segments"]:
                if s["group"] != "core":
                    continue
                lo, hi = H(s["start"]), H(s["end"])
                assert all(b == 0xFF for b in J["data"][lo:hi + 1]), ("free space not free in vsavj", s)
                add(lo, _view(s["view"]), A[_view(s["view"])][lo:hi + 1], "ae15-free: %s" % s["feature"])
        elif m == "not-applicable":
            continue
        else:
            raise SystemExit("ae15_layer: unhandled mapping %r for %s" % (m, c["id"]))
    return out


def expected_bytes(layer):
    """{(addr, view): byte} the layer must leave in the image (view 'opcode' only below 0x100000)."""
    exp = {}
    for at, view, old, new, _ in patches(layer):
        for k, b in enumerate(new):
            exp[(at + k, view)] = b
    return exp

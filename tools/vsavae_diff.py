#!/usr/bin/env python3
"""Diff the "Vampire Savior Aesthetic Edition" hack against its base, and pin where each change lands in vsavj.

    python3 tools/vsavae_diff.py                 # report: zip members, diff ranges, vsavj mapping, doc agreement
    python3 tools/vsavae_diff.py --check         # exit 1 unless games/vsavae/changes.json still matches the ROMs
    python3 tools/vsavae_diff.py --check --sabotage   # flip one byte of the hack image first: MUST exit 1

WHAT IS COMPARED. games/vsavae (~/ROMs/vsavae.zip, the hack) against games/vsaveuro (~/ROMs/vsav.zip, the Euro
970519 set the hack was made from) -- NOT against games/vsav (vsavj), which is a different revision. Both packs
are assembled by cps2/image.py (mbdcps2), both views. A byte that differs in EITHER view counts; differing bytes
are grouped into ranges with gaps <= group_gap. Every range must belong to exactly one change in
games/vsavae/changes.json, and every change's ranges must be measured ranges -- in both directions.

WHAT --check PROVES, each made to fail once (2026-10-05, by hand-editing the JSON and with --sabotage):
  1. zip members: only the files changes.json names as changed differ by sha1 (so no GFX ROM differs);
  2. the measured diff ranges equal the JSON's ranges exactly (a new change, or a lost one, fails);
  3. vsavj mapping: for `same`, vsavj's bytes over the range, in the change's view, equal the Euro base bytes;
     for `shift` with free_space, vsavj's target run is all 0xFF; for `retarget`, vsavj's bytes equal `expect`;
  4. the authors' documented address lists agree with the diff in exactly the recorded numbers.

EXPECTATIONS. A pass prints `vsavae_diff ok` and exits 0. A failure names the check and the values and exits 1.
A missing zip, or a base whose vm3e.03d is not the clean crc f5962a8c, prints SKIP and exits 77.
Needs the ROM zips and mbdcps2 (like tools/control.py).
"""
import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402
from cps2.roms import rom_zip  # noqa: E402

CHANGES = repo_root() / "games" / "vsavae" / "changes.json"
H = lambda s: int(s, 16)  # noqa: E731


def member_hashes(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {i.filename: hashlib.sha1(z.read(i)).hexdigest() for i in z.infolist() if not i.is_dir()}


def diff_ranges(hack: dict, base: dict, gap: int) -> list:
    """inclusive [start, end] ranges of bytes that differ in either view, merged across gaps <= gap."""
    diff = set()
    for v in ("opcode", "data"):
        a, b = hack[v], base[v]
        if len(a) != len(b):
            raise ValueError("%s view lengths differ: %d vs %d" % (v, len(a), len(b)))
        for i in range(0, len(a), 4096):
            if a[i:i + 4096] != b[i:i + 4096]:
                diff.update(j for j in range(i, min(i + 4096, len(a))) if a[j] != b[j])
    out = []
    for i in sorted(diff):
        if out and i - out[-1][1] <= gap:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def agreement(doc: dict, ranges: list, before: int, after: int) -> dict:
    def hit(addr):
        return any(s < addr + after and e >= addr - before for s, e in ranges)
    listed = [H(a) for a in doc["addresses"]]
    confirmed = [a for a in listed if hit(a)]
    unlisted = [r for r in ranges if not any(r[0] < a + after and r[1] >= a - before for a in listed)]
    ni = [H(a) for a in doc.get("not_implemented", [])]
    return {"listed": len(listed), "confirmed": len(confirmed), "unchanged": len(listed) - len(confirmed),
            "unlisted_ranges": len(unlisted), "not_implemented_unchanged": sum(1 for a in ni if not hit(a)),
            "_unchanged": ["0x%06X" % a for a in listed if a not in confirmed],
            "_unlisted": ["0x%06X-0x%06X" % (s, e) for s, e in unlisted]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 on any mismatch with games/vsavae/changes.json")
    ap.add_argument("--sabotage", action="store_true", help="with --check: flip one hack byte first; MUST fail")
    a = ap.parse_args(argv)
    spec = json.loads(CHANGES.read_text())
    hp, bp, tp = (load_pack(spec[k]) for k in ("hack_pack", "base_pack", "target_pack"))
    fails = []
    # The base must be the CLEAN Euro file. ~/ROMs/vsav.zip's vm3e.03d is modified (crc 2fecbada, a data edit at
    # 0x028D5E..0x028D67); a diff against it adds that range. SKIP (77, tools/check_all.py) rather than compare.
    try:
        with zipfile.ZipFile(rom_zip(bp)) as z:
            crc = "%08x" % z.getinfo("vm3e.03d").CRC
        rom_zip(hp)
    except (FileNotFoundError, KeyError) as e:
        print("SKIP  vsavae_diff: %s; nothing compared" % e)
        return 77
    if crc != "f5962a8c":
        print("SKIP  vsavae_diff: %s's vm3e.03d is crc %s, not the clean f5962a8c; nothing compared" % (rom_zip(bp), crc))
        return 77

    # 1. zip members
    hh, bh = member_hashes(rom_zip(hp)), member_hashes(rom_zip(bp))
    changed = sorted(n for n in hh if n in bh and hh[n] != bh[n])
    hack_only = sorted(n for n in hh if n not in bh)
    print("zip members: %d in hack, %d in base; differing: %s; hack-only: %s"
          % (len(hh), len(bh), changed, hack_only))
    if changed != sorted(spec["files"]["changed"]):
        fails.append("changed members %s != recorded %s" % (changed, spec["files"]["changed"]))
    if hack_only != sorted(spec["files"]["hack_only"]):
        fails.append("hack-only members %s != recorded %s" % (hack_only, spec["files"]["hack_only"]))

    # 2. diff ranges
    hack = {v: bytearray(image.load(hp, v)) for v in ("opcode", "data")}
    base = {v: image.load(bp, v) for v in ("opcode", "data")}
    tgt = {v: image.load(tp, v) for v in ("opcode", "data")}
    if a.sabotage:
        hack["data"][0x0F0000] ^= 0x01          # a byte no recorded change touches
        print("SABOTAGE: flipped hack data byte 0x0F0000")
    ranges = diff_ranges(hack, base, spec["group_gap"])
    nbytes = sum(sum(1 for i in range(s, e + 1) if hack[v][i] != base[v][i]) for v in ("opcode", "data")
                 for s, e in ranges)
    print("diff: %d ranges, %d differing (view, byte) pairs" % (len(ranges), nbytes))
    recorded = sorted([H(s), H(e)] for c in spec["changes"] for s, e in c["ranges"])
    if recorded != ranges:
        extra = [r for r in ranges if r not in recorded]
        lost = [r for r in recorded if r not in ranges]
        fails.append("diff ranges differ from changes.json: unrecorded %s, no longer differing %s"
                     % (["0x%06X-0x%06X" % tuple(r) for r in extra], ["0x%06X-0x%06X" % tuple(r) for r in lost]))

    # 3. vsavj mapping
    for c in spec["changes"]:
        view = image.normalize_view(c["view"])
        m = c["vsavj"]
        status = []
        if m["mapping"] in ("same", "shift"):
            sh = H(m.get("shift", "0x0"))
            for s, e in (r for r in c["ranges"]):
                s, e = H(s), H(e)
                fs = m.get("free_space")
                if fs and s == H(fs["from"]):
                    t = H(fs["to"])
                    run = tgt[view][t:t + (e - s + 1)]
                    ok = run == b"\xff" * (e - s + 1)
                    status.append("0x%06X -> 0x%06X free %s" % (s, t, "ok" if ok else "NOT FREE"))
                    if not ok:
                        fails.append("%s: vsavj 0x%06X..+%d is not free 0xFF space" % (c["id"], t, e - s + 1))
                    continue
                ok = tgt[view][s + sh:e + sh + 1] == base[view][s:e + 1]
                status.append("0x%06X -> 0x%06X %s" % (s, s + sh, "same" if ok else "DIFFERS"))
                if not ok:
                    fails.append("%s: vsavj %s bytes at 0x%06X differ from the Euro base" % (c["id"], view, s + sh))
        elif m["mapping"] == "retarget":
            for p in m["patches"]:
                at, exp = H(p["address"]), bytes.fromhex(p["expect"])
                got = tgt[image.normalize_view(p["view"])][at:at + len(exp)]
                ok = got == exp
                status.append("retarget 0x%06X %s" % (at, "ok" if ok else "got " + got.hex()))
                if not ok:
                    fails.append("%s: vsavj 0x%06X is %s, recorded %s" % (c["id"], at, got.hex(), exp.hex()))
        print("  %-28s %-7s %s" % (c["id"], view, "; ".join(status)))

    # 4. documented-address agreement
    d = spec["documented"]
    for name, src in d["sources"].items():
        got = agreement(src, ranges, d["window_before"], d["window_after"])
        print("documented %s: %s" % (name, {k: v for k, v in got.items() if not k.startswith("_")}))
        print("   listed, no change: %s" % got["_unchanged"])
        print("   changed, not listed: %s" % got["_unlisted"])
        want = src["agreement"]
        if any(got[k] != want[k] for k in want):
            fails.append("documented %s agreement %s != recorded %s"
                         % (name, {k: got[k] for k in want}, want))

    if a.check and fails:
        for f in fails:
            print("FAIL: " + f, file=sys.stderr)
        return 1
    for f in fails:
        print("MISMATCH: " + f)
    print("vsavae_diff ok" if not fails else "vsavae_diff: %d mismatch(es)" % len(fails))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Diff "Vampire Savior Aesthetic Edition" 1.5 against the CLEAN Euro set, and rebase every change onto vsavj.

    python3 tools/vsavae15_rebase.py                    # report: members, ranges, rebase, authors' agreement
    python3 tools/vsavae15_rebase.py --check            # exit 1 unless games/vsavae15/changes.json still holds
    python3 tools/vsavae15_rebase.py --check --sabotage # flip one hack byte first: MUST exit 1
    python3 tools/vsavae15_rebase.py --record           # rewrite changes.json's `measured` block (then review the diff)

WHAT IS COMPARED. games/vsavae15 (vsavae15.zip, the hack) against games/vsaveuro (vsav.zip, the Euro 970519 set),
both views, assembled by cps2/image.py (mbdcps2). The base MUST be the clean Euro file: vm3e.03d crc f5962a8c.
~/ROMs/vsav.zip carries a modified vm3e.03d (2fecbada) -- if the ROM repo (cps2/roms.py, GOUKI_ROMS) resolves to
it, or the hack/base zip is absent, this tool SKIPs with exit 77 and says why (tools/check_all.py treats 77 as a
skip). It never silently compares against the wrong base.

WHAT --check PROVES, each made to fail once (2026-10-05: --sabotage, and by hand-editing the JSON):
  1. zip members: exactly the files changes.json names differ by CRC32 (no GFX, audio or key change);
  2. the measured diff ranges equal the JSON's ranges exactly, and every range is in exactly one change;
  3. rebase onto vsavj, per change: `same`/`shift` -- every `verify` window is byte-identical (Euro base vs vsavj
     at +shift, in the window's view) apart from the listed body_exceptions; `free-space` -- vsavj's target is raw
     0xFF and every absolute jump target the blob uses is identical code in vsavj; `retarget` -- vsavj's bytes
     equal `expect`; `already-in-vsavj` -- the HACK bytes equal vsavj's at +shift; `near-vsavj` -- they differ in
     exactly `differing` bytes; `not-applicable` -- the evidence bytes hold in vsavj;
  4. the authors' address lists and decrypted bytes agree with the ROM in exactly the recorded numbers.

THE CLASH REPORT against vsavjx lives on the hack side, hacks/vsavjx/tools/ae15-clash.py (archival tools/ must not
reach into hacks/, tools/deps.py): it imports vsavj_targets() and diff_ranges() from here and records its result in
changes.json's `clash_measured` block.

EXPECTATIONS. A pass prints `vsavae15_rebase ok` and exits 0; a failure names the check and exits 1; a missing
or wrong input prints `SKIP` and exits 77. STDLIB ONLY.
"""
import argparse
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402
from cps2.roms import find_rom_repo, rom_zip  # noqa: E402

SPEC = repo_root() / "games" / "vsavae15" / "changes.json"
SKIP = 77
H = lambda s: int(s, 16)  # noqa: E731
X = lambda n: "0x%06X" % n  # noqa: E731
VIEWS = ("opcode", "data")


def crcs(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {i.filename: "%08x" % i.CRC for i in z.infolist() if not i.is_dir()}


def diff_ranges(a: dict, b: dict, gap: int) -> list:
    """inclusive [start, end] ranges of bytes that differ in either view, merged across gaps <= gap."""
    diff = set()
    for v in VIEWS:
        x, y = a[v], b[v]
        if len(x) != len(y):
            raise ValueError("%s view lengths differ: %d vs %d" % (v, len(x), len(y)))
        for i in range(0, len(x), 4096):
            if x[i:i + 4096] != y[i:i + 4096]:
                diff.update(j for j in range(i, min(i + 4096, len(x))) if x[j] != y[j])
    out = []
    for i in sorted(diff):
        if out and i - out[-1][1] <= gap:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def agreement(src: dict, ranges: list, before: int, after: int) -> dict:
    def meets(r, a):
        return r[0] < a + after and r[1] >= a - before
    listed = [H(a) for a in src["addresses"]]
    unchanged = [a for a in listed if not any(meets(r, a) for r in ranges)]
    unlisted = [r for r in ranges if not any(meets(r, a) for a in listed)]
    ni = [H(a) for a in src.get("not_implemented", [])]
    return {"listed": len(listed), "listed_and_changed": len(listed) - len(unchanged),
            "listed_not_changed": len(unchanged), "changed_not_listed": len(unlisted),
            "not_implemented_unchanged": sum(1 for a in ni if not any(meets(r, a) for r in ranges)),
            "listed_not_changed_at": [X(a) for a in unchanged],
            "changed_not_listed_at": ["%s-%s" % (X(s), X(e)) for s, e in unlisted]}


def skip(msg: str) -> int:
    print("SKIP  vsavae15_rebase: " + msg)
    return SKIP


def inputs(spec: dict):
    """-> (hack pack, base pack, target pack) or a skip message."""
    try:
        repo = find_rom_repo()
    except FileNotFoundError as e:
        return None, "no ROM repo (%s)" % e
    packs = [load_pack(spec[k]) for k in ("hack_pack", "base_pack", "target_pack")]
    for p in packs:
        z = repo / p.get("rom.zip")
        if not z.exists():
            return None, "%s is absent (%s's zip); nothing compared" % (z, p.id)
    bc = spec["base_clean"]
    got = crcs(rom_zip(packs[1])).get(bc["member"])
    if got != bc["crc32"]:
        return None, ("%s's %s is crc %s, not the clean %s -- the base is not the stock Euro set (GOUKI_ROMS=%s); "
                      "nothing compared" % (rom_zip(packs[1]), bc["member"], got, bc["crc32"],
                                            os.environ.get("GOUKI_ROMS", "unset")))
    if not shutil.which("mbdcps2"):
        return None, "mbdcps2 is not on PATH; nothing compared"
    return packs, None


def vsavj_targets(spec: dict) -> list:
    """(change id, group, vsavj start, vsavj end inclusive, what) of every vsavj byte the rebase would write."""
    out = []
    for c in spec["changes"]:
        m = c["vsavj"]
        if m["mapping"] in ("same", "shift"):
            d = H(m.get("shift", "0x0"))
            for s, e in c["ranges"]:
                out.append((c["id"], c["group"], H(s) + d, H(e) + d, "range"))
        elif m["mapping"] == "retarget":
            for p in m["patches"]:
                if "to" in p and p["to"] != p["expect"]:
                    a = H(p["address"])
                    out.append((c["id"], c["group"], a, a + len(bytes.fromhex(p["to"])) - 1, "retarget"))
        elif m["mapping"] == "free-space":
            for sg in c["segments"]:
                out.append((sg["feature"], sg["group"], H(sg["start"]), H(sg["end"]), "free-space"))
    return out


def check(spec: dict, packs, sabotage: bool) -> tuple:
    hp, bp, tp = packs
    fails, measured = [], {}
    # 1. zip members
    hc, bc = crcs(rom_zip(hp)), crcs(rom_zip(bp))
    changed = sorted(n for n in hc if n in bc and hc[n] != bc[n])
    hack_only = sorted(n for n in hc if n not in bc)
    print("zip members: %d in hack, %d in base; differing: %s; hack-only: %s" % (len(hc), len(bc), changed, hack_only))
    if changed != sorted(spec["files"]["changed"]) or hack_only != sorted(spec["files"]["hack_only"]):
        fails.append("zip members %s / %s != recorded %s / %s" % (changed, hack_only, spec["files"]["changed"],
                                                                 spec["files"]["hack_only"]))
    # 2. diff ranges
    hack = {v: bytearray(image.load(hp, v)) for v in VIEWS}
    base = {v: image.load(bp, v) for v in VIEWS}
    tgt = {v: image.load(tp, v) for v in VIEWS}
    if sabotage:
        hack["data"][0x0E0000] ^= 0x01          # vm3e.04d, a byte no recorded change touches
        print("SABOTAGE: flipped hack data byte 0x0E0000")
    ranges = diff_ranges(hack, base, spec["group_gap"])
    counts = {v: sum(1 for s, e in ranges for i in range(s, e + 1) if hack[v][i] != base[v][i]) for v in VIEWS}
    print("diff: %d ranges, %d opcode-view and %d data-view differing bytes" % (len(ranges), counts["opcode"],
                                                                                  counts["data"]))
    measured["ranges"] = len(ranges)
    measured["differing_bytes"] = counts
    recorded = [[H(s), H(e)] for c in spec["changes"] for s, e in c["ranges"]]
    if sorted(recorded) != ranges or len(recorded) != len(set(map(tuple, recorded))):
        extra = [r for r in ranges if r not in recorded]
        lost = [r for r in recorded if r not in ranges]
        fails.append("diff ranges differ from changes.json: unrecorded %s, no longer differing %s"
                     % (["%s-%s" % (X(s), X(e)) for s, e in extra], ["%s-%s" % (X(s), X(e)) for s, e in lost]))
    # 3. rebase onto vsavj
    by_map, by_kind, by_group = {}, {}, {}
    for c in spec["changes"]:
        m = c["vsavj"]
        kind = m["mapping"]
        by_map[kind] = by_map.get(kind, 0) + 1
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        by_group[c["group"]] = by_group.get(c["group"], 0) + 1
        d = H(m.get("shift", "0x0"))
        bad = []
        if kind in ("same", "shift"):
            exc = {(i, ev[2]) for ev in m.get("body_exceptions", []) for i in range(H(ev[0]), H(ev[1]) + 1)}
            for f, t, v in m["verify"]:
                for i in range(H(f), H(t) + 1):
                    if base[v][i] != tgt[v][i + d] and (i, v) not in exc:
                        bad.append("%s %s" % (X(i + d), v))
            for f, t, v in m.get("body_exceptions", []):
                if all(base[v][i] == tgt[v][i + d] for i in range(H(f), H(t) + 1)):
                    bad.append("body exception %s..%s no longer differs" % (f, t))
        elif kind == "free-space":
            v = m["view"]
            span = tgt[v][H(m["target_from"]):H(m["target_to"]) + 1]
            if span != b"\xff" * len(span):
                bad.append("vsavj %s %s..%s is not all 0xFF" % (v, m["target_from"], m["target_to"]))
            segs = c["segments"]
            if H(segs[0]["start"]) != H(c["ranges"][0][0]) or H(segs[-1]["end"]) != H(c["ranges"][0][1]) or any(
                    H(a["end"]) + 1 != H(b["start"]) for a, b in zip(segs, segs[1:])):
                bad.append("segments do not tile the range")
            for t in c.get("abs_targets", []):
                if base["opcode"][H(t):H(t) + 8] != tgt["opcode"][H(t):H(t) + 8]:
                    bad.append("jump target %s differs in vsavj" % t)
        elif kind == "retarget":
            for p in m["patches"]:
                exp = bytes.fromhex(p["expect"])
                got = tgt[image.normalize_view(p["view"])][H(p["address"]):H(p["address"]) + len(exp)]
                if got != exp:
                    bad.append("vsavj %s is %s, recorded %s" % (p["address"], got.hex(), exp.hex()))
        elif kind in ("already-in-vsavj", "near-vsavj"):
            v = c["view"]
            n = sum(1 for s, e in c["ranges"] for i in range(H(s), H(e) + 1) if hack[v][i] != tgt[v][i + d])
            want = 0 if kind == "already-in-vsavj" else m["differing"]
            if n != want:
                bad.append("hack vs vsavj at +%s: %d differing bytes, recorded %d" % (m["shift"], n, want))
        elif kind == "not-applicable":
            for p in m["evidence"]:
                exp = bytes.fromhex(p["expect"])
                got = tgt[p["view"]][H(p["address"]):H(p["address"]) + len(exp)]
                if got != exp:
                    bad.append("evidence %s is %s, recorded %s" % (p["address"], got.hex(), exp.hex()))
        else:
            bad.append("unknown mapping %r" % kind)
        print("  %-28s %-10s %-16s %s" % (c["id"], c["group"], kind, "ok" if not bad else "; ".join(bad[:4])))
        fails.extend("%s: %s" % (c["id"], b) for b in bad)
    measured["changes"] = len(spec["changes"])
    measured["by_kind"] = dict(sorted(by_kind.items()))
    measured["by_mapping"] = dict(sorted(by_map.items()))
    measured["by_group"] = dict(sorted(by_group.items()))
    for site in spec.get("oboro_relies_on", {}).get("sites", []):
        exp = bytes.fromhex(site["expect"])
        got = tgt[site["view"]][H(site["address"]):H(site["address"]) + len(exp)]
        if got != exp:
            fails.append("oboro_relies_on %s: vsavj is %s, recorded stock %s" % (site["address"], got.hex(), exp.hex()))
    # 4. the authors' lists and bytes
    d = spec["documented"]
    measured["agreement"] = {}
    for name, src in d["sources"].items():
        got = agreement(src, ranges, d["window_before"], d["window_after"])
        measured["agreement"][name] = got
        print("documented %s: %s" % (name, {k: v for k, v in got.items() if not k.endswith("_at")}))
        print("   listed, not changed: %s" % got["listed_not_changed_at"])
        cnl = got["changed_not_listed_at"]
        print("   changed, not listed: %d below 0x380000 %s; %d palette ranges in vm3.10b" % (
            sum(1 for r in cnl if H(r[:8]) < 0x380000), [r for r in cnl if H(r[:8]) < 0x380000],
            sum(1 for r in cnl if H(r[:8]) >= 0x380000)))
    bcm = []
    for b in d["bytecode"]:
        want = bytes.fromhex(b["bytes"])
        a = H(b["address"])
        got = hack[b["view"]][a:a + len(want)]
        mism = [X(a + i) for i in range(len(want)) if got[i] != want[i]]
        bcm.append({"address": b["address"], "view": b["view"], "length": len(want), "mismatching": len(mism),
                    "mismatching_at": mism[:8]})
    measured["bytecode"] = {"blocks": len(bcm), "blocks_exact": sum(1 for x in bcm if not x["mismatching"]),
                            "mismatches": [x for x in bcm if x["mismatching"]]}
    print("authors' decrypted bytes: %d blocks, %d exact; mismatching: %s" % (
        len(bcm), measured["bytecode"]["blocks_exact"],
        ["%s %s %d byte(s)" % (x["address"], x["view"], x["mismatching"]) for x in bcm if x["mismatching"]]))
    if spec.get("measured") and measured != spec["measured"]:
        for k in measured:
            if measured[k] != spec["measured"].get(k):
                fails.append("measured %s %s != recorded %s" % (k, json.dumps(measured[k])[:300],
                                                                json.dumps(spec["measured"].get(k))[:300]))
    elif not spec.get("measured"):
        fails.append("changes.json has no `measured` block (run --record once and review it)")
    return fails, measured


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 on any mismatch with games/vsavae15/changes.json")
    ap.add_argument("--sabotage", action="store_true", help="with --check: flip one hack byte first; MUST fail")
    ap.add_argument("--record", action="store_true", help="write the measured block to the JSON (review the diff)")
    a = ap.parse_args(argv)
    spec = json.loads(SPEC.read_text())
    packs, why = inputs(spec)
    if packs is None:
        return skip(why)
    fails, measured = check(spec, packs, a.sabotage)
    if a.record:
        spec["measured"] = measured
        SPEC.write_text(json.dumps(spec, indent=1) + "\n")
        print("recorded the measured block in %s" % SPEC)
        return 0
    if a.check and fails:
        for f in fails:
            print("FAIL: " + f, file=sys.stderr)
        return 1
    for f in fails:
        print("MISMATCH: " + f)
    print("vsavae15_rebase ok" if not fails else "vsavae15_rebase: %d mismatch(es)" % len(fails))
    return 0


if __name__ == "__main__":
    sys.exit(main())

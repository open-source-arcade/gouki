#!/usr/bin/env python3
"""Where the Aesthetic Edition changes, mapped to vsavj, collide with what vsavjx already patches.

    python3 hacks/vsavjx/tools/ae-conflicts.py                       # against ~/ROMs/vsavjx.zip
    python3 hacks/vsavjx/tools/ae-conflicts.py --zip /path/vsavjx.zip

Reads games/vsavae/changes.json (tools/vsavae_diff.py keeps it true to the ROMs) for every vsavj byte range an
AE port would write, assembles the given vsavjx zip with mbdcps2 (set vsavj, both views) into a temp dir, diffs
it against gouki's vsavj image (games/vsav), and reports
  * every vsavjx-changed range that intersects an AE target range (either view), and
  * every `vj_at` a vsavjx port config names that falls inside an AE target range
    (a config hook is a conflict even when the deployed zip is stale or unbuilt).
A report, not a gate: exit 0 always, unless the inputs are missing. Not in check_all (needs ~/ROMs/vsavjx.zip).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from port_config import ROOT, PORTS

sys.path.insert(0, str(ROOT))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

H = lambda s: int(s, 16)  # noqa: E731
ROMS = Path(os.environ.get("NBNEO_ROM_DIR", Path.home() / "ROMs"))


def ae_targets(spec):
    """(id, start, end_inclusive) of every vsavj byte an AE port writes."""
    out = []
    for c in spec["changes"]:
        m = c["vsavj"]
        if m["mapping"] in ("same", "shift"):
            sh = H(m.get("shift", "0x0"))
            fs = m.get("free_space")
            for s, e in c["ranges"]:
                s, e = H(s), H(e)
                if fs and s == H(fs["from"]):
                    t = H(fs["to"])
                    out.append((c["id"], t, t + e - s))
                else:
                    out.append((c["id"], s + sh, e + sh))
        elif m["mapping"] == "retarget":
            for p in m["patches"]:
                at = H(p["address"])
                out.append((c["id"], at, at + len(bytes.fromhex(p["expect"])) - 1))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", type=Path, default=ROMS / "vsavjx.zip")
    a = ap.parse_args()
    spec = json.load(open(ROOT / "games" / "vsavae" / "changes.json"))
    targets = ae_targets(spec)
    vj = load_pack("vsav")
    exe = shutil.which("mbdcps2")
    if not exe or not a.zip.exists():
        print("needs mbdcps2 on PATH and %s" % a.zip); return 2
    with tempfile.TemporaryDirectory() as tmp:
        jx = {}
        for flag, view in (("-d", "opcode"), ("-c", "data")):
            subprocess.run([exe, flag, "-z", str(a.zip), "-n", "vsavj", "-o", view + ".bin"],
                           check=True, capture_output=True, cwd=tmp)
            jx[view] = (Path(tmp) / (view + ".bin")).read_bytes()
    hits = []
    for view in ("opcode", "data"):
        base = image.load(vj, view)
        for cid, s, e in targets:
            if jx[view][s:e + 1] != base[s:e + 1]:
                d = [i for i in range(s, e + 1) if jx[view][i] != base[i]]
                hits.append("%-26s vsavjx.zip %-6s differs from vsavj inside AE target 0x%06X-0x%06X at 0x%06X..0x%06X"
                            % (cid, view, s, e, d[0], d[-1]))
    for cfg in sorted(PORTS.glob("*.json")):
        for m in re.finditer(r'"vj_at"\s*:\s*"(0x[0-9A-Fa-f]+)"', cfg.read_text()):
            at = H(m.group(1))
            for cid, s, e in targets:
                if s <= at <= e:
                    hits.append("%-26s %s vj_at %s lies inside AE target 0x%06X-0x%06X"
                                % (cid, cfg.relative_to(ROOT), m.group(1), s, e))
    print("%d AE target ranges in vsavj; %d conflict(s) with vsavjx (%s)" % (len(targets), len(hits), a.zip))
    for h in hits:
        print("  " + h)
    return 0


if __name__ == "__main__":
    sys.exit(main())

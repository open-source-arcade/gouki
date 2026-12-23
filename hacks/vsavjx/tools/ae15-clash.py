#!/usr/bin/env python3
"""Where AE 1.5, rebased onto vsavj, collides with vsavjx (~/ROMs/vsavjx.zip) and its three port configs.

    python3 hacks/vsavjx/tools/ae15-clash.py            # report, against the ROM repo's vsavjx.zip
    python3 hacks/vsavjx/tools/ae15-clash.py --zip PATH # against another build
    python3 hacks/vsavjx/tools/ae15-clash.py --record   # also write the result to games/vsavae15/changes.json
                                                        #   (`clash_measured`)

Reads games/vsavae15/changes.json (tools/vsavae15_rebase.py --check keeps it true to the ROMs) for every vsavj byte
the rebased AE would write, assembles the vsavjx zip (set vsavj, both views) with mbdcps2, diffs it against gouki's
vsavj image, and reports
  * every AE write that vsavjx also writes (exact overlap),
  * every port-config site (char tables/structs, HUD tables, target patches, hooks, engine arms, CSS row/ring/edge,
    palette copies) inside an AE write,
  * the stock bytes AE's Oboro relies on (`oboro_relies_on`) and which vsavjx has changed,
  * every Huitzil slot-0x18 site (what has to go back to stock when Huitzil moves off 0x18),
  * port code (thunk-patch targets) entering vsavj within 0x100 bytes below an AE patch (a heuristic: check for an
    rts in between before believing one),
  * vsavjx's highest write below AE's free space.
A report, not a gate: exit 0, or 77 (SKIP) when an input is missing. Not in check_all (vsavjx.zip is rebuilt by
other work). Supersedes ae-conflicts.py for 1.5.
"""
import argparse
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from port_config import ROOT, PORTS, GOUKI_TOOLS

sys.path.insert(0, str(ROOT))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.roms import find_rom_repo  # noqa: E402

_spec = importlib.util.spec_from_file_location("vsavae15_rebase", GOUKI_TOOLS / "vsavae15_rebase.py")
rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rb)
H, X, VIEWS, diff_ranges, vsavj_targets = rb.H, rb.X, rb.VIEWS, rb.diff_ranges, rb.vsavj_targets
PORT_DATA = ROOT / "hacks" / "vsavjx" / "data"
SPEC = ROOT / "games" / "vsavae15" / "changes.json"


def jx_images(zip_path: Path) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        out = {}
        for flag, view in (("-d", "opcode"), ("-c", "data")):
            subprocess.run(["mbdcps2", flag, "-z", str(zip_path), "-n", "vsavj", "-o", view + ".bin"],
                           check=True, capture_output=True, cwd=tmp)
            out[view] = (Path(tmp) / (view + ".bin")).read_bytes()
    return out


def port_sites(cfg: dict) -> list:
    """(what, start, end inclusive) of every vsavj byte a port config names for its own slot."""
    slot = cfg["target_slot"]
    out = []
    for t in cfg.get("char_tables", []):
        if "vsavj" in t:
            a = H(t["vsavj"]) + 4 * slot
            out.append(("char_table %s" % t["vsavj"], a, a + 3))
    for t in cfg.get("char_structs", []):
        a = H(t["vsavj"]) + t["stride"] * slot
        out.append(("char_struct %s stride %d" % (t["vsavj"], t["stride"]), a, a + t["stride"] - 1))
    for t in cfg.get("hud_tables", []):
        a = H(t["vsavj"]) + t["stride"] * slot
        out.append(("hud_table %s" % t["vsavj"], a, a + t["stride"] - 1))
    for t in cfg.get("target_patches", []):
        a = H(t["at"])
        out.append(("target_patch %s" % t["at"], a, a + len(t["old"]) // 2 - 1))
    for t in cfg.get("hooks", []):
        a = H(t["vj_at"])
        out.append(("hook %s" % t["vj_at"], a, a + 5))
    for t in cfg.get("engine_arms", []):
        a = H(t["vsavj_site"])
        out.append(("engine_arm %s" % t["vsavj_site"], a, a + 5))
    cell = cfg.get("css_cell")
    if cell:
        a = 0x0211E4 + 8 * slot
        out.append(("css neighbour row %s" % cell["slot"], a, a + 7))
        a = 0x05FAE2 + 4 * slot
        out.append(("css ring xy %s" % cell["slot"], a, a + 3))
        dirs = {"right": 0, "left": 1, "down": 2, "up": 3}
        for src, edges in cell.get("into", {}).items():
            for dname in edges:
                a = 0x0211E4 + 8 * H(src) + dirs[dname]
                out.append(("css neighbour %s.%s -> %s" % (src, dname, cell["slot"]), a, a))
    for t in cfg.get("palette_copies", []):
        a = H(t["target"])
        n = int(t["target_stride"], 16) * max(1, t.get("colours", 1)) * max(1, t.get("palettes", 1))
        out.append(("palette_copy %s" % t["target"], a, a + min(n, 0x800) - 1))
    return out


def clash(spec: dict, zip_path: Path) -> dict:
    vj = load_pack(spec["target_pack"])
    J = {v: image.load(vj, v) for v in VIEWS}
    JX = jx_images(zip_path)
    W = diff_ranges(JX, J, 1)
    sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    print("\nvsavjx: %s (sha256 %s...), %d changed ranges vs vsavj (adjacent bytes merged)" % (zip_path, sha[:12], len(W)))
    targets = vsavj_targets(spec)
    rep = {"vsavjx_zip_sha256": sha, "vsavjx_ranges": len(W), "overlaps": [], "config_sites_in_ae": [],
           "huitzil_slot_0x18_sites": [], "port_calls_into_ae_routines": [], "nearest_below_free_space": None}
    for cid, grp, s, e, how in targets:
        for ws, we in W:
            if ws <= e and we >= s:
                o = (max(s, ws), min(e, we))
                rep["overlaps"].append({"ae": cid, "group": grp, "ae_vsavj": [X(s), X(e)], "vsavjx": [X(ws), X(we)],
                                        "overlap": [X(o[0]), X(o[1])]})
    ports = {p.stem: json.loads(p.read_text()) for p in sorted(PORTS.glob("*.json"))
             if not p.stem.startswith("_") and ".expected" not in p.name}
    for name, cfg in ports.items():
        for what, s, e in port_sites(cfg):
            written = any(ws <= e and we >= s for ws, we in W)
            for cid, grp, ts, te, how in targets:
                if s <= te and e >= ts:
                    rep["config_sites_in_ae"].append({"port": name, "site": what, "bytes": [X(s), X(e)],
                                                      "written_in_zip": written, "ae": cid, "group": grp})
            if name == "huitzil":
                rep["huitzil_slot_0x18_sites"].append({"site": what, "bytes": [X(s), X(e)],
                                                       "written_in_zip": written})
    calls = set()
    for f in PORT_DATA.glob("*-thunk-patch.json"):
        for t in json.loads(f.read_text()):
            n = H(t["new"])
            if n < 0x100000 and n % 2 == 0:
                calls.add(n)
    for cid, grp, s, e, how in targets:
        if how != "range" or s >= 0x100000:
            continue
        near = [t for t in calls if t <= s < t + 0x100]
        if near:
            rep["port_calls_into_ae_routines"].append({"ae": cid, "group": grp, "ae_vsavj": X(s),
                                                       "port_called_entry": X(max(near)),
                                                       "distance": "0x%X" % (s - max(near))})
    rep["oboro_relies_on"] = []
    for site in spec["oboro_relies_on"]["sites"]:
        a, exp = H(site["address"]), bytes.fromhex(site["expect"])
        got = JX[site["view"]][a:a + len(exp)]
        rep["oboro_relies_on"].append({"address": site["address"], "stock": exp.hex(), "vsavjx": got.hex(),
                                       "changed_by_vsavjx": got != exp})
    print("Oboro relies on stock bytes: %d sites, %d changed by vsavjx: %s" % (
        len(rep["oboro_relies_on"]), sum(1 for r in rep["oboro_relies_on"] if r["changed_by_vsavjx"]),
        ["%s %s->%s" % (r["address"], r["stock"], r["vsavjx"]) for r in rep["oboro_relies_on"] if r["changed_by_vsavjx"]]))
    lo = min(H(sg["start"]) for c in spec["changes"] for sg in c.get("segments", []))
    below = [we for ws, we in W if we < lo and ws >= 0x080000]
    rep["nearest_below_free_space"] = X(max(below)) if below else None
    print("overlaps (AE vsavj write x vsavjx write): %d" % len(rep["overlaps"]))
    for o in rep["overlaps"]:
        print("  %-28s %-10s AE %s..%s  vsavjx %s..%s  overlap %s..%s" % (o["ae"], o["group"], *o["ae_vsavj"],
                                                                        *o["vsavjx"], *o["overlap"]))
    print("port-config sites inside an AE target: %d" % len(rep["config_sites_in_ae"]))
    for o in rep["config_sites_in_ae"]:
        print("  %-8s %-40s %s..%s in %s (%s) written=%s" % (o["port"], o["site"], *o["bytes"], o["ae"], o["group"],
                                                             o["written_in_zip"]))
    print("port code calls a vsavj routine that holds an AE patch (entry within 0x100 below it): %d"
          % len(rep["port_calls_into_ae_routines"]))
    for o in rep["port_calls_into_ae_routines"]:
        print("  %-28s %-8s AE %s  port-called entry %s (+%s)" % (o["ae"], o["group"], o["ae_vsavj"],
                                                                   o["port_called_entry"], o["distance"]))
    print("vsavjx's highest write below AE's free space: %s" % rep["nearest_below_free_space"])
    print("Huitzil slot-0x18 sites: %d (%d written in the zip)" % (
        len(rep["huitzil_slot_0x18_sites"]), sum(1 for s in rep["huitzil_slot_0x18_sites"] if s["written_in_zip"])))
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", type=Path, help="vsavjx zip (default: the ROM repo's vsavjx.zip)")
    ap.add_argument("--record", action="store_true", help="write the result to changes.json's clash_measured")
    a = ap.parse_args(argv)
    if not shutil.which("mbdcps2"):
        print("SKIP  ae15-clash: mbdcps2 not on PATH"); return 77
    z = a.zip or (find_rom_repo() / "vsavjx.zip")
    if not z.exists():
        print("SKIP  ae15-clash: %s absent" % z); return 77
    spec = json.loads(SPEC.read_text())
    rep = clash(spec, z)
    if a.record:
        spec["clash_measured"] = rep
        SPEC.write_text(json.dumps(spec, indent=1) + "\n")
        print("recorded clash_measured in %s" % SPEC)
    return 0


if __name__ == "__main__":
    sys.exit(main())

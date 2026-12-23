#!/usr/bin/env python3
"""Scaffold a new character port (composability rec #2).

Emits a skeleton config, then runs the derivation tools in the fixed recipe order
so the TOOL-DERIVED fields fill themselves, and reports the per-character residue a
human (or a later task) must still resolve.

    python3 hacks/vsavjx/tools/new-port.py --donor-id 0x11 --slot 0x1E --name pyron --prefix PY
    python3 hacks/vsavjx/tools/new-port.py --donor-id 0x10 --slot 0x1D --name huitzil-check   # reproduces Huitzil's derived fields

Recipe: char-id-tables -> port-closure -> thunk-map (per block) -> gen-thunk-patch
-> anim-relocs.  The engine-fixed tables come from _engine-<target>.json (rec #1),
so the skeleton is just the id/slot/scalars.

What it CANNOT derive is left empty and listed as UNRESOLVED: the hand_manual
residue (per-character thunk RE), the effect / VS-portrait palette_rows, the
engine_arms pairing, the CSS cell, and the name/face/HUD table rows. Those are the
plan's per-character residue and its [OPEN]-needs-live items.
"""
import argparse, json, subprocess, sys
from pathlib import Path

from port_config import ROOT, PORTS, DATA, TOOLS, GOUKI_TOOLS


def run(script, *args, fatal=True):
    r = subprocess.run([sys.executable, str((TOOLS if (TOOLS / script).exists() else GOUKI_TOOLS) / script), *[str(a) for a in args]],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0 and fatal:
        sys.exit("FAILED: %s %s\n%s" % (script, " ".join(map(str, args)), r.stderr.strip()))
    return r.stdout, r.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--donor-id", required=True)
    ap.add_argument("--slot", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--donor", default="vsav2")
    ap.add_argument("--target", default="vsavj")
    ap.add_argument("--mirror", default="0xA00000")
    a = ap.parse_args()

    cfg = PORTS / ("%s.json" % a.name)

    # 1. skeleton -- scalars + empty residue; the engine-fixed tables come from the engine map
    skel = {
        "name": a.name, "prefix": a.prefix or a.name[:2].upper(),
        "donor": a.donor, "target": a.target, "mirror": a.mirror,
        "donor_char_id": int(a.donor_id, 16), "target_slot": int(a.slot, 16),
        "hand_methods": {}, "hand_manual": {}, "mirror_if_owner": {}, "word_rows": [],
        "voices": "mute", "palette_copies": [], "recogniser_new": {}, "engine_arms": [],
        "hooks": [], "char_tables": [], "hud_tables": [], "char_structs": [],
    }
    cfg.write_text(json.dumps(skel, indent=1) + "\n")
    print("skeleton      -> %s" % cfg.relative_to(ROOT))

    # 2. char-id-tables --write  (char_structs, by id)
    run("char-id-tables.py", "--port", cfg, "--write");   print("char-id-tables -> char_structs")
    # 3. port-closure --write    (blocks, claimed_types, anim_roots, mirror_if_owner_candidates)
    run("port-closure.py", "--port", cfg, "--write");     print("port-closure   -> blocks / claimed_types / anim_roots")

    # 4. thunk-map per block  (the automatic passes + whatever hand entries exist)
    blocks = json.load(open(cfg))["blocks"]
    for lo, hi, _ in blocks:
        rng = "%s-%s" % (lo[2:], hi[2:])
        out, _ = run("thunk-map.py", "--port", cfg, "--block", rng, "--json")
        (DATA / ("thunk-map-%s-%s.json" % (a.name, rng))).write_text(out)
    print("thunk-map      -> %d block maps" % len(blocks))

    # 5. gen-thunk-patch  (non-fatal: unresolved sites ARE the residue to report)
    pstdout, pstderr = run("gen-thunk-patch.py", "--port", cfg, fatal=False)
    unresolved = [ln for ln in (pstdout + pstderr).splitlines() if "not in any map" in ln or "unresolved" in ln.lower()]
    print("gen-thunk-patch-> %s-thunk-patch.json (%d unresolved)" % (a.name, len(unresolved)))
    # 6. anim-relocs
    run("anim-relocs.py", "--port", cfg);                 print("anim-relocs    -> %s-data-relocs.json" % a.name)

    d = json.load(open(cfg))
    print("\nDERIVED (auto): char_structs %d, blocks %d, claimed_types %s, anim_roots %d"
          % (len(d.get("char_structs", [])), len(d.get("blocks", [])),
             {k: len(v) for k, v in d.get("claimed_types", {}).items()}, len(d.get("anim_roots", {}))))
    print("\nUNRESOLVED -- fill by hand / later tasks:")
    print("  hand_manual: %d thunk site(s) the automatic passes could not settle%s"
          % (len(unresolved), (" -> " + ", ".join(u.split(":")[0].strip() for u in unresolved[:12])) if unresolved else ""))
    print("  mirror_if_owner_candidates: %s (decide keep/park each)" % d.get("mirror_if_owner_candidates", {}))
    print("  [needs-live] palette_copies (effect + CSS/VS portrait, palette-slot-sources.lua),")
    print("               engine_arms (cmpi.b #%02X scan), css_cell, char_tables/hud_tables rows, recogniser_new"
          % int(a.donor_id, 16))


if __name__ == "__main__":
    main()

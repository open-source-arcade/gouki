#!/usr/bin/env python3
"""Generate a PORT set's hardware annotation corpus (e.g. vsavjx-hw.json) from the base
set's corpus plus the port config's mirror layout, so live-memory symbol lookups
(nb.dbg.symbol / lua/lib/know.lua) resolve on the ported set.

WHY: a port (build-port.py) puts the ported character's code+animation in the 0xA00000
MIRROR; the base corpus (vsavj-hw.json) has no entries there, so on the port set EVERY
lookup returns nothing -- including for the stock characters, because the port set has no
corpus file at all. This composes: the base corpus (valid where the port did not patch)
+ the ported character's anim roots relabelled <PREFIX>_anim_table at their MIRROR
addresses, so know.lua's ^(%u%u)_anim_table$ join resolves the port's live anim to its
prefix. know.lua's window is 0x1000, and the port's per-character anim roots are >0x1000
apart, so EACH per-character root is labelled <PREFIX>_anim_table (nearest-at-or-below
then resolves any of his anims to the prefix).

  python3 hacks/vsavjx/tools/gen_port_annotations.py --port hacks/vsavjx/ports/huitzil.json \
      --base <base vsavj-hw.json> --out <vsavjx-hw.json>   [--check]
  # the composed vsavjx (every port in the zip -- one --port each):
  python3 hacks/vsavjx/tools/gen_port_annotations.py --port hacks/vsavjx/ports/donovan.json \
      --port hacks/vsavjx/ports/huitzil.json --port hacks/vsavjx/ports/pyron.json --base <..> --out <..> [--check]

[MEASURED 2026-10-05] --port used to take ONE config, so nbneo-rr's annotations/vsavjx-hw.json carries only
Huitzil's seven HZ_anim_table roots: Donovan's and Pyron's mirror animations resolve to no prefix, and the corpus
was composed from an older vsavj-hw.json (16,739 entries vs the base's 16,815 today). Regenerate it there with all
three --port arguments.

Labels per animation RECORD (e.g. the relocated loop record vsav2 0x2512DC at 0xC512DC) are deliberately NOT
added: know.lua resolves an animation to its character by the nearest label at or below it, within 0x1000, matching
^(%u%u)_anim_table$ -- a record label would shadow the root and break that join. 0xC512DC already resolves to
HZ_anim_table through the fx75 root 0xC5111E (0x1BE below it).

Base corpus is located: --base, then $NBNEO_RR_REPO/annotations/vsavj-hw.json, then
content-anchored siblings (a checkout whose annotations/vsavj-hw.json exists). Exit 77 if
the base is absent (SKIP != FAIL).

[OPEN] the base entries at the port's PATCHED base-program sites are carried unchanged;
a lookup exactly at a patched hook could return a stale stock symbol. know.lua's use
(anim -> prefix) does not hit those, but a general lookup might; re-annotating patched
sites is a later refinement (needs build-port's patch list).
"""
import argparse, json, os, sys
from pathlib import Path

# per-character anim roots (the mirror copies are this character's own animation regions);
# shared-effect roots are excluded because they are not this character's.
PERCHAR_ROOTS = ("main", "attacks", "hurt", "throw", "projectile", "effects", "fx75")

def find_base(cli):
    cands = []
    if cli: cands.append(Path(cli).expanduser())
    env = os.environ.get("NBNEO_RR_REPO")
    if env: cands.append(Path(env)/"annotations"/"vsavj-hw.json")
    here = Path(__file__).resolve()
    for up in [here.parents[4], Path.home()/"dev"/"anita"]:   # hacks/vsavjx/tools/x.py -> the dir holding the gouki checkout
        for name in ("nbneo-rr", "fbneo-rr"):
            cands.append(up/name/"annotations"/"vsavj-hw.json")
    for c in cands:
        if c and c.is_file(): return c
    return None

def build(ports, base_path):
    """the base corpus + every port's mirror anim roots. `ports` is one config path or a list (a composed build)."""
    ports = [ports] if isinstance(ports, (str, Path)) else list(ports)
    d = json.load(open(base_path))
    added, prefixes = 0, []
    for port in ports:
        P = json.load(open(port))
        prefix = P["prefix"]; mirror = int(P["mirror"], 16); roots = P["anim_roots"]
        prefixes.append(prefix)
        for r in PERCHAR_ROOTS:
            if r not in roots: continue
            a = mirror + int(roots[r], 16)
            key = "%06X" % a
            if key in d and d[key].get("label") != "%s_anim_table" % prefix and int(key, 16) >= mirror:
                sys.exit("gen_port_annotations: %s is already %s -- two ports claim one mirror root" % (key, d[key]["label"]))
            d[key] = {"label": "%s_anim_table" % prefix, "size": 4,
                      "comment": "ported %s (%s) mirror anim root '%s' (base %s + vsav2 %s)"
                                 % (P["name"], prefix, r, P["mirror"], roots[r])}
            added += 1
    return d, added, "+".join(prefixes)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, action="append", help="repeat for a composed build (every port in the zip)"); ap.add_argument("--base"); ap.add_argument("--out", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    base = find_base(a.base)
    if not base:
        print("gen_port_annotations: base vsavj-hw.json not found (set --base or $NBNEO_RR_REPO); SKIP"); sys.exit(77)
    d, added, prefix = build(a.port, base)
    fresh = json.dumps(d, sort_keys=True, indent=0)
    if a.check:
        cur = Path(a.out)
        if not cur.is_file(): print("gen_port_annotations --check: %s missing" % a.out); sys.exit(1)
        if json.dumps(json.load(open(cur)), sort_keys=True, indent=0) != fresh:
            print("gen_port_annotations --check: %s differs from a fresh generate" % a.out); sys.exit(1)
        print("gen_port_annotations ok -- %d entries, %d mirror roots, identical" % (len(d), added)); return
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    json.dump(d, open(a.out, "w"), sort_keys=True, indent=0)
    print("wrote %s -- %d entries (%d base + %d %s mirror roots)" % (a.out, len(d), len(d)-added, added, prefix))

if __name__ == "__main__": main()

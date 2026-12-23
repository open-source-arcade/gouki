#!/usr/bin/env python3
"""Every STOCK vsavj byte the merged vsavjx + AE 1.5 build overwrites, listed for review -- and a check that no other
overwrite exists.

The user's rule (2026-10-05): "we shouldnt overwrite if we have a strategy for addition". A write is ADDITIVE when it
is a per-character table row at one of the ports' own ids (rows no stock character's id indexes), or AE code put in
vsavj's free space (data view 0xFF from 0x0BF69A). Everything else replaced stock vsavj code or data, and must appear
in hacks/vsavjx/ports/<set>.overwrites.json with what it was, what it is now, and why no additive route exists.

    python3 hacks/vsavjx/tools/overwrites-check.py --check            # vsavjxae15 (also run by tools/check_all.py)
    python3 hacks/vsavjx/tools/overwrites-check.py --check --set donovan-huitzil-pyron
    python3 hacks/vsavjx/tools/overwrites-check.py --write             # regroup the list from the ledger, KEEPING every reviewed `why`
    python3 hacks/vsavjx/tools/overwrites-check.py --check --sabotage  # pretends one port row sits at a stock id: must FAIL

Input: the build ledger <set>.writes.json (written by build-port.py with the manifest; every write into the vsavj
image, with its kind and the id of a table row). Static: no ROMs. The ledger must name the same zip_sha256 as the
set's expected-roms manifest, so the list cannot silently describe a different build.
"""
import argparse, json, sys
from pathlib import Path
from port_config import PORTS

H = lambda x: int(x, 16)
FREE = (0x0BF69A, 0x100000)
AFTER_AE = 0x19                 # every id AE 1.5 uses is <= 0x18 (Dark Gallon 0x12, Oboro 0x18)
REASONS = [   # default `why` per kind for --write; a reviewed entry keeps its own text
    ("hook", "code hook: the vsavj instructions are replaced by a jsr/jmp into port code in the mirror, which replays "
             "them for stock characters. No additive route: the decision is made in shared vsavj code that has no "
             "per-character table to extend (wiki 'vsavjx Is Not Invisible to Stock Play', section 7)."),
    ("ae15", "AE 1.5 edit, applied as shipped (user decision: the merged build includes AE 1.5's core changes)."),
    ("toremo", "AE 1.5 TOREMO site, lifted as written (user decision: port now, naive, as a separate layer)."),
    ("decision", "user decision (2026-10-05), see the label."),
    ("row", "table row of a STOCK id: see the label."),
    ("pointer", "a single global pointer: see the label."),
    ("palette", "palette copy over stock palette data: see the label."),
    ("patch", "see the label."),
]


def additive(w, ids):
    if w["kind"] == "free":
        return FREE[0] <= H(w["at"]) and H(w["at"]) + w["n"] <= FREE[1]
    return w["kind"] == "row" and w["id"] is not None and H(w["id"]) in ids


def load(set_name, sabotage=False):
    led = json.loads((PORTS / (set_name + ".writes.json")).read_text())
    man = json.loads((PORTS / (set_name + ".expected-roms.json")).read_text())
    ids = {H(x) for x in led["port_ids"]}
    writes = led["writes"]
    if sabotage:
        w = next(w for w in writes if w["kind"] == "row" and w["id"] and H(w["id"]) in ids)
        w = dict(w, id="0x05"); writes = writes + [w]
    return led, man, ids, writes


def groups(writes, ids):
    """Overwrite writes merged into ranges: same view, same kind, same label stem, contiguous or 2 bytes apart."""
    ow = sorted((w for w in writes if not additive(w, ids)), key=lambda w: (w["view"], H(w["at"])))
    out = []
    for w in ow:
        stem = w["why"].split(" (")[0][:60]
        lo, hi = H(w["at"]), H(w["at"]) + w["n"] - 1
        g = out[-1] if out else None
        if g and g["view"] == w["view"] and g["kind"] == w["kind"] and g["stem"] == stem and lo <= H(g["hi"]) + 3:
            g["hi"] = "0x%06X" % max(H(g["hi"]), hi); g["was"] += w["old"]; g["now"] += w["new"]
        else:
            out.append({"lo": "0x%06X" % lo, "hi": "0x%06X" % hi, "view": w["view"], "kind": w["kind"], "stem": stem,
                        "label": w["why"][:200], "was": w["old"], "now": w["new"]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", default="vsavjxae15")
    ap.add_argument("--check", action="store_true"); ap.add_argument("--write", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    led, man, ids, writes = load(a.set, a.sabotage)
    path = PORTS / (a.set + ".overwrites.json")
    bad = []
    if led["zip_sha256"] != man["zip_sha256"]:
        bad.append("ledger zip_sha256 %s.. is not the manifest's %s.." % (led["zip_sha256"][:12], man["zip_sha256"][:12]))
    low = [x for x in ids if x < AFTER_AE]
    if low:
        bad.append("port id(s) %s are not after every id AE 1.5 uses" % ", ".join("0x%02X" % x for x in low))
    g = groups(writes, ids)
    if a.write:
        old = {(e["lo"], e["view"]): e for e in json.loads(path.read_text())["overwrites"]} if path.exists() else {}
        for e in g:
            prev = old.get((e["lo"], e["view"]))
            e["why_no_additive_route"] = prev["why_no_additive_route"] if prev else next(r for k, r in REASONS if k == e["kind"])
            e.pop("stem")
        doc = {"_comment": "Every byte range the %s build changes that held STOCK vsavj code or data. Generated from the "
                           "build ledger by hacks/vsavjx/tools/overwrites-check.py --write; `why_no_additive_route` is "
                           "the reviewed text (kept across --write). --check fails on any overwrite not listed here, and "
                           "on any entry that no longer matches a write." % a.set,
               "set": a.set, "zip_sha256": led["zip_sha256"], "overwrites": g}
        path.write_text(json.dumps(doc, indent=1) + "\n")
        print("wrote %s: %d overwrite range(s)" % (path, len(g)))
        return 0
    doc = json.loads(path.read_text()) if path.exists() else {}
    listed = doc.get("overwrites", [])
    if doc and doc.get("zip_sha256") != led["zip_sha256"]:   # the list was reviewed against another build
        bad.append("%s names zip_sha256 %s.., the ledger %s.. (re-run --write, review any new entry)"
                   % (path.name, str(doc.get("zip_sha256"))[:12], led["zip_sha256"][:12]))
    cov = {}
    for e in listed:
        if not e.get("why_no_additive_route"):
            bad.append("listed %s..%s has no why_no_additive_route" % (e["lo"], e["hi"]))
        for x in range(H(e["lo"]), H(e["hi"]) + 1):
            cov[(x, e["view"])] = e
    used = set()
    for w in writes:
        if additive(w, ids):
            continue
        for k in range(w["n"]):
            e = cov.get((H(w["at"]) + k, w["view"]))
            if e is None:
                bad.append("UNLISTED overwrite %06X (%s view, %s): %s" % (H(w["at"]) + k, w["view"], w["kind"], w["why"][:80])); break
            used.add(id(e))
    for e in listed:
        if id(e) not in used:
            bad.append("stale entry %s..%s (%s): no overwrite there any more" % (e["lo"], e["hi"], e["view"]))
    nadd = sum(1 for w in writes if additive(w, ids))
    nbytes = sum(H(e["hi"]) - H(e["lo"]) + 1 for e in listed)
    print("%s: %d writes in the ledger, %d additive (port-id rows, free space), %d listed overwrite range(s) "
          "covering %d byte(s)" % (a.set, len(writes), nadd, len(listed), nbytes))
    if bad:
        for b in bad[:20]: print("FAIL " + b)
        return 1
    print("overwrites OK: every stock overwrite is listed with its reason")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Fold producer-tour CAPTURES of tick-measured frame data into the gouki frame-data DB
(games/vsav/frames/<char>.json). Measured supersedes the community wiki seed; a
measured-vs-wiki disagreement is RECORDED as a finding (never overwritten, never dropped).

  python3 tools/frames_fold.py --capture run1.json [--capture run2.json ...] [--db-dir games/vsav/frames] [--check]

CROSS-RUN VERIFICATION (the strong check): pass >=2 captures of the SAME character taken from
the fixture on separate runs. For each cell, runs that VOIDED are dropped (a failed read is not
a datum); the ok runs must AGREE -- then conf:"verified", n_runs = number of agreeing runs. If
the ok runs DISAGREE the cell is status:"error" (non-deterministic) with the run values recorded,
conf:"open" -- it is NOT a verified measurement. One capture -> conf:"single".

VALUE DISCIPLINE: a measured `t` is strictly an INTEGER (ticks / hp), or for a multi-hit `active`
a list of {start,len[,box_id]}. A non-numeric outcome is a STATUS, never a string in `t`:
  status "ok"           has an integer (or active-list) t
  status "void"         the reading crossed a round boundary / state load -- RETRYABLE, why set, t null
  status "unmeasurable" the move structurally has no such value -- NOT retryable, why set, t null
  status "error"        runs disagreed (non-deterministic) -- runs recorded, t null
A capture cell whose `t` is a non-integer string is REJECTED (exit 2) -- use a status instead.
"""
import argparse, json, re, sys
from pathlib import Path

def key_tuple(k):
    return (k.get("game"), k.get("character_id"), (k.get("button") or "").upper(),
            k.get("stance"), k.get("variant",""), k.get("interaction"), k.get("spacing"), k.get("defender_id"))

def as_int(v):
    if isinstance(v, bool): return None
    if isinstance(v, int): return v
    if isinstance(v, str):
        m = re.fullmatch(r"\s*([+-]?\d+)\s*", v); return int(m.group(1)) if m else None
    return None

def valid_measured_t(field, t):
    if isinstance(t, bool): return False
    if isinstance(t, int): return True
    if field == "active" and isinstance(t, list):   # multi-hit windows
        return all(isinstance(w, dict) and isinstance(w.get("start"), int) and isinstance(w.get("len"), int) for w in t)
    return False

def merge_field(field, run_cells):
    """run_cells: the capture cell dict for this field from each run that HAD it. -> merged cell (no cross/repro yet)."""
    oks   = [c for c in run_cells if c.get("status","ok") == "ok"]
    unm   = [c for c in run_cells if c.get("status") == "unmeasurable"]
    voids = [c for c in run_cells if c.get("status") == "void"]
    if oks:
        for c in oks:
            if not valid_measured_t(field, c.get("t")):
                return {"_reject": "cell %s: measured t must be an integer (or active-list), got %r -- use a status" % (field, c.get("t"))}
        ts = [c["t"] for c in oks]
        if all(t == ts[0] for t in ts):
            n = len(oks)
            return {"status": "ok", "t": ts[0], "n_runs": n, "conf": "verified" if n >= 2 else "single"}
        return {"status": "error", "t": None, "why": "non-deterministic across runs", "runs": ts, "conf": "open", "n_runs": len(oks)}
    if unm:  return {"status": "unmeasurable", "t": None, "why": unm[0].get("why", "no such value for this move"), "conf": "open"}
    return       {"status": "void", "t": None, "why": (voids[0].get("void_why") if voids else "no reading"), "conf": "open"}

def load_captures(paths):
    by_char = {}
    for p in paths:
        cap = json.load(open(p))
        # a measurement against an unverified build is not a measurement (build-port --verify must have said ok)
        if (cap.get("build") or {}).get("verify") != "ok":
            print("frames_fold: capture %s was not taken against a --verify'd build (build.verify != 'ok'); refusing" % p); sys.exit(2)
        by_char.setdefault(cap["character"], []).append(cap)
    return by_char

def fold(paths, dbdir, check):
    by_char = load_captures(paths)
    total_measured=total_agree=total_disagree=total_void=total_err=total_nomatch=0; findings=[]
    changed_files=[]
    for char, caps in by_char.items():
        dbf = Path(dbdir) / (char.lower().replace(" ", "-") + ".json")
        if not dbf.is_file():
            print("frames_fold: no DB file %s (run frames_import first); SKIP" % dbf); sys.exit(77)
        db = json.load(open(dbf)); idx = {key_tuple(r["key"]): r for r in db["rows"]}
        build = caps[0].get("build"); tool = caps[0].get("tool", "(tour)")
        # gather per-row-per-field run cells across captures
        rows = {}
        for cap in caps:
            for cr in cap["rows"]:
                kt = key_tuple(cr["key"])
                slot = rows.setdefault(kt, {"key": cr["key"], "repro": cr.get("repro"), "fields": {}})
                for f, cell in cr["cells"].items():
                    slot["fields"].setdefault(f, []).append(cell)
        for kt, slot in rows.items():
            r = idx.get(kt)
            if r is None:
                total_nomatch += 1; findings.append("no DB row for %s (measured but not seeded)" % slot["key"]); continue
            r["_prov"] = {"tool": tool, "src": "measured", "repro": slot["repro"], "build": build, "runs": len(caps),
                          "note": "measured by nb.tour tick_derive (%d run(s) merged); supersedes the wiki seed" % len(caps)}
            for f, run_cells in slot["fields"].items():
                merged = merge_field(f, run_cells)
                if "_reject" in merged: print("frames_fold: " + merged["_reject"]); sys.exit(2)
                ex = r["cells"].get(f, {}); wiki_v = (((ex.get("cross") or {}).get("wiki") or {}).get("v"))
                nc = {"status": merged["status"], "t": merged.get("t"), "unit": ex.get("unit", "tick"),
                      "instrument": "tick_derive", "src": "measured", "conf": merged["conf"],
                      "cross": {"wiki": {"v": wiki_v, "agree": None}, "phobos": {"v": None, "agree": None}},
                      "repro": slot["repro"], "build": build, "n_runs": merged.get("n_runs", len(caps))}
                for extra in ("why", "runs"):
                    if extra in merged: nc[extra] = merged[extra]
                st = merged["status"]
                if st == "ok":
                    total_measured += 1
                    mi, wi = as_int(nc["t"]), as_int(wiki_v)
                    if mi is not None and wi is not None:
                        nc["cross"]["wiki"]["agree"] = (mi == wi)
                        if mi == wi: total_agree += 1
                        else: total_disagree += 1; findings.append("DISAGREE %s %s %s: measured %s vs wiki %s" % (char, slot["key"].get("button"), f, nc["t"], wiki_v))
                elif st == "void": total_void += 1
                elif st == "error": total_err += 1; findings.append("NON-DETERMINISTIC %s %s %s: runs %s" % (char, slot["key"].get("button"), f, merged.get("runs")))
                r["cells"][f] = nc
        fresh = json.dumps(db, sort_keys=True, indent=0)
        if check:
            if json.dumps(json.load(open(dbf)), sort_keys=True, indent=0) != fresh:
                print("frames_fold --check: %s is not the result of folding the capture(s)" % dbf); sys.exit(1)
        else:
            json.dump(db, open(dbf, "w"), sort_keys=True, indent=0); changed_files.append(str(dbf))
    if check:
        print("frames_fold ok -- %d measured cells consistent with capture(s)" % total_measured); return
    print("folded %d capture(s) -> %s" % (len(paths), ", ".join(changed_files)))
    print("  measured=%d (agree=%d, DISAGREE=%d), void=%d, non-deterministic=%d, no-DB-row=%d"
          % (total_measured, total_agree, total_disagree, total_void, total_err, total_nomatch))
    for f in findings: print("  -", f)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture", action="append", required=True, help="capture JSON; repeat for cross-run verification")
    ap.add_argument("--db-dir", default="games/vsav/frames"); ap.add_argument("--check", action="store_true")
    a = ap.parse_args(); fold(a.capture, a.db_dir, a.check)

if __name__ == "__main__": main()

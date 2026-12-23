#!/usr/bin/env python3
"""Drive the live observation layer headless, and regress it against games/vsav/frame-data-measured.json.

    python3 tools/observe_run.py --run --chars demitri,morrigan,felicia [--kinds ground,air] [--name base]
            [--jobs 2] [--sabotage speed|hook] [--timeout 1800]
        -> .cache/observe/<name>/<scenario id>.jsonl, one stream per scenario
    python3 tools/observe_run.py --regress [--name base] [--sabotage-derive]
        -> derive every stream (cps2/observe/facts.py) and compare cell by cell with the measured row.
           Exit 1 on any mismatch, on any VOID / refused stream, or on zero streams.
    python3 tools/observe_run.py --void-check --name <sabotaged run>
        -> exit 0 only if EVERY stream in the run is refused as VOID (the guards' fail-once proof)

SCENARIOS come from the measured rows themselves (one per row of frame-data-measured.json): character, button,
stance, variant, and the leg distance the census used -- 20 (point blank, settled by the push boxes) for a close /
one-animation / crouching row, the farmin distance named in the row's distance_rule for a far row. Each ground
scenario records frame-data.lua's four measuring legs (whiff, hit, blocks, blockc); the validation-only legs
(whiffj, hitj, blockj, again) are not replayed, so the `validation` block is not regressed.

THE EMULATOR. nbneo-rr's GUI binary, run headless (xvfb-run, DISPLAY/I3SOCK/SWAYSOCK unset) from its root, with a
COPY of ~/.config/nbneo/nbneo.conf in the run directory (never the real config), at most --jobs (<= 2) instances,
each killed only through its own process (timeout), never by name. The probe is probes/nbneo/observe-run.lua; this
repo's probes/nbneo is passed as PROBE_DIR. The sha256 of the ROM zip is passed in for the stream header.

--sabotage-derive adds 1 to the first compared startup: the regression must then fail (exit 1). Stdlib only.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.observe import facts, stream  # noqa: E402

MEASURED = ROOT / "games" / "vsav" / "frame-data-measured.json"
CACHE = ROOT / ".cache" / "observe"
PROBE = ROOT / "probes" / "nbneo" / "observe-run.lua"
NBNEO = Path(os.environ.get("NBNEO_ROOT", Path.home() / "dev" / "anita" / "nbneo-rr"))
ROM_DIR = Path(os.environ.get("NBNEO_ROM_DIR", Path.home() / "ROMs"))
CONF = Path.home() / ".config" / "nbneo" / "nbneo.conf"
PB = 20


def scenario_id(r):
    return "%s-%s-%s-%s" % (r["slug"], r["button"].lower(), r["stance"], r["variant"])


def scenarios(chars, kinds):
    rows = json.loads(MEASURED.read_text())["rows"]
    out = []
    for r in rows:
        if chars and r["slug"] not in chars:
            continue
        if r["kind"] not in kinds:
            continue
        sc = {"id": scenario_id(r), "kind": r["kind"], "slug": r["slug"], "btn": r["button"].lower()}
        if r["kind"] == "ground":
            d = PB
            if r["variant"] == "far":
                m = re.search(r"\((\d+),", r.get("distance_rule") or "")
                if not m:
                    raise SystemExit("observe_run: far row %s names no farmin distance" % sc["id"])
                d = int(m.group(1))
            sc.update(stance=r["stance"], variant=r["variant"], d=d)
        else:
            sc.update(jump=r["variant"])
        out.append(sc)
    return out


def lua_literal(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, list):
        return "{ " + ", ".join(lua_literal(x) for x in v) + " }"
    if isinstance(v, dict):
        return "{ " + ", ".join("%s = %s" % (k, lua_literal(x)) for k, x in v.items()) + " }"
    if v is None:
        return "nil"
    raise TypeError(type(v))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(args):
    chars = [c for c in (args.chars or "").split(",") if c]
    kinds = args.kinds.split(",")
    scs = scenarios(chars, kinds)
    if not scs:
        print("observe_run: no scenarios for chars=%s kinds=%s" % (chars, kinds))
        return 1
    out = CACHE / args.name
    out.mkdir(parents=True, exist_ok=True)
    conf = out / "nbneo.conf"
    shutil.copyfile(CONF, conf)
    jobs = max(1, min(2, args.jobs))
    chunks = [scs[i::jobs] for i in range(jobs)]
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "I3SOCK", "SWAYSOCK")}
    env.update(OBSERVE_OUT=str(out), PROBE_DIR=str(PROBE.parent))
    zipf = ROM_DIR / "vsavj.zip"
    if zipf.exists():
        env["OBSERVE_ROM_SHA256"] = sha256(zipf)
    if args.sabotage:
        env["OBSERVE_SABOTAGE"] = args.sabotage
    procs = []
    for i, chunk in enumerate(chunks):
        if not chunk:
            continue
        scf = out / ("scenarios-%d.lua" % i)
        scf.write_text("return {\n" + "".join("  %s,\n" % lua_literal(s) for s in chunk) + "}\n")
        log = open(out / ("run-%d.log" % i), "w")
        cmd = ["timeout", str(args.timeout), "xvfb-run", "-a", "./build/nbneo-gui", "--set", "vsavj", "--rom-dir",
               str(ROM_DIR), "--config", str(conf), "--script", str(PROBE)]
        e = dict(env, OBSERVE_SCENARIOS=str(scf))
        procs.append((subprocess.Popen(cmd, cwd=NBNEO, env=e, stdout=log, stderr=subprocess.STDOUT), log, i))
        print("observe_run: started pid %d with %d scenario(s) -> %s" % (procs[-1][0].pid, len(chunk), out))
    rc = 0
    for p, log, i in procs:
        p.wait()
        log.close()
        text = (out / ("run-%d.log" % i)).read_text(errors="replace")
        lines = [l for l in text.splitlines() if l.startswith("obs| ")]
        errs = [l for l in lines if "SCRIPT ERROR" in l]
        print("observe_run: pid %d exit %d, %d stream line(s)%s" % (
            p.pid, p.returncode, sum(1 for l in lines if l.startswith("obs| stream ")),
            "" if not errs else " -- " + errs[0]))
        if p.returncode != 0 or errs or not any(l == "obs| done" for l in lines):
            rc = 1
    return rc


def regress(args):
    d = CACHE / args.name
    files = sorted(d.glob("*.jsonl"))
    rows = {scenario_id(r): r for r in json.loads(MEASURED.read_text())["rows"]}
    if not files:
        print("observe_run: no streams under %s" % d)
        return 1
    n_rows = n_cells = n_absent = 0
    mism, refused = [], []
    per_char = {}
    first = True
    for f in files:
        try:
            s = stream.read(f)
        except stream.Refused as e:
            refused.append(str(e))
            continue
        ref = rows.get(s.run)
        if ref is None:
            refused.append("%s: no measured row %s" % (f.name, s.run))
            continue
        if ref["kind"] == "ground":
            got, cells = facts.ground_row(s), facts.GROUND_CELLS
        else:
            got, cells = facts.air_row(s), facts.AIR_CELLS
        if args.sabotage_derive and first and got.get("startup") is not None:
            got["startup"] += 1
            first = False
        n_rows += 1
        c = per_char.setdefault(ref["slug"], {"ground": 0, "air": 0, "cells": 0, "mismatch": 0})
        c[ref["kind"]] += 1
        for name in cells:
            n_cells += 1
            c["cells"] += 1
            a, b = facts.cell(got, name), facts.cell(ref, name)
            if a is None and b is None:
                n_absent += 1
            if a != b:
                c["mismatch"] += 1
                mism.append((s.run, name, a, b))
    for slug, c in sorted(per_char.items()):
        print("observe_run: %-10s ground %2d air %2d  cells %4d  mismatches %d"
              % (slug, c["ground"], c["air"], c["cells"], c["mismatch"]))
    for m in mism:
        print("MISMATCH %s %s: observed %r, frame-data-measured.json %r" % m)
    for r in refused:
        print("REFUSED %s" % r)
    print("observe_run regress: %d stream(s), %d row(s), %d cell(s) (%d of them ABSENT on both sides), "
          "%d mismatch(es), %d refused" % (len(files), n_rows, n_cells, n_absent, len(mism), len(refused)))
    ok = n_rows > 0 and not mism and not refused
    print("observe_run regress %s" % ("ok" if ok else "FAIL"))
    return 0 if ok else 1


def void_check(args):
    files = sorted((CACHE / args.name).glob("*.jsonl"))
    if not files:
        print("observe_run: no streams under %s" % (CACHE / args.name))
        return 1
    bad = 0
    for f in files:
        try:
            stream.read(f)
            print("NOT REFUSED %s -- a sabotaged stream read as valid" % f.name)
            bad += 1
        except stream.Refused as e:
            print("refused %s" % e)
    print("observe_run void-check: %d of %d stream(s) refused" % (len(files) - bad, len(files)))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--run", action="store_true")
    g.add_argument("--regress", action="store_true")
    g.add_argument("--void-check", action="store_true")
    ap.add_argument("--chars")
    ap.add_argument("--kinds", default="ground,air")
    ap.add_argument("--name", default="base")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--sabotage", choices=("speed", "hook"))
    ap.add_argument("--sabotage-derive", action="store_true")
    a = ap.parse_args()
    if a.run:
        return run(a)
    if a.regress:
        return regress(a)
    return void_check(a)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Play-check harness for a VSAV hack build: do the ported characters play, do AE 1.5's features work, do stock
characters still play? Drives probes/nbneo/merged-play-check.lua (and crash-capture.lua) in nbneo, one check per run.

    python3 tools/merged_play_check.py --zip <merged.zip> --set vsavjx               # the merged build, loaded as vsavjx
    python3 tools/merged_play_check.py --zip ~/ROMs/vsavjx.zip --set vsavjx --ports 0x13,0x15,0x18 --checks ports,stock
    python3 tools/merged_play_check.py --zip ~/ROMs/"VSAVAE v1.5.zip" --set vsavae15 --checks ae-select,ae-screens,toremo
    python3 tools/merged_play_check.py --rom-dir <dir> --set vsavjxae15 ...          # a ROM dir used as it is
    python3 tools/merged_play_check.py ... --sabotage idle --must-fail               # a run that MUST fail
    python3 tools/merged_play_check.py --selftest                                    # no ROMs, no emulator
    MPC_SELFTEST_SABOTAGE=1 python3 tools/merged_play_check.py --selftest            # must FAIL (exit 1)

Checks (--checks, comma list; default all eight):
  ports       each id in --ports: select (poke CHAR_ID, or --port-route css: walk the select cursor), confirm, play
              --frames frames at NORMAL game speed with a motion plan for P1 and random attacks for P2. PASS per id =
              CHAR_ID right at init and at the end, P1 took a hit, P1 dealt a hit, P1 did a special (+0x06 in
              0x0E/0x10/0x12), no fault stub and no hang. Saves a round-start state per id for `fuzz`.
  fuzz        crash-capture.lua from each port's round-start state with PROBE_INPUT=random:<seed> for each
              --fuzz-seeds seed, --fuzz-frames frames. PASS = NOCRASH. Needs `ports` in the same run.
  stock       the `ports` check over --stock ids (default the 15 stock characters), route --stock-route (css).
  ae-select   Oboro (COIN MODE set to value 0 "OBORO MODE" in the service menu; Bishamon + Down; LP) gives +0x382
              0x18, and Dark Gallon (Gallon + Up; LP) gives 0x12, read after the confirm.
  ae-screens  the version screen's text contains --version-text and its dominant colour is --title-colour.
  toremo      0xFF80A4 = 1 at boot; LIVES set to value 0 ("TOREMO") in the service menu gives 0xFF80A4 = 0 after
              save+reboot; in a match the clock never falls, P2's health comes back after hits, P1's meter is 99.
  gallery     screenshots for an EYE check of colours: each --gallery-ids character on its VS screen and after up to
              four effect-type-4 palette picks (on_exec 0x05F136 / 0x05F1B6). PASS = loaded with no fault; the
              colours themselves are not judged automatically.
  dogs        Bishamon on Abaraya (stage 0x0A poked into 0xFF8101): the normal dog palette of --dogs-expect (stock =
              vsavj's 0x3A04A0, ae = AE 1.5's 0x3A03AC) must reach palette RAM (| 0xF000 per word, the stage copier
              0x01C3AA) and the other one must not.

Sabotage (each makes a named check FAIL; pair with --must-fail): idle (P1 presses nothing in ports/stock: dealt-hit
and special FAIL), fault (an ILLEGAL is jumped to 120 frames into each port's play: no-fault FAILS), coin-keep (the
Oboro route without OBORO MODE: oboro FAILS), toremo-skip (TOREMO left off: timer, health and meter FAIL).

Exit 0 = every result PASS (or, with --must-fail, at least one FAIL); 1 = otherwise; 2 = setup problem.
Screenshots (PNG via cps2/png.py), states and the raw probe lines land in --out (default .cache/merged-play-check/
<set>, git-ignored). nbneo runs with a SCRATCH copy of its config, at most --jobs (<= 2) instances at once.
Not in check_all: it needs ROMs and an emulator. Wiki: "Merged-Build Play-Check Harness".
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.png import encode_png_rgb  # noqa: E402

PROBE = ROOT / "probes" / "nbneo" / "merged-play-check.lua"
CRASH = ROOT / "probes" / "nbneo" / "crash-capture.lua"
CHECKS = ["ports", "fuzz", "stock", "ae-select", "ae-screens", "toremo", "gallery", "dogs"]
LUA_CHECK = {"ports": "play", "stock": "play", "ae-select": "ae-select", "ae-screens": "ae-screens", "toremo": "toremo",
             "gallery": "gallery", "dogs": "dogs"}
GALLERY = "0x1A,0x1E,0x1D,0x12,0x18,0x03,0x05,0x00"   # the ports, Dark Gallon, Oboro, Victor, Morrigan, Bulleta
# Abaraya's normal dog palette, 22 bytes, data view [ROM]: vsavj's own at 0x3A04A0 and AE 1.5's recolour at 0x3A03AC
# (games/vsavae15/changes.json "doggo-palettes"; the merged build holds AE's out, so it must show vsavj's)
DOGS = {"stock": ("0x3A04A0:22", "00000222044401110222033304440555066607770420"),
        "ae": ("0x3A03AC:22", "04330643085309630B740D850EA70FB80FC90EC60642")}
MERGED_PORTS = "0x1A,0x1E,0x1D"          # Donovan, Pyron, Huitzil in vsavjxae15 (wiki: the merged-build tiddler)
STOCK = "0x00,0x01,0x02,0x03,0x04,0x05,0x06,0x07,0x08,0x09,0x0A,0x0C,0x0D,0x0E,0x0F"
SABOTAGE = {"idle": ("ports", "stock"), "fault": ("ports",), "coin-keep": ("ae-select",), "toremo-skip": ("toremo",)}
RESULT = re.compile(r"^CHECK (\S+) (.+?) (PASS|FAIL) (.*)$")


# ---- pure helpers (exercised by --selftest) ---------------------------------------------------------------------------
def parse_lines(text, prefix="mpc| "):
    """The probe's lines without the prefix, in order."""
    return [l[len(prefix):] for l in text.splitlines() if l.startswith(prefix)]


def parse_results(lines):
    """(item, ok, evidence) per CHECK line, and whether the run reached DONE."""
    out, done = [], False
    for l in lines:
        m = RESULT.match(l)
        if m:
            out.append((m.group(2), m.group(3) == "PASS", m.group(4)))
        elif l.startswith("DONE "):
            done = True
    return out, done


def ppm_to_png(path):
    """A binary P6 PPM (written by lib/play-check.lua M.shot) -> PNG beside it; the PPM is removed."""
    data = Path(path).read_bytes()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
    if not m:
        raise ValueError("%s: not a binary P6 PPM" % path)
    w, h = int(m.group(1)), int(m.group(2))
    rgb = data[m.end():]
    if len(rgb) != w * h * 3:
        raise ValueError("%s: %d pixel bytes, expected %d" % (path, len(rgb), w * h * 3))
    png = Path(path).with_suffix(".png")
    png.write_bytes(encode_png_rgb(w, h, rgb))
    Path(path).unlink()
    return png


def verdict(results, must_fail):
    """0 when every result passed (or, under must_fail, when at least one failed and the run produced results)."""
    if not results:
        return 1
    failed = any(not ok for _, _, ok, _ in results)
    if must_fail:
        return 0 if failed else 1
    return 1 if failed else 0


def ids(text):
    return [int(x, 0) for x in text.split(",") if x.strip()]


# ---- running nbneo ------------------------------------------------------------------------------------------------------
class Runner:
    def __init__(self, a, romdir, cfg, out):
        self.a, self.romdir, self.cfg, self.out = a, romdir, cfg, out
        self.nbneo = Path(a.nbneo).expanduser()

    def nb(self, script, env_extra, log_name):
        env = dict(os.environ)
        for k in ("DISPLAY", "I3SOCK", "SWAYSOCK"):
            env.pop(k, None)
        env.update(env_extra)
        cmd = ["xvfb-run", "-a", str(self.nbneo / "build" / "nbneo-gui"), "--exit-on-script-error",
               "--config", str(self.cfg), "--set", self.a.set, "--rom-dir", str(self.romdir), "--script", str(script)]
        try:
            p = subprocess.run(cmd, cwd=self.nbneo, env=env, capture_output=True, text=True, timeout=self.a.timeout)
            text, rc = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired as e:
            text = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            text += "\nTIMEOUT after %ds" % self.a.timeout
            rc = 124
        keep = [l for l in text.splitlines() if l.startswith(("mpc| ", "crash| ")) or "script:" in l or "TIMEOUT" in l]
        (self.out / log_name).write_text("\n".join(keep) + "\n")
        return text, rc

    def probe(self, check, env_extra):
        env = dict(env_extra, PROBE_CHECK=LUA_CHECK[check], PROBE_OUT=str(self.out / check),
                   PROBE_DIR=str(PROBE.parent))
        (self.out / check).mkdir(parents=True, exist_ok=True)
        text, rc = self.nb(PROBE, env, "%s.log" % check)
        lines = parse_lines(text)
        results, done = parse_results(lines)
        rows = [(check, item, ok, ev) for item, ok, ev in results]
        if not done:
            err = next((l for l in text.splitlines() if "script:" in l or "TIMEOUT" in l), "no DONE line (rc %d)" % rc)
            rows.append((check, "run", False, "the probe did not finish: " + err.strip()))
        for ppm in sorted((self.out / check).glob("*.ppm")):
            ppm_to_png(ppm)
        return rows

    def fuzz(self, port_ids):
        rows = []
        crash_out = self.out / "fuzz"
        crash_out.mkdir(parents=True, exist_ok=True)
        jobs = []
        for pid in port_ids:
            state = self.out / "ports" / ("roundstart-%02X.nbs" % pid)
            for seed in ids(self.a.fuzz_seeds):
                jobs.append((pid, seed, state))

        def one(job):
            pid, seed, state = job
            item = "%02X random:%d" % (pid, seed)
            if not state.exists():
                return ("fuzz", item, False, "no round-start state %s (the ports check did not reach a match)" % state.name)
            name = "%02X-seed%d" % (pid, seed)
            env = dict(PROBE_FIXTURE=str(state), PROBE_INPUT="random:%d" % seed, PROBE_FRAMES=str(self.a.fuzz_frames),
                       PROBE_OUT=str(crash_out), PROBE_NAME=name, PROBE_ROM_DIR=str(self.romdir),
                       PROBE_DIR=str(CRASH.parent))
            text, rc = self.nb(CRASH, env, "fuzz-%s.log" % name)
            lines = parse_lines(text, "crash| ")
            nocrash = next((l for l in lines if l.startswith("NOCRASH")), None)
            cap = next((l for l in lines if l.startswith("CAPTURED ")), None)
            if nocrash:
                return ("fuzz", item, True, nocrash)
            if cap:
                d = Path(cap.split(" ", 1)[1].strip())
                ev = "CAPTURED %s" % d
                try:
                    doc = json.loads((d / "capture.json").read_text())
                    f = doc.get("fault") or {}
                    xf = doc.get("exception_frame") or {}
                    ev = "%s %s at frame %s, stacked pc %s; %s" % (doc.get("trigger"), f.get("name", ""), doc.get("frame"),
                                                                  xf.get("pc", "?") if isinstance(xf, dict) else "?", d)
                except (OSError, ValueError):
                    pass
                return ("fuzz", item, False, ev)
            err = next((l for l in lines if l.startswith("SCRIPT ERROR")), "no NOCRASH/CAPTURED line (rc %d)" % rc)
            return ("fuzz", item, False, err)

        with ThreadPoolExecutor(max_workers=self.a.jobs) as ex:
            rows.extend(ex.map(one, jobs))
        return rows


def selftest():
    """Exercise the parser, the verdict and the PNG conversion without ROMs; each must also be seen to FAIL."""
    bad = 0
    # MPC_SELFTEST_SABOTAGE=1 swaps in a verdict that always says OK: the selftest must then FAIL
    judge = (lambda rows, must_fail: 0) if os.environ.get("MPC_SELFTEST_SABOTAGE") == "1" else verdict

    def expect(name, cond):
        nonlocal bad
        print("%s %s" % ("ok  " if cond else "FAIL", name))
        bad += 0 if cond else 1

    text = "\n".join(["noise", "mpc| START check=play set=x",
                      "mpc| CHECK play 1A loaded PASS id 0x1A, poked +0x382: +0x382 at init 1A",
                      "mpc| CHECK play 1A special FAIL P1 entered a special sub-state 0 times: none",
                      "mpc| DONE check=play set=x 2 results, 1 FAIL"])
    res, done = parse_results(parse_lines(text))
    expect("parse: two results, DONE seen", len(res) == 2 and done)
    expect("parse: item and verdict", res[0][:2] == ("1A loaded", True) and res[1][:2] == ("1A special", False))
    rows = [("ports",) + r for r in res]
    expect("verdict: a FAIL fails the run", judge(rows, False) == 1)
    expect("verdict: the same FAIL satisfies --must-fail", judge(rows, True) == 0)
    expect("verdict: all PASS passes", judge([r for r in rows if r[2]], False) == 0)
    expect("verdict: all PASS does NOT satisfy --must-fail", judge([r for r in rows if r[2]], True) == 1)
    expect("verdict: no results is a failure", judge([], False) == 1)
    _, done2 = parse_results(parse_lines(text.replace("mpc| DONE", "mpc| xDONE")))
    expect("parse: a run without DONE is incomplete", not done2)
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.ppm"
        p.write_bytes(b"P6\n2 1\n255\n" + bytes([255, 0, 0, 0, 255, 0]))
        png = ppm_to_png(p)
        expect("ppm -> png", png.exists() and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and not p.exists())
        q = Path(d) / "short.ppm"
        q.write_bytes(b"P6\n2 2\n255\n" + bytes(6))
        try:
            ppm_to_png(q)
            expect("ppm: a short picture is refused", False)
        except ValueError:
            expect("ppm: a short picture is refused", True)
    lua = PROBE.read_text()
    for c in sorted(set(LUA_CHECK.values())):
        expect("probe handles PROBE_CHECK=%s" % c, ("CHECK == '%s'" % c) in lua)
    expect("probe library exists", (PROBE.parent / "lib" / "play-check.lua").exists() and CRASH.exists())
    expect("sabotage names map to known checks", all(set(v) <= set(CHECKS) for v in SABOTAGE.values()))
    print("selftest: %s" % ("all ok" if bad == 0 else "%d FAILED" % bad))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", default="vsavjx", help="nbneo set name the build is loaded as (default vsavjx)")
    ap.add_argument("--zip", help="the build's zip: linked into a scratch rom dir as <set>.zip beside --roms' parents")
    ap.add_argument("--rom-dir", help="a rom dir to use AS IT IS (instead of --zip)")
    ap.add_argument("--roms", default=str(Path.home() / "ROMs"), help="dir with vsav.zip, vsavj.zip, vsav2.zip (for --zip)")
    ap.add_argument("--nbneo", default=str(Path.home() / "dev" / "anita" / "nbneo-rr"))
    ap.add_argument("--config", default=str(Path.home() / ".config" / "nbneo" / "nbneo.conf"),
                    help="nbneo config to COPY into the scratch dir (the original is never passed to nbneo)")
    ap.add_argument("--checks", default=",".join(CHECKS))
    ap.add_argument("--ports", default=MERGED_PORTS, help="port CHAR_IDs (default %s; deployed vsavjx: 0x13,0x15,0x18)" % MERGED_PORTS)
    ap.add_argument("--port-route", choices=["poke", "css"], default="poke")
    ap.add_argument("--stock", default=STOCK)
    ap.add_argument("--stock-route", choices=["poke", "css"], default="css")
    ap.add_argument("--frames", type=int, default=1800, help="play frames per port (normal speed)")
    ap.add_argument("--stock-frames", type=int, default=1200)
    ap.add_argument("--fuzz-seeds", default="11,13,14")
    ap.add_argument("--fuzz-frames", type=int, default=1800)
    ap.add_argument("--version-text", default="VSAVAE v1.5")
    ap.add_argument("--title-colour", default="FF6622")
    ap.add_argument("--gallery-ids", default=GALLERY)
    ap.add_argument("--dogs-expect", choices=sorted(DOGS), default="stock",
                    help="whose dog colours the build must show (stock: the merged build; ae: AE 1.5 itself)")
    ap.add_argument("--sabotage", choices=sorted(SABOTAGE))
    ap.add_argument("--must-fail", action="store_true", help="exit 0 only if some result FAILS (for sabotage runs)")
    ap.add_argument("--out", help="output dir (default .cache/merged-play-check/<set>)")
    ap.add_argument("--jobs", type=int, default=1, choices=[1, 2], help="nbneo instances at once (at most 2)")
    ap.add_argument("--timeout", type=int, default=1200, help="seconds per nbneo run")
    ap.add_argument("--selftest", action="store_true", help="test the harness itself; needs no ROMs or emulator")
    a = ap.parse_args()
    if a.selftest:
        return selftest()

    checks = [c for c in a.checks.split(",") if c]
    unknown = [c for c in checks if c not in CHECKS]
    if unknown:
        print("SETUP: unknown check(s) %s; known: %s" % (", ".join(unknown), ", ".join(CHECKS)))
        return 2
    if "fuzz" in checks and "ports" not in checks:
        print("SETUP: fuzz starts from the round-start states the ports check saves; add ports")
        return 2
    nbneo = Path(a.nbneo).expanduser()
    if not (nbneo / "build" / "nbneo-gui").exists():
        print("SETUP: no nbneo-gui under %s" % nbneo)
        return 2
    if shutil.which("xvfb-run") is None:
        print("SETUP: xvfb-run not on PATH")
        return 2
    scratch = Path(tempfile.mkdtemp(prefix="merged-play-check-"))
    if a.rom_dir:
        romdir = Path(a.rom_dir).expanduser()
        if not (romdir / ("%s.zip" % a.set)).exists():
            print("SETUP: %s has no %s.zip" % (romdir, a.set))
            return 2
    elif a.zip:
        z = Path(a.zip).expanduser()
        if not z.exists():
            print("SETUP: no zip %s" % z)
            return 2
        romdir = scratch / "roms"
        romdir.mkdir()
        roms = Path(a.roms).expanduser()
        for n in ("vsav", "vsavj", "vsav2"):
            src = roms / ("%s.zip" % n)
            if src.exists() and n != a.set:
                (romdir / src.name).symlink_to(src.resolve())
        (romdir / ("%s.zip" % a.set)).symlink_to(z.resolve())
    else:
        print("SETUP: give --zip or --rom-dir")
        return 2
    cfg = scratch / "nbneo.conf"
    src_cfg = Path(a.config).expanduser()
    text = src_cfg.read_text() if src_cfg.exists() else "version = 1\n"
    text = re.sub(r"(?m)^speed = .*$", "speed = 50", text)   # emulator pacing only (nb.step ignores it)
    cfg.write_text(text if re.search(r"(?m)^speed = ", text) else text + "speed = 50\n")
    out = Path(a.out).expanduser() if a.out else ROOT / ".cache" / "merged-play-check" / a.set
    out.mkdir(parents=True, exist_ok=True)

    sab = {}
    if a.sabotage:
        for c in SABOTAGE[a.sabotage]:
            if c in checks:
                sab[c] = a.sabotage
        if not sab:
            print("SETUP: --sabotage %s touches %s, none of which is in --checks" % (a.sabotage, "/".join(SABOTAGE[a.sabotage])))
            return 2

    def env_for(c):
        e = {}
        if c in ("ports", "stock"):
            e.update(PROBE_IDS=a.ports if c == "ports" else a.stock,
                     PROBE_ROUTE=a.port_route if c == "ports" else a.stock_route,
                     PROBE_FRAMES=str(a.frames if c == "ports" else a.stock_frames))
            if c == "ports":
                e["PROBE_SAVE"] = "1"
            if sab.get(c) in ("idle", "fault"):
                e["PROBE_SABOTAGE"] = sab[c]
        if c == "ae-select" and sab.get(c) == "coin-keep":
            e["PROBE_COIN"] = "keep"
        if c == "ae-screens":
            e.update(PROBE_VERSION_TEXT=a.version_text, PROBE_TITLE_COLOUR=a.title_colour)
        if c == "gallery":
            e["PROBE_IDS"] = a.gallery_ids
        if c == "dogs":
            e.update(PROBE_DOG=DOGS[a.dogs_expect][0], PROBE_DOG_ABSENT=DOGS[a.dogs_expect][1])
        if c == "toremo" and sab.get(c) == "toremo-skip":
            e["PROBE_ROUTE"] = "skip"
        return e

    r = Runner(a, romdir, cfg, out)
    print("merged play check: set %s, rom dir %s, checks %s%s -> %s" % (a.set, romdir, ",".join(checks),
          (", SABOTAGE " + a.sabotage) if a.sabotage else "", out))
    rows = []
    first = [c for c in checks if c != "fuzz"]
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for got in ex.map(lambda c: r.probe(c, env_for(c)), first):
            rows.extend(got)
    if "fuzz" in checks:
        rows.extend(r.fuzz(ids(a.ports)))
    shutil.rmtree(scratch, ignore_errors=True)

    width = max(len("%s %s" % (c, i)) for c, i, _, _ in rows) if rows else 10
    for c, item, ok, ev in rows:
        print("%-*s  %s  %s" % (width, "%s %s" % (c, item), "PASS" if ok else "FAIL", ev))
    nfail = sum(1 for row in rows if not row[2])
    rc = verdict(rows, a.must_fail)
    print("%d results, %d FAIL%s -> %s" % (len(rows), nfail, " (--must-fail)" if a.must_fail else "",
                                            "OK" if rc == 0 else "NOT OK"))
    print("evidence: %s (screenshots *.png, probe logs *.log, states *.nbs)" % out)
    return rc


if __name__ == "__main__":
    sys.exit(main())

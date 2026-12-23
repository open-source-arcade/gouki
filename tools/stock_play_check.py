#!/usr/bin/env python3
"""Stock-play check: does a VSAV ROM hack play the SAME GAME as vsavj for stock characters?

Runs probes/nbneo/vsavjx-gameplay-ticks.lua in nbneo twice per leg -- RECORD on vsavj, COMPARE on the hack -- and
compares the whole of work RAM once per GAME TICK (ticks aligned by index, not by emulator frame), excluding only the
dead supervisor stack below the live SSP. It also compares which drawn frame every tick began in (a lag frame is a
gameplay-timing shift even when the state matches) and, separately, the drawn picture's CRC per frame.

    python3 tools/stock_play_check.py --zip <hack.zip>                    # all legs, set vsavjx
    python3 tools/stock_play_check.py --zip <hack.zip> --legs match-normal
    python3 tools/stock_play_check.py --zip <hack.zip> --sabotage poke    # must FAIL (exit 1) on P1+011 at tick 61

Legs (each must pass):
  match-normal  vsavj_p1_morrigan fixture, game speed forced to NORMAL (one tick per frame), 6000 frames of a
                seeded P1-aggressive plan with both players' life set low (KOs and refills)
  match-turbo   the same at the fixture's own game speed: menu speed 5 (vsavj's factory default, Japan row
                0x002379) = frameskip pattern 6, two ticks in some frames -- the tightest CPU budget
  boot          power-on with no state: boot, title, the attract intro and demo matches, 12000 frames

Exit 0 = every leg identical. 1 = a leg differs: the first differing tick, its address, and the writer PCs on both
builds (a second run with a write watch on that address). 2 = setup problem (no nbneo, no ROMs, no zip).

Needs nbneo (~/dev/anita/nbneo-rr/build/nbneo-gui), xvfb-run, and vsav.zip / vsavj.zip / vsav2.zip in --roms. nbneo
runs with a SCRATCH copy of its config (`--config`), never ~/.config/nbneo/nbneo.conf, one instance at a time.
Not in check_all: it needs ROMs and an emulator. An informational spot check, not a gate.
Wiki: "vsavjx + AE 1.5 -- The Merged Build (vsavjxae15)", section 8 (informational, not a gate: user decision 2026-10-05).
"""
import argparse, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROBE = ROOT / "probes" / "nbneo" / "vsavjx-gameplay-ticks.lua"
LEGS = {
    "match-normal": dict(PROBE_SPEED="normal", PROBE_SETUP="lowlife", PROBE_PLAN="aggro", PROBE_FRAMES="6000"),
    "match-turbo":  dict(PROBE_SPEED="fixture", PROBE_SETUP="lowlife", PROBE_PLAN="aggro", PROBE_FRAMES="6000"),
    "boot":         dict(PROBE_FIXTURE="none", PROBE_SPEED="fixture", PROBE_FRAMES="12000"),
}


def run_probe(nbneo, cfg, romdir, game, env_extra, timeout):
    env = dict(os.environ)
    for k in ("DISPLAY", "I3SOCK", "SWAYSOCK"):
        env.pop(k, None)
    env.update(env_extra)
    cmd = ["xvfb-run", "-a", str(nbneo / "build" / "nbneo-gui"), "--config", str(cfg), "--set", game,
           "--rom-dir", str(romdir), "--script", str(PROBE)]
    p = subprocess.run(cmd, cwd=nbneo, env=env, capture_output=True, text=True, timeout=timeout)
    return [l[4:] for l in (p.stdout + p.stderr).splitlines() if l.startswith("gt| ")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", required=True, help="the hack's zip (copied in as <set>.zip)")
    ap.add_argument("--set", default="vsavjx", help="nbneo set name the zip is loaded as (default vsavjx)")
    ap.add_argument("--roms", default=str(Path.home() / "ROMs"), help="dir with vsav.zip, vsavj.zip, vsav2.zip")
    ap.add_argument("--nbneo", default=str(Path.home() / "dev" / "anita" / "nbneo-rr"))
    ap.add_argument("--config", default=str(Path.home() / ".config" / "nbneo" / "nbneo.conf"),
                    help="nbneo config to COPY into the scratch dir (the original is never passed to nbneo)")
    ap.add_argument("--legs", default=",".join(LEGS), help="comma list of %s" % ", ".join(LEGS))
    ap.add_argument("--sabotage", choices=["poke"], help="poke P1 x_pos on the compare side: the check must fail")
    ap.add_argument("--seed", default="1")
    ap.add_argument("--keep", action="store_true", help="keep the scratch dir (records, screenshots)")
    ap.add_argument("--timeout", type=int, default=1800)
    a = ap.parse_args()

    nbneo = Path(a.nbneo).expanduser(); roms = Path(a.roms).expanduser(); z = Path(a.zip).expanduser()
    if not (nbneo / "build" / "nbneo-gui").exists():
        print("SETUP: no nbneo-gui under %s" % nbneo); return 2
    if not z.exists():
        print("SETUP: no zip %s" % z); return 2
    if shutil.which("xvfb-run") is None:
        print("SETUP: xvfb-run not on PATH"); return 2
    legs = [l for l in a.legs.split(",") if l]
    bad = [l for l in legs if l not in LEGS]
    if bad:
        print("SETUP: unknown leg(s) %s" % ", ".join(bad)); return 2

    scratch = Path(tempfile.mkdtemp(prefix="stock-play-"))
    romdir = scratch / "roms"; romdir.mkdir()
    for n in ("vsav", "vsavj", "vsav2"):
        src = roms / ("%s.zip" % n)
        if not src.exists():
            print("SETUP: %s missing" % src); return 2
        (romdir / src.name).symlink_to(src.resolve())
    (romdir / ("%s.zip" % a.set)).symlink_to(z.resolve())
    cfg = scratch / "nbneo.conf"
    text = Path(a.config).expanduser().read_text() if Path(a.config).expanduser().exists() else "version = 1\n"
    text = re.sub(r"(?m)^speed = .*$", "speed = 50", text)   # emulator pacing only; not the game's speed byte
    cfg.write_text(text if re.search(r"(?m)^speed = ", text) else text + "speed = 50\n")

    failed = []
    for leg in legs:
        env = dict(LEGS[leg], PROBE_SEED=a.seed, PROBE_OUT=str(scratch / ("rec-" + leg)))
        rec = run_probe(nbneo, cfg, romdir, "vsavj", dict(env, PROBE_MODE="record"), a.timeout)
        if not any(l.startswith("recorded ") for l in rec):
            print("[%s] SETUP: the vsavj record did not complete:\n  %s" % (leg, "\n  ".join(rec[-6:]))); return 2
        cmpenv = dict(env, PROBE_MODE="compare")
        if a.sabotage:
            cmpenv["PROBE_SABOTAGE"] = a.sabotage
        out = run_probe(nbneo, cfg, romdir, a.set, cmpenv, a.timeout)
        verdict = next((l for l in out if l.startswith(("GAMEPLAY IDENTICAL", "GAMEPLAY DIFFERS", "FAIL"))), None)
        print("[%s] %s" % (leg, verdict or "NO VERDICT"))
        for l in out:
            if l.startswith(("FIRST DIFFERENCE", "TICK/FRAME SHIFT", "PICTURE", "picture", "game speed", "coverage", "port-site",
                             "tick count")):
                print("    " + l)
        if not verdict or not verdict.startswith("GAMEPLAY IDENTICAL"):
            failed.append(leg)
            m = next((re.match(r"FIRST_ADDR ([0-9A-F]+) TICK (\d+)", l) for l in out if l.startswith("FIRST_ADDR")), None)
            if m:   # name the writer: re-run both sides with a write watch on the first differing byte
                addr, tick = m.group(1), int(m.group(2))
                wenv = dict(env, PROBE_MODE="record", PROBE_OUT=str(scratch / "watch"),
                            PROBE_WATCH="%s-%s,%d-%d" % (addr, addr, max(1, tick - 2), tick))
                for game in ("vsavj", a.set):
                    w = run_probe(nbneo, cfg, romdir, game, wenv, a.timeout)
                    ws = [l for l in w if l.startswith("  watch:")]
                    print("    writers of %s on %s, ticks %d..%d:" % (addr, game, max(1, tick - 2), tick))
                    for l in ws[-8:]:
                        print("      " + l.strip())
        for f in scratch.glob("*.bin"):
            f.unlink()
    if a.keep:
        print("scratch kept: %s" % scratch)
    else:
        shutil.rmtree(scratch)
    if failed:
        print("STOCK PLAY DIFFERS on %d of %d leg(s): %s" % (len(failed), len(legs), ", ".join(failed)))
        return 1
    print("STOCK PLAY IDENTICAL on %d leg(s): %s" % (len(legs), ", ".join(legs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

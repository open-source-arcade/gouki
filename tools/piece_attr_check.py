#!/usr/bin/env python3
"""Does the fourth byte of a VSAV sprite piece do what the draw handler says? Runs probes/nbneo/piece-attr.lua on the
15 character fixtures of nbneo-rr and judges every sprite word the game writes.

    python3 tools/piece_attr_check.py                      # exit 0 = every write matches the rule
    python3 tools/piece_attr_check.py --sabotage           # the "unused byte" claim: MUST be refuted (exit 0 = it was)

PASS prints one line per character with `bad 0`, then `piece-attr ok`. A run that writes nothing, or in which no piece
has a non-zero fourth byte, FAILS: it would prove nothing. The palette leg compares the palette RAM line a P1 piece
was drawn from with the ROM: line N of a character = its body palette's address + 0x20 * N.
Needs nbneo-rr built and ~/ROMs (--roms). Not in check_all: it needs an emulator. Wiki: "The Fourth Byte of a Piece".
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P1_BASE = 10     # [MEASURED here] every P1 piece is drawn from +0x0F = 10
ROM_DATA = b""
CHARS = ("anakaris aulbath bishamon bulleta demitri felicia gallon jedah leilei lilith morrigan qbee sasquatch victor "
         "zabel").split()


def run(name, a, tmp):
    env = dict(os.environ, SDL_AUDIODRIVER="dummy", NBNEO_AUDIO="off", NBNEO_RECORD_ON_ARRIVAL="1",
               PROBE_FRAMES=str(a.frames), PROBE_SEED=str(a.seed), PROBE_SABOTAGE="ctrl" if a.sabotage else "")
    nb = Path(a.nbneo).expanduser()
    cmd = ["xvfb-run", "-a", str(nb / "build/nbneo-gui"), "--set", "vsavj", "--rom-dir", str(Path(a.roms).expanduser()),
           "--config", str(tmp / (name + ".conf")), "--state-dir", str(tmp / name), "--exit-on-script-error",
           "--load-state", "fixtures/vsavj/vsavj_p1_%s.nbs" % name, "--script", str(ROOT / "probes/nbneo/piece-attr.lua")]
    try:
        p = subprocess.run(cmd, cwd=nb, env=env, capture_output=True, text=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        return name, "TIMEOUT"
    return name, "\n".join(x[7:] for x in (p.stdout + p.stderr).splitlines() if x.startswith("probe| "))


def palette_leg(out, bodies):
    """(lines compared, lines equal): palette RAM line 10 + N against ROM body palette + 0x20 * N, N = 0..3 (P1).
    RAM entry k = ROM word k + 1, low 12 bits (lib/cps2-pal.lua); a line mid-flash or faded simply does not match."""
    ram = {int(a): h for a, h in re.findall(r"^Q (\d+) ([0-9A-F]{64})$", out, re.M)}
    cid = int(re.search(r"^CHARS (\w\w)", out, re.M).group(1), 16)
    best = (0, 0, None)
    for button, addr in bodies.get(cid, []):
        eq = 0
        for n in range(4):
            words = ROM_DATA[addr + 0x20 * n:addr + 0x20 * n + 0x20]
            want = [((words[2 * i] << 8) | words[2 * i + 1]) & 0xFFF for i in range(1, 16)]
            got = [int(ram[P1_BASE + n][4 * i:4 * i + 4], 16) & 0xFFF for i in range(15)]
            eq += want == got
        best = max(best, (eq, 4, button), key=lambda x: x[0])
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nbneo", default="~/dev/anita/nbneo-rr"); ap.add_argument("--roms", default="~/ROMs")
    ap.add_argument("--frames", type=int, default=600); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=60); ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--sabotage", action="store_true"); ap.add_argument("--raw", action="store_true")
    a = ap.parse_args()
    fails = refuted = 0
    global ROM_DATA
    ROM_DATA = (ROOT / ".cache/vsav/program-data.bin").read_bytes()
    ids = {k: v["char_id"] for k, v in json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"].items()}
    bodies = {}
    for p in json.loads((ROOT / "games/vsav/palettes.json").read_text())["palettes"]:
        if p["kind"] == "body" and p["owner"] in ids:
            bodies.setdefault(ids[p["owner"]], []).append((p["button"], int(p["cpu_address"], 16)))
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as ex:
        for name, out in ex.map(lambda n: run(n, a, Path(t)), CHARS):
            m = re.search(r"SUM writes (\d+) ctrl_nonzero (\d+) offrom (\d+) bad (\d+) modes (\S*)", out)
            if a.raw: print(out)
            if not m:
                print("%-10s NO VERDICT %s" % (name, out[-300:])); fails += 1; continue
            w, nz, off, bad = map(int, m.groups()[:4])
            ok = w > 0 and bad == 0 and out.count('BAD pc') == 0 and (nz > 0 or a.sabotage)
            refuted += bad > 0; fails += not ok
            print("%-10s writes %6d  non-zero %6d  off-ROM %d  bad %d  modes %s%s"
                  % (name, w, nz, off, bad, m.group(5), "" if ok else "  <-- FAIL"))
            print("%-10s palette lines equal to ROM body + 0x20*N: %d of %d (colour set %s)" % ("", *palette_leg(out, bodies)))
    if a.sabotage:
        print("sabotage: the 'unused byte' reading is refuted on %d of %d characters" % (refuted, len(CHARS)))
        return 0 if refuted else 1
    print("piece-attr ok" if not fails else "piece-attr: %d character(s) FAILED" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""What VSAV's loose objects (shots, sparks, smoke, splinters) are drawn with: graphics page and colours of every animation record seen in play.

    python3 tools/vsav_object_art.py --observe --out DIR [--jobs 9]   # ~100 s, emulator: every special and one string of normals, all 15 characters
    python3 tools/vsav_object_art.py --write DIR                      # DIR's recordings -> games/vsav/object-art.json
    python3 tools/vsav_object_art.py --check [--sabotage]             # the pieces the game drew must be those the ROM list says

The recorder is probes/nbneo/object-art.lua: it reads the registers as the game writes each sprite. Two list formats are in use there [ROM 0x01AFBA]:
0 (single tiles sharing one attribute) and 2 (blocks of tiles); format 10 draws nothing, so no record of it can appear.
PER RECORD in the JSON: page, the colours of each palette line its pieces name (address of the ROM line whose 15 colours were in palette RAM, null = seen
only faded or flashing, no ROM line holds them), and `drawn`: a digest of the tiles as drawn, or what was wrong with the attributes (each must be the list's own, mirrored as a whole, on the line the object's mode makes of it).
PASS: `ok`, 0 differ, and lines without colours below 3%. --sabotage reads the ROM two bytes late: must fail.
"""
import argparse
import collections
import json
import os
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.sprites import CTRL_FLIP_X, CTRL_FLIP_Y, CTRL_LINE  # noqa: E402
from cps2.viewer.vsav_rom import Tables  # noqa: E402

OUT = ROOT / "games/vsav/object-art.json"
SLUGS = "anakaris aulbath bishamon bulleta demitri felicia gallon jedah leilei lilith morrigan qbee sasquatch victor zabel".split()
MIRROR = CTRL_FLIP_X | CTRL_FLIP_Y


def observe(a):
    nb, out = Path(a.nbneo).expanduser(), Path(a.out).resolve()
    jobs = [(s, {"PROBE_GUARD": "specials"}) for s in SLUGS] + [("jedah", {"PROBE_GUARD": "specials", "PROBE_WALL": "1"}), ("bulleta", {"PROBE_INPUT": "stand hk"}), ("anakaris", {"PROBE_GUARD": "jumps", "PROBE_INPUT": "jump-special", "PROBE_MOVE": "236+P"})]

    def play(job):
        slug, env = job
        own = out / ("%s-%d" % (slug, jobs.index(job)))
        own.mkdir(parents=True, exist_ok=True)
        (own / "nbneo.conf").write_bytes((nb / "nbneo.conf").read_bytes() if (nb / "nbneo.conf").exists() else b"")
        e = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
        e.update(PROBE_DIR=str(ROOT / "probes/nbneo"), PROBE_CLASH="guard", PROBE_ART="1", PROBE_ONLY=slug, SDL_VIDEODRIVER="offscreen", NBNEO_RECORD_ON_ARRIVAL="1", **env)
        cmd = [str(nb / "build/nbneo-gui"), "--set", "vsavj", "--rom-dir", str(Path(a.roms).expanduser()), "--config", str(own / "nbneo.conf"), "--script", str(ROOT / "probes/nbneo/special-travel.lua")]
        try:
            text = subprocess.run(cmd, cwd=nb, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=a.timeout).stdout
        except subprocess.TimeoutExpired:
            return own.name
        rows = [x[4:] for x in text.splitlines() if x.startswith("st| art ")]
        (out / (own.name + ".art")).write_text("\n".join(rows) + "\n")
        return None if rows and rows[-1].startswith("art done") else own.name
    with ThreadPoolExecutor(a.jobs) as ex:
        bad = [n for n in ex.map(play, jobs) if n]
    print("FAILED: did not finish: " + ", ".join(bad) if bad else "ok, %d runs" % len(jobs))
    return 1 if bad else 0


def digest(pieces):
    return "%08X" % zlib.crc32(repr(pieces).encode())


def distil(t, folder):
    mask = lambda b: bytes(v & 15 if i % 2 == 0 else v for i, v in enumerate(b))      # palette RAM has a brightness digit, the ROM has not
    rom, where, got = mask(t.rom), {}, {}

    def line_of(h):
        if h not in where:
            k = mask(bytes.fromhex(h))
            i = rom.find(k) if len(set(k)) > 3 else -1
            while i >= 0 and i & 1:
                i = rom.find(k, i + 1)
            where[h] = i
        return where[h]
    files = sorted(Path(folder).glob("*.art"))
    for f in files:
        for w in (x.split() for x in f.read_text().splitlines()):
            if len(w) != 8:
                continue
            rec, mode, own = int(w[1], 16), int(w[3], 16), int(w[4], 16)
            if not 0x100000 <= rec < len(t.rom):
                continue
            drawn = [(int(a, 16), int(b, 16)) for a, b in (p.split("/") for p in w[6].split(","))]
            r = got.setdefault(rec, {"page": collections.Counter(), "lines": {}, "drawn": collections.Counter()})
            r["page"][(int(w[5], 16) & 0x6000) << 3] += 1
            pieces = t.pieces(t.u32(rec + 4) & 0xFFFFFF)[0]
            flips = {(b ^ p.ctrl) & MIRROR for (_, b), p in zip(drawn, pieces)}
            r["drawn"][digest([a for a, _ in drawn]) if len(flips) == 1 else "mixed flips"] += 1
            seen = {int(k): v.split("+") for k, v in (x.split("=") for x in w[7].split(","))}
            for (_, b), p in zip(drawn, pieces):
                for h in seen.get(b & CTRL_LINE, ()):
                    r["lines"].setdefault(p.line, collections.Counter())[line_of(h)] += 1
                want = (p.line if not mode else p.line + own if mode & 0x80 else own) & CTRL_LINE
                if want != b & CTRL_LINE:
                    r["drawn"]["another line"] += 99
    rows = {}
    for rec, r in sorted(got.items()):
        lines = {}
        for n, c in sorted(r["lines"].items()):
            known = [(k, -at) for at, k in c.items() if at >= 0]
            lines[str(n)] = "0x%06X" % -max(known)[1] if known else None
        rows["0x%06X" % rec] = {"page": r["page"].most_common(1)[0][0], "lines": lines, "drawn": r["drawn"].most_common(1)[0][0]}
    return {"source": "tools/vsav_object_art.py --write", "evidence": "MEASURED", "runs": len(files), "records": rows}


def dump(doc):
    head = {k: v for k, v in doc.items() if k != "records"}
    return json.dumps(head)[:-1] + ', "records": {\n' + ",\n".join(" %s: %s" % (json.dumps(k), json.dumps(v)) for k, v in doc["records"].items()) + "\n}}\n"


def judge(t, doc, late=0):
    rows, differ, dark, lines = doc["records"], [], 0, 0
    for rec, r in rows.items():
        try:
            same = digest([p.tile for p in t.pieces((t.u32(int(rec, 16) + 4) & 0xFFFFFF) + late)[0]]) == r["drawn"]
        except IndexError:
            same = False
        differ += [] if same else [rec]
        dark, lines = dark + sum(v is None for v in r["lines"].values()), lines + len(r["lines"])
    print("%d records, %d differ from the ROM's lists%s; %d of %d palette lines not found in the ROM" % (len(rows), len(differ), " (%s)" % ", ".join(differ[:6]) if differ else "", dark, lines))
    return len(rows) > 3000 and not differ and dark < .03 * lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--observe", action="store_true"); ap.add_argument("--write", metavar="DIR"); ap.add_argument("--check", action="store_true"); ap.add_argument("--sabotage", action="store_true")
    ap.add_argument("--out"); ap.add_argument("--jobs", type=int, default=9); ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--nbneo", default="~/dev/anita/nbneo-rr"); ap.add_argument("--roms", default="~/ROMs")
    a = ap.parse_args()
    if a.observe:
        return observe(a)
    t = Tables(load_pack("vsav"))
    doc = distil(t, a.write) if a.write else json.loads(OUT.read_text())
    ok = judge(t, doc, 2 if a.sabotage else 0)
    if a.write and ok:
        OUT.write_text(dump(doc))
        print("wrote %s" % OUT.relative_to(ROOT))
    print("ok" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

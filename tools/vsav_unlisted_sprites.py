#!/usr/bin/env python3
"""The VSAV sprites no character's animation tables lead to: win poses, helpers, effects, stage objects, portraits, text.

    python3 tools/vsav_unlisted_sprites.py --observe   # ~75 s, emulator: which page and colours the game drew them with
    python3 tools/vsav_unlisted_sprites.py --write     # ~30 s, ROM: find, group and page them all
    python3 tools/vsav_unlisted_sprites.py --check     # rebuild and compare with the committed file, exit 0 = the same
    python3 tools/vsav_unlisted_sprites.py --sabotage  # judge the page rule with every page moved on by one: must fail

FOUND BY  scanning the program ROM for sprite lists: header 0x0002, a sane piece count, an offset array inside the ROM,
          every piece on or near the screen -- less the ones cps2/viewer/vsav_rom.py reaches from a character's tables.
GROUPED   by frame records that point at them, one after another at a stride of 8, 16 or 24 bytes, up to a record with an
          end or jump flag [INFERRED: nothing in the ROM read so far starts these runs]. A list no such run holds is a still.
OWNER     lists stored before 0x255B44 lie inside one character's own data and use that character's page [MEASURED: all of
          those --observe saw], and mostly its colour set too: `owner colours against play` counts the sprites that do. The
          others are drawn with one special line; where play showed it, it is recorded.
PAGE      of the shared ones: as seen in play; else that of the nearest list seen in play within NEAR bytes; else the page on
          which the seams between the pieces fit best (right on all of a control of character sprites, printed by --check).
COLOURS   the ROM palette line seen in palette RAM; else, inside a run, the one seen for the same line number; else the
          owner's set, assumed, or for a shared sprite not known, and absent here.
PASS: `ok`, and the control and agreement lines at or above their limits. games/vsav/unlisted-sprites.json is the result.
--observe needs nbneo-rr built and ~/ROMs (--roms); it writes games/vsav/sources/piece-colours.json. Neither holds art.
"""
import argparse
import bisect
import collections
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, sprites  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer.vsav_rom import END, GOTO, Tables  # noqa: E402

OUT, SEEN = ROOT / "games/vsav/unlisted-sprites.json", ROOT / "games/vsav/sources/piece-colours.json"
SHARED_FROM, SCAN_FROM, REACH = 0x255B44, 0x100000, 600
STRIDES, MAX_RUN, NEAR = (8, 16, 24), 200, 0x400
PAGES = (0, 0x10000, 0x20000, 0x30000)
FIXTURES = ("anakaris aulbath bishamon bulleta demitri felicia gallon jedah leilei lilith morrigan qbee sasquatch victor zabel").split()
CONTROL_EACH, CONTROL_MIN, PAGE_MIN, COLOUR_MIN = 12, 0.98, 0.95, 0.6
T = PX = None


def setup():
    global T, PX
    if T is None:
        pack = load_pack("vsav")
        T, PX = Tables(pack), gfx.pixel_nibbles_for(pack)


def characters():
    d = json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"]
    return {n: c["char_id"] for n, c in d.items()}


def find():
    """(sorted unlisted list addresses, addresses the characters use)."""
    r, found = T.rom, set()
    for a in range(SCAN_FROM, len(r) - 16, 2):
        if r[a] == 0 and r[a + 1] == 2 and T.u16(a + 2):
            offsets = T.u32(a + 6)
            if SCAN_FROM <= offsets < len(r) and not offsets & 1:
                ps, ok = T.pieces(a)
                if ok and ps and all(abs(p.x) < REACH and abs(p.y) < REACH for p in ps):
                    found.add(a)
    used = set()
    for cid in [*characters().values(), *(m["char_id"] for m in T.pack.get("viewer.more_characters") if m["game"] == "vsav")]:
        for group in T.anim:
            for _, start in T.starts(group, cid):
                used |= {sl for _, _, sl in T.walk(start)[0]}
    return sorted(found - used), used


def runs(lists):
    """[(first record, stride, [(ticks, list)], end)] over the records that point at `lists`."""
    r, want, recs = T.rom, set(lists), {}
    for a in range(SCAN_FROM, len(r) - 8, 2):
        if r[a] and not r[a + 1] & 0x3F and r[a + 4] < 3 and (T.u32(a + 4) & 0xFFFFFF) in want:
            recs[a] = T.u32(a + 4) & 0xFFFFFF

    def follow(a, stride):
        out = []
        while a in recs and len(out) < MAX_RUN:
            out.append(a)
            if r[a + 1] & (GOTO | END):
                return out, True
            a += stride
        return out, False
    out, taken = [], set()
    for a in sorted(recs):
        if a in taken:
            continue
        (got, whole), stride = max(((follow(a, s), s) for s in STRIDES), key=lambda c: (c[0][1], len(c[0][0])))
        if not whole:
            continue
        taken |= set(got)
        end = ["hold"]
        if r[got[-1] + 1] & GOTO:
            to = T.u32(got[-1] + stride) & 0xFFFFFF
            end = ["loop", got.index(to)] if to in got else ["goto", to]
        out.append((a, stride, [(r[x], recs[x]) for x in got], end))
    return out


def seam_score(ps, page):
    """how well tiles of DIFFERENT pieces fit where they touch, and how little art is cut off at the outline."""
    cell = {}
    for i, p in enumerate(ps):
        fx, fy = p.ctrl & sprites.CTRL_FLIP_X, p.ctrl & sprites.CTRL_FLIP_Y
        for k, q in enumerate(sprites.block_tiles(p.tile, p.w, p.h)):
            c, r = k % p.w, k // p.w
            cell[(p.x + 16 * (p.w - 1 - c if fx else c), p.y + 16 * (p.h - 1 - r if fy else r))] = (i, page + q, fx, fy)

    def edge(v, side):
        _, q, fx, fy = v
        g = gfx.tile_pixels(PX, q)
        if side in "LR":
            c = 0 if (side == "L") != bool(fx) else 15
            e = [g[16 * y + c] for y in range(16)]
            return e[::-1] if fy else e
        r = 0 if (side == "T") != bool(fy) else 15
        e = list(g[16 * r:16 * r + 16])
        return e[::-1] if fx else e
    good = bad = 0
    for (x, y), v in cell.items():
        for dx, dy, a, b in ((16, 0, "R", "L"), (0, 16, "B", "T")):
            o = cell.get((x + dx, y + dy))
            if o and o[0] == v[0]:
                continue
            for m, n in zip(edge(v, a), edge(o, b) if o else [0] * 16):
                if m or n:
                    good, bad = good + (m == n), bad + (m != n)
        for dx, dy, a in ((-16, 0, "L"), (0, -16, "T")):
            if (x + dx, y + dy) not in cell:
                bad += sum(1 for m in edge(v, a) if m)
    return good - bad * 0.35


def seam_page(a):
    """(page, margin over the runner-up) of one sprite list by its seams."""
    setup()
    ps = T.pieces(a)[0]
    s = [seam_score(ps, g) for g in PAGES]
    top = sorted(s)
    return PAGES[s.index(top[-1])], top[-1] - top[-2]


def owner_of(starts, a):
    return starts[max(0, bisect.bisect([s for s, _ in starts], a) - 1)][1]


def build(jobs, sabotage=False):
    setup()
    seen = {int(k, 16): v for k, v in json.loads(SEEN.read_text())["lists"].items()}
    ids = characters()
    starts = sorted((T.u32(T.anim["index"] + 4 * c), n) for n, c in ids.items())
    lists, _ = find()
    rng, control = random.Random(1), []
    for n, cid in ids.items():
        ls = sorted({x[2] for g in ("index", "attacks", "hurt") for _, s in T.starts(g, cid) for x in T.walk(s)[0]})
        control += [(a, T.page(cid)) for a in rng.sample(ls, CONTROL_EACH) if T.pieces(a)[1] and len(T.pieces(a)[0]) > 2]
    shared = [a for a in lists if a >= SHARED_FROM]
    todo = [a for a, _ in control] + shared
    with ProcessPoolExecutor(jobs) as ex:
        got = dict(zip(todo, ex.map(seam_page, todo, chunksize=32)))
    if sabotage:
        got = {a: (PAGES[(PAGES.index(p) + 1) % 4], m) for a, (p, m) in got.items()}
    right = sum(got[a][0] == want for a, want in control)
    known = sorted(a for a in shared if a in seen)
    page_of, how = {}, {}
    for i, a in enumerate(shared):
        k = bisect.bisect(known, a)
        near = min(known[max(0, k - 1):k + 1], key=lambda b: abs(a - b), default=None)
        if a in seen:
            page_of[a], how[a] = seen[a]["page"], "seen"
        elif near is not None and abs(a - near) <= NEAR:
            page_of[a], how[a] = seen[near]["page"], "neighbour"
        else:
            votes = collections.Counter()
            for b in shared[max(0, i - 12):i + 13]:
                if abs(b - a) < 0x1800 and len(T.pieces(b)[0]) > 1:
                    votes[got[b][0]] += min(got[b][1], 400)
            page_of[a], how[a] = votes.most_common(1)[0][0] if votes else got[a][0], "seams"
    seam_vs_seen = [got[a][0] == seen[a]["page"] for a in known if len(T.pieces(a)[0]) > 3]
    # a character's own lists, against what play showed
    line = lambda at: bytes(v & 15 if i % 2 == 0 else v for i, v in enumerate(T.rom[at:at + 30]))
    shared_lines = {int(k): line(v + 2) for k, v in T.pack.get("viewer.shared_lines").items()}

    def own_colour(cid, n, at):
        """is the ROM line at `at` line n of one of the character's colour sets, or the shared line n?"""
        base, want = T.u32(T.colours + 4 * cid), line(int(at, 16))
        return shared_lines.get(n) == want or n < 4 and any(line(base + 0x80 * s + 0x20 * n) == want for s in range(10))
    pages = colours = pages_ok = colours_ok = 0
    for a in lists:
        if a >= SHARED_FROM or a not in seen:
            continue
        cid = ids[owner_of(starts, a)]
        pages, pages_ok = pages + 1, pages_ok + (seen[a]["page"] == T.page(cid))
        named = [(p.line, at) for p, at in zip(T.pieces(a)[0], seen[a]["colours"]) if at is not None]
        if named:
            colours, colours_ok = colours + 1, colours_ok + all(own_colour(cid, n, at) for n, at in named)
    anims, held = [], set()
    everything = [(at, stride, fr, end) for at, stride, fr, end in runs(lists)]
    held = {sl for _, _, fr, _ in everything for _, sl in fr}
    everything += [(a, 0, [(1, a)], ["hold"]) for a in lists if a not in held]
    for at, stride, frames, end in everything:
        first = frames[0][1]
        row = {"addr": "0x%06X" % at, "stride": stride, "frames": [[t, "0x%06X" % sl] for t, sl in frames], "end": end}
        if first < SHARED_FROM:
            row["owner"] = owner_of(starts, first)
        else:
            row["page"], row["page_from"] = page_of[first], how[first]
        by_line = {}
        for _, sl in frames:
            for p, at in zip(T.pieces(sl)[0], seen.get(sl, {}).get("colours", [])):
                if at is not None and not ("owner" in row and own_colour(ids[row["owner"]], p.line, at)):
                    by_line.setdefault(p.line, collections.Counter())[at] += 1
        row["colours"] = {str(n): c.most_common(1)[0][0] for n, c in sorted(by_line.items())}
        row["frames_seen"] = sum(sl in seen for _, sl in frames)
        anims.append(row)
    anims.sort(key=lambda r: (int(r["frames"][0][1], 16), r["addr"]))
    stats = {"lists": len(lists), "in_a_run": len(held & set(lists)), "shared": len(shared),
             "shared_seen_in_play": len(known), "seam_control": [right, len(control)],
             "seams_against_play": [sum(seam_vs_seen), len(seam_vs_seen)],
             "owner_page_against_play": [pages_ok, pages], "owner_colours_against_play": [colours_ok, colours]}
    return {"source": "tools/vsav_unlisted_sprites.py --write", "evidence": "INFERRED grouping; pages and colours as page_from / colours say",
            "stats": stats, "animations": anims}


def judge(doc):
    s, bad = doc["stats"], []
    for key, need in (("seam_control", CONTROL_MIN), ("owner_page_against_play", PAGE_MIN), ("owner_colours_against_play", COLOUR_MIN)):
        good, n = s[key]
        print("%-26s %d of %d" % (key.replace("_", " "), good, n))
        if not n or good < need * n:
            bad.append(key)
    print("%-26s %d of %d" % ("seams against play", *s["seams_against_play"]))
    print("%d lists, %d in a run of frames, %d shared, %d of those seen in play" % (s["lists"], s["in_a_run"], s["shared"], s["shared_seen_in_play"]))
    return bad


def dump(doc):
    head = json.dumps({k: v for k, v in doc.items() if k != "animations"}, indent=1)[:-2]
    return head + ',\n "animations": [\n' + ",\n".join("  " + json.dumps(a) for a in doc["animations"]) + "\n ]\n}\n"


# ---- what the game itself draws them with ----
def play(job):
    name, env, state, a, tmp = job
    e = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
    e.update(SDL_VIDEODRIVER="offscreen", SDL_AUDIODRIVER="dummy", NBNEO_AUDIO="off", NBNEO_RECORD_ON_ARRIVAL="1", **env)
    nb, own = Path(a.nbneo).expanduser(), tmp / name
    own.mkdir()
    cmd = [str(nb / "build/nbneo-gui"), "--set", "vsavj", "--rom-dir", str(Path(a.roms).expanduser()), "--config", str(own / "conf"),
           "--state-dir", str(own), *(["--load-state", "fixtures/vsavj/" + state] if state else []), "--script", str(ROOT / "probes/nbneo/piece-colours.lua")]
    try:
        p = subprocess.run(cmd, cwd=nb, env=e, capture_output=True, text=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        return name, []
    return name, [x[7:] for x in (p.stdout + p.stderr).splitlines() if x.startswith("probe| ")]


def observe(a):
    setup()
    c = T.pack.get("stage.capture")
    force = {"PROBE_FROM": str(c["from"]), "PROBE_ID": str(c["id_offset"]), "PROBE_AFTER": ",".join(map(str, c["after"]))}
    jobs = [("attract", {"PROBE_FRAMES": "16000"}, None)]
    jobs += [("stage%d" % i, {"PROBE_FRAMES": "5450", "PROBE_STAGE": str(2 * i), **force}, None) for i in range(T.pack.get("stage.count"))]
    for n in FIXTURES:
        s = "vsavj_p1_%s.nbs" % n
        jobs.append(("play-" + n, {"PROBE_FRAMES": "2400", "PROBE_RANDOM": "1", "PROBE_SEED": "3"}, s))
        jobs.append(("win-" + n, {"PROBE_FRAMES": "16000", "PROBE_RANDOM": "1", "PROBE_SEED": "5", "PROBE_WEAK": "0x8850"}, s))
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as ex:
        done = list(ex.map(play, [(n, e, s, a, Path(t)) for n, e, s in jobs]))
    short = [n for n, rows in done if not rows or not rows[-1].startswith("DONE")]
    if short:
        print("FAILED: runs that did not finish: " + ", ".join(short))
        return 1
    pages, colours = {}, {}
    for _, rows in done:
        for q in (r.split() for r in rows if r.startswith("L ")):
            at = int(q[1], 16)
            pages.setdefault(at, collections.Counter())[int(q[2], 16)] += int(q[3])
            colours.setdefault(at, collections.Counter()).update(q[4:])
    # ROM colour words carry no brightness digit; palette RAM's do
    mask = lambda b: bytes(v & 15 if i % 2 == 0 else v for i, v in enumerate(b))
    rom, where = mask(T.rom), {}

    def find_line(h):
        if h not in where:
            k = mask(bytes.fromhex(h))
            i = rom.find(k) if len(set(k)) > 3 else -1
            while i >= 0 and i & 1:
                i = rom.find(k, i + 1)
            where[h] = i
        return where[h]
    out = {}
    for sl in find()[0]:
        ps, first = T.pieces(sl)[0], sl + T.lists.pieces
        rows = [first + T.lists.piece_stride * i for i in range(len(ps))]
        if not any(r in pages for r in rows):
            continue
        cs = []
        for r in rows:
            best = [(n, h) for h, n in colours.get(r, {}).items() if find_line(h) >= 0]
            cs.append("0x%06X" % find_line(max(best)[1]) if best else None)
        n = sum((pages[r] for r in rows if r in pages), collections.Counter())
        out["0x%06X" % sl] = {"page": n.most_common(1)[0][0], "colours": cs}
    SEEN.write_text('{\n "source": "tools/vsav_unlisted_sprites.py --observe", "evidence": "MEASURED",\n "runs": %s,\n "lists": {\n%s\n }\n}\n' % (
        json.dumps([n for n, _, _ in jobs]), ",\n".join("  %s: %s" % (json.dumps(k), json.dumps(v)) for k, v in out.items())))
    print("%d runs, %d unlisted sprite lists drawn, wrote %s" % (len(jobs), len(out), SEEN.relative_to(ROOT)))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in ("--observe", "--write", "--check", "--sabotage"):
        ap.add_argument(f, action="store_true")
    ap.add_argument("--nbneo", default="~/dev/anita/nbneo-rr"); ap.add_argument("--roms", default="~/ROMs")
    ap.add_argument("--jobs", type=int, default=6); ap.add_argument("--timeout", type=int, default=100)
    a = ap.parse_args()
    if a.observe:
        return observe(a)
    doc = build(a.jobs, a.sabotage)
    bad = judge(doc)
    if a.write and not bad and not a.sabotage:
        OUT.write_text(dump(doc))
        print("wrote %s" % OUT.relative_to(ROOT))
    elif a.check and dump(doc) != OUT.read_text():
        bad.append("the committed file differs from a rebuild")
    print("ok" if not bad else "FAILED: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

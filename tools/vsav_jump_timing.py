#!/usr/bin/env python3
"""Turn the jump-timing probe's output into games/vsav/jump-timing.json: prejump, airtime and landing per character
and jump direction, and Anakaris's float -- MEASURED at normal game speed.

    python3 tools/vsav_jump_timing.py --write [--in <probe output>]   # (re)copy the census, regenerate the JSON
    python3 tools/vsav_jump_timing.py --check                          # the JSON must equal a fresh parse (check_all)
    python3 tools/vsav_jump_timing.py --check --sabotage               # one airtime +1: must exit 1

INPUT. probes/nbneo/jump-timing.lua, copied verbatim to games/vsav/sources/jump-timing-census.txt. Every tick number
in it is a MainGameLoop-top snapshot (0x008E0C): snapshot k is the state tick k-1 left behind, so only DIFFERENCES
are reported. The boundaries are the game's own bytes (see the probe header and the wiki tiddler "Jump Timing, Per
Character -- Measured at Normal Speed"):

    prejump_ticks   airborne - jump_state: from the tick the ground machine READ up (+0x123 bit 3) and wrote the jump
                    state (+0x06 = 6, 0x027314) -- the same tick, every row -- to AIR_STATE (+0x38) non-zero
    airtime_ticks   landing - airborne: AIR_STATE non-zero until Physics_IntegrateAndGroundTest reports the floor
    landing_ticks   neutral - landing: the landing state (LANDED_STATE 4) until the sub-state leaves 6 (0x026D36)
    rejump_ticks    the stick held again from the landing frame: landing to the first tick of the NEW jump state
    attack_on_landing_tick  LP read on the landing tick started a ground normal (+0x06 = 0x0A) on that tick

REFUSES (exit 1, naming the row) rather than writing a partial file: a character or direction missing, a forward
jump that crossed the opponent (it lands into a turn-around, not the landing animation), a row whose LP-on-landing
leg did not read LP on the landing tick, or a char_id outside the 15 characters. Stdlib only.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CENSUS = ROOT / "games" / "vsav" / "sources" / "jump-timing-census.txt"
OUT = ROOT / "games" / "vsav" / "jump-timing.json"
DIRECTIONS = ("neutral", "forward", "back")
NOT_CHARACTERS = {0x0B}                                  # Random Select (games/vsav/game.toml [roster])


class Refuse(Exception):
    pass


def _kv(text):
    return dict(re.findall(r"(\w+)=(\S+)", text))


def _int(v):
    return None if v in (None, "-") else int(v, 0)


def parse(lines):
    base, pos, rejump, attack, walk, float_lines, held, airjump = {}, {}, {}, {}, {}, {}, None, {}
    for line in lines:
        parts = line.split(None, 3)
        if len(parts) < 3 or parts[0] != "probe|":
            continue
        kind, slug = parts[1], parts[2]
        rest = parts[3] if len(parts) > 3 else ""
        kv = _kv(rest)
        if kind == "base":
            base[(slug, kv["dir"])] = kv
        elif kind == "pos":
            pos[(slug, kv["dir"])] = kv
        elif kind == "rejump":
            rejump[(slug, kv["dir"])] = kv
        elif kind == "attack":
            attack.setdefault((slug, kv["dir"]), []).append((kv, rest))
        elif kind == "walk":
            d, w = rest.split(None, 1)
            walk[(slug, d)] = w.strip()
        elif kind in ("ytrace", "floattimer"):
            d, frm, vals = rest.split(None, 2)
            float_lines[(kind, slug, d)] = (int(frm.split("=")[1]), vals.strip().split(","))
        elif kind == "heldfloat":
            held = kv
        elif kind == "airjump":
            airjump[slug] = kv
    return base, pos, rejump, attack, walk, float_lines, held, airjump


def _landing_attack(rows, land):
    """the LP leg whose press was READ on the landing tick: did the ground normal start on that tick?"""
    for kv, rest in rows:
        if _int(kv.get("lp")) is not None and _int(kv["lp"]) - land == 0:
            m = re.search(r"\b%d:([0-9A-F]{2})/([0-9A-F]{2})/([0-9A-F]{2})(A?)p" % land, rest)
            if not m:
                raise Refuse("LP read on the landing tick %d but the window does not show that tick: %s" % (land, rest))
            sub, _landed, air, att = m.groups()
            return int(sub == "0A" and air == "00" and att == "A"), int(sub, 16)
    return None, None


def _runs(values, start):
    """[(value, first_tick, last_tick)] for consecutive equal values, ticks counted from `start`."""
    out = []
    for i, v in enumerate(values):
        t = start + i
        if out and out[-1][0] == v:
            out[-1][2] = t
        else:
            out.append([v, t, t])
    return [tuple(r) for r in out]


def build(lines):
    base, pos, rejump, attack, walk, float_lines, held, airjump = parse(lines)
    slugs = sorted({s for s, _ in base})
    rows, ids = [], {}
    for slug in slugs:
        for d in DIRECTIONS:
            b = base.get((slug, d))
            if not b:
                raise Refuse("%s %s: no base row" % (slug, d))
            p = pos.get((slug, d))
            if not p:
                raise Refuse("%s %s: no pos row" % (slug, d))
            if p["crossed"] != "false":
                raise Refuse("%s %s: the jump crossed the opponent -- landing is a turn-around, not comparable" % (slug, d))
            cid = int(b["char"], 16)
            if cid in NOT_CHARACTERS or ids.setdefault(slug, cid) != cid:
                raise Refuse("%s %s: char_id 0x%02X" % (slug, d, cid))
            js, air, land, free = (_int(b[k]) for k in ("js", "air", "land", "free"))
            inp = _int(b["inp"])
            if None in (js, air, land, free, inp):
                raise Refuse("%s %s: an event never happened: %s" % (slug, d, b))
            if inp != js:
                raise Refuse("%s %s: up read at %d but the jump state began at %d" % (slug, d, inp, js))
            floats = slug == "anakaris" and d == "neutral"
            rj = rejump.get((slug, d), {})
            att, sub = _landing_attack(attack.get((slug, d), []), land)
            aj = airjump.get(slug) if d == "neutral" else None
            if d == "neutral" and aj is None:
                raise Refuse("%s: no airjump leg" % slug)
            if att is None:
                raise Refuse("%s %s: no LP leg read LP on the landing tick" % (slug, d))
            rows.append({
                "char_id": cid, "slug": slug, "direction": d, "kind": "float" if floats else "jump",
                "prejump_ticks": air - js, "airtime_ticks": land - air,
                "landing_ticks": free - land if int(b["free_sub"]) == 0 else None,
                "landing_state": int(b["land_landed"]),
                "rejump_ticks": (_int(rj.get("rejump")) - land) if _int(rj.get("rejump")) is not None else None,
                "attack_on_landing_tick": att, "landing_tick_sub_state": sub,
                "takeoff_y_vel": int(b["air_yv"]), "peak_px": int(b["peak"]),
                "moved_x": _int(p["moved"]),
                # neutral rows only (the leg is a neutral jump with UP pressed again 15 frames after take-off)
                "air_jump": None if aj is None else {
                    "rearmed": _int(aj["rearm"]) is not None,
                    "rearm_after_takeoff": (_int(aj["rearm"]) - _int(aj["air"])) if _int(aj["rearm"]) else None,
                    "rearm_y_vel": _int(aj["rearm_yv"]), "landed_0x12_ticks": int(aj["l12"]),
                    "airtime_ticks": _int(aj["land"]) - _int(aj["air"])},
                "ticks": {"read": inp, "jump_state": js, "airborne": air, "landing": land, "neutral": free},
                "walk": walk.get((slug, d)),
            })
    if len(ids) != 15 or len(set(ids.values())) != 15:
        raise Refuse("expected 15 distinct characters, got %d (%d ids)" % (len(ids), len(set(ids.values()))))
    # Anakaris's float: the phases of +0x153 (Float-State Action Counter) with +0x152 (Float-State Timer), and Y
    flt = None
    ft = float_lines.get(("floattimer", "anakaris", "neutral"))
    yt = float_lines.get(("ytrace", "anakaris", "neutral"))
    if ft and yt:
        start, vals = ft
        r = next(x for x in rows if x["kind"] == "float")
        air, land = r["ticks"]["airborne"], r["ticks"]["landing"]
        pairs = [tuple(int(x) for x in v.split(":")) for v in vals]
        phases = []
        for counter, a, b in _runs([c for _t, c in pairs], start):
            lo, hi = max(a, air), min(b, land - 1)
            if lo > hi:
                continue
            timers = [pairs[t - start][0] for t in range(lo, hi + 1)]
            phases.append({"counter": counter, "first_tick": lo, "last_tick": hi, "ticks": hi - lo + 1,
                           "timer_first": timers[0], "timer_last": timers[-1]})
        ys = {start + i: int(v) for i, v in enumerate(yt[1])}
        hover = sorted({ys[t] for t in range(air, land)})
        flt = {"char_id": r["char_id"], "entry_ticks": r["prejump_ticks"], "airborne_ticks": r["airtime_ticks"],
               "hover_px": hover, "phases": phases,
               "held_up_throughout": {"airborne": _int(held["air"]), "landing": _int(held["land"])} if held else None,
               "note": "neutral up only (0x0267A6 sends a diagonal to 0x026A76, an ordinary prejumped arc); "
                       "+0x152 armed to 0x77 at 0x0267D8"}
    return {"meta": {"_generator": "tools/vsav_jump_timing.py",
                     "census": str(CENSUS.relative_to(ROOT)),
                     "probe": "probes/nbneo/jump-timing.lua",
                     "game": "vsav", "rom_set": "vsavj", "speed": "normal (forced, NS.check'd)",
                     "units": "game ticks (MainGameLoop 0x008E0C), differences of tick-top snapshots",
                     "rows": len(rows)},
            "rows": rows, "anakaris_float": flt}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--in", dest="src")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    if a.write and a.src:
        shutil.copyfile(a.src, CENSUS)
    try:
        data = build(CENSUS.read_text().splitlines())
    except Refuse as e:
        print("vsav_jump_timing FAIL -- %s" % e)
        return 1
    if a.sabotage:
        data["rows"][0]["airtime_ticks"] += 1
    text = json.dumps(data, indent=1) + "\n"
    if a.write:
        OUT.write_text(text)
        print(json.dumps(data["meta"], indent=1))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_jump_timing %s" % ("ok" if ok else "FAIL -- %s differs from a fresh parse of %s"
                                   % (OUT.relative_to(ROOT), CENSUS.relative_to(ROOT))))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

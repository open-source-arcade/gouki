#!/usr/bin/env python3
"""Turn the get-up probe's output into games/vsav/getup.json: per character and knockdown, how long the knockdown's
ground phase and the get-up last, in game ticks -- MEASURED at normal game speed.

    python3 tools/vsav_getup.py --write [--in <probe output>]   # (re)copy the census, regenerate the JSON
    python3 tools/vsav_getup.py --check                          # the JSON must equal a fresh parse (check_all)
    python3 tools/vsav_getup.py --check --sabotage               # one get-up length +1: must exit 1

INPUT. probes/nbneo/getup-length.lua, its `gl|` lines copied verbatim to games/vsav/sources/getup-census.txt. Every
tick number is a MainGameLoop-top snapshot (0x008E0C) of P1: snapshot k is the state tick k-1 left behind, so only
DIFFERENCES are reported. An event line (`ev`) names the tick its PC ran in; its effect shows in the next snapshot.

THE EVENTS, each the FIRST snapshot satisfying it (state word = +0x04..+0x07; ms = +0x140 MOVE_SUBSTATE):
    handoff      ms == 0x0A -- 0x027D52 wrote 0x02020200 and ms = 10 in the tick before (cross-checked against the
                 probe's `handoff` PC event: must be exactly one tick earlier)
    getup_last   state word == 0x02020400, at or after handoff (absent for a character whose get-up never writes it)
    standing     +0x04/05 == 0x0200, after handoff
    landing      the first snapshot of the grounded run (+0x38 AIR_STATE == 0) that ends at the handoff; cross-checked
                 against GroundRollCheck (0x027D1A, the `downtime` PC event), which loads +0x26 on the landing tick
    hit          driven legs only: the tick the hit-reaction assigner (0x02384E) ran for P1 -- the hit type at contact

THE LENGTHS
    getup_ticks      standing - handoff: the ticks whose start state is the downed / get-up machine (0x024E5C)
    last_to_standing standing - getup_last (1 wherever getup_last exists, checked)
    ground_ticks     handoff - landing: the knockdown machine's last grounded phase; the probe also logs the down-time
                     GroundRollCheck loaded (+0x26 = table 0x028BE0[+0x54]) and it must equal this, checked
    hit_to_standing  standing - hit, driven legs only (the kd fixtures start after the hit)

REFUSES (exit 1, naming the leg) rather than writing a partial file: a knocked-down leg with no handoff or standing
tick, a PC event that disagrees with the snapshots, a roll during a no-input leg, a leg with no knockdown, a character
outside the 15, or a character missing a leg. Stdlib only.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CENSUS = ROOT / "games" / "vsav" / "sources" / "getup-census.txt"
OUT = ROOT / "games" / "vsav" / "getup.json"
LEGS = ("kd_air", "kd_down", "kd_getup", "drive_sweep", "drive_throw", "drive_blade")
ACTION = {"kd_air": "fixture: P2 Morrigan 2+HK", "kd_down": "fixture: P2 Morrigan 2+HK",
          "kd_getup": "fixture: P2 Morrigan 2+HK", "drive_sweep": "P2 Morrigan 2+HK", "drive_throw": "P2 Morrigan 6+HP",
          "drive_blade": "P2 Morrigan 623+HP"}
NOT_CHARACTERS = {0x0B}                                  # Random Select (games/vsav/game.toml [roster])
RUN = re.compile(r"^gl\| run (\S+) (\S+) t=(\d+)-(\d+) st=([0-9A-F]{8}) ms=([0-9A-F]{2}) air=([0-9A-F]{2}) "
                 r"ht=([0-9A-F]{2}) kt=([0-9A-F]{2}) rd=([0-9A-F]{2}) rf=([0-9A-F]{2})$")
EV = re.compile(r"^gl\| ev (\S+) (\S+) (\w+) (.*)$")
END = re.compile(r"^gl\| end (\S+) (\S+) ticks=(\d+) steps=(\d+) char=0x([0-9A-F]{2})$")


class Refuse(Exception):
    pass


def parse(lines):
    legs = {}
    for line in lines:
        m = RUN.match(line)
        if m:
            slug, leg, a, b = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
            st, *rest = m.groups()[4:]
            ms, air, ht, kt, rd, rf = (int(x, 16) for x in rest)
            snaps = legs.setdefault((slug, leg), {"snaps": [], "ev": [], "end": None})["snaps"]
            if len(snaps) != a:
                raise Refuse("%s %s: run starts at t=%d after %d snapshots" % (slug, leg, a, len(snaps)))
            snaps.extend({"st": st, "ms": ms, "air": air, "ht": ht, "kt": kt, "rd": rd, "rf": rf} for _ in range(a, b + 1))
            continue
        m = EV.match(line)
        if m:
            kv = dict(re.findall(r"(\w+)=(\S+)", m.group(4)))
            legs.setdefault((m.group(1), m.group(2)), {"snaps": [], "ev": [], "end": None})["ev"].append(
                (m.group(3), {k: int(v) for k, v in kv.items()}))
            continue
        m = END.match(line)
        if m:
            legs.setdefault((m.group(1), m.group(2)), {"snaps": [], "ev": [], "end": None})["end"] = {
                "ticks": int(m.group(3)), "steps": int(m.group(4)), "char": int(m.group(5), 16)}
    return legs


def _first(snaps, pred, start=0):
    return next((k for k in range(start, len(snaps)) if pred(snaps[k])), None)


def leg_row(slug, leg, d):
    where = "%s %s" % (slug, leg)
    s, end = d["snaps"], d["end"]
    if end is None or not s:
        raise Refuse("%s: no end line / no snapshots" % where)
    if end["ticks"] != end["steps"] or len(s) != end["ticks"] + 1:
        raise Refuse("%s: %d snapshots for %d ticks over %d steps" % (where, len(s), end["ticks"], end["steps"]))
    ev = {}
    for k, kv in d["ev"]:
        ev.setdefault(k, []).append(kv)
    driven = leg.startswith("drive_")
    loaded_in_getup = s[0]["ms"] == 0x0A
    handoff = None if loaded_in_getup else _first(s, lambda r: r["ms"] == 0x0A)
    if handoff is None and not loaded_in_getup:
        raise Refuse("%s: never entered the downed / get-up machine (+0x140 = 0x0A)" % where)
    after = 0 if loaded_in_getup else handoff
    last = _first(s, lambda r: r["st"] == "02020400", after)
    standing = _first(s, lambda r: r["st"][:4] == "0200", after)
    if standing is None:
        raise Refuse("%s: never stood after the get-up" % where)
    if last is not None and standing - last != 1:
        raise Refuse("%s: 0x02020400 at %d but standing at %d" % (where, last, standing))
    if any(r["rd"] or r["rf"] for r in s[:standing]):
        raise Refuse("%s: ROLL_DIRECTION / GROUND_ROLL_FLAG set before standing -- not a no-roll get-up" % where)
    hoffs = [e["t"] for e in ev.get("handoff", [])]
    if handoff is not None and hoffs != [handoff - 1]:
        raise Refuse("%s: handoff snapshot %d but 0x027D52 ran at %s" % (where, handoff, hoffs))
    # the grounded run that ends at the handoff, and GroundRollCheck's down-time
    landing = down_time = None
    if handoff is not None:
        k = handoff - 1
        while k >= 0 and s[k]["air"] == 0:
            k -= 1
        landing = k + 1 if k >= 0 else None          # None: grounded since before the load
        dts = ev.get("downtime", [])
        if landing is not None:
            if len(dts) != 1 or dts[0]["t"] != landing - 1:
                raise Refuse("%s: landing snapshot %s but GroundRollCheck ran at %s" % (where, landing, dts))
            down_time = dts[0]["timer"]
            if down_time != handoff - landing:
                raise Refuse("%s: down-time loaded %d but the ground phase lasted %d" % (where, down_time, handoff - landing))
    hit = hit_type = None
    if driven:
        hits = ev.get("hit", [])
        if not hits:
            raise Refuse("%s: driven leg with no hit on P1" % where)
        hit, hit_type = hits[-1]["t"], hits[-1]["ht"]
    # the hit type the knockdown carries: at contact for a driven leg, else +0x54 at the load
    ht0 = s[0 if not driven else hit + 1]["ht"]
    if driven and ht0 != hit_type:
        raise Refuse("%s: assigner read hit type %d but the next snapshot holds %d" % (where, hit_type, ht0))
    machines = sorted({r["ms"] for r in s[:handoff if handoff is not None else 0] if r["ms"] not in (0, 0x0A)})
    return {
        "slug": slug, "char_id": end["char"], "leg": leg, "attack": ACTION[leg], "driven": driven,
        "hit_type": ht0, "knockdown_type": s[0 if not driven else hit + 1]["kt"],
        "machine": machines,                       # +0x140 before the handoff: 4 knockdown, 0x0E thrown
        "down_time_loaded": down_time,
        "ground_ticks": None if landing is None else handoff - landing,
        "getup_ticks": None if handoff is None else standing - handoff,
        "getup_last": last is not None,
        "last_to_standing": None if last is None else standing - last,
        "getup_airborne_ticks": None if handoff is None else sum(1 for r in s[handoff:standing] if r["air"]),
        "getup_phases": None if handoff is None else _phases(s[handoff:standing]),
        "hit_to_standing": None if hit is None else standing - hit,
        "ticks": {"hit": hit, "landing": landing, "handoff": handoff, "getup_last": last, "standing": standing},
    }


def _phases(snaps):
    """the state words the get-up ran through, with how long each held: [[word, ticks], ...]"""
    out = []
    for r in snaps:
        if out and out[-1][0] == r["st"]:
            out[-1][1] += 1
        else:
            out.append([r["st"], 1])
    return out


def build(lines):
    legs = parse(lines)
    slugs = sorted({s for s, _ in legs})
    rows, ids = [], {}
    for slug in slugs:
        for leg in LEGS:
            d = legs.get((slug, leg))
            if d is None:
                raise Refuse("%s: no %s leg" % (slug, leg))
            r = leg_row(slug, leg, d)
            if r["char_id"] in NOT_CHARACTERS or ids.setdefault(slug, r["char_id"]) != r["char_id"]:
                raise Refuse("%s %s: char_id 0x%02X" % (slug, leg, r["char_id"]))
            rows.append(r)
    if len(ids) != 15 or len(set(ids.values())) != 15:
        raise Refuse("expected 15 distinct characters, got %d (%d ids)" % (len(ids), len(set(ids.values()))))
    return {"meta": {"_generator": "tools/vsav_getup.py", "census": str(CENSUS.relative_to(ROOT)),
                     "probe": "probes/nbneo/getup-length.lua", "game": "vsav", "rom_set": "vsavj",
                     "speed": "normal (forced, NS.check'd)",
                     "units": "game ticks (MainGameLoop 0x008E0C), differences of tick-top snapshots",
                     "getup_ticks": "standing (+0x04/05 = 0x0200) - handoff (+0x140 = 0x0A, 0x027D52)",
                     "rows": len(rows)},
            "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--in", dest="src")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    if a.write and a.src:
        CENSUS.write_text("".join(l + "\n" for l in Path(a.src).read_text().splitlines() if l.startswith("gl|")))
    try:
        data = build(CENSUS.read_text().splitlines())
    except Refuse as e:
        print("vsav_getup FAIL -- %s" % e)
        return 1
    if a.sabotage:
        data["rows"][0]["getup_ticks"] += 1
    text = json.dumps(data, indent=1) + "\n"
    if a.write:
        OUT.write_text(text)
        print(json.dumps(data["meta"], indent=1))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_getup %s" % ("ok" if ok else "FAIL -- %s differs from a fresh parse of %s"
                             % (OUT.relative_to(ROOT), CENSUS.relative_to(ROOT))))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

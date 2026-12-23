#!/usr/bin/env python3
"""Turn the frame-data probe's output into games/vsav/frame-data-measured.json: startup, active, recovery, on-hit and
on-block advantage, hitstun, blockstun and hitstop of every normal of the 15 characters -- MEASURED at normal game
speed on the tick clock -- and compare it, cell by cell, with the community-wiki seeds in games/vsav/frames/.

    python3 tools/vsav_frame_data.py --write [--in <probe output>]   # (re)copy the census, regenerate the JSON
    python3 tools/vsav_frame_data.py --check                          # the JSON and the wiki tables must equal a fresh parse (check_all)
    python3 tools/vsav_frame_data.py --check --sabotage               # one startup +1: must exit 1

INPUT. probes/nbneo/frame-data.lua, copied verbatim to games/vsav/sources/frame-data-census.txt. Every tick number in
it is a MainGameLoop-top snapshot index (0x008E0C), so only DIFFERENCES are used. The boundaries are the game's own
bytes (probe header; wiki "VSAV Frame Data -- Measured at Normal Speed, Every Boundary a Game Byte"):

    startup     A1 - R + 1: R = the tick the press edge (+0x126) is read -- the normal's state (+0x06 = 0x0A) starts
                on the same tick -- counted as tick 1; A1 = the first tick whose animation frame carries a non-zero
                attack-box id (anim+0x0A). Measured on the WHIFF leg, so it contains no hitstop.
    active      ticks with a non-zero attack-box id, on the whiff leg (no hitstop). active_runs splits them where the
                box id changes ("3,3"); hits = how many separate contacts the hit leg registered.
    recovery    F - A_last: F = the FREE tick (+0x05 = 0 and +0x06 = 0, written by 0x026D54/0x026D72 on the tick
                before). A normal or a jump pressed so that it is read on F does NOT come out -- the first tick one
                starts is F + 1 (the probe's 'again' and 'whiffj' legs, every leg) -- so the recovery counts F itself:
                startup + active + recovery - 1 = F - R + 1 ticks from the read to the last tick nothing can start.
    on_hit_adv  F2 - F on the HIT leg (the defender's free tick minus the attacker's, both the same byte rule; the
                defender's tick before F2 is the free-1 signature 0x02020400). Positive = the attacker acts first.
                ABSENT when the hit knocks down or launches (+0x140 0x0A / 0x04): the defender's "free" is then the
                end of a get-up, not of hitstun.
    on_block_adv  the same on the guarding leg (standing guard if it guarded, else crouching).
    hitstop     the defender's +0x5C at the final contact (0x0195A2 writes both players; upstream M11).
    hitstun     F2 - C_last - hitstop: the defender's ticks after the final contact's freeze until free. Also given:
                hitstun_total = F2 - C_first (contact to free, freezes included).
    blockstun   as hitstun, on the guarding leg; pushback = the cursor +0x164 reached (0x027DE4 steps 0x0285DE[$59]).
    guard       from the two guarding legs (standing = back, crouching = down-back): mid = both guarded,
                low = only crouching guarded (standing was hit), high = only standing guarded (crouching was hit).
                A leg that WHIFFED says nothing about the height, and the cell is ABSENT then.

Air normals: startup and active only (jump, button 5 ticks after take-off; Anakaris 8). Their 'recovery' is ABSENT:
the air attack's state (+0x06/+0x07 = 0x0606, IS_ATTACKING +0x105) holds until landing, and its animation runs into a
falling loop, so no game byte marks an end of the attack in the air.

REFUSES (exit 1, naming the row) rather than writing a partial file: a whiff that touched the opponent, a character missing, the two halves of a leg
pair disagreeing (whiff vs hit startup), a char_id outside the 15, a P2 that is not the defender the census names.
Stdlib only.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CENSUS = ROOT / "games" / "vsav" / "sources" / "frame-data-census.txt"
OUT = ROOT / "games" / "vsav" / "frame-data-measured.json"
FRAMES = ROOT / "games" / "vsav" / "frames"
WIKI = ROOT / "wiki" / "tiddlers" / "vsav" / "vsav-frame-data-measured-at-normal-speed.tid"
BUTTONS = ("lp", "mp", "hp", "lk", "mk", "hk")
SLUG_FILE = {"qbee": "q-bee", "leilei": "lei-lei"}
CELLS = ("startup", "active", "recovery", "on_hit_adv", "on_block_adv")
LEGS = ("whiff", "whiffj", "hit", "hitj", "blocks", "blockc", "blockj")


class Refuse(Exception):
    pass


def _kv(text):
    return dict(re.findall(r"([\w-]+)=(\S+)", text))


def _int(v):
    return None if v in (None, "-") else int(v)


def _runs(text):
    """'8-10:01,11-13:02' -> [(8, 10, 0x01), (11, 13, 0x02)]"""
    if not text:
        return []
    out = []
    for part in text.split(","):
        rng, box = part.split(":")
        a, b = rng.split("-")
        out.append((int(a), int(b), int(box, 16)))
    return out


def _hs(text):
    """'8:11/11,25:11/11' -> [(tick, attacker_hitstop, defender_hitstop)]"""
    if not text:
        return []
    out = []
    for part in text.split(","):
        k, rest = part.split(":")
        a, d = rest.split("/")
        out.append((int(k), int(a), int(d)))
    return out


def parse(lines):
    chars, legs, again, air, nearfar, farmin = {}, {}, {}, {}, {}, {}
    for line in lines:
        parts = line.split()
        if len(parts) < 3 or parts[0] != "fd|":
            continue
        kind = parts[1]
        if kind == "char":
            kv = _kv(line)
            chars[parts[2]] = {"char_id": int(kv["p1"], 16), "defender_id": int(kv["p2"], 16),
                               "x1": int(kv["x1"]), "x2": int(kv["x2"])}
        elif kind == "nearfar":
            nearfar[(parts[2], parts[3])] = _kv(line)
        elif kind == "farmin":
            farmin[(parts[2], parts[3])] = int(_kv(line)["d"])
        elif kind in LEGS:
            slug, btn, stance, variant = parts[2:6]
            legs[(slug, btn, stance, variant, kind)] = _kv(" ".join(parts[6:]))
        elif kind == "again":
            slug, btn, stance, variant = parts[2:6]
            kv = _kv(" ".join(parts[6:]))
            again.setdefault((slug, btn, stance, variant), []).append(kv)
        elif kind == "air":
            slug, btn, _jumping, jump = parts[2:6]
            air[(slug, btn, jump)] = _kv(" ".join(parts[6:]))
    return chars, legs, again, air, nearfar, farmin


def _outcome(leg):
    if leg is None or "C" not in leg:
        return "whiff"
    return "guarded" if leg.get("t54") == "FF" else "hit"


def _stun(leg, F):
    """(adv, stun, stun_total, hitstop, last_contact, kinds) from a hit / guarding leg"""
    hs = _hs(leg.get("hs"))
    C, F1, F2 = _int(leg.get("C")), _int(leg.get("F")), _int(leg.get("F2"))
    kinds = set((leg.get("kind") or "").split("/")) - {""}
    last = hs[-1] if hs else None
    stop = last[2] if last else None
    return {"adv": (F2 - F1) if (F1 is not None and F2 is not None) else None,
            "stun": (F2 - last[0] - stop) if (F2 is not None and last) else None,
            "stun_total": (F2 - C) if (F2 is not None and C is not None) else None,
            "hitstop": stop, "hitstop_attacker": last[1] if last else None, "contacts": len(hs),
            "kinds": sorted(kinds), "free_minus_1": leg.get("F2m1"), "F": F1, "F2": F2, "C": C}


def ground_row(slug, cid, btn, stance, variant, legs, again, dist_note):
    get = lambda k: legs.get((slug, btn, stance, variant, k))   # noqa: E731
    wh, hit, bs, bc = get("whiff"), get("hit"), get("blocks"), get("blockc")
    if wh is None:
        raise Refuse("%s %s %s %s: no whiff leg" % (slug, btn, stance, variant))
    for kind in ("whiff", "whiffj"):
        if "C" in (get(kind) or {}):                        # its active and recovery would hold the freeze of that hit
            raise Refuse("%s %s %s %s: the %s leg touched the opponent" % (slug, btn, stance, variant, kind))
    absent = {}
    R, F = _int(wh.get("R")), _int(wh.get("F"))
    runs = _runs(wh.get("act"))
    row = {"char_id": cid, "slug": slug, "button": btn.upper(), "stance": stance, "variant": variant,
           "kind": "ground", "anim": wh.get("anim"), "distance": _int(wh.get("dist")), "distance_rule": dist_note}
    if R is None or not runs or F is None:
        absent["startup"] = absent["active"] = absent["recovery"] = (
            "the player's own animation carried no attack box on any tick of the whiff leg [OPEN: the hit may come "
            "from a separate object]" if R is not None and not runs else "the move never started")
        row.update(startup=None, active=None, active_runs=None, recovery=None)
    else:
        row.update(startup=runs[0][0] - R + 1, active=sum(b - a + 1 for a, b, _ in runs),
                   active_runs=",".join(str(b - a + 1) for a, b, _ in runs),
                   box_ids=",".join("%02X" % x for _, _, x in runs), recovery=F - runs[-1][1])
    row["ticks"] = {"read": R, "state": _int(wh.get("S")), "active": wh.get("act"), "free": F}
    row["free_writer"] = next((p.split(":")[2] for p in (wh.get("freepc") or "").split(",")
                               if p and F is not None and int(p.split(":")[0]) == F - 1 and p.split(":")[1] == "1"), None)
    # HIT
    oh = _outcome(hit)
    row["hit_outcome"] = oh
    if hit and hit.get("anim") != wh.get("anim"):
        raise Refuse("%s %s %s %s: the hit leg played animation %s, the whiff leg %s"
                     % (slug, btn, stance, variant, hit.get("anim"), wh.get("anim")))
    if hit and runs and _runs(hit.get("act")) and _runs(hit.get("act"))[0][0] - _int(hit["R"]) + 1 != row["startup"]:
        raise Refuse("%s %s %s %s: startup differs between the whiff and the hit leg" % (slug, btn, stance, variant))
    if oh == "hit":
        s = _stun(hit, F)
        row["hit"] = s
        row["hits"] = s["contacts"]
        row["hitstop"] = s["hitstop"]
        if set(s["kinds"]) & {"04", "0A"}:
            row["hit_kind"] = "knockdown" if "0A" in s["kinds"] else "launch"
            row.update(on_hit_adv=None, hitstun=None, hitstun_total=None)
            absent["on_hit_adv"] = absent["hitstun"] = (
                "the hit %s (+0x140 %s): the defender's free tick is the end of a get-up, not of hitstun"
                % ("knocks down" if row["hit_kind"] == "knockdown" else "launches", "/".join(s["kinds"])))
        else:
            row["hit_kind"] = "hitstun"
            row.update(on_hit_adv=s["adv"], hitstun=s["stun"], hitstun_total=s["stun_total"])
    else:
        row.update(hits=None, hitstop=None, hit_kind=None, on_hit_adv=None, hitstun=None, hitstun_total=None)
        absent["on_hit_adv"] = absent["hitstun"] = absent["hits"] = (
            "the hit leg never made contact at distance %s" % (hit or {}).get("dist"))
    # GUARD
    os_, oc = _outcome(bs), _outcome(bc)
    row["guard_standing"], row["guard_crouching"] = os_, oc
    if os_ == "guarded" and oc == "guarded":
        row["guard"] = "mid"
    elif os_ == "hit" and oc == "guarded":
        row["guard"] = "low"
    elif os_ == "guarded" and oc == "hit":
        row["guard"] = "high"
    else:
        row["guard"] = None
        absent["guard"] = "standing guard: %s, crouching guard: %s -- a whiff says nothing about height" % (os_, oc)
    g = bs if os_ == "guarded" else (bc if oc == "guarded" else None)
    if g is not None:
        s = _stun(g, F)
        row["block"] = s
        row["block_leg"] = "standing" if g is bs else "crouching"
        row.update(on_block_adv=s["adv"], blockstun=s["stun"], blockstun_total=s["stun_total"],
                   block_hitstop=s["hitstop"],
                   pushback={"strength_59": _int(g.get("s59")), "cursor_164": _int(g.get("pb"))})
    else:
        row.update(on_block_adv=None, blockstun=None, blockstun_total=None, block_hitstop=None, pushback=None)
        absent["on_block_adv"] = absent["blockstun"] = "neither guarding leg guarded (standing %s, crouching %s)" % (os_, oc)
    # VALIDATION: actionability from the game's own response
    wj, hj, bj = get("whiffj"), get("hitj"), get("blockj")
    val = {"jump_after_free": (_int(wj["js"]) - _int(wj["F"])) if wj and _int(wj.get("js")) and _int(wj.get("F")) else None,
           "defender_jump_after_free_hit": (_int(hj["js2"]) - _int(hj["F2"])) if hj and _int(hj.get("js2")) and _int(hj.get("F2")) else None,
           "defender_jump_after_free_block": (_int(bj["js2"]) - _int(bj["F2"])) if bj and _int(bj.get("js2")) and _int(bj.get("F2")) else None,
           "again": [{"read": _int(a["R2-F"]), "started": _int(a["S2-F"])} for a in again.get((slug, btn, stance, variant), [])]}
    row["validation"] = val
    row["absent"] = absent
    return row


def air_row(slug, cid, btn, jump, a):
    R, runs = _int(a.get("R")), _runs(a.get("act"))
    row = {"char_id": cid, "slug": slug, "button": btn.upper(), "stance": "jumping", "variant": jump, "kind": "air",
           "anim": a.get("anim"), "ticks": {"read": R, "airborne": _int(a.get("airborne")), "active": a.get("act"),
                                            "landing": _int(a.get("land"))}}
    absent = {"recovery": "air: the attack state (+0x06/+0x07 0x0606, +0x105) holds until landing; no byte ends it",
              "on_hit_adv": "air normals are not measured on hit (the advantage depends on the height of contact)",
              "on_block_adv": "air normals are not measured on block (as on hit)"}
    if R is None or not runs:
        row.update(startup=None, active=None, active_runs=None)
        absent["startup"] = absent["active"] = (
            "the button was never read in the air" if R is None else
            "the button was read and the air attack began, but the player's own animation carried no attack box "
            "before landing [OPEN: the hit may come from a separate object]")
    else:
        row.update(startup=runs[0][0] - R + 1, active=sum(b - a2 + 1 for a2, b, _ in runs),
                   active_runs=",".join(str(b - a2 + 1) for a2, b, _ in runs),
                   box_ids=",".join("%02X" % x for _, _, x in runs),
                   active_cut_by_landing=bool(_int(a.get("land")) and runs[-1][1] >= _int(a.get("land")) - 1))
    row.update(recovery=None, on_hit_adv=None, on_block_adv=None)
    row["absent"] = absent
    return row


def measure(lines):
    chars, legs, again, air, nearfar, farmin = parse(lines)
    if len(chars) != 15 or len({c["char_id"] for c in chars.values()}) != 15:
        raise Refuse("expected 15 distinct characters, got %d" % len(chars))
    defenders = {c["defender_id"] for c in chars.values()}
    if len(defenders) != 1:
        raise Refuse("more than one defender: %s" % sorted(defenders))
    rows = []
    for slug in sorted(chars, key=lambda s: chars[s]["char_id"]):
        cid = chars[slug]["char_id"]
        for btn in BUTTONS:
            nf = nearfar.get((slug, btn))
            if nf is None:
                raise Refuse("%s %s: no near/far probe" % (slug, btn))
            if (slug, btn) in farmin:
                rows.append(ground_row(slug, cid, btn, "standing", "near", legs, again,
                                       "point blank (P2 poked to P1.x+20, settled by the push boxes)"))
                rows.append(ground_row(slug, cid, btn, "standing", "far", legs, again,
                                       "the closest distance that still plays the far animation (%d, 4 px steps "
                                       "down from 176)" % farmin[(slug, btn)]))
            else:
                rows.append(ground_row(slug, cid, btn, "standing", "one", legs, again,
                                       "point blank; the button has one animation at 176 and at point blank"))
            rows.append(ground_row(slug, cid, btn, "crouching", "one", legs, again, "point blank"))
        for btn in BUTTONS:
            for jump in ("neutral", "back"):
                a = air.get((slug, btn, jump))
                if a is not None:
                    rows.append(air_row(slug, cid, btn, jump, a))
    return chars, rows


# ---- the seeds, and the join from a wiki notation to a measured row -------------------------------------------------

def _wiki(cell):
    return ((cell or {}).get("cross") or {}).get("wiki", {}).get("v")


def _wiki_num(v):
    if v is None:
        return None
    v = str(v).strip()
    return int(v) if re.fullmatch(r"[+-]?\d+", v) else None


def _wiki_active(v):
    """'3,3' -> (6, 2); '5' -> (5, 1); anything else None"""
    if v is None:
        return None
    parts = str(v).strip().split(",")
    if all(re.fullmatch(r"\d+", p.strip()) for p in parts):
        return sum(int(p) for p in parts), len(parts)
    return None


def jump_of(note, notes):
    """which jump a seed's air-normal notation names: 'neutral', 'back' (a diagonal jump; the probe jumps back so the
    attack cannot reach the opponent), or None for an air COMMAND normal (J.2HK: a direction held in the air)."""
    if note.startswith("8J.") or re.fullmatch(r"J\.[LMH][PK]8", note):
        return "neutral"
    if note.startswith("9J."):
        return "back"
    m = re.fullmatch(r"J\.([LMH][PK])", note)
    if m:
        # a plain J.X is the diagonal jump, unless the same character also lists 9J.X -- then J.X is the vertical one
        return "neutral" if "9J." + m.group(1) in notes else "back"
    return None


def pick(rows_by, cid, stance, button, variant, note="", notes=()):
    """the measured row a seed key names, and why (or None, reason)"""
    if variant.startswith("cmd:") or button is None:
        return None, "throw: not a hitbox attack, not measured here"
    b = button.lower()
    if stance == "crouching":
        return rows_by.get((cid, b, "crouching", "one")), "crouching"
    if stance == "standing":
        if variant == "near":
            r = rows_by.get((cid, b, "standing", "near"))
            return (r, "near") if r else (None, "the game plays one animation for this button at 176 and at point "
                                                "blank: there is no separate close version to measure")
        r = rows_by.get((cid, b, "standing", "far")) or rows_by.get((cid, b, "standing", "one"))
        return r, "far"
    if stance == "jumping":
        jump = jump_of(note, notes)
        if jump is None:
            return None, "an air command normal (a direction held in the air): not measured here"
        r = rows_by.get((cid, b, "jumping", jump))
        return (r, jump) if r else (None, "no %s-jump leg for this character" % jump)
    return None, "unknown stance %r" % stance


def compare(rows):
    rows_by = {(r["char_id"], r["button"].lower(), r["stance"], r["variant"]): r for r in rows}
    out, moves = [], 0
    for path in sorted(FRAMES.glob("*.json")):
        doc = json.loads(path.read_text())
        by = {}
        for r in doc["rows"]:
            note = (r.get("source") or {}).get("wiki_move")
            if note is not None:
                by.setdefault(note, []).append(r)
        for note, srows in by.items():
            moves += 1
            k = srows[0]["key"]
            inter = {r["key"]["interaction"]: r for r in srows}
            m, why = pick(rows_by, doc["character_id"], k["stance"], k["button"], k["variant"] or "", note, by)
            seedrow = inter.get("whiff") or inter.get("hit") or inter.get("block")
            for cell in CELLS:
                src = inter.get("hit") if cell == "on_hit_adv" else inter.get("block") if cell == "on_block_adv" else seedrow
                w = _wiki((src or {}).get("cells", {}).get(cell))
                mv = None if m is None else m.get(cell)
                if cell == "active":
                    wa = _wiki_active(w)
                    wn = None if wa is None else wa[0]
                else:
                    wn = _wiki_num(w)
                if m is None:
                    verdict = "not measured"
                elif mv is None:
                    verdict = "measured absent"
                elif wn is None:
                    verdict = "no wiki number"
                else:
                    verdict = "agree" if wn == mv else "disagree"
                out.append({"char_id": doc["character_id"], "notation": note, "cell": cell, "wiki": w,
                            "measured": mv, "verdict": verdict, "measured_row": None if m is None else
                            "%s/%s/%s" % (m["button"], m["stance"], m["variant"]),
                            "why": why if m is None else (m.get("absent") or {}).get(cell)})
    summary = {}
    for c in CELLS:
        cnt = {}
        for o in out:
            if o["cell"] == c:
                cnt[o["verdict"]] = cnt.get(o["verdict"], 0) + 1
        summary[c] = dict(sorted(cnt.items()))
    return out, summary, moves


def build(lines):
    chars, rows = measure(lines)
    comp, summary, moves = compare(rows)
    measured_notations = {(o["char_id"], o["notation"]) for o in comp if o["measured_row"]}
    ground = [r for r in rows if r["kind"] == "ground"]
    val = {
        "attacker_jump_after_free": _tally(r["validation"]["jump_after_free"] for r in ground if r["stance"] == "standing"),
        "attacker_jump_after_free_crouching": _tally(r["validation"]["jump_after_free"] for r in ground if r["stance"] == "crouching"),
        "defender_jump_after_free": _tally([r["validation"]["defender_jump_after_free_hit"] for r in ground]
                                           + [r["validation"]["defender_jump_after_free_block"] for r in ground]),
        "again_read_on_F_minus_1_started_at": _tally(a["started"] for r in ground for a in r["validation"]["again"] if a["read"] == -1),
        "again_read_on_F_started_at": _tally(a["started"] for r in ground for a in r["validation"]["again"] if a["read"] == 0),
        "again_read_on_F_plus_1_started_at": _tally(a["started"] for r in ground for a in r["validation"]["again"] if a["read"] == 1),
        "defender_free_minus_1_is_0x02020400": _tally(
            [(r[k]["free_minus_1"] == "02020400") if (r.get(k) or {}).get("F2") is not None else None
             for k in ("hit", "block") for r in ground]),
        "attacker_free_writer": _tally(r.get("free_writer") for r in ground),
    }
    return {"meta": {"_generator": "tools/vsav_frame_data.py", "census": str(CENSUS.relative_to(ROOT)),
                     "probe": "probes/nbneo/frame-data.lua", "game": "vsav", "rom_set": "vsavj",
                     "speed": "normal (forced; every leg refereed: ticks == frames, 0xFF8116 == 0)",
                     "units": "game ticks (MainGameLoop top 0x008E0C snapshots; differences only)",
                     "defender": "P2 of every fixture is Morrigan (char_id 0x05) standing idle -- NOT the mirror "
                                 "match the wiki seeds are keyed to (defender_id = attacker)",
                     "defender_id": next(iter(chars.values()))["defender_id"],
                     "hitstop": "startup and active are measured on the whiff leg: they contain no hitstop. The hit "
                                "and guard legs' freezes are reported as hitstop and excluded from hitstun/blockstun "
                                "(hitstun_total / blockstun_total include them)",
                     "rows": len(rows), "ground_rows": len(ground), "air_rows": len(rows) - len(ground),
                     "seed_moves": moves, "seed_moves_measured": len(measured_notations)},
            "validation": val, "seed_comparison": summary, "rows": rows, "comparison": comp}


CHAR_ORDER = ("bulleta", "demitri", "gallon", "victor", "zabel", "morrigan", "anakaris", "felicia", "bishamon", "aulbath", "sasquatch",
              "qbee", "leilei", "lilith", "jedah")
NAMES = {"qbee": "Q-Bee", "leilei": "Lei-Lei"}


def tables(data):
    """{marker: wikitext}: the three tables of the wiki page, from the same rows as the JSON."""
    name = lambda s: NAMES.get(s, s.capitalize())
    val = lambda v, plus=False: "—" if v is None else ("%+d" % v if plus else str(v))
    active = lambda r: val(r["active"]) if r["active"] is None or "," not in r["active_runs"] else "%d (%s)" % (r["active"], r["active_runs"])
    rows = sorted(data["rows"], key=lambda r: CHAR_ORDER.index(r["slug"]))
    ground = ["|!character |!normal |!startup |!active |!recovery |!on hit |!on block |!hitstun |!blockstun |!guard |h"]
    air = ["|!character |!normal |!jump |!startup |!active |h"]
    for r in rows:
        if r["kind"] == "ground":
            what = {"standing": "5", "crouching": "2"}[r["stance"]] + r["button"] + {"near": " close", "far": " far"}.get(r["variant"], "")
            ground.append("|%s |%s |%s |%s |%s |%s |%s |%s |%s |%s |" % (
                name(r["slug"]), what, val(r["startup"]), active(r), val(r["recovery"]), val(r["on_hit_adv"], True), val(r["on_block_adv"], True),
                val(r["hitstun"]), val(r["blockstun"]), val(r["guard"])))
        else:
            none = r["startup"] is None
            air.append("|%s |J.%s |%s |%s |%s |" % (name(r["slug"]), r["button"], r["variant"], "no attack box" if none else r["startup"], "—" if none else active(r)))
    of = {r["char_id"]: r["slug"] for r in rows}
    dis = ["|!character |!move |!what |!wiki |!measured |h"] + ["|%s |%s |%s |%s |%s |" % (
        name(of[o["char_id"]]), o["notation"], {"on_hit_adv": "on hit", "on_block_adv": "on block"}.get(o["cell"], o["cell"]), o["wiki"],
        val(o["measured"], o["cell"].startswith("on_"))) for o in data["comparison"] if o["verdict"] == "disagree"]
    return {"GROUND": "\n".join(ground), "AIR": "\n".join(air), "DISAGREE": "\n".join(dis)}


def page_with(text, data):
    for mark, table in tables(data).items():
        a, b = "<!-- %s table: written by tools/vsav_frame_data.py -->" % mark, "<!-- end %s -->" % mark
        if text.count(a) != 1 or text.count(b) != 1:
            raise Refuse("%s has no place for the %s table" % (WIKI.name, mark))
        text = text[:text.index(a) + len(a)] + "\n\n" + table + "\n\n" + text[text.index(b):]
    return text


def _tally(values):
    out = {}
    for v in values:
        k = "absent" if v is None else str(v)
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items()))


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
        print("vsav_frame_data FAIL -- %s" % e)
        return 1
    if a.sabotage:
        data["rows"][0]["startup"] += 1
    text = json.dumps(data, indent=1) + "\n"
    if a.write:
        page = page_with(WIKI.read_text(), data)
        OUT.write_text(text)
        WIKI.write_text(page)
        print(json.dumps({"meta": data["meta"], "seed_comparison": data["seed_comparison"],
                          "validation": data["validation"]}, indent=1))
        return 0
    if OUT.exists() and OUT.read_text() == text and page_with(WIKI.read_text(), data) != WIKI.read_text():
        print("vsav_frame_data FAIL -- the tables in %s are not the measured ones" % WIKI.relative_to(ROOT))
        return 1
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_frame_data %s" % ("ok" if ok else "FAIL -- %s differs from a fresh parse of %s"
                                  % (OUT.relative_to(ROOT), CENSUS.relative_to(ROOT))))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Generate a MEASUREMENT TOUR from one observe run: the stops are the ticks and instructions that define each number.

    python3 tools/gen_tour.py [--stream .cache/observe/all/demitri-hp-standing-near.jsonl]
                              [--out probes/nbneo/tours/measure-demitri-close-5hp.lua]
    python3 tools/gen_tour.py --check      # the committed tour equals a fresh generation from the stream (when the
                                           # stream is present; exit 77 SKIPPED otherwise -- streams are .cache)

One tour today: Demitri close 5HP (anim 0x12D40A; the measured row demitri / HP / standing / near). The output is a Lua
file returning a tour table (nbneo-rr lua/tours/README.md): a literal STOPS table plus `run`, which hands it to
probes/nbneo/lib/tour-walk.lua. The walker replays the same legs (lib/legs.lua), reaches each stop, asserts the live
tick and value equal the ones embedded here, and waits for Next (headless: does not wait -- the tour is its own gate,
probes/nbneo/tour-gate.lua).

THE DB VALUES ARE EMBEDDED, NOT QUERIED. The tour runs inside nbneo, which cannot open the fact database, so every DB
value a stop shows is copied here from games/vsav/frame-data-measured.json -- the file the fact DB's normal_measured
table is built from -- and the generator REFUSES (exit 1) when the stream's own derived fact (cps2/observe/facts.py)
differs from it. So a generated tour cannot show a DB value the run it came from contradicts.

UNITS. Every number is in game ticks. At normal speed (pattern byte 0x00) the fact DB's frames_at_speed gives
frames == ticks (step 0's known answer), so the tour says "ticks (= frames at normal speed)" rather than converting.
Stdlib only.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.observe import facts, stream  # noqa: E402

MEASURED = ROOT / "games" / "vsav" / "frame-data-measured.json"
STREAM = ROOT / ".cache" / "observe" / "all" / "demitri-hp-standing-near.jsonl"
OUT = ROOT / "probes" / "nbneo" / "tours" / "measure-demitri-close-5hp.lua"
KEY = ("demitri", "HP", "standing", "near")


class Refuse(Exception):
    pass


def _exec_tick(leg, pc, reg, player):
    ev = [e for e in leg.execs if e["pc"] == pc and e.get(reg) == player]
    if not ev:
        raise Refuse("the stream's %s leg has no %s with %s = P%d" % (leg.name, pc, reg, player))
    return ev[0]["k"]


def marks(leg):
    m = {"press": facts.read_tick(leg), "anim": facts.state_tick(leg)}
    runs = facts.attack_runs(leg)
    if runs:
        m["first_active"] = runs[0][0]
        k = runs[0][0]
        while k + 1 <= len(leg.ticks) and leg.tick(k + 1)["p1"]["aid"]:
            k += 1
        m["last_active"] = k
    m["free_p1"] = facts.free_tick(leg, 1, m["anim"])
    C = facts.contact_tick(leg)
    if C is not None:
        m["contact"] = C
        m["hitstop"] = facts.hitstop_writes(leg)[-1][0]
        m["free_p2"] = facts.free_tick(leg, 2, C)
    return m


def lua(v, ind=""):
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return ("0x%06X" % v) if v >= 0x10000 else str(v)
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, list):
        return "{ " + ", ".join(lua(x) for x in v) + " }"
    if isinstance(v, dict):
        parts = []
        for k, x in v.items():
            key = k if k.isidentifier() else "[%s]" % json.dumps(k)
            parts.append("%s = %s" % (key, lua(x)))
        return "{ " + ", ".join(parts) + " }"
    raise TypeError(type(v))


def build(stream_path):
    s = stream.read(stream_path)
    rows = json.loads(MEASURED.read_text())["rows"]
    ref = next(r for r in rows if (r["slug"], r["button"], r["stance"], r["variant"]) == KEY)
    got = facts.ground_row(s)
    for c in ("anim", "startup", "active", "active_runs", "box_ids", "recovery", "hitstop", "hitstun", "on_hit_adv",
              "hit_outcome", "ticks.read", "ticks.free"):
        if facts.cell(got, c) != facts.cell(ref, c):
            raise Refuse("the stream derives %s = %r, frame-data-measured.json holds %r"
                         % (c, facts.cell(got, c), facts.cell(ref, c)))
    wh, hit = s.leg("whiff"), s.leg("hit")
    mw, mh = marks(wh), marks(hit)
    if mw["last_active"] - mw["first_active"] + 1 != ref["active"]:
        raise Refuse("the active ticks are not one contiguous span; this tour's 'end of active' stop assumes one")
    if ref["hits"] != 1:
        raise Refuse("this tour assumes one contact")
    ids = ref["box_ids"].split(",")
    anim = int(ref["anim"], 16)
    stops = []

    def add(**kw):
        stops.append(kw)

    # ---- whiff leg: startup, active, recovery --------------------------------------------------------------------
    add(name="press", leg="whiff", mark="press", tick=mw["press"],
        says="5HP is READ: the press word +0x126 has a button bit. This is tick 1 of every count.",
        why="frame-data reads R from the edge word the game writes at 0x0221B4, not from the pad.",
        show=["p1.press", "p1.held"])
    add(name="anim start", leg="whiff", mark="anim", tick=mw["anim"],
        says="the normal starts on the read tick: +0x06 = 0x0A and the animation record is 0x%06X (close 5HP)." % anim,
        why="the anim pointer +0x1C picks the close or far version; the DB keys the row by it.",
        show=["p1.status2", "p1.anim"], db={"p1.status2": 0x0A, "p1.anim": anim})
    add(name="startup", leg="whiff", mark="first_active", tick=mw["first_active"],
        says="the first tick whose animation frame carries an attack id (anim+0x0A = 0x%s): startup = A1 - R + 1." % ids[0],
        why="the collision returns at once while that byte is 0 (phobos attack_vs_hurt), so it is the game's own gate.",
        show=["p1.aid", "p1.anim"], db={"p1.aid": int(ids[0], 16)},
        fact={"name": "startup", "db": ref["startup"], "unit": "tick",
              "terms": [[1, "whiff.first_active"], [-1, "whiff.press"], [1, 1]]})
    add(name="end of active", leg="whiff", mark="last_active", tick=mw["last_active"],
        says="the last tick with an attack id (0x%s); the run lengths are %s." % (ids[-1], ref["active_runs"]),
        why="measured on the whiff leg: P2 was teleported away on S, so no hitstop stretches the boxes.",
        show=["p1.aid"], db={"p1.aid": int(ids[-1], 16)},
        fact={"name": "active", "db": ref["active"], "unit": "tick",
              "terms": [[1, "whiff.last_active"], [-1, "whiff.first_active"], [1, 1]]})
    add(name="attacker free write", leg="whiff", mark="exec", pc="free_stand", reg="a6", player=1,
        tick=_exec_tick(wh, "free_stand", "a6", 1),
        says="0x026D54 returns P1 to +0x05 = 0 during this tick (a6 = P1).",
        why="one of the three instructions that end an action (upstream K11); the next snapshot is the free tick.",
        show=["p1.state"])
    add(name="attacker free", leg="whiff", mark="free_p1", tick=mw["free_p1"],
        says="P1 is FREE: +0x05 = +0x06 = 0. Nothing starts on this tick, a normal on the next: recovery = F - A_last.",
        why="the 'again' legs: a button read ON the free tick never starts (0 of 233), read on free+1 always does.",
        show=["p1.state"],
        fact={"name": "recovery", "db": ref["recovery"], "unit": "tick",
              "terms": [[1, "whiff.free_p1"], [-1, "whiff.last_active"]]})
    # ---- hit leg: contact, hitstop, reaction, both frees, advantage ----------------------------------------------
    add(name="collision", leg="hit", mark="exec", pc="collision", reg="a1", player=2,
        tick=_exec_tick(hit, "collision", "a1", 2),
        says="0x0182D8: the collision registers the hit and writes the defender's +0x04 = 0x02020000 (a1 = P2). "
             "It runs late in tick %d; the snapshots see it from tick %d (= C)." % (_exec_tick(hit, "collision", "a1", 2),
                                                                                _exec_tick(hit, "collision", "a1", 2) + 1),
        why="collision is step 12 of the tick, after the animation stepped onto the active frame -- so the attack id "
            "and the contact show up in the same snapshot.",
        show=["p2.state", "p1.aid"])
    add(name="hitstop (attacker)", leg="hit", mark="exec", pc="hitstop_attacker", reg="a1", player=2,
        tick=_exec_tick(hit, "hitstop_attacker", "a1", 2),
        says="0x0188FE writes the attacker's +0x5C from the table at 0x0195A2.",
        why="the same tick as the collision, before the defender's reaction.", show=["p1.hitstop"])
    add(name="hitstop (defender)", leg="hit", mark="exec", pc="hitstop_defender", reg="a1", player=2,
        tick=_exec_tick(hit, "hitstop_defender", "a1", 2),
        says="0x018902 writes the defender's +0x5C: both players freeze for the same count.",
        why="the freeze stops Animate_Frame, not the update: both keep reading input.", show=["p2.hitstop"])
    add(name="contact", leg="hit", mark="contact", tick=mh["contact"],
        says="C: the defender's snapshot shows +0x05 = 2 (hurt-or-guard), and +0x54 is not 0xFF: a hit, not a guard.",
        why="C is the first snapshot after the collision's tick; +0x54 = 0xFF (0x0183FC, the guarded branch) is a guard.",
        show=["p2.status1", "p2.hit_type", "p2.hitstop", "p1.hitstop"], db={"p2.hitstop": ref["hitstop"]},
        fact={"name": "hitstop", "db": ref["hitstop"], "unit": "tick",
              "read": {"mark": "hit.hitstop", "path": "p2.hitstop"}})
    add(name="defender reaction", leg="hit", mark="exec", pc="reaction", reg="a6", player=2,
        tick=_exec_tick(hit, "reaction", "a6", 2),
        says="0x02383C: the defender's reaction tests +0x54 (0xFF = guard) and takes the hit branch (a6 = P2).",
        why="it runs the tick AFTER the collision. Measured over the 407-row run: on every hit leg (286) and on NO guarded "
            "leg (362) -- a guard reaches 0x02393A without passing this compare [OPEN: from where].",
        show=["p2.hit_type", "p2.r140"])
    add(name="defender free write", leg="hit", mark="exec", pc="free_stand", reg="a6", player=2,
        tick=_exec_tick(hit, "free_stand", "a6", 2),
        says="0x026D54 returns P2 to +0x05 = 0 (a6 = P2): hitstun ends this tick.", show=["p2.state"])
    add(name="defender free", leg="hit", mark="free_p2", tick=mh["free_p2"],
        says="P2 is FREE (F2). hitstun = F2 - last contact - hitstop.",
        why="the tick before F2 carries the free-1 signature 0x02020400 on every leg that reached it.",
        show=["p2.state"],
        fact={"name": "hitstun", "db": ref["hitstun"], "unit": "tick",
              "terms": [[1, "hit.free_p2"], [-1, "hit.hitstop"], [-1, {"mark": "hit.hitstop", "path": "p2.hitstop"}]]})
    add(name="attacker free write (hit)", leg="hit", mark="exec", pc="free_stand", reg="a6", player=1,
        tick=_exec_tick(hit, "free_stand", "a6", 1),
        says="0x026D54 returns P1 to +0x05 = 0 (a6 = P1) -- later than on the whiff, by the hitstop.", show=["p1.state"])
    add(name="advantage", leg="hit", mark="free_p1", tick=mh["free_p1"],
        says="P1 is FREE (F). on-hit advantage = F2 - F: negative, P2 acts first.",
        why="both sides use the same byte rule and can start a normal one tick after their free tick.",
        show=["p1.state"],
        fact={"name": "on_hit_adv", "db": ref["on_hit_adv"], "unit": "tick",
              "terms": [[1, "hit.free_p2"], [-1, "hit.free_p1"]]})
    order = {"whiff": 0, "hit": 1}
    stops.sort(key=lambda st: (order[st["leg"]], st["tick"], 1 if st["mark"] == "exec" else 0))
    sc = dict(s.scenario)
    sc.pop("legs", None)
    return s, ref, stops, sc


HEAD = '''-- GENERATED by tools/gen_tour.py -- do not edit; regenerate. The STOPS below are DATA: ticks and instructions from
-- ONE observe run, and DB values copied from games/vsav/frame-data-measured.json (the source of the fact DB's
-- normal_measured rows) -- embedded because nbneo cannot open the fact database. The generator refused unless the
-- run's own derived facts equal those DB values.
--
--   run:    %(run)s
--   rom:    zip sha256 %(sha)s
--   speed:  pattern byte 0x%(speed)02X (normal). Every number is in game TICKS; at normal speed frames == ticks
--           (the fact DB's frames_at_speed, speed byte 0).
--
-- WATCH IT (GUI): see probes/nbneo/tour-define.lua -- it defines this tour in a running nbneo, then Tours > START.
-- GATE IT (headless): probes/nbneo/tour-gate.lua runs `run` with nobody watching; every stop must be reached and
-- every live value must equal the embedded one.
local function here()
  local src = debug.getinfo(1, 'S').source
  return (src:sub(1, 1) == '@') and src:sub(2):match('^(.*)/[^/]*$') or '.'
end
local DIR = here() .. '/..'

local SCENARIO = %(scenario)s

local STOPS = {
%(stops)s}

local TOUR = { name = %(name)s, scenario = SCENARIO, legs = { 'whiff', 'hit' }, stops = STOPS, overlay = 'hitboxes' }

local function run(t)
  TOUR.run_line = debug.getinfo(1, 'S').linedefined     -- the line the Tours panel must highlight
  return dofile(DIR .. '/lib/tour-walk.lua').walk(t, TOUR)
end

return {
  name = %(name)s,
  what = %(what)s,
  fixture = 'fixtures/vsavj/vsavj_p1_%(slug)s.nbs',
  set = 'vsavj',
  deadline = 2000000,
  min_state_changes = -1,
  cards = false,
  overlay = 'hitboxes',
  layout = 'game',
  view = { { 'Game', 0.0, 0.0, 0.60, 1.0 }, { 'Tours', 0.60, 0.0, 0.40, 1.0 } },
  -- a capture of this tour must see the Tours panel draw its source: without this the panel can clip, publish no
  -- region, and the source_line assert has nothing to assert while the run still exits 0 (measured 2026-10-06)
  regions = { 'tour_source' },
  -- and the source must be LEGIBLE, not merely present: nbneo-rr measured a 572x10 sliver passing a present-only check
  properties = function(c) return require('lua.kit.oracle').drew(c, 'tour_source', nil, 120) end,
  setup = function(t)
    t.scenario = SCENARIO
    t.db = { startup = %(startup)d, active = %(active)d, recovery = %(recovery)d, hitstop = %(hitstop)d,
             hitstun = %(hitstun)d, on_hit_adv = %(adv)d }
  end,
  run = run,
}
'''


def render(s, ref, stops, sc):
    lines = []
    for st in stops:
        lines.append("  %s,\n" % lua(st))
    return HEAD % {
        "run": s.run, "sha": (s.header.get("rom") or {}).get("zip_sha256"), "speed": s.header["speed_expected"],
        "scenario": lua(sc), "stops": "".join(lines), "name": json.dumps("tour/measure-demitri-close-5hp"),
        "what": json.dumps("how gouki measures Demitri close 5HP: startup %d, active %d, recovery %d, hitstop %d, "
                           "hitstun %d, on hit %+d -- every stop a game byte or an instruction"
                           % (ref["startup"], ref["active"], ref["recovery"], ref["hitstop"], ref["hitstun"],
                              ref["on_hit_adv"])),
        "slug": sc["slug"], "startup": ref["startup"], "active": ref["active"], "recovery": ref["recovery"],
        "hitstop": ref["hitstop"], "hitstun": ref["hitstun"], "adv": ref["on_hit_adv"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stream", default=str(STREAM))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not Path(a.stream).exists():
        print("gen_tour: SKIPPED -- no stream %s (python3 tools/observe_run.py --run --chars demitri --name all)"
              % a.stream)
        return 77
    try:
        text = render(*build(a.stream))
    except (Refuse, stream.Refused) as e:
        print("gen_tour FAIL -- %s" % e)
        return 1
    out = Path(a.out)
    if a.check:
        ok = out.exists() and out.read_text() == text
        print("gen_tour %s" % ("ok" if ok else "FAIL -- %s differs from a fresh generation" % out))
        return 0 if ok else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print("gen_tour: wrote %s (%d stops)" % (out.relative_to(ROOT), text.count("\n  { name = ")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Facts derived from an observe stream: ONE function per fact, each with its unit and its written definition.

The definitions are tools/vsav_frame_data.py's, cell for cell (and the wiki tiddler "VSAV Frame Data -- Measured at
Normal Speed, Every Boundary a Game Byte", "What the numbers mean"), so the regression in tools/observe_run.py can
demand the same numbers as games/vsav/frame-data-measured.json:

    startup       = A1 - R + 1          (whiff leg; R = read tick, A1 = first tick with a non-zero attack id)
    active        = sum of the attack-id run lengths (whiff leg)
    recovery      = F - A_last          (whiff leg; F = the attacker's free tick)
    on_hit_adv    = F2 - F              (hit leg; F2 = the defender's free tick)  -- ABSENT on a knockdown / launch
    on_block_adv  = F2 - F              (the guarding leg: standing if it guarded, else crouching)
    hitstop       = the defender's +0x5C at the final contact
    hitstun       = F2 - C_last - hitstop;   hitstun_total = F2 - C
    blockstun / blockstun_total: as hitstun, on the guarding leg

UNITS. Every fact declares `tick`, `frame` or `input` (FACTS[name].unit). Ticks are game ticks (MainGameLoop tops),
which do not depend on game speed; a `frame` or `input` fact is per drawn frame or per pad sample and may only be
compared between streams recorded at the same speed byte (comparable()). Stdlib only.

A fact that cannot be computed is None (ABSENT), never 0.
"""
FACTS = {}


def fact(unit, definition):
    assert unit in ("tick", "frame", "input")

    def wrap(fn):
        fn.unit, fn.definition = unit, definition
        FACTS[fn.__name__] = fn
        return fn
    return wrap


def comparable(name, header_a, header_b):
    """(ok, why): may fact `name` from stream A be compared with the same fact from stream B?"""
    unit = FACTS[name].unit
    if unit == "tick":
        return True, "tick facts are speed-independent"
    sa, sb = header_a.get("speed_expected"), header_b.get("speed_expected")
    if sa is None or sb is None or sa != sb:
        return False, "REFUSED: %s is a %s fact and the speed bytes differ (%r vs %r)" % (name, unit, sa, sb)
    return True, "same speed byte 0x%02X" % sa


# ---- the boundaries: which tick each game byte marks ---------------------------------------------------------------

def _st1(s):
    return (s >> 16) & 0xFF        # +0x05


def _sub(s):
    return (s >> 8) & 0xFF         # +0x06


def _free(s):
    return _st1(s) == 0 and _sub(s) == 0


def read_tick(leg):
    """R: the first tick whose press word (+0x126) has a button bit (mask 0x7700)"""
    return next((t["k"] for t in leg.ticks if t["p1"]["press"] & 0x7700), None)


def state_tick(leg, air=False):
    """S: ground -- the first tick with +0x06 == 0x0A; air -- the first tick at or after R with IS_ATTACKING set"""
    R = read_tick(leg)
    for t in leg.ticks:
        if not air and _sub(t["p1"]["state"]) == 0x0A:
            return t["k"]
        if air and R is not None and t["k"] >= R and t["p1"]["attacking"]:
            return t["k"]
    return None


def airborne_tick(leg):
    return next((t["k"] for t in leg.ticks if t["p1"]["air"] != 0), None)


def landing_tick(leg):
    """the first tick after take-off with AIR_STATE back to 0"""
    a = airborne_tick(leg)
    if a is None:
        return None
    return next((t["k"] for t in leg.ticks if t["k"] > a and t["p1"]["air"] == 0), None)


def attack_runs(leg, air=False):
    """[(first, last, id)]: maximal runs of ticks with the same non-zero attack id (anim record +0x0A), from R.
    In the air the walk stops one tick after landing, as frame-data.lua's does."""
    R = read_tick(leg)
    runs, last, land = [], None, None
    airborne = airborne_tick(leg) if air else None
    for t in leg.ticks:
        k = t["k"]
        if k < (R or 1):
            continue
        b = t["p1"]["aid"]
        if b:
            if last == k - 1 and runs[-1][2] == b:
                runs[-1][1] = k
            else:
                runs.append([k, k, b])
            last = k
        if air and land is not None and k > land:
            break
        if air and airborne is not None and k > airborne and t["p1"]["air"] == 0 and land is None:
            land = k
    return [tuple(r) for r in runs]


def free_tick(leg, player, after):
    """the first tick after `after` with that player's +0x05 == 0 and +0x06 == 0"""
    if after is None:
        return None
    key = "p%d" % player
    return next((t["k"] for t in leg.ticks if t["k"] > after and _free(t[key]["state"])), None)


def contact_tick(leg):
    """C: the first tick with the defender's +0x05 == 2 (hurt-or-guard)"""
    return next((t["k"] for t in leg.ticks if _st1(t["p2"]["state"]) == 2), None)


def hitstop_writes(leg):
    """[(tick, attacker +0x5C, defender +0x5C)] each time the attacker's hitstop rises, from C"""
    C = contact_tick(leg)
    if C is None:
        return []
    out, prev = [], 0
    for t in leg.ticks:
        if t["k"] < C:
            continue
        f = t["p1"]["hitstop"]
        if f > prev:
            out.append((t["k"], f, t["p2"]["hitstop"]))
        prev = f
    return out


def outcome(leg):
    """'whiff' (no contact), 'guarded' (+0x54 == 0xFF at contact) or 'hit'"""
    if leg is None:
        return "whiff"
    C = contact_tick(leg)
    if C is None:
        return "whiff"
    return "guarded" if leg.tick(C)["p2"]["hit_type"] == 0xFF else "hit"


def reaction_kinds(leg):
    """the defender's +0x140 values over C+1 .. F2-1, as sorted hex strings"""
    C = contact_tick(leg)
    F2 = free_tick(leg, 2, C)
    if C is None:
        return []
    end = F2 if F2 is not None else len(leg.ticks) + 1
    return sorted({"%02X" % t["p2"]["r140"] for t in leg.ticks if C < t["k"] < end})


# ---- the facts --------------------------------------------------------------------------------------------------

@fact("tick", "first tick with a non-zero attack id - read tick + 1, on the whiff leg (no hitstop)")
def startup(leg, air=False):
    R, runs = read_tick(leg), attack_runs(leg, air)
    return runs[0][0] - R + 1 if R is not None and runs else None


@fact("tick", "ticks with a non-zero attack id, on the whiff leg")
def active(leg, air=False):
    runs = attack_runs(leg, air)
    return sum(b - a + 1 for a, b, _ in runs) if runs and read_tick(leg) is not None else None


@fact("tick", "the attack-id run lengths, split where the id changes")
def active_runs(leg, air=False):
    runs = attack_runs(leg, air)
    return ",".join(str(b - a + 1) for a, b, _ in runs) if runs and read_tick(leg) is not None else None


@fact("tick", "the attack ids of the runs (anim record +0x0A, data view)")
def box_ids(leg, air=False):
    runs = attack_runs(leg, air)
    return ",".join("%02X" % x for _, _, x in runs) if runs and read_tick(leg) is not None else None


@fact("tick", "attacker free tick - last attack-id tick, on the whiff leg")
def recovery(leg):
    R, runs = read_tick(leg), attack_runs(leg)
    F = free_tick(leg, 1, state_tick(leg))
    return F - runs[-1][1] if R is not None and runs and F is not None else None


@fact("tick", "defender free tick - attacker free tick, on the leg given")
def advantage(leg):
    C = contact_tick(leg)
    F, F2 = free_tick(leg, 1, state_tick(leg)), free_tick(leg, 2, C)
    return F2 - F if F is not None and F2 is not None else None


@fact("tick", "the defender's +0x5C at the final contact")
def hitstop(leg):
    hs = hitstop_writes(leg)
    return hs[-1][2] if hs else None


@fact("tick", "the attacker's +0x5C at the final contact")
def hitstop_attacker(leg):
    hs = hitstop_writes(leg)
    return hs[-1][1] if hs else None


@fact("tick", "defender free tick - final contact tick - hitstop (the freeze excluded)")
def stun(leg):
    hs = hitstop_writes(leg)
    F2 = free_tick(leg, 2, contact_tick(leg))
    return F2 - hs[-1][0] - hs[-1][2] if hs and F2 is not None else None


@fact("tick", "defender free tick - first contact tick (freezes included)")
def stun_total(leg):
    C = contact_tick(leg)
    F2 = free_tick(leg, 2, C)
    return F2 - C if C is not None and F2 is not None else None


@fact("tick", "separate contacts: how many times the attacker's hitstop was written up")
def contacts(leg):
    return len(hitstop_writes(leg))


@fact("tick", "the defender's pushback cursor +0x164 reached over C+1 .. F2-1")
def pushback_cursor(leg):
    C = contact_tick(leg)
    if C is None:
        return None
    F2 = free_tick(leg, 2, C)
    end = F2 if F2 is not None else len(leg.ticks) + 1
    return max([t["p2"]["pushback"] for t in leg.ticks if C < t["k"] < end] or [0])


@fact("tick", "the defender's +0x59 (strength received) on the tick after contact")
def pushback_strength(leg):
    C = contact_tick(leg)
    if C is None:
        return None
    return leg.tick(min(len(leg.ticks), C + 1))["p2"]["s59"]


@fact("input", "read tick - press frame: how many pad samples after the press frame the edge is consumed")
def read_after_press(leg):
    R, press = read_tick(leg), (leg.spec or {}).get("press")
    return R - press if R is not None and press is not None else None


@fact("tick", "the game tick a registered PC first ran in, by the player its a6 points at (None = any)")
def exec_tick(leg, pc, player=None):
    ev = leg.events(pc, player)
    return ev[0]["k"] if ev else None


# ---- rows in tools/vsav_frame_data.py's shape -------------------------------------------------------------------

def _hex6(v):
    return None if v is None else "%06X" % v


def ground_row(stream):
    """the frame-data cells of one ground scenario (legs whiff, hit, blocks, blockc)"""
    wh, hit = stream.leg("whiff"), stream.leg("hit")
    bs, bc = stream.leg("blocks"), stream.leg("blockc")
    S = state_tick(wh)
    row = {"anim": _hex6(wh.tick(S)["p1"]["anim"]) if S else None, "distance": wh.spec.get("dist"),
           "startup": startup(wh), "active": active(wh), "active_runs": active_runs(wh), "box_ids": box_ids(wh),
           "recovery": recovery(wh)}
    runs = attack_runs(wh)
    row["ticks"] = {"read": read_tick(wh), "state": S, "free": free_tick(wh, 1, S),
                    "active": ",".join("%d-%d:%02X" % r for r in runs) or None}
    oh = outcome(hit)
    row["hit_outcome"] = oh
    if oh == "hit":
        kinds = reaction_kinds(hit)
        row.update(hits=contacts(hit), hitstop=hitstop(hit))
        if set(kinds) & {"04", "0A"}:
            row.update(hit_kind="knockdown" if "0A" in kinds else "launch", on_hit_adv=None, hitstun=None,
                       hitstun_total=None)
        else:
            row.update(hit_kind="hitstun", on_hit_adv=advantage(hit), hitstun=stun(hit), hitstun_total=stun_total(hit))
    else:
        row.update(hits=None, hitstop=None, hit_kind=None, on_hit_adv=None, hitstun=None, hitstun_total=None)
    os_, oc = outcome(bs), outcome(bc)
    row["guard_standing"], row["guard_crouching"] = os_, oc
    row["guard"] = {("guarded", "guarded"): "mid", ("hit", "guarded"): "low", ("guarded", "hit"): "high"}.get((os_, oc))
    g = bs if os_ == "guarded" else (bc if oc == "guarded" else None)
    if g is not None:
        row.update(block_leg="standing" if g is bs else "crouching", on_block_adv=advantage(g), blockstun=stun(g),
                   blockstun_total=stun_total(g), block_hitstop=hitstop(g),
                   pushback={"strength_59": pushback_strength(g), "cursor_164": pushback_cursor(g)})
    else:
        row.update(on_block_adv=None, blockstun=None, blockstun_total=None, block_hitstop=None, pushback=None)
    return row


def air_row(stream):
    leg = stream.leg("air")
    S = state_tick(leg, air=True)
    runs = attack_runs(leg, air=True)
    land = landing_tick(leg)
    row = {"anim": _hex6(leg.tick(S)["p1"]["anim"]) if S else None,
           "startup": startup(leg, True), "active": active(leg, True), "active_runs": active_runs(leg, True),
           "box_ids": box_ids(leg, True),
           "ticks": {"read": read_tick(leg), "airborne": airborne_tick(leg), "landing": land,
                     "active": ",".join("%d-%d:%02X" % r for r in runs) or None}}
    if runs and read_tick(leg) is not None:
        row["active_cut_by_landing"] = bool(land and runs[-1][1] >= land - 1)
    return row


# the cells the regression compares, per kind (dotted = nested)
GROUND_CELLS = ("anim", "distance", "startup", "active", "active_runs", "box_ids", "recovery", "ticks.read",
                "ticks.state", "ticks.free", "ticks.active", "hit_outcome", "hits", "hitstop", "hit_kind",
                "on_hit_adv", "hitstun", "hitstun_total", "guard_standing", "guard_crouching", "guard", "block_leg",
                "on_block_adv", "blockstun", "blockstun_total", "block_hitstop", "pushback")
AIR_CELLS = ("anim", "startup", "active", "active_runs", "box_ids", "active_cut_by_landing", "ticks.read",
             "ticks.airborne", "ticks.landing", "ticks.active")


def cell(row, name):
    v = row
    for part in name.split("."):
        if not isinstance(v, dict) or part not in v:
            return None
        v = v[part]
    return v

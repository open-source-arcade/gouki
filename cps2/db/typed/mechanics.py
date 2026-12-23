"""Character mechanics: jumps, knockdown / wakeup, reversals -- and the list of what is still to measure.

  jump_kinematics  per character and jump direction, the four longwords Jump_StartUp copies into the player: X and Y
                   velocity and acceleration (65536 = 1 px/tick). READ FROM THE ROM BYTES (the `rom` table, the view
                   the pack names) at the pack's [jump] table address -- not from the tiddler that published them;
                   known.py compares the two.  [ROM]
  prejump          ticks from the jump input to leaving the ground. Two sources side by side, never merged: phobos's
                   NEUTRAL-jump table as the imported phobos-docs tiddler states it [SOURCE], and this repo's own
                   measurement for all three directions [MEASURED, probes/nbneo/jump-timing.lua at normal speed].
                   `boundary` says what each counts; they differ by a constant, which known.py pins.
  jump_timing      per character and direction, MEASURED at normal speed (the pack's [jump] timing file): prejump,
                   airtime, landing animation, the first tick a held stick jumps again, and whether a normal starts on
                   the landing tick -- plus `airtime_predicted`, computed here from the ROM kinematics by the
                   integration Physics_IntegrateAndGroundTest (0x0273E2) performs. Anakaris's neutral up is his
                   FLOAT, not a jump: its own row, kind 'float', and its phases in jump_float_phase.  [MEASURED]
  reversal_test    per character, the special the reversal sweep pressed on a knockdown and when it was first
                   accepted: the TICK rule (which state the button's tick starts in) and the per-FRAME offset the
                   tiddler keeps "as measured" -- that offset is a frame-sampling artefact (the tiddler's own
                   2026-10-04 correction), so it is flagged `frame_sampled`, never the comparable number.  [MEASURED]
                   "Reversal" here is the user's meaning: a special on the FIRST actionable frame, never the roll.
  roll_slide       the tech-roll slide length per character, from phobos's whole-cast measurement; the characters it
                   could not publish are rows with slide NULL and the reason.  [SOURCE]
  getup_leg        per character and knockdown (three no-input moments of the kd fixtures' knockdown, and three
                   knockdowns driven from round start: P2 Morrigan's 2+HK, 6+HP throw and 623+HP), MEASURED at normal
                   speed (the pack's [wakeup] getup file): the hit type, the knockdown machine's ground phase and the
                   down-time GroundRollCheck loaded for it, and the get-up length.  [MEASURED]
  getup            per character, the get-up length all its legs agree on (standing - the hand-off into the downed /
                   get-up machine), whether the get-up has the 0x02020400 last tick, and beside it the ROM's get-up
                   animation read through the pack's [wakeup] directory: its total duration, and the ticks before its
                   first frame whose flag byte (+0x03) is negative (Q-Bee's handler stops on that flag).  [MEASURED]
  to_measure      the gaps, by priority: the table in the fact-database tiddler, rows for this game.  [OPEN]

Every table is parsed from a tracked file named by the game pack ([jump], [wakeup]); a pack without those keys gets
no rows -- absence, never zeros.
"""
import re

from . import builder, insert

SCHEMA = """
CREATE TABLE jump_kinematics (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    direction TEXT NOT NULL,            -- neutral | forward | back (the 16-byte entry 0 / 1 / 2)
    x_vel INTEGER NOT NULL, x_accel INTEGER NOT NULL,       -- s32, 65536 = 1 px/tick; X is mirrored by facing
    y_vel INTEGER NOT NULL, y_accel INTEGER NOT NULL,       -- s32; y_vel is the take-off rise, y_accel gravity
    addr INTEGER NOT NULL,              -- ROM address of the entry (read through the pack's view)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, direction));
CREATE TABLE prejump (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    ticks INTEGER,                      -- NULL where the row is not comparable (see caveat)
    ticks_as_written INTEGER,           -- the source's number, kept even when it is not comparable
    jump TEXT NOT NULL,                 -- which jump: neutral | forward | back
    boundary TEXT NOT NULL,             -- what is counted: SOURCE rows phobos's own wording, MEASURED rows the game's
                                        -- input read (+0x06 = 6) to AIR_STATE (+0x38) non-zero
    caveat TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, jump, evidence));
CREATE TABLE jump_timing (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    direction TEXT NOT NULL,            -- neutral | forward | back
    kind TEXT NOT NULL,                 -- 'jump' | 'float' (Anakaris's neutral up)
    prejump_ticks INTEGER NOT NULL,     -- input read (jump state +0x06 = 6) to AIR_STATE non-zero; float: float entry
    airtime_ticks INTEGER NOT NULL,     -- AIR_STATE non-zero to the landing tick (AIR_STATE cleared by the ground test)
    airtime_predicted INTEGER,          -- from jump_kinematics y_vel / y_accel by 0x0273E2's integration; NULL without ROM
    landing_ticks INTEGER,              -- landing tick to the sub-state leaving 6 (the landing animation, LANDED_STATE 4)
    rejump_ticks INTEGER,               -- landing tick to a NEW jump state with the stick held from the landing frame
    attack_on_landing_tick INTEGER NOT NULL,  -- 1 = LP read on the landing tick started a ground normal that tick
    takeoff_y_vel INTEGER NOT NULL,     -- Y_VELOCITY live at take-off (s32, 65536 = 1 px/tick); joins jump_kinematics.y_vel
    peak_px INTEGER NOT NULL,           -- highest Y above the floor seen, pixels
    moved_x INTEGER,                    -- P1 X poked before the leg (a forward jump that would cross the opponent); else NULL
    air_jump INTEGER,                   -- 1 = UP pressed again in the air started a second take-off (LANDED_STATE 0x12,
                                        -- 0x0272F6); 0 = it did not; NULL = not tested (forward / back rows)
    air_jump_airtime INTEGER,           -- with the air jump: take-off to landing, ticks (UP pressed 15 frames after take-off)
    note TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, direction));
CREATE TABLE jump_float_phase (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL,           -- 0-based, in time order
    counter INTEGER NOT NULL,           -- +0x153, the Float-State Action Counter, during this phase
    ticks INTEGER NOT NULL,             -- how long it held, airborne ticks only
    timer_first INTEGER NOT NULL, timer_last INTEGER NOT NULL,  -- +0x152, the Float-State Timer, at each end
    hover_px INTEGER,                   -- Y above the floor through the phase, when constant
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, ordinal));
CREATE TABLE reversal_test (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    motion_kind TEXT NOT NULL,          -- 'single button' | 'charge'
    move TEXT NOT NULL,                 -- input and name as the sweep pressed it (214+P Basket, [4]6+P High Missile)
    accepted INTEGER NOT NULL,          -- 1 = it came out as a reversal in the sweep
    first_tick TEXT,                    -- the tick rule: 'get-up last tick (0x02020400)' | 'first standing tick'
    first_frame TEXT,                   -- the tiddler's per-frame column, verbatim (F+0, F−1, F+24 = frame 61, never)
    frame_offset INTEGER,               -- F+n as a number; NULL when never accepted
    frame_sampled INTEGER NOT NULL,     -- 1 = a per-frame figure: subject to the tick/frame sampling artefact
    note TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, motion_kind));
CREATE TABLE roll_slide (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    slide_ticks INTEGER,                -- NULL = not published (status says why)
    status TEXT NOT NULL,               -- 'measured' | 'no phase 6' | 'suspect, not published'
    reading INTEGER,                    -- for a suspect row, the short duration the probe read (not a slide)
    handler TEXT,                       -- the roll handler cell, verbatim
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id));
CREATE TABLE getup_leg (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    leg TEXT NOT NULL,                  -- kd_air | kd_down | kd_getup (the fixture's knockdown, no input, from three
                                        -- moments) | drive_sweep | drive_throw | drive_blade (driven from round start)
    attack TEXT NOT NULL,               -- what knocked P1 down: P2 Morrigan's 2+HK / 6+HP throw / 623+HP Shadow Blade
    hit_type INTEGER NOT NULL,          -- +0x54 GET_HIT_TYPE: at contact (the assigner 0x02384E) for a driven leg, at
                                        -- the load for a fixture leg
    knockdown_type INTEGER NOT NULL,    -- +0x5A KNOCKDOWN_TYPE
    machine INTEGER,                    -- +0x140 before the hand-off: 4 the knockdown machine, 14 (0x0E) thrown; NULL
                                        -- when the leg was loaded already inside the get-up
    down_time INTEGER,                  -- +0x26 as GroundRollCheck (0x027D1A) loaded it: table 0x028BE0[hit_type]
    ground_ticks INTEGER,               -- the landing to the hand-off (0x027D52); equals down_time on every row
    getup_ticks INTEGER,                -- the hand-off (+0x140 = 0x0A) to the first standing tick (+0x04/05 = 0x0200);
                                        -- NULL when the leg was loaded after the hand-off
    getup_last INTEGER NOT NULL,        -- 1 = the get-up's last tick reads 0x02020400 (one tick, then standing)
    hit_to_standing INTEGER,            -- driven legs: the assigner's tick to the first standing tick
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, leg));
CREATE TABLE getup (
    game TEXT NOT NULL, char_id INTEGER NOT NULL,
    getup_ticks INTEGER NOT NULL,       -- the one value every leg with a hand-off measured (getup_leg.getup_ticks)
    legs INTEGER NOT NULL,              -- how many legs measured it
    hit_types TEXT NOT NULL,            -- the distinct hit types among them, ascending
    getup_last INTEGER NOT NULL,        -- 1 = has the 0x02020400 last tick; 0 = goes straight to standing (Q-Bee)
    anim_ticks INTEGER,                 -- ROM: the get-up animation's frame durations summed to its last frame (record
                                        -- flag 0x40); NULL when it loops (flag 0x80) instead
    anim_ticks_to_flag INTEGER,         -- ROM: durations before its first frame whose byte +0x03 is negative; NULL if
                                        -- no frame's is
    anim_addr INTEGER,                  -- ROM address of that animation (directory[char_id] + its word offset)
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id));
CREATE TABLE to_measure (
    game TEXT NOT NULL, priority INTEGER NOT NULL, domain TEXT NOT NULL, item TEXT NOT NULL,
    how TEXT,                           -- the probe or tool that would fill it, where one exists
    fills TEXT,                         -- the table.column it would fill
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, item));

-- jumps side by side: take-off rise and gravity in pixels, drift, the MEASURED prejump / airtime / landing, the
-- ROM's predicted airtime beside the measured one, and phobos's neutral prejump for comparison
CREATE VIEW jump_compare AS
SELECT j.game, j.char_id, ch.name, j.direction,
       round(j.x_vel / 65536.0, 3) AS x_px, round(j.y_vel / 65536.0, 3) AS rise_px,
       round(j.y_accel / 65536.0, 4) AS gravity_px, round(j.x_accel / 65536.0, 4) AS drift_px,
       t.kind, CASE WHEN t.kind = 'jump' THEN t.prejump_ticks END AS prejump_ticks,   -- the float has no prejump
       t.airtime_ticks, t.airtime_predicted, t.landing_ticks, t.rejump_ticks,
       t.attack_on_landing_tick, s.ticks AS phobos_prejump_ticks, s.caveat AS phobos_prejump_caveat,
       j.evidence AS kinematics_evidence, t.evidence AS timing_evidence
FROM jump_kinematics j
JOIN character ch ON ch.game = j.game AND ch.char_id = j.char_id
LEFT JOIN jump_timing t ON t.game = j.game AND t.char_id = j.char_id AND t.direction = j.direction
LEFT JOIN prejump s ON s.game = j.game AND s.char_id = j.char_id AND s.jump = j.direction AND s.evidence = 'SOURCE';

-- reversal candidates: the special each character reverses with, when, and how sure
CREATE VIEW reversal_candidates AS
SELECT r.game, r.char_id, ch.name, r.motion_kind, r.move, r.accepted, r.first_tick, r.first_frame,
       r.frame_sampled, r.evidence, r.note
FROM reversal_test r JOIN character ch ON ch.game = r.game AND ch.char_id = r.char_id;

-- wakeup per character: roll slide and the single-button reversal rule, one row each
CREATE VIEW wakeup_compare AS
SELECT ch.game, ch.char_id, ch.name, rs.slide_ticks, rs.status AS slide_status, rv.move AS reversal_move,
       rv.first_tick AS reversal_first_tick, rs.evidence AS slide_evidence, rv.evidence AS reversal_evidence
FROM character ch
LEFT JOIN roll_slide rs ON rs.game = ch.game AND rs.char_id = ch.char_id
LEFT JOIN reversal_test rv ON rv.game = ch.game AND rv.char_id = ch.char_id AND rv.motion_kind = 'single button'
WHERE ch.is_character = 1;

-- get-up per character: the measured length beside the ROM animation, and the tick a reversal is first accepted
-- (reversal_test's tick rule), counted from the hand-off into the get-up machine
CREATE VIEW getup_compare AS
SELECT g.game, g.char_id, ch.name, g.getup_ticks, g.getup_last, g.anim_ticks, g.getup_ticks - g.anim_ticks AS over_anim,
       g.anim_ticks_to_flag, rv.first_tick AS reversal_first_tick,
       CASE WHEN rv.first_tick LIKE 'get-up last tick%' THEN g.getup_ticks - 1
            WHEN rv.first_tick = 'first standing tick' THEN g.getup_ticks END AS reversal_after_handoff,
       g.legs, g.hit_types, g.evidence
FROM getup g
JOIN character ch ON ch.game = g.game AND ch.char_id = g.char_id
LEFT JOIN reversal_test rv ON rv.game = g.game AND rv.char_id = g.char_id AND rv.motion_kind = 'single button';
"""
TABLES = ("jump_kinematics", "prejump", "jump_timing", "jump_float_phase", "reversal_test", "roll_slide", "getup_leg",
          "getup", "to_measure")
DIRECTIONS = ("neutral", "forward", "back")
TO_MEASURE_SOURCE = "wiki/tiddlers/master/gouki-fact-database.tid"
GETUP_LAST = "get-up last tick (0x02020400)"
FIRST_STANDING = "first standing tick"


def section(body: str, heading: str) -> str:
    """the text from the heading line that starts with `heading` to the next heading of the same or higher level."""
    m = re.search(r"^" + re.escape(heading) + r".*$", body, re.M)
    if not m:
        return ""
    level = len(heading) - len(heading.lstrip("!"))
    end = re.compile(r"^!{1,%d} " % level, re.M).search(body, m.end())
    return body[m.end():end.start() if end else len(body)]


def _plain(s: str) -> str:
    return re.sub(r"''|//", "", s).strip()


def _offset(text: str):
    m = re.search(r"F([+−-])(\d+)", text)
    return None if not m else (int(m.group(2)) * (1 if m.group(1) == "+" else -1))


PHOBOS_BOUNDARY = "phobos: the staged jump input to AIR_STATE non-zero (its own rollout)"
MEASURED_BOUNDARY = "input read (+0x06 = 6, same tick as +0x123 up) to AIR_STATE (+0x38) non-zero"


def predict_airtime(y_vel, y_accel, limit=1000):
    """ticks from take-off to the ground test reporting the floor, by Physics_IntegrateAndGroundTest (0x0273E2) [ROM]:
    each tick Y_VEL += Y_ACC, then Y += Y_VEL; landed when Y_VEL is negative (tst.w of its high word) AND Y's integer
    word is below the floor -- here Y is relative to the floor, so its high word < 0. None if it never lands."""
    v, y = y_vel, 0
    for k in range(1, limit):
        v += y_accel
        y += v
        if v < 0 and (y >> 16) < 0:
            return k
    return None


def prejump_rows(body):
    out = []
    for i, name, n in re.findall(r"^\|\s*(?:'')?(\d+)(?:'')?\|(?:'')?([^|']+?)(?:'')?\s*\|\s*(?:'')?(\d+)(?:'')?\|\s*$",
                                 section(body, "!! Prejump"), re.M):
        out.append((int(i), name.strip(), int(n)))
    return out


def reversal_rows(body):
    """[(name, kind, move, first_frame, note)] and the set of names accepted on the get-up's last tick."""
    sec = section(body, "!! The defender: reversal")
    single = sec.split("!!! How nbneo-rr")[0]
    rows = [(n, "single button", m, f, None if note.strip() in ("—", "") else note.strip())
            for n, m, f, note in re.findall(r"^\| ([A-Z][\w\-]+(?: [\w\-]+)?) \| (.+?) \| (.+?) \| (.*) \|$",
                                            single, re.M)]
    charge = section(body, "!!! Charge moves and rotations")
    rows += [(n, "charge", m, f, None) for n, m, f in
             re.findall(r"^\| ([A-Z][\w\-]+) \| (\[.+?) \| (F[+−-]\d+[^|]*?) \|$", charge, re.M)]
    last = set()
    m = re.search(r"''accepted'' for \d+: (.*?)''Refused''", sec)
    if m:
        names = re.sub(r"\([^)]*\)", "", m.group(1))
        last = {_plain(x) for x in re.split(r",\s*(?:and\s+)?|\s+and\s+", names) if _plain(x).strip(" .")}
        last = {x.strip(" .") for x in last}
    return rows, last


def roll_rows(body):
    out = []
    for slide, names, handler in re.findall(r"^\|([^|]+)\|([^|]+)\|([^|]*)\|\s*$",
                                            section(body, "!!! The cast, and the honest split"), re.M):
        s = _plain(slide)
        if s.startswith("slide"):
            continue
        for nm in names.split(","):
            nm = _plain(nm)
            reading = re.search(r"\s(\d+)$", nm)
            nm = re.sub(r"\s\d+$", "", nm)
            if s.isdigit():
                out.append((nm, int(s), "measured", None, handler.strip()))
            elif s == "no phase 6":
                out.append((nm, None, "no phase 6", None, handler.strip()))
            else:
                out.append((nm, None, "suspect, not published", int(reading.group(1)) if reading else None,
                            handler.strip()))
    return out


def _getup_anims(conn, pack, g, char_ids):
    """per char_id: the get-up animation from the ROM bytes. The directory (the pack's [wakeup] getup_anim_directory,
    one long per char_id) points at the character's hurt / wakeup table; animation n starts at that table + its word
    at n*2. Frames are 24-byte records: +0x00 duration, +0x01 flags (0x40 last frame, 0x80 jump -- the animation
    loops), +0x03 the flag byte Q-Bee's get-up tests (0x04A76A tst.b $23(a6) / bpl). {} without the pack keys or ROM."""
    base = pack.opt("wakeup.getup_anim_directory")
    if base is None:
        return {}
    view, aid = pack.get("wakeup.getup_anim_view"), pack.get("wakeup.getup_anim_id")
    rom = conn.execute("SELECT bytes FROM rom WHERE game = ? AND view = ?", (g, view)).fetchone()
    if not rom:
        return {}
    b = rom[0]
    out = {}
    for i in char_ids:
        t = int.from_bytes(b[base + 4 * i:base + 4 * i + 4], "big")
        a = t + int.from_bytes(b[t + 2 * aid:t + 2 * aid + 2], "big")
        start, total, to_flag, loops = a, 0, None, False
        for _ in range(256):
            dur, flags, f3 = b[a], b[a + 1], b[a + 3]
            if flags & 0x80:
                loops = True
                break
            if f3 & 0x80 and to_flag is None:
                to_flag = total
            total += dur
            if flags & 0x40:
                break
            a += 24
        out[i] = {"addr": start, "ticks": None if loops else total, "to_flag": to_flag}
    return out


def to_measure_rows(body):
    out = []
    for cells in re.findall(r"^\|([^!\n][^\n]*)\|\s*$", section(body, "!! To measure"), re.M):
        c = [x.strip() for x in cells.split("|")]
        if len(c) == 6 and c[0].isdigit():
            out.append(c)
    return out


@builder("mechanics", SCHEMA, TABLES, order=46)
def build(conn, pack, ctx):
    g = pack.id
    ids = {n: i for i, n in conn.execute("SELECT char_id, name FROM character WHERE game = ?", (g,))}

    def cid(name, where):
        if name not in ids:
            ctx.problems.append("%s: %s names %r, not in this game's roster" % (g, where, name))
        return ids.get(name)

    def body(path):
        r = conn.execute("SELECT body FROM tiddler WHERE path = ?", (path,)).fetchone()
        return r[0] if r else None

    # jump kinematics: the ROM bytes, through the view the pack names
    base = pack.opt("jump.kinematics")
    if base is not None:
        view = pack.get("jump.kinematics_view")
        rom = conn.execute("SELECT bytes FROM rom WHERE game = ? AND view = ?", (g, view)).fetchone()
        stride, entry = pack.get("jump.kinematics_stride"), pack.get("jump.kinematics_entry")
        rows = []
        if rom:
            b = rom[0]
            s32 = lambda a: int.from_bytes(b[a:a + 4], "big", signed=True)    # noqa: E731
            for i in sorted(ids.values()):
                for k, d in enumerate(DIRECTIONS):
                    a = base + i * stride + k * entry
                    rows.append({"game": g, "char_id": i, "direction": d, "x_vel": s32(a), "x_accel": s32(a + 4),
                                 "y_vel": s32(a + 8), "y_accel": s32(a + 12), "addr": a, "evidence": "ROM",
                                 "source_path": "games/%s/game.toml" % g})
        insert(conn, "jump_kinematics", rows)

    src = pack.opt("jump.kinematics_source")
    text = body(src) if src else None
    if text:
        rows = []
        for i, name, n in prejump_rows(text):
            # the imported tiddler's own section on Anakaris: he floats and does not run the shared jump code, so
            # his row measures a different event (phobos has since withdrawn it) -- kept as written, not comparable
            floats = name == "Anakaris"
            rows.append({"game": g, "char_id": i, "ticks": None if floats else n, "ticks_as_written": n,
                         "jump": "neutral", "boundary": PHOBOS_BOUNDARY,
                         "caveat": "not comparable: Anakaris floats instead of running the shared jump code "
                                   "(this tiddler, 'Anakaris does not jump, he floats'); his row times Float "
                                   "entry, and phobos's prejump table now leaves him out" if floats else None,
                         "evidence": "SOURCE", "source_path": src})
        insert(conn, "prejump", rows)

    # MEASURED jump timing (probes/nbneo/jump-timing.lua -> tools/vsav_jump_timing.py), and the ROM's prediction
    src = pack.opt("jump.timing")
    doc = ctx.doc(src) if src else None
    if doc:
        kin = {(c, d): (yv, ya) for c, d, yv, ya in conn.execute(
            "SELECT char_id, direction, y_vel, y_accel FROM jump_kinematics WHERE game = ?", (g,))}
        timing, pre = [], []
        for r in doc["rows"]:
            i, d = r["char_id"], r["direction"]
            if i not in ids.values():
                ctx.problems.append("%s: %s names char_id %d, not in this game's roster" % (g, src, i))
                continue
            k = kin.get((i, d))
            floats = r["kind"] == "float"
            note = None
            if floats:
                note = ("Float, not a jump: neutral up runs Anakaris's own machine (0x02678C), AIR_STATE set the "
                        "tick after the input read with no prejump animation; he hovers %s px up and lands straight "
                        "into the ground machine (no landing animation; the landing tick is the ground machine's "
                        "first, and LP read on it is ignored). Phases in jump_float_phase."
                        % "/".join(str(h) for h in doc["anakaris_float"]["hover_px"]))
            elif r["moved_x"] is not None:
                note = ("P1 moved to x %d before the jump: from the fixture's spacing this forward jump crosses the "
                        "opponent and lands into a turn-around (sub-state 0x08), not the landing animation"
                        % r["moved_x"])
            timing.append({"game": g, "char_id": i, "direction": d, "kind": r["kind"],
                           "prejump_ticks": r["prejump_ticks"], "airtime_ticks": r["airtime_ticks"],
                           "airtime_predicted": predict_airtime(*k) if k else None,
                           "landing_ticks": r["landing_ticks"], "rejump_ticks": r["rejump_ticks"],
                           "attack_on_landing_tick": r["attack_on_landing_tick"],
                           "takeoff_y_vel": r["takeoff_y_vel"], "peak_px": r["peak_px"], "moved_x": r["moved_x"],
                           "air_jump": None if r["air_jump"] is None else int(r["air_jump"]["rearmed"]),
                           "air_jump_airtime": r["air_jump"]["airtime_ticks"]
                           if r["air_jump"] and r["air_jump"]["rearmed"] else None,
                           "note": note, "evidence": "MEASURED", "source_path": src})
            pre.append({"game": g, "char_id": i, "ticks": None if floats else r["prejump_ticks"],
                        "ticks_as_written": r["prejump_ticks"], "jump": d, "boundary": MEASURED_BOUNDARY,
                        "caveat": "not a prejump: neutral up enters Anakaris's Float; ticks_as_written is the "
                                  "input read to AIR_STATE non-zero (float entry), see jump_timing" if floats else None,
                        "evidence": "MEASURED", "source_path": src})
        insert(conn, "jump_timing", timing)
        insert(conn, "prejump", pre)
        f = doc.get("anakaris_float")
        if f:
            hover = f["hover_px"][0] if len(f["hover_px"]) == 1 else None
            insert(conn, "jump_float_phase", [
                {"game": g, "char_id": f["char_id"], "ordinal": n, "counter": ph["counter"], "ticks": ph["ticks"],
                 "timer_first": ph["timer_first"], "timer_last": ph["timer_last"], "hover_px": hover,
                 "evidence": "MEASURED", "source_path": src} for n, ph in enumerate(f["phases"])])

    src = pack.opt("wakeup.reversal_source")
    text = body(src) if src else None
    if text:
        rows = []
        found, last = reversal_rows(text)
        for name, kind, move, first, note in found:
            i = cid(name, src)
            if i is None:
                continue
            off = _offset(first)
            accepted = int(off is not None)
            tick = None
            if kind == "single button" and accepted:
                tick = GETUP_LAST if name in last else FIRST_STANDING
            elif kind == "single button" and name in last:
                tick = GETUP_LAST                     # accepted on that tick under another input (see note)
            rows.append({"game": g, "char_id": i, "motion_kind": kind, "move": _plain(move), "accepted": accepted,
                         "first_tick": tick, "first_frame": _plain(first), "frame_offset": off, "frame_sampled": 1,
                         "note": _plain(note) if note else None, "evidence": "MEASURED", "source_path": src})
        insert(conn, "reversal_test", rows)

    src = pack.opt("wakeup.roll_source")
    text = body(src) if src else None
    if text:
        rows = []
        for name, slide, status, reading, handler in roll_rows(text):
            i = cid(name, src)
            if i is None:
                continue
            rows.append({"game": g, "char_id": i, "slide_ticks": slide, "status": status, "reading": reading,
                         "handler": handler, "evidence": "SOURCE", "source_path": src})
        insert(conn, "roll_slide", rows)

    # MEASURED get-up (probes/nbneo/getup-length.lua -> tools/vsav_getup.py), and the ROM's get-up animation
    src = pack.opt("wakeup.getup")
    doc = ctx.doc(src) if src else None
    if doc:
        legs, per = [], {}
        for r in doc["rows"]:
            i = r["char_id"]
            if i not in ids.values():
                ctx.problems.append("%s: %s names char_id %d, not in this game's roster" % (g, src, i))
                continue
            if len(r["machine"]) > 1:
                ctx.problems.append("%s: %s %s %s: more than one machine before the hand-off"
                                    % (g, src, r["slug"], r["leg"]))
            legs.append({"game": g, "char_id": i, "leg": r["leg"], "attack": r["attack"], "hit_type": r["hit_type"],
                         "knockdown_type": r["knockdown_type"], "machine": r["machine"][0] if r["machine"] else None,
                         "down_time": r["down_time_loaded"], "ground_ticks": r["ground_ticks"],
                         "getup_ticks": r["getup_ticks"], "getup_last": int(r["getup_last"]),
                         "hit_to_standing": r["hit_to_standing"], "evidence": "MEASURED", "source_path": src})
            if r["getup_ticks"] is not None:
                p = per.setdefault(i, {"ticks": set(), "legs": 0, "hts": set(), "last": set()})
                p["ticks"].add(r["getup_ticks"])
                p["legs"] += 1
                p["hts"].add(r["hit_type"])
                p["last"].add(r["getup_last"])
        insert(conn, "getup_leg", legs)
        anim = _getup_anims(conn, pack, g, sorted(per))
        rows = []
        for i, p in sorted(per.items()):
            if len(p["ticks"]) != 1 or len(p["last"]) != 1:
                # the legs disagree: no single number to publish -- absent, and said why (getup_leg keeps every leg)
                ctx.problems.append("%s: %s char_id %d: get-up lengths %s disagree across legs"
                                    % (g, src, i, sorted(p["ticks"])))
                continue
            a = anim.get(i, {})
            rows.append({"game": g, "char_id": i, "getup_ticks": p["ticks"].pop(), "legs": p["legs"],
                         "hit_types": ",".join(str(h) for h in sorted(p["hts"])), "getup_last": int(p["last"].pop()),
                         "anim_ticks": a.get("ticks"), "anim_ticks_to_flag": a.get("to_flag"),
                         "anim_addr": a.get("addr"), "evidence": "MEASURED", "source_path": src})
        insert(conn, "getup", rows)

    text = body(TO_MEASURE_SOURCE)
    if text:
        insert(conn, "to_measure", [{"game": g, "priority": int(p), "domain": d, "item": it, "how": how or None,
                                     "fills": fills or None, "evidence": "OPEN", "source_path": TO_MEASURE_SOURCE}
                                    for p, game, d, it, how, fills in to_measure_rows(text) if game == g])

"""Adapter: VSAV -> the neutral viewer shape (cps2/viewer/__init__.py). Everything drawn is read from the ROM.

    frames, pieces,  cps2/viewer/vsav_rom.py, for the 15 characters of games/vsav/anims.json and for the ones listed in
    boxes, damage    [[viewer.more_characters]], each from the ROM of the game pack named there (y grows up in boxes)
    effects, helpers games/vsav/anims-vsavjx-ports.json, the rows each added character lists (Anita, Cecil, ...)
    projectiles      which entries are real: games/vsav/anims.json, or the whole table for the added characters
    colours          line N of a set = its address + 0x20 * N [MEASURED tools/piece_attr_check.py, palette RAM]
    unlisted sprites games/vsav/unlisted-sprites.json (tools/vsav_unlisted_sprites.py): what no animation table leads to, each
                     under the character whose data holds it, or under [[viewer.shared_art]]; colours known or grey
    stages           cps2/viewer/stages.py
    names            games/vsav/frame-data-measured.json what the pad was seen to start: MEASURED
                     games/vsav/special-anims.json followed from the special move's own code: TRACED
                     games/vsav/sources/anim-labels.json a person's label for that address: LABEL
    moves            games/vsav/special-anims.json: the animations of each special move, by button strength
                     [viewer.index_names], [viewer.normals]   the same table index on every character: INFERRED
"""
from __future__ import annotations

import functools
import itertools
import json

from cps2 import boxes, gfx
from cps2.anim import rom_palette_hex
from cps2.gamepack import load_pack, repo_root
from cps2.sprites import CTRL_FLIP_X, CTRL_FLIP_Y, CTRL_LINE
from cps2.viewer import speeds
from cps2.viewer import FLIP_X, FLIP_Y, PHASE, PHASES, Anim, Box, Character, Frame, Game, Move, Name, Palette, Performance, Piece, Reach, phase_runs as _runs, leads, slug, stages, vsav_guard, vsav_travel
from cps2.viewer.vsav_rom import END, GOTO, Tables
from tools import throw_reach

STANCE = {"standing": "Standing", "crouching": "Crouching", "jumping": "Jumping"}
GREY = 32                               # the line of a piece whose colours are not known; seen ones are numbered on from it
GREYS = "".join("%x" % v * 3 for v in range(16)).upper()
SHARED_SECTION = "Shared art"
PAGE_FROM = {"seen": "seen in play", "neighbour": "taken from the nearest sprite seen in play", "seams": "guessed: the one where the pieces fit together"}
BUTTONS = ("LP", "MP", "HP", "LK", "MK", "HK", "PP", "KK", "AP", "AK")   # the order of the colour sets [MEASURED: all 15]


def _measured(rows):
    """animation address -> (Name, facts) from the frame-data measurement."""
    by = {}
    for r in rows:
        by.setdefault(int(r["anim"], 16), []).append(r)
    out = {}
    for addr, rs in by.items():
        texts = {}
        for r in rs:
            texts.setdefault("%s %s" % (STANCE[r["stance"]], r["button"]), []).append(r["variant"])
        text = " / ".join(k + ("" if v == ["one"] else " (%s)" % ", ".join(v)) for k, v in texts.items())
        r = rs[0]
        facts = [(label, "%+d" % r[k] if k.startswith("on_") else str(r[k])) for label, k in
                 (("startup", "startup"), ("active", "active_runs"), ("recovery", "recovery"),
                  ("on hit", "on_hit_adv"), ("on block", "on_block_adv")) if r.get(k) is not None]
        out[addr] = (Name(text, "MEASURED", "tools/vsav_frame_data.py"), facts)
    return out


def _boxes(t, bt, record, player=True):
    """(boxes, what to print about the attack box) of one frame record. A character whose record has 0 at +0x08 is refused as a target
    before any box is read [ROM 0x018078], so the boxes that set 0 would give are not shown."""
    hurt_set, attack = boxes.frame_ids(t.rom, t.boxes, record)
    ids = boxes.scheme(t.rom, t.boxes, bt, hurt_set)
    untouchable, out = player and not t.rom[record + 8] | t.rom[record + 9], []
    for role, base, bid in zip(("hurt", "hurt", "hurt", "push"), (*bt.hurt, bt.push), ids):
        x, y, rx, ry = boxes.box(t.rom, base + t.boxes.hurt_stride * bid)
        if bid and (rx or ry) and not (untouchable and role == "hurt"):
            out.append(Box(role, x, -y, rx, ry))
    if not attack:
        return tuple(out), None
    at = bt.attack + t.boxes.attack_stride * attack
    x, y, rx, ry = boxes.box(t.rom, at)
    out.append(Box("attack", x, -y, rx, ry))
    return tuple(out), "box 0x%02X, red damage %d, white damage %d" % (attack, t.u8(at + 8), t.u8(at + 9))


def _anims(t, cid, projectiles, name_of, played=()):
    """every animation of one character. projectiles: the table indexes to keep, None = all. played: runs recorded in the game;
    frames of the character's own body that they show and no table entry reaches are added, in the order they were played."""
    page, made, out = t.page(cid), {}, []
    player, thrown = (boxes.tables(t.rom, t.boxes, cid, r) for r in ("player", "projectile"))

    def pieces(sl):
        if sl not in made:
            ps, ok = t.pieces(sl)
            made[sl] = tuple(Piece(page + p.tile, p.w, p.h, p.x, p.y, (FLIP_X if p.ctrl & CTRL_FLIP_X else 0)
                                   | (FLIP_Y if p.ctrl & CTRL_FLIP_Y else 0), p.ctrl & CTRL_LINE) for p in ps) if ok else None
        return made[sl]

    for group in t.anim:
        for index, start in t.starts(group, cid):
            if group == "projectile" and projectiles is not None and index not in projectiles:
                continue
            records, end = t.walk(start)
            frames = []
            for record, ticks, sl in records:
                bx, text = _boxes(t, thrown if group == "projectile" else player, record, group != "projectile")
                ps = pieces(sl)
                frames.append(Frame(record, ticks, ps or (), bx, text, note=None if ps is not None else
                                    "sprite list 0x%06X has another format, not decoded" % sl))
            an = Anim(group, index, start, frames, end)
            an.names, an.facts = name_of(an)
            out.append(an)
    have, more = {f.addr for a in out for f in a.frames}, {}
    for r in played:
        for new, part in itertools.groupby(r.path, lambda p: p[2] not in have):
            if new:
                line = [(a, len(list(same))) for a, same in itertools.groupby(p[2] for p in part)]
                if len(line) > len(more.get(line[0][0], (0, []))[1]):
                    more[line[0][0]] = r.input, line
    for start, (_, line) in sorted(more.items()):
        frames = [Frame(a, ticks, pieces(t.u32(a + 4) & 0xFFFFFF) or (), *_boxes(t, player, a)) for a, ticks in line]
        out.append(Anim("played", sum(a.group == "played" for a in out), start, frames, ("hold",),
                        facts=[("found by", "performing moves in the game; no table entry starts it"), ("ticks", "as played")]))
    by_addr = {a.addr: a.names for a in out if a.names}      # several entries may hold one animation: one name
    for a in out:
        a.names = a.names or list(by_addr.get(a.addr, []))
    return out


def _effects(t, cid, rows, exported, lines):
    """(animations of the character's other tables, how many were left out). Their records are 8, 16 or 24 bytes, a
    per-animation fact the port exporter worked out, so they are taken from its file. One that is not decoded, or that
    names a palette line whose colours are not known, is left out and counted. No boxes: these objects' are not traced."""
    out, left, page = [], 0, t.page(cid)
    for r in rows:
        for a in (a for a in exported if a["row"] == r["row"]):
            start, frames, ok = int(a["addr"], 16), [], a["ends"] in ("end", "loop") or a["ends"].startswith("goto ")
            for f in a["frames"] if ok else ():
                ps, good = t.pieces(int(f["sprite_list"], 16))
                ok = ok and good and all(p.line in lines for p in ps)
                frames.append(Frame(int(f["record"], 16), f["duration"], tuple(
                    Piece(page + p.tile, p.w, p.h, p.x, p.y, (FLIP_X if p.ctrl & CTRL_FLIP_X else 0)
                          | (FLIP_Y if p.ctrl & CTRL_FLIP_Y else 0), p.line + r.get("line", 0)) for p in ps)))
            if not ok or not frames:
                left += 1
                continue
            end = ("hold",)
            if a["ends"] == "loop":
                end = ("loop", ((t.u32(frames[-1].addr + a["stride"]) & 0xFFFFFF) - start) // a["stride"])
            elif a["ends"] != "end":
                end = ("goto", int(a["ends"][5:], 16))
            out.append(Anim(r["group"], a["index"], start, frames, end))
    return out, left


def _unlisted(t, rows, page, own_lines, extra, group):
    """animations of games/vsav/unlisted-sprites.json. own_lines: the line numbers that have colours without being seen;
    extra: {ROM address of a line seen in play: its number}, shared by the whole game and added to here."""
    out, count = [], {}
    for r in rows:
        pg = r["page"] if page is None else page
        at = {int(n): extra.setdefault(int(a, 16), GREY + 1 + len(extra)) for n, a in r["colours"].items()}
        frames, lost = [], False
        for k, (ticks, sl) in enumerate(r["frames"]):
            ps = []
            for p in t.pieces(int(sl, 16))[0]:
                line = at.get(p.line, p.line if p.line in own_lines else GREY)
                lost |= line == GREY
                ps.append(Piece(pg + p.tile, p.w, p.h, p.x, p.y, (FLIP_X if p.ctrl & CTRL_FLIP_X else 0) | (FLIP_Y if p.ctrl & CTRL_FLIP_Y else 0), line))
            frames.append(Frame(int(r["addr"], 16) + r["stride"] * k, ticks, tuple(ps)))
        g = group + "-stills" if group != "runs" and not r["stride"] else "stills" if not r["stride"] else group
        i = count[g] = count.get(g, -1) + 1
        seen = r["frames_seen"]
        colour = "%d of %d frames seen in play" % (seen, len(frames)) if seen else "assumed: the character's own" if page is not None else "not known"
        if lost:
            colour += "; pieces drawn grey have no known colours"
        facts = [("colours", colour)]
        if page is None:
            facts.append(("graphics page", "0x%05X, %s" % (pg, PAGE_FROM[r["page_from"]])))
        if r["stride"]:
            facts.append(("grouping", "guessed: %s, %d bytes each" % ("one frame record" if len(frames) == 1 else "%d frame records in a row" % len(frames), r["stride"])))
        out.append(Anim(g, i, int(r["addr"], 16), frames, tuple(r["end"]), facts=facts))
    return out


def _objects(t, rows, have, sets, extra, seen_with):
    """animations of the loose objects of games/vsav/object-art.json that nothing else of the viewer shows: records seen in play, those that follow one another
    at one distance put together. have: records already shown; sets: a character's colour lines [{line: 15 colours}], a match keeps the line; seen_with:
    {record: [names of moves]}. The records are 8 bytes or less, too short for the box numbers of a shot: these touch nobody."""
    left, out = {int(a, 16): r for a, r in rows.items() if int(a, 16) not in have}, []
    line = lambda at: bytes(v & 15 if i % 2 == 0 else v for i, v in enumerate(t.rom[at:at + 30]))
    while left:
        start = min(left)
        groups = {s: [start] for s in (8, 16, 24, 4)}
        for s, g in groups.items():
            while g[-1] + s in left and not (s > 4 and t.u8(g[-1] + 1) & (GOTO | END)):
                g.append(g[-1] + s)
        stride, group = max(groups.items(), key=lambda x: len(x[1]))
        frames = []
        for a in group:
            r = left.pop(a)
            at = {int(n): int(v, 16) for n, v in r["lines"].items() if v}
            to = {n: next((k for s in sets for k, own in s.items() if own == line(v)), None) for n, v in at.items()}
            to = {n: extra.setdefault(at[n], GREY + 1 + len(extra)) if k is None else k for n, k in to.items()}
            frames.append(Frame(a, max(1, t.u8(a)), tuple(Piece(r["page"] + p.tile, p.w, p.h, p.x, p.y, (FLIP_X if p.ctrl & CTRL_FLIP_X else 0)
                                                               | (FLIP_Y if p.ctrl & CTRL_FLIP_Y else 0), to.get(p.line, GREY)) for p in t.pieces(t.u32(a + 4) & 0xFFFFFF)[0])))
        end, last = ("hold",), group[-1]
        if stride > 4 and t.u8(last + 1) & GOTO and t.u32(last + stride) & 0xFFFFFF in group:
            end = ("loop", group.index(t.u32(last + stride) & 0xFFFFFF))
        moves = sorted({m for a in group for m in seen_with.get(a, ())})
        out.append(Anim("seen-effects", len(out), start, frames, end, facts=[("found by", "watching what the game draws; no table entry starts it")] + (
            [("seen with", ", ".join(moves[:4]) + (" and %d more" % (len(moves) - 4) if len(moves) > 4 else ""))] if moves else [])))
    return out


def _timing(a):
    """(tick of the first attack frame, ticks from there to the last one, ticks after it) of one animation, or None."""
    hits = [k for k, f in enumerate(a.frames) if f.attack]
    if not hits:
        return None
    ticks = [f.ticks for f in a.frames]
    return sum(ticks[:hits[0]]) + 1, sum(ticks[hits[0]:hits[-1] + 1]), sum(ticks[hits[-1] + 1:])


# [ROM] the camera of a match. 0x01E36E: it stays while both players' x -+ their +0x132 (24, [MEASURED] in play) are within 96..288 of its left
# side; past that it follows, and centres on them once they are 192 or more apart; at most +0x5C a tick (5, set at 0x01DA72).
# 0x01E3F2: upwards it keeps the higher player at most 96 above its bottom line, 1 a tick, up to 16. The ground is y 40.
# Two of a player's bytes hold it back: _camera.
# "stage": [ROM 0x01F20C] its left side stays within two numbers per stage: 256..640, so 768 pixels are to be seen; 160..736 on the last one, 960.
# In a corner the screen no longer follows, and who is at its edge (+0x116) gives no way when pushed: the other takes it all [ROM 0x01937A].
SCREEN = {"width": 384, "hold": [96, 288], "centre": 192, "step": [5, 1], "body": 24, "floor": 40, "above": 96, "top": 16, "beyond": 64, "stage": 768, "stages": {22: 960}}
EDGE_STOP = 0x200F7A                 # [ROM] the record she turns round with (0x0495D8 animation 56): from here the screen no longer moves her
EDGE_TICKS = 32                      # [ROM] 0x0494BE: Q-Bee's Delta-A, speed = (edge of the screen behind her - x) / 32
TO_EDGE = {("qbee", "214+K")}        # (character, input)
ROAMING = "2B.0"                     # [ROM] 0x05A922: the bee of Q-Bee's QJ
TURN = 17                            # [MEASURED] ticks a turn takes, the one it is decided on included


def _to_edge(r):
    """(first index that moves, first index at the edge, ticks) of a flight to the edge of the screen."""
    if (r.slug, r.input) not in TO_EDGE:
        return None
    xs = [p[0] for p in r.path]
    return next(k for k, x in enumerate(xs) if x), next(k for k, p in enumerate(r.path) if p[2] == EDGE_STOP), EDGE_TICKS


CROSSES = {("morrigan", "63214+K")}


def _crosses(r):
    """[ROM 0x03A7D2..0x03A994] a flight across the whole screen: in eighths of the way to 64 pixels inside the edge behind her, a pause, then
    16 pixels a tick until she is more than 96 past the other edge. Path indexes: back = the first step of the first part, pause = the
    first after it, go = the first step of the second part, stop = its last."""
    if (r.slug, r.input) not in CROSSES:
        return None
    xs = [p[0] for p in r.path]
    back, stop = next(k for k, x in enumerate(xs) if x), xs.index(max(xs))
    pause = next(k for k in range(back, stop) if xs[k + 1] > xs[k]) + 1
    return {"back": back, "pause": pause, "go": next(k for k in range(pause, stop) if xs[k] != xs[pause]), "stop": stop, "inside": 64, "ticks": 8, "speed": 16, "beyond": 96}


SWINGS = {("leilei", "623+P"): (0x2F, 18432 / 65536)}


def _swings(r):
    """[ROM 0x04BBF4] a swing that is over as soon as the edge of the screen holds her (+0x116); then she drops [ROM 0x04D332]. The ring
    she hangs from is there exactly as long as she swings. Path indexes: first and last of the swing, first on the ground after it."""
    kind, drop = SWINGS.get((r.slug, r.input), (None, 0))
    ring = next((o for o in r.things if o.type == kind), None)
    if not ring or not r.land:
        return None
    return {"from": ring.first - 1, "to": ring.first + len(ring.path) - 2, "land": r.land, "drop": drop}


def _roam(o):
    """how the bee flies once it is let go: [ROM] 0x05AA62 and 0x05AA5C 3 pixels across and 1.5 up or down a tick, 0x05AC80 and
    0x05AD18 it turns at x 63 and 321, y 88 and 192 of the screen, for 240 ticks (0x05AA56). The pictures are the recording's:
    fly = the two it alternates between, side and top = [pixels outwards, record] for every tick of a turn."""
    k = next((k for k, p in enumerate(o.path) if p[3]), None)
    if o.kind != ROAMING or k is None:
        return None
    turns, j = {}, k
    while j < len(o.path):
        if o.path[j][3]:
            j += 1
            continue
        turn = o.path[j:j + TURN]
        if len(turn) == TURN and not any(p[3] for p in turn):
            axis = 1 if len({p[0] for p in turn}) == 1 else 0
            turns.setdefault(axis, [[0 if n == 0 else abs(p[axis] - turn[1][axis]), p[2]] for n, p in enumerate(turn)])
        j += TURN
    if len(turns) < 2:
        return None
    return {"at": k, "speed": [3, 1.5], "ticks": 240, "across": [63, 321], "up": [88, 192], "fly": [o.path[k][2], next(p[2] for p in o.path[k:] if p[3] and p[2] != o.path[k][2])],
            "side": turns[0], "top": turns[1]}


# What two objects do when their first hurt boxes meet: a class for each object type [ROM 0x01A88E], a routine for each pair of
# classes [ROM 0x01A7A0, 0x01A8D0..0x01AB5A]. Type 9 (class 0E) stays unseen beside its owner. The routines ask four bytes of the objects, which
# each type sets when it is made: +0x9B strength, +0x9E and +0x9F and +0xB0: a mirror, a swallower, an eraser leaves it alone.
ERASER = 0x09
CLASSES = bytes.fromhex("0600040802000008000e040204060000000006000c000000000004000600060000" "000000000600000800000800040a0000000002020000000600000000000000")
ROLES = {2: "push", 4: "trade", 6: "once", 8: "wall", 10: "mirror", 12: "swallow", 14: "eraser"}
POWER = {**dict.fromkeys((0x03, 0x07, 0x0D, 0x28, 0x2B), 4), 0x1A: 2}                  # the same whatever the strength of the move
ES_POWER = {0x02, 0x04, 0x09, 0x0B, 0x0C, 0x12, 0x1C, 0x1E, 0x25, 0x2D, 0x2E, 0x33, 0x38}    # 2 for an ES move, 0 for the rest
FIXED = {0x03, 0x07, 0x09, 0x0A, 0x0D, 0x14, 0x1A, 0x25, 0x28, 0x2B, 0x2E}
KEPT, LASTING = FIXED | {0x1C}, FIXED - {0x0D, 0x1A, 0x25}
STILL = {t for t, c in enumerate(CLASSES) if c} - {0x09, 0x0A, 0x14, 0x25, 0x28, 0x2B}      # these stand still while +0x5C, 4 after a meeting, runs out
TURNS = {0x04, 0x0B}                # sent back they start over at one speed [ROM 0x0551BE, 0x056168]; the other types are [OPEN]


def _meets(things, strength):
    level = {"light": 0, "medium": 1, "heavy": 2, "ES": 2}[strength] if strength else 0
    out = {}
    for k, o in enumerate(things):
        role = ROLES.get(CLASSES[o.type] if o.type < len(CLASSES) else 0)
        if role:
            all_ = {"as": role, "power": POWER.get(o.type, 2 if o.type in ES_POWER and strength == "ES" else 0), "level": level, "still": 4 * (o.type in STILL),
                    "fixed": o.type in FIXED, "kept": o.type in KEPT, "lasting": o.type in LASTING, "clock": o.clock}
            out[k] = {n: v for n, v in all_.items() if v}
    return out


AIMED = {("zabel", "623+PP"): True, ("jedah", "22+PP"): None}     # the recording has the box where the opponent stood; [MEASURED] at three distances for his


def _grabs(r, box):
    """when the move asks for a grab, and with which box. A plain test (t) only picks the version on the press, and s wants an opponent already hit."""
    out = []
    for tick, n, kind, i, at in r.asks:
        if kind in "goqb":
            g = {"at": tick, "ticks": n, "box": box(i)}
            if at and (r.slug, r.input) in AIMED:
                g["aims"] = AIMED[r.slug, r.input]
            elif at:
                g["from"] = (-at[0], -at[1] - r.height)
            out.append({**g, **({"air": True} if kind in "bq" else {})})
    return out


def _goes_on(o):
    """[x, y] a projectile moved per tick when it left the screen, 64 pixels beyond which the game drops it [ROM 0x01551A]. Where that is
    depends on the camera, so a comparison lets it fly on. None = it ended by itself, or was still in view."""
    if len(o.path) < 9 or o.kind == ROAMING or abs(o.path[-1][0]) < 340:
        return None
    path = o.path[:-1]                                                 # on its last tick it can already stand still
    steps = {(-(b[0] - a[0]), -(b[1] - a[1])) for a, b in zip(path[-8:], path[-7:])}
    return list(steps.pop()) if len(steps) == 1 else None


# the recorder's words for being hit -> names in PHASES
REACTS = {"airborne": "in the air", "downtime": "down", "getup": "getting up", "roll_slide": "getting up", "roll_recovery": "getting up", "reversal": "getting up", "thrown": "held"}


def _parts(words, attacks, began=None):
    """the recorder's words for a move -> phase names. A MOVE CAN HAVE SEVERAL PARTS, animations of their own, and the model sees one at a
    time: at a join it says pending, or even free. The character is committed until the last tick that is not free, so a join belongs to the startup of
    the next attack, or to the recovery when none follows. `attacks`: ticks something of the character's own can hit on. `began`: the first
    tick a projectile is out, for a move whose body never attacks: until then it starts up."""
    out, first = [], min((k for k, x in enumerate(attacks) if x), default=None) if began is None else began
    for k, w in enumerate(words):
        word = w.lstrip("+")
        if w[0] == "+":
            out.append("freeze")
        elif word == "falling":
            out.append("in the air")
        elif attacks[k] or word == "active":
            out.append("active")
        elif word == "startup" or first is not None and k < first or word != "recovery" and any(attacks[k:]):
            out.append("startup")
        else:
            out.append("recovery")
    return out


def _busy(words):
    """ticks until a player can act for good: the stand-up after a special can be interrupted, so it does not count (see the recorder's doing())"""
    return max((k + 1 for k, w in enumerate(words) if w != "free"), default=0)


def _solo(r):
    """the phases of a performance up to the tick the character is free again, as [[index into PHASES, ticks], ...]"""
    n = _busy(r.doing)
    attacks = [bool(p[3]) for p in r.path[:n]]
    thing = min((o.first - 1 + k for o in r.things for k, p in enumerate(o.path) if p[3]), default=None)
    return _runs(_parts([w.lstrip("+") for w in r.doing[:n]], attacks, thing if thing is not None and not any(attacks) else None))


_contacts = functools.cache(vsav_travel.load_contacts)


def _after(contacts, r):
    """{how: [[tick of the contact, distances, the attacker's phases from then on, the other one's]]}, each up to the tick they are free"""
    out = {}
    for c in contacts.get((r.slug, "stand" if r.input in ("near", "far") else r.input, r.button), ()):
        if c.record != r.path[0][2] or abs(c.height - r.height) > 2:          # a jump: a pixel or two is one frame of input
            continue
        end, last = _busy(c.own), _busy(c.other)
        if end == len(c.own) or last == len(c.other):
            continue                                                   # the recording stopped before both were free
        own = _parts(c.own[:end], [w == "active" for w in c.own[:end]], 0)
        other = []
        for w in c.other[:last]:
            word = w.lstrip("+")
            other.append("freeze" if w[0] == "+" else "free" if word == "free" else REACTS.get(word) or
                         (("block stun" if c.how == "block" else "hit stun") if word in ("hurt", "pushback", "blockstun") else other[-1] if other else "hit stun"))
        out.setdefault(c.how, []).append([c.at, c.apart, _runs(own), _runs(other)])
    return out


def _camera(r):
    """[first index, last index, most pixels a tick] while the move holds the camera [ROM 0x01DA5E]: +0x136 stops it, +0x137 slows it to 1."""
    out = []
    for k, p in enumerate(r.path):
        most = 0 if "k" in p[4] else 1 if "c" in p[4] else None
        if most is not None:
            if out and out[-1][1:] == [k - 1, most]:
                out[-1][1] = k
            else:
                out.append([k, k, most])
    return out


def _arc(r, jump):
    """(index of the height it began at, the heights of the plain jump up to the landing) when a jumping normal follows that jump to the pixel."""
    ys = [jump.height + p[1] for p in jump.path]
    top = ys.index(max(ys))
    ys = ys[:next(k for k in range(top, len(ys)) if ys[k] <= 0) + 1]
    mine = [r.height + p[1] for p in r.path]
    for k in range(top):
        rest = ys[k + 1:]
        if ys[k] == r.height and len(rest) <= len(mine) and rest == mine[:len(rest)]:
            return k, ys
    return None


@functools.cache
def _leads():
    return leads.load(vsav_travel.CENSUS.with_name("leads.txt"))


def _performance(r, holds, label, apart=None):
    at = lambda path: [(-x, -y - r.height, a if a in holds else None, 3 if {*safe} & {*"ie"} else int(bool({*safe} - {*"kc"})), turned) for x, y, a, _, safe, turned in path]    # stored sprites face left
    facts, t = [], r.timing()
    if t:
        facts.append(("startup, active, recovery", "%d, %d, %s ticks" % (t[0], t[1], "not known" if t[2] is None else t[2])))
    else:
        first = min((o.first + k for o in r.things for k, p in enumerate(o.path) if p[3]), default=None)
        if first:
            facts.append(("startup", "%d ticks, until its projectile can hit" % first))
    far = max((p[0] for p in r.path), key=abs)
    facts += [("free after", "%d ticks" % (r.length - 1) if r.length else "not within the recording"),
              ("travel", "%d pixels %s, at most %d pixels off the ground" % (abs(far), "back" if far < 0 else "forward", max(0, r.height + max(p[1] for p in r.path))))]
    if r.touched:
        facts.append(("opponent", "was touched, so the times include the freeze of a hit or block"))
    things = [o for o in r.things if any(p[2] in holds for p in o.path)]
    def seen(o):                                                       # one that left the screen is off the list there, which another camera may still show
        path = at(o.path)
        while _goes_on(o) and path[-1][3] and not all(p[3] for p in path):
            path.pop()
        return path + [(*p[:3], 0, p[4]) for p in at(o.path)[len(path):]]
    how = r.where + ("+" + r.leap if r.leap and not r.input.startswith(("jump", "super")) else "")
    lead = [(-x, -y - r.height, a if a in holds else None, 0, turned) for x, y, a, _, turned in _leads().get((r.slug, r.input.replace(" ", "_"), r.button, how), ())]
    return Performance(label, at(r.path), lead=lead, things=[(o.first, seen(o)) for o in things], facts=facts, where=r.where, apart=apart, touched=r.touched,
                       to_edge=_to_edge(r), crosses=_crosses(r), swings=_swings(r), roams={k: v for k, v in enumerate(map(_roam, things)) if v},
                       goes_on={k: v for k, v in ((k, _goes_on(o)) for k, o in enumerate(things)) if v},
                       meets=_meets(things, r.strength), camera=_camera(r), phases=_solo(r),
                       after=_after(_contacts(), r) if r.where in ("ground", "air") else {})


def _normals(c, runs, rows, jumps, presses):
    """the 18 normals as moves, from what the game played. A standing one has a near and a far version when they start with
    different records; `rows` (frame-data-measured.json) knows the closest distance that still gives the far one."""
    holds = {f.addr: a for a in c.anims for f in a.frames}
    by = {(r.input, r.button): r for r in runs}
    for stance, versions in (("Standing", (("near", "near"), ("far", "far"), ("toward", "forward held"))), ("Crouching", (("crouch", "crouching"),)),
                             ("Jumping", (("jump-up", "jumping straight up"), ("jump-forward", "jumping forward"), ("jump-back", "jumping back"),
                                          ("super-up", "super jump straight up"), ("super-forward", "super jump forward"), ("super-back", "super jump back")))):
        for button in ("LP", "MP", "HP", "LK", "MK", "HK"):
            got = [(k, label, by[k, button.lower()]) for k, label in versions if (k, button.lower()) in by]
            if not got:
                continue
            edge = next((r["distance"] for r in rows if (r["stance"], r["variant"], r["button"]) == ("standing", "far", button)), None)
            if stance == "Standing" and got[0][2].path[0][2] == got[1][2].path[0][2]:
                got, edge = [("far", "any distance", got[1][2])] + got[2:], None
            span = {"near": (0, edge - 1), "far": (edge, 999)} if edge else {}
            plays = []
            for _, _, r in got:
                a = holds.get(r.path[0][2])
                if a and (a.id, "") not in plays:
                    plays.append((a.id, ""))
            shown = [_performance(r, holds, label, span.get(k)) for k, label, r in got]
            for p, (k, _, r) in zip(shown, got):
                p.unseen = not any(q[3] for path in [r.path] + [o.path for o in r.things] for q in path)
                p.arc = _arc(r, jumps[k]) if k in jumps else None
                if (r.slug, k, r.button) in presses:                  # each press was tried
                    first, last, lands = presses[r.slug, k, r.button]
                    p.facts.insert(1, ("can begin", "from tick %d of the jump on" % first))
                    if last:
                        p.facts.insert(2, ("has to begin", "by tick %d of the jump to be able to hit; without an attack it lands on tick %d" % (last, lands)))
            c.moves.append(Move("%s %s" % (stance, button), plays, [("near and far", "the near version comes out when closer than about %d pixels" % edge)] if edge and stance == "Standing" else [],
                                shown, "Normals"))


def _movements(c, runs):
    """the dashes and jumps, each with the versions that exist. A held one is listed when it differs from the tapped one.
    Lilith's super jump is a special move in the game [ROM 0x04DE62] and keeps its place among hers, but is shown as the jump it is."""
    holds = {f.addr: a for a in c.anims for f in a.frames}
    by = {r.input: r for r in runs}
    for name, versions in (("Dash forward", (("dash-forward", "from the ground"), ("dash-forward-held", "from the ground, direction held"), ("air-dash-forward", "from the air"))),
                           ("Dash back", (("dash-back", "from the ground"), ("dash-back-held", "from the ground, direction held"), ("air-dash-back", "from the air"))),
                           ("Jump", (("leap-up", "straight up"), ("leap-forward", "forward"), ("leap-back", "back"))),
                           ("Super Jump", (("super-up", "straight up"), ("super-forward", "forward"), ("super-back", "back")))):
        got = [(label, by[k]) for k, label in versions if k in by and not (k.endswith("-held") and by[k].path == by[k[:-5]].path)]
        plays = []
        for _, r in got:
            for p in r.path[:-1]:
                a = holds.get(p[2])
                if a and a.frames[0].addr == p[2] and (a.id, "") not in plays:
                    plays.append((a.id, ""))
        shown = [_performance(r, holds, label) for label, r in got]
        for p in shown:
            p.harmless = True
            p.phases = [[PHASE["moving"], len(p.path) - 1]]
            if "held" in p.label:
                p.facts.append(("held for", "at most 90 ticks"))
        special = next((m for m in c.moves if m.name == name), None)
        if special:
            special.performed, special.group = shown, "Movement"
        elif shown or name != "Super Jump":
            c.moves.append(Move(name, plays, [], shown, "Movement"))


def _performed(c, runs, m, plays, box):
    """what the running game showed for move row `m` -> (performances, animations seen that `plays` lacks as {id: strengths})."""
    holds = {}
    for a in c.anims:
        for k, f in enumerate(a.frames):
            holds.setdefault(f.addr, []).append((a, k))
    known, out, extra, met = dict(plays), [], {}, set()
    for r in runs:
        if r.move != m["id"] or (r.strength, r.where, r.close, r.leap) in met:
            continue                                                   # two inputs can give the same performance
        met.add((r.strength, r.where, r.close, r.leap))
        where = {"ground": "from the ground", "air": "from the air", "guard": "out of a block", "down": "opponent down"}[r.where] if not r.leap else "super jump " + {"up": "straight up"}.get(r.leap, r.leap)
        out.append(_performance(r, holds, "%s, %s%s" % (r.strength, where, ", opponent in reach" if r.close and r.where != "guard" else "")))
        out[-1].grabs = _grabs(r, box)
        out[-1].harmless = not r.asks and not any(p[3] for path in [r.path] + [o.path for o in r.things] for p in path)
        for k, o in enumerate([o for o in r.things if any(p[2] in holds for p in o.path)]):     # how fast it is at every strength
            if o.type in TURNS:
                alike = {q.strength: q.things[0] for q in runs if (q.move, q.where) == (r.move, r.where) and q.things and q.things[0].type == o.type}
                out[-1].meets[k]["turn"] = [alike[x].path[0][0] - alike[x].path[1][0] for x in ("light", "medium", "heavy")]
        for path in [r.path[:-1]] + [o.path for o in r.things if o.type != ERASER]:
            shown = {p[2] for p in path}
            for rec in shown:
                of = {a.id for a, _ in holds.get(rec, [])}
                if of and not any(r.strength in (known[i] or r.strength) for i in of if i in known):
                    whole = {a.id for a, _ in holds[rec] if a.frames[0].addr in shown}     # it was entered at its start
                    if len(of) == 1 or len(whole) == 1:
                        extra.setdefault(next(iter(of if len(of) == 1 else whole)), set()).add(r.strength)
    return out, extra


def _named(rows):
    """{number of a move: its name on the page}: a second move of the same name gets a (2)"""
    seen, out = {}, {}
    for m in rows:
        if m["name"]:
            key = slug(m["name"])
            seen[key] = seen.get(key, 0) + 1
            out[m["id"]] = m["name"].rstrip(" ?") + (" (%d)" % seen[key] if seen[key] > 1 else "")
    return out


def _moves(c, rows, runs=(), box=None):
    """give a character its special moves, and name the animations only one move plays (two, for a projectile: ground and air
    versions share it). A startup is given only when the move's first animation is known and has the attack in it."""
    users, names, by_id = {}, _named(rows), {a.id: a for a in c.anims}
    for m in rows:
        if not m["name"]:
            continue
        name = names[m["id"]]
        facts = [("input", m["input"])] if m["input"] and m["input"] != m["name"] else []
        if m["stocks"] is not None:
            cost = lambda n: "%d stock%s" % (n, "" if n == 1 else "s") if n else "nothing"
            facts.append(("costs", cost(m["stocks"]) + (", ES version %s" % cost(m["es_stocks"]) if m["es_stocks"] else "")))
        starts = {}
        for when, i in m["opens_with"].items():
            t = _timing(by_id[i]) if i.startswith("attacks") else None
            if t:
                starts.setdefault(t[0], []).append(when)
        if starts:
            facts.append(("startup", ", ".join("%d%s" % (n, "" if len(w) == 4 else " (%s)" % ", ".join(w)) for n, w in starts.items()) + " ticks, counted from the frames"))
        if m.get("unknown") or m.get("not_followed") or m.get("object_unknown"):
            facts.append(("incomplete", "at least one animation of this move depends on something its code does not decide"))
        plays = [("%s-%d" % (a["table"], a["index"]), ", ".join(a.get("strengths", []))) for a in m["anims"]]
        performed, extra = _performed(c, runs, m, plays, box)
        order = ("light", "medium", "heavy", "ES")
        for i, s in sorted(extra.items(), key=lambda x: (x[0].split("-")[0], int(x[0].split("-")[-1]))):
            old = next((w for j, w in plays if j == i), None)
            s |= set(old.split(", ")) if old else set()
            plays = [p for p in plays if p[0] != i] + [(i, "" if len(s) == 4 else ", ".join(x for x in order if x in s))]
        if extra:
            facts.append(("seen in play", "%d of these animations %s found by performing the move, not in its code" % (len(extra), "was" if len(extra) == 1 else "were")))
        c.moves.append(Move(name, plays, facts, performed, "Special moves"))
        for i, when in plays:
            users.setdefault(i, []).append(name + (" (%s)" % when if when else ""))
    for a in c.anims:
        who = users.get(a.id, [])
        t = _timing(a) if a.group in ("attacks", "projectile") and not a.facts else None
        if t:
            a.facts += [("attack starts", "tick %d of this animation" % t[0]), ("attack lasts", "%d ticks, first to last attack frame%s" % (
                t[1], "; the animation repeats" if a.end[0] == "loop" else "")), ("after it", "%d ticks" % t[2])]
        if a.group == "attacks" and len(who) == 1 or a.group == "projectile" and 1 <= len(who) <= 2:
            rank = sum(n.level == "MEASURED" for n in a.names)
            a.names = a.names[:rank] + [Name(" / ".join(who) + (": projectile" if a.group == "projectile" else ""), "TRACED", "tools/vsav_special_anims.py")] + a.names[rank:]


def _throws(cid):
    """[(what makes it, id of its box)] of the throws whose box the game was seen to use"""
    on_ground = [("Throw, " + b.upper(), n) for (who, b), (n, _) in sorted(throw_reach.MEASURED.items(), reverse=True) if who == cid]
    in_air = [("Air throw, " + b.upper(), n) for (who, b), (n, *_) in throw_reach.AIR.items() if who == cid]
    return on_ground + in_air + [(what, n) for (who, what), (n, _) in throw_reach.COMMAND.items() if who == cid]


def load(pack) -> Game:
    root = repo_root() / "games" / pack.id
    read = lambda name: json.loads((root / name).read_text())
    known, pals = read("anims.json")["characters"], read("palettes.json")["palettes"]
    measured, labels = _measured(read("frame-data-measured.json")["rows"]), read("sources/anim-labels.json")["labels"]
    by_index = {**pack.get("viewer.index_names"), **{"attacks-%d" % i: n for i, n in enumerate(pack.get("viewer.normals"))}}
    span = pack.get("viewer.palette_lines")
    body_label, effect_label = "Colours", "Effects on this character"
    home = Tables(pack)

    def inferred(an):
        key = an.id
        return [Name(by_index[key], "INFERRED", "same table index as the 15 characters where it is known")] if key in by_index else []

    def name_known(an):
        names, facts = [], []
        if an.addr in measured:
            name, facts = measured[an.addr]
            names.append(name)
        if "%06X" % an.addr in labels:
            names.append(Name(labels["%06X" % an.addr], "LABEL", "phobos annotations"))
        return names or inferred(an), facts

    def throw_box(cid):                                       # id -> (x, y, rx, ry): a throw's box is a row of the attack table [ROM 0x02944C]
        table = boxes.tables(home.rom, home.boxes, cid, "player").attack

        def one(i):
            x, y, rx, ry = boxes.box(home.rom, table + home.boxes.attack_stride * i)
            return x, -y, rx, ry
        return one

    def colour_sets(t, cid, names):
        at = t.u32(t.colours + 4 * cid) - 2
        return [Palette(b, body_label, {n: rom_palette_hex(t.rom, at + 0x80 * i + 0x20 * n) for n in range(span)})
                for i, b in enumerate(names)]

    chars, specials, runs, normals = [], read("special-anims.json")["characters"], vsav_travel.load()[0], vsav_travel.load_normals()
    presses = vsav_travel.load_presses()
    moving, getups = vsav_travel.load_movements(), read("getup.json")["rows"]
    rows = read("frame-data-measured.json")["rows"]
    for name, c in known.items():                             # the export stops early on some tables; a move's own code proves the rest
        keep = {a["index"] for a in c["animations"] if a["table"] == "anim-projectile"} | {
            a["index"] for m in specials[name]["moves"] for a in m["anims"] if a["table"] == "projectile"}
        palettes = colour_sets(home, c["char_id"], BUTTONS)
        for p in pals:                                        # one line, worn by the whole character
            if p["owner"] == name and p["kind"] == "effect-on-character":
                one = rom_palette_hex(home.rom, int(p["cpu_address"], 16))
                palettes.append(Palette(p["palmod_name"], effect_label, {n: one for n in range(span)}))
        own = name.lower().replace("-", "")
        chars.append(Character(name, _anims(home, c["char_id"], keep, name_known, [r for r in runs + normals + moving if r.slug == own]), palettes, "index-0"))
    ids = {n: c["char_id"] for n, c in known.items()}
    kept = {n: {a.index for a in c.anims if a.group == "projectile"} for n, c in zip(known, chars)}
    shared_at = pack.get("viewer.shared_lines")
    ports = read("anims-vsavjx-ports.json")["characters"]
    others = {}                                               # pack id -> (its tables, its graphics)
    for m in pack.get("viewer.more_characters"):
        if m["game"] != pack.id and m["game"] not in others:
            p = load_pack(m["game"])
            others[m["game"]] = Tables(p), gfx.pixel_nibbles_for(p)
        t, pixels = others.get(m["game"], (home, None))
        twin = m.get("projectiles_of")
        if twin and t.u32(t.anim["projectile"] + 4 * m["char_id"]) != t.u32(t.anim["projectile"] + 4 * ids[twin]):
            raise ValueError("%s does not share %s's projectile table" % (m["name"], twin))
        sets = colour_sets(t, m["char_id"], m.get("colours", BUTTONS))
        for p in sets:
            p.lines.update({int(line): p.lines[like] for line, like in m.get("stray_lines", {}).items()})
        for line, a in shared_at.items():                     # the shared lines are the game's, so its ROM must hold them
            if t is not home and t.rom.find(home.rom[a:a + 0x20]) < 0:
                raise ValueError("%s: shared palette line %s is not in the %s ROM" % (m["name"], line, m["game"]))
        anims, source = _anims(t, m["char_id"], kept[twin] if twin else None, lambda an: (inferred(an), [])), m["source"]
        if m.get("effects"):
            more, left = _effects(t, m["char_id"], m["effects"], ports[m["name"]]["animations"], {*range(span), *map(int, shared_at)})
            anims += more
            source += " %d effect animations are left out: another format, or colours not known." % left if left else ""
        chars.append(Character(m["name"], anims, sets, "index-0", source=source, pixels=pixels))
    for c in chars:
        _moves(c, specials[c.name]["moves"] if c.name in specials else [], [r for r in runs if r.slug == c.name.lower().replace("-", "")], c.name in ids and throw_box(ids[c.name]))
        slug_of = c.name.lower().replace("-", "")
        _normals(c, [r for r in normals if r.slug == slug_of], [r for r in rows if r["slug"] == slug_of], {r.input.replace("leap", "jump"): r for r in moving if r.slug == slug_of and r.input.startswith(("leap", "super"))}, presses)
        _movements(c, [r for r in moving if r.slug == slug_of])
        c.lasts = {PHASE["getting up"]: r["getup_ticks"] for r in getups if r["slug"] == slug_of and r["leg"] == "kd_down"}
        if c.name in ids:
            c.throws = [Reach(label, Box("throw", *throw_box(ids[c.name])(n))) for label, n in _throws(ids[c.name])]
    shared = {int(k): rom_palette_hex(home.rom, a) for k, a in shared_at.items()}
    doc, extra = read("unlisted-sprites.json"), {}
    by_name = {c.name: c for c in chars}
    for name, cid in ids.items():
        rows = [r for r in doc["animations"] if r.get("owner") == name]
        by_name[name].anims += _unlisted(home, rows, home.page(cid), {*range(span), *shared}, extra, "found")
    art = pack.get("viewer.shared_art")
    for a, b in zip(art, art[1:] + [{"from": len(home.rom)}]):
        rows = [r for r in doc["animations"] if "owner" not in r and a["from"] <= int(r["frames"][0][1], 16) < b["from"]]
        anims = _unlisted(home, rows, None, (), extra, "runs")
        first = next((x.id for x in anims if any(p.line != GREY for f in x.frames[:1] for p in f.pieces)), anims[0].id)
        chars.append(Character(a["name"], anims, [Palette("As seen in play", "Colours", {})], first, section=SHARED_SECTION, source=(
            "Art no character's animation tables lead to, found by scanning the ROM and sorted by where it is stored. "
            "%d of %d entries have colours seen in play; the rest are grey." % (
                sum(any(p.line != GREY for f in x.frames for p in f.pieces) for x in anims), len(anims)))))
    things, starts = read("object-art.json")["records"], sorted((home.u32(home.anim["index"] + 4 * cid), n) for n, cid in ids.items())
    with_move = {}
    for (who, _), es in vsav_guard.exchanges()[0].items():
        name = next((n for n in ids if n.lower().replace("-", "") == who), None)
        named = _named(specials[name]["moves"])
        for e in es:
            if e.move and not e.button.startswith("Throw") and e.act in ("crouch", "stand"):
                for a in {a for o in e.loose for a, _ in o[5]}:
                    with_move.setdefault(a, set()).add(named.get(e.move[0], "?"))
    homes = {}                                                # name of an entry -> the records that belong with it
    for a, r in things.items():                               # inside a character's own data, or by where the picture is stored, as the shared art
        at, pic = int(a, 16), home.u32(int(a, 16) + 4) & 0xFFFFFF
        owner = max((s, n) for s, n in starts if s <= max(at, starts[0][0]))[1] if at < art[0]["from"] else max((b["from"], b["name"]) for b in art if b["from"] <= max(pic, art[0]["from"]))[1]
        homes.setdefault(owner, {})[a] = r
    by_name.update({c.name: c for c in chars})
    dull = lambda at: bytes(v & 15 if i % 2 == 0 else v for i, v in enumerate(home.rom[at + 2:at + 32]))
    for name, rows in homes.items():
        c = by_name[name]
        base = home.u32(home.colours + 4 * ids[name]) - 2 if name in ids else None
        sets = [{n: dull(base + 0x80 * s + 0x20 * n) for n in range(span)} for s in range(len(BUTTONS))] if name in ids else []
        c.anims += _objects(home, rows, {f.addr for x in c.anims for f in x.frames}, sets + [{int(n): dull(a) for n, a in shared_at.items()}], extra, with_move)
    shared[GREY] = GREYS
    shared.update({n: rom_palette_hex(home.rom, a - 2) for a, n in extra.items()})      # seen from RAM entry 0 = word 1
    game = Game(pack.id, pack.get("game.title"), pack.get("viewer.tick_hz"), [tuple(g) for g in pack.get("viewer.groups")],
                chars, shared, pack.get("viewer.notes"), gfx.pixel_nibbles_for(pack), stages.load(pack), pack.get("viewer.floor"), [("Special moves", 0), ("Normals", 6), ("Movement", 0)], SCREEN, PHASES, phases_from="against a Morrigan who stood still or guarded", speeds=speeds.of(pack))
    game.guards = {"first": vsav_guard.FIRST, "art": vsav_guard.ART, "rules": vsav_guard.rules(pack), "docs": vsav_guard.docs([c.id for c in chars], {c.id: _named(specials[c.name]["moves"]) for c in chars if c.name in specials})}
    return game

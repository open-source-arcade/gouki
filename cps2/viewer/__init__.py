"""The sprite viewer's data: ONE neutral shape for every game, filled in by one adapter per game.

    docs/viewer/index.html + viewer.js     draws the shape below and knows no game
    cps2/viewer/<adapter>.py               turns one game's ROM and committed files into it (the only game code)
    games/<id>/game.toml [viewer]          names the adapter and holds the per-game numbers and group labels
    tools/viewer_build.py                  builds, validates, writes docs/viewer/data/ (never committed: ROM pixels)

A NEW GAME = a [viewer] section and an adapter with `load(pack) -> Game`. Nothing in docs/viewer/ changes.

COORDINATES. Origin = the character's position; x grows right, y grows DOWN, as the unflipped sprite is stored.
Pieces are listed in draw order, a later one on top. A piece's flips mirror it inside its own box. Boxes are centre +
radii in the same space. Everything game-specific (offset tables, anchors, y-up boxes, box id tables) is resolved by
the adapter, so the page never sees it.

ABSENT IS NOT ZERO. A frame whose sprite list is not decoded has `note` set and no pieces; an animation nobody has
named has no names; the page says so in words.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FLIP_X, FLIP_Y = 1, 2
ROLES = ("hurt", "push", "attack", "throw", "throwable")      # throw = how far a throw reaches, throwable = what it has to meet
LEVELS = ("MEASURED", "TRACED", "LABEL", "INFERRED")   # how an animation got its name, strongest first


@dataclass(frozen=True)
class Piece:
    tile: int           # absolute tile number, graphics page included
    w: int              # in 16 px tiles
    h: int
    x: int              # top-left of the piece
    y: int
    flips: int = 0      # FLIP_X | FLIP_Y
    line: int = 0       # palette line, counted from the chosen palette


@dataclass(frozen=True)
class Box:
    role: str           # one of ROLES
    cx: int
    cy: int
    rx: int
    ry: int


@dataclass
class Frame:
    addr: int                       # the frame record
    ticks: int                      # how long it shows
    pieces: tuple[Piece, ...] = ()
    boxes: tuple[Box, ...] = ()
    attack: str | None = None       # what the page prints while an attack box is out
    hold: bool = False              # stays until the game moves on
    note: str | None = None         # why there are no pieces


@dataclass(frozen=True)
class Name:
    text: str
    level: str                      # one of LEVELS
    source: str


@dataclass
class Anim:
    group: str                      # a Game.groups id
    index: int
    addr: int
    frames: list[Frame]
    end: tuple                      # ("hold",) | ("loop", frame index) | ("goto", address) | ("broken", why)
    names: list[Name] = field(default_factory=list)
    facts: list[tuple[str, str]] = field(default_factory=list)

    @property
    def id(self) -> str:
        return "%s-%d" % (self.group, self.index)


@dataclass
class Performance:
    """one time a move was performed in the running game: where everything was on every tick, in the space above, from
    the ground below or at where the character was when it began. The page plays it on a stage."""
    label: str
    path: list[tuple[int, int, int | None, int, bool]]          # (x, y, Frame.addr or None, 1 cannot be hit | 2 nor grabbed, faces the other way than at first), one per tick
    lead: list[tuple[int, int, int | None, int, bool]] = field(default_factory=list)      # the jump up to the tick before, in the same places: shown with the move, no part of it
    edge: bool = False              # `apart` counts from this one's middle to the nearest edge of the other one's hurt boxes, not from middle to middle
    things: list[tuple[int, list[tuple[int, int, int | None, int, bool]]]] = field(default_factory=list)   # (first tick, path): projectiles. 1 = it touches nothing on that tick
    facts: list[tuple[str, str]] = field(default_factory=list)
    where: str = "ground"           # ground, air, guard or down
    apart: tuple[int, int] | None = None     # the distances at which the game picks this version; None = any
    touched: bool = False           # it hit somebody: its times hold a freeze, so it is not compared with other moves
    harmless: bool = False          # a dash or a jump: no attack, so nothing is missing when it has no attack box
    arc: tuple[int, list[int]] | None = None        # (k, heights): it follows this jump, a height a tick up to the landing, and was at k when it began
    goes_on: dict[int, list[int]] = field(default_factory=dict)      # {things index: [x, y] it moved per tick when it left the screen}
    # {things index: what it does when its first hurt box meets another side's thing}. "as": push = the loser stops and they push each other,
    # trade = the loser ends, once = it always ends, wall = it ends others, mirror = it sends them back, swallow and eraser = they take them away.
    # "power" (0 when absent) decides, then the younger one. "fixed": no mirror, "kept": no swallow, "lasting": no eraser works on it.
    # "still": ticks it stands still after a meeting. "clock": the index its age is 0 at. "level": 0 light, 1 medium, 2 heavy.
    # "turn": [pixels a tick at each level] once it is sent back; absent = not known.
    meets: dict[int, dict] = field(default_factory=dict)
    # {"at": tick, "ticks": in a row, "box": (x, y, rx, ry), "from": (x, y) when the box is not at the character, "air": it also takes
    # an airborne opponent, "aims": it is put where the opponent stands (True) or perhaps (None)}: it holds an opponent whose push box it touches
    grabs: list[dict] = field(default_factory=list)
    camera: list[list[int]] = field(default_factory=list)      # [first path index, last one, pixels a tick the camera moves at most across meanwhile]
    phases: list[list[int]] = field(default_factory=list)       # what it is doing up to the tick it is free: [[index into Game.phases, ticks], ...]
    after: dict[str, list] = field(default_factory=dict)        # {"hit", "block" or "grab": [[tick of the first contact, the distances this was seen at, its phases from then on, the other one's]]}, measured
    # [[first tick, last one, armour damage, its freeze in ticks, 1 = something it throws, how hard it pushes], ...] of its attacks, for a game with armour
    wears: list[list[int]] = field(default_factory=list)
    # [[first tick, last one, kind], ...]: a hit freezes a move, but on these ticks it runs on while the freeze counts (0), or for one tick (1)
    loose: list[list[int]] = field(default_factory=list)
    # of a jump, for a game with guarding in the air: {"fall": pixels a tick faster each tick after a block, "back": pixels a tick it is pushed at most, "guard":
    # Frame.addr of the guard pose, "again": True = it can guard and act any number of times, "dash": the tick a dash in the air begins, in which nobody guards,
    # "steer": what holding away does to where it goes, see xmvsf.py's _steer}
    leap: dict | None = None
    # [[first index, last one, thing], ...], for a game where whoever holds away in the air takes the guard pose while the other side threatens [thing 0 = the
    # move itself, in ticks from 0; k = its k-th thing, in ticks of its own]
    threat: list[list[int]] = field(default_factory=list)
    grips: bool = False             # a guard in the air does not help against it
    armour: list[int] | None = None      # [sum, ticks]: while it is made, hits do not stun until their armour damage adds up to the sum, but freeze so many ticks longer
    bare: list[int] = field(default_factory=list)        # ticks at floor height on which the game has it in the air already or still, so Character.armour does not work
    stops: list[list[int]] = field(default_factory=list)        # [first tick, ticks] in which it holds the other side still, as the flash of a super does
    varies: bool = False            # where it goes depends on the opponent, or on chance: this is one time it was made
    unseen: bool = False            # it has neither attack box nor grab, and nobody looked further: what it does is not known
    # what of this depends on where the screen was, so that a comparison can work it out again for another place:
    to_edge: tuple[int, int, int] | None = None     # path indexes (a, b) between which it flies to the edge behind it, planned over so many ticks
    crosses: dict | None = None     # it flies across the whole screen; see vsav.py's _crosses
    swings: dict | None = None      # a swing the edge of the screen ends; see vsav.py's _swings
    roams: dict[int, dict] = field(default_factory=dict)     # {things index: how it bounces around the screen}; see vsav.py's _roam


@dataclass
class Move:
    """something the character does, and the animations it plays."""
    name: str
    anims: list[tuple[str, str]]    # (Anim.id, when: "" = always), in table order
    facts: list[tuple[str, str]] = field(default_factory=list)
    performed: list[Performance] = field(default_factory=list)
    group: str = ""                 # a Game.move_groups name

    @property
    def id(self) -> str:
        return slug(self.name)


@dataclass(frozen=True)
class Reach:
    """how far one throw reaches, in a game where the throw's code says so and not the frame"""
    label: str
    box: Box                        # with the role "throw"; the opponent's push box has to meet it


@dataclass
class Palette:
    label: str
    group: str
    lines: dict[int, str]           # line -> 16 x "RGB" hex, by decoded pixel index


@dataclass
class Character:
    name: str
    anims: list[Anim]
    palettes: list[Palette]
    start: str | None = None        # the Anim.id shown first
    note: str | None = None         # why nobody knows who this is
    source: str | None = None       # where this character comes from, when it is not simply the game
    pixels: bytes | None = None     # this character's own graphics ROM, None = the game's
    moves: list[Move] = field(default_factory=list)
    lasts: dict[int, int] = field(default_factory=dict)      # {index into Game.phases: ticks}: phases that take this character their own time, whoever they were measured on
    weight: int | None = None       # the heavier of two is pushed back less, and pushes the other one further
    armour: list[int] | None = None      # the same as Performance.armour, for this character at all times on the ground; a third number: in the air as well
    throws: list[Reach] = field(default_factory=list)
    section: str = "Characters"     # the tab this entry is under; art that belongs to nobody goes under another one

    @property
    def id(self) -> str:
        return slug(self.name)


@dataclass
class Layer:
    """one plane of a stage's background."""
    id: str
    tile: int                       # tile size in pixels
    cols: int
    rows: int
    cells: dict                     # (column, row) -> (image, flips, palette line); absent = nothing there
    images: dict                    # image -> tile * tile decoded pixel indices, row by row
    x: int | None = None            # where the captured camera's top-left corner is on this plane; None = not known
    y: int | None = None
    rows_shift: list[int] | None = None   # added to x for each screen row; None = the plane moves as one
    label: str = ""
    shown: bool = True              # False = not on screen in the captured moment
    ends: bool = False              # True = above and below its map there is nothing; False = the map starts again
    rise: float | None = None       # how far it moves for every pixel the screen climbs; None = the screen does not climb, or nobody looked


@dataclass
class Stage:
    name: str
    number: int                     # the game's own id
    layers: list[Layer]             # bottom first, as captured
    palettes: list[tuple[str, dict]]      # (label, layer id -> 32 lines of 16 x "RGB")
    notes: list[str]
    frame: int | None = None        # the emulator frame of the capture, None = never captured
    also: list[str] = field(default_factory=list)      # other names of the same stage

    @property
    def id(self) -> str:
        return slug(self.name)


@dataclass
class Game:
    id: str
    title: str
    tick_hz: float
    groups: list[tuple[str, str]]   # (id, label), in display order
    characters: list[Character]
    shared_lines: dict[int, str]    # palette lines that belong to no character
    notes: list[str]                # what a reader should know about this game's data
    pixels: bytes                   # cps2/gfx.py pixel nibbles
    stages: list[Stage] = field(default_factory=list)
    floor: int = 200                # screen row a standing character's position is on
    move_groups: list[tuple[str, int]] = field(default_factory=list)      # (name, tiles in a row, 0 = as many as fit), in display order
    screen: dict | None = None      # how the camera follows two characters (docs/viewer/compare.js); None = not known
    phases: list[tuple[str, str]] = field(default_factory=list)          # (name, CSS colour) of what a character can be doing on a tick; the last one is being free
    guards: dict | None = None       # exchanges where one side guards: {"rules": {...}, "docs": {character id: ...}}, see docs/viewer/guard.js; None = not recorded
    phases_from: str = ""            # who Performance.after was measured against, to follow the word "measured"
    climb: dict | None = None       # how the screen follows somebody upwards: "above" that height it goes "part" of the way (a shift) each tick, "step" pixels at most, up to "most"; None = it hardly does
    speeds: dict | None = None       # {"list", "usual", "note"}: the game speeds and the ticks they never draw (cps2/viewer/speeds.py); None = not known


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def problems(game: Game) -> list[str]:
    """everything wrong with a dataset; [] = it may be written."""
    out = []
    for what, keys in ("climb", {"above", "part", "step", "most"}), ("screen", {"width", "hold"}):         # a field that got another one's value
        value = getattr(game, what)
        if value is not None and not (isinstance(value, dict) and keys <= set(value)):
            out.append("%s: %s is not what it should be: %.60r" % (game.id, what, value))
    groups = {g for g, _ in game.groups}
    seen = set()
    for c in game.characters:
        where = "%s/%s" % (game.id, c.id)
        if c.id in seen:
            out.append("%s: two characters share this id" % where)
        seen.add(c.id)
        if not c.palettes:
            out.append("%s: no palette" % where)
        ids = [a.id for a in c.anims]
        if len(ids) != len(set(ids)):
            out.append("%s: two animations share an id" % where)
        if c.start is not None and c.start not in ids:
            out.append("%s: start animation %s does not exist" % (where, c.start))
        if len({m.id for m in c.moves}) != len(c.moves):
            out.append("%s: two moves share an id" % where)
        out += ["%s: move %s plays %s, which does not exist" % (where, m.id, i) for m in c.moves for i, _ in m.anims if i not in ids]
        addrs = {f.addr for a in c.anims for f in a.frames}
        for m in c.moves:
            for p in m.performed:
                lost = [q for path in [p.path] + [t[1] for t in p.things] for q in path if q[2] is not None and q[2] not in addrs]
                if lost or not p.path or any(not 1 <= first <= len(p.path) + 100 for first, _ in p.things):
                    out.append("%s: move %s, %s: a tick shows a frame that does not exist, or nothing" % (where, m.id, p.label))
        for a in c.anims:
            at = "%s/%s" % (where, a.id)
            if a.group not in groups:
                out.append("%s: group %r is not declared" % (at, a.group))
            if a.end[0] == "loop" and not 0 <= a.end[1] < len(a.frames):
                out.append("%s: loops to frame %r of %d" % (at, a.end[1], len(a.frames)))
            if a.end[0] not in ("hold", "loop", "goto", "broken"):
                out.append("%s: unknown ending %r" % (at, a.end))
            out += ["%s: unknown name level %r" % (at, n.level) for n in a.names if n.level not in LEVELS]
            for i, f in enumerate(a.frames):
                out += ["%s frame %d: unknown box role %r" % (at, i, b.role) for b in f.boxes if b.role not in ROLES]
                if f.note and f.pieces:
                    out.append("%s frame %d: has pieces AND a note saying why it has none" % (at, i))
                for p in f.pieces:
                    if not (1 <= p.w <= 16 and 1 <= p.h <= 16 and 0 <= p.flips <= 3):
                        out.append("%s frame %d: impossible piece %r" % (at, i, p))
                    if p.line not in game.shared_lines and any(p.line not in q.lines for q in c.palettes
                                                               if q.group == c.palettes[0].group):
                        out.append("%s frame %d: palette line %d has no colours" % (at, i, p.line))
    ids = [s.id for s in game.stages]
    if len(ids) != len(set(ids)):
        out.append("%s: two stages share an id" % game.id)
    for s in game.stages:
        at = "%s stage %s" % (game.id, s.id)
        if not s.layers or not any(y.cells for y in s.layers):
            out.append("%s: draws nothing" % at)
        for y in s.layers:
            if any(len(p.get(y.id, ())) != 32 for _, p in s.palettes):
                out.append("%s: layer %s has a palette without 32 lines" % (at, y.id))
            if (y.x is None) != (s.frame is None):
                out.append("%s: layer %s: a camera without a capture, or the other way round" % (at, y.id))
            if any(not (0 <= cx < y.cols and 0 <= cy < y.rows) or k not in y.images for (cx, cy), (k, _, _) in y.cells.items()):
                out.append("%s: layer %s has a tile off the map or without a picture" % (at, y.id))
            if any(len(v) != y.tile * y.tile for v in y.images.values()):
                out.append("%s: layer %s has a tile of the wrong size" % (at, y.id))
    return out


def box_evidence(game: Game) -> dict:
    """Do the boxes sit on the sprites? The push box is the body, so it must lie within the drawn pieces' height, and
    the same boxes turned upside down mostly must not. {role, frames, inside, inside_if_upside_down}. A game that keeps
    its push boxes away from its frames is judged by the largest hurt box of a frame instead: the body again."""
    role = "push" if any(b.role == "push" for c in game.characters for a in c.anims for f in a.frames for b in f.boxes) else "hurt"
    n = good = flipped = 0
    for c in game.characters:
        for a in c.anims:
            for f in a.frames:
                push = max((b for b in f.boxes if b.role == role), key=lambda b: b.rx * b.ry, default=None)
                if push is None or not f.pieces:
                    continue
                top, bottom = min(p.y for p in f.pieces) - 12, max(p.y + 16 * p.h for p in f.pieces) + 12
                n += 1
                good += top <= push.cy - push.ry and push.cy + push.ry <= bottom
                flipped += top <= -push.cy - push.ry and -push.cy + push.ry <= bottom
    return {"role": role, "frames": n, "inside": good, "inside_if_upside_down": flipped}


# What a player does on a tick, as the strips under a comparison show it: (name, CSS colour).
PHASES = [("startup", "#3fae6b"), ("active", "#ff5a5a"), ("recovery", "#4a7dff"), ("moving", "#2f9fb0"), ("freeze", "#8d86a0"), ("hit stun", "#f0a030"),
          ("block stun", "#d9c23a"), ("in the air", "#c56be8"), ("down", "#7b4fc0"), ("getting up", "#a58be0"), ("held", "#e0559a"),
          ("landing", "#6fc9a0"),            # back on the ground: can attack or guard, but not walk yet
          ("free", "")]
PHASE = {name: k for k, (name, _) in enumerate(PHASES)}


def phase_runs(names):
    """['freeze', 'freeze', 'active'] -> [[4, 2], [1, 1]], indexes into PHASES"""
    out = []
    for name in names:
        if out and out[-1][0] == PHASE[name]:
            out[-1][1] += 1
        else:
            out.append([PHASE[name], 1])
    return out

"""Every special move as it was PERFORMED: games/vsav/sources/special-travel-census.txt, one line per performance.

The recording is probes/nbneo/special-travel.lua (its header says how, and what each field is). Here: the parser, the
timing counted from it, and which animations each move was seen to play. dx is forward, dy is up, from where the
character stood on the tick before the move began. Tick 1 is the first tick of the move.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

CENSUS = Path(__file__).resolve().parents[2] / "games" / "vsav" / "sources" / "special-travel-census.txt"
NORMALS = CENSUS.with_name("normal-travel-census.txt")     # PROBE_NORMALS=1: `input` is far, near, crouch, toward or jump-*
CONTACTS = CENSUS.with_name("contact-census.txt")          # PROBE_CLASH=contacts: what follows the first contact
PRESSES = CENSUS.with_name("jump-press-census.txt")         # PROBE_PRESS=1: every button on every tick of each jump
MOVEMENTS = CENSUS.with_name("movement-travel-census.txt")  # PROBE_MOVES=1: `input` is dash-forward, dash-forward-held, air-dash-forward, leap-up ...
STRENGTHS = {0: "light", 2: "medium", 4: "heavy", 6: "ES"}


@dataclass
class Thing:
    """a projectile (or other object) made during the move"""
    kind: str                       # "type.subtype", hexadecimal
    first: int                      # tick it is first there
    path: list                      # [(dx, dy, record, attack box, why it cannot be hit, k and c: what it does to the camera | "n": it touches nothing, it faces the other way than the character did at first)], one per tick
    clock: int = 0                  # the index its age is 0 at

    @property
    def type(self):
        return int(self.kind.split(".")[0], 16)


@dataclass
class Run:
    slug: str
    input: str
    button: str
    where: str                      # ground, air, guard, or down: the opponent was knocked down first
    close: bool                     # the opponent stood in throw range and could be hit
    move: int
    strength: str
    length: int | None              # ticks until the character is free; None: not within the recording
    land: int | None
    touched: bool
    height: int                     # how far above the ground it began
    path: list = field(default_factory=list)
    things: list = field(default_factory=list)
    asks: list = field(default_factory=list)      # [(tick, ticks in a row, kind, throw-box id, (dx, dy) of the object the box is at, or None)]: it asks whether it can grab

    doing: list = field(default_factory=list)     # what nbneo-rr's phase model calls each tick, as recorded: startup, active, recovery, free, ?pending ...

    leap: str = ""                  # from the air, out of a super jump: up, forward or back

    def timing(self):
        """(startup, active, recovery) in ticks, None where the character's own body has no attack box.
        active counts first to last attack tick; recovery runs to the tick the character is free."""
        hits = [k for k, p in enumerate(self.path) if p[3]]
        if not hits:
            return None
        return hits[0] + 1, hits[-1] - hits[0] + 1, None if self.length is None else self.length - 1 - hits[-1]


def _ticks(text):
    out = []
    for part in text.split(","):
        what, _, n = part.partition("*")
        x, y, record, box, *safe = what.split(":")
        out += [(int(x), int(y), int(record.lstrip("~"), 16), int(box, 16), "".join(safe), record[0] == "~")] * int(n or 1)
    return out


def _words(text):
    return [what for part in text.split(",") for what, _, n in [part.partition("*")] for _ in range(int(n or 1))]


def parse(text, base=10):
    """(runs, performances that did not come out as [slug, input, button, where]). base: how the number of the move is written; for a movement it is the state, in hex"""
    runs, none = [], []
    for line in text.splitlines():
        w = line.split()
        if not w or w[0] != "leg":
            continue
        where, _, close = w[4].partition("-")
        where, _, leap = where.partition("+")
        if w[5] == "none":
            none.append(w[1:5])
            continue
        kv = dict(x.split("=", 1) for x in w[5:] if not x.startswith("o="))
        ids = [x.split("*")[0].split("/") for x in kv["move"].split(",")]
        num = lambda k: None if kv[k] == "-" else int(kv[k])
        r = Run(w[1], w[2].replace("_", " "), w[3], where, bool(close), int(ids[0][0], base), STRENGTHS.get(int(ids[0][1], 16), ""), num("len"), num("land"),
                kv["c"] == "1", int(kv["h"]), _ticks(kv["p"]), doing=_words(kv["ph"]), leap=leap)
        for x in filter(None, kv.get("g", "").split(",")):
            tick, kind, box, dx, dy, n = re.fullmatch(r"(\d+):([a-z])(\d+)(?:@~?(-?\d+)/(-?\d+))?(?:\*(\d+))?", x).groups()
            r.asks.append((int(tick), int(n or 1), kind, int(box), None if dx is None else (int(dx), int(dy))))
        for x in w[5:]:
            m = re.fullmatch(r"o=([0-9A-F]+\.[0-9A-F]+)\??@(\d+)([+-]\d+)?/(.*)", x)
            if m:
                r.things.append(Thing(m[1], int(m[2]), _ticks(m[4]), int(m[3] or 0)))
        runs.append(r)
    return runs, none


def load():
    return parse(CENSUS.read_text())


def load_normals():
    return parse(NORMALS.read_text())[0]


def load_presses():
    """{(slug, jump-up.. or super-up.., button): (first tick an attack can start on, last one whose attack box still comes out in the air or None, tick the empty jump lands on)}"""
    out = {}
    for line in PRESSES.read_text().splitlines():
        if line.startswith("press "):
            _, slug, jump, button, land, ticks = line.split()
            came = [r for r in (t.split(":")[1].split("/") for t in ticks.split(",")) if r[0] != "-"]
            out[slug, jump, button] = int(came[0][0]), max((int(r[0]) for r in came if r[1] != "-"), default=None), int(land[5:])
    return out


def load_movements():
    return parse(MOVEMENTS.read_text(), 16)[0]


@dataclass
class Contact:
    """what followed the first contact of one move with a standing or guarding Morrigan"""
    apart: list[int]                # the distances that gave exactly this
    record: int                     # the animation record the move started with
    height: int
    at: int                         # the tick of the move it touched on
    how: str                        # hit, block or grab
    own: list[str]                  # what the attacker does on every tick from then on, in the recorder's words
    other: list[str]                # the same for the one who was touched


def load_contacts():
    """{(slug, input as the leg lines write it but `stand` for near and far, button): [Contact]}"""
    out = {}
    for line in CONTACTS.read_text().splitlines():
        if line.startswith("contact "):
            w = line.split()
            kv = dict(x.split("=", 1) for x in w[4:])
            out.setdefault((w[1], w[2].replace("_", " "), w[3]), []).append(
                Contact([int(x) for x in kv["d"].split(",")], int(kv["a"], 16), int(kv["h"]), int(kv["at"]), kv["how"], _words(kv["A"]), _words(kv["D"])))
    return out

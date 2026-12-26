"""The jump that a move from the air came out of, up to the tick before the move began: games/<game>/sources/leads.txt.
probes/nbneo/xmvsf-specials.lua, xmcota-specials.lua and special-travel.lua write these `lead` lines beside their travel and leg lines."""
import re

SPOT = re.compile(r"(-?\d+):(-?\d+):(~?)([0-9A-F]+)(~?)(?::[0-9A-F]+)?(?:\*(\d+))?")


def load(path):
    """{what the travel or leg line begins with: [(x, y, record, 0, it faces the other way)], one per tick}. Those of the two Marvel games: (number, move, stance, button), a list of such paths,
    as two motions can give one move; there y is counted from the ground, down. Vampire Savior: (character, input, button, how), y up from where the move began"""
    out = {}
    for line in path.read_text().splitlines() if path.exists() else ():
        if line.startswith("lead "):
            *head, spots = line.split(" ")[1:]
            out[tuple(head)] = _path(spots[2:], ",", 1)
        elif "| lead|" in line:
            _, number, move, stance, _, button, spots = line.split("| ", 1)[1].split("|")
            out.setdefault((int(number), move, stance, button), []).append(_path(spots, " ", -1))
    return out


def _path(text, between, forward):
    out = []
    for part in filter(None, text.split(between)):
        x, y, a, record, b, n = SPOT.fullmatch(part).groups()
        out += [(forward * int(x), int(y), int(record, 16), 0, bool(a or b))] * int(n or 1)
    return out


def before(leads, key, path):
    """the one of them that leads up to this path: the nearest in height to where it begins"""
    return min(leads.get(key, ()), key=lambda l: abs(l[-1][1] - path[0][1]) if l else 1e9, default=[]) if path else []

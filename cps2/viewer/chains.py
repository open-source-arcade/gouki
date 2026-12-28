"""data/chains/<game>.js: which attack chains into which, for docs/viewer/chains.js. The recordings are the source (tools/vsav_chains.py, tools/marvel_chains.py);
a pair they do not have is answered by the rule the ROM has, and says so.

{game, touch: the attack has to touch first, once: ways with one punch and one kick in them, notes, who: {character id: {way: 36 cells}}}
ways: stand, crouch, stand>crouch, crouch>stand, jump, super. Cells go by first button, then second, both in the order of BUTTONS.
A cell is [state, tick the second came out, tick of the first touch]; state 0 = does not chain, 1 = chains, 2 = the same light attack again, 3 = a special move came out instead, 4 = the rule has it and it did not come out;
ten more = nobody tried it, the rule says so. The ticks are left out where nothing came out.
"""
from cps2.viewer import chain_hits, slug
from tools import marvel_chains, vsav_chains

BUTTONS = ("LP", "MP", "HP", "LK", "MK", "HK")
WAYS = {"vsav": ("stand", "crouch", "stand>crouch", "crouch>stand", "jump"), "xmcota": ("stand", "crouch", "stand>crouch", "crouch>stand", "jump", "super")}
WAYS["xmvsf"] = WAYS["xmcota"]
TRIED = "Every pair of buttons was tried in the running game, against somebody who was kept close by."
RIGHT = {"vsav": "eight", "xmcota": "more than eight", "xmvsf": "nine"}      # tests/test_chain_hits.py holds them to it
SUPER = "A super jump is drawn as high as an ordinary jump here: the attacks were recorded in one of those."
SHOWN = ["The other side stands still and does not guard. In a jump they jump along at the same height until the first touch.",
         "The route is put together from recordings of single attacks: when it touches, how long both stand still, how far the other side slides or falls, and on which ticks the next button works. Whether an attack reaches is worked out from its boxes.",
         "It is close, not exact. Random routes with random timing were played in the running game and compared: in %s of ten the same attacks touched, each within a tick. An attack that just reaches or just misses here can do the other in the game.",
         "The other side is always the same character. Others have other hurt boxes, and heavier or lighter ones may slide differently.",
         "There are no corners here: in one, the attacker is pushed back instead. Hit sparks and shots are not drawn, and how far a shot reaches is not known here."]
NOTES = {
    "vsav": ["The order is the same for everybody: light, medium, heavy, and punch before kick. Any step may be left out, and standing and crouching may be mixed.",
             "The attack has to touch first, hit or blocked. Some light attacks on the ground can also be repeated, even when they miss: which ones differs by fighter, and is as recorded.",
             TRIED, *SHOWN, "Attacks out of a dash are not here: for many they do not chain, and why is not known yet. Neither are chains into special moves."],
    "xmcota": ["Every attack has a rank, by fighter and stance. Another attack comes out of it when its rank is higher.",
               "The attack does not have to touch: this works on a miss as well, on the frames of an attack that allow it.",
               "A plain jump has room for one punch and one kick. A super jump has no such limit.",
               TRIED, *SHOWN, SUPER, "Chains into special moves are not here."],
    "xmvsf": ["Every attack has a rank, by fighter and stance. Another attack comes out of it when its rank is higher.",
              "The attack has to touch first, hit or blocked.", TRIED, *SHOWN, SUPER, "Chains into special moves are not here."]}


def _vsav(names):
    rule, out = vsav_chains.masks(), {}
    ids = {slug(n).replace("-", ""): slug(n) for n in names}
    for line in vsav_chains.CENSUS.read_text().splitlines():
        _, who, way, a, b, touch, what, *at = line.split("|")
        if touch != "touch" or way not in WAYS["vsav"]:
            continue
        kind = what.split(":")
        if kind[0] in ("none", "nothing"):
            cell = [10 + (b in rule[a])]
        elif kind[0] == "-":
            cell = [4 * (b in rule[a])]
        else:                                     # another attack than the one before is never a repetition: the light one had come out again by itself
            cell = [2 if a == b else 1, int(kind[0]), int(at[0].split("@")[1])] if kind[1] == "chain" or a == b else [4 * (b in rule[a])]
        out.setdefault(ids[who], {}).setdefault(way, {})[a, b] = cell
    return out


def _marvel(game, names):
    ranks, out = marvel_chains.ranks(game), {}
    for line in (marvel_chains.ROOT / "games" / game / "sources/marvel-chains.txt").read_text().splitlines():
        _, who, way, a, b, touch, what, *at = line.split("|")
        if touch != "touch":
            continue
        says = marvel_chains.allowed(game, ranks[int(who)], way, a, b, "touch")
        if what in ("none", "nothing", "touched"):
            cell = [10 + says]
        elif what == "-":
            cell = [says and (3 if marvel_chains.both(game, int(who), a, b) else 4)]
        else:
            cell = [1, int(what.split(":")[0]), int(at[0].split("@")[1])]
        out.setdefault(slug(names[int(who)]), {}).setdefault(way, {})[a, b] = cell
    return out


def doc(pack):
    """None for a game nobody recorded this in."""
    game = pack.id
    if game not in WAYS:
        return None
    who = _vsav(_names()) if game == "vsav" else _marvel(game, pack.get("viewer.characters"))
    if game == "vsav":
        ids = {slug(n).replace("-", ""): slug(n) for n in _names()}
        name, other = ids.get, "morrigan"
    else:
        named = pack.get("viewer.characters")
        name, other = (lambda w: slug(named[int(w)])), slug(named[chain_hits.other(game)])
    return {"other": other, "strict": game != "vsav", "fades": game == "vsav", **chain_hits.pages(game, name), "game": game, "touch": game != "xmcota", "once": ["jump"] if game == "xmcota" else [], "notes": [n.replace("%s", RIGHT[game]) for n in NOTES[game]],
            "who": {c: {w: [ways[w][a, b] for a in BUTTONS for b in BUTTONS] for w in WAYS[game]} for c, ways in who.items()}}


def _names():
    import json
    return json.loads((vsav_chains.ROOT / "games/vsav/anims.json").read_text())["characters"]

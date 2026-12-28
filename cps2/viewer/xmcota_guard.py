"""What guarding looks like in X-Men: Children of the Atom: games/xmcota/sources/guard.txt (probes/nbneo/xmcota-guard.lua), read by marvel_guard.py.

    python3 -m unittest tests.test_xmcota_guard
"""
from __future__ import annotations

from pathlib import Path

from cps2.viewer.marvel_guard import ART, Recording, code as _code

GUARD = Path(__file__).resolve().parents[2] / "games/xmcota/sources/guard.txt"
WITH = 1                                # Psylocke, one side of every recording
NOTES = [
    "One side is always the same character, because that is how it was recorded. How long a block lasts depends on the attack, not on who guards.",
    "Everything was read a moment before the game looks for contacts, so a freeze shows on the tick after the touch.",
    "A jumping attack is from a jump forward, pressed as late as it can be and still touch. \"Landing\" on the strip means that a jumper can already attack or guard, but not walk yet.",
    "Special moves are done from 50 pixels when they touch from there, otherwise from as near to that as they do. One that is missing did not touch someone who guards from 50 to 175 pixels away, did not come out, or was not over within 7 seconds.",
    "Special moves from a jump, and guarding in the air, were recorded in the open only. Guarding in the air is a jump straight up against normal attacks from the ground.",
    "Moves that follow another one, jumps backward or straight up, and attacks from super jumps are not recorded yet.",
    "The attacker does one attack and then stands still, or presses the same button again as soon as it works. In a match they would mix it with throws and other attacks.",
    "Hitting back is a crouching light kick, pressed on the first tick on which it comes out.",
    "A guard cancel here is a super move, entered in the block. Any button and any other motion did nothing: 63 combinations of buttons after nine motions were tried in the middle of a block, so there is no push block.",
    "One super is shown for each character, entered right after the touch. Most have only one that comes out this way.",
    "Armour holds or breaks as it did in that one exchange, begun with the armour fresh.",
    "Up close at least one fighter has other standing punches than from further away. Here are the ones that come out at the distance shown.",
    "Both had a full meter all the time. The glow around a fighter with meter is left out: it is there whether anything touches or not.",
    "Hit sparks, flashes and shots are where the game had them.",
]
ANSWERS = {"cancel": "A super move does not wait for the block to end. It needs the full motion, and the meter for it."}
THROWS = "Holding back does nothing against a throw from nearby: there is no attack to guard yet, so nobody is in the guard pose. Somebody who already is cannot be thrown."      # [ROM 0x0153BE to 0x0154BA: the test refuses the states 0x1C and 0x1E]
RULES = {"middle": 448, "tight": 1, "quick": 1, "aloft": 1, "throws": THROWS, "answers": ANSWERS, "notes": NOTES}


def kinds(c):
    if c >= 0x800:
        return "hit" if c >= 0xC00 else "held"
    return {0x28: "down", 0x1A: "getting up", 0x16: "falling", 0x04: "landing"}.get(c) or ("attack" if c >= 0x20 else None)


AURA = range(0x0B4252, 0x0B4350)       # [MEASURED] none with less than half a meter, the first 16 pictures with a full one, the other 16 in between: 0xFF4000 character +0x195 set to 0, 0x20, 0x47, 0x60, 0x8D, 0x8E, 0x8F
RECORDING = Recording(GUARD, WITH, kinds, {0x00, 0x02, 0x06, 0x08, 0x0A, 0x1C}, aura=AURA)      # Storm and Magneto hover a little above the ground in these
exchanges, begins, side, docs, art, _aloft = RECORDING.exchanges, RECORDING.begins, RECORDING.side, RECORDING.docs, RECORDING.art, RECORDING.aloft

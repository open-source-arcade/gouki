"""What guarding looks like in X-Men vs. Street Fighter: games/xmvsf/sources/guard.txt (probes/nbneo/xmvsf-guard.lua), read by marvel_guard.py.

    python3 -m unittest tests.test_xmvsf_guard
"""
from __future__ import annotations

from pathlib import Path

from cps2.viewer.marvel_guard import ART, Recording

GUARD = Path(__file__).resolve().parents[2] / "games/xmvsf/sources/guard.txt"
WITH = 9                                # Ryu, one side of every recording


def kinds(c):
    """[MEASURED] what the byte +0xA0 stands for; 0x30 and 0x32 are the one who throws, 0x34 the one who is thrown"""
    return {0x36: "hit", 0x34: "held", 0x2E: "down", 0x22: "getting up", 0x28: "attack", 0x2A: "attack", 0x30: "attack", 0x32: "attack", 0x1C: "falling", 0x1E: "falling", 0x04: "landing", 0x08: "landing"}.get(c)


RECORDING = Recording(GUARD, WITH, kinds, {0x00, 0x02, 0x08, 0x0C, 0x0E, 0x10, 0x12, 0x14, 0x24}, jumps=True, short=8)
exchanges, begins, side, docs, art = RECORDING.exchanges, RECORDING.begins, RECORDING.side, RECORDING.docs, RECORDING.art
NOTES = [
    "One side is always the same character, because that is how it was recorded. How long a block lasts depends on the attack, not on who guards.",
    "A jumping attack is from a jump forward, pressed as late as it can be and still touch. \"Landing\" on the strip means that a jumper can already attack or guard, but not walk yet.",
    "Special moves are done from 50 pixels when they touch from there, otherwise from as near to that as they do. One that is missing did not touch someone who guards from 50 to 175 pixels away, did not come out, or was not over within 7 seconds.",
    "Special moves from a jump, and guarding in the air, were recorded in the open only. Guarding in the air is a jump straight up against normal attacks from the ground.",
    "Not recorded yet: attacks out of super jumps, second jumps, air dashes and flights, jumps backward or straight up, and special moves against somebody who guards in the air.",
    "Against a super the guard is held from before it freezes the screen: during that nobody can start to guard.",
    "The attacker does one attack and then stands still, or presses the same button again as soon as it works. In a match they would mix it with throws and other attacks.",
    "Hitting back is a crouching light kick, pressed on the first tick on which it comes out.",
    "Push blocks and tag counters are entered on the tick after the touch. A push block entered later comes out later, up to the last tick of the block.",
    "The partner who jumps in is always the same one here, because the teams were. Both sides had a full meter all the time.",
    "Armour holds or breaks as it did in that one exchange, begun with the armour fresh.",
    "Hit sparks, flashes and shots are where the game had them.",
]
LESSONS = {
    "Jumping in": "An attack from the air has to be guarded standing. The attacker can press again on the second tick after they land, often while you are still stuck. Here a low kick follows, so you guard high, then low.",
    "Guarding in the air": "In a jump you can guard too, and here it works against everything but grabs, high or low, from the air or from the ground. In a plain jump you get one guard, and then nothing until you land.",
    "Early or late": None, "Cross-ups": None,
    "Push block": "Press all three punches together while you are blocking. The attacker is thrown far back. It works on any tick from the touch to the end of the block, but not before the touch. You are busy longer than with a plain block, so it is for getting room, not for hitting back.",
    "Guard cancel": "While blocking, enter back, down-back, down and both heavy buttons. Your partner jumps in, attacks, and takes your place. It costs one level of the meter."}
ANSWERS = {"push": "All three punches at once, on any tick from the touch to the end of the block, throw the attacker back. It starts when the freeze is over, at the earliest.",
           "cancel": "It costs one level of the meter, and works only while there is a partner. Everything stands still for a moment before the partner attacks."}
RULES = {"middle": 384, "quick": 1, "aloft": 1, "answers": ANSWERS, "name": {"cancel": "Tag counter"}, "notes": NOTES, "lessons": LESSONS}

"""The game speeds, as docs/viewer/speed.js wants them: which ticks are worked out and never drawn. All from the ROM ([speed] in each game.toml).

Two ways to do it. A pattern of 32 bits: tick n of the game's counter is not drawn when bit n mod 32 is set. Or one more tick every so many
frames: the game goes round its loop twice in that frame, and only the second is drawn.

    python3 -m unittest tests.test_speeds
"""
from cps2 import image


def of(pack):
    """{"list": [{"name", "of", "skip"}], "usual": index the machine starts at, "note": what else is known, or ""}, or None"""
    names = pack.opt("speed.names")
    if not names:
        return None
    if pack.opt("speed.pattern_table") is not None:
        menu = image.load(pack, pack.get("speed.speed_table_view"))[pack.get("speed.speed_table"):]
        words = image.load(pack, pack.get("speed.pattern_table_view"))[pack.get("speed.pattern_table"):]
        rows = [int.from_bytes(words[4 * (menu[r] & 15):4 * (menu[r] & 15) + 4], "big") for r in pack.get("speed.rows")]
        out = [(32, [n for n in range(32) if w >> n & 1]) for w in rows]
    else:
        code = image.load(pack, "code") if pack.opt("speed.extra_every_at") else b""
        out = [(1, [])]
        for at in pack.opt("speed.extra_every_at") or ():
            if code[at:at + 2] != b"\x1b\x7c":
                raise ValueError("no move.b #n,d16(a5) at 0x%06X" % at)
            n = code[at + 3]                             # after n frames one more tick: n + 1 ticks in n frames
            out.append((n + 1, [n - 1]))
    if len(out) != len(names):
        raise ValueError("%d names for %d speeds" % (len(names), len(out)))
    return {"list": [{"name": name, "of": n, "skip": skip} for name, (n, skip) in zip(names, out)], "usual": pack.get("speed.usual"), "note": pack.opt("speed.note") or ""}

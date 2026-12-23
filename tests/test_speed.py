"""The ROM's frameskip patterns (cps2/db/typed/speed.py) against nbneo-rr's port (its lua/model/frameskip.lua).

This is an INDEPENDENT VERIFICATION of nbneo-rr's table, not a tautology between two copies of one source:
Frameskip.PATTERNS was transcribed into Lua by hand in that repo and nothing outside it had checked it; gouki reads the
16 longwords straight from the ROM image (code view, as the game reads them PC-relative at 0x008E56), with a
different reader in a different language. All 16 agreeing is two-source agreement (nbneo-rr, 2026-10-06: "the only
one that exists"). Skipped (not passed) where nbneo-rr or the cached image is absent.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NBNEO = Path.home() / "dev" / "anita" / "nbneo-rr" / "lua" / "model" / "frameskip.lua"
IMAGE = ROOT / ".cache" / "vsav" / "program-code.bin"


def rom_patterns(base=0x8E6C, n=16):
    b = IMAGE.read_bytes()          # CODE view: 0x008E56 reads the table PC-relative
    return [int.from_bytes(b[base + 4 * k:base + 4 * k + 4], "big") for k in range(n)]


class TestSpeed(unittest.TestCase):
    def test_drawn_frames(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from cps2.db.typed.speed import drawn
        self.assertEqual(drawn(0, 0, 40), 40)                       # normal speed: every tick drawn
        self.assertEqual(drawn(0x22222222, 0, 32), 24)              # turbo 3: one in four ticks undrawn
        self.assertEqual(drawn(0x10841084, 7, 32), 26)              # a whole cycle is the same from any start

    @unittest.skipUnless(NBNEO.exists() and IMAGE.exists(), "nbneo-rr or the cached vsav image is absent")
    def test_rom_patterns_equal_nbneo_port(self):
        text = NBNEO.read_text()
        text = text[text.index("Frameskip.PATTERNS = {"):]                # only the PATTERNS block, not the speed table
        text = text[:text.index("}")]
        port = {int(k): int(v, 16) for k, v in re.findall(r"\[(\d+)\]\s*=\s*(0x[0-9A-Fa-f]+)", text)}
        self.assertEqual(sorted(port), list(range(16)))
        self.assertEqual([port[k] for k in range(16)], rom_patterns())


if __name__ == "__main__":
    unittest.main()

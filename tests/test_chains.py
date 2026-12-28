"""Chain combos: the ROM's rules name what the game did, in three games.

    python3 -m unittest tests.test_chains        # PASS = OK, about 1 s. Needs the ROMs (GOUKI_ROMS) and SKIPS by name without
"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import roms  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402


class TestChains(unittest.TestCase):
    def check(self, game, *cmd):
        try:
            roms.rom_zip(load_pack(game))
        except FileNotFoundError as e:
            self.skipTest("no ROMs: %s" % e)
        r = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_xmcota(self):
        self.check("xmcota", "tools/marvel_chains.py", "--game", "xmcota")

    def test_xmvsf(self):
        self.check("xmvsf", "tools/marvel_chains.py", "--game", "xmvsf")

    def test_vsav(self):
        self.check("vsav", "tools/vsav_chains.py")


if __name__ == "__main__":
    unittest.main()

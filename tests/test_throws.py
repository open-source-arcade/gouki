"""Throws in all four games: the boxes of the ROM against the throws tried in the running games, and what the page gets of them.

    python3 -m unittest tests.test_throws -v        # PASS: all ok; without the ROMs they are skipped
"""
import contextlib
import io
import unittest

from cps2 import roms
from cps2.gamepack import load_pack


def there(game):
    try:
        return bool(roms.rom_zip(load_pack(game)))
    except Exception:                                      # whatever says that there is no ROM
        return False


def quiet(main, argv):
    import sys
    was, sys.argv = sys.argv, argv
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            return main(), out.getvalue()
    finally:
        sys.argv = was


class Throws(unittest.TestCase):
    @unittest.skipUnless(there("xmcota") and there("xmvsf"), "needs both Marvel ROMs")
    def test_the_marvel_games(self):
        from tools import marvel_throws
        code, said = quiet(marvel_throws.main, ["marvel_throws.py"])
        self.assertEqual(code, 0, said[-300:])

    @unittest.skipUnless(there("sfa3"), "needs the sfa3 ROM")
    def test_alpha_3(self):
        from tools import sfa3_throws
        code, said = quiet(sfa3_throws.main, ["sfa3_throws.py"])
        self.assertEqual(code, 0, said)

    @unittest.skipUnless(there("sfa3"), "needs the sfa3 ROM")
    def test_alpha_3_on_the_page(self):
        from cps2.viewer import sfa3
        from tools import anim_from_rom as A
        got = sfa3._throws(A._buf("sfa3", "code"), A._buf("sfa3", "data"))
        self.assertGreater(len(got), 25)
        zangief = got[16]
        self.assertEqual([t.label for t in zangief[:2]], ["Throw, two punches", "Throw, two kicks"])
        self.assertTrue(all(t.box.role == "throw" and t.box.rx and t.box.ry for ts in got.values() for t in ts))
        reach = lambda who: got[who][0].box.rx - got[who][0].box.cx          # they face left
        self.assertGreater(reach(16), reach(0))                              # who is known for throws reaches further

    def test_vampire_savior_on_the_page(self):
        from cps2.viewer import vsav
        self.assertIn(("Throw, HP", 60), vsav._throws(1))
        self.assertIn(("Negative Stolen 360+HP", 62), vsav._throws(1))
        self.assertEqual(vsav._throws(6), [])                                # throws another way: absent, not made up


if __name__ == "__main__":
    unittest.main()

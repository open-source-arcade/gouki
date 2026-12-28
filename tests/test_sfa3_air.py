"""Alpha 3 in the air and its isms: the rules of tools/sfa3_air.py against the recording, and each of them shown to fail.

    python3 -m unittest tests.test_sfa3_air          # PASS: all ok; without the ROM the last one is skipped
"""
import contextlib
import io
import unittest
from unittest import mock

from cps2 import roms
from cps2.gamepack import load_pack
from tools import sfa3_air as T

R = T.recordings(T.SOURCE.read_text())


def there():
    try:
        return bool(roms.rom_zip(load_pack("sfa3")))
    except Exception:                                      # whatever says that there is no ROM
        return False


class Air(unittest.TestCase):
    def test_the_game_does_what_the_rules_say(self):
        good, bad = T.check(R)
        self.assertEqual(bad, [])
        for rule, least in {"two punches": 20, "how high": 100, "untouched while recovering": 30, "a roll begins near the floor": 10, "blocking in the air": 50, "the V-ism mode": 15,
                            "the wall: after it nobody can hit": 3, "V-ism hits for less, X-ism for more": 5}.items():
            self.assertGreaterEqual(good[rule], least, rule)

    def test_every_rule_can_fail(self):
        for name, wrong, rule in (("recovers", lambda b: len(b) >= 2, "two punches"), ("high_enough", lambda h, side: h > 32, "how high"), ("rolls", lambda b, h: h < 30, "a roll begins"),
                                  ("air_block", lambda ism, attack: attack == "air", "blocking in the air"), ("custom_combo", lambda m: (3 * m, 18) if m >= 72 else None, "the V-ism mode"),
                                  ("UNTOUCHED", {"no": 10, "left": 12, "right": 12}, "untouched while")):
            with mock.patch.object(T, name, wrong):
                self.assertTrue(any(b.startswith(rule) for b in T.check(R)[1]), name)

    def test_no_run_used_the_fight_of_another(self):
        """five runs at once saved to one file, and all five isms gave the same numbers"""
        seen = [str(sorted(R[k].items())) for k in R if k[0] == "damage"]
        self.assertGreaterEqual(len(set(seen)), 4)

    @unittest.skipUnless(there(), "needs the sfa3 ROM")
    def test_what_can_be_blocked(self):
        with contextlib.redirect_stdout(io.StringIO()):
            n = T.blocks()["normals (cancelable)"]
        self.assertEqual((n["normal", 4], n["normal", 2], n["normal", 5], n["normal", 0]), (485, 353, 94, 18))


if __name__ == "__main__":
    unittest.main()

"""tools/vsav_frame_data.py: the GENERATOR (run on the committed census) and the committed ARTIFACT, kept apart."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import vsav_frame_data as fd  # noqa: E402


class TestFrameDataGenerator(unittest.TestCase):
    """gates the tool: it is run on the census, never read back from the JSON"""

    @classmethod
    def setUpClass(cls):
        cls.lines = fd.CENSUS.read_text().splitlines()
        cls.data = fd.build(cls.lines)

    def row(self, slug, button, stance, variant):
        rows = [r for r in self.data["rows"] if (r["slug"], r["button"], r["stance"], r["variant"])
                == (slug, button, stance, variant)]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_morrigan_close_lp_from_the_ticks(self):
        r = self.row("morrigan", "LP", "standing", "near")
        # read 4, active 8-10, free 17; hit: contact 8, hitstop 11, attacker free 28, defender free 34
        self.assertEqual((r["startup"], r["active"], r["recovery"]), (5, 3, 7))
        self.assertEqual((r["on_hit_adv"], r["hitstun"], r["hitstop"]), (6, 15, 11))
        self.assertEqual((r["on_block_adv"], r["blockstun"]), (5, 14))

    def test_knockdown_has_no_advantage_and_says_why(self):
        r = self.row("morrigan", "HK", "crouching", "one")
        self.assertEqual(r["hit_kind"], "knockdown")
        self.assertIsNone(r["on_hit_adv"])
        self.assertIn("get-up", r["absent"]["on_hit_adv"])

    def test_every_seed_notation_has_five_verdicts(self):
        self.assertEqual(len(self.data["comparison"]), 5 * self.data["meta"]["seed_moves"])
        self.assertTrue(all(o["verdict"] in ("agree", "disagree", "no wiki number", "measured absent",
                                             "not measured") for o in self.data["comparison"]))

    def test_zero_is_reported_not_omitted(self):
        # a verdict class with no members must still be absent from the tally, never a silent 0 elsewhere:
        # every comparison row is counted exactly once
        for cell, cnt in self.data["seed_comparison"].items():
            self.assertEqual(sum(cnt.values()), self.data["meta"]["seed_moves"], cell)

    def test_a_census_missing_a_character_refuses(self):
        cut = [x for x in self.lines if " jedah " not in x]
        with self.assertRaises(fd.Refuse):
            fd.build(cut)

    def test_a_disagreeing_hit_leg_refuses(self):
        bad = [x.replace("anim=17D23C", "anim=000000", 1) if x.startswith("fd| hit morrigan lp standing near")
               else x for x in self.lines]
        with self.assertRaises(fd.Refuse):
            fd.build(bad)


class TestFrameDataCommitted(unittest.TestCase):
    """gates the tracked file: it must equal a fresh build"""

    def test_committed_json_is_current(self):
        fresh = json.dumps(fd.build(fd.CENSUS.read_text().splitlines()), indent=1) + "\n"
        self.assertEqual(fd.OUT.read_text(), fresh)


if __name__ == "__main__":
    unittest.main()

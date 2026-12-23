"""Character-name reconciliation -- one module, four naming systems.

Regression test for two shipped defects, both silent: a palette lookup that
resolved nothing for 9 of 20 characters and fell back to the previous
character's colours, and a portrait lookup that dropped 9 of 22 faces when the
viewer switched from the human answers' names to the ROM's.

Both failed the same way -- construct a name, assume it exists, degrade
quietly. So these tests assert resolution against REAL string sets from both
naming systems, in both directions.
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import names  # noqa: E402

# The two systems that must interoperate.
ROM_NAMES = ["Ryu", "Ken Masters", "Akuma", "Charlie Nash", "Chun-Li", "Adon",
             "Sodom", "Guy", "Birdie", "Rose", "M. Bison", "Sagat", "Dan Hibiki",
             "Sakura Kasugano", "Rolento F. Schugerg", "Dhalsim", "Zangief",
             "Gen", "Balrog", "cammy", "Edmond Honda", "Blanka"]
HUMAN_NAMES = ["Ryu", "Ken", "Gouki (Akuma)", "Charlie", "Chun-Li", "Adon",
               "Sodom", "Guy", "Birdie", "Rose", "Sagat", "Dan", "Sakura",
               "Rolento", "Dhalsim", "Zangief", "Gen", "Balrog (Boxer)",
               "Cammy", "E. Honda"]
SITE_SLUGS = ["ryu", "ken", "gouki", "charlie", "chunli", "adon", "sodom", "guy",
              "birdie", "rose", "bison", "sagat", "dan", "sakura", "rolento",
              "dhalsim", "zangief", "gen", "boxer", "cammy", "ehonda", "blanka"]


class TestResolve(unittest.TestCase):
    def test_every_human_name_finds_a_rom_name(self):
        for name in HUMAN_NAMES:
            self.assertIsNotNone(names.resolve(name, ROM_NAMES), name)

    def test_every_rom_name_finds_a_site_slug(self):
        for name in ROM_NAMES:
            self.assertIsNotNone(names.resolve(name, SITE_SLUGS), name)

    def test_every_human_name_finds_a_site_slug(self):
        for name in HUMAN_NAMES:
            self.assertIsNotNone(names.resolve(name, SITE_SLUGS), name)

    def test_the_four_that_genuinely_differ(self):
        # These cannot be reached by prefix and are the reason ALIASES exists.
        self.assertEqual(names.resolve("Akuma", SITE_SLUGS), "gouki")
        self.assertEqual(names.resolve("Balrog", SITE_SLUGS), "boxer")
        self.assertEqual(names.resolve("M. Bison", SITE_SLUGS), "bison")
        self.assertEqual(names.resolve("Edmond Honda", SITE_SLUGS), "ehonda")

    def test_abbreviations_need_no_alias(self):
        self.assertEqual(names.resolve("Ken Masters", SITE_SLUGS), "ken")
        self.assertEqual(names.resolve("Sakura Kasugano", SITE_SLUGS), "sakura")
        self.assertEqual(names.resolve("Rolento F. Schugerg", SITE_SLUGS), "rolento")

    def test_a_stranger_resolves_to_nothing(self):
        # None is a real answer. Returning somebody else would be the bug.
        self.assertIsNone(names.resolve("Morrigan", SITE_SLUGS))
        self.assertIsNone(names.resolve("Q", SITE_SLUGS))

    def test_short_names_do_not_match_by_accident(self):
        self.assertIsNone(names.resolve("Ge", ["gen", "guy"]))

    def test_variants_covers_both_halves_of_a_two_name_answer(self):
        self.assertIn("gouki", names.variants("Gouki (Akuma)"))
        self.assertIn("akuma", names.variants("Gouki (Akuma)"))


if __name__ == "__main__":
    unittest.main()

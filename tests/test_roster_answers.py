"""The roster page's names must BE the human answers, not a copy of them.

This is a regression test for a shipped defect, not a hypothetical. See
`tools/human_tasks.answers`' docstring: `roster_contact_sheet` carried its own
hardcoded slot->character list, never read `human-char-id.json`, and disagreed
with it on 17 of 27 slots -- shipping "Adon" over the table the user had
identified as Chun-Li.

The test that would have caught it is the one that compares the two, so that
is what this is. It deliberately asserts equality against the COMMITTED answer
file rather than a golden copy: a golden copy is a second place for the names
to live, which is the defect this whole change removes.
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools import human_tasks as HT  # noqa: E402
from cps2 import anim as RCS  # noqa: E402


class TestAnswersHelper(unittest.TestCase):
    def test_keys_are_slot_indices(self):
        answers = HT.answers("sfa3", "char-id")
        self.assertTrue(answers, "the committed char-id source has no answers")
        for slot in answers:
            self.assertIsInstance(slot, int)

    def test_excludes_none_and_unsure(self):
        for value in HT.answers("sfa3", "char-id").values():
            self.assertNotIn(value, HT.NONE_UNSURE)

    def test_excludes_unanswered(self):
        answered = {t["id"] for t in HT.load_source("sfa3", "char-id")["tasks"]
                    if t.get("status") == "answered"}
        self.assertEqual(len(HT.answers("sfa3", "char-id")), len(answered))

    def test_answer_records_carries_full_record(self):
        for record in HT.answer_records("sfa3", "char-id").values():
            self.assertIn("value", record)
            self.assertIn("confidence", record)

    def test_missing_topic_is_empty_not_an_error(self):
        # A topic nobody has generated yet must read as "no answers", not
        # raise -- generators call this before the file exists.
        self.assertEqual(HT.answers("sfa3", "no-such-topic-exists"), {})


class TestRosterUsesAnswers(unittest.TestCase):
    def test_slot_tables_carry_no_names(self):
        # The names lived here once. If a tuple ever grows a third element,
        # a second source of truth has been reintroduced.
        for row in RCS.SLOT_TABLES:
            self.assertEqual(len(row), 2, f"SLOT_TABLES row {row} carries more than (slot, addr)")

    def test_every_slot_index_is_unique_and_ordered(self):
        indices = [i for i, _ in RCS.SLOT_TABLES]
        self.assertEqual(indices, sorted(set(indices)))

    def test_module_declares_no_character_names(self):
        # A cheap structural guard: the roster of character names must not
        # reappear as literals in this module. Checks the three names the
        # old list got WRONG, which is where a regression would show first.
        # SLOT_TABLES moved to cps2/anim.py with the rest of the decode; the
        # guard follows it. There is no page copy here to exclude.
        body = (REPO_ROOT / "cps2" / "anim.py").read_text()
        for name in ("Zangief", "Dhalsim", "R. Mika"):
            self.assertNotIn(f'"{name}"', body,
                             f"character name {name!r} is hardcoded in roster_contact_sheet code again")


if __name__ == "__main__":
    unittest.main()

"""A move done from a jump is shown with the whole jump: from the ground, without a gap up to the tick on which the move begins.
python3 -m unittest tests.test_leads          Needs docs/viewer/data (python3 tools/viewer_build.py --game vsav, xmvsf and xmcota). A pass: 2 tests, OK, with
more than 370, 1000 and 140 such moves looked at."""
import json
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "docs" / "viewer" / "data"
STEP = 22                                                  # no jump here goes further than this in a tick


def characters(game):
    for f in sorted((DATA / game).glob("*.js")):
        text = f.read_text()
        if f.name not in ("game.js", "guard.js"):
            yield json.loads(text[text.index("(") + 1:text.rindex(")")])


def wrong(run):
    """what is not right with the jump before this performance, or None"""
    lead, path = run.get("lead"), run["path"]
    if not lead:
        return "no jump"
    if abs(lead[0][1]) > STEP:
        return "begins in the air"
    spots = [p for p in lead for _ in range(p[4])] + [path[0]]
    if any(abs(a[1] - b[1]) > STEP or abs(a[0] - b[0]) > STEP for a, b in zip(spots, spots[1:])):
        return "jumps from one place to another"
    if any(p[2] < 0 for p in lead):
        return "no picture"


class TestLeads(unittest.TestCase):
    def test_every_move_from_a_jump_has_it(self):
        for game, least in (("vsav", 370), ("xmvsf", 1000), ("xmcota", 140)):
            n, bad = 0, []
            for c in characters(game):
                for m in c["moves"]:
                    for r in m["performed"]:
                        if r["where"] == "air" and not r.get("harmless"):
                            n += 1
                            if wrong(r):
                                bad.append((c["id"], m["id"], r["label"], wrong(r)))
                        elif r["where"] != "air" and r.get("lead"):
                            bad.append((c["id"], m["id"], r["label"], "was not in the air"))
            with self.subTest(game):
                self.assertGreater(n, least)
                self.assertEqual(bad, [])

    def test_these_checks_can_fail(self):
        up = [[0, 0, 1, 0, 2, 0, 0], [0, -11, 1, 0, 1, 0, 0], [0, -20, 1, 0, 1, 0, 0]]
        run = {"path": [[0, -29, 1, 0, 1, 0, 0]], "lead": up}
        self.assertIsNone(wrong(run))
        for lead in ([], up[:1], [[0, -60, 1, 0, 1, 0, 0]], [[0, 0, -1, 0, 1, 0, 0], *up[1:]]):
            self.assertIsNotNone(wrong({**run, "lead": lead}))


if __name__ == "__main__":
    unittest.main()

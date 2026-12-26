"""The Guarding page of X-Men vs. Street Fighter: the game's rules hold in every recorded exchange, and what the page says agrees with the recording.
python3 -m unittest tests.test_xmvsf_guard          Needs docs/viewer/data (python3 tools/viewer_build.py --game xmvsf)."""
import collections
import tempfile
import unittest
from pathlib import Path

from cps2.viewer import xmvsf, xmvsf_guard
from tests.marvel_page import PAGE, Page, blocked, normal

R = xmvsf_guard.RECORDING
PAGE_ = Page("xmvsf", R, late=0)
ES, told, wrong, after_guard = PAGE_.es, PAGE_.told, PAGE_.wrong, PAGE_.after_guard
FIGHTERS = [n for n in range(18) if n != 8]


class TestGuard(unittest.TestCase):
    def test_the_recording_is_whole(self):
        pairs = {(n, 9) for n in FIGHTERS} | {(9, n) for n in FIGHTERS}
        for act in ("crouch", "stand", "strike", "push", "cancel", "air"):
            self.assertEqual({(e.attacker, e.defender) for e in ES if e.act == act}, pairs, act)
        for stance in ("stand", "crouch"):
            self.assertGreater(len({(e.attacker, e.defender, e.button) for e in ES if e.stance == stance and not e.corner}), 33 * 6 - 12, stance)
        self.assertEqual({e.attacker for e in ES if e.move and e.move[0] == "Throw"}, set(FIGHTERS))
        self.assertEqual({(e.attacker, e.defender) for e in ES if e.met[0][2] == "armour"} - {(9, 6)}, set())      # Juggernaut's

    def test_every_picture_is_known(self):
        self.assertEqual(PAGE_.lost(), {})

    def test_sparks(self):
        """every block has its flash, and every push its ring, at the place of the one who pushes"""
        n = collections.Counter()
        for e in ES:
            near = [r for first, _, _, _, _, r in e.loose if e.at <= first <= e.at + 2]
            n[e.met[0][2], any(0x0F9E00 <= r[0][0] < 0x0FC000 for r in near)] += 1
            if e.act == "push" and normal(e):
                n["ring", any(first in range(e.press[1] - 1, e.press[1] + 3) and r[0][0] in range(0x0FB300, 0x0FB360) for first, _, _, _, _, r in e.loose)] += 1
        self.assertGreater(n["block", True], .98 * (n["block", True] + n["block", False]), n)
        self.assertGreater(n["ring", True], .98 * (n["ring", True] + n["ring", False]), n)

    def test_every_colour_is_known(self):
        """the sparks were grey while the lines 6 to 11 were not known, in the predecessor line 8 because of a number used twice"""
        from cps2.viewer import xmvsf
        self.assertGreater(xmvsf.UNKNOWN, xmvsf.SHARED + 11)
        art = next(c["id"] for c in PAGE_.game["characters"] if c["name"] == "Hit sparks and dust")
        text = (PAGE_.data / (art + ".js")).read_text()
        import json
        lists = json.loads(text[text.index("(") + 1:text.rindex(")")])["lists"]
        self.assertEqual(sum(p[6] == xmvsf.UNKNOWN for l in lists for p in l["p"]), 0)

    def test_a_block_ends_13_ticks_after_its_freeze(self):
        n = collections.Counter()
        for e in ES:
            w = e.sides[1]["w"]
            if blocked(e) and not e.again and e.act in ("crouch", "stand") and all(how == "block" for _, _, how in e.met) and any("g" in v and "f" in v for v in w):       # one thing does not freeze
                end = max(k for k in range(len(w)) if "g" in w[k])
                n[end - max(k for k in range(end + 1) if "f" in w[k])] += 1
        self.assertGreater(n[13], .99 * sum(n.values()), n)
        self.assertGreater(n[13], 2000)

    def test_whoever_blocked_can_hit_back_at_once(self):
        n = collections.Counter()
        for e in ES:
            if e.act == "strike" and blocked(e) and [m[1] for m in e.met].count("d") == 1:
                k, w = after_guard(e)
                n[R.attacks(w[k])] += 1
        self.assertEqual(n[False], 0)
        self.assertGreater(n[True], 1000)

    def test_the_attackers_free_tick(self):
        """the second tick after the attack, and the second one on the ground after a jump"""
        n = collections.Counter()
        for e in ES:
            if e.again:
                w = e.sides[0]["w"]
                new = next(k for k in range(e.at, len(w)) if R.attacks(w[k]) and (not R.attacks(w[k - 1]) or k in R.begins(e)[1:]))
                n[e.stance, new - max(k for k in range(new) if R.attacks(w[k]) or R.aloft(w[k]))] += 1
        self.assertGreater(n["jump", 2], 150)
        self.assertEqual({k for k in n if k[0] == "jump"}, {("jump", 2)})
        self.assertGreater(n["stand", 2] + n["crouch", 2], .98 * sum(v for k, v in n.items() if k[0] != "jump"))

    def test_push_block(self):
        """begins on the second tick after the freeze, 28 ticks long but for five fighters, and 212 pixels for the attacker, whoever it is"""
        n = collections.Counter()
        for e in ES:
            if e.act == "push" and normal(e) and len(e.met) == 1:
                w = e.sides[1]["w"]
                self.assertFalse("f" in w[e.press[1] - 1] or "f" in w[e.press[1] - 2])
                self.assertTrue("f" in w[e.press[1] - 3], (e.attacker, e.button))
                n[e.defender, sum("g" in v for v in w[e.press[1] - 1:])] += 1
        self.assertGreater(sum(n.values()), 500)
        long = {who: {k[1] for k in n if k[0] == who} for who in FIGHTERS}
        self.assertTrue(all(max(v) - min(v) <= (who == 12) for who, v in long.items()), long)          # Dhalsim's: a tick longer when they crouch afterwards
        self.assertEqual(collections.Counter(min(v) for v in long.values()).most_common(1)[0][0], 28, long)

    def test_the_partner_comes_in(self):
        for e in ES:
            if e.act == "cancel":
                self.assertEqual(int(e.by), 0 if e.defender == 1 else 10 if e.defender == 9 and e.attacker != 9 else int(e.by))
                self.assertIn(int(e.by), (0, 1, 10))
                self.assertIn("g", e.sides[1]["w"][e.cancel - 2])

    def test_a_guard_in_the_air_stops_attacks_from_the_ground(self):
        n = collections.Counter(e.met[0][2] for e in ES if e.act == "air")
        self.assertGreater(n["block"], 150)
        self.assertLessEqual(sum(n.values()) - n["block"], 2, n)

    def test_the_same_head_start_as_in_compare(self):
        follows = xmvsf.Contacts(xmvsf.CONTACTS.read_text())
        n = collections.Counter()
        for e in ES:
            if e.act == "crouch" and e.stance in ("stand", "crouch") and not e.again and not e.corner and blocked(e) and len(e.met) == 1 and e.defender == 9:
                sides = [R.side(e, i, follows) for i in (0, 1)]
                free = [next(k for k in range(e.at, len(p)) if p[k] == "free") for p in sides]
                plain = R.side(e, 0)
                n[free[0] - next(k for k in range(e.at, len(plain)) if plain[k] == "free")] += 1
        self.assertGreater(n[0], .97 * sum(n.values()), n)

    def test_what_the_page_says(self):
        rows = told()
        self.assertGreater(len(rows), 5000)
        self.assertEqual(wrong(rows), [])

    def test_these_checks_can_fail(self):
        text = (PAGE / "guard.js").read_text()
        for old, new in (("gap = 0; for (let k = at; k < swing - 1;", "gap = 1; for (let k = at; k < swing - 1;"), ("clock = rules.window ?", "clock = 1 ?"), ('" to " + gone + " pixels apart."', '" to " + (gone + 1) + " pixels apart."')):
            with self.subTest(old), tempfile.TemporaryDirectory() as t:
                self.assertEqual(text.count(old), 1, old)
                Path(t, "guard.js").write_text(text.replace(old, new))
                self.assertTrue(wrong(told(Path(t))))


if __name__ == "__main__":
    unittest.main()

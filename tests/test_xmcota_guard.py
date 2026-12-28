"""The Guarding page of X-Men: Children of the Atom: the game's rules hold in every recorded exchange, and what the page says agrees with the recording.
python3 -m unittest tests.test_xmcota_guard          Needs docs/viewer/data (python3 tools/viewer_build.py --game xmcota)."""
import collections
import json
import tempfile
import unittest
from pathlib import Path

from cps2.viewer import xmcota, xmcota_guard
from tests.marvel_page import PAGE, Page, blocked, normal

PAGE_ = Page("xmcota", xmcota_guard.RECORDING, late=1)
ES, GAME, told, wrong, after_guard = PAGE_.es, PAGE_.game, PAGE_.told, PAGE_.wrong, PAGE_.after_guard
code = xmcota_guard._code


class TestGuard(unittest.TestCase):
    def test_the_recording_is_whole(self):
        pairs = {(e.attacker, e.defender) for e in ES}
        self.assertEqual(pairs, {(n, 1) for n in range(13)} | {(1, n) for n in range(13)})
        n = collections.Counter((e.stance, e.act) for e in ES if normal(e) and not e.again and not e.corner)
        for stance in ("stand", "crouch"):
            some = {(e.attacker, e.defender, e.button) for e in ES if e.stance == stance and e.act in ("crouch", "stand") and not e.corner}
            self.assertGreaterEqual(len(some), 25 * 6 - 5, stance)       # what is missing passes over or falls short
        self.assertGreater(n["jump", "stand"], 130)
        self.assertEqual({(e.attacker, e.defender) for e in ES if e.met[0][2] == "armour"}, {(1, 10)})      # only Juggernaut has it
        self.assertEqual({(e.attacker, e.defender) for e in ES if e.act == "cancel"}, pairs)
        self.assertEqual({e.attacker for e in ES if e.move and e.move[0] == "Throw"}, set(range(13)))

    def test_every_picture_is_known(self):
        self.assertEqual(PAGE_.lost(), {})

    def test_the_glow_of_a_full_meter_is_not_a_spark(self):
        """it was on the page as a green swirl around both, all the time"""
        texts = [f.read_text() for f in (PAGE / "data/xmcota/guard").glob("*.js")]
        shown = [abs(q) for t in texts for r in json.loads(t[t.index("(") + 1:t.rindex(")")])["rows"] for *_, rs in r["fx"] for q, _ in rs]
        self.assertGreater(len(shown), 10_000)
        self.assertEqual([q for q in shown if q in xmcota_guard.AURA], [])
        self.assertGreater(sum(q in xmcota_guard.AURA for e in ES for *_, r in e.loose for q, _ in r), 100_000)      # in the recording it is

    def test_a_block_ends_12_ticks_after_its_freeze(self):
        n = collections.Counter()
        for e in ES:
            if blocked(e) and normal(e) and not e.again and e.act in ("crouch", "stand"):
                k, w = after_guard(e)
                run = 0
                while "f" not in w[k - 1 - run]:
                    run += 1
                n[run] += 1
        self.assertGreater(n[12], .97 * sum(n.values()), n)

    def test_whoever_blocked_can_hit_back_at_once(self):
        """the kick shows on the very next tick, in the recording and on the strip"""
        n = collections.Counter()
        for e in ES:
            if e.act == "strike" and blocked(e) and normal(e) and not e.again and [m[1] for m in e.met].count("d") == 1:
                k, w = after_guard(e)
                n[0x20 <= code(w[k]) < 0x800] += 1
                self.assertEqual(xmcota_guard.side(e, 1)[k], "startup" if "a" not in w[k] else "active")
        self.assertEqual(n[False], 0)
        self.assertGreater(n[True], 500)

    def test_the_attackers_free_tick(self):
        """from a jump: the second tick on the ground. Standing: no later than the second tick after the attack"""
        n = collections.Counter()
        for e in ES:
            if not e.again or not normal(e):
                continue
            starts = xmcota_guard.begins(e) if e.stance != "jump" else [k for k in range(e.at, len(e.sides[0]["w"])) if 0x20 <= code(e.sides[0]["w"][k]) < 0x800 and code(e.sides[0]["w"][k - 1]) < 0x20][:1]
            w = e.sides[0]["w"]
            new = starts[-1]
            old = max(k for k in range(new) if 0x20 <= code(w[k]) < 0x800 or xmcota_guard._aloft(w[k]))
            n[e.stance, new - old] += 1
        self.assertEqual({k for k in n if k[0] == "jump"}, {("jump", 2)})
        self.assertLessEqual({d for _, d in n}, {1, 2})

    def test_the_same_head_start_as_in_compare(self):
        """what the strip shows after a block against what Compare works with, for the normals from the ground"""
        follows = xmcota.contacts(xmcota.CONTACTS.read_text())
        off = collections.Counter()
        names = {"stand": "Standing", "crouch": "Crouching"}
        for e in ES:
            if e.stance in names and e.act == "crouch" and e.defender == 1 and not e.again and not e.corner and blocked(e) and len(e.met) == 1:
                free = [next(k for k in range(e.at, len(p)) if p[k] in ("free", "landing")) for p in (xmcota_guard.side(e, 0, follows), xmcota_guard.side(e, 1))]
                there = xmcota.gains(follows, (e.attacker, names[e.stance], "ground", e.button.upper())).get("block")
                off[0 if min(there) <= free[1] - free[0] <= max(there) else free[1] - free[0] - there[0]] += 1
        self.assertGreater(off[0], 110)
        self.assertEqual(set(off), {0}, off)

    def test_only_supers_come_out_of_a_block(self):
        """each fighter's own, while the block still held them"""
        supers = {c["name"]: {m["name"] for m in c["moves"] if m["kind"] == "super"} for c in json.loads(xmcota.MOVES.read_text())["characters"].items() for c in [{"name": c[0], "moves": c[1]}]}
        names = [c["name"] for c in GAME["characters"] if c["section"] == "Characters"]
        n = 0
        for e in ES:
            if e.act == "cancel":
                self.assertIn(e.by, supers[names[e.defender]])
                self.assertIn("g", e.sides[1]["w"][e.cancel - 2])
                n += 1
        self.assertGreater(n, 600)

    def test_what_the_page_says(self):
        rows = told()
        self.assertGreater(len(rows), 3000)
        self.assertEqual(wrong(rows), [])

    def test_these_checks_can_fail(self):
        for old, new in (("quick = rules.quick || 0", "quick = 0"), ("tight = rules.tight || 0", "tight = 0"), ("gap = 0; for (let k = at; k < swing - 1;", "gap = 0; for (let k = at; k < swing;"), ("clock = rules.window ?", "clock = 1 ?")):
            with self.subTest(old), tempfile.TemporaryDirectory() as t:
                text = (PAGE / "guard.js").read_text()
                self.assertEqual(text.count(old), 1, old)
                Path(t, "guard.js").write_text(text.replace(old, new))
                try:
                    bad = wrong(told(Path(t)))
                except (AssertionError, KeyError) as e:
                    bad = [str(e)]
                self.assertTrue(bad)


if __name__ == "__main__":
    unittest.main()

"""The Guarding page: the game's rules hold in every recorded exchange, and what the page says agrees with the recording. python3 -m unittest tests.test_guard
Needs docs/viewer/data (python3 tools/viewer_build.py --game vsav)."""
import collections
import functools
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from cps2.gamepack import load_pack
from cps2.viewer import vsav_guard

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "viewer"
SLIDES = {"l": (13, 30), "m": (18, 51), "h": (22, 80)}      # ticks stuck after the freeze, pixels [ROM 0x0285DE: curves of 11, 16 and 20 ticks]


def every(act=None, again=False):
    for pair in vsav_guard.exchanges()[0].values():
        for e in pair:
            if e.again == again and (act is None or e.act.startswith(act)):
                yield e


def freed(e, side, start):
    words = e.sides[side]["w"]
    return next((k + 1 for k in range(start - 1, len(words)) if words[k] == "free"), len(words) + 1)


@functools.cache
def told(page=PAGE):
    run = subprocess.run(["node", str(ROOT / "tests" / "guard_story.js"), str(page), str(PAGE / "data" / "vsav")], capture_output=True, text=True)
    if run.returncode:
        raise AssertionError(run.stderr[-800:])
    return json.loads(run.stdout)


def wrong(doc):
    """what the sentences claim against the contacts and words of the recording -> the claims that do not hold"""
    out = []
    raw = {(e.attacker, e.defender, e.stance, e.button, e.act, e.again): e for pair in vsav_guard.exchanges()[0].values() for e in pair}
    for r in doc["rows"]:
        slug = r["id"].replace("-", "")
        e = raw[((slug, vsav_guard.WITH) if r["attacks"] else (vsav_guard.WITH, slug)) + (r["stance"], r["button"], r["act"], bool(r["again"]))]
        key, say = "%s %s %s %s %d: " % (r["id"], r["stance"], r["button"], r["act"], r["again"]), r["say"]
        answer = [t for t, who, how in e.met if who == "a"]
        if "could do nothing" in say and not (answer and all(w != "free" for w in e.sides[0]["w"][e.at - 1:answer[0] - 1])):
            out.append(key + "the attacker was free")
        if "just stands there" in say and not (answer and "free" in e.sides[0]["w"][e.at - 1:answer[0] - 1]):
            out.append(key + "the attacker was busy")
        if ("no gap" in say) and "free" in e.sides[1]["w"][e.at - 1:[t for t, who, _ in e.met if who == "d"][-1] - 1]:
            out.append(key + "there was a gap")
        if "hits anyway" in say and e.met[0][2] != "hit":
            out.append(key + "it was blocked")
        m = re.search(r"(ATT|DEF) can act (\d+) ticks? sooner", say)
        if m and not r["again"] and e.act != "cancel":
            a, d = freed(e, 0, e.at), freed(e, 1, e.at)
            if ("ATT" if a < d else "DEF", abs(a - d)) != (m[1], int(m[2])):
                out.append(key + say)
        if not isinstance(r.get("window"), list) or not r["steps"]:      # the page draws both
            out.append(key + "no clock or no steps")
        for s in r["steps"]:
            if not 1 <= s["from"] <= s["to"] <= r["length"] or re.search(r"NaN|undefined|-\d", s["text"]):
                out.append(key + "step " + repr(s))
    return out


class TestGuard(unittest.TestCase):
    def test_the_recording_is_whole(self):
        both, short = vsav_guard.exchanges()
        self.assertEqual(len(both), 29)                    # 15 attack her, 14 more guard against her
        self.assertEqual((len(short) + sum(1 for e in every("crouch")),), (29 * 12,))
        self.assertGreater(sum(map(len, both.values())), 2600)

    def test_the_numbers_of_the_rom(self):
        self.assertEqual(vsav_guard.rules(load_pack("vsav")), {"window": 14, "odds": [0, 0, 8, 16, 24, 32], "push": [91, 115, 157]})

    def test_the_clock_of_14_ticks(self):
        n = 0
        for e in every():
            if e.met[0][2] == "block" and len(e.met) == 1 and not e.cancel:
                self.assertEqual(e.window[e.at - 1:e.at + 15], [0] + list(range(14, -1, -1)), e)
                n += 1
        self.assertGreater(n, 1000)

    def test_how_long_a_block_lasts_depends_on_the_attack_alone(self):
        for kind, (stuck, slide) in SLIDES.items():
            seen = collections.Counter()
            for e in every("crouch"):
                if e.button[0] == kind and [m[2] for m in e.met] == ["block"]:
                    f = sum(w[0] == "+" for w in e.sides[1]["w"][e.at - 1:])
                    end = freed(e, 1, e.at)
                    seen[end - e.at - f, e.sides[1]["x"][end - 2] - e.sides[1]["x"][e.at - 1]] += 1
            self.assertGreater(seen[stuck, slide] / sum(seen.values()), .95, seen)

    def test_a_push_block(self):
        n, push = collections.Counter(), dict(zip("lmh", vsav_guard.rules(load_pack("vsav"))["push"]))
        for e in every("push"):
            if not e.press:
                continue
            count, tick = e.press
            self.assertTrue(3 <= count <= 6, e)
            self.assertLessEqual(tick, e.at + 14)
            self.assertLessEqual(-min(e.sides[0]["x"][tick - 1:]) + e.sides[0]["x"][e.at - 1], push[e.act[-1]])
            n["12 ticks later" if 11 <= freed(e, 1, tick) - tick <= 14 else "other"] += 1
        self.assertGreater(n["12 ticks later"], 840)
        self.assertLess(n["other"], 20, n)

    def test_anakaris_has_no_push_block(self):              # [ROM 0x0275CE]
        self.assertEqual({e.defender for e in every("push") if not e.press and e.met[0][2] == "block"}, {"anakaris"})

    def test_a_guard_cancel_ends_the_freeze_for_both(self):
        n = 0
        for e in every("cancel"):
            if e.cancel and e.sides[0]["w"][e.at - 1][0] == "+" and [t for t, _, _ in e.met][1:2] != [e.at + 4]:
                self.assertNotEqual(e.sides[0]["w"][e.cancel - 1][0] + e.sides[1]["w"][e.cancel - 1][0], "++", e)
                n += 1
        self.assertGreater(n, 240)

    def test_low_attacks_go_under_a_standing_guard(self):
        lows = collections.Counter((e.stance, e.button[1]) for e in every("stand") if e.met[0][2] == "hit")
        self.assertEqual(lows["stand", "k"] + lows["stand", "p"], 0)
        self.assertGreater(lows["crouch", "k"], 80)
        high = {(e.attacker, e.stance, e.button) for e in every("crouch") if e.met[0][2] == "hit"}
        self.assertEqual(high, {("jedah", "stand", "hk")})
        self.assertEqual({e.met[0][2] for e in every("stand") if (e.attacker, e.stance, e.button) in high}, {"block"})

    def test_what_the_page_says(self):
        doc = told()
        self.assertGreater(len(doc["rows"]), 2600)
        self.assertEqual(wrong(doc), [])
        self.assertTrue(all(r["lessons"] >= doc["lessons"] - 2 for r in doc["rows"]))      # one character has neither of the last two when guarding

    def test_the_sentences_can_be_wrong(self):
        text = (PAGE / "guard.js").read_text()
        for old, new in ((", window: [] }", " }"), ("sure = hit && open >= onA[0]", "sure = hit"), ("sure = free[0] >= onA[0]", "sure = true"), ("a < b ? A : D", "a < b ? D : A"), ("if (p[1][k] === FREE) gap++", ";"), ("once = at + still(1, at)", "once = at + 1")):
            self.assertEqual(text.count(old), 1, old)
            with self.subTest(old), tempfile.TemporaryDirectory() as t:
                Path(t, "guard.js").write_text(text.replace(old, new))
                self.assertTrue(wrong(told(Path(t))), old)


if __name__ == "__main__":
    unittest.main()

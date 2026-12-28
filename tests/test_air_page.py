"""The page Air and isms: every situation shows what it is there for, its sentences agree with the rules of tools/sfa3_air.py, and each check is shown to fail.

    python3 tools/viewer_build.py --game sfa3 && python3 -m unittest tests.test_air_page      # PASS: OK; the test of the built data is skipped without it
"""
import json
import re
import unittest
from pathlib import Path

from cps2.gamepack import load_pack
from cps2.viewer import air
from tools import sfa3_air

BUILT = Path(__file__).resolve().parents[1] / "docs/viewer/data/air/sfa3.js"
C = air.cases()


def wrong(cases):
    """what a situation should show and does not"""
    bad = []

    def want(case, is_, should, what):
        if is_ != should:
            bad.append("%s: %s is %s, should be %s" % (case, what, is_, should))
    for name, c in cases.items():
        group, *q = name.split(".")
        reel = c.sides[1][c.touch[0]][air.CLASS] if c.touch else None
        if group == "hit":
            want(name, reel, "12" if q[0] == "plain" else "13", "the kind of reaction")
            if q[0] == "counter":
                want(name, c.long(1, "cannot be hit"), {"neutral": 12, "forward": 10, "back": 14}.get(q[1], 0), "ticks nobody can hit them")
                want(name, c.long(1, "rolling") > 0, q[1] == "roll", "rolling")
        if group == "juggle":
            walls = "3" in [f[air.WALL] for f in c.sides[1]]
            want(name, walls, q != ["open", "mode"], "ended by the wall")
            want(name, len(c.touch) > 1, True, "hit again")
        if group == "guard":
            want(name, reel == "255", sfa3_air.air_block(int(air.ISM[q[1]]), "ground" if q[0] == "ground" else "air"), "blocked")
        if group == "mode":
            lasts, safe = sfa3_air.custom_combo(int(q[0]))
            want(name, c.long(0, "cannot be hit"), safe, "ticks nobody can hit the owner")
            want(name, bool(c.back), q[1] == "late", "the owner is hit")
            if q[1] == "nothing":
                want(name, sum(f[air.MODE] != "0" for f in c.sides[0]), lasts, "ticks of the mode")
    return bad


class AirPage(unittest.TestCase):
    def test_every_situation_shows_what_it_should(self):
        self.assertEqual(len(C), 28)
        self.assertEqual(wrong(C), [])

    def test_that_can_fail(self):
        for a, b in (("hit.plain.nothing", "hit.counter.nothing"), ("guard.air.a", "guard.air.x"), ("mode.72.early", "mode.72.late"), ("juggle.open.mode", "juggle.wall.mode"), ("hit.counter.back", "hit.counter.forward")):
            self.assertTrue(wrong({**C, a: C[b], b: C[a]}), a)

    def test_a_tick_is_a_tick(self):
        """the first recording looked once a frame and had ticks twice and others not at all: a count that runs down has to pass every number"""
        for name, c in C.items():
            left = [int(f[air.UNTOUCHED]) for f in c.sides[0 if name.startswith("mode") else 1]]
            for a, b in zip(left, left[1:]):
                self.assertTrue(a == b == 0 or b == a - 1 or a == 0 or b == a and max(left) == a, (name, a, b))

    def test_the_text(self):
        d = air.doc(load_pack("sfa3"))
        for g in d["groups"]:
            for name in d["cases"]:
                if name.split(".")[0] == g["id"]:
                    for v, (_, options) in zip(name.split(".")[1:], g["choices"]):
                        self.assertIn(v, [o[0] for o in options], name)
        for name, c in d["cases"].items():
            n = sum(q for _, q in c["sides"][0]["x"])
            self.assertTrue(all(sum(q for _, q in s[k]) == n for s in c["sides"] for k in "xyrp"), name)
            for a, b, title, text in c["steps"]:
                self.assertTrue(1 <= a <= b <= n, (name, title, a, b, n))
            self.assertTrue(c["say"].endswith(".") and not re.search(r"\bNone\b|-\d", c["say"] + c["more"]), name)

    @unittest.skipUnless(BUILT.is_file() and (BUILT.parents[1] / "sfa3/ryu.js").is_file(), "no data: python3 tools/viewer_build.py --game sfa3")
    def test_the_built_page(self):
        text = BUILT.read_text()
        doc = json.loads(text[text.index("(") + 1:text.rindex(")")])
        self.assertEqual(doc, json.loads(json.dumps(air.doc(load_pack("sfa3")))))
        known = []
        for who in doc["who"]:
            t = (BUILT.parents[1] / "sfa3" / (who + ".js")).read_text()
            known.append({f[3] for a in json.loads(t[t.index("(") + 1:t.rindex(")")])["anims"] for f in a["frames"]})
        for name, c in doc["cases"].items():
            for i, s in enumerate(c["sides"]):
                self.assertEqual({abs(r) for r, _ in s["r"]} - known[i], set(), (name, i))
            self.assertEqual({abs(r) for shot in c["shots"] for r, _ in shot[3]} - known[0], set(), name)


if __name__ == "__main__":
    unittest.main()

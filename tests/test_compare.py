"""The move comparison (docs/viewer/compare.js) against 1,239 matchups played in the emulator.

    python3 -m unittest tests.test_compare      # PASS = OK. Needs node and a built docs/viewer/data (tools/viewer_build.py); SKIPS by name without

games/vsav/sources/matchup-census.txt is what `PROBE_CLASH=1` of probes/nbneo/special-travel.lua printed: the start
positions and ticks, and the first tick each player was hit. A pass: where the page gives a plain answer, it names the right
winner (or no contact) on the right tick, give or take one, in at least 95 of 100 matchups. Where it says it cannot tell
(grabs, projectiles that met, bodies pressing on each other) nothing is claimed, and nothing is scored. Contact before
the later move began is not scored either, right or wrong: that player was crouching through the input, not standing.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.viewer import vsav_travel  # noqa: E402

PAGE = ROOT / "docs/viewer"
PAGE_ID = {"qbee": "q-bee", "leilei": "lei-lei"}
STRENGTH = {"l": "light", "m": "medium", "h": "heavy"}


def questions():
    doc = json.loads((ROOT / "games/vsav/special-anims.json").read_text())["characters"]
    place = {(c.lower().replace("-", ""), m["id"]): k for c, v in doc.items() for k, m in enumerate([m for m in v["moves"] if m["name"]])}
    of = {(r.slug, r.input, r.button): place.get((r.slug, r.move)) for r in vsav_travel.load()[0] if r.where == "ground" and not r.close}
    num = lambda t: None if t == "-" else int(t)
    out = []
    for line in (ROOT / "games/vsav/sources/matchup-census.txt").read_text().splitlines():
        if not line.startswith("clash "):
            continue
        _, slug, ia, ba, ib, bb, d, start, hit = line.split()
        s, h = [num(t) for t in start[2:].split(",")], [num(t) for t in hit[4:].split(",")]
        a, b = of.get((slug, ia.replace("_", " "), ba)), None if ib == "-" else of.get(("morrigan", ib.replace("_", " "), bb))
        if a is None or d == "d=-" or s[0] is None or (ib != "-" and (b is None or s[1] is None)):
            continue                                        # a version nobody recorded, or a move that was hit before it began
        strength = lambda t: "ES" if "+" in t else STRENGTH.get(t[0], "ES")
        out.append({"a": [PAGE_ID.get(slug, slug), a, strength(ba)], "b": ["morrigan", b, strength(bb)], "apart": int(d[2:]),
                    "start": s[1], "hit": h, "line": line})
    return out


def score(page=PAGE):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(page)], input=json.dumps(questions()), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("node"), "no node here")
@unittest.skipUnless((PAGE / "data/vsav/morrigan.js").exists(), "docs/viewer/data is not built")
class TestCompare(unittest.TestCase):
    def share(self, s, kind):
        n = {k: s.get("%s | %s" % (kind, k), 0) for k in ("right", "late", "wrong")}
        return n["right"] / sum(n.values()), sum(n.values())

    def test_the_game_agrees(self):
        s = score()
        for kind in ("still", "both move"):
            share, n = self.share(s, kind)
            self.assertGreater(n, 150, s)
            self.assertGreaterEqual(share, .95, "\n".join(s["wrong"]))

    def test_the_score_can_fail(self):
        for old, new in (("a[2] + b[2]", "a[2] + b[2] + 12"), ("if (now[j][0].safe) return;", "")):
            with tempfile.TemporaryDirectory() as t:
                text = (PAGE / "compare.js").read_text()
                self.assertEqual(text.count(old), 1)
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                s, good = score(t), score()
                self.assertGreater(len(s["wrong"]), len(good["wrong"]), old)


if __name__ == "__main__":
    unittest.main()

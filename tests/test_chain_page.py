"""The Chains page says what the recordings and the ROM's rules say.

    python3 tools/viewer_build.py && python3 -m unittest tests.test_chain_page      # PASS = OK, a few seconds. Needs docs/viewer/data and the ROMs (GOUKI_ROMS)
"""
import json
import subprocess
import unittest
from pathlib import Path

from cps2 import roms
from cps2.gamepack import load_pack
from cps2.viewer import chains, slug
from tools import marvel_chains, vsav_chains

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs/viewer"


def routes(game):
    r = subprocess.run(["node", str(ROOT / "tests/chain_routes.js"), str(PAGE), game], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def step(text):
    return text[0] == "c", text[-2:].upper()


def wrong(page, where_of, says):
    """pairs on which the page and says(who, way, a, b) differ"""
    bad = []
    for key, r in page.items():
        who, where = key.split(" ")
        for a, after in r["next"].items():
            for b in r["next"]:
                (low, x), (down, y) = step(a), step(b)
                way = where if where != "ground" else where_of[low, down]
                if (b in after) != bool(says(who, way, x, y)):
                    bad.append((who, way, x, y))
    return bad


WAY = {(False, False): "stand", (True, True): "crouch", (False, True): "stand>crouch", (True, False): "crouch>stand"}


class TestChainPage(unittest.TestCase):
    def setUp(self):
        for game in chains.WAYS:
            try:
                roms.rom_zip(load_pack(game))
            except FileNotFoundError as e:
                self.skipTest("no ROMs: %s" % e)
            if not (PAGE / "data" / "chains" / (game + ".js")).is_file():
                self.skipTest("no data: python3 tools/viewer_build.py --game " + game)

    def marvel(self, game):
        ranks, ids = marvel_chains.ranks(game), {slug(n): i for i, n in enumerate(load_pack(game).get("viewer.characters"))}

        def says(who, way, a, b):
            return marvel_chains.allowed(game, ranks[ids[who]], way, a, b, "touch")
        return says

    def test_data_is_fresh(self):
        for game in chains.WAYS:
            text = (PAGE / "data" / "chains" / (game + ".js")).read_text()
            self.assertEqual(json.loads(text[text.index("(") + 1:text.rindex(")")]), json.loads(json.dumps(chains.doc(load_pack(game)))), game)

    def test_marvel_rules(self):
        self.assertEqual(wrong(routes("xmvsf"), WAY, self.marvel("xmvsf")), [])
        off = wrong(routes("xmcota"), WAY, self.marvel("xmcota"))      # only where punch and kick together are a special move
        self.assertEqual({(w, a, b) for w, _, a, b in off}, {("storm", "LP", "LK"), ("iceman", "LP", "LK")})
        self.assertEqual(len(off), 7)

    def test_vsav_rule(self):
        rule = vsav_chains.masks()

        again = {(who, how, a) for who, how, a, b, touch, came, _ in vsav_chains.seen() if a == b and came == "renda" and touch == "touch"}
        self.assertTrue(60 < len(again) < 120, len(again))             # some light attacks, not all

        def says(who, way, a, b):
            return b in rule[a] or a == b and (who.replace("-", ""), way, a) in again
        page = routes("vsav")
        off = wrong(page, WAY, says)
        self.assertEqual({(a, b) for _, _, a, b in off}, {("HP", "HK")}, off)
        self.assertEqual(len(off), 7)                                  # the seven the ROM allows and the game did not do, still open

    def test_the_comparison_can_fail(self):
        page = routes("xmvsf")
        page["ryu ground"]["next"]["lp"].remove("hp")
        self.assertEqual(wrong(page, WAY, self.marvel("xmvsf")), [("ryu", "stand", "LP", "HP")])

    def test_routes(self):
        cota, xvsf = routes("xmcota"), routes("xmvsf")
        self.assertEqual([k for p in (cota, xvsf, routes("vsav")) for k, r in p.items() if r["loop"]], ["akuma ground"])
        self.assertEqual(xvsf["ryu ground"]["best"], "lp.lk.mp.mk.hp.hk")
        self.assertEqual(xvsf["zangief ground"]["best"], "lp")
        for key, r in cota.items():
            if key.endswith(" jump"):
                self.assertEqual(sorted(s[1] for s in r["best"].split(".")), ["k", "p"], key)

    def test_times_run_forward(self):
        for game in chains.WAYS:
            for key, r in routes(game).items():
                for t in r["times"][:-1]:
                    self.assertLess(t["from"], t["to"], (game, key))
                    self.assertTrue(t["touch"] is None or t["from"] <= t["touch"] <= t["to"], (game, key, t))


if __name__ == "__main__":
    unittest.main()

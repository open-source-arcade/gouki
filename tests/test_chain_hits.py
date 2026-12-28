"""The Chains page plays whole routes. Its ingredients are the recordings, and its routes are held against routes played in the emulator.

    python3 tools/viewer_build.py --jobs 8 && python3 -m unittest tests.test_chain_hits      # PASS: OK. Needs node and the built data for the routes; skipped without
    To record again: probes/nbneo/chain-hits.lua (its header has the command), python3 -m cps2.viewer.chain_hits --gather, tools/chain_routes.py --write and --gather
"""
import shutil
import unittest
from pathlib import Path

from cps2.viewer import chain_hits
from tools import chain_routes

DATA = Path(__file__).resolve().parents[1] / "docs/viewer/data"
FIGHTERS = {"vsav": 15, "xmcota": 13, "xmvsf": 17}


class ChainHits(unittest.TestCase):
    def test_everybody_was_recorded(self):
        for game, n in FIGHTERS.items():
            hits = chain_hits.hits(game)
            self.assertEqual(len(hits), n, game)
            for who, ways in hits.items():
                self.assertEqual({w: len(b) for w, b in ways.items()}, {"stand": 6, "crouch": 6, "air": 6}, (game, who))

    def test_cards(self):
        """taking the first freeze out loses nothing: what is left and what was taken add up to the recording"""
        for game in FIGHTERS:
            for who, ways in chain_hits.hits(game).items():
                for way, bs in ways.items():
                    for b, versions in bs.items():
                        self.assertEqual(([v[4][0] for v in versions][0], [v[4][1] for v in versions][-1]), (0, 999), (game, who, way, b))
                        for h in versions:
                            c = chain_hits.card(h)
                            if "none" not in c:
                                self.assertEqual(sum(n for _, n in c["me"][0]), sum(n for _, n in h[2][0]) - max(c["stops"], 1) + 1, (game, who, way, b))
                                self.assertTrue(c["it"][3][0][0] == 1, (game, who, way, b))

    def test_where_a_chained_attack_begins(self):
        """the pictures seen after a chain are laid over the recorded attack: put later or earlier, that has to come out"""
        h = next(v for v in chain_hits.hits("vsav")["demitri"]["stand"]["HP"] if v[0])
        own = [v for v, n in h[2][2] for _ in range(n)][:h[0] - 1] + [v for (v, n), _ in zip(h[2][2][-4:], range(4)) for _ in range(n)]
        for by in (0, 1, 2):
            self.assertEqual(chain_hits.began([[1, 1]] * by + [[v, 1] for v in own[:9]], [h]), by)

    def test_windows_run_forward(self):
        for game in FIGHTERS:
            for who, ways in chain_hits.windows(game).items():
                for way, bs in ways.items():
                    for b, (_, runs) in bs.items():
                        flat = [(p, t + s * (p - a)) for a, z, t, s in runs for p in range(a, z + 1)]
                        self.assertTrue(all(p <= t for p, t in flat), (game, who, way, b, runs))
                        self.assertTrue(all(q[0] > p[0] and q[1] >= p[1] - 1 for p, q in zip(flat, flat[1:])), (game, who, way, b, runs))


@unittest.skipUnless(shutil.which("node") and all((DATA / "chains" / (g + ".js")).is_file() and (DATA / g).is_dir() for g in FIGHTERS), "needs node and the built data")
class Routes(unittest.TestCase):
    LEAST = {"vsav": .8, "xmcota": .83, "xmvsf": .88}       # share of the routes that touch as often as in the game and each time within a tick [MEASURED 2026-12-28: .83, .85, .90]

    def test_routes_against_the_game(self):
        for game, least in self.LEAST.items():
            c, _ = chain_routes.score(game)
            self.assertGreater(c["routes"], 100, game)
            self.assertGreaterEqual(c["touched"] / c["routes"], least, (game, c))
            self.assertGreater(c["near"] / c["routes"], .65, (game, c))      # and the two are as far apart, within 6 pixels

    def test_that_can_fail(self):
        """the same routes from 40 pixels further away are not what was played"""
        def further(q):
            q["gap"] += 40
            return q
        for game, least in self.LEAST.items():
            c, _ = chain_routes.score(game, further)
            self.assertLess(c["touched"] / c["routes"], least, (game, c))
            self.assertLess(c["near"] / c["routes"], .4, (game, c))


if __name__ == "__main__":
    unittest.main()

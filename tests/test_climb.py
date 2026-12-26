"""How the screen of the two Marvel games climbs after a super jump, and how fast each layer of a stage follows.

    python3 -m unittest tests.test_climb      # PASS = OK. Needs no ROM; the second one needs node and a built docs/viewer/data (--game xmvsf) and SKIPS without
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.viewer import Layer, Stage, stages  # noqa: E402
from tools import marvel_climb  # noqa: E402


class TestClimb(unittest.TestCase):
    def test_speeds(self):
        self.assertEqual(marvel_climb.main(), 0)
        got = marvel_climb.speeds("xmvsf")
        self.assertEqual([got[1][n][0] for n in marvel_climb.LAYERS], [80, 240, 160])                # a third, all and two thirds

    def test_nothing_is_drawn_outside_a_map(self):
        """as measured in tops.txt: the reader of the stages draws it that way, and starting the map again would show"""
        self.assertGreater(marvel_climb.edges("xmcota")[3], 7000)
        self.assertEqual([marvel_climb.edges(g)[4] for g in ("xmcota", "xmvsf")], [0, 0])
        layer = lambda ends: Layer("scroll1", 8, 48, 32, {(0, 0): (1, 0, 0)}, {1: bytes([1]) * 64}, x=0, y=0x10000 - 100, ends=ends)
        rows = lambda ends: [r for r, row in enumerate(stages.screen(Stage("s", 0, [layer(ends)], [("", {"scroll1": ["fff" * 16]})], [], 0))) if row[0]]
        self.assertEqual(rows(True), list(range(100, 108)))
        self.assertEqual(rows(False), list(range(100, 108)))
        layer = lambda ends: Layer("scroll1", 8, 48, 32, {(0, 0): (1, 0, 0)}, {1: bytes([1]) * 64}, x=0, y=200, ends=ends)
        self.assertEqual((rows(True), rows(False)), ([], list(range(56, 64))))

    @unittest.skipUnless((ROOT / "docs/viewer/data/xmvsf/ryu.js").exists(), "docs/viewer/data is not built")
    def test_the_rule_reaches_the_height_that_was_seen(self):
        """the page's own function on a recorded super jump of 320 pixels: 247 in climb.txt. Going a third of the way a tick would give another height"""
        page = (ROOT / "docs/viewer/viewer.js").read_text()
        rule = page[page.index("  function climbed("):page.index("  /* the picture behind a move, drawn again")]
        js = """const S = {}; let screen; const SpriteViewer = { character(c) { S.c = c; }, game(g) { S.game = g; } }, fs = require("fs");
          for (const f of ["game", "ryu"]) eval(fs.readFileSync("docs/viewer/data/xmvsf/" + f + ".js", "utf8")); S.back = { layers: [{ rise: 1 }] }; %s
          const p = S.c.moves.find(m => m.id === "super-jump").performed[0].path.flatMap(p => Array(p[4]).fill(-p[1])), top = () => Math.max(...p.map((_, n) => climbed(t => p[t], n)));
          const right = top(); S.game.climb.above += 8; console.log(JSON.stringify([Math.max(...p), right, top()]));""" % rule
        high, right, moved = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        self.assertEqual((high, right), (320, max(c for c, _ in marvel_climb.read("xmvsf")[1])))
        self.assertNotEqual(moved, right)


if __name__ == "__main__":
    unittest.main()

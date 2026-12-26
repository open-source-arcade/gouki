"""Borrowed colours: docs/viewer/borrow.js, and data/palettes.js as tools/viewer_build.py writes it.

    python3 -m unittest tests.test_borrow        # PASS = OK, about two seconds. Needs node; the second class needs a built docs/viewer/data
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE, FILE = ROOT / "docs/viewer", ROOT / "docs/viewer/data/palettes.js"


def node(script):
    r = subprocess.run(["node", "-e", "const B = require(%s);\n%s" % (json.dumps(str(PAGE / "borrow.js")), script)], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-800:])
    return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("node"), "no node here")
class TestFit(unittest.TestCase):
    # entries 1 to 5 red from light to dark, 6 to 10 blue from dark to light, 11 to 15 grey from dark to light
    OWN = "000" + "F88F66D44B22900" + "00822B44D66F99F" + "222555888BBBEEE"
    LENT = "000" + "030161292" "4C46F6" + "F0FC0C909606303" + "FF0CC0990660330"

    def test_ramps(self):
        got = node("console.log(JSON.stringify(B.ramps(B.parse('%s'))))" % self.OWN)
        self.assertEqual(got, [[5, 4, 3, 2, 1], [6, 7, 8, 9, 10], [11, 12, 13, 14, 15]])

    def test_dark_stays_dark(self):
        out = node("const o = B.parse('%s'), f = B.parse(B.fit({0: '%s'}, ['%s'])[0]); console.log(JSON.stringify(B.ramps(o).map(r => r.map(i => B.light(f[i])))))" % (self.OWN, self.OWN, self.LENT))
        for ramp in out:
            self.assertEqual(ramp, sorted(ramp))
        plain = node("const o = B.parse('%s'), f = B.parse(B.copy({0: '%s'}, ['%s'])[0]); console.log(JSON.stringify(B.ramps(o).map(r => r.map(i => B.light(f[i])))))" % (self.OWN, self.OWN, self.LENT))
        self.assertTrue(any(r != sorted(r) for r in plain))                 # a plain copy does turn some round: the check above can fail

    def test_every_line_gets_one(self):
        got = node("console.log(JSON.stringify([B.fit({0: '%s', 1: '%s', 2: '%s'}, ['%s']), B.copy({3: '%s'}, ['%s'])]))" % (self.OWN, self.OWN, self.OWN, self.LENT, self.OWN, self.LENT))
        self.assertEqual(sorted(got[0]), ["0", "1", "2"])
        self.assertTrue(all(len(v) == 48 for v in got[0].values()))
        self.assertEqual(got[1], {"3": self.LENT})


@unittest.skipUnless(shutil.which("node") and FILE.exists(), "no node or no built viewer data here")
class TestPool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.file = json.loads(FILE.read_text().split("(", 1)[1].rsplit(");", 1)[0])

    def ask(self, script):
        return node("const all = B.list(%s);\n%s" % (json.dumps(self.file), script))

    def test_everybody_is_in_it(self):
        for game, title, who in self.file:
            listed = json.loads((ROOT / "docs/viewer/data" / game / "game.js").read_text().split("(", 1)[1].rsplit(");", 1)[0])
            self.assertLessEqual({w[0] for w in who}, {c["id"] for c in listed["characters"]})
            self.assertGreaterEqual(len(who), 13, title)
            self.assertTrue(all(len(line) == 48 for w in who for s in w[2] for line in s[2]))

    def test_search(self):
        got = self.ask("console.log(JSON.stringify(['morrigan', 'MORRIGAN alpha', 'morrigan zzz', '', 'gray', 'red storm'].map(q => B.search(all, q).map(p => [p.key, p.words]))))")
        self.assertTrue(got[0] and all("/morrigan/" in k for k, _ in got[0]))
        self.assertEqual((got[1], got[2]), ([], []))
        self.assertEqual(len(got[3]), len({k for k, _ in got[3]}))
        self.assertGreater(len(got[3]), 300)
        self.assertTrue(got[4] and len(got[4]) < len(got[3]))
        self.assertTrue(all("/storm/" in k and "red" in w for k, w in got[5]))

    def test_shades_keep_their_order_on_every_real_pair(self):
        """each character's first set wearing 40 others from all over the pool: no ramp turned round (light is kept to 4 bits a channel, hence the slack)"""
        got = self.ask("""let n = 0, bad = 0, plain = 0;
            const turned = (own, made) => { const o = B.parse(own), f = B.parse(made); return B.ramps(o).some(r => r.some((i, k) => k && B.light(f[i]) < B.light(f[r[k - 1]]) - 12)); };
            const first = [...new Map(all.map(p => [p.key.split('/').slice(0, 2).join('/'), p])).values()];
            for (const w of first) for (let k = 0; k < 40; k++) { const l = all[(k * 97) % all.length], own = Object.fromEntries(w.lines.map((x, i) => [i, x])), a = B.fit(own, l.lines), b = B.copy(own, l.lines);
              for (const i in own) { n++; bad += turned(own[i], a[i]); plain += turned(own[i], b[i]); } }
            console.log(JSON.stringify([n, bad, plain]));""")
        self.assertGreater(got[0], 5000)
        self.assertEqual(got[1], 0)
        self.assertGreater(got[2], got[0] / 2)                               # and a plain copy turns most of them


if __name__ == "__main__":
    unittest.main()

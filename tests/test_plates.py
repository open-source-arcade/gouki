"""Names as the games draw them: games/<id>/sources/name-plates.txt, docs/viewer/plates.js, data/names.js.

    python3 -m unittest tests.test_plates      # PASS = OK; the ROM tests SKIP by name when no ROM is reachable
"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import roms  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools import name_plates  # noqa: E402

PAGE = ROOT / "docs/viewer"
SPLIT = """const P = require(process.argv[1]); P.add({ a: { Ann: ["x", 9, 9, 1], "Ann Lee": ["y", 9, 9, 1], Bo: ["z", 9, 9, 1] }, b: { Cy: ["c", 1, 1, 1] } });
P.keep("a", ["Hail Ann", "Bo"]); console.log(JSON.stringify(JSON.parse(process.argv[2]).map(([t, g]) => (P.split(t, g) || [t]).map(p => p.name ? [p.name] : p))));"""


def split(js, *asks):
    r = subprocess.run(["node", "-e", SPLIT, str(js), json.dumps(asks)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-400:]
    return json.loads(r.stdout)


class TestText(unittest.TestCase):
    asks = [["Bo hits Ann's Hail Ann", "a"], ["Ann Lee: Bob", "a"], ["The guarding Bo", "a"], ["Bo", "b"], ["Dark Cy", "b"]]
    want = [[["Bo"], " hits ", ["Ann"], "'s Hail Ann"], [["Ann Lee"], ": Bob"], ["The guarding ", ["Bo"]], ["Bo"], ["Dark ", ["Cy"]]]

    def test_only_names_become_pictures(self):
        self.assertEqual(split(PAGE / "plates.js", *self.asks), self.want)

    def test_it_can_fail(self):
        import tempfile
        text = (PAGE / "plates.js").read_text()
        for old, new in (("b.length - a.length", "a.length - b.length"), ("if (names.some(x => t !== x && t.includes(x))) k.add(t);", ""), ("(?![\\\\w-])", "")):
            self.assertIn(old, text)
            with tempfile.TemporaryDirectory() as t:
                bad = Path(t, "plates.js")
                bad.write_text(text.replace(old, new))
                self.assertNotEqual(split(bad, *self.asks), self.want, old)


class TestPictures(unittest.TestCase):
    def setUp(self):
        try:
            for g in (*name_plates.GAMES, "vsav2"):
                roms.rom_zip(load_pack(g))
        except Exception as e:                            # noqa: BLE001
            self.skipTest("no ROM: %s" % e)

    def test_every_name_draws_its_own_picture(self):
        for game, n in (("sfa3", 27), ("vsav", 18), ("xmcota", 12), ("xmvsf", 18)):
            looks = name_plates.pictures(game)
            self.assertEqual((len(looks), len({str(p[2]) for p in looks.values()})), (n, n), game)

    def test_the_page_has_them_all_but_the_ones_nobody_drew(self):
        file = PAGE / "data/names.js"
        if not file.is_file():
            self.skipTest("the viewer is not built")
        names = json.loads(file.read_text()[len("Plates.add("):-3])
        without = {}
        for g in names:
            doc = json.loads((PAGE / "data" / g / "game.js").read_text().split("(", 1)[1].rsplit(");", 1)[0])
            who = [c["name"] for c in doc["characters"] if c["section"] == "Characters"]
            without[g] = [n for n in who if not any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(k), n) for k in names[g])]
        self.assertEqual({g: [n for n in w if not n.startswith("Unidentified")] for g, w in without.items()}, {"sfa3": [], "vsav": [], "xmcota": ["Akuma"], "xmvsf": []})


if __name__ == "__main__":
    unittest.main()

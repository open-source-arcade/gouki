"""Game speeds: which ticks are never drawn (cps2/viewer/speeds.py, docs/viewer/speed.js). python3 -m unittest tests.test_speeds
The patterns against the ROM's instructions and against cps2/db/typed/speed.py; the page's sums against counting by hand."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from cps2 import image
from cps2.gamepack import load_pack
from cps2.viewer import speeds

PAGE = Path(__file__).resolve().parents[1] / "docs" / "viewer" / "speed.js"


def js(body, text=None):
    with tempfile.TemporaryDirectory() as t:
        path = Path(t, "speed.js")
        path.write_text(text or PAGE.read_text())
        out = subprocess.run(["node", "-e", "const S = require(%s); console.log(JSON.stringify((() => { %s })()))" % (json.dumps(str(path)), body)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class TestSpeeds(unittest.TestCase):
    def test_the_patterns(self):
        for game, table, words in (("vsav", 0xA7F0, 0x8E6C), ("sfa3", 0xAC12, 0x8BE2)):
            pack = load_pack(game)
            code, data = image.load(pack, "code"), image.load(pack, "data")
            got = speeds.of(pack)
            for row, s in enumerate(got["list"]):
                word = int.from_bytes(code[words + 4 * data[table + row]:words + 4 * data[table + row] + 4], "big")
                self.assertEqual(sum(1 << n for n in s["skip"]), word)
                self.assertFalse(any((n + 1) % 32 in s["skip"] for n in s["skip"]))      # never two in a row: a frame holds two ticks at the most
                self.assertIn("every tick" if not s["skip"] else "%d of 32" % len(s["skip"]), s["name"])
            self.assertEqual([len(s["skip"]) for s in got["list"]], [0, 6, 7, 8] if game == "vsav" else [0, 6, 8])

    def test_the_extra_tick(self):
        got = speeds.of(load_pack("xmvsf"))["list"]
        self.assertEqual([(s["of"], len(s["skip"])) for s in got], [(1, 0), (11, 1), (7, 1)])
        self.assertEqual([len(s["list"]) for s in [speeds.of(load_pack("xmcota"))]], [1])

    def test_names_have_to_fit_the_rom(self):
        pack = load_pack("xmvsf")
        class Other:
            id = pack.id
            def opt(self, key, default=None):
                return [0xF26E] if key == "speed.extra_every_at" else pack.opt(key, default)
            get = opt
            def __getattr__(self, name):
                return getattr(pack, name)
        with self.assertRaises(ValueError):
            speeds.of(Other())

    def sums(self, text=None):
        wrong = []
        for game in ("vsav", "sfa3", "xmvsf"):
            for s in speeds.of(load_pack(game))["list"]:
                for n in (1, 2, 5, 14, 33, 50):
                    counted = []
                    for start in range(s["of"]):
                        if (start - 1) % s["of"] in s["skip"]:
                            continue                     # the second tick of a frame: buttons are not read there
                        counted.append(sum((start + k) % s["of"] not in s["skip"] for k in range(n)))
                    got = js("const s = %s; return [S.starts(s).map(p => S.count(s, p, 0, %d)), S.range(s, 0, %d)]" % (json.dumps(s), n, n), text)
                    if got != [counted, [min(counted), max(counted)]]:
                        wrong.append((game, s["name"], n))
        return wrong

    def test_the_sums_of_the_page(self):
        self.assertEqual(self.sums(), [])

    def test_the_sums_can_be_wrong(self):
        text = PAGE.read_text()
        old = "!s.skip.includes(mod(p - 1, s.of))"
        self.assertEqual(text.count(old), 1)
        self.assertGreater(len(self.sums(text.replace(old, "!s.skip.includes(p)"))), 5)

    def test_playing_passes_over_what_is_never_drawn(self):
        s = speeds.of(load_pack("vsav"))["list"][1]
        got = js("const s = %s, out = []; let k = 0; while (k < 40) { k = S.next(s, 0, k, 40); out.push([k, S.frame(s, 0, k)]); k++; } return out" % json.dumps(s))
        self.assertEqual([k for k, _ in got], [k for k in range(41) if k == 40 or k % 32 not in s["skip"]][:len(got)])
        self.assertEqual([n for _, n in got], list(range(1, len(got) + 1)))      # one frame each

    def test_the_words(self):
        s = speeds.of(load_pack("vsav"))["list"][1]
        about = {"touch": 5, "what": "hit", "free": [20, 26], "names": ["A", "B"], "active": [[0, 7, 8]], "total": 40}
        said = " ".join(js("return S.say(%s, 0, %s)" % (json.dumps(s), json.dumps(about))))
        self.assertIn("The hit comes after 5 ticks: 4 frames.", said)      # the same from anywhere: no press falls right after a tick that is not drawn, and the next is at most 6 on
        self.assertIn("A's 6 ticks of head start are 5 frames here, 4 to 5 depending on luck.", said)
        self.assertIn("none of it is drawn here", said)
        self.assertEqual(js("return S.say({of: 1, skip: []}, 0, %s)" % json.dumps(about)), ["Every tick is drawn at this speed, so ticks and frames are the same."])


if __name__ == "__main__":
    unittest.main()

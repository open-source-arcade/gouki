"""X-Men vs. Street Fighter: the readers in cps2/viewer/xmvsf.py and xmvsf_stages.py.

    python3 -m unittest tests.test_xmvsf

PASS: OK, a second or two. Without the ROM the tests that need it are skipped, the others still run. What was held against the
emulator is in tools/xmvsf_sprite_check.py, tools/xmvsf_stage_check.py and tools/xmvsf_normals.py; the numbers here came from the ROM alone.
"""
import json
import unittest
from pathlib import Path

from cps2.gamepack import load_pack
from cps2.viewer import xmvsf, xmvsf_stages

ROOT = Path(__file__).resolve().parent.parent
WORDS = lambda *w: b"".join((v & 0xFFFF).to_bytes(2, "big") for v in w)


class Fake(xmvsf.Rom):
    def __init__(self, data):
        self.data = data


class TestFormat(unittest.TestCase):
    """by hand, from the draw routine at 0x01DDE2: no ROM needed"""
    def test_positions_are_steps(self):
        lists = WORDS(2, 3, 1, 0, 0x20, 0x100, 0x1000, 0x200, 0x0000)           # two pieces: 1 wide 2 high, then 1 by 1
        for form in (WORDS(0, 10, 20, -5, 7), WORDS(1, 10, 20) + bytes([256 - 5, 7])):
            got = Fake(lists.ljust(0x20, b"\0") + form + bytes(64)).sprite_list(0)
            self.assertEqual(got, [(0x100, 0x1000, 10, 20), (0x200, 0, 5, 27)])

    def test_one_attribute_for_all(self):
        data = (WORDS(0, 2, 0x002C, 0, 0x20, 5, 6)).ljust(0x20, b"\0") + WORDS(0, 1, 2, 16, 0) + bytes(64)
        self.assertEqual(Fake(data).sprite_list(0), [(5, 0x2C, 1, 2), (6, 0x2C, 17, 2)])

    def test_a_wrong_total_is_refused(self):
        data = WORDS(2, 4, 1, 0, 0x20, 0x100, 0x1000, 0x200, 0).ljust(0x20, b"\0") + WORDS(0, 0, 0, 0, 0) + bytes(64)
        self.assertIsInstance(Fake(data).sprite_list(0), str)


class TestRom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.rom = xmvsf.Rom(load_pack("xmvsf"))
        except (Exception, SystemExit) as e:
            raise unittest.SkipTest("no xmvsf ROM here: %s" % e)

    def test_everything_reads(self):
        ends, lists, bad = {}, 0, 0
        for n in range(19):
            for group in self.rom.groups(n):
                for at in group:
                    records, end = self.rom.walk(at)
                    ends[end[0]] = ends.get(end[0], 0) + 1
                    for r in records:
                        lists, bad = lists + 1, bad + isinstance(self.rom.sprite_list(r[2]), str)
        self.assertEqual((ends, lists, bad), ({"loop": 2905, "hold": 1538, "broken": 1}, 27231, 0))

    def test_an_attack_box_is_out_only_while_it_hits(self):
        ryu, jab = 9, self.rom.groups(9)[8][0]
        self.assertEqual([bool(self.rom.boxes(ryu, r[3])[1]) for r in self.rom.walk(jab)[0]], [False, True, False])
        idle = self.rom.walk(self.rom.groups(9)[0][0])[0]
        self.assertFalse(any(self.rom.boxes(ryu, r[3])[1] for r in idle))      # the throw's reach is there and must not count

    def test_the_names_are_what_the_probe_gave(self):
        from tools import xmvsf_normals as N
        got, seen, wrong = N.reduce(N.SOURCE.read_text(), self.rom)
        self.assertEqual((len(got), seen, wrong), (18, 1057, []))
        self.assertEqual(json.loads(N.OUT.read_text())["characters"], got)
        shifted = N.SOURCE.read_text().replace("press|9|", "press|10|")         # Ryu's frames are not Ken's
        self.assertGreater(len(N.reduce(shifted, self.rom)[2]), 40)

    def specials(self, recording=None, names=None):
        from tools import xmvsf_specials as M
        rows, seen, wrong = M.recorded(recording or M.SOURCE.read_text(), self.rom)
        normals = json.loads(M.NORMALS.read_text())["characters"]
        got, more = M.join(list(M.listed(names or M.LIST.read_text())), rows, normals, self.rom.pack.get("viewer.characters"))
        return M, got, seen, wrong + more

    def test_the_special_moves_are_what_the_probe_gave(self):
        M, got, seen, wrong = self.specials()
        self.assertEqual((len(got), sum(map(len, got.values())), seen, wrong), (18, 118, 28181, []))
        self.assertEqual(json.loads(M.OUT.read_text())["characters"], got)
        fire = next(m for m in got["Ryu"] if m["name"] == "Hadouken")
        self.assertIn(["22-0", "light, from the ground"], fire["anims"])
        self.assertIn(["22-14", "light, from the ground"], fire["objects"])

    def test_moves_on_a_stage(self):
        """the recording lasts as long as the ROM says; at the game's own speed, with every 11th tick not seen, it does not"""
        from tools import xmvsf_travel as T
        text = xmvsf.TRAVEL.read_text()
        n, strange, whole, right = T.check(text, self.rom)
        self.assertEqual((n, strange, whole, right), (676, 0, 8721, 8589))
        real = xmvsf.travels
        try:
            xmvsf.travels = lambda s: {k: [(*r[:5], [p for i, p in enumerate(r[5]) if i % 11], r[6]) for r in rs] for k, rs in real(s).items()}
            _, _, whole, right = T.check(text, self.rom)
        finally:
            xmvsf.travels = real
        self.assertLess(right, 0.9 * whole)

    def test_objects(self):
        """sprite lists and boxes of what the characters made, frames of 8 bytes among them, are what the ROM says"""
        from tools import xmvsf_travel as T
        text = xmvsf.OBJECTS.read_text()
        self.assertEqual(T.objects(text, self.rom), (1280, 1279, 1280))
        self.assertLess(T.objects(text.replace("|0AB1F", "|0AB1E"), self.rom)[1], 1279)
        made = xmvsf.objects(text)
        self.assertEqual([r for r, (_, page, _) in sorted(made[14].items()) if page], list(range(0x0E6CA0, 0x0E6D20, 16)))
        walked, end = self.rom.walk(0x0AB1F0, xmvsf.SHORT)
        self.assertEqual(([r[:2] for r in walked], end), ([(0x0AB1F0, 3), (0x0AB1F8, 3), (0x0AB200, 3), (0x0AB208, 1)], ("loop", 0)))

    def test_attack_records_say_what_was_measured(self):
        ryu = [self.rom.attack(9, n) for n in range(12)]
        self.assertEqual([r["block"] for r in ryu], [None] * 9 + ["crouching"] * 3)
        lost = [4, 7, 13, 4, 6, 14, 4, 7, 14, 3, 6, 11]             # health the opponent lost to these in the emulator, each once
        self.assertEqual([i for i, (r, m) in enumerate(zip(ryu, lost)) if not 0 <= m - r["damage"] <= 2], [])
        self.assertEqual({self.rom.attack(9, n)["block"] for n in range(12, 18)}, {"standing"})

    def test_push_boxes(self):
        b = self.rom.push_box(9, 0)
        self.assertEqual((b.cx, b.cy, b.rx, b.ry), (0, -38, 27, 40))
        self.assertLess(self.rom.push_box(9, 2).ry, b.ry)
        self.assertEqual(xmvsf.stances("stance|9|0|0D0272+3\nstance|9|2|0D0272+1 0D0282+4"), {9: {0x0D0282: 2}})

    def test_a_wrong_name_list_is_refused(self):
        from tools import xmvsf_specials as M
        names = M.LIST.read_text()
        for good, bad, why in (("7|EM Disruptor|special|both|41236|P|", "7|EM Disruptor|special|both|236|P|", "did not come out"),
                               ("9|Hadouken|special|", "9|Hadouken|super|", "used [0] levels"),
                               ("17|Spin Knuckle|special|ground|236|P|", "17|Spin Knuckle|special|ground|63214|P|", "play the same animations")):
            self.assertIn(good, names)
            wrong = self.specials(names=names.replace(good, bad))[3]
            self.assertTrue(any(why in w for w in wrong), (bad, wrong))
        shifted = self.specials(M.SOURCE.read_text().replace("special|9|", "special|10|"))[3]
        self.assertGreater(len(shifted), 100)

    def test_stage_maps(self):
        for name, size in (("scroll1", 32), ("scroll2", 16), ("scroll3", 8)):
            for stage in range(11):
                cols, rows, cells, _ = xmvsf_stages.cells(self.rom, name, stage)
                self.assertEqual((cols % size, rows % size, len(cells)), (0, 0, cols * rows))


class TestCaptures(unittest.TestCase):
    def test_captures_say_what_the_docs_say(self):
        rows = json.loads((ROOT / "games/xmvsf/stage-captures.json").read_text())["stages"]
        kept = [r["tiles"][n] for r in rows for n in r["tiles"] if (r["stage"], n) not in ((0, "scroll2"), (4, "scroll1"))]
        self.assertEqual((len(rows), sum(k[0] for k in kept), sum(k[1] for k in kept)), (11, 17543, 17724))


if __name__ == "__main__":
    unittest.main()

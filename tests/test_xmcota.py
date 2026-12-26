"""X-Men: Children of the Atom: the reader in cps2/viewer/xmcota.py.

    python3 -m unittest tests.test_xmcota

PASS: OK, two or three seconds. Without the ROM the tests that need it are skipped. The stages are held against the running game by
tools/xmvsf_stage_check.py --game xmcota.
"""
import collections
import json
import re
import unittest
from pathlib import Path

from cps2.gamepack import load_pack
from cps2.viewer import xmcota, xmvsf, xmvsf_stages

ROOT = Path(__file__).resolve().parent.parent


class TestRom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.rom = xmcota.Rom(load_pack("xmcota"))
        except (Exception, SystemExit) as e:
            raise unittest.SkipTest("no xmcota ROM here: %s" % e)

    def read(self, rom):
        ends, bad, frames = collections.Counter(), 0, 0
        for n in range(13):
            for group in rom.groups(n):
                for at in group:
                    records, end = rom.walk(at)
                    ends[end[0]] += 1
                    frames += len(records)
                    bad += sum(isinstance(rom.sprite_list(r[2]), str) for r in records)
        return dict(ends), frames, bad

    def test_everything_reads(self):
        ends, frames, bad = self.read(self.rom)
        self.assertEqual((sum(ends.values()), ends["broken"], frames, bad), (5071, 1, 37596, 0))

    def test_the_successors_list_format_does_not_fit(self):
        """the check above can fail: with the type first and the total second, as in the next game, next to nothing adds up"""
        class Wrong(xmcota.Rom):
            KIND, TOTAL = xmvsf.Rom.KIND, xmvsf.Rom.TOTAL
        wrong = Wrong(self.rom.pack)
        lists = [r[2] for n in range(13) for g in self.rom.groups(n)[:12] for at in g for r in self.rom.walk(at)[0]]
        self.assertGreater(sum(isinstance(wrong.sprite_list(s), str) for s in lists) / len(lists), .95)

    def test_every_fighter_has_the_same_groups(self):
        """seven kinds of standing and walking, twelve of jumping, and so on: rows that ran on or stopped short would not agree"""
        sizes = [[len(g) for g in self.rom.groups(n)] for n in range(13)]
        for k, size in ((0, 7), (1, 12), (3, 2), (4, 1), (6, 8), (15, 3), (18, 6)):
            self.assertEqual({s[k] for s in sizes}, {size}, k)

    def test_standing_is_what_the_running_game_showed(self):
        """[MEASURED] number 0 standing in a match: +0x40 went through these picture records"""
        first = self.rom.walk(self.rom.groups(0)[0][0])[0]
        self.assertTrue({0x1C41C0, 0x1C4220, 0x1C42A0} <= {r[3] for r in first})

    def test_the_names_are_what_the_probe_gave(self):
        from tools import xmvsf_normals as N
        text = (ROOT / "games/xmcota/sources/normals.txt").read_text()
        got, seen, wrong = N.reduce(text, self.rom)
        self.assertEqual((len(got), wrong, text.count("press|")), (13, [], 702))
        self.assertEqual(json.loads(xmcota.NAMES.read_text())["characters"], got)
        shifted = text.replace("press|2|", "press|3|")                          # Colossus' frames are not Cyclops'
        self.assertGreater(len(N.reduce(shifted, self.rom)[2]), 40)

    def test_what_is_named_an_attack_can_hit(self):
        """from the boxes, which the names know nothing of. Those without a box: beams, wind, ice and the like [OPEN: their objects are not read]"""
        named, who = json.loads(xmcota.NAMES.read_text())["characters"], self.rom.pack.get("viewer.characters")
        hits = {True: [], False: []}
        for w, anims in named.items():
            groups = self.rom.groups(who.index(w))
            for key in anims:
                g, i = map(int, key.split("-"))
                hits[g >= 7].append((w, any(self.rom.boxes(who.index(w), r[3])[1] for r in self.rom.walk(groups[g][i])[0])))
        self.assertEqual((len(hits[True]), sum(h for _, h in hits[True])), (282, 250))
        self.assertEqual({w for w, h in hits[True] if not h}, {"Cyclops", "Storm", "Iceman", "Omega Red", "Sentinel", "Magneto"})
        self.assertFalse(any(h for _, h in hits[False]))                        # standing, walking, crouching and jumping

    def test_moves_on_a_stage(self):
        """[MEASURED] tick by tick: as the ROM's frames say, and not when a tick is lost now and then, as it was when the reading was done after the emulator's frame"""
        from tools import xmcota_travel as T
        text = xmcota.TRAVEL.read_text()
        n, strange, whole, right, rest = T.check(text, self.rom)
        self.assertEqual((n, strange, set(rest)), (450, 0, {"first frame", "a tick short", "waits"}))
        self.assertGreater(right, 0.95 * whole)
        real = T.xmvsf.travels
        try:
            T.xmvsf.travels = lambda s: {k: [(*r[:5], [p for i, p in enumerate(r[5]) if i % 11], r[6]) for r in rs] for k, rs in real(s).items()}
            *_, whole, right, rest = T.check(text, self.rom)
        finally:
            T.xmvsf.travels = real
        self.assertLess(right, 0.95 * whole)
        seen, other = T.objects(xmcota.OBJECTS.read_text(), self.rom)
        self.assertEqual((seen, len(other)), (1111, 33))
        self.assertEqual(T.listing(self.rom, self.rom.pack.get("viewer.characters")).count("\n"), 450)
        # what a thing does before it is in place is not shown; what moves slowly is
        self.assertEqual(xmcota._placed(5, [(0, 0, 1, 1, False), (90, -80, 1, 0, False)]), (6, [(90, -80, 1, 0, False)]))
        self.assertEqual(xmcota._placed(5, [(0, 0, 1, 1, False), (9, -8, 1, 0, False)])[0], 5)
        self.assertEqual(xmcota._placed(5, [(0, 6, 1, 1, False), (0, 7, 1, 1, False), (-90, -80, 1, 1, False)])[0], 7)
        # 44 pictures are in another bank than their owner: Storm's wind and lightning, Magneto's shockwave, the Samurai's sword
        page = lambda who: self.rom.u16(self.rom.table["pages"] + 2 * who)
        other = {who: sum(q in {r[3] for g in self.rom.groups(who) for a in g for r in self.rom.walk(a)[0]} for q, (p, _) in ps.items() if p != page(who))
                 for who, ps in xmcota.objects(xmcota.OBJECTS.read_text()).items()}
        self.assertEqual({w: n for w, n in other.items() if n}, {4: 34, 7: 5, 11: 5})
        # everything that can hit is shown: it is a picture of the character's own
        for (who, move), runs in T.xmvsf.travels(text).items():
            if who in (4, 8):
                own = {r[3] for g in self.rom.groups(who) for a in g for r in self.rom.walk(a)[0]}
                self.assertEqual([q for r in runs for _, p in r[6] for q in p if not q[3] and q[2] not in own], [], (who, move))

    def test_the_special_moves(self):
        """73 moves join up with the recording: each played something of its own, and what is listed as using the meter did"""
        from tools import xmvsf_specials as M
        got, seen, wrong = M.cota(self.rom)
        self.assertEqual((wrong, len(got), sum(map(len, got.values()))), ([], 13, 73))
        self.assertGreater(seen, 25000)
        self.assertEqual(json.loads(xmcota.MOVES.read_text())["characters"], got)

    def test_a_wrong_move_list_is_refused(self):
        from tools import xmvsf_specials as M
        rows, _, _ = M.recorded((M.COTA / "sources/specials.txt").read_text(), self.rom, None, True)
        normals = json.loads(xmcota.NAMES.read_text())["characters"]
        for row, why in ((0, "Nonsense", "special", "ground", ["214"], "LP", ""), "did not come out"), ((0, "Tornado Claw", "super", "ground", ["623"], "P", ""), "used"):
            _, wrong = M.join([row], rows, normals, self.rom.pack.get("viewer.characters"), 7, {})
            self.assertTrue(any(why in w for w in wrong), wrong)

    def test_who_is_free_first(self):
        """buttons pressed around the tick each side is free on, and the same with every press a tick later: next to none may be right then"""
        from tools import xmcota_contacts as C
        data = xmcota.contacts(xmcota.CONTACTS.read_text())
        for right, late in zip(C.check(data).values(), C.check(data, 1).values()):
            self.assertGreater(right[0], .95 * sum(right.values()))
            self.assertLess(late[0], .05 * sum(late.values()))
        self.assertEqual(xmcota.gains(data, (4, "Standing", "ground", "MP")), {"hit": [5] * len(data.contacts[4, "Standing", "ground", "MP", "hit"]), "block": [0] * len(data.contacts[4, "Standing", "ground", "MP", "block"])})
        self.assertEqual(xmcota.common("C00f^*5 1Cg*12 22fa"), "36f^*5 24g*12 2Afa")

    def test_what_hits_without_a_box_of_its_own(self):
        """[MEASURED] every named attack whose animation has no attack box sent out an object that has one, but for one that goes on in a second animation, which has it"""
        named, who = json.loads(xmcota.NAMES.read_text())["characters"], self.rom.pack.get("viewer.characters")
        sends, boxed = {}, lambda w, k: any(self.rom.boxes(who.index(w), r[3])[1] for r in self.rom.walk(self.rom.groups(who.index(w))[int(k.split("-")[0])][int(k.split("-")[1])])[0])
        for line in (ROOT / "games/xmcota/sources/normals.txt").read_text().splitlines():
            f = line.split("| ", 1)[1].split("|")
            if f[0] == "press":
                key = next((k for k in re.findall(r"(\d+-\d+):", f[5]) if int(k.split("-")[0]) >= 7), None)
                sends.setdefault((who[int(f[1])], key), []).append(len(f) > 7)
        without = [(w, k) for w, anims in named.items() for k in anims if int(k.split("-")[0]) >= 7
                   and not boxed(w, k)]
        self.assertEqual(len(without), 32)
        self.assertEqual([x for x in without if not any(sends[x])], [("Cyclops", "17-0")])
        self.assertTrue(boxed("Cyclops", "22-10"))                              # where all three of his jumping LP went on

    def test_the_stages(self):
        for name in ("scroll1", "scroll2", "scroll3"):
            for stage in range(self.rom.pack.get("stage.count")):
                cols, rows, cells, _ = xmvsf_stages.cells(self.rom, name, stage)
                self.assertEqual(len(cells), cols * rows)
        kept = json.loads((ROOT / "games/xmcota/stage-captures.json").read_text())["stages"]
        self.assertEqual([r["stage"] for r in kept], list(range(11)))
        share = [a / b for r in kept for n, (a, b) in r["tiles"].items() if (r["stage"], n) != (3, "scroll2")]
        self.assertGreater(min(share), .95)


if __name__ == "__main__":
    unittest.main()

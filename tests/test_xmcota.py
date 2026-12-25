"""X-Men: Children of the Atom: the reader in cps2/viewer/xmcota.py.

    python3 -m unittest tests.test_xmcota

PASS: OK, two or three seconds. Without the ROM the tests that need it are skipped. The stages are held against the running game by
tools/xmvsf_stage_check.py --game xmcota.
"""
import collections
import json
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

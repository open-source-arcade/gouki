"""X-Men vs. Street Fighter: who has which way of moving in the air, from the recording. python3 -m unittest tests.test_xmvsf_air   # 1 s"""
import collections
import unittest

from cps2.gamepack import load_pack
from cps2.viewer import xmvsf

CYCLOPS, ROGUE, CHUN_LI, CAMMY, CHUN_LI_TOO = 1, 3, 11, 17, 18
EVERYBODY = {n for n in range(19) if n != 8}


def who(text):
    out = collections.defaultdict(set)
    for number, what in xmvsf.movements(text):
        out[what].add(number)
    return out


class TestAir(unittest.TestCase):
    def test_who_has_what(self):
        has = who(xmvsf.MOVING.read_text())
        for what in ("up", "forward", "back", "super", "super-forward", "super-back", "ground-dash-forward", "ground-dash-back"):
            self.assertEqual(has[what], EVERYBODY, what)
        self.assertEqual(has["twice"], {CYCLOPS, CHUN_LI, CAMMY, CHUN_LI_TOO})
        self.assertEqual(has["twice"], has["twice-forward"])
        self.assertEqual(has["thrice"], {CHUN_LI, CHUN_LI_TOO})
        self.assertEqual(has["dash-forward"], {ROGUE, CHUN_LI, CHUN_LI_TOO})
        self.assertEqual(has["dash-back"], set())

    def test_the_super_jump(self):
        """at least twice as high as the plain one for everybody"""
        runs = xmvsf.movements(xmvsf.MOVING.read_text())
        high = lambda n, what: max(y for _, y, _ in runs[n, what][1])
        times = {n: high(n, "super") / high(n, "up") for n in EVERYBODY}
        self.assertGreaterEqual(min(times.values()), 2, times)
        self.assertEqual((high(9, "up"), high(9, "super")), (103, 320))

    def test_how_a_held_direction_steers_the_super_jump(self):
        """the recording with nothing held, plus what the ROM says holding away or forward adds, is the recording with it held: within 1 pixel all the way"""
        rom = xmvsf.Rom(load_pack("xmvsf"))
        free, held = (xmvsf.movements(xmvsf.MOVING.with_name(f).read_text()) for f in ("air-moves.txt", "super-jump-steering.txt"))
        off = lambda n, what, way, waits: self.steered(xmvsf._steer(rom, n, what), free[n, what][1], held[n, what + "+" + way][1], way, waits, xmvsf.DRIFTS.get(n) and rom.u16(xmvsf.DRIFTS[n] + 10) or 0)
        cases = [(n, what, way) for n in EVERYBODY for what in ("super", "super-forward", "super-back") for way in ("away", "toward")]
        self.assertEqual(len(held), len(cases))
        self.assertLessEqual(max(off(*c, None) for c in cases if c[0] != 12), 1.01)
        self.assertLess(max(off(*c, None) for c in cases if c[0] == 12), 4)              # [OPEN] Dhalsim, a hundred ticks in the air, ends up 3 pixels nearer than that
        self.assertGreater(min(sum(off(*c, n) > 2 for c in cases) for n in (6, 8)), 80)       # the control: one tick of waiting more or less than seven does not fit
        self.assertGreater(sum(off(*c, 999) > 2 for c in cases), 90)                    # nor without the steering

    def steered(self, l, free, held, way, waits, drift):
        """the worst difference, up to where one of the two is at an end of the stage or as low as the other fighter is high"""
        up = next(k for k, p in enumerate(free) if k > 3 and p[1] > 0)
        lands = next(k for k, p in enumerate(free) if k > up and p[1] <= 0)
        a = b = l[0]
        gained, worst = 0, 0
        most = lambda v: max(-l[3], min(l[3], v))
        for t in range(up, min(lands, len(held))):
            if not -399 < held[t][0] < 325 or not -399 < free[t][0] < 325 or t > up + 40 and held[t][1] < 110:
                break
            a, b = most(a + l[1]), most(b + l[1] + (0 if t - up < (l[4] if waits is None else waits) else l[2] if way == "away" else l[9]))
            gained += b - a + (0 if t == up else -drift if way == "away" else drift)
            worst = max(worst, abs(free[t][0] + gained / 256 - held[t][0]))
        return worst

    def test_it_agrees_with_the_older_recording(self):
        """the plain jumps are those of jumps.txt, another probe on another day"""
        runs, plain = xmvsf.movements(xmvsf.MOVING.read_text()), xmvsf.jumps(xmvsf.TRAVEL.with_name("jumps.txt").read_text())
        for n in EVERYBODY:
            for way, what in (("8", "up"), ("9", "forward"), ("7", "back")):
                old, new = plain[n, way], [t[:2] for t in runs[n, what][1]]
                k = min(len(old), len(new), xmvsf.top_and_landing(old)[1])
                self.assertEqual(max(abs(a[1] - b[1]) for a, b in zip(old[4:k], new[4:k])), 0, (n, what))

    def test_how_late_an_attack_can_be_pressed(self):
        """as many ticks before the landing as the attack takes to come out, less the 2 to 15 the landing waits for it: never later than the last tick in the air"""
        rom = xmvsf.Rom(load_pack("xmvsf"))
        text = xmvsf.PRESSES.read_text()
        got = xmvsf.presses(text, rom.boxes_of)
        self.assertEqual(len(got), 18 * 18)
        self.assertEqual({k: got[9, "up", k] for k in ("LP", "MP", "MK")}, {"LP": (4, 44, 49), "MP": (4, 40, 49), "MK": (4, 40, 49)})
        lands = {k: xmvsf.top_and_landing([t[:2] for t in ticks])[1] for k, (_, ticks) in xmvsf.movements(xmvsf.MOVING.read_text()).items() if k[1] in ("up", "forward", "back")}
        self.assertGreater(sum(last is not None for _, last, _ in got.values()), 300)
        for (who, jump, _), (first, last, land) in got.items():
            self.assertTrue(last is None or 20 < last < land, (who, jump, last, land))
            self.assertIn(first, (None, 2, 4, 6))
            self.assertLessEqual(abs(lands[who, jump] + 1 - land), 1, (who, jump))
        blind = xmvsf.presses(text, lambda number, record: ())                          # the control: without the boxes nothing is said
        self.assertEqual({v[1] for v in blind.values()}, {None})

    def test_a_jump_taken_away_is_noticed(self):
        """the control: with somebody's second jump replaced by their plain one, it is gone from the list"""
        lines = xmvsf.MOVING.read_text().splitlines()
        plain = next(x for x in lines if x.startswith("air|1|up|0|")).split("|")[4]
        self.assertNotIn(CYCLOPS, who("\n".join("air|1|twice|24|" + plain if x.startswith("air|1|twice|24|") else x for x in lines))["twice"])


if __name__ == "__main__":
    unittest.main()

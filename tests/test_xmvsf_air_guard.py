"""X-Men vs. Street Fighter: guarding in the air, the ROM's rule against the recording. python3 -m unittest tests.test_xmvsf_air_guard   # 1 s"""
import collections
import unittest

from cps2.viewer import xmvsf

CYCLOPS = 1
POSE, DASH, ATTACK, SABRETOOTHS = 0x26, 0x3C, 0x28, 0x3A      # the last was seen once, when forward was tapped twice in the air: not looked into
EVERYBODY = {n for n in range(19) if n != 8}
GRABS = {"Aerial Russian Slam", "Spinning Piledriver", "Power Drain", "Lift Up Throw", "Yoga Strike"}
Tick = collections.namedtuple("Tick", "doing posture super_jump hit barred actions guards sub height held step apart")


def tick(text):
    *codes, height, held, step, apart = text.split()
    return Tick(*(int(c, 16) for c in codes), int(height), int(held), int(step, 16), int(apart))


def may(t):
    """[ROM 0x0121D4] whether somebody may guard, or attack, in the air"""
    if t.posture != 4 or t.hit:
        return False
    return t.super_jump != 0 or not t.barred and bool(t.actions & 15) and bool(t.actions >> 4) and not t.guards


def rows(part):
    for line in xmvsf.AIR_GUARD.read_text().splitlines():
        w = line.split("|")
        if w[0] == "airguard" and w[2] == part:
            yield int(w[1]), w[3:]


class TestAirGuard(unittest.TestCase):
    def setUp(self):
        self.touches = [(who, way, tick(now), how, entry != "-" and tick(entry)) for who, (way, now, how, entry) in rows("rule")]

    def test_the_pose_blocks_and_only_who_may_gets_into_it(self):
        posed = [t for t in self.touches if t[2].doing == POSE]
        self.assertGreater(len(posed), 1500)
        self.assertEqual({w for w, *_ in posed}, EVERYBODY)
        self.assertEqual([(who, now.apart) for who, _, now, how, _ in posed if how != "block"], [(CYCLOPS, 1)])      # jumped over on that very tick
        self.assertTrue(all(may(entry) for *_, entry in posed))
        self.assertGreater(sum(e.super_jump != 0 for *_, e in posed), 100)

    def test_who_may_not_is_hit(self):
        """holding away for long, in the air, and not allowed to: every one is hit, but for those who are on the ground a tick later"""
        barred = [t for t in self.touches if t[2].doing != POSE and t[2].held > 2 and not may(t[2])]
        self.assertGreater(len(barred), 200)
        self.assertEqual({how for _, _, now, how, _ in barred if now.height > 10}, {"hit"})
        self.assertEqual({way for _, way, *_ in barred}, {"attack"} | {way for _, way, now, *_ in barred if now.guards})
        self.assertGreaterEqual(sum(now.guards > 0 and now.height > 10 for _, _, now, *_ in barred), 3)      # the guard of this jump was used up

    def test_who_may_and_holds_away_is_only_hit_in_a_dash_or_an_attack(self):
        free = [t for t in self.touches if t[2].doing != POSE and t[2].held > 2 and may(t[2]) and t[3] == "hit"]
        self.assertGreater(len(free), 30)
        self.assertEqual({now.doing for _, _, now, *_ in free} - {ATTACK}, {DASH, SABRETOOTHS})

    def test_one_guard_in_a_plain_jump_any_number_in_a_super_jump(self):
        seen = collections.defaultdict(set)
        for who, (way, what, held, guards) in rows("again"):
            seen[way, what].add(who)
            self.assertEqual(int(guards), way == "up")
            self.assertLessEqual(int(held), 2 if what == "guards" else 99)
        self.assertEqual(set(seen), {("up", "falls"), ("super", "guards")})
        self.assertGreaterEqual(min(map(len, seen.values())), 13)

    def test_an_attack_after_a_block(self):
        """never before landing in a plain jump; right after the block in a super jump. The block is over 23 ticks after a normal's touch"""
        seen = collections.defaultdict(set)
        for who, (way, height, over, punch) in rows("press"):
            self.assertEqual(int(over), 23)
            seen[way].add(punch)
        self.assertEqual(dict(seen), {"up": {"-"}, "super": {"23", "24"}})

    def test_what_can_be_blocked(self):
        moves = list(xmvsf.air_guards(xmvsf.AIR_GUARD.read_text()).items())
        never = {name for (_, name, *_), (held, through, outside, _) in moves if outside and not held + through}
        self.assertLessEqual(GRABS, never)
        plain = [k for k, (held, through, *_) in moves if held and not through]
        self.assertGreater(len(plain), 480)
        self.assertEqual({(who, name) for (who, name, *_), (_, through, _, crossed) in moves if through and not crossed}, THROUGH)
        self.assertEqual({(who, name) for (who, name, *_), (_, through, _, crossed) in moves if through and crossed}, CROSSED)


# seen to hit somebody in the pose: on the one tick between the throwing and the shot (why Spin Knuckle does is not known), or by crossing over
THROUGH = {(9, "Hadouken"), (10, "Hadouken"), (15, "Gou Hadouken"), (17, "Spin Knuckle")}
CROSSED = {(10, "Tatsumaki Senpukyaku"), (2, "Lightning Attack"), (3, "Multiple Punches"), (5, "Berserker Claw"), (6, "Body Splash"), (6, "Juggernaut Punch")}

if __name__ == "__main__":
    unittest.main()

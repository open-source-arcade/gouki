"""cps2/observe: the stream reader's refusals and the fact definitions, on a small SYNTHETIC stream.

The synthetic move (every tick number below is a MainGameLoop-top snapshot index):
    whiff  press read at k 2 (the normal's state +0x06 = 0x0A from k 2), attack id 0x05 at k 5-6 and 0x06 at k 7,
           the attacker free (+0x05 = +0x06 = 0) at k 12   -> startup 4, active 3 ("2,1"), recovery 5
    hit    contact at k 6 (defender +0x05 = 2, +0x54 = 0), both hitstops 11, defender free k 20, attacker free k 22
           -> on_hit_adv -2, hitstun 20 - 6 - 11 = 3, hitstun_total 14
    blocks the same with +0x54 = 0xFF (guarded), the pushback cursor reaching 13  -> on_block_adv -2, blockstun 3
    blockc no contact (the crouching guard whiffs)   -> guard ABSENT: a whiff says nothing about height
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.observe import facts, stream  # noqa: E402

MOVE, FREE, HURT = 0x02000A00, 0x02000000, 0x02020000


def _p(**kw):
    p = {"press": 0, "state": FREE, "aid": 0, "anim": 0x12D40A, "attacking": 0, "air": 0, "hitstop": 0,
         "hit_type": 0, "r140": 0, "pushback": 0, "s59": 2}
    p.update(kw)
    return p


def _leg(name, n, contact=None, guarded=False, f1=12, f2=None, spec=None):
    recs = [{"t": "leg", "leg": name, "spec": spec or {"press": 1, "dist": 32}}]
    for k in range(1, n + 1):
        p1 = _p(press=0x0100 if k == 2 else 0, state=MOVE if 2 <= k < f1 else FREE,
                aid=0x05 if k in (5, 6) else (0x06 if k == 7 else 0))
        p2 = _p()
        if contact is not None and contact <= k < f2:
            p2.update(state=HURT, hit_type=0xFF if guarded else 0, pushback=min(16, k - contact))
        if contact is not None and k >= contact:
            left = max(0, 11 - (k - contact))
            p1["hitstop"] = p2["hitstop"] = left
        recs.append({"t": "tick", "leg": name, "k": k, "sp": 0, "menu": 0, "p1": p1, "p2": p2})
    recs.append({"t": "exec", "leg": name, "k": f1 - 1, "pc": "free_stand", "a6": 1, "a1": 0, "seq": 1})
    recs.append({"t": "leg_end", "leg": name, "ticks": n, "frames": n, "tick_hits": n, "hits": {"free_stand": 1}})
    return recs


def synthetic(void=False, schema=stream.SCHEMA, speed=0):
    recs = [{"t": "header", "schema": schema, "run": "synthetic", "speed_expected": 0}]
    recs += _leg("whiff", 14)
    recs += _leg("hit", 24, contact=6, f1=22, f2=20)
    recs += _leg("blocks", 24, contact=6, guarded=True, f1=22, f2=20)
    recs += _leg("blockc", 14)
    if speed:
        recs[3]["sp"] = speed
    recs.append({"t": "end", "legs": 4, "void": void, "reasons": ["speed: synthetic"] if void else []})
    return [json.dumps(r) for r in recs]


class TestFacts(unittest.TestCase):
    def setUp(self):
        self.s = stream.parse(synthetic(), path="synthetic")

    def test_whiff_facts(self):
        wh = self.s.leg("whiff")
        self.assertEqual((facts.read_tick(wh), facts.state_tick(wh)), (2, 2))
        self.assertEqual(facts.attack_runs(wh), [(5, 6, 0x05), (7, 7, 0x06)])
        self.assertEqual((facts.startup(wh), facts.active(wh), facts.active_runs(wh), facts.recovery(wh)),
                         (4, 3, "2,1", 5))

    def test_hit_and_block_facts(self):
        row = facts.ground_row(self.s)
        self.assertEqual((row["hit_outcome"], row["hits"], row["hitstop"]), ("hit", 1, 11))
        self.assertEqual((row["on_hit_adv"], row["hitstun"], row["hitstun_total"]), (-2, 3, 14))
        self.assertEqual((row["guard_standing"], row["guard_crouching"], row["guard"]), ("guarded", "whiff", None))
        self.assertEqual((row["on_block_adv"], row["blockstun"], row["block_leg"]), (-2, 3, "standing"))
        self.assertEqual(row["pushback"], {"strength_59": 2, "cursor_164": 13})

    def test_absent_is_none_not_zero(self):
        # the crouching-guard leg never made contact: its contact facts are ABSENT
        bc = self.s.leg("blockc")
        self.assertIsNone(facts.contact_tick(bc))
        self.assertIsNone(facts.stun(bc))
        self.assertIsNone(facts.advantage(bc))

    def test_every_fact_declares_a_unit_and_a_definition(self):
        self.assertGreater(len(facts.FACTS), 10)
        for name, fn in facts.FACTS.items():
            self.assertIn(fn.unit, ("tick", "frame", "input"), name)
            self.assertTrue(fn.definition, name)

    def test_units_refuse_frame_and_input_facts_across_speeds(self):
        a, b = {"speed_expected": 0}, {"speed_expected": 6}
        self.assertTrue(facts.comparable("startup", a, b)[0])
        ok, why = facts.comparable("read_after_press", a, b)
        self.assertFalse(ok)
        self.assertIn("REFUSED", why)
        self.assertTrue(facts.comparable("read_after_press", a, dict(a))[0])


class TestStreamRefusals(unittest.TestCase):
    def test_void_is_refused(self):
        with self.assertRaises(stream.Refused) as cm:
            stream.parse(synthetic(void=True), path="v")
        self.assertIn("VOID", str(cm.exception))

    def test_schema_mismatch_is_refused(self):
        with self.assertRaises(stream.Refused):
            stream.parse(synthetic(schema="gouki.observe/0"), path="s")

    def test_wrong_speed_tick_is_refused_even_when_the_recorder_did_not_void(self):
        with self.assertRaises(stream.Refused) as cm:
            stream.parse(synthetic(speed=6), path="sp")
        self.assertIn("speed byte", str(cm.exception))

    def test_unfinished_run_is_refused(self):
        with self.assertRaises(stream.Refused):
            stream.parse(synthetic()[:-1], path="u")

    def test_tick_hook_count_must_match(self):
        lines = synthetic()
        recs = [json.loads(x) for x in lines]
        for r in recs:
            if r["t"] == "leg_end" and r["leg"] == "whiff":
                r["tick_hits"] = 0          # a dead tick hook
        with self.assertRaises(stream.Refused):
            stream.parse([json.dumps(r) for r in recs], path="h")


if __name__ == "__main__":
    unittest.main()

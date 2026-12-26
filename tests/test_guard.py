"""The Guarding page: the game's rules hold in every recorded exchange, and what the page says agrees with the recording. python3 -m unittest tests.test_guard
Needs docs/viewer/data (python3 tools/viewer_build.py --game vsav)."""
import collections
import concurrent.futures
import dataclasses
import functools
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from cps2.gamepack import load_pack
from cps2.viewer import vsav_guard
from cps2.viewer.vsav_rom import Tables

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "viewer"
SLIDES = {"l": (13, 30), "m": (18, 51), "h": (22, 80)}      # ticks stuck after the freeze, pixels [ROM 0x0285DE: curves of 11, 16 and 20 ticks]


OTHER = set(vsav_guard.KINDS.values())                  # the ways to jump besides the plain one, and the specials in a jump
IN_THE_AIR = OTHER - {"airspecial", "superspecial"} | {"jump"}


def every(act=None, again=False, jump=False, corner=False, special=False):
    """without the other jumps and the guards in the air: those are jumped()"""
    for pair in vsav_guard.exchanges()[0].values():
        for e in pair:
            if e.stance not in OTHER and not e.act.startswith("air") and bool(e.move) == special and e.again == again and (jump is None or (e.stance == "jump") == jump) and (corner is None or e.corner == corner) and (act is None or e.act.startswith(act)):
                yield e


def jumped(stances, act="stand"):
    for pair in vsav_guard.exchanges()[0].values():
        for e in pair:
            if e.stance in stances and e.act == act and not e.again and not e.corner:
                yield e


def everything():
    """each exchange, the button of a special spelled as on the page"""
    for pair, es in vsav_guard.exchanges()[0].items():
        special = {st: vsav_guard.specials([e for e in es if e.stance == st], collections.defaultdict(str)) for st in ("special", "airspecial", "superspecial")}
        for e in es:
            if not e.move:
                yield e
            elif (e.button, e.corner) in special[e.stance]:
                yield dataclasses.replace(e, button=special[e.stance][e.button, e.corner]["button"])


def freed(e, side, start):
    words = e.sides[side]["w"]
    free = next((k + 1 for k in range(start - 1, len(words)) if words[k] == "free"), len(words) + 1)
    return min(free, max(e.ready, start)) if e.ready and side == 0 and e.ready >= start else free      # after a jump they can attack before the landing is over


@functools.cache
def told(page=PAGE, only=""):
    run = subprocess.run(["node", str(ROOT / "tests" / "guard_story.js"), str(page), str(PAGE / "data" / "vsav"), only], capture_output=True, text=True)
    if run.returncode:
        raise AssertionError(run.stderr[-800:])
    return json.loads(run.stdout)


@functools.cache
def raw():
    return {(e.attacker, e.defender, e.stance, e.button, e.act, e.again, e.corner): e for e in everything()}


def wrong(doc):
    """what the sentences claim against the contacts and words of the recording -> the claims that do not hold"""
    out = []
    for r in doc["rows"]:
        slug = r["id"].replace("-", "")
        e = raw()[((slug, vsav_guard.WITH) if r["attacks"] else (vsav_guard.WITH, slug)) + (r["stance"], r["button"], r["act"], bool(r["again"]), bool(r["corner"]))]
        key, say = "%s %s %s %s %d %d: " % (r["id"], r["stance"], r["button"], r["act"], r["again"], r["corner"]), r["say"]
        answer = [t for t, who, how in e.met if who == "a"]
        if "could do nothing" in say and not (answer and freed(e, 0, e.at) >= answer[0]):
            out.append(key + "the attacker was free")
        if "just stands there" in say and not (answer and freed(e, 0, e.at) < answer[0]):
            out.append(key + "the attacker was busy")
        if ("no gap" in say) and "free" in e.sides[1]["w"][e.at - 1:[t for t, who, _ in e.met if who == "d"][-1] - 1]:
            out.append(key + "there was a gap")
        if "hits anyway" in say and e.met[0][2] != "hit" or ("grabs" in say.split(".")[0]) != (e.met[0][2] == "grab" or e.met[0][2] == "block" and "grab" in {how for t, who, how in e.met if who == "d"}) and not e.cancel:
            out.append(key + "it was blocked, or grabbed")
        touches = [m for m in e.met if m[1] == "d"]
        if e.move and e.act in ("crouch", "stand") and re.search(r"(both|all \d+) touches", say) and ({m[2] for m in touches} != {"block"} or str(len(touches)) not in say.replace("both", "2")):
            out.append(key + "the count of touches")
        blocked = [m[2] for m in touches if not e.cancel or m[0] < e.cancel] + ["-"]
        blocked = next(k for k, how in enumerate(blocked) if how != "block")          # touches before one gets through
        said = [int(m[1]) for m in re.finditer(r"(?:touches|the first) (\d+) (?:times in all|touches of)", say + " ".join(s["text"] for s in r["steps"]))]
        if e.move and not e.press and any(n != blocked for n in said):
            out.append(key + "touches %s, blocked %d" % (said, blocked))
        if e.move and e.act in ("crouch", "stand") and "never free in between" in " ".join(s["text"] for s in r["steps"]) and "free" in e.sides[1]["w"][e.at - 1:[m[0] for m in touches if m[2] == "block"][-1] - 1]:
            out.append(key + "there was a gap between the touches")
        slid = [abs(int(m[2])) for s in r["steps"] if (m := re.search(r"(ATT|DEF) slides back (\d+) pixels", s["text"]))]
        if any("DEF slides back 0" in s["text"] or "DEF slides back 1 " in s["text"] for s in r["steps"]):
            out.append(key + "a slide of nothing")
        who = [m[1] for s in r["steps"] if (m := re.search(r"(ATT|DEF) slides back (\d+) pixels", s["text"]))]
        if slid and (who == ["ATT"] and not e.corner or slid[0] > max(abs(b - a) for a in e.sides[who == ["DEF"]]["x"][e.at - 1:] for b in e.sides[who == ["DEF"]]["x"][e.at - 1:])):
            out.append(key + "the slide")
        m = re.search(r"(ATT|DEF) can act (\d+) ticks? sooner", say)
        if m and not r["again"] and e.act != "cancel":
            a, d = (freed(e, 0, e.go), freed(e, 1, [t for t, who, _ in e.met if who == "d"][-1])) if e.move else (freed(e, 0, e.at), freed(e, 1, e.at))
            if ("ATT" if a < d else "DEF", abs(a - d)) != (m[1], int(m[2])):
                out.append(key + say)
        if not isinstance(r.get("window"), list) or not r["steps"]:      # the page draws both
            out.append(key + "no clock or no steps")
        for s in r["steps"]:
            if not 1 <= s["from"] <= s["to"] <= r["length"] or re.search(r"NaN|undefined|-\d", s["text"]):
                out.append(key + "step " + repr(s))
    return out


class TestGuard(unittest.TestCase):
    @staticmethod
    def on_the_ground(short):
        return short

    def test_the_recording_is_whole(self):
        both, short = vsav_guard.exchanges()
        self.assertEqual(len(both), 29)                    # 15 attack her, 14 more guard against her
        for corner in (False, True):
            self.assertEqual(sum(s[-1] == corner and s[2] in ("stand", "crouch") for s in self.on_the_ground(short)) + sum(1 for e in every("crouch", corner=corner)), 29 * 12)
            self.assertEqual(sum(1 for e in every("stand", jump=True, corner=corner)), 29 * 6)      # every jumping attack touches
            self.assertEqual(len({(e.attacker, e.defender) for e in every("crouch", corner=corner, special=True)}), 29)
            self.assertGreater(sum(1 for e in every(corner=corner, special=True)), 2500)
        self.assertGreater(sum(map(len, both.values())), 8000)

    def test_the_numbers_of_the_rom(self):
        self.assertEqual({k: v for k, v in vsav_guard.rules(load_pack("vsav")).items() if k != "notes"}, {"window": 14, "soonest": 4, "odds": [0, 0, 8, 16, 24, 32], "push": [91, 115, 157]})

    def test_the_clock_of_14_ticks(self):
        n = 0
        for e in [*every(jump=None), *every(jump=None, corner=True)]:
            if e.met[0][2] == "block" and len(e.met) == 1 and not e.cancel:
                over = freed(e, 1, e.at) - 1                # it is cleared when they are free, which a very short freeze brings about first
                self.assertEqual(e.window[e.at - 1:min(e.at + 15, over - 1)], ([0] + list(range(14, -1, -1)))[:over - e.at], e)
                n += 1
        self.assertGreater(n, 3000)

    def test_how_long_a_block_lasts_depends_on_the_attack_alone(self):
        for kind, (stuck, slide) in SLIDES.items():
            seen = collections.Counter()
            for e in every("crouch"):
                if e.button[0] == kind and [m[2] for m in e.met] == ["block"]:
                    f = sum(w[0] == "+" for w in e.sides[1]["w"][e.at - 1:])
                    end = freed(e, 1, e.at)
                    seen[end - e.at - f, e.sides[1]["x"][end - 2] - e.sides[1]["x"][e.at - 1]] += 1
            self.assertGreater(seen[stuck, slide] / sum(seen.values()), .95, seen)

    def test_a_push_block(self):
        n, far, push = collections.Counter(), collections.Counter(), dict(zip("lmh", vsav_guard.rules(load_pack("vsav"))["push"]))
        for e in [*every("push", jump=None), *every("push", jump=None, corner=True)]:
            if not e.press:
                continue
            count, tick = e.press
            n["12 ticks later" if 11 <= freed(e, 1, tick) - tick <= 14 else "other"] += 1
            self.assertTrue(3 <= count <= 6, e)
            self.assertLessEqual(tick, e.at + 14)
            if e.sides[0]["y"][tick - 2] > 0:               # still in the air: they drift on by themselves
                continue
            over = e.sides[0]["x"][tick - 2] - min(e.sides[0]["x"][tick - 1:]) - push[e.act[-1]]
            if e.corner:                                     # the last step of the slide from the wall may come on top, and a second touch pushes again
                far["more" if over > 4 else "as told"] += 1
            else:
                self.assertLessEqual(over, 0, e)
        self.assertLess(far["more"] / sum(far.values()), .03, far)
        self.assertGreater(n["12 ticks later"], 2550)
        self.assertLess(n["other"], 60, n)

    def test_a_push_block_never_comes_right_away(self):
        """three presses after the first touch, one a tick: 4 ticks after it at the earliest"""
        soon = collections.Counter(e.press[1] - next(m[0] for m in e.met if m[1] == "d") for e in everything() if e.press)
        self.assertGreater(sum(soon.values()), 4000)
        self.assertEqual(min(soon), vsav_guard.SOONEST)

    def test_late_jump_ins_begin_on_the_last_tick_that_can_hit(self):
        """the viewer's "has to begin", worked out from the jump and the startup, against jump-ins whose latest touching tick was found by trying"""
        last, page = {}, PAGE / "data" / "vsav"
        for f in page.glob("*.js"):
            text = f.read_text()
            doc = json.loads(text[text.index("(") + 1:text.rindex(")")]) if '"moves":' in text else {"moves": []}
            for m in doc["moves"]:
                for p in m["performed"]:
                    for name, value in p["facts"]:
                        if name == "has to begin" and p["label"] == "jumping forward":
                            last[f.stem.replace("-", ""), m["name"][-2:].lower()] = int(re.findall(r"by tick (\d+)", value)[0])
        off = [e.go - last[e.attacker, e.button] for e in everything() if e.stance == "jump" and e.act in ("stand", "stay") and not e.corner and (e.attacker, e.button) in last]
        self.assertGreater(off.count(0) + off.count(-1), 315, collections.Counter(off))
        self.assertGreater((off.count(0) + off.count(-1)) / len(off), .95)               # -1: that recorder only took touches above the ground, and the last can be level with it
        self.assertLessEqual(max(off), 0)

    def test_anakaris_has_no_push_block(self):              # [ROM 0x0275CE]
        self.assertEqual({e.defender for e in every("push") if not e.press and e.met[0][2] == "block"}, {"anakaris"})

    def test_a_guard_cancel_ends_the_freeze_for_both(self):
        n = 0
        for e in every("cancel"):
            if e.cancel and e.sides[0]["w"][e.at - 1][0] == "+" and [t for t, _, _ in e.met][1:2] != [e.at + 4]:
                self.assertNotEqual(e.sides[0]["w"][e.cancel - 1][0] + e.sides[1]["w"][e.cancel - 1][0], "++", e)
                n += 1
        self.assertGreater(n, 240)

    def test_low_attacks_go_under_a_standing_guard(self):
        lows = collections.Counter((e.stance, e.button[1]) for e in every("stand") if e.met[0][2] == "hit")
        self.assertEqual(lows["stand", "k"] + lows["stand", "p"], 0)
        self.assertGreater(lows["crouch", "k"], 80)
        high = {(e.attacker, e.stance, e.button) for e in every("crouch") if e.met[0][2] == "hit"}
        self.assertEqual(high, {("jedah", "stand", "hk")})
        self.assertEqual({e.met[0][2] for e in every("stand") if (e.attacker, e.stance, e.button) in high}, {"block"})

    def test_every_jumping_attack_is_high_and_holds_like_a_light_one(self):
        low = {(e.attacker, e.button) for e in every("crouch", jump=True) if e.met[0][2] == "block"}
        self.assertEqual(low, {("bulleta", "hk"), ("anakaris", "lk")})       # these two can be guarded low
        self.assertGreater(sum(1 for e in every("crouch", jump=True)), 145)
        stuck, ahead = collections.Counter(), collections.Counter()
        for e in every("stand", jump=True):
            self.assertEqual(e.met[0][2], "block", e)
            self.assertGreater(e.sides[0]["y"][e.at - 1], 0, "touched on the ground")
            self.assertLess(e.go, e.at)
            if len(e.met) == 1:
                stuck[freed(e, 1, e.at) - e.at - sum(w[0] == "+" for w in e.sides[1]["w"][e.at - 1:])] += 1
            ahead[freed(e, 1, e.at) > freed(e, 0, e.at)] += 1
        self.assertGreater(stuck[13] / sum(stuck.values()), .95, stuck)
        self.assertGreater(ahead[True], 150, ahead)              # the attacker moves first

    def test_a_jumper_can_attack_on_the_landing_tick(self):
        """[ROM 0x022C4C] the check for a normal comes before the landing animation. The recorder tried a low kick on every tick."""
        after, late = collections.Counter(), []
        for e in jumped(IN_THE_AIR):
            y = e.sides[0]["y"]
            land = next((k + 1 for k in range(e.at, len(y)) if y[k] == 0), None)
            if land and e.ready:
                if e.ready - land > 1:
                    late.append(e)
                after[e.ready - land] += 1                       # 1 = at height 0 exactly, and the game counts it as landed a tick later
        self.assertGreater(after[0] + after[1], 450)
        self.assertEqual({(e.attacker, e.button) for e in late}, {("leilei", "hp"), ("jedah", "hk")})      # 2 ticks

    def test_the_head_start_of_a_jumping_attack(self):
        """a blocked one holds for 25 ticks from the touch, so what is left at the landing is the head start"""
        held, ahead, sooner = collections.Counter(), collections.Counter(), {}
        for e in jumped(IN_THE_AIR):
            if e.met[0][2] == "block" and len(e.met) == 1:
                held[freed(e, 1, e.at) - e.at] += 1
                if e.stance == "jump":
                    ahead[freed(e, 1, e.at) - e.ready] += 1
                if e.stance in ("jump", "early"):
                    sooner.setdefault((e.attacker, e.defender, e.button), {})[e.stance] = (freed(e, 1, e.at) - e.ready, e.at)
        self.assertGreater(held[25] / sum(held.values()), .9, held)
        self.assertGreater(ahead[13] / sum(ahead.values()), .8, ahead)
        both = [v for v in sooner.values() if len(v) == 2 and v["early"][1] < v["jump"][1]]
        self.assertGreater(len(both), 120)
        self.assertLess(sum(v["early"][0] >= v["jump"][0] for v in both), 5)

    def test_a_cross_up(self):
        """hit when they keep holding, blocked when they change; the last tick to change on is the one before the touch"""
        stay, change = ({(e.attacker, e.defender, e.button): e for e in jumped({"over"}, act)} for act in ("stay", "stand"))
        self.assertGreater(len(stay), 10)
        self.assertEqual({e.met[0][2] for e in stay.values()}, {"hit"})
        self.assertEqual({e.met[0][2] for e in change.values()}, {"block"})
        for e in stay.values():                                  # touched from the other side
            x = [s["x"] for s in e.sides]
            self.assertNotEqual(x[0][0] < x[1][0], x[0][e.at - 1] < x[1][e.at - 1], e)
        self.assertEqual({e.turn - e.at for e in change.values()} - {-1}, set())

    def test_guarding_in_the_air(self):
        """[ROM 0x018322] only what comes from somebody in the air, and [ROM 0x023954] without the clock of a block on the ground"""
        ground = collections.Counter((e.met[0][2], e.sides[0]["y"][e.at - 1] > 0) for e in jumped({"stand"}, "air"))
        self.assertGreater(ground["hit", False], 140)
        self.assertEqual({(e.attacker, e.button) for e in jumped({"stand"}, "air") if e.met[0][2] == "block"}, {("aulbath", "hp"), ("qbee", "hp"), ("anakaris", "hk")})
        air = list(jumped({"jump"}, "air"))
        self.assertGreater(len(air), 150)
        self.assertGreater(sum(e.met[0][2] == "block" for e in air) / len(air), .97)
        self.assertEqual({n for e in air for n, y in zip(e.window[e.at - 1:], e.sides[1]["y"][e.at - 1:]) if y > 0}, {0})
        tried = list(jumped({"jump"}, "air-push"))
        self.assertGreater(len(tried), 20)
        self.assertEqual({e.press for e in tried}, {None})

    def test_guarding_in_a_super_jump(self):
        """as in a plain one: from the air every touch is blocked at every tick of the way that was touched, as long as back is still back; from the ground none"""
        seen = {"plain": collections.Counter(), "super": collections.Counter()}
        ticks = set()
        for line in (ROOT / "games/vsav/sources/air-guard-census.txt").read_text().splitlines():
            if line.startswith("airguard "):
                _, _, _, jump, _, touches = line.split()
                for how, tick, crossed in re.findall(r"(\w+)@(\d+)/\d+(?:up|down)(crossed)?", touches):
                    seen[jump][how, bool(crossed)] += 1
                    if jump == "super":
                        ticks.add(int(tick))
                    self.assertGreaterEqual(int(tick), {"plain": 6, "super": 8}[jump])
        self.assertEqual(ticks, set(range(8, 54)))                # she lands on 55
        self.assertGreater(min(sum(c.values()) for c in seen.values()), 1000)
        self.assertEqual([c["hit", False] for c in seen.values()], [0, 0])
        self.assertEqual(seen["super"]["hit", True], 3)
        self.assertEqual({e.met[0][2] for e in jumped({"jump"}, "air-super")}, {"block"})
        self.assertEqual({e.met[0][2] for e in jumped({"stand"}, "air-super")}, {"hit"})
        self.assertEqual({n for e in jumped({"jump"}, "air-super") for n, y in zip(e.window[e.at - 1:], e.sides[1]["y"][e.at - 1:]) if y > 0}, {0})

    def test_specials_out_of_a_super_jump(self):
        got = {(e.button, e.act): e.met[0][2] for e in jumped({"superspecial"})}
        self.assertEqual(len({b for b, _ in got}), 5)
        self.assertEqual({how for (_, act), how in got.items() if act == "stand"}, {"block"})
        self.assertNotIn("crouch", {act for _, act in got})      # they pass over a low guard

    def test_in_the_corner_the_attacker_slides_instead(self):
        open_ = {(e.attacker, e.defender, e.stance, e.button): e for e in every("crouch")}
        same = other = 0
        for e in every("crouch", corner=True):
            o = open_.get((e.attacker, e.defender, e.stance, e.button))
            if o is None or [m[2] for m in e.met + o.met] != ["block"] * 2:
                continue
            self.assertLessEqual(max(e.sides[1]["x"]) - min(e.sides[1]["x"]), 1, e)
            slid, back = o.sides[1]["x"][-1] - o.sides[1]["x"][o.at - 1], e.sides[0]["x"][e.at - 1] - min(e.sides[0]["x"][e.at - 1:])
            self.assertEqual(freed(e, 1, e.at), freed(o, 1, o.at))
            same, other = same + (slid == back), other + (slid != back)
        self.assertGreater(same, 200)
        self.assertLess(other, 12)                               # a shot pushes nobody; attacks that step forward take some of it back

    def test_the_specials(self):
        """a block holds as long as with the normals; what beats a guard"""
        stuck, needs, names = collections.Counter(), collections.defaultdict(set), {}
        for e in every("crouch", special=True):
            if [m[2] for m in e.met] == ["block"] and freed(e, 1, e.at) <= len(e.sides[1]["w"]):
                stuck[freed(e, 1, e.at) - e.at - sum(w[0] == "+" for w in e.sides[1]["w"][e.at - 1:])] += 1
        self.assertGreater(sum(stuck[n] for n in (13, 14, 18, 22)) / sum(stuck.values()), .85, stuck)
        for (attacker, defender), es in vsav_guard.exchanges()[0].items():
            for about in vsav_guard.specials([e for e in es if e.stance == "special"], collections.defaultdict(str)).values():
                needs[about["needs"]].add((attacker, about["button"][:2]))
        self.assertEqual(needs["stand"], {("anakaris", "00"), ("aulbath", "0C"), ("leilei", "0C"), ("victor", "14"), ("qbee", "00"), ("zabel", "00")})
        self.assertIn(("bishamon", "0E"), needs["crouch"])
        self.assertTrue({("demitri", "10"), ("demitri", "14"), ("aulbath", "0A"), ("zabel", "0A"), ("morrigan", "th")} <= needs["nothing"])
        self.assertEqual({a for a, b in needs["nothing"] if b == "th"}, {a for a, d in vsav_guard.exchanges()[0] if a != "anakaris"})      # every throw, and that one's did not come out

    def test_a_button_says_which_attack(self):
        """the page writes <stance>-<button> on its buttons and into its links, and splits it again"""
        rows = told()["rows"]
        for r in rows:
            self.assertEqual("-".join((r["stance"], r["button"])).split("-"), [r["stance"], r["button"]])
        names = collections.defaultdict(set)
        for r in rows:
            if r["stance"] in ("special", "airspecial", "superspecial"):
                names[r["id"], r["attacks"], r["stance"], r["button"]].add(r["name"])
        self.assertEqual({len(n) for n in names.values()}, {1})

    def test_a_shot_holds_only_the_one_who_guards(self):
        shot = {e.button: e for e in every("crouch", special=True) if e.attacker == "demitri" and e.button.startswith("236+P")}
        body = {e.button: e for e in every("crouch", special=True) if e.attacker == "demitri" and e.button.startswith("623+P")}
        self.assertEqual({len(shot), len(body)}, {4})
        self.assertEqual({e.sides[0]["w"][e.at - 1][0] == "+" for e in shot.values()}, {False})
        self.assertEqual({e.sides[0]["w"][e.at - 1][0] == "+" for e in body.values()}, {True})

    def test_the_spark_tells_what_happened(self):
        """one spark on the tick after a touch: kind 0 for a block, 1, 2 and 3 for a light, medium and heavy hit"""
        seen = collections.Counter()
        for e in [*every(jump=None), *every(jump=None, corner=True)]:
            for t, who, how in e.met:
                kinds = [k for first, ty, k, *_ in e.loose if ty == 2 and first == t + 1]
                want = 0 if how == "block" else "lmh".index(e.button[0]) + 1 if who == "d" else None
                if want is not None and t < len(e.sides[0]["w"]):
                    seen[how, "as told" if want in kinds else "none" if not kinds else "other"] += 1
        for how, least in (("block", .98), ("hit", .85)):       # a few jumping and special-looking normals bring a spark of their own
            total = sum(n for (h, _), n in seen.items() if h == how)
            self.assertGreater(seen[how, "as told"] / total, least, seen)

    def test_a_guard_cancel_flashes(self):
        got = [any(ty == 0x52 and k == 8 for _, ty, k, *_ in e.loose) for e in every("cancel") if e.cancel]
        self.assertGreater(sum(got) / len(got), .95)
        self.assertFalse(any(ty == 0x52 and k == 8 for e in every("crouch") for _, ty, k, *_ in e.loose))

    def test_the_sparks_have_pictures(self):
        run = subprocess.run(["node", "-e", """
const fs = require("fs"), d = process.argv[1] + "/"; let g; const cs = {};
global.SpriteViewer = { character: c => { cs[c.id] = c.anims.flatMap(a => a.frames.map(f => f[3])); }, game: x => { g = x; } };
const run = f => (0, eval)(fs.readFileSync(d + f, "utf8")); run("game.js"); run(g.guards.art + ".js"); console.log(JSON.stringify(cs[g.guards.art]));""", str(PAGE / "data" / "vsav")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr[-500:])
        have, missing, n = set(json.loads(run.stdout)), collections.Counter(), 0
        for e in [*every(jump=None), *every(jump=None, corner=True)]:
            for _, ty, kind, _, _, records in e.loose:
                if ty == 2 or (ty, kind) == (0x52, 8):        # the spark of a touch, the flash of a guard cancel
                    n += 1
                    missing.update("%02X.%02X %X" % (ty, kind, a) for a, _ in set(records) if a not in have)
        self.assertGreater(n, 6000)
        self.assertEqual(missing, {})

    def test_nearly_everything_loose_has_a_picture(self):
        run = subprocess.run(["node", "-e", """
const fs = require("fs"), d = process.argv[1] + "/"; let g; const cs = {}, docs = [], miss = {}; let all = 0;
global.SpriteViewer = { character: c => { cs[c.id] = new Set(c.anims.flatMap(a => a.frames.map(f => f[3]))); }, game: x => { g = x; }, guard: x => docs.push(x) };
const run = f => (0, eval)(fs.readFileSync(d + f, "utf8")); run("game.js"); for (const f of fs.readdirSync(d + "guard")) run("guard/" + f); for (const id of new Set([g.guards.art, ...docs.map(x => x.id)])) run(id + ".js");
for (const D of docs) for (const r of D.rows) for (const f of r.fx) for (const [v, n] of f[3]) { all += n; if (![g.guards.art, D.id, D.with].some(c => cs[c].has(Math.abs(v)))) miss[Math.abs(v)] = (miss[Math.abs(v)] || 0) + n; }
console.log(JSON.stringify([all, miss]));""", str(PAGE / "data" / "vsav")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr[-500:])
        t, (total, miss) = Tables(load_pack("vsav")), json.loads(run.stdout)
        drawn = {int(a): n for a, n in miss.items() if t.u16(t.u32(int(a) + 4) & 0xFFFFFF) != 10}      # format 10 draws nothing [ROM 0x01B7CC]
        self.assertGreater(total, 1000000)
        self.assertEqual(set(drawn), {0x18244A, 0x2688E6})       # a first picture the game was never seen to draw, and a caption of the fight text
        self.assertLess(sum(drawn.values()) / total, .005)

    def test_what_the_page_says(self):
        doc = told()
        self.assertGreater(len(doc["rows"]), 12000)
        self.assertGreater(sum(r["stance"] == "special" for r in doc["rows"]), 4500)
        self.assertEqual(wrong(doc), [])
        self.assertTrue(all(r["lessons"] >= doc["lessons"] - 4 for r in doc["rows"]))      # no cross-up for many, and one character has none of the last two and no guard in the air

    def test_the_sentences_can_be_wrong(self):
        text = (PAGE / "guard.js").read_text()
        cases = (("gap: null, p, window: [] };\n    }\n    if (!f[1])", "gap: null, p };\n    }\n    if (!f[1])"), ("sure = hit && open >= onA[0]", "sure = hit"), ("sure = free[0] >= onA[0]", "sure = true"), ("a < b ? A : D", "a < b ? D : A"), ("if (p[1][k] === FREE) gap++", ";"), ("slid < 2 ?", "false ?"), ("so \" + A + \" slides back \" + back", "so \" + A + \" slides back \" + (back + 9)"), ("once = at + tight + still(1, at + tight)", "once = at + 1"), ("const good = bad < 0 ? all.length : bad", "const good = all.length"), ("if (g) gaps.push([m[0], g])", ";"), ("(special ? all[all.length - 1][0] : at) + tight;", "at;"))

        def caught(case):
            self.assertEqual(text.count(case[0]), 1, case)
            with tempfile.TemporaryDirectory() as t:
                Path(t, "guard.js").write_text(text.replace(*case))
                return bool(wrong(told(Path(t))))
        raw(), vsav_guard.exchanges()                      # once, before the threads
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            for (old, _), ok in zip(cases, pool.map(caught, cases)):
                with self.subTest(old):
                    self.assertTrue(ok, old)


if __name__ == "__main__":
    unittest.main()

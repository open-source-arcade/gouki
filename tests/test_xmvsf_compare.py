"""The move comparison (docs/viewer/compare.js) against X-Men vs. Street Fighter matchups played in the emulator.

    python3 -m unittest tests.test_xmvsf_compare      # PASS = OK. Needs node and a built docs/viewer/data (tools/viewer_build.py --game xmvsf); SKIPS by name without

games/xmvsf/sources/matchups.txt is what probes/nbneo/xmvsf-matchups.lua printed: 18 characters against Ryu, moves, distances and times at
random, with the projectiles against each other a second time; wall-matchups.txt with PROBE_WALLS=1. The rules were read in the game's code. 1,080 of
the matchups (seed 77) were played after they were written, and came out right as often as the rest, 99 in 100.
played-on-matchups.txt (PROBE_ON=1, seed 31) goes on until both can act again.
jump-matchups.txt: PROBE_ON=1, seed 77, 80 for each character, PROBE_TRAVEL=move-names.txt and jump-names.txt in one file; the lines with a jumping attack.
air-matchups.txt: seed 501, 80 for each, PROBE_NORMALS=0 and the special moves of the same two files; the lines with one in another jump than the usual.
air-guard-matchups.txt: probes/nbneo/xmvsf-air-matchups.lua, seeds 2 and 5, 60 for each, and 7, 40 for each. Seeds 5 and 7 were played after the rules were written.
"""
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import slug, xmvsf  # noqa: E402

PAGE = ROOT / "docs/viewer"
CENSUS, WALLS, ON, JUMPS, AIR, ARMOUR, GOES_ON, GUARDED = (ROOT / "games/xmvsf/sources" / n for n in ("matchups.txt", "wall-matchups.txt", "played-on-matchups.txt", "jump-matchups.txt", "air-matchups.txt", "armour-matchups.txt", "goes-on-matchups.txt", "air-guard-matchups.txt"))


def special(names, both, number, name, stance, button):
    late = next((x for x in sorted(xmvsf.AIRS, key=len, reverse=True) if name.endswith(x)), "")
    move = name[:len(name) - len(late)] if late else name
    return [slug(names[number]), slug(move), xmvsf.in_jump(xmvsf.version(stance, button, both[number, move]), late) if late else xmvsf.version(stance, button, both[number, move])]


def questions(text):
    names, both = load_pack("xmvsf").get("viewer.characters"), {}
    for line in (ROOT / "games/xmvsf/sources/move-names.txt").read_text().splitlines():
        if line[:1].isdigit():
            who, name, _, where = line.split("|")[:4]
            both[int(who), name] = where == "both"
    both.update({(18, n): b for (who, n), b in list(both.items()) if who == 11})
    contacts = xmvsf.Contacts(xmvsf.CONTACTS.read_text())
    close = xmvsf.near(xmvsf.NEAR.read_text())
    num = lambda t: None if t == "-" else int(t)
    out = []
    for line in text.splitlines():
        _, who, *w = line.split("|")
        who, other = (int(n) for n in (who.split("/") + ["9"])[:2])
        then = [tuple(int(v) for v in x.split(":")) for x in w.pop()[5:].split() if x != "-"] if w[-1].startswith("then=") else None      # the later hits
        on = w[-2:] if not w[-1].startswith("before=") else None          # PROBE_ON: what each did from the contact on
        w = w[:-2] if on else w
        kv = {k: [num(v) for v in vs.split(",")] for k, vs in (x.split("=") for x in w[6:-1])}
        s, x, y, hit = (kv[k] for k in ("S", "x", "y", "hit"))
        still = w[3] == "Standing still"
        if s[0] is None or (s[1] is None and not still) or x[1] <= x[0] or any(w[3 * i + 1] == "air" and not y[i] for i in (0, 1)):
            continue                                    # hit before it began, jumped over the other one, or guarded instead of jumping: back was held

        def side(number, name, stance, button):
            if (number, name, button) in close and x[1] - x[0] <= close[number, name, button][0]:
                return [slug(names[number]), slug("%s %s" % (name.split(",")[0].split()[0], button)), {"Standing": "up close", "Crouching": "crouching, up", }.get(name) or xmvsf.JUMPS[name] + ", up close"]
            if name in xmvsf.JUMPS:
                return [slug(names[number]), slug("Jumping " + button), xmvsf.JUMPS[name]]
            if name in ("Standing", "Crouching"):
                return [slug(names[number]), slug("%s %s" % (name, button)), {"Standing": "at a", "Crouching": "crouching"}[name]]
            return special(names, both, number, name, stance, button)
        t = s[0] - 1
        start = 0 if still else s[1] - t
        free = stunned = None
        if on and (hit[0] is None) != (hit[1] is None):
            by = 0 if hit[0] is None else 1
            key = (who if by == 0 else other, *w[3 * by:3 * by + 3], "hit")
            ends = [0, 0]
            ends[by], ends[1 - by] = contacts.free(key, on[by]), contacts.other_free(on[1 - by])
            words = [xmvsf._code(w) for w, _ in xmvsf.tokens(on[1 - by])]
            stunned = [words[0] in xmvsf.HELD, any(c in xmvsf.HELD for c in words)]
            if not stunned[1]:                         # an armour held: free once the last freeze is over
                own = (who if by else other, *w[3 - 3 * by:6 - 3 * by], "hit")      # who was hit goes on with their own move
                ends[1 - by] = max(contacts.free(own, on[1 - by]) if xmvsf.stuck(on[1 - by], False) else 1, 1 + max((k + 1 for k, w in enumerate(w for w, n in xmvsf.tokens(on[1 - by]) for _ in range(n)) if "f" in w), default=0))
            free = [hit[1 - by] - t + n - 1 for n in ends]
        out.append({"a": side(who, *w[:3]), "b": [slug(names[other]), None, ""] if still else side(other, *w[3:6]), "apart": x[1] - x[0], "start": start, "at": 1 if still else min(1, start),
                    "hit": [None if h is None else h - t for h in hit], "up": y[0], "upb": y[1], "cam": [kv["cam"][0] - x[0], 0], "walls": [-x[0], 768 - x[0]], "line": line, "free": free, "stunned": stunned, "then": None if then is None else [[n - t, who, p - x[0], q - x[0]] for n, who, p, q in then],
                    "before": None if w[-1] == "before=-" else [int(v) - x[0] for v in w[-1][7:].split(",")]})
    return out


def touches():
    """every contact with the standing Ryu in contacts.txt, as a question: does the page have it on the same tick?"""
    names, both = load_pack("xmvsf").get("viewer.characters"), {}
    for line in (ROOT / "games/xmvsf/sources/move-names.txt").read_text().splitlines():
        if line[:1].isdigit():
            who, name, _, where = line.split("|")[:4]
            both[int(who), name] = where == "both"
    both.update({(18, n): b for (who, n), b in list(both.items()) if who == 11})
    close, runs = xmvsf.near(xmvsf.NEAR.read_text()), xmvsf.travels(xmvsf.TRAVEL.read_text() + xmvsf.JUMPING.read_text())
    out = []
    for (who, name, stance, button, how), seen in xmvsf.Contacts(xmvsf.CONTACTS.read_text()).contacts.items():
        run = next((r for r in runs.get((who, name), ()) if r[:2] == (stance, button)), None)
        if how != "hit" or name in ("Standing", "Crouching", *xmvsf.JUMPS) or not run or not run[4]:
            continue
        for at, ds, _, _ in seen:
            out += [{"a": special(names, both, who, name, stance, button), "b": [slug(names[9]), None, ""], "apart": d, "start": 0, "at": 1, "hit": [None, at], "up": -run[5][0][1], "upb": 0,
                     "cam": [d // 2 - 192, 0], "walls": [-300, 468], "line": "%d|%s|%s|%s|%d" % (who, name, stance, button, d), "free": None, "before": None} for d in ds]
    return out


def guards(text):
    """air-guard-matchups.txt as questions: somebody jumps and holds away."""
    names, both = load_pack("xmvsf").get("viewer.characters"), {}
    for line in (ROOT / "games/xmvsf/sources/move-names.txt").read_text().splitlines():
        if line[:1].isdigit():
            who, name, _, where = line.split("|")[:4]
            both[int(who), name] = where == "both"
    both.update({(18, n): b for (who, n), b in list(both.items()) if who == 11})
    close, kinds, out = xmvsf.near(xmvsf.NEAR.read_text()), {k: (slug(n), v[k]) for n, v in xmvsf.MOVEMENTS.items() for k in v}, []
    num = lambda t: None if t == "-" else int(t)
    for line in text.splitlines():
        w = line.split("|")
        if len(w) < 15:
            continue
        who, by, (name, stance, button), jump = int(w[1]), int(w[2]), w[3:6], w[6]
        kv = {k: v for k, v in (x.split("=") for x in w[7:11] + w[12:])}
        (s, begins), (x, o), y = map(int, kv["S"].split(",")), map(int, kv["x"].split(",")), int(kv["y"])
        apart, me = abs(o - x), who if by == 1 else 9
        touches = [] if w[11] == "-" else [[int(t[0]), t[1], *map(int, t[2:])] for t in (x.split(":") for x in w[11].split())]
        if not o or stance == "air" and not y or touches and touches[0][0] <= begins:
            continue                                                    # over before it began
        if (me, name, button) in close and apart <= close[me, name, button][0]:
            continue
        if name == "Jumping":
            move = [slug("Jumping " + button), xmvsf.JUMPS["Jumping"]]
        elif name in ("Standing", "Crouching"):
            move = [slug("%s %s" % (name, button)), {"Standing": "at a", "Crouching": "crouching"}[name]]
        else:
            move = special(names, both, me, name, stance, button)[1:]
        lost = kv["cam"] == "64" and jump.startswith("super")               # the word that was read is 0 while somebody is that high; every one of these begins in the middle of the stage
        attack, leap = {"who": slug(names[me]), "move": move, "x": 0, "y": -y, "start": s}, {"who": slug(names[9 if by == 1 else who]), "move": list(kinds[jump]), "x": o - x, "y": 0, "start": begins}
        out.append({"parry": True, "high": jump.startswith("super"), "by": by - 1, "sides": [attack, leap] if by == 1 else [leap, attack], "cam": [(192 if lost else int(kv["cam"])) - x, 0], "at": begins if lost else s, "walls": [-x, 768 - x], "held": begins + {"twice": 29, "dash-forward": 31}.get(jump, 7 if jump.startswith("super") else 5),
                    "touches": [[t, how, a - x, b - x, h] for t, how, a, b, h in touches], "land": num(kv["land"]), "free": num(kv["free"]), "path": [] if kv["path"] == "-" else [[int(p.split(",")[0]) - x, int(p.split(",")[1])] for p in kv["path"].split()], "line": "|".join(w[:14])})
    return out


def score(page=PAGE, text=None):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(page), "xmvsf"], input=json.dumps(guards(text) if text and text.startswith("airclash|") else questions(text or CENSUS.read_text())), capture_output=True, text=True, check=True, timeout=60)
    return json.loads(r.stdout)


# (which matchups, the rule as compare.js has it, without it, what gets worse, by at least how many)
RULES = ((CENSUS, "edge = screen && screen.strict ? 1 : 0;", "edge = 0;", "answers", 10),
         (CENSUS, "const s = halt([start(a), start(b)])", "const s = [start(a), start(b)]", "answers", 50),
         (CENSUS, "for (const x of left[1 - next]) if (x[0] > k) x[0] += n;", "", "answers", 3),
         (CENSUS, "flies = r => r.as === \"push\" || r.as === \"trade\" || r.as === \"once\"", "flies = r => false", "answers", 30),
         (CENSUS, "if (k.push) return part(s, was, o, a, b, deep, cam, k);", "if (k.push) return;", "places", 2),
         (CENSUS, "if (k.push) return part(s, was, o, a, b, deep, cam, k);", "", "places", 5),
         (WALLS, "if (i >= 0) {", "if (false) {", "places", 1),
         (CENSUS, "if (k.ease) {", "if (false) {", "screens", 50),
         (WALLS, "const walls = from && from.walls,", "const walls = null,", "screens", 50),
         (ARMOUR, "? s.ch.armour : null) || [];", "? null : null) || [];", "armour", 30),
         (ARMOUR, "&& !(s.run && s.run.bare || []).includes(n + 1)", "", "armour", 3),
         (ARMOUR, "holds: before + now[2] < limit,", "holds: true,", "armour", 40),
         (GOES_ON, "freeze(o, d.tick, d.freeze + d.longer);", "", "next", 10),
         (GOES_ON, "< (s[i].again || 0)", "< 0", "next", 30),
         (GOES_ON, "kind(k) === 0) while", "false) while", "next", 1),
         (GOES_ON, "speed -= w.slow; if (speed <= 0) break;", "break;", "next", 5),
         (GOES_ON, "next > 0 ? old", "false ? old", "next", 3),
         (GUARDED, "if (!l.again && n < s.body.findIndex(p => p[1] < 0) + screen.air.early) return no(\"early\");", "", "guard", 2),
         (GUARDED, "!l.again && n <", "n <", "guard", 5),
         (GUARDED, "far += push;", "far += push / 2;", "guard path", 20),
         (GUARDED, "if (n <= w.ticks) o.slides", "if (false) o.slides", "guard path", 50),
         (GUARDED, "up > 0 ? -up / 16 : 0,", "-up,", "guard path", 50),
         (GUARDED, "/ 256 : l.fall; y += v;", "/ 256 : .3; y += v;", "guard path", 20),
         (GUARDED, "l.again ? Math.min(o.guarded, o.start + o.body.length) : ", "", "guard path", 10),
         (GUARDED, "if (q.away) steer(q,", "if (false) steer(q,", "high", 15),
         (GUARDED, "(pose || q.aloft < l[4] ?", "(q.aloft < l[4] ?", "high", 1),
         (GUARDED, "w[1] = pose ? w[1] + g : Math.min(l[8], w[1] + g)", "w[1] = Math.min(l[8], w[1] + g)", "high", 1),
         (GUARDED, "change([n, 1, 0]); go();", "", "high", 1),
         (GUARDED, "|| (q.halted || []).some(([a, m]) => t >= a && t < a + m)", "", "high", 3))
WORSE = {"high": ("high, first touch | wrong", "high, no touch | wrong", "high, landing | wrong", "high, path | off"), "answers": ("still | wrong", "still | late", "both move | wrong", "both move | late"), "places": ("place | near", "place | off"), "screens": ("screen | near", "screen | off"),
         "guard": ("blocked | wrong", "not blocked | wrong"), "guard path": ("path | off", "landing | wrong", "free | wrong"),
         "armour": ("armour, holds | wrong", "armour, goes through | wrong"), "next": ("next, back | wrong", "next, again | wrong", "next, nothing | wrong", "next place | off")}


def without(old, new, census):
    """the score with one rule taken out of compare.js"""
    with tempfile.TemporaryDirectory() as t:
        text = (PAGE / "compare.js").read_text()
        assert text.count(old) == 1, old
        (Path(t) / "compare.js").write_text(text.replace(old, new))
        (Path(t) / "data").symlink_to(PAGE / "data")
        return score(t, census.read_text())


def bad(s, what="answers"):
    return sum(s.get(k, 0) for k in WORSE[what])


@unittest.skipUnless(shutil.which("node"), "no node here")
@unittest.skipUnless((PAGE / "data/xmvsf/ryu.js").exists(), "docs/viewer/data is not built")
class TestCompare(unittest.TestCase):
    def agrees(self, census, least, share=.99, without=0, doubts=.2):
        s = score(text=census.read_text())
        right = s["still | right"] + s["both move | right"]
        self.assertGreater(right, least, s)
        self.assertGreaterEqual(right / (right + bad(s)), share, "\n".join(s["wrong"]))
        self.assertLess(sum(n for k, n in s.items() if k.startswith("doubt")), doubts * right, "a plain answer to most")
        self.assertEqual(s.get("not recorded", 0), without)

    def test_the_game_agrees(self):
        self.agrees(CENSUS, 1700)

    def test_the_game_agrees_at_the_walls(self):
        self.agrees(WALLS, 600)

    def test_the_game_agrees_about_jumping_attacks(self):
        """the misses are of those who jump over each other or begin on top of each other"""
        self.agrees(JUMPS, 700, .98, without=1)            # Cammy's late MK lands before it can hit

    def test_the_game_agrees_about_special_moves_in_the_air(self):
        """nearly all against a standing one; two in the air can meet each other's projectile, or pass close by. Several of these moves aim: uncertain"""
        self.agrees(AIR, 400, .95, doubts=.3)

    def test_every_recorded_contact_is_on_the_tick_of_the_page(self):
        def play(qs):
            r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(PAGE), "xmvsf"], input=json.dumps(qs), capture_output=True, text=True, check=True, timeout=90)
            return json.loads(r.stdout)
        qs = touches()
        s = play(qs)
        right = s["still | right"]
        self.assertGreater(right, 3000, {k: v for k, v in s.items() if " | " in k})
        self.assertGreater(right / (right + s.get("still | wrong", 0) + s.get("still | late", 0)), .98, "\n".join(s["wrong"]))
        self.assertLess(play([dict(q, hit=[None, q["hit"][1] + 3]) for q in qs[::5]]).get("still | right", 0), 10)         # the control

    def test_the_late_ones_need_their_own_recording(self):
        """the control: played as the version from the top of the jump, they agree far less"""
        late = [q for q in questions(JUMPS.read_text()) if q["a"][2].endswith(", late") and q["b"][1] is None]
        def right(qs):
            r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(PAGE), "xmvsf"], input=json.dumps(qs), capture_output=True, text=True, check=True, timeout=60)
            return json.loads(r.stdout).get("still | right", 0)
        self.assertGreater(right(late), .97 * len(late))
        self.assertLess(right([dict(q, a=[*q["a"][:2], q["a"][2].replace(", late", "")]) for q in late]), .8 * len(late))

    def test_the_jumping_attacks_follow_the_plain_jump(self):
        from tools import xmvsf_jumps as J
        self.assertEqual(J.check(), {True: [324, 324], False: [216, 216]})
        for shift in (-1, 1):
            self.assertLess(J.check(shift)[True][1], 114, "the late ones fall fast: a tick more or less shows")

    def test_both_stand_where_the_game_has_them(self):
        """on the tick before the contact: nine in ten to the pixel, 49 in 50 within two, the screen as well"""
        for census in (CENSUS, WALLS):
            s = score(text=census.read_text())
            for what in ("place", "screen"):
                same, near, off = (s.get("%s | %s" % (what, k), 0) for k in ("same", "near", "off"))
                self.assertGreater(same, 180)
                self.assertGreater(same / (same + near + off), .8, "\n".join(s["late"]))
                self.assertGreater((same + near) / (same + near + off), .97, "\n".join(s["late"]))

    def test_when_each_side_is_free_again(self):
        """on a standing opponent to the tick; one hit in the middle of a move can take more or fewer hits of it: four in five are exact"""
        s = score(text=ON.read_text())
        for who, least, share in (("standing", 70, .97), ("in a move", 75, .78)):
            right, off = (s.get("free, the one hit %s | %s" % (who, k), 0) for k in ("right", "off"))
            self.assertGreater(right, least, s)
            self.assertGreater(right / (right + off), share, "\n".join(s["late"]))
        late = [dict(q, free=q["free"] and [q["free"][0], q["free"][1] + 1]) for q in questions(ON.read_text())]      # the control: a tick later, none is
        r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(PAGE), "xmvsf"], input=json.dumps(late), capture_output=True, text=True, check=True, timeout=60)
        self.assertLess(json.loads(r.stdout).get("free, the one hit standing | right", 0), 3)

    def test_armour(self):
        """everybody against Juggernaut and Zangief: does the first hit stun?"""
        s = score(text=ARMOUR.read_text())
        self.assertGreater(s["armour, holds | right"], 50)
        self.assertGreater(s["armour, goes through | right"], 200)
        self.assertLess(bad(s, "armour"), 3, "\n".join(s["late"]))
        self.assertLess(bad(s) / sum(v for k, v in s.items() if k.startswith(("still |", "both move |"))), .02, "\n".join(s["wrong"]))

    def test_blocking_in_the_air(self):
        s = score(text=GUARDED.read_text())
        share = lambda k, *no: s[k + " | right"] / (s[k + " | right"] + sum(s.get(k + " | " + n, 0) for n in no or ("wrong",)))
        for k, least, of in (("plain, first touch", 250, .94), ("plain, no touch", 600, .97), ("blocked", 410, .97), ("landing", 180, .95), ("free", 200, .98), ("high, first touch", 75, .88), ("high, no touch", 900, .97), ("high, landing", 30, .8), ("plain, landing", 170, .97)):
            self.assertGreater(s[k + " | right"], least, (k, s))
            self.assertGreater(share(k), of, (k, s["late"]))
        self.assertGreater(s["plain, path | same"] / sum(s.get("plain, path | " + n, 0) for n in ("same", "near", "off")), .8, s["late"])
        self.assertGreater(s["not blocked | right"], 10, s)

    def test_a_dash_goes_the_way_it_says(self):
        for f in sorted((PAGE / "data/xmvsf").glob("*.js")):
            text = f.read_text()
            doc = json.loads(text[text.index("(") + 1:text.rindex(")")]) if '"moves":' in text else {"moves": []}
            for m in doc["moves"]:
                for p in m["performed"]:
                    if p.get("harmless") and p["label"] != "straight up":
                        self.assertEqual(p["path"][-1][0] < 0, p["label"] == "forward", (f.stem, m["name"], p["label"]))       # facing left, as everything here

    def test_what_an_armour_leads_to(self):
        """everybody against Juggernaut: what hits next after the armour held, who is hit back, and who is free first when nothing does"""
        s = score(text=GOES_ON.read_text())
        for what, least in (("back", 30), ("again", 30), ("nothing", 130)):
            self.assertGreater(s["next, %s | right" % what], least, s)
        self.assertLess(sum(s.get("next, %s | wrong" % w, 0) for w in ("back", "again", "nothing")), 8, "\n".join(s["late"]))
        self.assertGreater(s["next, free | right"] / (s["next, free | right"] + s.get("next, free | off", 0)), .93, "\n".join(s["late"]))

    def test_whose_moves_have_armour(self):
        """Zangief hit by every attack of Ryu in the middle of every special move: the page's data says who is stunned"""
        rom, seen, others = xmvsf.Rom(load_pack("xmvsf")), {"holds": 0, "stuns": 0}, 0
        for line in (ROOT / "games/xmvsf/sources/armour.txt").read_text().splitlines():
            _, who, move, stance, *_, state, _, n, result, total = line.split("|")
            made = {"6": "Spinning Piledriver", "8": "Siberian Bear Crusher", "10": "Final Atomic Buster"}.get(state.split(":")[1], move)      # begun in a jump, another move can come out
            others += made != move
            damage, own = rom.attack(9, int(n))["armour damage"], made in xmvsf.ARMOURED[int(who)]
            self.assertEqual(result, "holds" if own and damage < xmvsf.ARMOUR[0] else "stuns", line)
            self.assertEqual(int(total), damage if result == "holds" else 0, line)
            seen[result] += 1
        self.assertGreater(min(seen.values()), 100)
        self.assertLess(others, 5)

    def test_what_follows_a_contact(self):
        from tools import xmvsf_contacts as C
        sides, blocks, ends = C.check(xmvsf.CONTACTS.read_text())
        for n, exact, near in sides.values():
            self.assertGreater(exact / n, .94)
            self.assertGreater(near / n, .98)
        self.assertGreater(ends / blocks, .99)
        self.assertLess(max(exact / n for n, exact, _ in C.check(xmvsf.CONTACTS.read_text(), 1)[0].values()), .1)
        self.assertEqual(xmvsf.gets_up(xmvsf.VICTIMS.read_text()), {11: 28, 18: 28})
        self.assertEqual((xmvsf.stuck("36f*4 36*3 0*2", True), xmvsf.stuck("2A*41 8*3 0*7", False), xmvsf.landed("2A^*4 6^*2 8*6 0")), (7, 41, 12))

    def test_every_rule_matters(self):
        usual = {c: score(text=c.read_text()) for c in (CENSUS, WALLS, ARMOUR, GOES_ON, GUARDED)}
        with concurrent.futures.ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
            scores = list(pool.map(lambda r: without(r[1], r[2], r[0]), RULES))
        for (census, old, new, what, least), scored in zip(RULES, scores):
            with self.subTest(old, new=new):
                self.assertGreaterEqual(bad(scored, what) - bad(usual[census], what), least)


if __name__ == "__main__":
    unittest.main()

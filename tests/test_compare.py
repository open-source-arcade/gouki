"""The move comparison (docs/viewer/compare.js) against 3,600 matchups of specials, 1,404 of normals and 675 of dashes and jumps played in the emulator.

    python3 -m unittest tests.test_compare      # PASS = OK. Needs node and a built docs/viewer/data (tools/viewer_build.py); SKIPS by name without

games/vsav/sources/matchup-census.txt, matchup-more-census.txt, normal-matchup-census.txt and movement-matchup-census.txt are what `PROBE_CLASH=1` (the second with PROBE_SEED),
`PROBE_CLASH=normals` and `PROBE_CLASH=moves` of probes/nbneo/special-travel.lua printed: the start
positions and ticks, and the first tick each player was hit. A pass: where the page gives a plain answer, it names the right
winner (or no contact) on the right tick, give or take one, in all matchups but one in 200. Grabs
count as being hit. Where it says it cannot tell (a few moves, named in vsav.py) nothing is claimed, and nothing is scored. Contact before
the later move began is not scored either, right or wrong: that player was crouching through the input, not standing.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.viewer import vsav_travel  # noqa: E402

PAGE = ROOT / "docs/viewer"
PAGE_ID = {"qbee": "q-bee", "leilei": "lei-lei"}
STRENGTH = {"l": "light", "m": "medium", "h": "heavy"}


def questions(census="matchup-census.txt"):
    doc = json.loads((ROOT / "games/vsav/special-anims.json").read_text())["characters"]
    place = {(c.lower().replace("-", ""), m["id"]): k for c, v in doc.items() for k, m in enumerate([m for m in v["moves"] if m["name"]])}
    of = {(r.slug, r.input, r.button): place.get((r.slug, r.move)) for r in vsav_travel.load()[0] if r.where == "ground" and not r.close}
    air = {(r.slug, r.input, r.button, r.leap): r for r in vsav_travel.load()[0] if r.where == "air"}
    opens = {(r.slug, r.input, r.button): r.path[0][2] for r in vsav_travel.load_normals()}
    num = lambda t: None if t == "-" else int(t)

    def side(slug, what, button, record):                   # [character, move, how its label starts], or None: nobody recorded it
        page = PAGE_ID.get(slug, slug)
        if what == "-":
            return [page, None, ""]
        jump = {"jump-up": "jumping straight up", "jump-forward": "jumping forward", **{"super-" + k: "super jump " + v for k, v in (("up", "straight up"), ("forward", "forward"), ("back", "back")) if button != "-"}}.get(what)
        if jump:
            return [page, "jumping-" + button, jump]
        glide = {"dash-forward": ("dash-forward", "from the ground"), "dash-back": ("dash-back", "from the ground"), "leap-up": ("jump", "straight up"),
                 "leap-forward": ("jump", "forward"), "leap-back": ("jump", "back"), "super-up": ("super-jump", "straight up"), "super-forward": ("super-jump", "forward"), "super-back": ("super-jump", "back")}.get(what)
        if glide:
            return [page, *glide]
        if what == "crouch":
            return [page, "crouching-" + button, "crouching"]
        if what == "stand":                                 # near or far: the record it began with says which
            near, far = opens[slug, "near", button], opens[slug, "far", button]
            return [page, "standing-" + button, "any" if near == far else {near: "near", far: "far"}[record]] if record in (near, far) else None
        mode, _, move = what.rpartition("/")
        if mode:                                            # a special in the air: air/236+P, air+up/236+P ...
            r = air.get((slug, move.replace("_", " "), button, mode[4:]))
            return r and [page, place[slug, r.move], r.strength + (", super jump " + {"up": "straight up"}.get(r.leap, r.leap) if r.leap else ", from the air")]
        k = of.get((slug, what.replace("_", " "), button))
        return None if k is None else [page, k, "ES" if "+" in button else STRENGTH.get(button[0], "ES")]
    out = []
    for line in (ROOT / "games/vsav/sources" / census).read_text().splitlines():
        if not line.startswith("clash "):
            continue
        w = line.split()
        kv = dict(x.split("=") for x in w[6:])
        s, h, held = ([num(t) for t in kv.get(k, "-,-").split(",")] for k in ("S", "hit", "grab"))
        h = [min((x for x in both if x is not None), default=None) for both in zip(h, held)]      # held or hit, whichever came first
        if kv["d"] == "-" or s[0] is None or (w[4] != "-" and s[1] is None):
            continue                                        # a move that was hit before it began
        a, b = (side(slug, *x, int(kv[r], 16) if kv[r] != "-" else None) for slug, x, r in ((w[1], w[2:4], "a"), ("morrigan", w[4:6], "b")))
        if a and b:
            out.append({"a": a, "b": b, "apart": int(kv["d"]), "start": s[1], "hit": h, "up": int(kv["h"]), "cam": [int(x) for x in kv["cam"].split(",")], "free": [num(t) for t in kv["free"].split(",")] if "free" in kv else None, "walls": [num(t) for t in kv["wall"].split(",")] if "wall" in kv else None, "line": line})
    return out


def score(page=PAGE, census="matchup-census.txt"):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(page)], input=json.dumps(questions(census)), capture_output=True, text=True, check=True, timeout=60)
    return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("node"), "no node here")
@unittest.skipUnless((PAGE / "data/vsav/morrigan.js").exists(), "docs/viewer/data is not built")
class TestCompare(unittest.TestCase):
    def share(self, s, kind):
        n = {k: s.get("%s | %s" % (kind, k), 0) for k in ("right", "late", "wrong")}
        return n["right"] / sum(n.values()), sum(n.values())

    def test_the_game_agrees(self):
        s = score()
        for kind in ("still", "both move"):
            share, n = self.share(s, kind)
            self.assertGreater(n, 200, s)
            self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))
            self.assertFalse(any(k.startswith("doubt") for k in s), "a plain answer to every one of them")

    def test_the_game_agrees_on_matchups_nothing_was_fitted_to(self):
        s = score(census="matchup-more-census.txt")
        share, n = self.share(s, "both move")
        self.assertGreater(n, 1400, s)
        self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))

    def test_the_game_agrees_on_normals(self):
        s = score(census="normal-matchup-census.txt")
        for kind in ("still", "both move"):
            share, n = self.share(s, kind)
            self.assertGreater(n, 500, s)
            self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))

    def test_when_each_side_is_free_again(self):
        """the strips after the contact, against the same matchups played on until both could act: exact to the tick, whoever is hit, standing or in a move."""
        s = score(census="normal-matchup-census.txt")
        for who in ("Morrigan standing", "Morrigan in a move", "the others in a move"):
            right, off = (s.get("free, %s | %s" % (who, k), 0) for k in ("right", "off"))
            self.assertGreater(right, 150, who)
            self.assertGreaterEqual(right / (right + off), .96, "\n".join(s["late"]))
        self.assertLessEqual(len(s["late"]), 14, "\n".join(s["late"]))

    def test_when_each_side_is_free_after_a_special(self):
        """the same for the special moves. On a standing opponent exact every time, projectiles at distances nobody measured included. Hit in the middle of a
        move, a move with several hits can land more or fewer of them: about four in five are exact, and the page says so."""
        still = moving = right = 0
        for census in ("matchup-census.txt", "matchup-more-census.txt"):
            s = score(census=census)
            self.assertEqual(s.get("free, Morrigan standing | off", 0), 0, "\n".join(s["late"]))
            still += s.get("free, Morrigan standing | right", 0)
            for who in ("Morrigan in a move", "the others in a move"):
                right += s.get("free, %s | right" % who, 0)
                moving += s.get("free, %s | right" % who, 0) + s.get("free, %s | off" % who, 0)
        self.assertGreater(still, 250)
        self.assertGreater(moving, 700)
        self.assertGreater(right / moving, .8)

    def test_the_walls_of_the_stage(self):
        """matchups that start at a wall or 30 pixels from it: at most 10 of some 2,700 go wrong. Without the walls more than 100 do, without the push a cornered
        character cannot give way to, more than 10."""
        s = score(census="wall-matchup-census.txt")
        self.assertGreater(s["both move | right"], 1850)
        self.assertGreater(s["still | right"], 790)
        self.assertLessEqual(len(s["wrong"]), 10, "\n".join(s["wrong"]))
        self.assertGreater(s["free, Morrigan standing | right"], 480)
        self.assertLessEqual(s.get("free, Morrigan standing | off", 0), 3)
        for old, new, least in (("const walls = from && from.walls,", "const walls = null,", 100), ("if (held[0] || held[1])", "if (false)", 11)):
            with tempfile.TemporaryDirectory() as t:
                text = (PAGE / "compare.js").read_text()
                self.assertEqual(text.count(old), 1)
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                self.assertGreaterEqual(len(score(t, "wall-matchup-census.txt")["wrong"]), least, old)

    def test_the_free_ticks_can_fail(self):
        for old, new in (("(o.ch.lasts || {})[p] ?? n", "n"), ("e[0] === moved(q, r.tick - q.start) + 1", "e[0] <= r.tick - q.start + 1")):
            with tempfile.TemporaryDirectory() as t:
                text = (PAGE / "compare.js").read_text()
                self.assertEqual(text.count(old), 1)
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                self.assertGreater(len(score(t, "normal-matchup-census.txt")["late"]), 20, old)

    def test_the_game_agrees_on_dashes_and_jumps(self):
        s = score(census="movement-matchup-census.txt")
        share, n = self.share(s, "both move")
        self.assertGreater(n, 600, s)
        self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))

    def test_the_game_agrees_on_the_super_jump(self):
        """Lilith's super jump and the attacks out of it. Whoever she jumps over turns round before attacking: without that more than 25 more go wrong, and as many as 4 more when the turn takes no time."""
        census = "super-jump-matchup-census.txt"
        s = score(census=census)
        self.assertGreater(s["still | right"], 110)
        share, n = self.share(s, "both move")
        self.assertGreater(n, 650, s)
        self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))
        for old, new, least in (("q.right = !q.right; for", "for", 25), ("const TURNS = 4;", "const TURNS = 1;", 4)):
            with tempfile.TemporaryDirectory() as t:
                text = (PAGE / "compare.js").read_text()
                self.assertEqual(text.count(old), 1)
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                self.assertGreaterEqual(len(score(t, census)["wrong"]) - len(s["wrong"]), least, old)

    def test_the_game_agrees_on_her_specials_in_the_air(self):
        """out of a plain jump and out of the super jump, 1,224 matchups. Few touch: from the recorded height most of them pass over."""
        s = score(census="air-special-matchup-census.txt")
        self.assertEqual(s["still | right"] + s["both move | right"], 1222, s["wrong"])
        self.assertEqual(len(s["wrong"]), 2)
        touch = [q for q in questions("air-special-matchup-census.txt") if q["hit"] != [None, None]]
        self.assertGreaterEqual(len(touch), 50)
        real = questions                                         # it can fail: her 12 pixels lower at the start
        try:
            globals()["questions"] = lambda census: [{**q, "up": q["up"] - 12} for q in real(census)]
            self.assertGreater(len(score(census="air-special-matchup-census.txt")["wrong"]), 20)
        finally:
            globals()["questions"] = real

    def test_without_the_camera_the_screen_moves_go_wrong(self):
        """Q-Bee's 214+K and 623+PP go by the edges of the screen: every one of their matchups is right, and is not when the camera is ignored."""
        with tempfile.TemporaryDirectory() as t:
            text = (PAGE / "compare.js").read_text()
            old = "if (!screen || !s.some("
            self.assertEqual(text.count(old), 1)
            Path(t, "compare.js").write_text(text.replace(old, "if (true || !s.some("))
            Path(t, "data").symlink_to(PAGE / "data")
            hers = lambda s: [w for w in s["wrong"] if w.startswith("clash qbee")]
            self.assertEqual(hers(score()), [])
            self.assertGreater(len(hers(score(t))), 5)

    def test_every_rule_is_needed(self):
        """without any one of them matchups go wrong that are right with it. (No matchup here depends on two more: that a wall ends a
        projectile, and that a strong one gets past a weaker eraser or wall, both read from the ROM only, 0x01A728..0x01AC00. Nor on the flight of Morrigan's
        63214+K across the screen [ROM 0x03A7D2], whose positions were compared with the game's tick by tick, within a pixel.)"""
        some, more, moves, normals = ("%smatchup%s-census.txt" % w for w in (("", ""), ("", "-more"), ("movement-", ""), ("normal-", "")))
        rules = {"bodies push each other": ("      press(s, t, cam, screen);\n", "", moves),
                 "swords erase projectiles": ('if (x.as === "eraser") {', 'if (x.as === "eraser") { return;', some),
                 "two soul fists push each other": ('if (a.as === "push" && b.as === "push") {', 'if (a.as === "push" && b.as === "push") { return;', more),
                 "one that stopped speeds up again": ("v = Math.min(full, v + .5)", "v = 0", more),
                 "projectiles end each other": ("    const ends = [", "    return; const ends = [", more),
                 "Anakaris swallows them": ('if (x.as === "swallow") {', 'if (x.as === "swallow") { return;', some),
                 "a gong sends them back": ('if (x.as === "mirror") {', 'if (x.as === "mirror") { return;', more),
                 "grabs": ("if (!run || !run.grabs) return null;", "return null;", some),
                 "only some grabs reach into the air": ("who.y < 0 && !g.air", "false", more),
                 "a move can hold the camera": ("c => c[2]", "c => 9", more),
                 "the edge ends a swing": ("if (q.run.swings) drop(q, n);", "", some),
                 "a jump normal follows the jump": ("if (q.run && q.run.arc) jump(q);", "", normals),
                 "a projectile flies on when the screen moves": ("    if (by) for", "    if (false) for", moves),
                 "a new projectile waits a tick": ("fresh: !!(q[5] || q[7])", "fresh: false", moves)}
        text = (PAGE / "compare.js").read_text()
        def without(rule):
            old, new, census = rule
            self.assertEqual(text.count(old), 1, old)
            with tempfile.TemporaryDirectory() as t:
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                return len(score(t, census)["wrong"])
        with ThreadPoolExecutor(4) as pool:                 # each is a node process of its own
            sets = (some, more, moves, normals)
            good = dict(zip(sets, pool.map(lambda c: len(score(census=c)["wrong"]), sets)))
            for (name, rule), wrong in zip(rules.items(), pool.map(without, rules.values())):
                with self.subTest(name):
                    self.assertGreater(wrong, good[rule[2]])

    def test_the_score_can_fail(self):
        for old, new in (("<= a[2] + b[2]", "<= a[2] + b[2] + 12"), ("if (now[j][0].safe) return;", "")):
            with tempfile.TemporaryDirectory() as t:
                text = (PAGE / "compare.js").read_text()
                self.assertEqual(text.count(old), 1)
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                s, good = score(t), score()
                self.assertGreater(len(s["wrong"]), len(good["wrong"]), old)


if __name__ == "__main__":
    unittest.main()

"""The move comparison (docs/viewer/compare.js) against X-Men vs. Street Fighter matchups played in the emulator.

    python3 -m unittest tests.test_xmvsf_compare      # PASS = OK. Needs node and a built docs/viewer/data (tools/viewer_build.py --game xmvsf); SKIPS by name without

games/xmvsf/sources/matchups.txt is what probes/nbneo/xmvsf-matchups.lua printed: 18 characters against Ryu, moves, distances and times at
random, with the projectiles against each other a second time; wall-matchups.txt with PROBE_WALLS=1. The rules were read in the game's code. 1,080 of
the matchups (seed 77) were played after they were written, and came out right as often as the rest, 99 in 100.
"""
import json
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
CENSUS, WALLS = (ROOT / "games/xmvsf/sources" / n for n in ("matchups.txt", "wall-matchups.txt"))


def questions(text):
    names, both = load_pack("xmvsf").get("viewer.characters"), {}
    for line in (ROOT / "games/xmvsf/sources/move-names.txt").read_text().splitlines():
        if line[:1].isdigit():
            who, name, _, where = line.split("|")[:4]
            both[int(who), name] = where == "both"
    both.update({(18, n): b for (who, n), b in list(both.items()) if who == 11})
    close = xmvsf.near(xmvsf.NEAR.read_text())
    num = lambda t: None if t == "-" else int(t)
    out = []
    for line in text.splitlines():
        _, who, *w = line.split("|")
        kv = {k: [num(v) for v in vs.split(",")] for k, vs in (x.split("=") for x in w[6:-1])}
        s, x, y, hit = (kv[k] for k in ("S", "x", "y", "hit"))
        still = w[3] == "Standing still"
        if s[0] is None or (s[1] is None and not still):
            continue                                    # hit before it began

        def side(number, name, stance, button):
            if (number, name, button) in close and x[1] - x[0] <= close[number, name, button][0]:
                return [slug(names[number]), slug("%s %s" % (name, button)), {"Standing": "up close", "Crouching": "crouching, up", "Jumping": "from a jump straight up, up"}[name]]
            if name in ("Standing", "Crouching", "Jumping"):
                return [slug(names[number]), slug("%s %s" % (name, button)), {"Standing": "at a", "Crouching": "crouching", "Jumping": "from"}[name]]
            return [slug(names[number]), slug(name), xmvsf.version(stance, button, both[number, name])]
        t = s[0] - 1
        start = 0 if still else s[1] - t
        out.append({"a": side(int(who), *w[:3]), "b": [slug(names[9]), None, ""] if still else side(9, *w[3:6]), "apart": x[1] - x[0], "start": start, "at": 1 if still else min(1, start),
                    "hit": [None if h is None else h - t for h in hit], "up": y[0], "upb": y[1], "cam": [kv["cam"][0] - x[0], 0], "walls": [-x[0], 768 - x[0]], "line": line,
                    "before": None if w[-1] == "before=-" else [int(v) - x[0] for v in w[-1][7:].split(",")]})
    return out


def score(page=PAGE, text=None):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(page), "xmvsf"], input=json.dumps(questions(text or CENSUS.read_text())), capture_output=True, text=True, check=True, timeout=60)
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
         (WALLS, "const walls = from && from.walls,", "const walls = null,", "screens", 50))
WORSE = {"answers": ("still | wrong", "still | late", "both move | wrong", "both move | late"), "places": ("place | near", "place | off"), "screens": ("screen | near", "screen | off")}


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
    def agrees(self, census, least):
        s = score(text=census.read_text())
        right = s["still | right"] + s["both move | right"]
        self.assertGreater(right, least, s)
        self.assertGreaterEqual(right / (right + bad(s)), .99, "\n".join(s["wrong"]))
        self.assertLess(sum(n for k, n in s.items() if k.startswith("doubt")), .2 * right, "a plain answer to most")
        self.assertNotIn("not recorded", s)

    def test_the_game_agrees(self):
        self.agrees(CENSUS, 1700)

    def test_the_game_agrees_at_the_walls(self):
        self.agrees(WALLS, 600)

    def test_both_stand_where_the_game_has_them(self):
        """on the tick before the contact: nine in ten to the pixel, 49 in 50 within two, the screen as well"""
        for census in (CENSUS, WALLS):
            s = score(text=census.read_text())
            for what in ("place", "screen"):
                same, near, off = (s.get("%s | %s" % (what, k), 0) for k in ("same", "near", "off"))
                self.assertGreater(same, 180)
                self.assertGreater(same / (same + near + off), .8, "\n".join(s["late"]))
                self.assertGreater((same + near) / (same + near + off), .97, "\n".join(s["late"]))

    def test_every_rule_matters(self):
        usual = {c: score(text=c.read_text()) for c in (CENSUS, WALLS)}
        for census, old, new, what, least in RULES:
            with self.subTest(old, new=new):
                self.assertGreaterEqual(bad(without(old, new, census), what) - bad(usual[census], what), least)


if __name__ == "__main__":
    unittest.main()

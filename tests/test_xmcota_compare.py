"""The move comparison (docs/viewer/compare.js) against X-Men: Children of the Atom matchups played in the emulator.

    python3 -m unittest tests.test_xmcota_compare      # PASS = OK. Needs node and a built docs/viewer/data (tools/viewer_build.py --game xmcota); SKIPS by name without

games/xmcota/sources/matchups.txt is what probes/nbneo/xmcota-matchups.lua printed: 13 fighters against Psylocke, moves, distances and times at random.
new-matchups.txt is another seed, played after the rules were settled; wall-matchups.txt is with PROBE_WALLS=1.
jump-matchups.txt is jumping attacks straight up late, forward and back, early and late: two sets, the second played after the versions were in.
near-matchups.txt is Akuma's standing attacks, of which most are another one up close, at 41 to 120 pixels.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import slug, xmcota, xmvsf  # noqa: E402
from tools.xmcota_travel import CLOSE as UP_CLOSE  # noqa: E402

PAGE = ROOT / "docs/viewer"
CENSUS, NEW, WALLS, CLOSE, JUMPS = (ROOT / "games/xmcota/sources" / n for n in ("matchups.txt", "new-matchups.txt", "wall-matchups.txt", "near-matchups.txt", "jump-matchups.txt"))


def labels():
    """{(fighter, move, ground or air, button): the page's name of that version}, without those made with two motions: a matchup does not say which"""
    out, twice = {}, set()
    pages = {}
    names = load_pack("xmcota").get("viewer.characters")
    for n, name in enumerate(names):
        text = (PAGE / "data/xmcota" / (slug(name) + ".js")).read_text()
        pages[n] = {m["name"]: [p["label"] for p in m["performed"]] for m in json.loads(text[text.index("(") + 1:text.rindex(")")])["moves"]}
    for (who, move), runs in xmcota.travels(xmcota.TRAVEL.read_text()).items():
        if move in xmcota.NORMALS:
            near = {b: "at a distance" for w, m, b in xmvsf.near(xmcota.NEAR.read_text()) if (w, m) == (who, move)}
            out.update({(who, move, r[0], r[1]): ("%s %s" % (move, r[1]), near.get(r[1], xmcota.NORMALS[move])) for r in runs})
            continue
        for r, label in zip(sorted(runs, key=lambda r: (r[0] != "ground", "LMH".find(r[1][0]), r[1])), pages[who][move]):
            key = who, move, r[0], r[1]
            if key in out:
                twice.add(key)
            out[key] = move, label
    for (who, move), runs in xmcota.travels(xmcota.JUMPING.read_text()).items():
        out.update({(who, move, r[0], r[1]): ("Jumping " + r[1], xmvsf.JUMPS[move]) for r in runs})
    return {k: v for k, v in out.items() if k not in twice}


def questions(text):
    names, label, out = load_pack("xmcota").get("viewer.characters"), labels(), []
    close = xmvsf.near(xmcota.NEAR.read_text())
    num = lambda t: None if t == "-" else int(t)
    for line in text.splitlines():
        _, who, *w = line.split("|")
        who, other = map(int, who.split("/"))
        kv = {k: v.split(",") for k, v in (x.split("=") for x in w[6:])}
        s, x, y, hit = ([num(v) for v in kv[k]] for k in ("S", "x", "y", "hit"))
        still = w[3] == "Standing still"
        if s[0] is None or s[1] is None and not still or x[1] <= x[0] or any(w[3 * i + 1] == "air" and not y[i] for i in (0, 1)) or kv["how"][0] in ("block", "throw"):
            continue                                    # hit before it began, jumped over the other one, held away while it was touched, or a throw, which the page does not play
        a, b = label.get((who, *w[:3])), None if still else label.get((other, *w[3:6]))
        if a is None or b is None and not still:
            continue
        came = None
        if "came" in kv and (who, w[0], w[2]) in close:                       # which of the two attacks of this button it was
            came = kv["came"][0] in UP_CLOSE.values()
            a = a[0], "up close" if came else "at a distance"
        t = s[0] - 1
        start = 0 if still else s[1] - t
        out.append({"a": [slug(names[who]), slug(a[0]), a[1]], "b": [slug(names[other]), None, ""] if still else [slug(names[other]), slug(b[0]), b[1]], "apart": x[1] - x[0], "start": start,
                    "at": 1 if still else min(1, start), "hit": [None if h is None else h - t for h in hit], "up": y[0], "upb": y[1], "cam": [int(kv["cam"][0]) - x[0], 0], "walls": [64 - x[0], 832 - x[0]], "line": line, "free": None, "close": came,
                    "before": None if kv["before"] == ["-"] else [int(v) - x[0] for v in kv["before"]]})
    return out


def score(page=PAGE, text=None):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(page), "xmcota"], input=json.dumps(questions(text or CENSUS.read_text())), capture_output=True, text=True, check=True, timeout=90)
    return json.loads(r.stdout)


def play(qs):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(PAGE), "xmcota"], input=json.dumps(qs), capture_output=True, text=True, check=True, timeout=90)
    return json.loads(r.stdout)


def touches():
    """every contact with the standing Psylocke in contacts.txt, as a question: does the page have it on the same tick?"""
    names, label, out = load_pack("xmcota").get("viewer.characters"), labels(), []
    runs = {(who, move, r[0], r[1]): r for (who, move), rs in xmcota.travels(xmcota.TRAVEL.read_text() + xmcota.JUMPING.read_text()).items() for r in rs}
    for (who, move, stance, button, how), seen in xmcota.contacts(xmcota.CONTACTS.read_text()).contacts.items():
        key = who, move, stance, button
        if how == "hit" and key in label and runs[key][4]:
            for at, ds, _, _ in seen:
                out += [{"a": [slug(names[who]), slug(label[key][0]), label[key][1]], "b": ["psylocke", None, ""], "apart": d, "start": 0, "at": 1, "hit": [None, at - 1], "up": 0 if stance == "ground" else -runs[key][5][0][1], "upb": 0,
                         "cam": [d // 2 - 192, 0], "walls": [-300, 468], "line": "%s|%d" % (key, d), "free": None, "before": None} for d in ds]
    return out


# (the rule as compare.js has it, without it, what gets worse, by at least how many), on all three files
RULES = (("edge = screen && screen.strict ? 1 : 0;", "edge = 0;", "answers", 5),
         ("if (k.push) return part(s, was, o, a, b, deep, cam, k);", "", "places", 3),
         ("left = k.odd ? all >> 1 : half", "left = half", "places", 3),
         ("if (k.ease) {", "if (false) {", "screens", 50))
WORSE = {"answers": ("still | wrong", "still | late", "both move | wrong", "both move | late"), "places": ("place | near", "place | off"), "screens": ("screen | near", "screen | off")}
bad = lambda s, what="answers": sum(s.get(k, 0) for k in WORSE[what])


@unittest.skipUnless(shutil.which("node"), "no node here")
@unittest.skipUnless((PAGE / "data/xmcota/storm.js").exists(), "docs/viewer/data is not built")
class TestCompare(unittest.TestCase):
    def agrees(self, census, least, share):
        s = score(text=census.read_text())
        right = s["still | right"] + s["both move | right"]
        self.assertGreater(right, least, s)
        self.assertGreater(right / (right + bad(s)), share, "\n".join(s["wrong"]))
        self.assertLess(sum(n for k, n in s.items() if k.startswith("doubt")), .25 * right, "a plain answer to most")
        return s

    def test_the_game_agrees(self):
        s = self.agrees(CENSUS, 1200, .985)
        for what in ("place", "screen"):                    # on the tick before the contact: to the pixel nine times in ten
            same, near, off = (s.get("%s | %s" % (what, k), 0) for k in ("same", "near", "off"))
            self.assertGreater(same / (same + near + off), .88, "\n".join(s["late"]))

    def test_the_game_agrees_on_matchups_played_after_the_rules(self):
        self.agrees(NEW, 1200, .985)

    def test_the_game_agrees_at_the_walls(self):
        self.agrees(WALLS, 270, .97)

    def test_jumping_attacks_from_every_jump(self):
        self.agrees(JUMPS, 1400, .985)
        # the control: the forward ones answered with the version straight up
        self.assertGreater(bad(score(text=JUMPS.read_text().replace("|Jumping forward", "|Jumping"))), 60)

    def test_attacks_up_close(self):
        """the hits, and which of a button's two attacks the page says comes out there: it goes by the edge of the other one's body, which moves"""
        s = self.agrees(CLOSE, 300, .985)
        self.assertGreater(s["version | right"], 250, s)              # the others: she was in a jump or a special move, whose exact pose on that tick the page does not have
        self.assertLess(s.get("version | wrong", 0), .03 * s["version | right"], "\n".join(s["late"]))
        text = (PAGE / "compare.js").read_text()
        with tempfile.TemporaryDirectory() as t:                # the control: from middle to middle
            old = "(h[0] - a.x) * way - h[2]"
            self.assertEqual(text.count(old), 1)
            (Path(t) / "compare.js").write_text(text.replace(old, "(h[0] - a.x) * way"))
            (Path(t) / "data").symlink_to(PAGE / "data")
            self.assertGreater(score(t, CLOSE.read_text()).get("version | wrong", 0), 50)

    def test_every_recorded_contact_is_on_the_tick_of_the_page(self):
        qs = touches()
        s = play(qs)
        right = s["still | right"]
        self.assertGreater(right, 1500, {k: v for k, v in s.items() if " | " in k})
        self.assertGreater(right / (right + s.get("still | wrong", 0) + s.get("still | late", 0)), .97, "\n".join(s["wrong"]))
        self.assertLess(play([dict(q, hit=[None, q["hit"][1] + 3]) for q in qs[::5]]).get("still | right", 0), 10)         # the control

    def test_juggernauts_armour(self):
        """does the hit stun? The recording says: it took health and nothing else, or it stunned. One hit alone never reaches the limit"""
        lines = [l for c in (CENSUS, NEW) for l in c.read_text().splitlines() if l.startswith("clash|10/") and ("how=armour" in l or "how=hit" in l) and re.search(r"\|hit=\d+,-\|", l)]
        qs = [dict(q, stunned=["how=hit" in q["line"]] * 2) for q in questions("\n".join(lines))]
        s = play(qs)
        self.assertGreater(s["armour, holds | right"], 15, s)
        self.assertEqual(s.get("armour, holds | wrong", 0) + s.get("armour, goes through | wrong", 0), 0, s["late"])

    def test_every_rule_matters(self):
        every = "".join(c.read_text() for c in (CENSUS, NEW, WALLS))
        usual = score(text=every)
        text = (PAGE / "compare.js").read_text()
        for old, new, what, least in RULES:
            with self.subTest(old), tempfile.TemporaryDirectory() as t:
                self.assertEqual(text.count(old), 1)
                (Path(t) / "compare.js").write_text(text.replace(old, new))
                (Path(t) / "data").symlink_to(PAGE / "data")
                self.assertGreaterEqual(bad(score(t, every), what) - bad(usual, what), least)


if __name__ == "__main__":
    unittest.main()

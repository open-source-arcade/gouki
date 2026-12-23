"""The move comparison (docs/viewer/compare.js) against 1,239 matchups of specials, 1,404 of normals and 675 of dashes and jumps played in the emulator.

    python3 -m unittest tests.test_compare      # PASS = OK. Needs node and a built docs/viewer/data (tools/viewer_build.py); SKIPS by name without

games/vsav/sources/matchup-census.txt, normal-matchup-census.txt and movement-matchup-census.txt are what `PROBE_CLASH=1`,
`PROBE_CLASH=normals` and `PROBE_CLASH=moves` of probes/nbneo/special-travel.lua printed: the start
positions and ticks, and the first tick each player was hit. A pass: where the page gives a plain answer, it names the right
winner (or no contact) on the right tick, give or take one, in all matchups but one in 200. Where it says it cannot tell
(grabs, projectiles that met) nothing is claimed, and nothing is scored. Contact before
the later move began is not scored either, right or wrong: that player was crouching through the input, not standing.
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
from cps2.viewer import vsav_travel  # noqa: E402

PAGE = ROOT / "docs/viewer"
PAGE_ID = {"qbee": "q-bee", "leilei": "lei-lei"}
STRENGTH = {"l": "light", "m": "medium", "h": "heavy"}


def questions(census="matchup-census.txt"):
    doc = json.loads((ROOT / "games/vsav/special-anims.json").read_text())["characters"]
    place = {(c.lower().replace("-", ""), m["id"]): k for c, v in doc.items() for k, m in enumerate([m for m in v["moves"] if m["name"]])}
    of = {(r.slug, r.input, r.button): place.get((r.slug, r.move)) for r in vsav_travel.load()[0] if r.where == "ground" and not r.close}
    opens = {(r.slug, r.input, r.button): r.path[0][2] for r in vsav_travel.load_normals()}
    num = lambda t: None if t == "-" else int(t)

    def side(slug, what, button, record):                   # [character, move, how its label starts], or None: nobody recorded it
        page = PAGE_ID.get(slug, slug)
        if what == "-":
            return [page, None, ""]
        jump = {"jump-up": "jumping straight up", "jump-forward": "jumping forward"}.get(what)
        if jump:
            return [page, "jumping-" + button, jump]
        glide = {"dash-forward": ("dash-forward", "from the ground"), "dash-back": ("dash-back", "from the ground"), "leap-up": ("jump", "straight up"),
                 "leap-forward": ("jump", "forward"), "leap-back": ("jump", "back")}.get(what)
        if glide:
            return [page, *glide]
        if what == "crouch":
            return [page, "crouching-" + button, "crouching"]
        if what == "stand":                                 # near or far: the record it began with says which
            near, far = opens[slug, "near", button], opens[slug, "far", button]
            return [page, "standing-" + button, "any" if near == far else {near: "near", far: "far"}[record]] if record in (near, far) else None
        k = of.get((slug, what.replace("_", " "), button))
        return None if k is None else [page, k, "ES" if "+" in button else STRENGTH.get(button[0], "ES")]
    out = []
    for line in (ROOT / "games/vsav/sources" / census).read_text().splitlines():
        if not line.startswith("clash "):
            continue
        w = line.split()
        kv = dict(x.split("=") for x in w[6:])
        s, h = [num(t) for t in kv["S"].split(",")], [num(t) for t in kv["hit"].split(",")]
        if kv["d"] == "-" or s[0] is None or (w[4] != "-" and s[1] is None):
            continue                                        # a move that was hit before it began
        a, b = (side(slug, *x, int(kv[r], 16) if kv[r] != "-" else None) for slug, x, r in ((w[1], w[2:4], "a"), ("morrigan", w[4:6], "b")))
        if a and b:
            out.append({"a": a, "b": b, "apart": int(kv["d"]), "start": s[1], "hit": h, "up": int(kv["h"]), "cam": [int(x) for x in kv["cam"].split(",")], "line": line})
    return out


def score(page=PAGE, census="matchup-census.txt"):
    r = subprocess.run(["node", str(ROOT / "tests/compare_score.js"), str(page)], input=json.dumps(questions(census)), capture_output=True, text=True, check=True)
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

    def test_the_game_agrees_on_normals(self):
        s = score(census="normal-matchup-census.txt")
        for kind in ("still", "both move"):
            share, n = self.share(s, kind)
            self.assertGreater(n, 500, s)
            self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))

    def test_the_game_agrees_on_dashes_and_jumps(self):
        s = score(census="movement-matchup-census.txt")
        share, n = self.share(s, "both move")
        self.assertGreater(n, 600, s)
        self.assertGreaterEqual(share, .995, "\n".join(s["wrong"]))

    def test_without_the_camera_the_screen_moves_go_wrong(self):
        """Q-Bee's 214+K and 623+PP go by the edges of the screen: every one of their matchups is right, and is not when the camera is ignored."""
        with tempfile.TemporaryDirectory() as t:
            text = (PAGE / "compare.js").read_text()
            old = "if (!screen ||"
            self.assertEqual(text.count(old), 1)
            Path(t, "compare.js").write_text(text.replace(old, "if (true ||"))
            Path(t, "data").symlink_to(PAGE / "data")
            hers = lambda s: [w for w in s["wrong"] if w.startswith("clash qbee")]
            self.assertEqual(hers(score()), [])
            self.assertGreater(len(hers(score(t))), 5)

    def test_every_rule_is_needed(self):
        """without any one of them matchups go wrong that are right with it. (That a strong projectile survives a weaker eraser is
        read from the ROM only, 0x01AB20: no matchup here depends on it.)"""
        rules = {"bodies push each other": ("      press(s, t);\n", "", "movement-matchup-census.txt"),
                 "swords erase projectiles": ('if (is(i, p, "erasers")', 'if (false && is(i, p, "erasers")', "matchup-census.txt"),
                 "a jump normal follows the jump": ("if (q.run && q.run.arc) jump(q);", "", "normal-matchup-census.txt"),
                 "a projectile flies on when the screen moves": ("    if (by) for", "    if (false) for", "movement-matchup-census.txt"),
                 "a new projectile waits a tick": ("fresh: n + 1 === first &&", "fresh: false &&", "movement-matchup-census.txt")}
        text = (PAGE / "compare.js").read_text()
        for name, (old, new, census) in rules.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                self.assertEqual(text.count(old), 1)
                Path(t, "compare.js").write_text(text.replace(old, new))
                Path(t, "data").symlink_to(PAGE / "data")
                self.assertGreater(len(score(t, census)["wrong"]), len(score(census=census)["wrong"]))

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

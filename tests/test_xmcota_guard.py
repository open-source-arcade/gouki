"""The Guarding page of X-Men: Children of the Atom: the game's rules hold in every recorded exchange, and what the page says agrees with the recording.
python3 -m unittest tests.test_xmcota_guard          Needs docs/viewer/data (python3 tools/viewer_build.py --game xmcota)."""
import collections
import functools
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from cps2.viewer import xmcota, xmcota_guard

ROOT = Path(__file__).resolve().parents[1]
PAGE, DATA = ROOT / "docs" / "viewer", ROOT / "docs" / "viewer" / "data" / "xmcota"
ES = xmcota_guard.exchanges()[0]
code = xmcota_guard._code


def normal(e):
    return e.move is None


def blocked(e):
    return e.met[0][1:] == ("d", "block")


@functools.cache
def told(page=PAGE):
    run = subprocess.run(["node", str(ROOT / "tests" / "guard_story.js"), str(page), str(DATA)], capture_output=True, text=True)
    if run.returncode:
        raise AssertionError(run.stderr[-800:])
    return json.loads(run.stdout)["rows"]


def after_guard(e):
    """(the first tick the other one is no longer stuck in the first run of blocks, its words there)"""
    w = e.sides[1]["w"]
    k = e.at
    while k < len(w) and "g" in w[k]:
        k += 1
    return k, w


def wrong(rows):
    """claims of the sentences that the contacts or words do not bear out"""
    by = {}
    ids = [c["id"] for c in GAME["characters"] if c["section"] == "Characters"]
    for e in ES:
        by.setdefault((ids[e.attacker], ids[e.defender], e.stance, e.button if normal(e) else None, e.act, e.again, e.corner, e.at, tuple(e.met)), e)
    out = []
    for r in rows:
        pair = (r["id"], "psylocke") if r["attacks"] else ("psylocke", r["id"])
        e = by[(*pair, r["stance"], None if r.get("name") else r["button"], r["act"], bool(r["again"]), bool(r["corner"]), r["at"], tuple(tuple(m) for m in r["met"]))]
        say, words = r["say"], [s["w"] for s in e.sides]
        key = "%s %s %s %s %s %d %d: " % (*pair, r["stance"], r["button"], r["act"], r["again"], r["corner"])
        if re.search("push block|guard cancel|clock", say + " ".join(s["text"] for s in r["steps"]), re.I):
            out.append(key + "something this game does not have")
        if "armour holds" in say and "armour" not in {m[2] for m in e.met} or "hits anyway" in say and e.met[0][2] not in ("hit", "armour") or " grabs" in say.split(".")[0] and "grab" not in {m[2] for m in e.met}:
            out.append(key + "it was blocked")
        if say.startswith("DEF blocks") and e.met[0][2] != "block":
            out.append(key + "it was not blocked")
        if "could do nothing about it" in say:
            hit = next(t for t, who, _ in e.met if who == "a")
            last = [k for k in range(hit) if 0x20 <= code(words[0][k]) < 0x800 or "^" in words[0][k]]
            if not last or last[-1] + 3 < hit:
                out.append(key + "the attacker was free")
        m = re.search(r"There is a gap of (\d+) ticks?", say)
        if m or "There is no gap" in say:
            thaw = next(k for k in range(e.at, len(words[1])) if "f" not in words[1][k])
            second = next((t for t, who, _ in e.met if who == "d" and t > thaw), len(words[1]))
            free = sum("g" not in w and not 0x20 <= code(w) < 0x800 for w in words[1][e.at:second - 1])
            if (int(m[1]) if m else 0) != free:
                out.append(key + say + " free %d" % free)
        for s in r["steps"]:
            if not 1 <= s["from"] <= s["to"] <= r["length"] or re.search(r"NaN|undefined|null|-\d", s["text"]):
                out.append(key + repr(s))
    return out


class LazyGame(dict):
    def __missing__(self, key):
        text = (DATA / "game.js").read_text()
        self.update(json.loads(text[text.index("(") + 1:text.rindex(")")]))
        return self[key]


GAME = LazyGame()


class TestGuard(unittest.TestCase):
    def test_the_recording_is_whole(self):
        pairs = {(e.attacker, e.defender) for e in ES}
        self.assertEqual(pairs, {(n, 1) for n in range(13)} | {(1, n) for n in range(13)})
        n = collections.Counter((e.stance, e.act) for e in ES if normal(e) and not e.again and not e.corner)
        for stance in ("stand", "crouch"):
            some = {(e.attacker, e.defender, e.button) for e in ES if e.stance == stance and e.act in ("crouch", "stand") and not e.corner}
            self.assertGreaterEqual(len(some), 25 * 6 - 5, stance)       # what is missing passes over or falls short
        self.assertGreater(n["jump", "stand"], 130)
        self.assertEqual({(e.attacker, e.defender) for e in ES if e.met[0][2] == "armour"}, {(1, 10)})      # only Juggernaut has it
        self.assertEqual({e.attacker for e in ES if e.move and e.move[0] == "Throw"}, set(range(13)))

    def test_every_picture_is_known(self):
        art = {f[3] for c in GAME["characters"] if c["section"] != "Characters" for f in frames(c["id"])}
        own = [{f[3] for f in frames(c["id"])} for c in GAME["characters"] if c["section"] == "Characters"]
        lost = collections.Counter()
        for e in ES:
            for who, s in zip((e.attacker, e.defender), e.sides):
                lost.update(("side", who, q) for q, _ in s["r"] if q not in own[who])
            for *_, r in e.loose:
                lost.update(("spark", q) for q, _ in r if q not in art | own[e.attacker] | own[e.defender])
        self.assertEqual(lost, {})

    def test_a_block_ends_12_ticks_after_its_freeze(self):
        n = collections.Counter()
        for e in ES:
            if blocked(e) and normal(e) and not e.again and e.act in ("crouch", "stand"):
                k, w = after_guard(e)
                run = 0
                while "f" not in w[k - 1 - run]:
                    run += 1
                n[run] += 1
        self.assertGreater(n[12], .97 * sum(n.values()), n)

    def test_whoever_blocked_can_hit_back_at_once(self):
        """the kick shows on the very next tick, in the recording and on the strip"""
        n = collections.Counter()
        for e in ES:
            if e.act == "strike" and blocked(e) and normal(e) and not e.again and [m[1] for m in e.met].count("d") == 1:
                k, w = after_guard(e)
                n[0x20 <= code(w[k]) < 0x800] += 1
                self.assertEqual(xmcota_guard.side(e, 1)[k], "startup" if "a" not in w[k] else "active")
        self.assertEqual(n[False], 0)
        self.assertGreater(n[True], 500)

    def test_the_attackers_free_tick(self):
        """from a jump: the second tick on the ground. Standing: no later than the second tick after the attack"""
        n = collections.Counter()
        for e in ES:
            if not e.again or not normal(e):
                continue
            starts = xmcota_guard.begins(e) if e.stance != "jump" else [k for k in range(e.at, len(e.sides[0]["w"])) if 0x20 <= code(e.sides[0]["w"][k]) < 0x800 and code(e.sides[0]["w"][k - 1]) < 0x20][:1]
            w = e.sides[0]["w"]
            new = starts[-1]
            old = max(k for k in range(new) if 0x20 <= code(w[k]) < 0x800 or xmcota_guard._aloft(w[k]))
            n[e.stance, new - old] += 1
        self.assertEqual({k for k in n if k[0] == "jump"}, {("jump", 2)})
        self.assertLessEqual({d for _, d in n}, {1, 2})

    def test_the_same_head_start_as_in_compare(self):
        """what the strip shows after a block against what Compare works with, for the normals from the ground"""
        follows = xmcota.contacts(xmcota.CONTACTS.read_text())
        off = collections.Counter()
        names = {"stand": "Standing", "crouch": "Crouching"}
        for e in ES:
            if e.stance in names and e.act == "crouch" and e.defender == 1 and not e.again and not e.corner and blocked(e) and len(e.met) == 1:
                free = [next(k for k in range(e.at, len(p)) if p[k] in ("free", "landing")) for p in (xmcota_guard.side(e, 0, follows), xmcota_guard.side(e, 1))]
                there = xmcota.gains(follows, (e.attacker, names[e.stance], "ground", e.button.upper())).get("block")
                if e.attacker == 12 and e.stance == "stand" and e.button != "lk":
                    continue                             # Akuma's others up close: Compare has the ones from further away
                off[0 if min(there) <= free[1] - free[0] <= max(there) else free[1] - free[0] - there[0]] += 1
        self.assertGreater(off[0], 110)
        self.assertEqual(set(off), {0}, off)

    def test_what_the_page_says(self):
        rows = told()
        self.assertGreater(len(rows), 3000)
        self.assertEqual(wrong(rows), [])

    def test_these_checks_can_fail(self):
        for old, new in (("tight = rules.tight || 0", "tight = 0"), ("gap = 0; for (let k = at; k < swing - 1;", "gap = 0; for (let k = at; k < swing;"), ("clock = rules.window ?", "clock = 1 ?")):
            with self.subTest(old), tempfile.TemporaryDirectory() as t:
                text = (PAGE / "guard.js").read_text()
                self.assertEqual(text.count(old), 1, old)
                Path(t, "guard.js").write_text(text.replace(old, new))
                try:
                    bad = wrong(told(Path(t)))
                except (AssertionError, KeyError) as e:
                    bad = [str(e)]
                self.assertTrue(bad)


@functools.cache
def frames(cid):
    text = (DATA / (cid + ".js")).read_text()
    doc = json.loads(text[text.index("(") + 1:text.rindex(")")])
    return [f for a in doc["anims"] for f in a["frames"]]


if __name__ == "__main__":
    unittest.main()

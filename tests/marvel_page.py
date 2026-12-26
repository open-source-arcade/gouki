"""What tests/test_xmcota_guard.py and tests/test_xmvsf_guard.py share: the page's sentences for every recorded exchange, held against the recorder's words. Not a test by itself."""
import functools
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "viewer"


def normal(e):
    return e.move is None


def blocked(e):
    return e.met[0][1:] == ("d", "block")


class Page:
    """game: id. recording: cps2.viewer.marvel_guard.Recording. late: ticks until a contact shows"""

    def __init__(self, game, recording, late):
        self.data, self.recording, self.late, self.es = PAGE / "data" / game, recording, late, recording.exchanges()[0]

    @functools.cached_property
    def game(self):
        text = (self.data / "game.js").read_text()
        return json.loads(text[text.index("(") + 1:text.rindex(")")])

    @functools.cached_property
    def ids(self):
        return [c["id"] for c in self.game["characters"] if c["section"] == "Characters"]

    @functools.cache
    def pictures(self, cid):
        text = (self.data / (cid + ".js")).read_text()
        return {f[3] for a in json.loads(text[text.index("(") + 1:text.rindex(")")])["anims"] for f in a["frames"]}

    @functools.cache
    def told(self, page=PAGE):
        run = subprocess.run(["node", str(ROOT / "tests" / "guard_story.js"), str(page), str(self.data)], capture_output=True, text=True)
        if run.returncode:
            raise AssertionError(run.stderr[-800:])
        return json.loads(run.stdout)["rows"]

    def after_guard(self, e):
        """(the first tick the other one is no longer stuck in the first run of blocks, its words)"""
        w = e.sides[1]["w"]
        k = e.at - 1 + self.late
        while k < len(w) and "g" in w[k]:
            k += 1
        return k, w

    def lost(self):
        """pictures of the recording that the page would not find: {(what, who, record): ticks}"""
        import collections
        art = set().union(*(self.pictures(c["id"]) for c in self.game["characters"] if c["section"] != "Characters"))
        out = collections.Counter()
        for e in self.es:
            sub = int(e.by) if e.by and e.by.isdigit() else None
            here = [self.pictures(self.ids[n]) for n in (e.attacker, e.defender, *([sub] if sub is not None else []))]
            for i, s in enumerate(e.sides):
                came = False                           # the one who leaves is seen for a while, then the partner for good
                for k, (q, _) in enumerate(s["r"]):
                    came = came or i and sub is not None and k + 1 >= e.cancel and q in here[2] and q not in here[1]
                    whose = 2 if came else i
                    if q not in here[whose]:
                        out["side", (e.attacker, e.defender, sub)[whose], q] += 1
            for *_, r in e.loose:
                out.update(("spark", None, q) for q, _ in r if q not in art and not any(q in h for h in here))
        return out

    def wrong(self, rows):
        """claims of the sentences that the contacts or words do not bear out"""
        acts, aloft, by, known, answers = self.recording.attacks, self.recording.aloft, {}, self.ids[self.recording.known], self.game["guards"].get("answers", {})
        for e in self.es:
            by.setdefault((self.ids[e.attacker], self.ids[e.defender], e.stance, e.button if normal(e) else (e.move[0], e.button.split("/")[1]), e.act, e.again, e.corner, e.at, tuple(e.met)), e)
        out = []
        for r in rows:
            pair = (r["id"], known) if r["attacks"] else (known, r["id"])
            e = by[(*pair, r["stance"], (r["name"], "hp" if r["button"] == "throw" else r["button"].partition(".")[2] or "-") if r.get("name") else r["button"], r["act"], bool(r["again"]), bool(r["corner"]), r["at"], tuple(tuple(m) for m in r["met"]))]
            say, words = r["say"], [s["w"] for s in e.sides]
            key = "%s %s %s %s %s %d %d: " % (*pair, r["stance"], r["button"], r["act"], r["again"], r["corner"])
            text = say + " ".join(s["text"] for s in r["steps"])
            for what, word in (("push", "push block"), ("cancel", "cancels|partner")):
                if re.search(word, text, re.I) and (what not in answers or r["act"] != what):
                    out.append(key + "says %s" % word)
            if "clock" in text:
                out.append(key + "something this game does not have")
            if "armour holds" in say and "armour" not in {m[2] for m in e.met} or "hits anyway" in say and e.met[0][2] not in ("hit", "armour") or " grabs" in say.split(".")[0] and "grab" not in {m[2] for m in e.met}:
                out.append(key + "it was blocked")
            if say.startswith("DEF blocks") and e.met[0][2] != "block":
                out.append(key + "it was not blocked")
            if "could do nothing about it" in say:
                hit = next(t for t, who, _ in e.met if who == "a")
                last = [k for k in range(hit) if acts(words[0][k]) or aloft(words[0][k]) or "f" in words[0][k]]
                if not last or last[-1] + 3 < hit:
                    out.append(key + "the attacker was free")
            if e.act == "push":
                far = max(abs(a - b) for a, b in list(zip(e.sides[0]["x"], e.sides[1]["x"]))[e.press[1] - 1:])
                if not say.startswith("DEF push blocks") or "g" not in words[1][e.press[1] - 1] or not re.search(r"to %d pixels apart" % far, text):
                    out.append(key + "the push")
            m = re.search(r"There is a gap of (\d+) ticks?", say)
            if m or "There is no gap" in say:
                thaw = next(k for k in range(e.at - 1 + self.late, len(words[1])) if "f" not in words[1][k])
                second = next((t for t, who, _ in e.met if who == "d" and t > thaw), len(words[1]))
                free = sum("g" not in w and not acts(w) for w in words[1][e.at - 1 + self.late:second - 1])
                if (int(m[1]) if m else 0) != free:
                    out.append(key + say + " free %d" % free)
            for s in r["steps"]:
                if not 1 <= s["from"] <= s["to"] <= r["length"] or re.search(r"NaN|undefined|null|-\d", s["text"]):
                    out.append(key + repr(s))
        return out

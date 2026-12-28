"""The sprite viewer: the page knows no game, the validator can fail, and the ROM-backed rules hold.

    python3 -m unittest tests.test_viewer      # PASS = OK; the ROM tests SKIP by name when no ROM is reachable
"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import viewer  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.viewer import Anim, Box, Character, Frame, Game, Layer, Move, Palette, Piece, Stage, stages  # noqa: E402

PAGE = ("index.html", "viewer.js", "compare.js", "borrow.js", "plates.js", "chains.js", "gif.js", "viewer.css")


def forbidden():
    """words that would mean the page learned about a game: ids, titles, characters, group labels."""
    words = {"savior", "vampire", "alpha", "capcom", "darkstalkers", "ism"}
    for toml in (ROOT / "games").glob("*/game.toml"):
        words |= {toml.parent.name, load_pack(toml.parent.name).get("game.title").lower()}
    words |= {n.lower() for n in json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"]}
    blocks = json.loads((ROOT / "games/sfa3/sources/capcomcolors-sfa3.json").read_text())["blocks"]
    return words | {n.lower() for n in blocks}


def tiny(**frame):
    f = Frame(0x100, 3, (Piece(1, 1, 2, -8, -32),), (Box("push", 0, -16, 6, 14),), **frame)
    a = Anim("g", 0, 0x100, [f], ("loop", 0))
    return Game("t", "T", 60.0, [("g", "G")], [Character("Some One", [a], [Palette("p", "c", {0: "000" * 16})], "g-0")],
                {}, [], b""), a, f


class TestPageIsAbstract(unittest.TestCase):
    def leaks(self, text):
        return sorted(w for w in forbidden() if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(w), text.lower()))

    def test_no_game_in_the_page(self):
        for name in PAGE:
            self.assertEqual(self.leaks((ROOT / "docs/viewer" / name).read_text()), [], name)

    def test_the_scan_can_fail(self):
        self.assertEqual(self.leaks("if (game === 'vsav') drawMorrigan(); // Morrigan"), ["morrigan", "vsav"])


class TestLook(unittest.TestCase):
    def test_the_frame_is_our_own_drawing(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools/viewer_frame.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_font_is_credited_where_it_is_used(self):
        self.assertTrue((ROOT / "docs/viewer/BigBlueTerm437.woff2").is_file())
        for name in ("docs/viewer/index.html", "docs/viewer/viewer.css", "README.md"):
            text = (ROOT / name).read_text()
            self.assertTrue("VileR" in text and "CC BY-SA 4.0" in text, name)


class TestValidator(unittest.TestCase):
    def test_sound(self):
        self.assertEqual(viewer.problems(tiny()[0]), [])

    def test_faults_are_caught(self):
        def broken(change):
            g, a, f = tiny()
            change(g, a, f)
            return len(viewer.problems(g))
        self.assertTrue(broken(lambda g, a, f: setattr(a, "end", ("loop", 1))))
        self.assertTrue(broken(lambda g, a, f: setattr(a, "group", "nope")))
        self.assertTrue(broken(lambda g, a, f: setattr(f, "note", "not decoded")))
        self.assertTrue(broken(lambda g, a, f: setattr(f, "pieces", (Piece(1, 1, 1, 0, 0, 0, 3),))))
        self.assertTrue(broken(lambda g, a, f: g.characters.append(g.characters[0])))
        self.assertFalse(broken(lambda g, a, f: g.characters[0].moves.append(Move("Jump", [("g-0", "")]))))
        self.assertTrue(broken(lambda g, a, f: g.characters[0].moves.append(Move("Jump", [("g-1", "")]))))
        self.assertTrue(broken(lambda g, a, f: g.characters[0].moves.extend([Move("Jump", []), Move("jump", [])])))

    def test_stage_faults_are_caught(self):
        def stage(change=lambda s: None):
            y = Layer("a", 8, 2, 1, {(0, 0): (5, 0, 3)}, {5: bytes(64)}, 0, 0)
            s = Stage("One", 0, [y], [("p", {"a": ["000" * 16] * 32})], [], 100)
            change(s)
            g = tiny()[0]
            g.stages = [s]
            return len(viewer.problems(g))
        self.assertEqual(stage(), 0)
        self.assertTrue(stage(lambda s: s.layers[0].cells.update({(2, 0): (5, 0, 0)})))
        self.assertTrue(stage(lambda s: s.layers[0].cells.update({(1, 0): (6, 0, 0)})))
        self.assertTrue(stage(lambda s: s.layers[0].images.update({5: bytes(63)})))
        self.assertTrue(stage(lambda s: s.palettes[0][1]["a"].pop() and None or s.palettes[0][1].update(a=[])))
        self.assertTrue(stage(lambda s: setattr(s, "frame", None)))

    def test_boxes_upside_down_are_noticed(self):
        self.assertEqual(viewer.box_evidence(tiny()[0]), {"role": "push", "frames": 1, "inside": 1, "inside_if_upside_down": 0})

    def test_without_push_boxes_the_largest_hurt_box_is_judged(self):
        g, a, f = tiny()
        push = next(b for b in f.boxes if b.role == "push")
        small = viewer.Box("hurt", 0, push.cy + 5000, 1, 1)                      # nowhere near the sprite, but small
        body = viewer.Box("hurt", push.cx, push.cy, push.rx, push.ry)
        f.boxes = (small, body)
        self.assertEqual(viewer.box_evidence(g), {"role": "hurt", "frames": 1, "inside": 1, "inside_if_upside_down": 0})
        f.boxes = (small,)
        self.assertEqual(viewer.box_evidence(g)["inside"], 0)


class TestRom(unittest.TestCase):
    def test_sfa3_pages_equal_the_rom_table(self):
        try:
            from cps2 import anim
            from tools import anim_from_rom as A
            data, code = A._buf("sfa3", "data"), A._buf("sfa3", "code")
        except (Exception, SystemExit) as e:
            self.skipTest("no SFA3 ROM here: %s" % e)
        bank = A.bank_table(code)
        rows = [(m["character"], m["page"], bank[m["charId"]]["page"]) for m in anim.viewer_tables(data).values()
                if m["charId"] is not None]
        self.assertGreater(len(rows), 80)
        self.assertEqual([r for r in rows if r[1] != r[2]], [])

    def test_vsav_jump_record_is_a_frame(self):
        chars = json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"]
        idle = next(a for a in chars["Demitri"]["animations"] if a["table"] == "anim-index" and a["index"] == 0)
        self.assertEqual((len(idle["frames"]), idle["frames"][-1]["record"]), (12, "0x12C46A"))
        self.assertEqual([a["addr"] for c in chars.values() for a in c["animations"] if not a["frames"]], [])

    def tables(self, game):
        try:
            from cps2.viewer.vsav_rom import Tables
            return Tables(load_pack(game))
        except (Exception, SystemExit) as e:
            self.skipTest("no %s ROM here: %s" % (game, e))

    # the old export stops at 64 frames; these two run longer
    CAPPED = {("Anakaris", "index", 1), ("Q-Bee", "projectile", 20)}
    # its list header (0x0004 or above) is one the reader refuses
    REFUSED = {("Pyron", "index", 73)}

    def differ(self, t, exported, id_key, group_of, shift=0):
        """(name, group, index) of every exported animation the ROM reader does not give back record for record."""
        n, bad = 0, set()
        for name, c in exported.items():
            starts = {g: dict(t.starts(g, c[id_key])) for g in t.anim}
            for a in c["animations"]:
                g = group_of(a["table"])
                if g not in starts:
                    continue
                n += 1
                records, _ = t.walk(int(a["addr"], 16) + shift)
                same = [r[:2] for r in records] == [(int(f["record"], 16), f["duration"]) for f in a["frames"]]
                if starts[g].get(a["index"]) != int(a["addr"], 16) or not same:
                    bad.add((name, g, a["index"]))
        return n, bad

    def test_reader_gives_back_both_exports(self):
        read = lambda f: json.loads((ROOT / "games/vsav" / f).read_text())["characters"]
        known, t = read("anims.json"), self.tables("vsav")
        n, bad = self.differ(t, known, "char_id", lambda x: x.removeprefix("anim-"))
        self.assertEqual((n, bad), (3134, self.CAPPED))
        self.assertGreater(len(self.differ(t, known, "char_id", lambda x: x.removeprefix("anim-"), 24)[1]), 2000)  # can fail
        n, bad = self.differ(self.tables("vsav2"), read("anims-vsavjx-ports.json"), "donor_char_id",
                             lambda x: "index" if x == "main" else x)
        self.assertGreater(n, 1400)
        self.assertEqual(bad, self.REFUSED)

    def test_every_stage_was_captured_and_agrees(self):
        """the committed captures cover every stage id, and nearly every tile on screen was the one the ROM says."""
        for game in ("vsav", "sfa3"):
            caps = stages.captures(game)
            self.assertEqual(sorted(caps), [2 * i for i in range(load_pack(game).get("stage.count"))])
            for c in caps.values():
                self.assertEqual(c["cells"]["scroll1"][0], c["cells"]["scroll1"][1], (game, c["stage"]))
                self.assertGreater(c["cells"]["scroll2"][0], 0.85 * c["cells"]["scroll2"][1], (game, c["stage"]))
                self.assertEqual(len(c["row_shift"]), 224)

    def test_a_stage_page_is_read_from_its_second_word(self):
        """palette RAM entry 0 is a line's second word; reading a page one word late made the SFA3 sun black."""
        try:
            from tools import render_stage as R
            p = R.Pack("sfa3")
        except (Exception, SystemExit) as e:
            self.skipTest("no SFA3 ROM here: %s" % e)
        line = stages.lines(p, "colours", "scroll1", 0)[2]
        self.assertEqual((line[3:6], line[45:48]), ("887", "A97"))      # index 1, index 15; one word late, index 1 was 000

    def test_startup_counted_from_the_frames_is_the_known_one(self):
        """the opening animation's first attack tick against numbers the community wiki gives (a source of its own)."""
        from cps2.viewer import vsav
        t = self.tables("vsav")
        doc = json.loads((ROOT / "games/vsav/special-anims.json").read_text())["characters"]
        known = {("Demitri", "Demon Cradle"): 5, ("Demitri", "Pursuit"): 37, ("Gallon", "Climb Razor"): 5, ("Gallon", "3-Beast Cannon"): 14,
                 ("Lei-Lei", "Pursuit"): 29, ("Sasquatch", "Pursuit"): 17, ("Jedah", "Guard Cancel"): 13, ("Anakaris", "Cobra Blow"): 10}
        for (who, move), startup in known.items():
            c = doc[who]
            first = next(m for m in c["moves"] if m["name"] == move)["opens_with"]["light"]
            a = next(a for a in vsav._anims(t, c["char_id"], set(), lambda a: ([], [])) if a.id == first)
            self.assertEqual(vsav._timing(a)[0], startup, (who, move))

    def test_the_recorded_moves(self):
        """the performances against what is known without them: startups the community wiki gives, one known path."""
        from cps2.viewer import vsav_travel
        runs, none = vsav_travel.load()
        self.assertGreater(len(runs), 400)
        def one(slug, what, strength="light", where="ground"):
            return next(r for r in runs if (r.slug, r.input, r.strength, r.where) == (slug, what, strength, where))
        for slug, what, where, startup in (("demitri", "623+P", "ground", 5), ("demitri", "214+K", "ground", 30), ("anakaris", "46+P", "ground", 10),
                                           ("aulbath", "623+K", "ground", 25), ("bishamon", "[4]6+K", "ground", 10), ("gallon", "236+P", "air", 14),
                                           ("jedah", "623+P", "guard", 13), ("victor", "[4]6+P", "ground", 15), ("qbee", "623+K", "guard", 10)):
            self.assertEqual(one(slug, what, where=where).timing()[0], startup, (slug, what))
        self.assertEqual(max(p[1] for p in one("demitri", "214+K").path), 96)
        self.assertEqual({r.strength for r in runs if r.slug == "demitri" and r.things and r.input == "236+P"}, {"light", "medium", "heavy", "ES"})

    def test_the_recorded_normals_repeat_the_measured_frame_data(self):
        """every normal against frame-data.lua's separate measurement: same opening record, startup, attack ticks and (on the ground) recovery."""
        from cps2.viewer import vsav_travel
        rows = {(r["slug"], r["stance"], r["variant"], r["button"].lower()): r for r in json.loads((ROOT / "games/vsav/frame-data-measured.json").read_text())["rows"]}
        known = {"far": ("standing", "far"), "near": ("standing", "near"), "crouch": ("crouching", "one"), "jump-up": ("jumping", "neutral"), "jump-back": ("jumping", "back")}
        same = 0
        for r in vsav_travel.load_normals():
            self.assertFalse(r.touched, (r.slug, r.input, r.button))
            if r.input not in known:
                continue                                        # not measured there: jumping forward, and forward held
            stance, variant = known[r.input]
            m = rows.get((r.slug, stance, variant, r.button)) or rows.get((r.slug, stance, "one", r.button))
            self.assertIsNotNone(m, (r.slug, r.input, r.button))
            what = (r.slug, r.input, r.button)
            self.assertEqual("%06X" % r.path[0][2], m["anim"], what)
            t = r.timing()
            self.assertEqual(t and t[0], m["startup"], what)
            if t:
                self.assertEqual(sum(1 for p in r.path if p[3]), m["active"], what)
                if r.where == "ground":
                    self.assertEqual(t[2], m["recovery"], what)
            same += 1
        self.assertGreater(same, 400)

    def test_the_recorded_jumps_and_dashes(self):
        """jumps against jump-timing.lua's separate measurement; air dashes against the two masks of characters that have one [ROM 0x022AF2, 0x022B0A]."""
        from cps2.viewer import vsav_travel
        rows = {(r["slug"], r["direction"]): r for r in json.loads((ROOT / "games/vsav/jump-timing.json").read_text())["rows"]}
        runs, ids = vsav_travel.load_movements(), {r["slug"]: r["char_id"] for r in rows.values()}
        jumps = [r for r in runs if r.input.startswith("leap-")]
        self.assertEqual(len(jumps), 45)
        for r in jumps:
            m = rows[r.slug, {"up": "neutral"}.get(r.input[5:], r.input[5:])]
            self.assertEqual(r.land - 1, m["prejump_ticks"] + m["airtime_ticks"], (r.slug, r.input))
            self.assertEqual(r.length - r.land, m["landing_ticks"], (r.slug, r.input))
        high = {r.input[6:]: r for r in runs if r.input.startswith("super-")}                # one character's special move, which is a jump
        self.assertEqual(({r.slug for r in high.values()}, {k: (r.length, r.land) for k, r in high.items()}), ({"lilith"}, {"up": (62, 55), "forward": (60, 53), "back": (62, 55)}))
        self.assertEqual([max(p[1] for p in r.path) for r in runs if r.slug == "lilith" and r.input in ("leap-up", "super-up")], [73, 103])
        self.assertEqual({r.slug for r in runs if r.input.startswith("air-dash")}, {s for s, i in ids.items() if (0x28102810 | 0x90009000) >> i & 1})
        self.assertEqual(sum(r.input in ("dash-forward", "dash-back") for r in runs), 30)
        self.assertEqual([r.slug for r in runs if r.touched], [])

    def test_when_in_a_jump_an_attack_comes_out(self):
        """every button on every tick of every jump (jump-press-census.txt): it starts one tick after the press, from the third tick in the air on (Anakaris later: he only floats up)
        until just before the landing, and what the page calls "has to begin" is the last start whose attack still comes out. jump-touch-census.txt: that one hits"""
        from cps2.viewer import vsav, vsav_travel
        page = {c.name.lower().replace("-", ""): {(m.name[8:].lower(), p.label): dict(p.facts).get("has to begin") for m in c.moves if m.name.startswith("Jumping ") for p in m.performed}
                for c in vsav.load(load_pack("vsav")).characters}
        words = {"jump-up": "jumping straight up", "jump-forward": "jumping forward", "jump-back": "jumping back", "super-up": "super jump straight up", "super-forward": "super jump forward", "super-back": "super jump back"}
        starts, right, wrong, moved = {}, 0, [], set()
        for line in (ROOT / "games/vsav/sources/jump-press-census.txt").read_text().splitlines():
            if not line.startswith("press "):
                continue
            _, slug, jump, button, land, ticks = line.split()
            rows = [[int(x) if x != "-" else None for x in re.split("[:/]", t)] for t in ticks.split(",")]
            came, land = [r for r in rows if r[1]], int(land[5:])
            self.assertEqual({r[1] - r[0] for r in came}, {1}, (slug, jump, button))
            self.assertEqual([r[0] for r in came], list(range(came[0][0], came[-1][0] + 1)), (slug, jump, button))
            starts.setdefault((slug, jump[:4]), set()).add(came[0][0])
            if any(r[3] != land for r in rows if r[3]):
                moved.add((slug, button))
            said = page[slug].get((button, words[jump]))
            if said:
                last = max(r[1] for r in came if r[2])
                (wrong.append((slug, jump, button, last, said)) if "by tick %d of" % last not in said else None)
                right += "by tick %d of" % last in said
        self.assertEqual(starts["lilith", "supe"], {8})
        self.assertEqual({k: v for k, v in starts.items() if not v <= {5, 6}}, {("lilith", "supe"): {8}, ("anakaris", "jump"): {15}})
        self.assertEqual({s for s, _ in moved}, {"jedah", "qbee"})
        self.assertEqual((right, wrong), (270, []))
        hits = {tuple(w[1:4]): w[5].split(",")[0].split(":")[1].split("/") for w in map(str.split, (ROOT / "games/vsav/sources/jump-touch-census.txt").read_text().splitlines()) if w[0] == "touch" and w[5] != "-"}
        self.assertEqual({k: int(v[0]) for k, v in hits.items() if v[1] != "-"}, {k: last for k, (_, last, _) in vsav_travel.load_presses().items() if last})

    def test_a_frame_that_cannot_be_hit_shows_no_hurt_box(self):
        """Demitri vanishes in his dash: record 0x13333C, which no table entry reaches, has hurt set 0 [ROM 0x018078 refuses it]."""
        from cps2.viewer import vsav
        g = vsav.load(load_pack("vsav"))
        c = next(c for c in g.characters if c.name == "Demitri")
        frames = {f.addr: f for a in c.anims for f in a.frames}
        dash = next(m for m in c.moves if m.name == "Dash forward").performed[0]
        gone = [p for p in dash.path if p[2] == 0x13333C]
        self.assertEqual(len(gone), 16)
        self.assertEqual([b.role for b in frames[0x13333C].boxes if b.role == "hurt"], [])
        self.assertIn("hurt", [b.role for b in frames[dash.path[0][2]].boxes])
        lost = {(c.name, m.name) for c in g.characters for m in c.moves for p in m.performed for q in p.path if q[2] is None}
        self.assertEqual(lost, set())                           # every tick of every character's own body has its frame

    def test_a_move_that_turns_round_is_recorded_as_turned(self):
        """Q-Bee's 214+K flips her facing (0x04948A) and flips it back for the dive's landing (0x049666)."""
        from cps2.viewer import vsav_travel
        r = next(r for r in vsav_travel.load()[0] if (r.slug, r.input, r.strength, r.where) == ("qbee", "214+K", "heavy", "ground"))
        self.assertTrue(all(p[5] for p in r.path if p[3]))
        self.assertFalse(any(p[5] for r in vsav_travel.load_normals() for p in r.path))

    def test_the_phases_of_a_move(self):
        """nbneo-rr's names against the recording: active exactly where the body has an attack box, one unbroken row up to the free tick, parts joined."""
        from cps2.viewer import vsav, vsav_travel
        parts = shorter = 0
        for r in vsav_travel.load()[0] + vsav_travel.load_normals():
            names = [vsav.PHASES[k][0] for k, n in vsav._solo(r) for _ in range(n)]
            self.assertLessEqual(len(names), len(r.path) - (r.length is not None), (r.slug, r.input, r.button))      # shorter: the stand-up can be interrupted
            self.assertFalse(any(p[3] for p in r.path[len(names):]), (r.slug, r.input, r.button))
            self.assertEqual({k for k, n in enumerate(names) if n == "active"}, {k for k, p in enumerate(r.path[:len(names)]) if p[3]}, (r.slug, r.input, r.button, r.where))
            self.assertFalse({"free", "freeze"} & set(names))
            shorter += len(names) < len(r.path) - 1
            parts += "free" in r.doing[:len(names)] or "busy" in r.doing[:len(names)]
        self.assertGreater(shorter, 50)
        self.assertGreater(parts, 10)                       # the model alone would have called these free halfway

    def test_who_erases_projectiles(self):
        """object type 9 works on the ticks when byte +0x12 of its owner's record is 0x80..0xFE [ROM 0x055EB4], and the classes are the ROM's table 0x01A88E."""
        from cps2.viewer import vsav, vsav_travel
        from cps2 import image
        pack = load_pack("vsav")
        code, data = (image.load(pack, view=v) for v in ("opcode", "data"))
        self.assertEqual(bytes(code[0x1A88E:0x1A88E + 64]), vsav.CLASSES)
        self.assertEqual(vsav.ROLES[vsav.CLASSES[9]], "eraser")
        who = set()
        for r in vsav_travel.load()[0]:
            seen = {o.first + k for o in r.things if o.type == 9 for k in range(len(o.path))}
            if seen:
                who.add((r.slug, r.input))
                self.assertEqual(seen, {k + 1 for k, p in enumerate(r.path) if 0x80 <= data[p[2] + 0x12] < 0xFF}, (r.slug, r.input, r.button))
        self.assertEqual(who, {("bishamon", "[4]6+P"), ("bishamon", "[4]6+K"), ("jedah", "214+P"), ("victor", "214+P"), ("victor", "[4]6+P"), ("victor", "[2]8+P")})

    def test_what_was_seen_agrees_with_where_the_code_allows_it(self):
        """no move came out in the air or on the ground against its handler's own airborne test (+0x38)."""
        from cps2.viewer import vsav_travel
        doc = json.loads((ROOT / "games/vsav/special-anims.json").read_text())["characters"]
        rows = {(c.lower().replace("-", ""), m["id"]): m for c, v in doc.items() for m in v["moves"]}
        for r in vsav_travel.load()[0]:
            allowed = rows[r.slug, r.move].get("from")
            if allowed:
                self.assertIn({"down": "ground"}.get(r.where, r.where), allowed, (r.slug, r.input, r.move))

    def test_a_light_medium_heavy_and_es_fireball(self):
        """phobos's LP_ / MP_ / HP_ / ES_ labels on projectile animations 0..3 (move-index.lua), which the trace never reads."""
        doc = json.loads((ROOT / "games/vsav/special-anims.json").read_text())["characters"]["Demitri"]["moves"]
        got = {a["index"]: a.get("strengths") for a in doc[0]["anims"] if a["table"] == "projectile" and a["index"] < 4}
        self.assertEqual(got, {0: ["light"], 1: ["medium"], 2: ["heavy"], 3: ["ES"]})

    def test_normals_are_in_one_order(self):
        """[viewer].normals names an index only as the pad measurement does, on every character it covers."""
        normals = load_pack("vsav").get("viewer.normals")
        rows = json.loads((ROOT / "games/vsav/frame-data-measured.json").read_text())["rows"]
        chars = json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"].values()
        at = {}
        for c in chars:
            for a in c["animations"]:
                if a["table"] == "anim-attacks" and a["index"] < 30:
                    at.setdefault((c["char_id"], int(a["addr"], 16)), set()).add(normals[a["index"]].split(" (")[0].lower())
        seen = [(r["slug"], "%s %s" % (r["stance"], r["button"].lower()), at[r["char_id"], int(r["anim"], 16)])
                for r in rows if r.get("anim") and (r["char_id"], int(r["anim"], 16)) in at]
        self.assertGreater(len(seen), 350)
        self.assertEqual([s for s in seen if s[1] not in s[2]], [])


if __name__ == "__main__":
    unittest.main()

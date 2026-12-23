import json
import struct
import unittest
import zlib

from cps2.gamepack import repo_root
from cps2.gamepack import load_pack  # noqa: E402
from tools import human_tasks as HT


class TestEvidenceHash(unittest.TestCase):
    """Determinism and sensitivity -- spec section 4: evidence_hash covers
    table address, entry, frame, palette_ref and decoder version, nothing
    else."""

    def test_deterministic(self):
        a = HT.evidence_hash(0x146218, 66, 0, None)
        b = HT.evidence_hash(0x146218, 66, 0, None)
        self.assertEqual(a, b)

    def test_sensitive_to_each_input(self):
        base = HT.evidence_hash(0x146218, 66, 0, None)
        self.assertNotEqual(base, HT.evidence_hash(0x146219, 66, 0, None))
        self.assertNotEqual(base, HT.evidence_hash(0x146218, 67, 0, None))
        self.assertNotEqual(base, HT.evidence_hash(0x146218, 66, 1, None))
        self.assertNotEqual(base, HT.evidence_hash(0x146218, 66, 0, "sfa3:ryu:X-Ism Punch:0"))

    def test_starts_with_sha256_prefix(self):
        self.assertTrue(HT.evidence_hash(0x1, 0, 0, None).startswith("sha256:"))

    def test_omitting_page_reproduces_the_pre_page_hash_exactly(self):
        """Regression guard: char_id_binding/entity_class never pass `page`
        (see evidence_hash's own docstring for why -- their 22 already-
        answered slots have no recorded historical page), so their hash must
        be byte-identical to what it was before this parameter existed."""
        a = HT.evidence_hash(0x146218, 66, 0, "x")
        b = HT.evidence_hash(0x146218, 66, 0, "x", None)
        self.assertEqual(a, b)

    def test_page_is_sensitive_when_supplied(self):
        """default_palette DOES pass page -- an answer given against one GFX
        bank's render must not silently validate a later render at a
        different bank (the BANK_TABLE-disagreement finding)."""
        base = HT.evidence_hash(0x146218, 66, 0, "x", 0x00000)
        self.assertNotEqual(base, HT.evidence_hash(0x146218, 66, 0, "x", 0x10000))
        self.assertNotEqual(base, HT.evidence_hash(0x146218, 66, 0, "x", None))


class TestPngWriter(unittest.TestCase):
    """The ~30-line stdlib PNG encoder used for archival stimulus snapshots."""

    def test_round_trips_idat(self):
        w, h = 4, 3
        rgba = bytes([10, 20, 30, 255] * (w * h))
        png = HT._png_bytes(w, h, rgba)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        # IHDR is the first chunk after the signature: len(4) + "IHDR" + 13 bytes + crc(4)
        ihdr_data = png[8 + 8:8 + 8 + 13]
        width, height, depth, color_type = struct.unpack(">IIBB", ihdr_data[:10])
        self.assertEqual((width, height, depth, color_type), (w, h, 8, 6))
        # decompress IDAT and check it has h rows of (1 filter byte + w*4 pixel bytes)
        idat_start = 8 + (8 + 13 + 4) + 8
        idat_len = struct.unpack(">I", png[8 + 8 + 13 + 4: 8 + 8 + 13 + 4 + 4])[0]
        idat = png[idat_start: idat_start + idat_len]
        raw = zlib.decompress(idat)
        self.assertEqual(len(raw), h * (1 + w * 4))


class TestMergeAnswers(unittest.TestCase):
    """merge_answers() is the load-bearing function: spec section 3's
    regeneration rules AND section 6's browser round-trip both go through
    it. Uses synthetic fresh_tasks -- no ROM needed."""

    def _fresh(self, task_id="g-char_id_binding-0000", ev_hash="sha256:AAA"):
        return [{
            "id": task_id, "game": "g", "task_kind": "char_id_binding",
            "prompt": "p", "stimulus": [{"kind": "sprite_render", "image_b64": "x", "decode_error": None}],
            "candidates": ["Ryu", "NONE", "UNSURE"], "priority": 10,
            "evidence_hash": ev_hash, "generated_by": "test", "generated_at": "2026-01-01T00:00:00Z",
            "status": "unanswered", "answer": None,
        }]

    def test_new_task_no_incoming_answer_is_unanswered(self):
        merged, stats = HT.merge_answers({}, self._fresh(), {})
        self.assertEqual(merged[0]["status"], "unanswered")
        self.assertIsNone(merged[0]["answer"])
        self.assertEqual(stats["unanswered"], 1)

    def test_seed_answer_applied_to_brand_new_task(self):
        incoming = {"g-char_id_binding-0000": {
            "value": "Ryu", "confidence": "certain", "answered_by": "u@x", "answered_at": "2026-01-01T00:00:00Z", "note": ""
        }}
        merged, stats = HT.merge_answers({}, self._fresh(), incoming)
        task = merged[0]
        self.assertEqual(task["status"], "answered")
        self.assertEqual(task["answer"]["value"], "Ryu")
        self.assertEqual(task["answer"]["shown_hash"], task["evidence_hash"])
        self.assertEqual(stats["answers_added"], 1)

    def test_idempotent_reapply_does_not_touch_shown_hash(self):
        """Regression test: an earlier version of merge_answers refreshed
        shown_hash on every re-merge of an IDENTICAL answer (e.g. re-running
        --generate, which always re-offers the same seed), which silently
        re-anchored a historical answer to today's evidence and made
        staleness undetectable. Re-merging the same answer must be a no-op
        on shown_hash."""
        answer = {"value": "Ryu", "confidence": "certain", "answered_by": "u@x",
                  "answered_at": "2026-01-01T00:00:00Z", "note": ""}
        fresh1 = self._fresh(ev_hash="sha256:AAA")
        merged1, _ = HT.merge_answers({}, fresh1, {"g-char_id_binding-0000": answer})
        existing_by_id = {t["id"]: t for t in merged1}

        # Re-run with UNCHANGED evidence and the SAME incoming answer.
        fresh2 = self._fresh(ev_hash="sha256:AAA")
        merged2, stats2 = HT.merge_answers(existing_by_id, fresh2, {"g-char_id_binding-0000": answer})
        self.assertEqual(merged2[0]["answer"]["shown_hash"], "sha256:AAA")
        self.assertEqual(merged2[0]["status"], "answered")
        self.assertEqual(stats2["answers_added"], 0)
        self.assertEqual(stats2["answers_overwritten"], 0)

    def test_evidence_change_flips_to_stale_and_keeps_answer(self):
        answer = {"value": "Ryu", "confidence": "certain", "answered_by": "u@x",
                  "answered_at": "2026-01-01T00:00:00Z", "note": ""}
        merged1, _ = HT.merge_answers({}, self._fresh(ev_hash="sha256:AAA"), {"g-char_id_binding-0000": answer})
        existing_by_id = {t["id"]: t for t in merged1}

        # Evidence changed (e.g. decoder version bump) -- same seed offered again.
        merged2, stats2 = HT.merge_answers(existing_by_id, self._fresh(ev_hash="sha256:BBB"),
                                            {"g-char_id_binding-0000": answer})
        task = merged2[0]
        self.assertEqual(task["status"], "stale")
        self.assertEqual(task["answer"]["value"], "Ryu")               # never dropped
        self.assertEqual(task["answer"]["shown_hash"], "sha256:AAA")   # preserved, not refreshed
        self.assertEqual(task["evidence_hash"], "sha256:BBB")          # current, recomputed
        self.assertEqual(stats2["stale"], 1)

    def test_genuinely_new_answer_overwrites_and_is_reported(self):
        old_answer = {"value": "Ken", "confidence": "certain", "answered_by": "u@x",
                      "answered_at": "2026-01-01T00:00:00Z", "note": "wrong guess"}
        merged1, _ = HT.merge_answers({}, self._fresh(), {"g-char_id_binding-0000": old_answer})
        existing_by_id = {t["id"]: t for t in merged1}

        newer_answer = {"value": "Ryu", "confidence": "certain", "answered_by": "u@x",
                        "answered_at": "2026-01-02T00:00:00Z", "note": "correction"}
        merged2, stats2 = HT.merge_answers(existing_by_id, self._fresh(), {"g-char_id_binding-0000": newer_answer})
        self.assertEqual(merged2[0]["answer"]["value"], "Ryu")
        self.assertEqual(stats2["answers_overwritten"], 1)

    def test_older_incoming_answer_is_declined_not_applied(self):
        current_answer = {"value": "Ryu", "confidence": "certain", "answered_by": "u@x",
                          "answered_at": "2026-01-05T00:00:00Z", "note": ""}
        merged1, _ = HT.merge_answers({}, self._fresh(), {"g-char_id_binding-0000": current_answer})
        existing_by_id = {t["id"]: t for t in merged1}

        stale_incoming = {"value": "Ken", "confidence": "certain", "answered_by": "u@x",
                          "answered_at": "2026-01-01T00:00:00Z", "note": "old file replayed"}
        merged2, stats2 = HT.merge_answers(existing_by_id, self._fresh(), {"g-char_id_binding-0000": stale_incoming})
        self.assertEqual(merged2[0]["answer"]["value"], "Ryu")  # unchanged
        self.assertEqual(stats2["answers_declined_older"], 1)

    def test_undecodable_with_no_prior_answer_stays_undecodable(self):
        fresh = [{
            "id": "g-char_id_binding-0001", "game": "g", "task_kind": "char_id_binding",
            "prompt": "p", "stimulus": [{"kind": "sprite_render", "image_b64": None, "decode_error": "0 pieces"}],
            "candidates": ["Ryu", "NONE", "UNSURE"], "priority": 10,
            "evidence_hash": "sha256:CCC", "generated_by": "test", "generated_at": "2026-01-01T00:00:00Z",
            "status": "undecodable", "answer": None,
        }]
        merged, stats = HT.merge_answers({}, fresh, {})
        self.assertEqual(merged[0]["status"], "undecodable")
        self.assertIsNone(merged[0]["answer"])
        self.assertEqual(stats["undecodable"], 1)

    def test_decode_regression_on_answered_task_keeps_answer_flags_stale(self):
        answer = {"value": "Ryu", "confidence": "certain", "answered_by": "u@x",
                  "answered_at": "2026-01-01T00:00:00Z", "note": ""}
        merged1, _ = HT.merge_answers({}, self._fresh(ev_hash="sha256:AAA"), {"g-char_id_binding-0000": answer})
        existing_by_id = {t["id"]: t for t in merged1}

        regressed = self._fresh(ev_hash="sha256:AAA")
        regressed[0]["status"] = "undecodable"
        regressed[0]["stimulus"][0]["image_b64"] = None
        regressed[0]["stimulus"][0]["decode_error"] = "decoder regressed"
        merged2, stats2 = HT.merge_answers(existing_by_id, regressed, {})
        self.assertEqual(merged2[0]["status"], "stale")
        self.assertEqual(merged2[0]["answer"]["value"], "Ryu")  # never dropped
        self.assertEqual(stats2["regressed_to_undecodable"], 1)


class TestSfa3CharIdGenerator(unittest.TestCase):
    """Requires real ROM data (same precedent as tests/test_control.py)."""

    @classmethod
    def setUpClass(cls):
        cls.tasks = HT.gen_char_id_binding("sfa3")

    def test_one_task_per_predicted_slot(self):
        self.assertEqual(len(self.tasks), 27)

    def test_ids_are_stable_and_slot_ordered(self):
        ids = [t["id"] for t in self.tasks]
        self.assertEqual(ids, [f"sfa3-char_id_binding-{i:04d}" for i in range(27)])

    def test_every_task_offers_none_and_unsure(self):
        for t in self.tasks:
            self.assertIn("NONE", t["candidates"])
            self.assertIn("UNSURE", t["candidates"])

    def test_no_task_pre_asserts_an_answer(self):
        """The generator alone (no seed applied) must never answer its own
        question -- CLAUDE.md's central rule, "nothing may assert an
        identification"."""
        for t in self.tasks:
            self.assertIsNone(t["answer"])
            self.assertIn(t["status"], ("unanswered", "undecodable"))

    def test_zero_undecodable_is_reported_not_silently_true(self):
        """CLAUDE.md #4 ("zero is a result"): this asserts the actual
        measured count is zero, not merely that the field exists."""
        n_undecodable = sum(1 for t in self.tasks if t["status"] == "undecodable")
        self.assertEqual(n_undecodable, 0)


class TestSfa3EntityClassGenerator(unittest.TestCase):
    def test_only_the_evidence_flagged_slot_gets_a_task(self):
        tasks = HT.gen_entity_class("sfa3")
        self.assertEqual([t["id"] for t in tasks], ["sfa3-entity_class-0026"])
        self.assertIn("EFFECT", tasks[0]["candidates"])
        self.assertIn("NONE", tasks[0]["candidates"])
        self.assertIn("UNSURE", tasks[0]["candidates"])


class TestSfa3DefaultPaletteGenerator(unittest.TestCase):
    """Requires real ROM data (same precedent as TestSfa3CharIdGenerator).
    Gated on games/sfa3/sources/human-char-id.json's COMMITTED answers (22
    slots: status "answered", value not NONE/UNSURE -- slots 12/13/14/19/26
    excluded, per the task brief)."""

    @classmethod
    def setUpClass(cls):
        cls.tasks = HT.gen_default_palette("sfa3")

    def test_one_task_per_identified_slot(self):
        """22 confirmed identifications in the committed char-id source ->
        22 default_palette tasks, not 27 (gated) and not the seed table's
        raw count coincidentally matching -- this generator reads the
        COMMITTED file, not SFA3_CHAR_ID_SEED directly."""
        self.assertEqual(len(self.tasks), 22)
        idx = sorted(int(t["id"].rsplit("-", 1)[1]) for t in self.tasks)
        self.assertNotIn(12, idx)
        self.assertNotIn(13, idx)
        self.assertNotIn(14, idx)
        self.assertNotIn(19, idx)
        self.assertNotIn(26, idx)

    def test_every_task_offers_none_and_unsure_alongside_six_palettes(self):
        for t in self.tasks:
            self.assertIn("NONE", t["candidates"])
            self.assertIn("UNSURE", t["candidates"])
            for group in HT.SFA3_ISM_PALETTE_GROUPS:
                self.assertIn(group, t["candidates"])
            self.assertEqual(len(t["candidates"]), 8)

    def test_stimulus_is_six_renders_one_per_ism_button_palette(self):
        task = next(t for t in self.tasks if t["id"] == "sfa3-default_palette-0000")
        self.assertEqual(len(task["stimulus"]), 6)
        refs = [s["palette_ref"] for s in task["stimulus"]]
        for group in HT.SFA3_ISM_PALETTE_GROUPS:
            self.assertIn(f"sfa3:Ryu:{group}", refs)

    def test_no_task_pre_asserts_an_answer(self):
        for t in self.tasks:
            self.assertIsNone(t["answer"])
            self.assertIn(t["status"], ("unanswered", "undecodable"))

    def test_zero_undecodable_is_reported_not_silently_true(self):
        n_undecodable = sum(1 for t in self.tasks if t["status"] == "undecodable")
        self.assertEqual(n_undecodable, 0)

    def test_stimulus_carries_the_gfx_page_it_was_rendered_at(self):
        """An answer must never be ambiguous about which GFX bank produced
        what the human looked at (tools/roster_contact_sheet.py's
        BANK_TABLE-disagreement finding)."""
        for t in self.tasks:
            for s in t["stimulus"]:
                self.assertIn("page", s)
                self.assertTrue(s["page"].startswith("0x"))

    def test_evidence_hash_is_page_sensitive(self):
        """Unlike char_id_binding/entity_class, default_palette folds page
        into evidence_hash -- an answer given against one bank must go
        stale if the generator later renders a different one."""
        task = next(t for t in self.tasks if t["id"] == "sfa3-default_palette-0000")
        recomputed_other_page = HT.evidence_hash(
            0x146218, task["stimulus"][0]["entry"], 0,
            "|".join(s["palette_ref"] for s in task["stimulus"]), 0x10000,
        )
        self.assertNotEqual(task["evidence_hash"], recomputed_other_page)


class TestCharacterIsmPalettes(unittest.TestCase):
    """Requires real ROM data. The load-bearing property: a per-character
    lookup returns THAT character's own ROM offsets, never Ryu's copied
    onto someone else -- the exact bug this generator must not have."""

    @classmethod
    def setUpClass(cls):
        cls.ctx = HT.sfa3_context()

    def test_ryu_matches_the_task_briefs_verified_offsets(self):
        """The third tuple element is an ABSOLUTE maincpu address.

        It used to be PalMod's raw file offset (0x2c0d2 and friends), keyed
        to the standalone sz3.09c file. That changed when rom_palette_hex
        started taking absolute addresses -- and this call site was missed in
        that change, so every palette stimulus rendered from 0x2c0d2, which
        is arbitrary code, and came out psychedelic. Nothing failed, because
        no check compared rendered pixels.

        Asserting the absolute address is what makes the units unambiguous at
        the boundary: a file offset here is now a test failure, not a picture
        somebody has to notice is wrong. tests/test_palette_addresses.py adds
        the independent cross-check against capcomcolors' located blocks."""
        base = load_pack("sfa3").get("parts.sz3_09c")
        pals = dict((g, off) for g, hexstr, off in HT.character_ism_palettes("Ryu", self.ctx["data_view"]))
        self.assertEqual(pals["X-Ism Punch"], base + 0x2c0d2)
        self.assertEqual(pals["X-Ism Kick"], base + 0x2c172)
        self.assertEqual(pals["A-Ism Punch"], base + 0x2c212)
        self.assertEqual(pals["A-Ism Kick"], base + 0x2c2b2)
        self.assertEqual(pals["V-Ism Punch"], base + 0x2c352)
        self.assertEqual(pals["V-Ism Kick"], base + 0x2c3f2)

    def test_a_different_character_returns_its_own_offsets_not_ryus(self):
        """The exact failure mode this test guards against: a lookup that
        silently falls back to (or hardcodes) Ryu's offsets for every
        character would pass every other test in this file while being
        completely wrong for the other 21."""
        ryu = dict((g, off) for g, hexstr, off in HT.character_ism_palettes("Ryu", self.ctx["data_view"]))
        ken = dict((g, off) for g, hexstr, off in HT.character_ism_palettes("Ken", self.ctx["data_view"]))
        self.assertEqual(len(ken), 6)
        for group in HT.SFA3_ISM_PALETTE_GROUPS:
            self.assertNotEqual(ryu[group], ken[group])

    def test_display_name_with_user_word_resolves_to_palmods_character(self):
        """"Gouki (Akuma)" is char_id_binding's seeded display value; PalMod's
        own `character` field only ever says "Gouki". A lookup keyed on the
        display string must not silently return 0 rows."""
        pals = HT.character_ism_palettes("Gouki (Akuma)", self.ctx["data_view"])
        self.assertEqual(len(pals), 6)
        pals_balrog = HT.character_ism_palettes("Balrog (Boxer)", self.ctx["data_view"])
        self.assertEqual(len(pals_balrog), 6)


class TestSfa3CommittedCharIdSource(unittest.TestCase):
    """Gates the COMMITTED FILE, not the generator (CLAUDE.md #3: keep the
    generator test and the artifact test separately named so one cannot
    pass while the other silently diverges)."""

    @classmethod
    def setUpClass(cls):
        path = repo_root() / "games" / "sfa3" / "sources" / "human-char-id.json"
        cls.doc = json.loads(path.read_text())

    def test_committed_topic_and_game(self):
        self.assertEqual(self.doc["_topic"], "char-id")
        self.assertEqual(self.doc["_game"], "sfa3")
        self.assertEqual(len(self.doc["tasks"]), 27)

    def test_22_answers_are_preseeded(self):
        answered = [t for t in self.doc["tasks"] if t["status"] == "answered"]
        self.assertEqual(len(answered), 22)
        unanswered_idx = sorted(int(t["id"].rsplit("-", 1)[1]) for t in self.doc["tasks"]
                                 if t["status"] == "unanswered")
        self.assertEqual(unanswered_idx, [12, 13, 14, 19, 26])

    def test_slot_5_hedge_is_probable_not_certain(self):
        task = next(t for t in self.doc["tasks"] if t["id"] == "sfa3-char_id_binding-0005")
        self.assertEqual(task["answer"]["value"], "Chun-Li")
        self.assertEqual(task["answer"]["confidence"], "probable")

    def test_slot_0_ryu_is_certain(self):
        task = next(t for t in self.doc["tasks"] if t["id"] == "sfa3-char_id_binding-0000")
        self.assertEqual(task["answer"]["value"], "Ryu")
        self.assertEqual(task["answer"]["confidence"], "certain")

    def test_every_answered_shown_hash_matches_its_own_evidence_hash(self):
        """What --check enforces, restated as a committed-file assertion."""
        for t in self.doc["tasks"]:
            if t["status"] == "answered":
                self.assertEqual(t["answer"]["shown_hash"], t["evidence_hash"])

    def test_every_stimulus_carries_a_page(self):
        """Added alongside default_palette: char_id_binding's stimulus now
        also records the GFX page it was rendered at (informational -- NOT
        folded into THIS topic's evidence_hash, see evidence_hash's own
        docstring for why)."""
        for t in self.doc["tasks"]:
            for s in t["stimulus"]:
                self.assertIn("page", s)
                self.assertTrue(s["page"].startswith("0x"))


class TestSfa3CommittedDefaultPaletteSource(unittest.TestCase):
    """Gates the COMMITTED FILE, not the generator (same split as
    TestSfa3CommittedCharIdSource above)."""

    @classmethod
    def setUpClass(cls):
        path = repo_root() / "games" / "sfa3" / "sources" / "human-default-palette.json"
        cls.doc = json.loads(path.read_text())

    def test_committed_topic_and_game(self):
        self.assertEqual(self.doc["_topic"], "default-palette")
        self.assertEqual(self.doc["_game"], "sfa3")

    def test_22_tasks_none_pre_answered(self):
        """Nothing may assert which palette is correct -- every candidate is
        a candidate (task brief). The generator never answers its own
        question; only a human --merge can."""
        self.assertEqual(len(self.doc["tasks"]), 22)
        self.assertEqual(sum(1 for t in self.doc["tasks"] if t["status"] == "answered"), 0)

    def test_slots_without_a_confirmed_identity_are_absent(self):
        idx = sorted(int(t["id"].rsplit("-", 1)[1]) for t in self.doc["tasks"])
        for missing in (12, 13, 14, 19, 26):
            self.assertNotIn(missing, idx)

    def test_every_task_carries_eight_candidates_and_six_stimuli(self):
        for t in self.doc["tasks"]:
            self.assertEqual(len(t["candidates"]), 8)
            self.assertIn("NONE", t["candidates"])
            self.assertIn("UNSURE", t["candidates"])
            self.assertEqual(len(t["stimulus"]), 6)


class TestIdentifyPageHidesAddresses(unittest.TestCase):
    """Run: python3 -m unittest tests.test_human_tasks.TestIdentifyPageHidesAddresses
    Pass: the page holds neither an answerer's address nor the default one; other answer fields survive."""

    def test_no_address_reaches_the_page(self):
        from tools import identify_page
        answer = {"value": "Ryu", "answered_by": "some.one@example.com", "note": "gi"}
        counts = dict.fromkeys(("total", "answered", "open", "entityOpen", "paletteOpen"), 1)
        data = {"cards": [{"task": {"id": "t", "answer": answer}}], "counts": counts}
        html = identify_page.render_html(data)
        self.assertNotIn("some.one@example.com", html)
        self.assertNotIn(HT.DEFAULT_ANSWERED_BY, html)
        self.assertIn('{"value":"Ryu","answered_by":"(address removed)","note":"gi"}', html)
        self.assertEqual(answer["answered_by"], "some.one@example.com")  # the source answers are untouched


if __name__ == "__main__":
    unittest.main()

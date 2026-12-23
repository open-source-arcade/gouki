import unittest
from cps2 import palmod
from cps2.gamepack import load_pack
from tools import palette_anchors as pa


class TestPaletteAnchors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            game_dir = palmod.find_palmod() / "palmod" / "Game"
        except FileNotFoundError as e:
            raise unittest.SkipTest("no PalMod here: %s" % e)
        cls.sfa3_entries = palmod.parse_def(game_dir / "SFA3_A_DEF.h")
        cls.vsav_entries = palmod.parse_def(game_dir / "VSAV_A_DEF.h")

    def test_palette_index_is_integral_for_BOTH_games(self):
        """The CPS2-general lattice is offset == 2 (mod 8): all 7090 entries
        across both games, zero exceptions. [MEASURED] 2026-08-06.

        This test must cover VSAV too. The SFA3-only rule (0x12 mod 0x20) looks
        identical on SFA3 and raises on 3929 of VSAV's 4194 entries."""
        for entry in self.sfa3_entries + self.vsav_entries:
            self.assertEqual((entry.file_offset - pa.CPS2_PHASE) % pa.CPS2_STRIDE, 0,
                             hex(entry.file_offset))
        self.assertEqual(pa.palette_index(0x2C0D2), (0x2C0D2 - 2) // 8)

    def test_sfa3_also_satisfies_its_tighter_lattice(self):
        """SFA3 additionally sits on 0x12 mod 0x20 -- a game-specific property,
        recorded so nobody re-derives it as a platform rule."""
        residues = {e.file_offset % 0x20 for e in self.sfa3_entries}
        self.assertEqual(residues, {0x12})

    def test_vsav_does_NOT_satisfy_the_sfa3_lattice(self):
        """The negative control for the correction. If this ever passes, either
        the VSAV data changed or the reader is dropping entries."""
        residues = {e.file_offset % 0x20 for e in self.vsav_entries}
        self.assertEqual(residues, {0x02, 0x0A, 0x12, 0x1A})

    # [FALSIFIED] 2026-08-06, see docs/palette-anchored-discovery.md. PalMod's
    # per-character offset envelopes overlap 99.5% of SFA3 character pairs
    # (100% on VSAV) -- the mechanism does not clear this bar and this is not
    # a tuning problem. Kept as `expectedFailure`, not deleted or weakened, so
    # the falsification stays in the suite as executable documentation and a
    # real regression elsewhere stays visible. If this ever reports
    # "unexpected success," the mechanism started working -- revisit the doc,
    # don't just delete the decorator.
    @unittest.expectedFailure
    def test_character_ranges_do_not_overlap(self):
        """If characters' index ranges overlap, step 3 cannot separate them
        and the whole mechanism is void before any scanning happens."""
        ranges = pa.character_ranges(self.sfa3_entries)
        ordered = sorted(ranges.items(), key=lambda kv: kv[1][0])
        for (name_a, (_, hi_a)), (name_b, (lo_b, _)) in zip(ordered, ordered[1:]):
            self.assertLessEqual(hi_a, lo_b, f"{name_a} overlaps {name_b}")

    def test_vsav_control_runs_first_and_finds_structure(self):
        """THE CONTROL. phobos has already decoded VSAV's sprite/animation
        structures. If this mechanism finds nothing on VSAV, it is wrong, and
        we learn that on the game whose answer is known.

        scan_for_index_tables returns a key for EVERY character, including
        ones with zero candidates (an empty list is a real result, not an
        omission -- see its docstring), so `hits` itself is truthy as soon as
        `ranges` is non-empty and can no longer stand in for "found
        something." The actual check has to look at whether any character's
        list is non-empty."""
        pack = load_pack("vsav")
        ranges = pa.character_ranges(self.vsav_entries)
        hits = pa.scan_for_index_tables(pack, 0x100000, 0x400000, ranges)
        self.assertEqual(set(hits), set(ranges),
                          "every character must get a row, including zero-candidate ones")
        self.assertTrue(any(hits.values()), "VSAV control found NOTHING -- mechanism is wrong")

    def test_a_zero_candidate_character_is_reported_not_dropped(self):
        """[MEASURED] 2026-08-06: 'Anita (Unused)' has a valid PalMod index
        range on VSAV but scan_for_index_tables finds no run inside it. A
        prior version of scan_for_index_tables only recorded a key when
        `found` was non-empty, so this character silently vanished from the
        result dict instead of showing up as a zero -- indistinguishable
        from "never scanned." That is what this test guards against: the
        character must appear, with an empty list, not be missing."""
        pack = load_pack("vsav")
        ranges = pa.character_ranges(self.vsav_entries)
        hits = pa.scan_for_index_tables(pack, 0x100000, 0x400000, ranges)
        self.assertIn("Anita (Unused)", hits)
        self.assertEqual(hits["Anita (Unused)"], [])

    # [FALSIFIED] 2026-08-06, see docs/palette-anchored-discovery.md. This is
    # THE acid test the capability was built to run: Ryu's and Sagat's SFA3
    # candidate sets overlap 80.2% (required <10%). The <10% bar itself is
    # correct and is NOT relaxed here -- the mechanism simply does not clear
    # it. Kept as `expectedFailure` so the falsification is executable, not
    # just prose, and so the suite stays green for regression purposes. An
    # "unexpected success" here means separation started working -- treat
    # that as news, and revisit docs/palette-anchored-discovery.md before
    # trusting it.
    @unittest.expectedFailure
    def test_non_vacuity_two_characters_must_separate(self):
        """0 hits passes every downstream check by saying nothing. Requiring
        SEPARATION is what makes a null result visible as a null result."""
        pack = load_pack("sfa3")
        ranges = pa.character_ranges(self.sfa3_entries)
        pair = {k: ranges[k] for k in ("Ryu", "Sagat")}
        hits = pa.scan_for_index_tables(pack, 0x100000, 0x400000, pair)
        ryu = {c.addr for c in hits.get("Ryu", [])}
        sagat = {c.addr for c in hits.get("Sagat", [])}
        self.assertTrue(ryu or sagat, "found nothing for either character")
        overlap = ryu & sagat
        self.assertLess(len(overlap), 0.10 * max(len(ryu | sagat), 1),
                        "Ryu and Sagat candidates do not separate")


if __name__ == "__main__":
    unittest.main()

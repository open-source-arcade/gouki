import unittest
from cps2 import palmod


class TestPalMod(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.game_dir = palmod.find_palmod() / "palmod" / "Game"
        except FileNotFoundError as e:
            raise unittest.SkipTest("no PalMod here: %s" % e)
        cls.sfa3 = palmod.parse_def(cls.game_dir / "SFA3_A_DEF.h")

    def test_sfa3_entry_count_matches_palmods_own_figure(self):
        """2896 is PalMod's nKnownPaletteCount. An earlier count of 2291 came
        from a literal-hex regex that dropped 672 computed-offset entries
        (`0x32a12 + 0x00`) and kept 67 dead #ifdef ones."""
        self.assertEqual(len(self.sfa3), 2896)

    def test_computed_offsets_are_evaluated_not_skipped(self):
        """14 of 20 CPS2 titles use arithmetic offsets. A regex misses them
        silently, which is exactly how the 2291 happened."""
        self.assertGreater(len(self.sfa3), 2291 + 600)

    def test_dead_ifdef_arrays_are_excluded(self):
        arrays = {e.array for e in self.sfa3}
        self.assertNotIn("USE_OLD_STYLE_SFA3_STAGES", " ".join(arrays))
        self.assertEqual(len({e.array for e in self.sfa3}), 302)

    def test_omitted_image_set_defaults_to_invalid_not_zero(self):
        """Field 4 omitted means 0xffff INVALID ('no sprite'), NOT 0.
        Defaulting to 0 would silently attribute 134 SFA3 entries to Ryu."""
        no_sprite = [e for e in self.sfa3 if e.image_set == palmod.INVALID_IMAGE_SET]
        self.assertEqual(len(no_sprite), 134)

    def test_ryu_xism_punch_is_the_verified_entry(self):
        entry = next(e for e in self.sfa3 if e.file_offset == 0x2C0D2)
        self.assertEqual(entry.name, "X-Ism Punch")
        self.assertEqual(entry.character, "Ryu")
        self.assertEqual(entry.byte_length, 0x20)

    def test_every_offset_shares_one_alignment_phase(self):
        """[MEASURED] all 2896 offsets are congruent to 0x12 mod 0x20, with
        zero exceptions. This is what makes palette_index well-defined."""
        residues = {e.file_offset % 0x20 for e in self.sfa3}
        self.assertEqual(residues, {0x12})

    def test_reader_is_general_vsav_parses_too(self):
        """The reader must be CPS2-general, not an SFA3 script. VSAV is what
        makes capability 2's control possible."""
        vsav = palmod.parse_def(self.game_dir / "VSAV_A_DEF.h")
        self.assertEqual(len(vsav), 4194)


if __name__ == "__main__":
    unittest.main()

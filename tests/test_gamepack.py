# tests/test_gamepack.py
import unittest
from cps2.gamepack import load_pack
from cps2.errors import MissingField


class TestGamePack(unittest.TestCase):
    def test_sfa3_declares_encryption_bounds(self):
        pack = load_pack("sfa3")
        self.assertEqual(pack.get("encryption.lower"), 0x000000)
        self.assertEqual(pack.get("encryption.upper"), 0x100000)

    def test_sfa3_part_offset_for_palmod_keyed_file(self):
        pack = load_pack("sfa3")
        self.assertEqual(pack.get("parts.sz3_09c"), 0x300000)

    def test_absent_field_raises_not_defaults(self):
        """sfa3 has no Ghidra image, so ghidra.shift MUST be absent.
        A zero default here is the exact bug that made anim_table_for()
        return 0 entries with no error in phobos."""
        pack = load_pack("sfa3")
        self.assertFalse(pack.has("ghidra.shift"))
        with self.assertRaises(MissingField):
            pack.get("ghidra.shift")

    def test_vsav_declares_the_ghidra_shift(self):
        pack = load_pack("vsav")
        self.assertEqual(
            pack.get("ghidra.shift"),
            [[0x000000, 0x15C000, 0x00],
             [0x15C000, 0x1CBE00, 0x1C],
             [0x1CBE00, 0x400000, 0xF4]],
        )

    def test_opt_returns_default_only_when_explicitly_asked(self):
        pack = load_pack("sfa3")
        self.assertIsNone(pack.opt("ghidra.shift"))
        self.assertEqual(pack.opt("ghidra.shift", []), [])


if __name__ == "__main__":
    unittest.main()

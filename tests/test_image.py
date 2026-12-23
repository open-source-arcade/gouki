import struct
import unittest
from cps2 import image
from cps2.gamepack import load_pack


class TestImage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sfa3 = load_pack("sfa3")
        image.build(cls.sfa3)

    def test_sfa3_reset_vector(self):
        raw = image.read(self.sfa3, 0, 8, view="code")
        sp, pc = struct.unpack(">II", raw)
        self.assertEqual(sp, 0x00FF8000)   # CPS2 work-RAM top
        self.assertEqual(pc, 0x0000091E)   # even, inside ROM

    def test_view_is_required_not_defaulted(self):
        """Below the encryption bound the two views are DIFFERENT BYTES.
        Neither returns an error on the wrong pick, so the pick must be
        explicit at every call site."""
        with self.assertRaises(TypeError):
            image.read(self.sfa3, 0, 8)          # no view= -> TypeError
        with self.assertRaises(image.ViewRequired):
            image.read(self.sfa3, 0, 8, view="codeview")   # neither a view nor an alias

    def test_view_names_opcode_canonical_code_is_alias(self):
        """`opcode`/`data` are canonical (the hardware/annotation convention);
        `code` is a backward-compatible alias for `opcode` returning the same
        bytes, so old call sites keep working."""
        self.assertEqual(image.normalize_view("code"), "opcode")
        self.assertEqual(image.normalize_view("opcode"), "opcode")
        self.assertEqual(image.normalize_view("data"), "data")
        self.assertEqual(image.read(self.sfa3, 0, 8, view="opcode"),
                         image.read(self.sfa3, 0, 8, view="code"))

    def test_palmod_offset_lands_on_ryus_palette(self):
        """PalMod file offset 0x2c0d2 in sz3.09c (base 0x300000) is Ryu's
        'X-Ism Punch'. Read big-endian, CPS2 palette words are 0xBRGB.
        Expect a skin ramp then white then a gi shading ramp -- a wrong base
        or wrong byte order produces noise, not this."""
        raw = image.read(self.sfa3, 0x300000 + 0x2C0D2, 0x300000 + 0x2C0F2, view="data")
        words = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, 0x20, 2)]
        self.assertEqual(words[2:7], [0x0EA7, 0x0D85, 0x0A53, 0x0842, 0x0530])
        self.assertEqual(words[7], 0x0FFF)

    def test_views_are_identical_above_the_encryption_bound(self):
        upper = self.sfa3.get("encryption.upper")
        code = image.read(self.sfa3, upper + 2, upper + 0x2000, view="code")
        data = image.read(self.sfa3, upper + 2, upper + 0x2000, view="data")
        self.assertEqual(code, data)

    def test_views_differ_below_the_encryption_bound(self):
        code = image.read(self.sfa3, 0, 0x1000, view="code")
        data = image.read(self.sfa3, 0, 0x1000, view="data")
        self.assertNotEqual(code, data)


if __name__ == "__main__":
    unittest.main()

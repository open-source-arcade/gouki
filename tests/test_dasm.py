import unittest
from cps2 import dasm
from cps2.gamepack import load_pack


class TestDasm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = load_pack("sfa3")

    def test_disassembles_the_known_throw_check(self):
        insns = dasm.disassemble(self.pack, 0x02E37C, count=6, view="code")
        self.assertEqual(insns[0].addr, 0x02E37C)
        self.assertIn("movea", insns[0].mnemonic)
        self.assertIn(0x38, insns[0].displacements)   # opponent pointer

    def test_extracts_displacements_used_by_the_verifier(self):
        insns = dasm.disassemble(self.pack, 0x02E37C, count=8, view="code")
        found = {d for i in insns for d in i.displacements}
        for expected in (0x38, 0x25D, 0xC8):
            self.assertIn(expected, found)

    def test_verify_confirms_the_worked_example(self):
        """Eight constants from peon2's sfa3 block appear at the addresses
        its own comments cite. This is the standard of proof for admission."""
        record = dasm.verify_offsets(self.pack, 0x02E422, [0x38, 0x23F, 0x25D, 0x204], view="code")
        self.assertEqual(record.verdict, "CONFIRMED")

    def test_verify_rejects_a_corrupted_offset(self):
        """NON-VACUITY. A verifier that never fails is worthless."""
        record = dasm.verify_offsets(self.pack, 0x02E422, [0x38, 0x23E, 0x25D, 0x204], view="code")
        self.assertNotEqual(record.verdict, "CONFIRMED")

    def test_verify_rejects_a_wrong_address(self):
        record = dasm.verify_offsets(self.pack, 0x02E500, [0x38, 0x23F, 0x25D, 0x204], view="code")
        self.assertEqual(record.verdict, "UNCONFIRMED")

    def test_view_is_required_not_defaulted(self):
        """Below the encryption bound the two views are DIFFERENT BYTES.
        Neither returns an error on the wrong pick, so the pick must be
        explicit at every call site -- mirrors
        tests/test_image.py::test_view_is_required_not_defaulted."""
        with self.assertRaises(TypeError):
            dasm.disassemble(self.pack, 0x02E37C, count=6)          # no view=
        with self.assertRaises(TypeError):
            dasm.iter_disassembly(self.pack, 0, 8)                  # no view=
        with self.assertRaises(TypeError):
            dasm.verify_offsets(self.pack, 0x02E422, [0x38])        # no view=
        from cps2 import image as cps2_image
        with self.assertRaises(cps2_image.ViewRequired):
            dasm.disassemble(self.pack, 0x02E37C, count=6, view="codeview")  # not a view/alias
        # `opcode` is now the canonical view name and must work; `code` is its alias.
        self.assertTrue(dasm.disassemble(self.pack, 0x02E37C, count=1, view="opcode"))


class TestRegionListing(unittest.TestCase):
    """The region-aware, symbol-substituting listing capability."""

    @classmethod
    def setUpClass(cls):
        cls.pack = load_pack("sfa3")

    def test_symbol_substitution_targets_addresses_not_displacements(self):
        # A 0x-hex operand token that is a known symbol is replaced by name.
        self.assertEqual(dasm.substitute_symbols("jmp 0x1afba", {0x1afba: "switch"}),
                         "jmp switch")
        # A decimal displacement is NOT an address and must be left untouched.
        self.assertEqual(dasm.substitute_symbols("moveaw %fp@(56),%a1", {56: "NOPE"}),
                         "moveaw %fp@(56),%a1")
        # No symbols -> operands pass through unchanged.
        self.assertEqual(dasm.substitute_symbols("jmp 0x1234", None), "jmp 0x1234")

    def test_region_roundtrip_is_byte_exact(self):
        from cps2 import image
        lo, hi = 0x02E37C, 0x02E3C0
        lines = list(dasm.disassemble_region(self.pack, lo, hi, view="opcode"))
        got = b"".join(l.raw for l in lines)
        self.assertEqual(got, image.read(self.pack, lo, hi, view="opcode"))

    def test_data_span_is_emitted_as_data_not_opcodes(self):
        from cps2 import image
        lo, hi = 0x02E37C, 0x02E3C0
        dlo, dhi = 0x02E39C, 0x02E3A8            # a range forced to DATA
        lines = list(dasm.disassemble_region(
            self.pack, lo, hi, view="opcode", data_spans=[(dlo, dhi)]))
        # Round-trip still byte-exact with a data span carved out.
        got = b"".join(l.raw for l in lines)
        self.assertEqual(got, image.read(self.pack, lo, hi, view="opcode"))
        # The span is rendered as .short/.byte, and no instruction falls inside it.
        self.assertTrue(any(l.kind == "data" and ".short" in l.text for l in lines))
        for l in lines:
            if l.kind == "insn":
                self.assertFalse(dlo <= l.addr < dhi)


if __name__ == "__main__":
    unittest.main()

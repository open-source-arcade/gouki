import unittest
from tools import deps


class TestDeps(unittest.TestCase):
    def test_cps2_and_tools_are_stdlib_only(self):
        """This property is why any tool runs on a bare clone with no venv.
        Losing it quietly would cost more than any dependency is worth."""
        self.assertEqual(deps.undeclared_third_party_imports(), [])

    def test_archival_layers_do_not_reach_into_hacks(self):
        """cps2/ and tools/ must not import from, or name paths into, hacks/ -- except the pinned
        dual-mode tools, and a pin that is no longer needed fails too."""
        self.assertEqual(deps.layer_violations(), [])

    def test_required_system_binaries_are_declared(self):
        declared = deps.declared_binaries()
        self.assertIn("mbdcps2", declared)
        self.assertIn("m68k-linux-gnu-objdump", declared)

    def test_every_declared_binary_says_what_breaks_without_it(self):
        for name, info in deps.declared_binaries().items():
            self.assertTrue(info.get("breaks"), f"{name} has no 'breaks' note")
            self.assertTrue(info.get("install"), f"{name} has no install line")


if __name__ == "__main__":
    unittest.main()

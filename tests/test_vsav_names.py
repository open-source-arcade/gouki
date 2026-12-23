"""tools/vsav_names.py and probes/nbneo/vsav-names.lua hold the same names; this keeps them the same."""
import re
import unittest
from pathlib import Path

from cps2 import dasm
from tools import vsav_names as V

LUA = Path(__file__).resolve().parent.parent / "probes" / "nbneo" / "vsav-names.lua"


def lua_tables(text: str) -> dict:
    """{TABLE: {NAME: value}} for every `N.TABLE = { NAME = 0x.., ... }` block, plus the scalar `N.NAME = 0x..`
    lines under the key None. Strips `--` comments first."""
    text = "\n".join(line.split("--", 1)[0] for line in text.splitlines())
    out = {None: {}}
    for m in re.finditer(r"^N\.([A-Z_0-9]+)\s*=\s*\{(.*?)^\}", text, re.M | re.S):
        out[m.group(1)] = {k: int(v, 16) for k, v in re.findall(r"([A-Z_0-9]+)\s*=\s*(0x[0-9A-Fa-f]+)", m.group(2))}
    for k, v in re.findall(r"^N\.([A-Z_0-9]+)\s*=\s*(0x[0-9A-Fa-f]+)", text, re.M):
        out[None][k] = int(v, 16)
    return out


class TestLuaAndPythonAgree(unittest.TestCase):
    def setUp(self):
        self.lua = lua_tables(LUA.read_text())

    def test_every_table_matches(self):
        tables = ("PLAYER", "ACTION_STATE", "STATUS_1", "SUB_STATE", "GLOBAL", "ROUTINE", "TABLE")
        self.assertEqual(set(self.lua) - {None}, set(tables), "a table exists in only one of the two files")
        for name in tables:
            with self.subTest(table=name):
                self.assertEqual(self.lua[name], V.fields(getattr(V, name)))

    def test_scalars_match(self):
        self.assertEqual(self.lua[None], {"SYSTEM_BASE": V.SYSTEM_BASE, "RETURN_TO_CSS": V.RETURN_TO_CSS})

    def test_a_disagreement_fails(self):
        """NON-VACUITY: change one value in the Lua text and the comparison must see it."""
        bad = lua_tables(LUA.read_text().replace("METER_STOCKS     = 0x109", "METER_STOCKS     = 0x10A"))
        self.assertNotEqual(bad["PLAYER"], V.fields(V.PLAYER))

    def test_player_offsets_are_unique(self):
        """PLAYER_DISPLACEMENTS inverts the table; two names on one offset would silently drop one."""
        self.assertEqual(len(V.PLAYER_DISPLACEMENTS), len(V.fields(V.PLAYER)))


class TestSubstituteDisplacements(unittest.TestCase):
    def test_names_a_player_field(self):
        self.assertEqual(dasm.substitute_displacements("#2,%fp@(265)", V.PLAYER_DISPLACEMENTS),
                         "#2,%fp@(PLAYER.METER_STOCKS)")

    def test_leaves_what_it_does_not_know(self):
        f = V.PLAYER_DISPLACEMENTS
        self.assertEqual(dasm.substitute_displacements("%fp@(332),%d0", f), "%fp@(332),%d0")       # +0x14C unnamed
        self.assertEqual(dasm.substitute_displacements("%a1@(265),%d0", f), "%a1@(265),%d0")       # not a6
        self.assertEqual(dasm.substitute_displacements("%fp@(265,%d0:w)", f), "%fp@(265,%d0:w)")   # indexed form


if __name__ == "__main__":
    unittest.main()

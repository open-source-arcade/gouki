"""Palette addresses, cross-checked between two independent sources.

THE REGRESSION THIS EXISTS FOR. `rom_palette_hex` was changed to take an
ABSOLUTE maincpu address instead of a PalMod file offset. One caller was
updated; `human_tasks.character_ism_palettes` was missed. It kept passing a
file offset, so every palette stimulus in the default-palette tasks rendered
from 0x2C0D2 -- arbitrary code -- instead of 0x32C0D2. The images came out
psychedelic, and nothing failed: no check compares rendered pixels, and the
task JSON was structurally perfect.

What makes this catchable without rendering anything is that the SAME
addresses are derivable two independent ways:

  - PalMod's per-character offsets plus the pack's [parts] base, and
  - capcomcolors' block bases, located by matching colour sets against ROM
    bytes (games/<id>/sources/capcomcolors-<id>.json).

Neither knows about the other. If they agree, the address arithmetic on both
paths is right; if a caller starts adding or omitting a base, they diverge
immediately. That is a stronger guard than asserting one path against a
golden constant, because a golden constant would just be a third copy.
"""
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from tools import human_tasks as HT  # noqa: E402
from cps2 import anim as SV  # noqa: E402

GAME = "sfa3"


def _capcomcolors_blocks():
    path = REPO_ROOT / "games" / GAME / "sources" / f"capcomcolors-{GAME}.json"
    return json.loads(path.read_text())


class TestTwoSourcesAgree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data_view = image.load(load_pack(GAME), "data")
        cls.record = _capcomcolors_blocks()

    def test_palmod_and_capcomcolors_addresses_match(self):
        blocks = self.record["blocks"]
        checked = 0
        for character, block in blocks.items():
            # capcomcolors uses PalMod's display names for most characters;
            # only compare the ones both sources name identically.
            rows = HT.character_ism_palettes(character, self.data_view)
            if not rows:
                continue
            for group, _hexstr, addr in rows:
                want = block["groups"].get(group)
                if want is None:
                    continue
                self.assertEqual(
                    "0x%06X" % addr, want,
                    f"{character} {group}: PalMod path gives 0x{addr:06X}, "
                    f"capcomcolors gives {want}")
                checked += 1
        self.assertGreater(checked, 50, "too few characters matched to be a real check")

    def test_addresses_are_in_the_palette_region(self):
        # A file offset used where an absolute address belongs lands ~0x300000
        # low -- outside any plausible palette region. This catches that even
        # for a character capcomcolors could not place.
        lowest = min(int(b["base"], 16) for b in self.record["blocks"].values())
        highest = max(int(b["base"], 16) for b in self.record["blocks"].values())
        for character in ("Ryu", "Ken", "Blanka"):
            for _group, _hexstr, addr in HT.character_ism_palettes(character, self.data_view):
                self.assertGreaterEqual(addr, lowest - 0x1000, character)
                self.assertLessEqual(addr, highest + 0x3C0, character)


class TestReversedOrder(unittest.TestCase):
    """Index v takes ROM word (16 - v) mod 16 -- see rom_palette_hex."""

    def test_ryu_x_ism_punch_is_the_measured_ramp(self):
        data_view = image.load(load_pack(GAME), "data")
        hexstr = SV.rom_palette_hex(data_view, 0x32C0D2)
        got = [hexstr[i * 3:i * 3 + 3] for i in range(16)]
        # Word 0 (the line counter) stays at index 0, the transparent slot;
        # words 15..1 fill indices 1..15.
        self.assertEqual(got[0], "580")
        self.assertEqual(got[7], "667")   # gi highlight
        self.assertEqual(got[8], "600")   # red
        self.assertEqual(got[15], "111")  # outline

    def test_index_zero_is_the_counter_word(self):
        # The counter is what makes the reversal self-consistent: it is the
        # one word that must land on the transparent index.
        data_view = image.load(load_pack(GAME), "data")
        for base in (0x32C0D2, 0x32E652, 0x330F92):
            hexstr = SV.rom_palette_hex(data_view, base)
            raw0 = (data_view[base] << 8 | data_view[base + 1]) & 0xFFF
            self.assertEqual(hexstr[0:3], "%03X" % raw0)

    def test_every_character_has_six_groups(self):
        data_view = image.load(load_pack(GAME), "data")
        for character in ("Ryu", "M. Bison", "Blanka", "Sagat"):
            rows = HT.character_ism_palettes(character, data_view)
            self.assertEqual(len(rows), 6, character)
            self.assertEqual([g for g, _h, _a in rows], HT.SFA3_ISM_PALETTE_GROUPS)

    def test_groups_are_0xa0_apart(self):
        data_view = image.load(load_pack(GAME), "data")
        rows = HT.character_ism_palettes("Ryu", data_view)
        addrs = [a for _g, _h, a in rows]
        self.assertEqual([b - a for a, b in zip(addrs, addrs[1:])], [0xA0] * 5)


if __name__ == "__main__":
    unittest.main()

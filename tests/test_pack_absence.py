"""VSAV must FAIL, loudly, on constants nobody has measured for it.

This is the "absent, not zero" rule (CLAUDE.md #1) turned into a test. The
animation and hitbox addresses are not constants of the CPS2 kernel -- they
are addresses in one program. SFA3 declares them because they were measured
from SFA3's ROM; VSAV declares none, and the correct behaviour there is
`MissingField`, not a silent fallback onto SFA3's numbers.

The failure mode this guards against is specific and has a precedent in
phobos: a reader that defaults a missing field to zero returns a confident,
wrong answer instead of an error. If someone ever "fixes" a VSAV crash by
copying SFA3's `[anim]` block across, or by switching a `pack.get()` to
`pack.opt(..., 0)`, these tests fail -- which is the point.
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2.errors import MissingField  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

# Every field tools/anim_from_rom.py resolves from the pack. If that module
# grows another, add it here -- the list is the contract.
ANIM_FIELDS = [
    "anim.frame_stride", "anim.offset_table", "anim.bank_table",
    "anim.bank_setter", "anim.bank_table_count", "anim.header_max",
    "anim.traced_headers", "anim.demo.table", "anim.demo.entries",
]
BOX_FIELDS = [
    "boxes.table_c", "boxes.table_c_count", "boxes.variant_offsets",
    "boxes.slots", "boxes.shift",
]
# The palette-table geometry. A palette LINE is 16 words in any CPS2 game,
# but lines-per-group and groups-per-character are properties of one game's
# table -- SFA3 has 3 ISMs x 2 buttons because SFA3 has ISMs.
CAPCOMCOLORS_FIELDS = [
    "capcomcolors.page", "capcomcolors.line_stride", "capcomcolors.group_stride",
    "capcomcolors.block_stride", "capcomcolors.group_order",
]


class TestSfa3DeclaresThem(unittest.TestCase):
    def test_sfa3_has_every_anim_field(self):
        pack = load_pack("sfa3")
        for field in ANIM_FIELDS + BOX_FIELDS + CAPCOMCOLORS_FIELDS:
            self.assertIsNotNone(pack.get(field), field)


class TestVsavDoesNotDeclareThem(unittest.TestCase):
    def test_vsav_raises_on_anim_fields(self):
        pack = load_pack("vsav")
        for field in ANIM_FIELDS:
            with self.assertRaises(MissingField, msg=f"{field} must be ABSENT for vsav"):
                pack.get(field)

    def test_vsav_raises_on_box_fields(self):
        pack = load_pack("vsav")
        for field in BOX_FIELDS:
            with self.assertRaises(MissingField, msg=f"{field} must be ABSENT for vsav"):
                pack.get(field)

    def test_vsav_raises_on_capcomcolors_fields(self):
        pack = load_pack("vsav")
        for field in CAPCOMCOLORS_FIELDS:
            with self.assertRaises(MissingField, msg=f"{field} must be ABSENT for vsav"):
                pack.get(field)

    def test_missing_field_names_the_field_and_the_source(self):
        # An error that does not say WHICH field and WHERE it should have been
        # declared sends the reader hunting; that is half the value here.
        pack = load_pack("vsav")
        with self.assertRaises(MissingField) as ctx:
            pack.get("anim.bank_table")
        message = str(ctx.exception)
        self.assertIn("anim.bank_table", message)
        self.assertIn("vsav", message)

    def test_char_id_is_shared_and_present_for_both(self):
        # The counter-example: [char_id] IS declared by both games, which is
        # why anim_from_rom's own duplicate CHAR_ID_TABLE constant was
        # deletable rather than movable.
        for game in ("sfa3", "vsav"):
            self.assertIsNotNone(load_pack(game).get("char_id.table_base"), game)


if __name__ == "__main__":
    unittest.main()

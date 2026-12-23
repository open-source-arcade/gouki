import unittest
from cps2.gamepack import load_pack
from tools import control


class TestControl(unittest.TestCase):
    def test_sfa3_view_diff(self):
        below, above = control.view_diff(load_pack("sfa3"))
        self.assertEqual(below, 1044473)
        self.assertEqual(above, 2)

    def test_vsav_view_diff_reproduces_phobos(self):
        """phobos states 1,044,428 of 1,048,576. If a ported reader cannot
        reproduce this on the game whose answer is KNOWN, it must not be
        trusted on the game whose answer is not."""
        pack = load_pack("vsav")
        below, above = control.view_diff(pack)
        self.assertEqual(below, pack.get("control.code_data_diff_below"))
        self.assertEqual(below, 1044428)
        self.assertEqual(above, pack.get("control.code_data_diff_above"))

    def test_vsav_abs_branch_scan_reproduces_phobos(self):
        pack = load_pack("vsav")
        below, above = control.abs_branch_scan(pack)
        self.assertEqual(below, pack.get("control.abs_branch_below"))
        self.assertEqual(below, 11075)
        self.assertEqual(above, pack.get("control.abs_branch_above"))
        self.assertEqual(above, 11)

    def test_raw_view_is_the_negative_control(self):
        """The same scan over the RAW image must find almost nothing valid.
        Without this, 'the scan found 11,075 branches' is indistinguishable
        from 'the scan found 11,075 coincidences'."""
        pack = load_pack("sfa3")
        code_valid = control.abs_branch_validity(pack, view="code")
        data_valid = control.abs_branch_validity(pack, view="data")
        self.assertGreater(code_valid, 0.95)
        self.assertLess(data_valid, 0.30)


if __name__ == "__main__":
    unittest.main()

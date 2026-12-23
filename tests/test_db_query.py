"""cps2/db/query.py: the number readers are big-endian, signed where asked, refuse a view that is not code/data,
and return NULL (None) rather than a number when the read runs off the end."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.db import query  # noqa: E402


class TestQuery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "q.sqlite"
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE rom (game TEXT, view TEXT, bytes BLOB)")
        c.execute("INSERT INTO rom VALUES ('g', 'data', ?)", (bytes([0x12, 0x34, 0xFF, 0xFE, 0x00, 0x01]),))
        c.commit()
        c.close()
        self.c = query.connect(path)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def q(self, sql):
        return self.c.execute(sql).fetchone()[0]

    def test_big_endian_and_sign(self):
        self.assertEqual(self.q("SELECT rom_u16('g', 'data', 0)"), 0x1234)
        self.assertEqual(self.q("SELECT rom_s16('g', 'data', 2)"), -2)
        self.assertEqual(self.q("SELECT rom_u32('g', 'data', 2)"), 0xFFFE0001)
        self.assertEqual(self.q("SELECT u8(bytes, 1) FROM rom"), 0x34)

    def test_off_the_end_is_null_not_zero(self):
        self.assertIsNone(self.q("SELECT rom_u32('g', 'data', 4)"))
        self.assertIsNone(self.q("SELECT rom_u8('g', 'data', -1)"))

    def test_view_is_required(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.q("SELECT rom_u8('g', 'raw', 0)")

    def test_pixel(self):
        self.assertEqual(self.c.execute("SELECT px(?, 1, 2)", (bytes(range(256)),)).fetchone()[0], 33)


if __name__ == "__main__":
    unittest.main()

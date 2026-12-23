"""The atlas encoder, checked against the decoder that already existed.

`cps2/png.py`'s decoder was written first, to read phobos's published
`ROM_ATLAS`, and `gfx.pixel_nibbles_selfcheck()` already proves it agrees
with phobos byte-for-byte. That makes it a genuinely independent oracle for
the encoder added later: if `encode -> load` is the identity, the encoder
writes the same format phobos does.

These tests use synthetic pixel data so they run without a ROM. The
ROM-scale proof (all 12,539 real SFA3 tiles round-tripping, and the 2.80x
size measurement) lives in `tools/check_all.py`'s atlas step, which has the
ROM available.
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import atlas, png  # noqa: E402


def _ramp(width: int, height: int) -> bytes:
    return bytes((x * 7 + y * 3) % 16 for y in range(height) for x in range(width))


class TestPngCodec(unittest.TestCase):
    def test_round_trip_is_identity(self):
        w, h = 64, 48
        idx = _ramp(w, h)
        W, H, pal, back = png.load_png_indexed4(png.encode_png_indexed4(w, h, idx))
        self.assertEqual((W, H), (w, h))
        self.assertEqual(bytes(back), idx)
        self.assertEqual(pal, png.gray17_palette())

    def test_odd_width_packs_and_unpacks(self):
        # An odd width leaves a half-used byte at the end of every row --
        # the case a nibble packer gets wrong.
        w, h = 15, 3
        idx = _ramp(w, h)
        W, H, _, back = png.load_png_indexed4(png.encode_png_indexed4(w, h, idx))
        self.assertEqual((W, H), (w, h))
        self.assertEqual(bytes(back), idx)

    def test_gray17_spans_the_full_range(self):
        pal = png.gray17_palette()
        self.assertEqual(len(pal), 16)
        self.assertEqual(pal[0], (0, 0, 0))
        self.assertEqual(pal[15], (255, 255, 255))
        # Every level must be recoverable by round(v/17) -- this is what the
        # browser-side index recovery relies on.
        for i, (r, _g, _b) in enumerate(pal):
            self.assertEqual(round(r / 17), i)

    def test_no_colour_management_chunks(self):
        # A gAMA/sRGB/iCCP chunk invites the browser to transform samples on
        # the way to the canvas, which would corrupt the recovered index.
        blob = png.encode_png_indexed4(8, 8, _ramp(8, 8))
        for tag in (b"gAMA", b"sRGB", b"iCCP"):
            self.assertNotIn(tag, blob)

    def test_rejects_out_of_range_index(self):
        with self.assertRaises(ValueError):
            png.encode_png_indexed4(2, 1, bytes([0, 16]))

    def test_rejects_wrong_length(self):
        with self.assertRaises(ValueError):
            png.encode_png_indexed4(4, 4, b"\x00" * 15)


class TestAtlas(unittest.TestCase):
    def _fake_nibbles(self, tile_count: int) -> bytes:
        # cps2.gfx.tile_pixels slices [n*256:(n+1)*256]; a byte array shaped
        # that way is all this needs.
        return bytes((t + p) % 16 for t in range(tile_count) for p in range(256))

    def test_every_tile_round_trips(self):
        nib = self._fake_nibbles(200)
        want = {3, 7, 8, 100, 199}
        blob, index = atlas.build_atlas(nib, want, cols=4)
        _w, _h, _pal, idx = png.load_png_indexed4(blob)
        self.assertEqual(index["tiles"], sorted(want))
        for slot, abs_tile in enumerate(index["tiles"]):
            self.assertEqual(atlas.unpack_tile(idx, index, slot),
                             nib[abs_tile * 256:(abs_tile + 1) * 256],
                             f"tile {abs_tile} (slot {slot}) did not round-trip")

    def test_tiles_are_sorted_for_reproducibility(self):
        nib = self._fake_nibbles(20)
        a, ia = atlas.build_atlas(nib, {5, 1, 9}, cols=8)
        b, ib = atlas.build_atlas(nib, [9, 1, 5], cols=8)
        self.assertEqual(ia["tiles"], [1, 5, 9])
        self.assertEqual(a, b, "atlas output depends on input ordering")

    def test_partial_last_row_is_padded_not_ragged(self):
        nib = self._fake_nibbles(20)
        _blob, index = atlas.build_atlas(nib, {0, 1, 2}, cols=2)
        self.assertEqual(index["width"], 2 * 16)
        self.assertEqual(index["height"], 2 * 16)   # 3 tiles, 2 cols -> 2 rows

    def test_padding_is_transparent(self):
        nib = self._fake_nibbles(20)
        blob, index = atlas.build_atlas(nib, {0, 1, 2}, cols=2)
        _w, _h, _pal, idx = png.load_png_indexed4(blob)
        # slot 3 does not exist; its area must be index 0 (transparent)
        self.assertEqual(set(atlas.unpack_tile(idx, index, 3)), {0})

    def test_empty_atlas_raises(self):
        with self.assertRaises(ValueError):
            atlas.build_atlas(b"", set())

    def test_data_uri_prefix(self):
        nib = self._fake_nibbles(4)
        blob, _ = atlas.build_atlas(nib, {0}, cols=1)
        self.assertTrue(atlas.data_uri(blob).startswith("data:image/png;base64,"))


if __name__ == "__main__":
    unittest.main()

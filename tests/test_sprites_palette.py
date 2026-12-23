"""cps2/palette.py and cps2/sprites.py: the measured rules, pinned so a refactor cannot quietly change them."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import palette, sprites  # noqa: E402


class TestPalette(unittest.TestCase):
    def test_index_to_rom_word(self):
        # empty -> the header word 0 (never drawn); index 15 -> word 1 (the outline); index 1 -> word 15
        self.assertEqual(palette.rom_word_for_index(0), 0)
        self.assertEqual(palette.rom_word_for_index(15), 1)
        self.assertEqual(palette.rom_word_for_index(1), 15)

    def test_ram_rom_offset_and_keys(self):
        rom = list(range(0x100, 0x110))                 # word 0 = header
        ram = [0xF000 | w for w in rom[1:]] + [0xF000]  # entry k = ROM word k + 1, brightness F
        self.assertEqual(palette.rom_word_for_ram_entry(0), 1)
        self.assertEqual(palette.colours_key(rom), palette.ram_key(ram))

    def test_colour(self):
        self.assertEqual(palette.rgb(0x0F80), (255, 136, 0))
        self.assertIsNone(palette.colour_for_index([0] * 16, 0))


class TestSprites(unittest.TestCase):
    def test_block_wraps_within_row(self):
        self.assertEqual(sprites.block_tiles(0x10E, 3, 2), [0x10E, 0x10F, 0x100, 0x11E, 0x11F, 0x110])

    def test_flip_is_a_mirror(self):
        tiles = {0: bytes([1] + [0] * 255)}               # one pixel at the tile's top-left
        p = [sprites.Piece(tile=0, w=1, h=1, x=5, y=0)]
        plain = sprites.compose(p, 0, lambda t: tiles[t])
        flipped = sprites.compose(p, 0, lambda t: tiles[t], flip_x=True)
        self.assertEqual(list(plain), [(5, 0)])
        self.assertEqual(list(flipped), [(-5 - 16 + 15, 0)])   # screen_x = -x - width, pixel mirrored

    def test_ctrl_flips_inside_the_piece_box(self):
        # one pixel at a 2x1 block's top-left: a ctrl flip mirrors it in the block and leaves the block where it is
        tiles = {0: bytes([1] + [0] * 255), 1: bytes(256)}
        at = lambda ctrl, **k: list(sprites.compose([sprites.Piece(0, 2, 1, 5, 7, ctrl)], 0, lambda t: tiles[t], **k))
        self.assertEqual(at(0x00), [(5, 7)])
        self.assertEqual(at(0x20), [(5 + 31, 7)])
        self.assertEqual(at(0x40), [(5, 7 + 15)])
        self.assertEqual(at(0x60), [(5 + 31, 7 + 15)])
        self.assertEqual(at(0x20, flip_x=True), [(-5 - 32, 7)])      # the two X flips cancel; the box is reflected

    def test_ctrl_line(self):
        tiles = {0: bytes([5] * 256)}
        p = [sprites.Piece(0, 1, 1, 0, 0, 0x22)]
        self.assertEqual(p[0].line, 2)
        self.assertEqual(sprites.compose(p, 0, lambda t: tiles[t])[(0, 0)], 5)
        self.assertEqual(sprites.compose(p, 0, lambda t: tiles[t], with_line=True)[(0, 0)], 0x25)

    def test_decode_reads_ctrl(self):
        rom = bytes.fromhex("0002" "0002" "0000" "0000000E" "1234" "01" "41" "FFF6" "0004")
        u8 = rom.__getitem__
        u16 = lambda a: int.from_bytes(rom[a:a + 2], "big")
        u32 = lambda a: int.from_bytes(rom[a:a + 4], "big")
        pieces, ok = sprites.decode_sprite_list(u8, u16, u32, 0, sprites.Layout(5, 2, 6, 10, 4, 4))
        self.assertEqual((pieces, ok), ([sprites.Piece(0x1234, 2, 1, -10, 4, 0x41)], True))

    def test_overlap_default_is_the_measured_rule(self):
        # later on top: measured against the emulator's picture (cps2/sprites.py OVERLAP)
        tiles = {0: bytes([1] * 256), 1: bytes([2] * 256)}
        p = [sprites.Piece(0, 1, 1, 0, 0), sprites.Piece(1, 1, 1, 0, 0)]
        self.assertEqual(sprites.compose(p, 0, lambda t: tiles[t])[(0, 0)], 2)

    def test_overlap_rule_is_explicit(self):
        tiles = {0: bytes([1] * 256), 1: bytes([2] * 256)}
        p = [sprites.Piece(0, 1, 1, 0, 0), sprites.Piece(1, 1, 1, 0, 0)]
        self.assertEqual(sprites.compose(p, 0, lambda t: tiles[t], on_top="earlier")[(0, 0)], 1)
        self.assertEqual(sprites.compose(p, 0, lambda t: tiles[t], on_top="later")[(0, 0)], 2)
        with self.assertRaises(ValueError):
            sprites.compose(p, 0, lambda t: tiles[t], on_top="guess")


if __name__ == "__main__":
    unittest.main()

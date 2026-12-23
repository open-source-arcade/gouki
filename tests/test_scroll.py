"""cps2/scroll.py redraws VSAV's scroll layers exactly as the emulator does -- and each rule, broken, is caught.

Fixture: tests/data/vsav-scroll-frame.json, one frame of vsavj_p1_morrigan (stage 0x08) captured by
probes/nbneo/scroll-frame.lua and packed by tools/scroll_fixture.py: video RAM and registers after the step, palette
RAM before it, and the picture with only scroll1 / scroll2 / scroll3 / all three switched on (sprites off).
"""
import base64
import json
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, scroll  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

FIXTURE = ROOT / "tests" / "data" / "vsav-scroll-frame.json"
MASK = {"scroll1": "2", "scroll2": "4", "scroll3": "8"}
ALL_LAYERS = "14"


def unpack(s):
    return zlib.decompress(base64.b64decode(s))


class TestScroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = json.loads(FIXTURE.read_text())
        cls.video, cls.pal = unpack(d["video"]), unpack(d["palette_prev"])
        cls.regs = {m: unpack(r) for m, r in d["regs"].items()}
        cls.frames = {m: unpack(f) for m, f in d["frames"].items()}
        pack = load_pack("vsav")
        nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
        cls.read = staticmethod(scroll.tile_reader(lambda t: gfx.tile_pixels(nib, t), pack.get("stage.gfx_scroll_off"),
                                      len(nib) // 256))
        cls.order = scroll.layers_from_pack(pack)

    def score(self, img, mask):
        """(drawn pixels matching the picture, drawn pixels, picture pixels left undrawn that are not black)."""
        fr = self.frames[mask]
        px = lambda x, y: tuple(fr[3 * (y * scroll.SCREEN_W + x):3 * (y * scroll.SCREEN_W + x) + 3])
        good = sum(1 for (x, y), c in img.items() if px(x, y) == c)
        stray = sum(1 for y in range(scroll.SCREEN_H) for x in range(scroll.SCREEN_W)
                    if (x, y) not in img and px(x, y) != (0, 0, 0))
        return good, len(img), stray

    def layer(self, layer, **kw):
        m = MASK[layer]
        return self.score(scroll.layer_rgb(self.video, self.regs[m], kw.pop("pal", self.pal), layer, self.read, **kw),
                          m)

    def test_each_layer_is_pixel_exact(self):
        for layer in scroll.LAYERS:
            with self.subTest(layer=layer):
                good, n, stray = self.layer(layer)
                self.assertGreater(n, 10000)
                self.assertEqual((good, stray), (n, 0))

    def test_all_three_in_the_frames_own_order(self):
        img = scroll.background_rgb(self.video, self.regs[ALL_LAYERS], self.pal, self.read, *self.order)
        good, n, stray = self.score(img, ALL_LAYERS)
        self.assertEqual((good, stray), (n, 0))

    # each measured rule, broken, must lose most of the picture (CLAUDE.md rule 4)

    def test_fails_in_reverse_order(self):
        layers = scroll.draw_order(self.regs[ALL_LAYERS], *self.order)
        self.assertEqual(len(layers), 3)
        img = {}
        for layer in reversed(layers):
            img.update(scroll.layer_rgb(self.video, self.regs[ALL_LAYERS], self.pal, layer, self.read))
        good, n, _ = self.score(img, ALL_LAYERS)
        self.assertLess(good, n * 3 // 4)

    def test_fails_with_the_wrong_index_rule(self):
        orig = scroll.palette.ram_entry_for_index
        scroll.palette.ram_entry_for_index = lambda v: v
        try:
            good, n, _ = self.layer("scroll1")
        finally:
            scroll.palette.ram_entry_for_index = orig
        self.assertLess(good, n // 10)

    def test_fails_without_row_scroll(self):
        good, n, _ = self.layer("scroll2", rowscroll=False)
        self.assertLess(good, n // 2)

    def test_fails_with_the_same_frames_palette(self):
        same = self.video[0xC000:0xC000 + len(self.pal)]
        self.assertNotEqual(same, self.pal)
        good, n, _ = self.layer("scroll2", pal=same)
        self.assertLess(good, n)

    def test_fails_with_the_boot_map_bases(self):
        # scroll2 drawn from 0x904000 (the CPS2 boot map) instead of the 0x908000 VSAV programs
        regs = bytearray(self.regs[MASK["scroll2"]])
        regs[scroll.REG_MAP_BASE["scroll2"]:scroll.REG_MAP_BASE["scroll2"] + 2] = (0x9040).to_bytes(2, "big")
        img = scroll.layer_rgb(self.video, bytes(regs), self.pal, "scroll2", self.read)
        good, n, _ = self.score(img, MASK["scroll2"])
        self.assertLess(good, n // 2)


if __name__ == "__main__":
    unittest.main()

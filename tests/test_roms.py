import unittest
from cps2.gamepack import load_pack
from cps2 import roms


class TestRoms(unittest.TestCase):
    def test_finds_rom_repo_by_content_not_hardcoded_path(self):
        repo = roms.find_rom_repo()
        self.assertTrue((repo / "sfa3.zip").exists())
        self.assertTrue((repo / "vsavj.zip").exists())

    def test_sfa3_maincpu_has_eight_parts_totalling_4mb(self):
        pack = load_pack("sfa3")
        ops = roms.region_map(pack)["maincpu"]["operations"]
        loads = [o for o in ops if o["type"] == "load"]
        self.assertEqual(len(loads), 8)
        self.assertEqual(sum(o["length"] for o in loads), 0x400000)

    def test_derived_part_offsets_agree_with_the_game_pack(self):
        """roms.json is the authoritative source; game.toml is a committed
        copy. Audit the copy against the source -- the shape CLAUDE.md says
        keeps paying off. sz3.09c at 0x300000 is what PalMod's offsets
        depend on, so a disagreement here silently breaks capability 2."""
        pack = load_pack("sfa3")
        derived = roms.part_offsets(pack)
        self.assertEqual(derived["sz3.09c"], 0x300000)
        for filename, offset in derived.items():
            key = "parts." + filename.replace(".", "_")
            self.assertEqual(pack.get(key), offset, f"{filename} disagrees")

    def test_vsav_part_offsets_also_agree(self):
        pack = load_pack("vsav")
        for filename, offset in roms.part_offsets(pack).items():
            key = "parts." + filename.replace(".", "_")
            self.assertEqual(pack.get(key), offset, f"{filename} disagrees")


if __name__ == "__main__":
    unittest.main()

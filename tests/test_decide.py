"""cps2/decide.py: which checks lead to which call.

    python3 -m unittest tests.test_decide        # PASS = OK. The first test needs the ROMs (GOUKI_ROMS) and SKIPS by name without; about 4 s
"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import dasm, decide, roms  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402


class Small:
    """a program given as bytes"""
    def __init__(self, text):
        self.code = self.data = bytes.fromhex(text.replace(" ", ""))
        found = dasm.disassemble_bytes(self.code, 0)
        self.insns = {i.addr: (i, j.addr) for i, j in zip(found, found[1:])}

    def at(self, pc):
        return self.insns[pc]

    def read(self, view, at, size):
        return int.from_bytes(self.data[at:at + size], "big")


D0 = {0x9ED8: lambda reg: reg("d0")}
FIELD = (6, 0x10, 1)


class TestDecide(unittest.TestCase):
    def test_the_game_agrees(self):
        try:
            roms.rom_zip(load_pack("xmcota"))
        except FileNotFoundError as e:
            self.skipTest("no ROMs: %s" % e)
        r = subprocess.run([sys.executable, str(ROOT / "tools/xmcota_decisions.py")], capture_output=True, text=True, timeout=90)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_check_that_matters_and_one_that_does_not(self):
        # tstb fp@(2); bnes +4; addqw #1,fp@(4)    a check that only counts something
        # moveq #1,d0; cmpib #5,fp@(16); bcss +8; movel #0x80000,fp@(28) [8 bytes, which objdump prints on two lines]; moveq #2,d0; jsr 0x9ed8
        p = Small("4a2e0002 6604 526e0004 7001 0c2e00050010 650a 2d7c00080000001c 7002 4eb900009ed8 4e75 4e75")
        t = decide.decide(p, 0, D0)
        self.assertEqual(t, ("split", FIELD, [(frozenset(range(5)), ("leaf", 1)), (frozenset(range(5, 256)), ("leaf", 2))]))
        self.assertEqual(decide.questions(t), {FIELD})
        self.assertEqual([decide.follow(t, lambda f: n)[1] for n in (0, 4, 5, 255)], [1, 1, 2, 2])

    def test_two_fields_against_each_other_are_not_guessed(self):
        # moveb fp@(16),d1; moveq #1,d0; cmpb fp@(17),d1; beqs +2; moveq #2,d0; jsr 0x9ed8
        p = Small("122e0010 7001 b22e0011 6702 7002 4eb900009ed8 4e75 4e75")
        t = decide.decide(p, 0, D0)
        self.assertEqual(t[0], "either")
        self.assertIsNone(decide.follow(t, lambda f: 0))


if __name__ == "__main__":
    unittest.main()

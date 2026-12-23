"""Crash capture reading (cps2/crash.py, tools/crash_report.py, cps2/db/typed/crashes.py). Every check here is made to
fail once: the sample check under --sabotage, the call decoder on bytes that are not a call, the DB counts after a
deleted row."""
import json
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

from cps2 import crash
from cps2.gamepack import repo_root

ROOT = repo_root()
SAMPLES = ROOT / "tests" / "data" / "crash-samples"
_PORT_DB = []


def _port_db() -> Path:
    """a throwaway database holding only what the ports builder makes from the hack's committed files -- the same
    port_* tables the real fact DB has, without building all of it."""
    if _PORT_DB:
        return _PORT_DB[0]
    import atexit
    import tempfile
    from cps2.db.typed import ports
    from cps2.gamepack import load_pack
    tmp = tempfile.TemporaryDirectory(prefix="gouki-crash-test-")
    atexit.register(tmp.cleanup)
    path = Path(tmp.name) / "ports.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE doc (path TEXT PRIMARY KEY, format TEXT, json TEXT)")
    for f in sorted(ROOT.glob("hacks/*/ports/*.json")) + sorted(ROOT.glob("hacks/*/data/*.json")):
        conn.execute("INSERT INTO doc VALUES (?, 'json', ?)", (f.relative_to(ROOT).as_posix(), f.read_text()))
    conn.executescript(ports.SCHEMA)

    class Ctx:
        problems = []

        def doc(self, p):
            r = conn.execute("SELECT json FROM doc WHERE path = ?", (p,)).fetchone()
            return json.loads(r[0]) if r else None

        def docs(self, like):
            return [(p, json.loads(j)) for p, j in
                    conn.execute("SELECT path, json FROM doc WHERE path LIKE ? ORDER BY path", (like,))]
    ports.build(conn, load_pack("vsav"), Ctx())
    conn.commit()
    conn.close()
    _PORT_DB.append(path)
    return path


class TestCrashReport(unittest.TestCase):
    def test_check_passes_and_sabotage_fails(self):
        tool = [sys.executable, str(ROOT / "tools" / "crash_report.py"), "--check"]
        self.assertEqual(subprocess.run(tool, cwd=ROOT, capture_output=True).returncode, 0)
        r = subprocess.run(tool + ["--sabotage"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("save block vs registers", r.stdout)

    def test_call_decoder(self):
        cap = {"code_windows": [{"base": "0x00008E20", "hex": "4E71" "6100 0118".replace(" ", "") + "4E75"},
                                {"base": "0x00009410", "hex": "00000000" "0000" "4EB9 0002 207E".replace(" ", "")},
                                {"base": "0x00001000", "hex": "4E71 4E71 4E71".replace(" ", "")}]}
        code = crash.CodeBytes(cap)
        c = crash.call_before(code, 0x8E26)
        self.assertEqual((c["insn"], c["at"], c["target"]), ("bsr.w", 0x8E22, 0x8F3C))
        c = crash.call_before(code, 0x941C)
        self.assertEqual((c["insn"], c["target"]), ("jsr abs.l", 0x2207E))
        self.assertIsNone(crash.call_before(code, 0x1006))           # nops: not a call -- the decoder must say so
        self.assertIsNone(crash.call_before(code, 0x7000))           # no captured bytes: absent, not a guess

    def test_classes_on_vsavjx(self):
        s = crash.Symbols.for_capture({"game": {"set": "vsavjx"}}, db=_port_db())
        self.assertIsNone(s.port_absent)
        self.assertEqual(s.describe(0xA54CE2).cls, "donor")           # huitzil handler block 0x054C9C..0x0574CE
        self.assertEqual(s.describe(0xA1E86D).cls, "donor-unported")
        self.assertEqual(s.describe(0x01AFB0).cls, "hack-patched")    # _engine-vsavj.json player-object draw hook
        self.assertEqual(s.describe(0x02947E).cls, "thunk")           # huitzil-thunk-patch.json `new`
        self.assertEqual(s.describe(0x017C52).cls, "stock")
        self.assertEqual(s.describe(0xFF8400).cls, "unknown")

    def test_no_port_facts_is_absent_not_stock(self):
        """made to fail once, by construction: without the port tables nothing on vsavjx may read as plain stock."""
        s = crash.Symbols.for_capture({"game": {"set": "vsavjx"}}, db=False)
        self.assertTrue(s.port_absent)
        self.assertEqual(s.describe(0x017C52).cls, "stock?")
        self.assertEqual(s.describe(0xA54CE2).cls, "donor-image")

    def test_vsavj_has_no_hack_classes(self):
        s = crash.Symbols.for_capture({"game": {"set": "vsavj"}}, db=False)
        self.assertEqual(s.describe(0xA54CE2).cls, "unknown")
        self.assertEqual(s.describe(0x01AFB0).cls, "stock")

    def test_saved_block_matches_registers_in_every_sample(self):
        for d in SAMPLES.iterdir():
            self.assertEqual(crash.saved_block_check(crash.load(d)), [], d.name)

    def test_report_names_the_fault(self):
        cap = crash.load(SAMPLES / "vsavjx-linef-real")
        import importlib.util
        spec = importlib.util.spec_from_file_location("crash_report", ROOT / "tools" / "crash_report.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        text = mod.report(cap, crash.Symbols.for_capture(cap, db=_port_db()))
        self.assertIn("FAULT  LINEF (number 9, stub 0x000140)", text)
        self.assertIn("donor-unported", text)


class TestCrashTables(unittest.TestCase):
    """the typed builder on the two samples, in a throwaway database holding only what it reads."""

    def setUp(self):
        from cps2.db.typed import crashes
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE doc (path TEXT PRIMARY KEY, format TEXT, json TEXT)")
        for d in sorted(SAMPLES.iterdir()):
            self.conn.execute("INSERT INTO doc VALUES (?, 'json', ?)", (
                "games/vsav/crashes/%s/capture.json" % d.name, (d / "capture.json").read_text()))
        self.conn.executescript(crashes.SCHEMA)

        class Ctx:
            problems = []

            def docs(_self, like):
                return [(p, json.loads(j)) for p, j in
                        self.conn.execute("SELECT path, json FROM doc WHERE path LIKE ? ORDER BY path", (like,))]

        class Pack:
            id = "vsav"
        crashes.build(self.conn, Pack(), Ctx())

    def test_rows_and_counts(self):
        from cps2.db import known
        self.assertEqual(self.conn.execute("SELECT count(*) FROM crash").fetchone()[0], 2)
        self.assertEqual(self.conn.execute("SELECT printf('%06X', stacked_pc) FROM crash WHERE fault_name='linef'")
                         .fetchone()[0], "A1E86D")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM crash_stack WHERE validated").fetchone()[0], 4)
        self.assertEqual(known.crash_counts(self.conn, "vsav"), [])
        self.conn.execute("DELETE FROM crash_stack WHERE rowid = (SELECT min(rowid) FROM crash_stack)")
        self.assertTrue(known.crash_counts(self.conn, "vsav"))       # made to fail once


if __name__ == "__main__":
    unittest.main()

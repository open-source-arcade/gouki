"""tools/db_publish.py + tools/range_serve.py: a publish passes its integrity check, a tampered one fails it, and the
test server answers Range requests with 206 and exactly the bytes asked for.

Runs on a tiny SQLite built here (never the 400 MB build). The site half (explorer.json, the page, the vendored
sql.js-httpvfs) needs the real database and the pinned tarball; it is exercised by `python3 tools/db_publish.py
--out DIR`, not here -- except the vendor pin, which must refuse a file whose sha256 differs.
"""
import hashlib
import json
import sqlite3
import sys
import tempfile
import time
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import db_publish  # noqa: E402
import range_serve  # noqa: E402


def make_source(path: Path, head="abc123", page_size=1024):
    c = sqlite3.connect(path)
    c.execute("PRAGMA page_size = %d" % page_size)
    c.execute("CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("INSERT INTO build_info VALUES ('head', ?)", (head,))
    c.execute("CREATE TABLE character (game TEXT, char_id INTEGER, name TEXT)")
    c.executemany("INSERT INTO character VALUES ('vsav', ?, ?)", [(i, "c%02d" % i) for i in range(30)])
    c.execute("CREATE TABLE rom (game TEXT, view TEXT, bytes BLOB)")
    c.execute("INSERT INTO rom VALUES ('vsav', 'data', ?)", (bytes(range(256)) * 64,))
    c.execute("CREATE VIEW named AS SELECT name FROM character WHERE char_id < 5")
    c.commit()
    c.close()


class TestPublish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.src = self.dir / "src.sqlite"
        make_source(self.src)
        self.out = self.dir / "site"
        self.manifest = db_publish.publish(self.src, self.out, site=False, log=lambda *a: None)

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self, **kw):
        return db_publish.check(self.out, self.src, site=False, **kw)

    def test_publish_passes_its_check(self):
        self.assertEqual(self.problems(), [])
        m = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual(m["page_size"], 4096)                  # converted from the source's 1024
        self.assertEqual(m["journal_mode"], "delete")
        self.assertEqual(m["tables"], {"build_info": 1, "character": 30, "rom": 1})
        self.assertEqual(m["source_build_head"], "abc123")
        self.assertEqual(m["sha256"], hashlib.sha256((self.out / "resavior.sqlite").read_bytes()).hexdigest())

    def test_answerers_address_is_not_published(self):
        """Pass: no byte of the published file holds the address, and nothing else about the values changes."""
        a = "some.one@example.com"
        c = sqlite3.connect(self.src)
        c.execute("CREATE TABLE file (path TEXT PRIMARY KEY, bytes BLOB, note TEXT)")
        c.execute("INSERT INTO file VALUES ('a.json', ?, NULL)", (b'{"answered_by": "%s", "n": 1}' % a.encode(),))
        c.execute("INSERT INTO file VALUES ('b.py', NULL, ?)", ("BY = '%s' # \u2014" % a,))
        c.commit()
        c.close()
        self.assertIn(a.encode(), self.src.read_bytes())
        db_publish.publish(self.src, self.out, site=False, log=lambda *x: None)
        self.assertNotIn(a.encode(), (self.out / "resavior.sqlite").read_bytes())
        c = sqlite3.connect(self.out / "resavior.sqlite")
        got = c.execute("SELECT bytes, note FROM file ORDER BY path").fetchall()
        c.close()
        self.assertEqual(got[0], (b'{"answered_by": "(address removed)   ", "n": 1}', None))
        self.assertEqual(got[1], (None, "BY = '(address removed)   ' # \u2014"))
        self.assertEqual(self.problems(), [])

    def test_dropped_table_fails(self):
        c = sqlite3.connect(self.out / "resavior.sqlite")
        c.execute("DROP TABLE rom")
        c.commit()
        c.close()
        p = "\n".join(self.problems())
        self.assertIn("table rom", p)
        self.assertIn("schema hash", p)
        self.assertIn("sha256", p)

    def test_deleted_row_fails(self):
        c = sqlite3.connect(self.out / "resavior.sqlite")
        c.execute("DELETE FROM character WHERE char_id = 7")
        c.commit()
        c.close()
        self.assertIn("table character: 29 rows published, 30 in the source", "\n".join(self.problems()))

    def test_truncated_file_fails(self):
        p = self.out / "resavior.sqlite"
        p.write_bytes(p.read_bytes()[:4096 * 2])
        self.assertTrue(self.problems())

    def test_rebuilt_source_fails(self):
        c = sqlite3.connect(self.src)
        c.execute("UPDATE build_info SET value = 'def456' WHERE key = 'head'")
        c.commit()
        c.close()
        self.assertIn("source build commit def456", "\n".join(self.problems()))

    def test_sabotage_copy_fails(self):
        with tempfile.TemporaryDirectory() as td:
            probs = self.problems(db_path=db_publish.sabotage_copy(self.out, Path(td)))
        self.assertTrue(probs)
        self.assertEqual(self.problems(), [])                   # the published file itself is untouched

    def test_vendor_pin_refuses_a_different_file(self):
        fake = self.dir / "dist"
        fake.mkdir()
        for n in db_publish.vendor_lock()["files"]:
            (fake / n).write_bytes(b"not the pinned file")
        with self.assertRaises(db_publish.PublishError):
            db_publish.vendor_files(fake)


class TestRangeServe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.data = bytes((i * 7) % 251 for i in range(20000))
        (cls.root / "f.sqlite").write_bytes(cls.data)
        (cls.root / "index.html").write_text("<p>resavior-explorer-ok</p>")
        cls.log = cls.root / "log.jsonl"
        cls.srv = range_serve.make_server(cls.root, 0, cls.log)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def get(self, path, rng=None, method="GET"):
        req = urllib.request.Request(self.base + path, method=method, headers={"Range": rng} if rng else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_range_is_206_with_exact_bytes(self):
        st, h, body = self.get("/f.sqlite?cb=x", "bytes=4096-8191")
        self.assertEqual(st, 206)
        self.assertEqual(body, self.data[4096:8192])
        self.assertEqual(h["Content-Range"], "bytes 4096-8191/20000")
        self.assertEqual(h["Accept-Ranges"], "bytes")

    def test_open_and_suffix_ranges(self):
        self.assertEqual(self.get("/f.sqlite", "bytes=19990-")[2], self.data[19990:])
        self.assertEqual(self.get("/f.sqlite", "bytes=-5")[2], self.data[-5:])
        self.assertEqual(self.get("/f.sqlite", "bytes=19000-99999")[2], self.data[19000:])

    def test_unsatisfiable_is_416(self):
        self.assertEqual(self.get("/f.sqlite", "bytes=20000-")[0], 416)

    def test_head_and_whole_file(self):
        st, h, body = self.get("/f.sqlite", method="HEAD")
        self.assertEqual((st, h["Content-Length"], h["Accept-Ranges"], body), (200, "20000", "bytes", b""))
        st, _, body = self.get("/f.sqlite")
        self.assertEqual((st, body), (200, self.data))
        self.assertIn(b"resavior-explorer-ok", self.get("/")[2])

    def test_outside_root_is_404(self):
        self.assertEqual(self.get("/../" + self.root.name + "/../etc/passwd")[0], 404)

    def test_log_counts_bytes(self):
        self.get("/f.sqlite", "bytes=0-99")
        want = {"method": "GET", "path": "/f.sqlite", "range": "bytes=0-99", "status": 206, "bytes": 100}
        for _ in range(100):                                 # the server writes its line after the answer has been sent
            lines = [json.loads(x) for x in self.log.read_text().splitlines(keepends=True) if x.endswith("\n")]
            if want in lines:
                break
            time.sleep(.02)
        self.assertIn(want, lines)


if __name__ == "__main__":
    unittest.main()

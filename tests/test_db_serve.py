"""tools/db_serve.py: the page is served, tables list and paginate, a SELECT runs -- and nothing can change the database.

Runs against a tiny SQLite built here (never the 418 MB build), served on an ephemeral port in a thread.
"""
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import db_serve  # noqa: E402


class TestDbServe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.tmp.name) / "t.sqlite"
        c = sqlite3.connect(cls.path)
        c.execute("CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT)")
        c.execute("INSERT INTO build_info VALUES ('head', 'abc123')")
        c.execute("CREATE TABLE character (game TEXT, char_id INTEGER, name TEXT)")
        c.executemany("INSERT INTO character VALUES ('vsav', ?, ?)", [(i, "c%02d" % i) for i in range(30)])
        c.execute("CREATE TABLE rom (game TEXT, view TEXT, bytes BLOB)")
        c.execute("INSERT INTO rom VALUES ('vsav', 'data', ?)", (bytes(range(256)) * 64,))
        c.execute("CREATE VIEW named AS SELECT name FROM character WHERE char_id < 5")
        c.commit()
        c.close()
        cls.digest = hashlib.sha256(cls.path.read_bytes()).hexdigest()
        cls.db = db_serve.Database(cls.path, timeout=2.0, max_rows=10)
        cls.srv = db_serve.make_server(cls.db, port=0, quiet=True)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def query(self, sql, limit=None):
        req = urllib.request.Request(self.base + "/api/query", json.dumps({"sql": sql, "limit": limit}).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_binds_loopback_only(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_page_served(self):
        code, body = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn(b"<title>Gouki Fact Database</title>", body)
        self.assertNotIn(b"https://", body)          # self-contained: nothing fetched from the network

    def test_tables_listed_with_counts(self):
        code, body = self.get("/api/tables")
        self.assertEqual(code, 200)
        t = {x["name"]: x for x in json.loads(body)["tables"]}
        self.assertEqual(t["character"]["rows"], 30)
        self.assertEqual(t["named"]["type"], "view")

    def test_browse_paginates(self):
        code, body = self.get("/api/table/character?offset=10&limit=5&order=-char_id")
        self.assertEqual(code, 200)
        j = json.loads(body)
        self.assertEqual([r[1] for r in j["rows"]], [19, 18, 17, 16, 15])
        self.assertEqual(j["total"], 30)
        code, body = self.get("/api/table/character?filter=char_id%3E%3D0x1C")
        self.assertEqual([r[1] for r in json.loads(body)["rows"]], [28, 29])

    def test_unknown_table_and_column_rejected(self):
        for path in ("/api/table/nope", "/api/table/character%22%3B%20DROP%20TABLE%20character",
                     "/api/table/character?order=evil%22", "/api/table/character?filter=nosuch%3D1"):
            code, _ = self.get(path)
            self.assertEqual(code, 400, path)

    def test_select_works_with_rom_reader_and_blob_preview(self):
        code, j = self.query("SELECT rom_u16('vsav', 'data', 2) AS w, bytes FROM rom")
        self.assertEqual(code, 200, j)
        self.assertEqual(j["rows"][0][0], 0x0203)
        self.assertEqual(j["rows"][0][1]["$blob"], 256 * 64)
        self.assertLessEqual(len(j["rows"][0][1]["hex"]), 2 * db_serve.BLOB_PREVIEW)

    def test_writes_rejected_and_db_unchanged(self):
        for sql in ("INSERT INTO character VALUES ('vsav', 99, 'x')", "DELETE FROM character", "DROP TABLE character",
                    "UPDATE character SET name = 'x'", "CREATE TABLE z (a)", "ATTACH DATABASE ':memory:' AS m",
                    "PRAGMA query_only = OFF", "PRAGMA writable_schema = ON",
                    "WITH x AS (SELECT 1) DELETE FROM character", "SELECT 1; DROP TABLE character",
                    "SELECT * FROM pragma_table_info('character')", "BEGIN", "VACUUM"):
            code, j = self.query(sql)
            self.assertEqual(code, 400, "%s was not refused: %r" % (sql, j))
            self.assertIn("error", j)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)
        self.assertEqual(self.query("SELECT count(*) FROM character")[1]["rows"], [[30]])

    def test_connection_itself_is_read_only(self):
        # behind the statement check and the authorizer: the connection cannot write either
        c = db_serve.query.connect(self.path, readonly=True)
        with self.assertRaises(sqlite3.Error):
            c.execute("DELETE FROM character")
        c.close()

    def test_row_cap_holds(self):
        code, j = self.query("SELECT * FROM character")
        self.assertEqual((j["row_count"], j["truncated"]), (10, True))      # the server's default cap
        code, j = self.query("SELECT * FROM character", limit=3)
        self.assertEqual((j["row_count"], j["truncated"]), (3, True))
        code, j = self.query("SELECT * FROM character", limit=10 ** 9)
        self.assertLessEqual(j["limit"], db_serve.HARD_MAX)

    def test_time_limit_holds(self):
        code, j = self.query("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT count(*) FROM c")
        self.assertEqual(code, 400)
        self.assertIn("time limit", j["error"])

    def test_examples_and_info(self):
        code, body = self.get("/api/examples")
        ex = json.loads(body)["examples"]
        self.assertTrue(8 <= len(ex) <= 40, len(ex))
        for e in ex:
            self.assertEqual(db_serve.check_sql(e["sql"]), e["sql"].strip())
            self.assertIn(e["category"], db_serve.CATEGORIES)       # every query sits in a known category
            self.assertTrue(e["title"] and e["why"], e)
        self.assertEqual([c for c in db_serve.CATEGORIES if any(e["category"] == c for e in ex)],
                         db_serve.CATEGORIES)                      # and no category is empty
        code, body = self.get("/api/info")
        self.assertEqual(json.loads(body)["build"]["head"], "abc123")


if __name__ == "__main__":
    unittest.main()

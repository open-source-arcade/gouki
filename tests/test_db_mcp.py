"""tools/db_mcp.py, the MCP server over the fact database: spoken to as a client would, over its stdin/stdout, against
a tiny database built here. It must answer the handshake, list its tools, run a read, REFUSE every write (and the file
must be byte-identical afterwards), refuse a ROM read without a view (rule 2), hold the row cap and the time limit,
and answer an unknown tool or method with a JSON-RPC error."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "tools" / "db_mcp.py"

SCHEMA = """
CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE layer2_table (name TEXT PRIMARY KEY, builder TEXT NOT NULL);
CREATE TABLE doc (path TEXT PRIMARY KEY, format TEXT NOT NULL, json TEXT NOT NULL);
CREATE TABLE rom (game TEXT NOT NULL, view TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
    bytes BLOB NOT NULL, evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, view));
CREATE TABLE label (game TEXT NOT NULL, addr INTEGER NOT NULL, label TEXT, comment TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, addr));
CREATE TABLE claim (id INTEGER PRIMARY KEY, tiddler TEXT NOT NULL, path TEXT NOT NULL, line INTEGER NOT NULL,
    kind TEXT NOT NULL, level TEXT, date TEXT, label TEXT, text TEXT NOT NULL, malformed TEXT);
CREATE TABLE to_measure (game TEXT NOT NULL, priority INTEGER NOT NULL, domain TEXT NOT NULL, item TEXT NOT NULL,
    how TEXT, fills TEXT, evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, item));
CREATE TABLE n (i INTEGER);
"""


def build(path: Path):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO build_info VALUES ('head', 'deadbeef')")
    c.execute("INSERT INTO layer2_table VALUES ('label', 'sources')")
    c.execute("INSERT INTO doc VALUES ('games/g/game.toml', 'toml', '{\"encryption\": {\"upper\": 16}}')")
    code = bytes(range(32))
    data = bytes(255 - b for b in range(16)) + bytes(range(16, 32))     # differs below 16, same above (the bound)
    for view, b in (("code", code), ("data", data)):
        c.execute("INSERT INTO rom VALUES ('g', ?, 32, 'x', ?, 'ROM', 'games/g/game.toml')", (view, b))
    c.execute("INSERT INTO label VALUES ('g', 4, 'four', 'a label', 'ANNOTATION', 'games/g/labels.json')")
    c.execute("INSERT INTO claim VALUES (1, 'T', 'wiki/t.tid', 7, 'ev', 'ROM', NULL, NULL, 'the pursuit gate', NULL)")
    c.execute("INSERT INTO claim VALUES (2, 'T', 'wiki/t.tid', 9, 'ev', 'OPEN', NULL, NULL, 'unknown thing', NULL)")
    c.execute("INSERT INTO to_measure VALUES ('g', 1, 'd', 'item', 'how', 'n.i', 'OPEN', 'wiki/t.tid')")
    c.executemany("INSERT INTO n VALUES (?)", [(i,) for i in range(50)])
    c.commit()
    c.close()


class Client:
    def __init__(self, db: Path):
        self.p = subprocess.Popen([sys.executable, str(SERVER), "--db", str(db)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.n = 0

    def send(self, msg):
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()

    def recv(self):
        line = self.p.stdout.readline()
        if not line:
            raise AssertionError("server closed stdout")
        return json.loads(line)                       # every stdout line must be one JSON message

    def rpc(self, method, params=None):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        r = self.recv()
        assert r.get("id") == self.n, r
        return r

    def call(self, name, **args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        res = r["result"]
        return json.loads(res["content"][0]["text"]), res["isError"]

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=10)


class TestDbMcp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "tiny.sqlite"
        build(cls.db)
        cls.sha = hashlib.sha256(cls.db.read_bytes()).hexdigest()
        cls.c = Client(cls.db)
        cls.init = cls.c.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "test", "version": "0"}})
        cls.c.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    @classmethod
    def tearDownClass(cls):
        cls.c.close()
        cls.tmp.cleanup()

    def test_initialize(self):
        r = self.init["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r["capabilities"])
        self.assertEqual(r["serverInfo"]["name"], "gouki-db")

    def test_unsupported_protocol_gets_ours(self):
        r = self.c.rpc("initialize", {"protocolVersion": "1999-01-01", "capabilities": {}})["result"]
        self.assertNotEqual(r["protocolVersion"], "1999-01-01")

    def test_notification_gets_no_reply_and_ping_does(self):
        self.c.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(self.c.rpc("ping")["result"], {})     # the next line is the ping's, not a reply to the note

    def test_tools_list(self):
        names = {t["name"] for t in self.c.rpc("tools/list")["result"]["tools"]}
        self.assertEqual(names, {"query", "tables", "describe", "rom_read", "address", "claims", "to_measure",
                                 "provenance"})

    def test_query(self):
        r, bad = self.c.call("query", sql="SELECT label, printf('0x%06X', addr) FROM label WHERE game = 'g'")
        self.assertFalse(bad, r)
        self.assertEqual(r["rows"], [["four", "0x000004"]])
        self.assertEqual(r["sources"], ["label"])
        self.assertFalse(r["truncated"])

    def test_blob_is_previewed(self):
        r, bad = self.c.call("query", sql="SELECT bytes FROM rom WHERE game = 'g' AND view = 'code'")
        self.assertFalse(bad, r)
        self.assertEqual(r["rows"][0][0]["blob_bytes"], 32)

    def test_writes_refused_and_file_unchanged(self):
        for sql in ("INSERT INTO n VALUES (999)", "DROP TABLE n", "DELETE FROM n",
                    "ATTACH DATABASE ':memory:' AS x", "PRAGMA query_only = 0", "PRAGMA writable_schema = 1",
                    "WITH x AS (SELECT 1) INSERT INTO n SELECT 999 FROM x", "SELECT 1; DROP TABLE n",
                    "CREATE TABLE z (a)", "UPDATE n SET i = 0"):
            r, bad = self.c.call("query", sql=sql)
            self.assertTrue(bad, "not refused: %s -> %s" % (sql, r))
        r, _ = self.c.call("query", sql="SELECT count(*), max(i) FROM n")
        self.assertEqual(r["rows"], [[50, 49]])
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), self.sha)

    def test_rom_read_needs_view(self):
        for args in ({}, {"view": "raw"}):
            r, bad = self.c.call("rom_read", game="g", address=0, **args)
            self.assertTrue(bad, r)
            self.assertIn("rule 2", r["error"])
        r, bad = self.c.call("query", sql="SELECT rom_u8('g', 'raw', 0)")
        self.assertTrue(bad, r)

    def test_rom_read(self):
        r, bad = self.c.call("rom_read", game="g", view="code", address="0x000002", length=4)
        self.assertFalse(bad, r)
        self.assertEqual(r["u16"], ["0203", "0405"])
        self.assertTrue(r["other_view_differs"])
        r, _ = self.c.call("rom_read", game="g", view="data", address=16, length=4)
        self.assertFalse(r["other_view_differs"])                          # at the bound the views agree
        self.assertNotIn("note", r)

    def test_row_cap(self):
        r, bad = self.c.call("query", sql="SELECT i FROM n", limit=10)
        self.assertFalse(bad, r)
        self.assertEqual(len(r["rows"]), 10)
        self.assertTrue(r["truncated"])
        r, _ = self.c.call("query", limit=10 ** 6,
                           sql="WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r WHERE x < 6000) "
                               "SELECT x FROM r")
        self.assertEqual(len(r["rows"]), 5000)                             # readonly.MAX_LIMIT
        self.assertTrue(r["truncated"])

    def test_time_limit(self):
        r, bad = self.c.call("query", timeout_s=0.3,
                             sql="WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) "
                                 "SELECT count(*) FROM r")
        self.assertTrue(bad, r)
        self.assertIn("time limit", r["error"])

    def test_unknown_tool_and_method(self):
        r = self.c.rpc("tools/call", {"name": "drop_everything", "arguments": {}})
        self.assertEqual(r["error"]["code"], -32602)
        r = self.c.rpc("resources/list")
        self.assertEqual(r["error"]["code"], -32601)

    def test_address_claims_to_measure_provenance(self):
        r, bad = self.c.call("address", address="0x000004", game="g")
        self.assertFalse(bad, r)
        self.assertEqual(r["typed"][0]["rows"][0]["addr"], "0x000004")
        self.assertIn("label", r["sources"])
        r, _ = self.c.call("claims", text="PURSUIT")
        self.assertEqual([c["line"] for c in r["claims"]], [7])
        r, _ = self.c.call("claims", level="open")
        self.assertEqual(r["total"], 1)
        r, _ = self.c.call("to_measure")
        self.assertEqual(r["count"], 1)
        r, _ = self.c.call("provenance")
        self.assertEqual(r["built_at_commit"], "deadbeef")
        self.assertEqual(r["sources"][0], "build_info")


if __name__ == "__main__":
    unittest.main()

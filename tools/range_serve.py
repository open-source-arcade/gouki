#!/usr/bin/env python3
"""Serve a directory over HTTP WITH Range requests, for testing the static explorer locally (http.server has none).

    python3 tools/range_serve.py DIR                         # http://127.0.0.1:8766/
    python3 tools/range_serve.py DIR --port 0 --log req.jsonl # an ephemeral port; one JSON line per request

GET and HEAD. A single `Range: bytes=a-b`, `a-` or `-n` answers 206 with Content-Range and exactly those bytes; an
unsatisfiable one answers 416; anything else is a whole-file 200. Every response says `Accept-Ranges: bytes`, as
sql.js-httpvfs expects, and is never compressed. Content types match what the real host should send: .wasm is
application/wasm, .sqlite application/octet-stream, .js text/javascript, .json application/json. A query string is
ignored (httpvfs adds ?cb=<sha> to bust caches). --log writes {"method", "path", "range", "status", "bytes"} per
request, flushed at once, so a test can count what each query fetched. Binds 127.0.0.1 only; nothing is written
under DIR. stdlib only.

This is a TEST server. The published site is served by nginx; see the wiki tiddler on the fact database.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".json": "application/json", ".wasm": "application/wasm", ".sqlite": "application/octet-stream",
         ".css": "text/css; charset=utf-8", ".map": "application/json"}
RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_range(header: str | None, size: int):
    """(start, end) inclusive, None for no/ignored Range, or 'bad' for an unsatisfiable one."""
    if not header:
        return None
    m = RANGE.match(header.strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None                       # several ranges or a malformed header: serve the whole file (RFC 7233)
    a, b = m.groups()
    if a == "":
        n = int(b)
        if n == 0:
            return "bad"
        return max(0, size - n), size - 1
    start = int(a)
    end = min(int(b), size - 1) if b else size - 1
    if start >= size or start > end:
        return "bad"
    return start, end


class Handler(BaseHTTPRequestHandler):
    root: Path = None
    log_file = None
    lock = threading.Lock()
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def record(self, status, nbytes, rng):
        if self.log_file:
            with self.lock:
                self.log_file.write(json.dumps({"method": self.command, "path": urlparse(self.path).path,
                                                "range": rng, "status": status, "bytes": nbytes}) + "\n")
                self.log_file.flush()

    def resolve(self) -> Path | None:
        rel = unquote(urlparse(self.path).path).lstrip("/") or "index.html"
        p = (self.root / rel).resolve()
        if p.is_dir():
            p = p / "index.html"
        if self.root not in p.parents and p != self.root:
            return None
        return p if p.is_file() else None

    def respond(self, body: bool):
        p = self.resolve()
        rng_h = self.headers.get("Range")
        if p is None:
            msg = b"not found\n"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            if body:
                self.wfile.write(msg)
            return self.record(404, 0, rng_h)
        size = p.stat().st_size
        r = parse_range(rng_h, size)
        if r == "bad":
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % size)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return self.record(416, 0, rng_h)
        start, end = r if r else (0, size - 1)
        n = end - start + 1 if size else 0
        self.send_response(206 if r else 200)
        self.send_header("Content-Type", TYPES.get(p.suffix, "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(n))
        self.send_header("Cache-Control", "no-cache")
        if r:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        sent = 0
        if body and n:
            with open(p, "rb") as f:
                f.seek(start)
                left = n
                while left:
                    chunk = f.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
                    sent += len(chunk)
        self.record(206 if r else 200, sent, rng_h)

    def do_GET(self):
        self.respond(True)

    def do_HEAD(self):
        self.respond(False)


def make_server(root: Path, port: int = 8766, log_path: Path | None = None) -> ThreadingHTTPServer:
    attrs = {"root": Path(root).resolve(), "log_file": open(log_path, "a") if log_path else None}
    srv = ThreadingHTTPServer(("127.0.0.1", port), type("BoundRangeHandler", (Handler,), attrs))
    srv.daemon_threads = True
    return srv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dir", type=Path)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--log", type=Path, help="append one JSON line per request here")
    a = ap.parse_args(argv)
    if not a.dir.is_dir():
        print("range_serve: no directory %s" % a.dir)
        return 1
    srv = make_server(a.dir, a.port, a.log)
    print("range_serve: %s on http://127.0.0.1:%d/  -- Ctrl+C to stop" % (a.dir, srv.server_address[1]), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

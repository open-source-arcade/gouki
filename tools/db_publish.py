#!/usr/bin/env python3
"""Publish the fact database as a STATIC site: the whole SQLite file plus a page that queries it in the browser.

    python3 tools/db_publish.py --out DIR                  # build DIR/ (resavior.sqlite, manifest, page, vendored JS)
    python3 tools/db_publish.py --out DIR --vendor PATH    # vendored files from an unpacked sql.js-httpvfs dist/
    python3 tools/db_publish.py --check DIR                # integrity check of a built DIR against the source DB
    python3 tools/db_publish.py --check DIR --sabotage     # drop a table in a COPY, check it: MUST exit 1

WHAT IS PUBLISHED (user decision 2026-10-06): the WHOLE fact database, ROM tables included, as DIR/resavior.sqlite.
It is made with VACUUM INTO from the source (.cache/gouki.sqlite, or --db, or $GOUKI_DB; a worktree falls back to
the main checkout's), forced to page_size 4096 and journal_mode DELETE, then ANALYZEd (sqlite_stat1 helps the
browser's planner fetch fewer pages). Nothing runs on the server: the page (web/resavior/) loads sql.js-httpvfs,
which reads the file with HTTP Range requests, one 4 KiB SQLite page at a time, in a Web Worker.

OUTPUT
  resavior.sqlite   the database
  manifest.json     per-table row counts, schema hash (sha256 of the sorted sqlite_master sql, sqlite_stat* left
                    out), file size, sha256, page_size, journal_mode, the source's build commit (build_info head)
  explorer.json     what the page shows without touching the database: provenance, every table and view with its
                    row count and column docs (tools/db_schema.py's reading), the categorized starter queries
                    (tools/db_serve.py EXAMPLES and CATEGORIES) and each one's rows as the Python server returns them on this file
  index.html app.js the page (copied from web/resavior/)
  vendor/           sql.js-httpvfs's dist files, each verified against web/resavior/VENDOR.json (version + sha256)

VENDORED FILES. web/resavior/VENDOR.json pins sql.js-httpvfs's version, its npm tarball URL and sha512 integrity,
and the sha256 of each file taken from it. They come from, in order: --vendor DIR (an unpacked package's dist/,
e.g. a scratch `npm install sql.js-httpvfs@0.8.12`); the tarball cached at .cache/vendor/<name>-<version>.tgz
(this checkout's, else the main checkout's); else the tarball is downloaded from the pinned URL, its sha512 checked
against the pin, and cached there. Members are read out of the tarball, never extracted to disk. A file whose sha256
differs from VENDOR.json stops the build. The vendored JS is site code, not a tools/ or cps2/ import.

THE INTEGRITY CHECK (--check DIR) reopens DIR/resavior.sqlite read-only and fails on: a row count or the schema hash
differing from the SOURCE database (so a source rebuilt since the publish fails it -- republish); the source's build
commit differing from the manifest's; the file's size or sha256 differing from the manifest; a size outside
[0.5, 1.05] x the source's size + 1 MiB, or not a whole number of pages; page_size != 4096; journal_mode != delete;
PRAGMA integrity_check != ok; a vendored file differing from VENDOR.json; the page without its health marker.
A pass prints `publish check ok` and exits 0.

stdlib only (sqlite3, hashlib, json, tarfile, urllib).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from cps2.db import readonly  # noqa: E402

DB_NAME = "resavior.sqlite"
PAGE_SIZE = 4096
SITE_SRC = ROOT / "web" / "resavior"
SITE_FILES = ("index.html", "app.js")
VENDOR_LOCK = SITE_SRC / "VENDOR.json"
MARKER = "resavior-explorer-ok"          # the host's health check looks for this string in index.html
EXAMPLE_TIMEOUT_S = 60.0


class PublishError(Exception):
    """the publish or the check failed; the message says which item."""


# ---- small helpers -------------------------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def open_ro(path: Path) -> sqlite3.Connection:
    if not Path(path).is_file():
        raise PublishError("no database at %s" % path)
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def table_names(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def row_counts(conn) -> dict[str, int]:
    return {t: conn.execute('SELECT count(*) FROM "%s"' % t.replace('"', '""')).fetchone()[0] for t in table_names(conn)}


def schema_hash(conn) -> str:
    """sha256 of every object's CREATE sql, sorted; SQLite's own sqlite_* objects (sqlite_stat1 from ANALYZE,
    autoindexes) are left out -- they are not the schema the builders wrote."""
    sqls = sorted(r[0] for r in conn.execute(
        "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"))
    return hashlib.sha256("\n;\n".join(sqls).encode()).hexdigest()


def build_info(conn) -> dict:
    try:
        return dict(conn.execute("SELECT key, value FROM build_info"))
    except sqlite3.OperationalError:
        return {}


# ---- 0. whoever answered the human tasks is not published ----------------------------------------------------

ANSWERED_BY = re.compile(rb'"answered_by"\s*:\s*"([^"\s@]+@[^"\s@]+)"')


def remove_answerers(c) -> int:
    """Blank, in every column, each e-mail address recorded as "answered_by"; returns the number of values changed.

    The replacement has the SAME LENGTH, so offsets into the stored files still hold. `file` rows keep the sha256
    of the original file, which the published bytes of those few no longer match. The caller must VACUUM, or the
    old bytes can stay in the file's unused space."""
    no_rowid = {r[1] for r in c.execute("PRAGMA table_list") if r[4]}
    places = [(t, r[1]) for t in table_names(c) if t not in no_rowid for r in c.execute('PRAGMA table_info("%s")' % t.replace('"', '""'))]
    find = 'SELECT rowid, "%s" FROM "%s" WHERE instr(CAST("%s" AS BLOB), CAST(? AS BLOB)) > 0'
    raw = lambda v: v if isinstance(v, bytes) else str(v).encode()  # noqa: E731
    found = set()
    for t, k in places:
        for _, v in c.execute(find % (k, t, k), ("answered_by",)):
            found.update(ANSWERED_BY.findall(raw(v)))
    changed = 0
    for t in sorted(no_rowid & set(table_names(c))):      # cannot be updated by rowid: refuse rather than leak
        for row in c.execute('SELECT * FROM "%s"' % t):
            if any(a in raw(v) for a in found for v in row if v is not None):
                raise PublishError("table %s (WITHOUT ROWID) holds an answerer's address" % t)
    for a in sorted(found):
        blank = b"(address removed)"[:len(a)].ljust(len(a))
        for t, k in places:
            for rowid, v in c.execute(find % (k, t, k), (a,)).fetchall():
                new = raw(v).replace(a, blank)
                c.execute('UPDATE "%s" SET "%s" = ? WHERE rowid = ?' % (t, k),
                          (new if isinstance(v, bytes) else new.decode(), rowid))
                changed += 1
    return changed


# ---- 1. the database -----------------------------------------------------------------------------------------

def build_db(src: Path, out_dir: Path, analyze: bool = True) -> Path:
    """VACUUM INTO out_dir/resavior.sqlite (via a temp name), page_size 4096, journal_mode DELETE, ANALYZE."""
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / DB_NAME
    tmp = out_dir / (DB_NAME + ".tmp")
    for p in (tmp, Path(str(tmp) + "-journal")):
        p.unlink(missing_ok=True)
    s = open_ro(src)
    try:
        s.execute("VACUUM INTO ?", (str(tmp),))
    finally:
        s.close()
    c = sqlite3.connect(tmp, isolation_level=None)
    try:
        if c.execute("PRAGMA page_size").fetchone()[0] != PAGE_SIZE:
            # VACUUM INTO keeps the source's page size; a page_size set before a plain VACUUM rewrites it
            c.execute("PRAGMA journal_mode = DELETE")
            c.execute("PRAGMA page_size = %d" % PAGE_SIZE)
            c.execute("VACUUM")
        c.execute("PRAGMA journal_mode = DELETE")
        if remove_answerers(c):
            c.execute("VACUUM")
        if analyze:
            c.execute("ANALYZE")
        got = c.execute("PRAGMA page_size").fetchone()[0]
        mode = c.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        c.close()
    if got != PAGE_SIZE or mode.lower() != "delete":
        raise PublishError("published file has page_size %s, journal_mode %s" % (got, mode))
    tmp.replace(dst)
    return dst


def make_manifest(src: Path, db: Path) -> dict:
    c = open_ro(db)
    try:
        info = build_info(c)
        m = {"file": DB_NAME, "bytes": db.stat().st_size, "sha256": sha256_file(db),
             "page_size": c.execute("PRAGMA page_size").fetchone()[0],
             "page_count": c.execute("PRAGMA page_count").fetchone()[0],
             "journal_mode": c.execute("PRAGMA journal_mode").fetchone()[0],
             "schema_sha256": schema_hash(c), "tables": row_counts(c),
             "source_build_head": info.get("head"), "source_build_games": info.get("games"),
             "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "sqlite_version_built_with": sqlite3.sqlite_version}
    finally:
        c.close()
    m["source_bytes"] = Path(src).stat().st_size
    return m


# ---- 2. what the page needs without querying -----------------------------------------------------------------

def make_explorer(db: Path, manifest: dict) -> dict:
    """provenance, tables + views with counts and column docs, starter queries with their Python results."""
    import db_serve
    d = db_serve.Database(db, timeout=EXAMPLE_TIMEOUT_S, max_rows=db_serve.HARD_MAX)
    docs = d.docs()
    objects = []
    for t in d.tables():                    # counts views too (tables are exact; a view slower than the limit: null)
        name = t["name"]
        cols = d.columns(name)
        dd = docs.get(name, {})
        objects.append({"name": name, "type": t["type"], "rows": t["rows"], "builder": t["builder"],
                        "about": t["about"], "pk": dd.get("pk", []), "sql": dd.get("sql"),
                        "cols": [{"name": c, **dd.get("cols", {}).get(c, {"type": "", "comment": ""})} for c in cols]})
    examples = []
    for e in db_serve.examples():           # {category, title, why, sql}, in db_serve's order
        r = d.user_query(e["sql"], db_serve.HARD_MAX)
        examples.append({**e, "expect": {"columns": r["columns"], "rows": r["rows"], "row_count": r["row_count"],
                                         "truncated": r["truncated"]}})
    c = d.conn()
    info = dict(c.execute("SELECT key, value FROM build_info")) if "build_info" in d.objects else {}
    return {"marker": MARKER, "db": DB_NAME, "bytes": manifest["bytes"], "sha256": manifest["sha256"],
            "page_size": manifest["page_size"], "build": info, "published_at": manifest["published_at"],
            "limits": {"max_rows": db_serve.MAX_ROWS, "hard_max": db_serve.HARD_MAX,
                       "blob_preview": db_serve.BLOB_PREVIEW, "text_max": db_serve.TEXT_MAX},
            "objects": objects, "categories": list(getattr(db_serve, "CATEGORIES", [])), "examples": examples}


# ---- 3. the vendored files -----------------------------------------------------------------------------------

def vendor_lock() -> dict:
    return json.loads(VENDOR_LOCK.read_text())


def _cached_tarball(lock: dict) -> Path | None:
    name = "%s-%s.tgz" % (lock["package"], lock["version"])
    here = ROOT / ".cache" / "vendor" / name
    main = readonly.resolve_path()[0].parent / "vendor" / name     # the main checkout's .cache when in a worktree
    for p in (here, main):
        if p.is_file():
            return p
    return None


def _fetch_tarball(lock: dict) -> Path:
    algo, want = lock["integrity"].split("-", 1)
    with urllib.request.urlopen(lock["tarball"], timeout=60) as r:
        data = r.read()
    got = base64.b64encode(hashlib.new(algo, data).digest()).decode()
    if got != want:
        raise PublishError("downloaded %s has %s %s, VENDOR.json pins %s" % (lock["tarball"], algo, got, want))
    p = ROOT / ".cache" / "vendor" / ("%s-%s.tgz" % (lock["package"], lock["version"]))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def vendor_files(vendor_dir: Path | None) -> tuple[dict[str, bytes], str]:
    """{name: bytes} for every file VENDOR.json lists, each sha256-verified, and where they came from."""
    lock = vendor_lock()
    if vendor_dir:
        got = {n: (Path(vendor_dir) / n).read_bytes() for n in lock["files"]}
        where = str(vendor_dir)
    else:
        tgz = _cached_tarball(lock) or _fetch_tarball(lock)
        got = {}
        with tarfile.open(tgz, "r:gz") as tf:
            for n in lock["files"]:
                f = tf.extractfile("package/dist/" + n)
                if f is None:
                    raise PublishError("%s has no package/dist/%s" % (tgz, n))
                got[n] = f.read()
        where = str(tgz)
    for n, b in got.items():
        h = hashlib.sha256(b).hexdigest()
        if h != lock["files"][n]["sha256"]:
            raise PublishError("vendored %s from %s has sha256 %s, VENDOR.json pins %s" % (n, where, h,
                                                                                         lock["files"][n]["sha256"]))
    return got, where


def write_site(out_dir: Path, vendored: dict[str, bytes]) -> None:
    for n in SITE_FILES:
        shutil.copyfile(SITE_SRC / n, out_dir / n)
    vd = out_dir / "vendor"
    vd.mkdir(exist_ok=True)
    for n, b in vendored.items():
        (vd / n).write_bytes(b)


def publish(src: Path, out_dir: Path, vendor_dir: Path | None = None, site: bool = True, log=print) -> dict:
    t0 = time.monotonic()
    vendored = None
    if site:
        vendored, where = vendor_files(vendor_dir)       # fail on a bad pin before the slow part
        log("vendored %d files from %s (sha256 match VENDOR.json)" % (len(vendored), where))
    log("VACUUM INTO %s from %s ..." % (out_dir / DB_NAME, src))
    db = build_db(src, out_dir)
    m = make_manifest(src, db)
    (out_dir / "manifest.json").write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
    log("resavior.sqlite %d bytes, sha256 %s, %d tables" % (m["bytes"], m["sha256"], len(m["tables"])))
    if site:
        ex = make_explorer(db, m)
        (out_dir / "explorer.json").write_text(json.dumps(ex, separators=(",", ":"), default=str) + "\n")
        write_site(out_dir, vendored)
        log("explorer.json: %d objects, %d starter queries" % (len(ex["objects"]), len(ex["examples"])))
    log("published in %.1f s" % (time.monotonic() - t0))
    return m


# ---- 4. the integrity check ----------------------------------------------------------------------------------

def check(out_dir: Path, src: Path, site: bool = True, db_path: Path | None = None) -> list[str]:
    """every problem found, [] when the published DIR matches the source and itself. db_path checks another file
    (a sabotaged copy) against DIR's manifest."""
    probs = []
    db = Path(db_path or out_dir / DB_NAME)
    mpath = out_dir / "manifest.json"
    if not db.is_file():
        return ["no %s" % db]
    if not mpath.is_file():
        return ["no %s" % mpath]
    m = json.loads(mpath.read_text())
    size = db.stat().st_size
    if size != m["bytes"]:
        probs.append("size %d != manifest %d" % (size, m["bytes"]))
    sha = sha256_file(db)
    if sha != m["sha256"]:
        probs.append("sha256 %s != manifest %s" % (sha, m["sha256"]))
    s = open_ro(src)
    try:
        src_size = Path(src).stat().st_size
        if not (0.5 * src_size <= size <= 1.05 * src_size + (1 << 20)):
            probs.append("size %d outside [0.5, 1.05] x source %d + 1 MiB" % (size, src_size))
        src_counts, src_schema, src_head = row_counts(s), schema_hash(s), build_info(s).get("head")
    finally:
        s.close()
    if src_head != m.get("source_build_head"):
        probs.append("source build commit %s != manifest %s (source rebuilt since the publish: republish)"
                     % (src_head, m.get("source_build_head")))
    try:
        c = open_ro(db)
        try:
            ps = c.execute("PRAGMA page_size").fetchone()[0]
            pc = c.execute("PRAGMA page_count").fetchone()[0]
            jm = c.execute("PRAGMA journal_mode").fetchone()[0]
            if ps != PAGE_SIZE:
                probs.append("page_size %d != %d" % (ps, PAGE_SIZE))
            if ps * pc != size:
                probs.append("size %d is not page_size x page_count (%d x %d)" % (size, ps, pc))
            if str(jm).lower() != "delete":
                probs.append("journal_mode %s != delete" % jm)
            ic = [r[0] for r in c.execute("PRAGMA integrity_check")]
            if ic != ["ok"]:
                probs.append("integrity_check: %s" % "; ".join(ic[:5]))
            if schema_hash(c) != src_schema:
                probs.append("schema hash %s != source %s" % (schema_hash(c), src_schema))
            counts = row_counts(c)
        finally:
            c.close()
    except sqlite3.DatabaseError as e:
        return probs + ["cannot read %s: %s" % (db, e)]
    for t in sorted(set(src_counts) | set(counts)):
        if src_counts.get(t) != counts.get(t):
            probs.append("table %s: %s rows published, %s in the source" % (t, counts.get(t), src_counts.get(t)))
    if counts != m["tables"]:
        probs.append("row counts differ from manifest.json")
    if site:
        page = out_dir / "index.html"
        if not page.is_file() or MARKER not in page.read_text():
            probs.append("index.html missing or without the marker %s" % MARKER)
        for n in SITE_FILES:
            if not (out_dir / n).is_file() or (out_dir / n).read_bytes() != (SITE_SRC / n).read_bytes():
                probs.append("%s differs from web/resavior/%s" % (n, n))
        for n, meta in vendor_lock()["files"].items():
            p = out_dir / "vendor" / n
            if not p.is_file() or sha256_file(p) != meta["sha256"]:
                probs.append("vendor/%s missing or not the pinned sha256" % n)
        try:
            ex = json.loads((out_dir / "explorer.json").read_text())
            if ex.get("sha256") != m["sha256"]:
                probs.append("explorer.json describes another file (sha256 %s)" % ex.get("sha256"))
        except (OSError, ValueError) as e:
            probs.append("explorer.json: %s" % e)
    return probs


def sabotage_copy(out_dir: Path, workdir: Path) -> Path:
    """a copy of the published file with one table dropped -- the check must fail on it."""
    cp = workdir / DB_NAME
    shutil.copyfile(out_dir / DB_NAME, cp)
    c = sqlite3.connect(cp, isolation_level=None)
    try:
        victim = "to_measure" if "to_measure" in table_names(c) else table_names(c)[-1]
        c.execute("PRAGMA legacy_alter_table = ON")     # a view naming the table must not stop the DROP
        c.execute('DROP TABLE "%s"' % victim)
    finally:
        c.close()
    return cp


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--out", type=Path, help="build the static site into this directory")
    g.add_argument("--check", type=Path, metavar="DIR", help="integrity-check a built directory")
    ap.add_argument("--db", type=Path, help="the source database (default: $GOUKI_DB, else .cache/gouki.sqlite)")
    ap.add_argument("--vendor", type=Path, help="an unpacked sql.js-httpvfs dist/ directory to vendor from")
    ap.add_argument("--sabotage", action="store_true", help="with --check: drop a table in a copy; MUST exit 1")
    a = ap.parse_args(argv)
    src = readonly.resolve_path(a.db)[0]
    try:
        if a.out:
            publish(src, a.out, a.vendor)
            a.check = a.out
        if a.sabotage:
            with tempfile.TemporaryDirectory(dir=a.check.parent) as td:
                print("sabotage: checking a copy of %s with one table dropped" % (a.check / DB_NAME))
                probs = check(a.check, src, db_path=sabotage_copy(a.check, Path(td)))
        else:
            probs = check(a.check, src)
    except PublishError as e:
        print("db_publish: %s" % e)
        return 1
    for p in probs:
        print("  FAIL %s" % p)
    if probs:
        print("publish check FAILED (%d problem%s)" % (len(probs), "" if len(probs) == 1 else "s"))
        return 1
    print("publish check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

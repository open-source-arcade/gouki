#!/usr/bin/env python3
"""Per-ROM-set address map: for every name nbneo's training layer looks up, what it is on each VSAV set.

    python3 tools/set_map.py --in ~/dev/anita/nbneo-rr/lua/data/vsav-offsets.lua --write   # refresh the source copy
    python3 tools/set_map.py --write              # games/vsav/set-map.json from the committed copy
    python3 tools/set_map.py --check              # must equal a fresh build, copy current, ledgers cover the zips
    python3 tools/set_map.py --check --sabotage           # must fail: an entry's status flipped
    python3 tools/set_map.py --check --sabotage source    # must fail: the copy no longer matches its upstream
    python3 tools/set_map.py --check --sabotage ledger    # must fail: one build-ledger write dropped
    python3 tools/set_map.py --check --no-upstream        # skip the upstream compare KNOWINGLY (no nbneo-rr here)

THE BASE is vsavj -- nbneo's lua/data/vsav-offsets.lua (generated there from phobos's memory map), copied verbatim to
games/vsav/sources/nbneo-vsav-offsets.lua so this build needs no sibling checkout. PROVENANCE: the copy's sha256 is
recorded in the output (`meta.base_source_sha256`), and every --write/--check compares the copy byte-for-byte with
its upstream (UPSTREAM below, or --upstream). A drifted copy FAILS, naming the re-copy command; a missing upstream
also fails unless --no-upstream says so on purpose. THE OVERRIDE is this file's output, games/vsav/set-map.json,
shaped for nbneo-rr's five rules (proposals/2026-10-05-three-rom-sets.md):
  1. every name has an EXPLICIT entry per set -- "same" is spelled out, and "unknown" is its own status, so a lookup
     that finds nothing must RAISE, never fall back to vsavj;
  2. the set is a key, never part of a name;  3. names are exact (no prefix matching);
  4. `kind` says what the value is (a ROM address, a work-RAM address, a player-struct offset, an offset from the
     system or a player base) -- phase validity is not known per entry and is left to the base map;
  5. every entry carries `evidence` and `why`.

STATUS VOCABULARY: same | moved (with `addr`) | region-specific | patched-by-hack | unknown.

BUILT SETS (vsavjx, vsavjxae15). Both are vsavj's program PATCHED IN PLACE by hacks/vsavjx/tools/build-port.py (ROM
files only; donor code in a mirror at 0xA00000), so no stock address moves. Each set is one build manifest
(hacks/vsavjx/ports/<build>.expected-roms.json) with its write ledger (<build>.writes.json):
  * The deployed zip (~/ROMs/<set>.zip) must carry the manifest's CRC for all eight program files, and every byte
    that differs from vsavj must lie under a ledger write (a write in the opcode view covers its whole words: the
    encryption is per word). Either failing FAILS the build -- the ledger would then not describe the image.
  * ROM addresses: MEASURED by diffing vm3j.03d..10b against ~/ROMs/vsavj.zip. `same` = the 16 bytes at the address
    are identical; `patched-by-hack` = a changed byte is among them. `next_change` gives the distance to the first
    changed byte at or after the address (within 0x400), because a TABLE can be patched past its first 16 bytes;
    distances are in 68k ADDRESSES (raw file index ^ 1), and `next_change_phase` is that byte's layer(s).
  * `phase` (ROM entries only): which build layer introduced the bytes' state -- ["vsavj"] when none changed, else
    the layers of the ledger writes under the changed bytes. A write's layer is DERIVED, not assigned: the layer
    chain is read from the manifests' `layers` (ports -> ae15 -> toremo; a manifest without `layers` is the ports
    build), and a write belongs to the first build in the chain whose ledger holds the identical write
    (at, n, view, new). RAM entries carry no `phase`: the ledgers record ROM writes; which code writes a RAM address
    at run time is not a build output.
  * Work-RAM addresses and offsets: `same` [SOURCE: the build writes ROM only; the RAM layout is the game's].
    vsavjx: the per-game-tick work-RAM comparison against vsavj (tools/stock_play_check.py) is recorded in the wiki
    for builds BEFORE the deployed one -- see RAM_NOTE_VSAVJX. vsavjxae15: AE 1.5 and TOREMO change play by
    design; TOREMO's RAM writes are listed from games/vsavae15/changes.json, and an absolute work-RAM entry they hit
    exactly carries them as `toremo_writes`.
vsav (Euro 970519): PASSED ON (user, 2026-10-05: "lets pass on euro"). Every entry stays `unknown`, so a lookup
raises; it is not pending work.
"""
import argparse
import binascii
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2.db.importers.lua_data import parse  # noqa: E402
from cps2.roms import find_rom_repo  # noqa: E402

SOURCE = ROOT / "games" / "vsav" / "sources" / "nbneo-vsav-offsets.lua"
UPSTREAM = Path.home() / "dev" / "anita" / "nbneo-rr" / "lua" / "data" / "vsav-offsets.lua"
OUT = ROOT / "games" / "vsav" / "set-map.json"
PORTS = ROOT / "hacks" / "vsavjx" / "ports"
AE15_CHANGES = ROOT / "games" / "vsavae15" / "changes.json"
# set -> the build manifest that describes its deployed zip; the layer chain is read from the manifests themselves
BUILDS = {"vsavjx": "donovan-huitzil-pyron", "vsavjxae15": "vsavjxae15"}
CHAIN_BUILDS = ["donovan-huitzil-pyron", "vsavjxae15-core", "vsavjxae15"]
PROGRAM_FILES = ["vm3j.03d", "vm3j.04d", "vm3j.05a", "vm3j.06b", "vm3j.07b", "vm3j.08a", "vm3j.09b", "vm3j.10b"]
FILE_BYTES = 0x80000
WINDOW = 16
LOOKAHEAD = 0x400
RAM_FROM, RAM_TO = 0xFF0000, 0x1000000
ROM_FROM, ROM_TO = 0x1000, 0x400000
EURO_WHY = ("passed on (user, 2026-10-05: \"lets pass on euro\"): the Euro set is not mapped; a lookup must raise")
RAM_NOTE_VSAVJX = (
    "the vsavjx_room frame-1 divergence is timing, not layout (wiki 'vsavjx Is Not Invisible to Stock Play'); per "
    "game tick over all work RAM (tools/stock_play_check.py) vsavjx read IDENTICAL to vsavj for 6,000 ticks at "
    "normal speed, dropped one tick at turbo (tick 1007) and lagged 2 frames in attract (tick 1446) [MEASURED] -- "
    "on builds before the deployed zip; the deployed zip itself is not stock-play-checked [OPEN]")
RAM_NOTE_AE = ("AE 1.5 and TOREMO change play by design (TOREMO when 0xFF80A4 == 0); no per-tick comparison against "
               "vsavj is claimed for this set: same addresses, values not claimed equal")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def flatten(o, path=()):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from flatten(v, path + (str(k),))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from flatten(v, path + (str(i),))
    else:
        yield ".".join(path), o


def kind_of(name, v):
    if not isinstance(v, int):
        return "other"
    if name.startswith("Player."):
        return "player-offset"
    if RAM_FROM <= v < RAM_TO:
        return "work-ram"
    if ROM_FROM <= v < ROM_TO:
        return "rom"
    return "offset"                     # small values: offsets from SYSTEM_BASE / a player base, strides, ids


def program(zip_path):
    z = zipfile.ZipFile(zip_path)
    return b"".join(z.read(n) for n in PROGRAM_FILES)


def provenance(upstream, sabotage):
    """The committed copy must be byte-identical to its upstream. Returns (sha256 of the copy, problem or None)."""
    copy = SOURCE.read_bytes()
    if upstream is None:
        return sha256(copy), None
    if not upstream.exists():
        return sha256(copy), ("upstream %s not found -- cannot confirm %s is current (pass --no-upstream to skip "
                              "this on purpose)" % (upstream, SOURCE.relative_to(ROOT)))
    up = upstream.read_bytes()
    if sabotage == "source":
        up += b"-- sabotage\n"
    if up != copy:
        same_table = parse(up.decode()) == parse(copy.decode())
        return sha256(copy), ("%s has DRIFTED from %s (sha256 %s.. vs %s..; the parsed table is %s) -- re-copy: "
                              "python3 tools/set_map.py --in %s --write"
                              % (SOURCE.relative_to(ROOT), upstream, sha256(copy)[:12], sha256(up)[:12],
                                 "identical, only text differs" if same_table else "DIFFERENT", upstream))
    return sha256(copy), None


def load_build(name):
    man = json.loads((PORTS / (name + ".expected-roms.json")).read_text())
    led = json.loads((PORTS / (name + ".writes.json")).read_text())
    if led.get("manifest") != name + ".expected-roms.json":
        raise SystemExit("set_map: %s.writes.json names manifest %r" % (name, led.get("manifest")))
    return man, led["writes"]


def write_key(w):
    return (w["at"], w["n"], w["view"], w["new"])


def layer_of_writes():
    """write key -> layer, by the first build in the chain whose ledger holds the identical write."""
    first = {}
    for b in CHAIN_BUILDS:
        man, writes = load_build(b)
        layer = man.get("layers", ["ports"])[-1]
        for w in writes:
            first.setdefault(write_key(w), layer)
    return first


def built_set(set_name, j, repo, layers, sabotage):
    """Measure one built set: the changed program bytes (68k addresses) and, per changed byte, its layer(s)."""
    build = BUILDS[set_name]
    man, writes = load_build(build)
    zp = repo / (set_name + ".zip")
    z = zipfile.ZipFile(zp)
    crc_bad = [n for n in PROGRAM_FILES if "%08x" % (binascii.crc32(z.read(n)) & 0xFFFFFFFF) != man["roms"][n].lower()]
    if crc_bad:
        raise SystemExit("set_map FAIL -- %s is not the build %s.expected-roms.json describes (program CRC differs: "
                         "%s)" % (zp, build, ", ".join(crc_bad)))
    x = program(zp)
    if len(j) != len(x) or len(j) != FILE_BYTES * len(PROGRAM_FILES):
        raise SystemExit("set_map: program images differ in size")
    if sabotage == "ledger":
        writes = [w for w in writes if w["at"] != "0x01AFB0"]       # the player-object draw hook
    under = {}                                                       # 68k address -> set of layers
    for w in writes:
        a, n = int(w["at"], 16), w["n"]
        lo, hi = (a & ~1, (a + n + 1) & ~1) if w["view"] == "opcode" else (a, a + n)
        for b in range(lo, hi):
            under.setdefault(b, set()).add(layers[write_key(w)])
    raw_changed = [i for i in range(len(j)) if j[i] != x[i]]
    changed = sorted(i ^ 1 for i in raw_changed)                     # raw files hold each word byte-swapped
    bare = [c for c in changed if c not in under]
    if bare:
        raise SystemExit("set_map FAIL -- %d byte(s) differ vsavj -> %s with no %s.writes.json write over them "
                         "(first 0x%06X): the ledger does not describe the image" % (len(bare), set_name, build, bare[0]))
    return {"raw_changed": raw_changed, "changed": changed, "under": under, "manifest": build,
            "zip_sha256": man["zip_sha256"], "layers": man.get("layers", ["ports"])}


def rom_column(set_name, v, addr, m, order):
    # raw files may hold words byte-swapped, so the window is widened by one byte each side
    lo, hi = v - 1, v + WINDOW + 1
    hits = [c for c in m["changed"] if lo <= c < hi]
    nxt = next((c for c in m["changed"] if v - 1 <= c < v + LOOKAHEAD), None)
    phase = sorted({p for c in hits for p in m["under"][c]}, key=order.index) or ["vsavj"]
    e = {"status": "patched-by-hack" if hits else "same", "addr": addr, "evidence": "MEASURED",
            "why": "the %d bytes at the address %s between vsavj.zip and %s.zip"
                   % (WINDOW, "differ" if hits else "are identical", set_name),
            "next_change": None if nxt is None else max(nxt - v, 0),
            "phase": phase}
    if nxt is not None:
        e["next_change_phase"] = sorted(m["under"][nxt], key=order.index)
    return e


def toremo_ram(table):
    """TOREMO's RAM writes (games/vsavae15/changes.json) as absolute work-RAM address -> [what]. Only the bases
    that are absolute here: a5 = SYSTEM_BASE, `player` = P1_BASE and P2_BASE. CSS-object offsets are left out."""
    doc = json.loads(AE15_CHANGES.read_text())["toremo"]["ram_written"]
    bases = {"a5": [table["SYSTEM_BASE"]], "player": [table["P1_BASE"], table["P2_BASE"]]}
    out = {}
    for r in doc:
        base = None
        for tok in r["ram"].split(","):
            m = re.search(r"(player|a5|CSS object)?\s*\+0x([0-9A-Fa-f]+)", tok)
            if not m:
                continue
            base = m.group(1) or base
            for b in bases.get(base, []):
                out.setdefault(b + int(m.group(2), 16), []).append("%s: %s" % (r["ram"], r["what"]))
    return out, doc


def build(upstream, sabotage):
    src_sha, problem = provenance(upstream, sabotage)
    if problem:
        raise SystemExit("set_map FAIL -- " + problem)
    table = parse(SOURCE.read_text())
    repo = find_rom_repo()
    j = program(repo / "vsavj.zip")
    layers = layer_of_writes()
    order = ["vsavj"] + json.loads((PORTS / "vsavjxae15.expected-roms.json").read_text())["layers"]
    sets = {s: built_set(s, j, repo, layers, sabotage) for s in BUILDS}
    toremo, toremo_doc = toremo_ram(table)
    entries = []
    for name, v in sorted(flatten(table)):
        k = kind_of(name, v)
        e = {"name": name, "kind": k, "vsavj": ("0x%06X" % v) if isinstance(v, int) else v}
        for s in BUILDS:
            if k == "rom":
                e[s] = rom_column(s, v, e["vsavj"], sets[s], order)
            elif k == "other":
                e[s] = {"status": "unknown", "evidence": "OPEN", "why": "not a number in the base map"}
            else:
                e[s] = {"status": "same", "addr": e["vsavj"], "evidence": "SOURCE",
                        "why": "the build writes ROM files only (build-port.py); the RAM layout is the game's",
                        "note": RAM_NOTE_VSAVJX if s == "vsavjx" else RAM_NOTE_AE}
                if s == "vsavjxae15" and k == "work-ram" and v in toremo:
                    e[s]["toremo_writes"] = toremo[v]
        e["vsav"] = {"status": "unknown", "evidence": "OPEN", "why": EURO_WHY}
        entries.append(e)
    meta = {"_generator": "tools/set_map.py", "base_set": "vsavj",
            "base_source": str(SOURCE.relative_to(ROOT)),
            "base_source_sha256": src_sha,
            "base_upstream": "nbneo-rr lua/data/vsav-offsets.lua (compared byte-for-byte by --write/--check)",
            "sets": {"vsavjx": "done: ROM entries measured, RAM entries same by construction (see note)",
                     "vsavjxae15": "done: ROM entries measured, RAM entries same by construction (see note)",
                     "vsav": "passed on (user, 2026-10-05): every entry unknown, not pending"},
            "builds": {s: {"manifest": "hacks/vsavjx/ports/%s.expected-roms.json" % m["manifest"],
                           "zip_sha256": m["zip_sha256"], "layers": m["layers"],
                           "program_bytes_changed": len(m["raw_changed"])} for s, m in sets.items()},
            "phase_order": order,
            "phase_rule": ("ROM entries only. A ledger write's layer is the first build of %s whose writes.json "
                           "holds the identical write; an entry's phase is the layers under its changed bytes, "
                           "['vsavj'] if none changed" % " -> ".join(CHAIN_BUILDS)),
            "toremo_ram_written": ["%s: %s" % (r["ram"], r["what"]) for r in toremo_doc],
            "status_vocabulary": ["same", "moved", "region-specific", "patched-by-hack", "unknown"],
            "rule": "absence of a name, or status unknown, must RAISE; never fall back to the vsavj value",
            "program_bytes_changed_vsavj_to_vsavjx": len(sets["vsavjx"]["raw_changed"]),
            "entries": len(entries)}
    return {"meta": meta, "entries": entries}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--in", dest="src")
    ap.add_argument("--upstream", type=Path, default=UPSTREAM)
    ap.add_argument("--no-upstream", action="store_true")
    ap.add_argument("--sabotage", nargs="?", const="entry", choices=["entry", "source", "ledger"])
    a = ap.parse_args()
    if a.write and a.src:
        shutil.copyfile(a.src, SOURCE)
    data = build(None if a.no_upstream else (Path(a.src) if a.src else a.upstream), a.sabotage)
    if a.sabotage == "entry":
        data["entries"][0]["vsavjx"]["status"] = "moved"
    text = json.dumps(data, indent=1) + "\n"
    if a.write:
        OUT.write_text(text)
        m = data["meta"]
        print("wrote %s: %d entries; program bytes differ vsavj -> %s" % (
            OUT.relative_to(ROOT), m["entries"],
            ", ".join("%s %d" % (s, b["program_bytes_changed"]) for s, b in m["builds"].items())))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("set_map %s" % ("ok" if ok else "FAIL -- %s differs from a fresh build" % OUT.relative_to(ROOT)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

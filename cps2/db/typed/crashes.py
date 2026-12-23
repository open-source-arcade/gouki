"""Crash captures the user chose to KEEP: games/<pack>/crashes/<name>/capture.json (probes/nbneo/crash-capture.lua).

A capture lands in the git-ignored .cache/crashes/ first; copying its capture.json under games/<pack>/crashes/<name>/
and committing it is the curation step. Only capture.json is read -- the savestate blob, work RAM and screens stay
out of git. Every row is MEASURED: the capture was read off a live machine. The call-chain validation (a call
instruction ends at the return address) is recomputed here from the capture's own code bytes by cps2/crash.py, the
same function tools/crash_report.py uses, so the table and the report cannot disagree.

  crash           one row per capture: set, trigger, fault, frame, speed byte, stacked PC/SR, patch, identity
  crash_register  d0..d7, a0..a7, usp, ssp, pc, sr as the trigger read them
  crash_stack     every code-looking longword on the faulting stack; `validated` = a call instruction ends there

Query it next to the ROM and the ports, e.g. which port block a donor-mirror return address sits in:
  SELECT s.crash, printf('0x%06X', s.addr), b.port, b.what FROM crash_stack s JOIN port_block b
    ON s.addr - 0xA00000 >= b.start_addr AND s.addr - 0xA00000 < b.end_addr WHERE s.validated
"""
from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE crash (
    game TEXT NOT NULL, name TEXT NOT NULL, set_name TEXT NOT NULL, trigger TEXT NOT NULL,
    fault_name TEXT, fault_number INTEGER, stub INTEGER, frame INTEGER, speed INTEGER,
    stacked_pc INTEGER, stacked_sr INTEGER, fault_stack TEXT, fault_sp INTEGER,
    injected TEXT, dump_patch_applied INTEGER, rom_pristine INTEGER, nbneo_git TEXT, rom_zip_sha256 TEXT,
    pc_ring_present INTEGER, pc_ring_absent_reason TEXT, replay_reproduced INTEGER, captured_utc TEXT,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, name));
CREATE TABLE crash_register (
    game TEXT NOT NULL, crash TEXT NOT NULL, name TEXT NOT NULL, value INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, crash, name));
CREATE TABLE crash_stack (
    game TEXT NOT NULL, crash TEXT NOT NULL, offset INTEGER NOT NULL, addr INTEGER NOT NULL, validated INTEGER NOT NULL,
    call_insn TEXT, call_at INTEGER, call_target INTEGER,
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, crash, offset));
"""
TABLES = ("crash", "crash_register", "crash_stack")
REGS = tuple("d%d" % i for i in range(8)) + tuple("a%d" % i for i in range(8)) + ("usp", "ssp", "pc", "sr")


@builder("crashes", SCHEMA, TABLES, order=90)
def build(conn, pack, ctx):
    from cps2 import crash as C
    g = pack.id
    for path, cap in ctx.docs("games/%s/crashes/%%/capture.json" % g):
        if not isinstance(cap, dict) or cap.get("format") != C.FORMAT:
            ctx.problems.append("%s: not a %s capture" % (path, C.FORMAT))
            continue
        name = path.split("/")[-2]
        f = cap.get("fault") or {}
        ef = cap.get("exception_frame") or {}
        m = cap.get("machine") or {}
        ring = cap.get("pc_ring") or {}
        rp = cap.get("replay") or {}
        inj = cap.get("injection") or {}
        insert(conn, "crash", [{
            "game": g, "name": name, "set_name": cap["game"]["set"], "trigger": cap["trigger"],
            "fault_name": f.get("name"), "fault_number": f.get("number"), "stub": hexint(f.get("stub")),
            "frame": cap.get("frame"), "speed": (cap.get("speed") or {}).get("at_trigger"),
            "stacked_pc": hexint(ef.get("pc")), "stacked_sr": hexint(ef.get("sr")),
            "fault_stack": cap.get("fault_stack"), "fault_sp": hexint(cap.get("fault_sp")),
            "injected": inj.get("kind"), "dump_patch_applied": int(bool((cap.get("dump_patch") or {}).get("applied"))),
            "rom_pristine": None if (m.get("rom_provenance") or {}).get("pristine") is None
            else int(m["rom_provenance"]["pristine"]),
            "nbneo_git": m.get("nbneo_git"), "rom_zip_sha256": (m.get("rom_zip") or {}).get("sha256"),
            "pc_ring_present": int(bool(ring.get("present"))), "pc_ring_absent_reason": ring.get("reason"),
            "replay_reproduced": None if not rp.get("ran") else int(bool(rp.get("reproduced"))),
            "captured_utc": cap.get("captured_utc"), "evidence": "MEASURED", "source_path": path}])
        r = cap.get("registers") or {}
        insert(conn, "crash_register", [{"game": g, "crash": name, "name": n, "value": hexint(r.get(n)),
                                         "evidence": "MEASURED", "source_path": path} for n in REGS if n in r])
        ok, bad = C.call_chain(cap)
        insert(conn, "crash_stack", [{
            "game": g, "crash": name, "offset": c["offset"], "addr": c["addr"], "validated": int(c["call"] is not None),
            "call_insn": (c["call"] or {}).get("insn"), "call_at": (c["call"] or {}).get("at"),
            "call_target": (c["call"] or {}).get("target"), "evidence": "MEASURED", "source_path": path}
            for c in sorted(ok + bad, key=lambda c: c["offset"])])

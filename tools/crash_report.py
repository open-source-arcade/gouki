#!/usr/bin/env python3
"""Read a crash capture (probes/nbneo/crash-capture.lua) and write the human report: the fault, the PC, and every
address on the faulting stack NAMED -- stock vsavj, a port thunk, donor code, or unknown.

    python3 tools/crash_report.py .cache/crashes/<name>             # print the report
    python3 tools/crash_report.py .cache/crashes/<name> --out r.txt # and write it
    python3 tools/crash_report.py .cache/crashes/<name> --finalize  # screen-*.bgrx -> .png, report.txt (the probe
                                                                    # runs this itself at the end of a capture)
    python3 tools/crash_report.py --check                           # the committed sample still reads as it did
    python3 tools/crash_report.py --check --sabotage                # perturb the sample: MUST exit 1
    python3 tools/crash_report.py --trail-ranges vsavjx             # PROBE_TRAIL for probes/nbneo/crash-trail.lua

Names come from games/vsav/vsavj-labels.json and the fact DB (.cache/gouki.sqlite): labels, move handlers, and
the port_* tables (blocks, thunk maps and patches, hand methods, port_site), which are the DB's typed view of the
hack's configs. Archival code does not read the hack's files itself (tools/deps.py). Without the DB a vsavjx
address's port class is reported ABSENT (`stock?` / `donor-image`), never guessed (--no-db forces that). Disassembly is of the capture's OWN code bytes, read live from the fetch view, so it shows
what the CPU executed on the hacked set, not what the stock image holds. Library: cps2/crash.py.
Wiki: "Crash Capture -- Every Fault, Written Down".
"""
import argparse
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import crash  # noqa: E402
from cps2.crash import h, num  # noqa: E402

SAMPLES = ROOT / "tests" / "data" / "crash-samples"


def report(cap: dict, syms: crash.Symbols) -> str:
    out = []
    w = out.append
    g = cap.get("game") or {}
    f = cap.get("fault")
    w("CRASH CAPTURE  %s" % cap.get("name"))
    w("  set %s (%s)   frame %s   captured %s" % (g.get("set"), g.get("title"), cap.get("frame"), cap.get("captured_utc")))
    sp = cap.get("speed") or {}
    w("  game speed byte %s = %s at the trigger (%s at the start)" % (sp.get("addr"), sp.get("at_trigger"), sp.get("at_start")))
    m = cap.get("machine") or {}
    pv = m.get("rom_provenance") or {}
    w("  nbneo %s%s  nb.version %s   ROM %s   zip sha256 %s" % (
        (m.get("nbneo_git") or "?")[:12], " (+%s dirty)" % m["nbneo_dirty_files"] if m.get("nbneo_dirty_files") else "",
        m.get("nb_version"), "pristine" if pv.get("pristine") else "PATCHED %s words seal %s" % (
            pv.get("patched_words"), pv.get("seal")), ((m.get("rom_zip") or {}).get("sha256") or "absent")[:16]))
    dp = cap.get("dump_patch") or {}
    w("  dump-screen patch (0x166): %s, word %s" % ("APPLIED" if dp.get("applied") else "not applied", dp.get("word_now")))
    inj = cap.get("injection")
    if inj:
        w("  INJECTED fault: %s at frame %s, PC -> %s (a test, not a real crash)" % (inj["kind"], inj["frame"], inj["pc"]))
    w("")
    if f:
        w("FAULT  %s (number %d, stub %s)" % (f["name"].upper(), f["number"], f["stub"]))
    else:
        w("TRIGGER  %s -- %s" % (cap.get("trigger"), cap.get("why")))
    ef = cap.get("exception_frame") or {}
    pc = crash.stacked_pc(cap)
    w("  PC     %s" % syms.describe(pc).line() if pc is not None else "  PC     absent")
    for n in syms.describe(pc).notes if pc is not None else []:
        w("         %s" % n)
    if f:
        meaning = {"fault": "the faulting instruction", "next": "the instruction AFTER the faulting one",
                   "near": "near the faulting instruction (group 0: the 68000 stacks an approximate PC)"}
        w("         the stacked PC is %s" % meaning.get(f.get("stacked_pc_is"), f.get("stacked_pc_is")))
        w("  SR     %s  (stacked: the SR when it faulted)" % crash.sr_text(num(ef.get("sr"))))
        if ef.get("status_word"):
            w("  access %s  status word %s  IR %s" % (ef.get("access_address"), ef.get("status_word"), ef.get("ir")))
        else:
            w("  access address / status word: absent -- %s" % ef.get("absent"))
    w("  faulting stack: %s %s" % (cap.get("fault_stack"), cap.get("fault_sp")))
    if cap.get("main_loop_last_frame") is not None:
        gap = (cap.get("frame") or 0) - cap["main_loop_last_frame"]
        w("  main loop last ran at frame %s (%d frame%s before the trigger)" % (cap["main_loop_last_frame"], gap,
                                                                             "" if gap == 1 else "s"))
    w("")
    if pc is not None:
        insns, start = crash.disasm_around(cap, pc)
        w("CODE at the PC (the capture's own bytes, code view as fetched)")
        if insns is None:
            w("  " + str(start))
        else:
            for i in insns:
                mark = "=>" if i.addr == pc else "  "
                w("  %s %s  %-20s %s %s" % (mark, h(i.addr), i.raw_bytes, i.mnemonic, i.operands))
            if f and f.get("stacked_pc_is") == "next":
                prev = [i for i in insns if i.addr < pc]
                if prev:
                    w("  the faulting instruction is the one before the PC: %s %s %s" % (
                        h(prev[-1].addr), prev[-1].mnemonic, prev[-1].operands))
        w("")
    r = cap.get("registers") or {}
    w("REGISTERS (%s)" % r.get("at"))
    for row in range(4):
        w("  " + "   ".join("d%d %s" % (i, r.get("d%d" % i)) for i in (row, row + 4)) + "   " +
          "   ".join("a%d %s" % (i, r.get("a%d" % i)) for i in (row, row + 4)))
    w("  usp %s   ssp %s   pc %s (%s)" % (r.get("usp"), r.get("ssp"), r.get("pc"), "the stub" if f else "where it stood"))
    for n in ("a0", "a1", "a2", "a3", "a4", "a5", "a6"):
        v = num(r.get(n))
        if v is not None and (v < crash.PROGRAM_END or crash.MIRROR <= v < crash.DONOR_END) and v >= 0x400:
            w("  %s points into program bytes: %s" % (n, syms.describe(v).line()))
    if f:
        bad = crash.saved_block_check(cap)
        w("  the game's own save (0xFF0018..0xFF0057) vs these registers: %s" % ("agrees, register for register"
                                                                                 if not bad else "; ".join(bad)))
    w("")
    ok, rej = crash.call_chain(cap)
    w("CALL CHAIN (return addresses on the faulting stack that a call instruction ends at; innermost first)")
    if not ok:
        w("  none found in the captured stack window")
    for c in ok:
        call = c["call"]
        w("  sp+%-3d %s" % (c["offset"], syms.describe(c["addr"]).line()))
        tgt = "" if call["target"] is None else " -> %s" % syms.describe(call["target"]).line().strip()
        w("         called by %s at %s%s" % (call["insn"], h(call["at"]), tgt))
        for n in syms.describe(c["addr"]).notes:
            w("         %s" % n)
    if rej:
        w("  (%d more code-looking longwords are NOT preceded by a call: data, or a stale frame -- %s)" % (
            len(rej), ", ".join(h(c["addr"]) for c in rej[:8])))
    w("")
    ring = cap.get("pc_ring") or {}
    w("PC RING")
    if not ring.get("present"):
        w("  absent: %s" % ring.get("reason"))
    else:
        pcs = [num(x) for x in ring.get("pcs") or []]
        w("  %s (capacity %s, read %s)" % (ring.get("summary"), ring.get("capacity"), ring.get("read_at")))
        runs, last = [], None
        for x in pcs[-64:]:
            cls = syms.describe(x).cls
            if last and last[0] == cls:
                last[2] = x; last[3] += 1
            else:
                last = [cls, x, x, 1]; runs.append(last)
        for cls, a, b, n in runs:
            w("  %-15s %s .. %s  (%d PCs)" % (cls, h(a), h(b), n))
    w("")
    hist = (cap.get("input_history") or {}).get("frames") or []
    w("INPUT (%s; last %d of %d frames before the trigger)" % ((cap.get("input_history") or {}).get("source"),
                                                             min(12, len(hist)), len(hist)))
    for e in hist[-12:]:
        w("  frame %-5s %s%s" % (e["frame"], ",".join(e.get("keys") or []) or "-",
                                 "   INJECT " + e["inject"] if e.get("inject") else ""))
    w("")
    rp = cap.get("replay") or {}
    if rp.get("ran"):
        w("REPLAY from frame %s: %s%s" % (rp.get("from_frame"), "REPRODUCED" if rp.get("reproduced") else "DID NOT REPRODUCE",
                                         "" if rp.get("reproduced") else " -- " + "; ".join(rp.get("differences") or [])))
        w("  compared: %s" % rp.get("compared"))
    else:
        w("REPLAY not run")
    oc = cap.get("outcome") or {}
    w("AFTERWARDS: 0x608 reboot ran %s, dump screen 0x168 ran %s, further stub hits %s" % (
        oc.get("reboot_608_runs"), oc.get("dump_168_runs"), oc.get("further_stub_hits")))
    w("")
    w("names from: " + ", ".join(syms.sources))
    if syms.port_absent:
        w("port facts (blocks, thunks, patched sites): ABSENT -- " + syms.port_absent)
    return "\n".join(out) + "\n"


def finalize(d: Path) -> list[Path]:
    """screen-*.bgrx -> .png (the probe's raw framebuffers), and report.txt."""
    from cps2.png import encode_png_rgb
    cap = crash.load(d)
    made = []
    for key in ("screen_at_fault", "screen_after"):
        s = (cap.get("files") or {}).get(key) or {}
        raw = d / s["raw"] if s.get("raw") else None
        if not raw or not raw.exists():
            continue
        b = raw.read_bytes()
        wd, ht, pitch = s["w"], s["h"], s["pitch"]
        if len(b) < pitch * ht:
            raise ValueError("%s: %d bytes, pitch %d x %d rows needs %d" % (raw, len(b), pitch, ht, pitch * ht))
        rgb = bytearray()
        for y in range(ht):
            row = b[y * pitch: y * pitch + wd * 4]
            for x in range(0, wd * 4, 4):             # memory order [B, G, R, X]
                rgb += bytes((row[x + 2], row[x + 1], row[x]))
        p = d / s["png"]
        p.write_bytes(encode_png_rgb(wd, ht, bytes(rgb)))
        made.append(p)
    p = d / "report.txt"
    p.write_text(report(cap, crash.Symbols.for_capture(cap)))
    made.append(p)
    return made


# ---- --check: the committed sample still reads as it did ----------------------------------------------------------

def check(sabotage: bool = False) -> list[str]:
    """every sample under tests/data/crash-samples/<name>/ (capture.json only: blob, screens and work RAM stripped)
    must give the readings its expected.txt pins. Symbolication runs with the fact DB OFF, so a bare clone gets the
    same answer. --sabotage changes one register the game also saved and moves the stacked PC by one instruction:
    the save-block cross-check and the PC readings must then fail."""
    bad = []
    dirs = sorted(d for d in SAMPLES.iterdir() if (d / "capture.json").exists())
    if not dirs:
        return ["no samples under %s" % SAMPLES]
    for d in dirs:
        cap = crash.load(d)
        if sabotage:
            cap = copy.deepcopy(cap)
            cap["registers"]["d3"] = "0x%08X" % (num(cap["registers"]["d3"]) ^ 1)
            cap["exception_frame"]["pc"] = "0x%08X" % (num(cap["exception_frame"]["pc"]) + 2)
        syms = crash.Symbols.for_capture(cap, db=False)

        def expect(label, got, want):
            if got != want:
                bad.append("%s: %s: got %r, expected %r" % (d.name, label, got, want))
        want = dict(line.split("=", 1) for line in (d / "expected.txt").read_text().splitlines()
                    if "=" in line and not line.startswith("#"))
        pc = crash.stacked_pc(cap)
        expect("stacked pc", h(pc), want["pc"])
        expect("pc class", syms.describe(pc).cls, want["pc_class"])
        expect("save block vs registers", crash.saved_block_check(cap), [])
        ok, _ = crash.call_chain(cap)
        expect("validated return addresses", ",".join(h(c["addr"]) for c in ok), want["chain"])
        expect("their classes", ",".join(syms.describe(c["addr"]).cls for c in ok), want["chain_classes"])
        insns, _ = crash.disasm_around(cap, pc)
        at = [i for i in (insns or []) if i.addr == pc]
        expect("instruction at pc", at[0].mnemonic if at else None, want["insn"])
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("capture", nargs="?", type=Path, help="a capture directory (or its capture.json)")
    ap.add_argument("--out", type=Path, help="also write the report here")
    ap.add_argument("--finalize", action="store_true", help="write screen PNGs and report.txt into the capture dir")
    ap.add_argument("--no-db", action="store_true", help="do not read .cache/gouki.sqlite")
    ap.add_argument("--check", action="store_true", help="verify the committed sample (check_all)")
    ap.add_argument("--sabotage", action="store_true", help="with --check: perturb the sample; MUST exit 1")
    ap.add_argument("--trail-ranges", metavar="SET", help="print PROBE_TRAIL for crash-trail.lua: every port block "
                    "of SET (vsavjx) as a mirror range, plus --trail-extra")
    ap.add_argument("--trail-extra", default="", help="more lo-hi ranges (hex) to append")
    a = ap.parse_args(argv)
    if a.trail_ranges:
        syms = crash.Symbols.for_capture({"game": {"set": a.trail_ranges}}, db=False)
        rs = sorted({(lo + crash.MIRROR, hi + crash.MIRROR) for lo, hi, _p, _w in syms.blocks})
        print(",".join("%X-%X" % r for r in rs) + ("," + a.trail_extra if a.trail_extra else ""))
        return 0
    if a.check:
        bad = check(a.sabotage)
        for b in bad:
            print("FAIL " + b)
        print("crash_report check: %s" % ("ok" if not bad else "%d problem(s)" % len(bad)))
        return 1 if bad else 0
    if not a.capture:
        ap.error("a capture directory is required (or --check)")
    if a.finalize:
        for p in finalize(a.capture):
            print(p)
        return 0
    cap = crash.load(a.capture)
    text = report(cap, crash.Symbols.for_capture(cap, db=False if a.no_db else None))
    sys.stdout.write(text)
    if a.out:
        a.out.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

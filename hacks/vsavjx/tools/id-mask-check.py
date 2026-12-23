#!/usr/bin/env python3
"""Every place stock vsavj masks a character id must be in the registry, and every built set must carry the hooks.

    python3 hacks/vsavjx/tools/id-mask-check.py                 # PASS/FAIL, exit 1 on any problem
    python3 hacks/vsavjx/tools/id-mask-check.py --sabotage      # one registry entry dropped: MUST exit 1

Checks (static: the cached vsavj image, the engine map, the port configs, the committed write ledgers):
  1. id_mask.scan over vsavj's opcode view finds a masked read (`move $382(An),Dn` then `andi #m,Dn`) that changes
     a port id only where `char_id_masks` names it (by its load address) -- and every entry's load, andi, mask and
     displaced bytes are still what the ROM holds there.
  2. each composed build's ledger (hacks/vsavjx/ports/<set>.writes.json) writes a `jsr` at every skip / unmasked /
     mute_call entry's vj_at -- the build carries the hook it was supposed to.
build-port.py runs the same scan on the FINISHED program (AE and TOREMO included) and refuses an unregistered site.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import id_mask  # noqa: E402

ROOT = HERE.parents[2]
PORTS = ROOT / "hacks" / "vsavjx" / "ports"
ENG = json.loads((PORTS / "_engine-vsavj.json").read_text())
LEDGERS = ("donovan-huitzil-pyron", "vsavjxae15")
H = lambda v: v if isinstance(v, int) else int(v, 16)


def main():
    sab = "--sabotage" in sys.argv
    code = (ROOT / ".cache" / "vsav" / "program-code.bin").read_bytes()   # vsavj: the target (cps2 pack 'vsav')
    entries = list(ENG.get("char_id_masks", []))
    if sab:
        entries = entries[1:]
        print("id-mask-check: SABOTAGE -- registry entry %s dropped" % ENG["char_id_masks"][0]["load"])
    ids = sorted({H(json.loads((PORTS / ("%s.json" % n)).read_text())["target_slot"]) for n in ("donovan", "huitzil", "pyron")})
    bad = id_mask.check_image(code, entries, ids)
    found = {l: (a, m) for l, a, m, _, _ in id_mask.scan(code)}
    for e in entries:
        l = H(e["load"])
        if l not in found or found[l] != (H(e["andi"]), H(e["mask"])):
            bad.append("registry %s: the ROM has %s there" % (e["load"], found.get(l)))
        if "vj_old" in e:
            at, old = H(e["vj_at"]), bytes.fromhex(e["vj_old"])
            if code[at:at + len(old)] != old:
                bad.append("registry %s: vj_old %s is not vsavj's bytes at %s (%s)" % (e["load"], e["vj_old"], e["vj_at"],
                                                                                  code[at:at + len(old)].hex().upper()))
    for led in LEDGERS:
        w = json.loads((PORTS / ("%s.writes.json" % led)).read_text())
        rows = w.get("writes", w) if isinstance(w, dict) else w
        jsr_at = {H(r["at"]) for r in rows if str(r.get("new", "")).upper().startswith("4EB9")}
        for e in entries:
            if e["handling"] in ("skip", "unmasked", "mute_call") and H(e["vj_at"]) not in jsr_at:
                bad.append("%s ledger: no hook jsr at %s (%s, load %s)" % (led, e["vj_at"], e["handling"], e["load"]))
    for b in bad:
        print("FAIL " + b)
    sites = id_mask.scan(code)
    print("id-mask-check %s -- %d masked char-id reads in vsavj, %d change a port id (%s), %d registered (%s)"
          % ("FAIL" if bad else "ok", len(sites), sum(1 for s in sites if id_mask.unsafe(s[2], ids)),
             ",".join("0x%02X" % i for i in ids), len(entries),
             ", ".join("%s %s" % (e["load"], e["handling"]) for e in entries)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

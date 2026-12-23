#!/usr/bin/env python3
"""id_table_audit -- enumerate every per-CHAR_ID table in vsavj and flag which
ones build-port does NOT repoint/copy. The systematic end of the "find a missed
table one garble at a time" loop (e.g. the CSS portrait bank-0x1B table 0x3AC000
that took a whole session to find by hand).

CPS2 QUIRK THIS MUST NOT BE BITTEN BY -- the DUAL VIEW. A table is read through
one of two decrypted images chosen by ADDRESSING MODE, not address
(reference/cps2 tables-both-views):
  * ADDRESS-REGISTER indexed  (moveal #T,aX ; aX@(0,dN:w))  -> the DATA view
  * PC-RELATIVE indexed       (movew %pc@(T,dN:w))          -> the OPCODE view
An addr-reg-only scan silently misses every PC-relative table (e.g. the gfx
bank_table 0x0282D4). So we scan the opcode image for BOTH idioms and report the
VIEW each table's data lives in -- the fix (and any content dump) must use that
view or it reads plausible garbage. (We never read table CONTENTS here, so the
CpsRom ^1 byte-swizzle does not apply; it would if an --emit step dumped rows.)

KINDS / fixes:
  POINTER (addr-reg, deref)  -> data view  -> repoint the row
  FLAT    (addr-reg, no deref)-> data view  -> write the row (palette_copies-style)
  PCREL   (pc-relative)      -> opcode view -> patch in the opcode image

    python3 tools/id_table_audit.py                 # audit vsavj (0..0x80000)
    python3 tools/id_table_audit.py --stop 0x100000 # wider scan
    python3 tools/id_table_audit.py --all           # include non-id-sourced hits

NOT in check_all (needs the decrypted image + reads the port configs).
"""
import argparse, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import dasm, image                    # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402
from tools.vsav_names import PLAYER            # noqa: E402


def ported_slots():
    """[(echo_slot, base_char)] the ports occupy, from their configs. The echo scheme
    is slot = base + 0x10 (a photocopy of the base char: Victor 0x03->Donovan 0x13,
    Morrigan 0x05->Pyron 0x15, Bishamon 0x08->Huitzil 0x18), so base = slot - 0x10."""
    root = repo_root() / "hacks" / "vsavjx" / "ports"
    out = []
    for cfg in root.glob("*.json"):
        if cfg.name.startswith("_") or "expected-roms" in cfg.name: continue
        try: j = json.loads(cfg.read_text())
        except Exception: continue
        s = j.get("target_slot")
        if s is None: continue
        s = int(s, 16) if isinstance(s, str) else s
        out.append((s, s - 0x10))
    return sorted(set(out))


# ids sampled to decide "does this table vary per char" (a spread across the roster).
_PCREL_SAMPLE = (0x01, 0x02, 0x03, 0x05, 0x08, 0x0A, 0x0C, 0x0F)


def _pcrel_entry(op, base, stride, idv):
    s = stride if stride in (2, 4, 8) else 2
    a = base + s * idv
    return bytes(op[a:a + s])


def _pcrel_resolutions():
    """How the ports account for a PC-relative per-char table entry their slot photocopies:
      patched  -- a target_patches word lies inside the slot's entry (vs2's donor value written in)
      ok       -- inherit_ok {"table": "0x..", "slot": "0x..", "why": ..}: REVIEWED, the inherited
                  entry is right (the vs2 twin gives the donor the same value/branch).
    Returns (patched_addrs:set[int], ok:set[(table, slot)])."""
    patched, ok = set(), set()
    for cfg in (repo_root() / "hacks" / "vsavjx" / "ports").glob("*.json"):
        if cfg.name.startswith("_") or "expected-roms" in cfg.name: continue
        try: j = json.loads(cfg.read_text())
        except Exception: continue
        for tp in j.get("target_patches", []):
            try: patched.add(int(tp["at"], 16))
            except (KeyError, ValueError): pass
        for e in j.get("inherit_ok", []):
            if "table" in e:
                try: ok.add((int(e["table"], 16), int(e["slot"], 16)))
                except (KeyError, ValueError, TypeError): pass
    return patched, ok


def _pcrel_slot_state(op, b, s, sl, ba, res):
    """'..' differs from base · 'P' patched · 'ok' reviewed · '%02X' inherits, UNRESOLVED."""
    if _pcrel_entry(op, b, s, sl) != _pcrel_entry(op, b, s, ba): return ".."
    patched, ok = res
    if any(b + s * sl <= a < b + s * sl + s for a in patched): return "P"
    if (b, sl) in ok: return "ok"
    return "%02X" % sl


def pcrel_candidates(hits):
    """From a scan()'s hits, the id-sourced PC-relative per-char tables (opcode view)
    where a ported slot PHOTOCOPIES its base char (slot = base+0x10) in a table that
    otherwise varies per char -- so the ported char silently inherits the base char's
    param/code. ADVISORY (the port runs without fixing them; some are harmless). The
    classification rule here is the single source of truth main()'s --pcrel view uses.
    Returns [{base, site, stride}]."""
    op = image.read(load_pack("vsav"), 0, 0x100000, view="opcode")
    ex, spans, _ = handled()
    slots = ported_slots(); res = _pcrel_resolutions()
    def tagged(b): return b in ex or any(lo <= b < hi for lo, hi, _ in spans)
    pc = [h for h in hits if h["kind"] == "PCREL" and h["id_sourced"] and h["stride"]]
    pbases = {h["base"] for h in pc}
    pc = [h for h in pc if (h["base"] - 2) not in pbases]        # dedupe 32-bit +2 halves
    out = []
    for h in pc:
        b, s = h["base"], h["stride"]
        if tagged(b): continue
        if len({_pcrel_entry(op, b, s, i) for i in _PCREL_SAMPLE}) <= 1: continue   # const
        states = [_pcrel_slot_state(op, b, s, sl, ba, res) for sl, ba in slots]
        if any(st not in ("..", "P", "ok") for st in states):      # some slot inherits, unresolved
            out.append({"base": b, "site": h["site"], "stride": s})
    return out


def _slot_overrides():
    """How the ports account for a vanilla CHAR_ID==slot check, by vsavj address:
      arm   -- engine_arms detour (near the site)        -> ported char takes its own path
      patch -- target_patches that edits the check        -> e.g. #0x18 -> #0xFF, falls through
      ok    -- inherit_ok: REVIEWED, the inherited behaviour is correct (the vs2 oracle also
               groups this char there), deliberately left. Format: {"site":"0x..","why":".."}.
    Returns (arm:set, patch:set, ok:set)."""
    arm, patch, ok = set(), set(), set()
    for cfg in (repo_root() / "hacks" / "vsavjx" / "ports").glob("*.json"):
        if cfg.name.startswith("_") or "expected-roms" in cfg.name: continue
        try: j = json.loads(cfg.read_text())
        except Exception: continue
        for a in j.get("engine_arms", []):
            try: arm.add(int(a["vsavj_site"], 16))
            except (KeyError, ValueError): pass
        for tp in j.get("target_patches", []):
            try: patch.add(int(tp["at"], 16))
            except (KeyError, ValueError): pass
        for e in j.get("inherit_ok", []):
            try: ok.add(int(e["site"], 16))
            except (KeyError, ValueError, TypeError): pass
    return arm, patch, ok


_AREG = {8: "a0", 9: "a1", 10: "a2", 11: "a3", 12: "a4", 13: "a5", 14: "a6/fp", 15: "a7"}
_ROLE = {"a3": "opponent", "a4": "self", "a6/fp": "self"}


def slot_inheritance(pack=None):
    """Per ported slot, every vanilla vsavj site that keys on CHAR_ID == slot -- the
    hardcoded engine behaviour the slot INHERITS (the code twin of the per-char table
    audit). The echo scheme puts a port in a vanilla VARIANT slot (base+0x10: 0x18 is
    Oboro Bishamon), so these fire for the ported char. Covers both forms:
      direct            cmpi #id,(0x382,aN)
      register-indirect move (0x382,aN),dM ; ... ; cmpi #id,dM   (before dM is reused)
    A site is 'armed' when a port engine_arm detours within 0x40 of it; otherwise the
    ported char runs the vanilla variant's behaviour there. Each unarmed site is a
    DECISION for the port: arm it (like the hover) or confirm the inherited behaviour
    is harmless. Returns {slot: [{addr, via, role, armed, effect}]} sorted by addr.
    Scope: CHAR_ID==imm COMPARES; a slot reached as a TABLE INDEX is the
    id_table_audit / pcrel domain, not this one."""
    pack = pack or load_pack("vsav")
    op = image.read(pack, 0, 0x100000, view="opcode")
    slots = {s for s, _ in ported_slots()}
    arm, patch, ok = _slot_overrides()
    out = {s: [] for s in slots}
    def aligned(addr):
        # a raw-byte hit is only real if addr is an INSTRUCTION boundary -- the bytes
        # 0C2x00id0382 also occur mid-instruction (e.g. inside an orib #44,(d16,aN,dM)).
        # Resync the stream from a few starts; if none reaches addr as an insn, reject.
        for back in (0x100, 0xFE, 0x102, 0x80):
            if any(x.addr == addr for x in dasm.iter_disassembly(pack, addr - back, addr + 2, view="opcode")):
                return True
        return False
    def effect(addr):
        ins = list(dasm.iter_disassembly(pack, addr, addr + 14, view="opcode"))[:3]
        return " ; ".join("%s %s" % (x.mnemonic, x.operands) for x in ins)
    def status(addr):
        if any(abs(addr - a) <= 6 for a in patch): return "armed(patch)"
        if any(abs(addr - a) < 0x40 for a in arm):  return "armed(engine_arm)"
        if addr in ok:                               return "inherit-ok(reviewed)"
        return "INHERITED(unreviewed)"
    def add(addr, v, via):
        st = status(addr)
        out[v].append({"addr": addr, "via": via, "role": _ROLE.get(via, "entity?"),
                       "status": st, "armed": st != "INHERITED(unreviewed)", "effect": effect(addr)})
    i = 0                                                   # direct: cmpi.b/w #id,(0x382,aN)
    while i < len(op) - 6:
        w = op[i] << 8 | op[i + 1]; disp = op[i + 4] << 8 | op[i + 5]
        if (w & 0xFFF8) == 0x0C28 and disp == PLAYER.CHAR_ID:
            if op[i + 3] in slots and aligned(i): add(i, op[i + 3], _AREG[(w & 7) | 8])
            i += 6; continue
        if (w & 0xFFF8) == 0x0C68 and disp == PLAYER.CHAR_ID:
            v = (op[i + 2] << 8 | op[i + 3]) & 0xFF
            if v in slots and aligned(i): add(i, v, _AREG[(w & 7) | 8])
            i += 6; continue
        i += 2
    i = 0                                                   # register-indirect
    while i < len(op) - 4:
        w = op[i] << 8 | op[i + 1]
        if (w & 0xF1F8) in (0x1028, 0x3028) and (op[i + 2] << 8 | op[i + 3]) == PLAYER.CHAR_ID:
            M = (w >> 9) & 7; src = _AREG[(w & 7) | 8]
            for ins in dasm.iter_disassembly(pack, i + 4, i + 4 + 44, view="opcode"):
                mm = re.search(r"#(-?\d+),%%d%d$" % M, ins.operands)
                if ins.mnemonic.startswith("cmp") and mm:
                    v = int(mm.group(1)) & 0xFF
                    if v in slots: add(ins.addr, v, src)
                    break
                if ins.mnemonic in ("rts", "rte", "jmp", "jsr", "bra", "braw", "bras"): break
                if re.search(r",%%d%d$" % M, ins.operands) and not ins.mnemonic.startswith(("cmp", "tst", "btst")):
                    break                                   # dM reused -> no longer the CHAR_ID
            i += 4; continue
        i += 2
    for s in out: out[s].sort(key=lambda h: h["addr"])
    return out


RE_BASE_IMM = re.compile(r"#(\d+),%(a\d)$")              # moveal #<dec>,%aX
RE_BASE_ABS = re.compile(r"^(0x[0-9a-f]+),%(a\d)$")      # lea 0x....,%aX
RE_INDEX    = re.compile(r"%(a\d)@\([0-9a-fx-]+,%(d\d):w\),%a\d$")   # aX@(disp,dN:w) deref/lea
RE_PCREL    = re.compile(r"%pc@\((0x[0-9a-f]+),%(d\d):w\)")          # %pc@(0xT,dN:w)
RE_SHIFT    = re.compile(r"#(\d+),%(d\d)$")              # lslw/lsll #k,%dN
RE_ADD_SELF = re.compile(r"%(d\d),%(d\d)$")              # addw %dN,%dN
RE_ID_READ  = re.compile(r"%a\d@\((898)\),%(d\d)$")      # moveb a*@(0x382),%dN  (898==0x382)
RE_MOVE_REG = re.compile(r"%(d\d),%(d\d)$")              # move* %dSrc,%dDst


def scan(pack, start, stop):
    abase, aage = {}, {}     # aReg -> (imm, at)
    dscale, did, dage = {}, set(), {}
    AGE, ic = 24, 0
    hits = {}

    def better(old, new):
        return (not old) or (new["id_sourced"] and not old["id_sourced"])

    for ins in dasm.iter_disassembly(pack, start, stop, view="opcode"):
        ic += 1
        m, ops = ins.mnemonic, ins.operands
        for r in list(aage):
            if ic - aage[r] > AGE: abase.pop(r, None); aage.pop(r, None)
        for r in list(dage):
            if ic - dage[r] > AGE: dscale.pop(r, None); did.discard(r); dage.pop(r, None)
        if m.startswith(("rts", "rte")):      # only a routine END clears the window
            abase.clear(); aage.clear(); dscale.clear(); did.clear(); dage.clear()
            continue

        if m in ("moveal", "movea", "lea"):
            mi = RE_BASE_IMM.search(ops); ma = RE_BASE_ABS.match(ops)
            adest = re.search(r",%(a\d)$", ops)
            adest = adest.group(1) if adest else None
            if mi:
                try: abase[mi.group(2)] = (int(mi.group(1)), ins.addr); aage[mi.group(2)] = ic
                except ValueError: pass
            elif ma and m == "lea":
                abase[ma.group(2)] = (int(ma.group(1), 16), ins.addr); aage[ma.group(2)] = ic
            elif adest and not RE_INDEX.search(ops):
                # aX loaded some other way (lea %pc@(...), (aN)+, etc.) and NOT the
                # table-read itself -> drop any stale base so the index doesn't
                # attribute to a wrong table. (The index form is handled by record.)
                abase.pop(adest, None); aage.pop(adest, None)

        mid = RE_ID_READ.search(ops)
        if mid and m.startswith("moveb"):
            did.add(mid.group(2)); dage[mid.group(2)] = ic; continue

        # dreg dataflow: an id register stays "the id" through SCALES (lsl/asl, add
        # self), through a MOVE from an id reg, and through an arithmetic COMBINE
        # with an id reg (addw %d6,%d0 -> d0 now contains the id). It STOPS being
        # the id when it is RELOADED from a constant / non-0x382 memory / another
        # non-id reg. This split is what separated the real 0x3AC000 (id built as
        # sub*16+id via addw %d6) from false positives indexed by a constant/fp@3.
        dest = re.search(r",%(d\d)$", ops)
        dest = dest.group(1) if dest else None
        reg2 = re.search(r"%(d\d),%(d\d)$", ops)      # dSrc,dDst (both dregs)
        src = reg2.group(1) if reg2 else None

        if m.startswith(("cmp", "tst", "btst", "chk")):  # READ-ONLY: no dreg write
            pass
        elif m in ("lslw", "lsll", "aslw", "asll"):   # scale: keep id, grow stride
            ms = RE_SHIFT.search(ops)
            if ms:
                r = ms.group(2); dscale[r] = dscale.get(r, 0) + int(ms.group(1)); dage[r] = ic
        elif m.startswith("addw") and src and src == dest:   # addw dN,dN = scale x2
            dscale[dest] = dscale.get(dest, 0) + 1; dage[dest] = ic
        elif src:                                     # op dSrc,dDst (both dregs)
            if m.startswith(("movew", "movel", "moveq", "moveb")):   # MOVE: replace
                (did.add if src in did else did.discard)(dest); dage[dest] = ic
                if src in dscale: dscale[dest] = dscale[src]
                else: dscale.pop(dest, None)
            else:                                     # add/or/and/sub/eor: COMBINE
                if src in did: did.add(dest); dage[dest] = ic
        elif dest:                                    # dDst <- immediate / memory
            if m.startswith(("addq", "subq", "addi", "subi", "ori", "andi", "eori")):
                pass                                  # transform an existing value; keep status
            else:                                     # move/moveq/clr/and/... -> reload, clear
                did.discard(dest); dscale.pop(dest, None)

        def record(base, kind, view, dreg):
            stride = 1 << dscale.get(dreg, 0) if dreg in dscale else None
            idsrc = dreg in did
            h = dict(base=base, kind=kind, view=view, stride=stride,
                     id_sourced=idsrc, site=ins.addr)
            if better(hits.get(base), h): hits[base] = h

        # PC-relative table (OPCODE view) -- the quirk the addr-reg scan missed
        mp = RE_PCREL.search(ops)
        if mp:
            record(int(mp.group(1), 16), "PCREL", "opcode", mp.group(2))

        # address-register table (DATA view): POINTER if deref (moveal), FLAT if lea
        idx = RE_INDEX.search(ops)
        if idx and m in ("moveal", "movea", "lea"):
            areg, dreg = idx.groups()
            if areg in abase:
                base, _ = abase[areg]
                record(base, "POINTER" if m != "lea" else "FLAT", "data", dreg)
    return list(hits.values())


def handled():
    """Return (exact:dict addr->label, spans:list of (lo,hi,label)) that build-port
    repoints/copies: engine.tables (incl. the family sub-table span) + char_tables."""
    root = repo_root() / "hacks" / "vsavjx" / "ports"
    ex, spans, pc_targets = {}, [], []

    def H(x): return int(x, 16) if isinstance(x, str) else x

    def strs(v):
        if isinstance(v, str) and v.startswith("0x"): yield v
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str) and x.startswith("0x"): yield x

    eng = json.loads((root / "_engine-vsavj.json").read_text())
    for k, v in eng.get("tables", {}).items():
        if not isinstance(v, dict):
            for a in strs(v): ex[H(a)] = "engine.tables.%s" % k
            continue
        vj = v.get("vsavj")
        if k == "family" and isinstance(vj, list):   # bases + stride + per-base row counts
            stride = H(v.get("stride", "0x80")); counts = v.get("tables", [])
            for i, b in enumerate(vj):
                n = counts[i] if i < len(counts) else 1
                spans.append((H(b), H(b) + n * stride, "engine.tables.family"))
        else:
            for a in strs(vj) if vj is not None else []: ex[H(a)] = "engine.tables.%s" % k
            for sv in v.values():                     # nested {base:{vsavj,..}}
                if isinstance(sv, dict) and "vsavj" in sv:
                    for a in strs(sv["vsavj"]): ex[H(a)] = "engine.tables.%s" % k

    # tables whose port rows are reached by a code special case (engine palette_formulas), not by a row write
    for pf in eng.get("palette_formulas", []):
        if "table" in pf: ex[H(pf["table"])] = "engine.palette_formulas.%s" % pf.get("set", "?")

    for cfg in root.glob("*.json"):
        if cfg.name.startswith("_") or "expected-roms" in cfg.name or cfg.name.endswith(".writes.json"): continue
        try: j = json.loads(cfg.read_text())
        except Exception: continue
        for ct in j.get("char_tables", []):
            if "vsavj" in ct: ex[H(ct["vsavj"])] = "%s.char_tables" % cfg.stem
        pt = j.get("palette_table")
        if isinstance(pt, dict) and "vsavj" in pt: ex[H(pt["vsavj"])] = "%s.palette_table" % cfg.stem
        # palette_copies write ROWS of a FLAT per-id table -- record them so a table
        # whose ported rows are filled this way isn't flagged as entirely MISSED.
        pcs = j.get("palette_copies")
        if isinstance(pcs, list):
            for cp in pcs:
                try:
                    t0 = H(cp["target"]); ts = H(cp.get("target_stride", "0x20"))
                    for col in range(int(cp.get("colours", 1))):
                        pc_targets.append((t0 + col * ts, "%s.palette_copies" % cfg.stem))
                except (KeyError, ValueError): pass
    return ex, spans, pc_targets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=lambda s: int(s, 0), default=0x0)
    ap.add_argument("--stop", type=lambda s: int(s, 0), default=0x80000)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--pcrel", action="store_true", help="also list PC-relative (opcode-view) hits")
    ap.add_argument("--slots", action="store_true", help="per-slot inheritance: vanilla CHAR_ID==slot code checks")
    args = ap.parse_args()

    raw = scan(load_pack("vsav"), args.start, args.stop)
    ex, spans, pc_targets = handled()
    hits = [h for h in raw if 0x1000 <= h["base"] < 0x400000]
    if not args.all: hits = [h for h in hits if h["id_sourced"]]
    hits.sort(key=lambda h: h["base"])

    def tag(base):
        if base in ex: return ex[base]
        for lo, hi, lbl in spans:
            if lo <= base < hi: return lbl
        for k, v in ex.items():
            if 0 <= base - k < 0x400: return v + " (row)"
        # a FLAT per-id table whose ported rows are written via palette_copies:
        # a target row sits at base + id*stride (<= ~64 rows above the base).
        for t, lbl in pc_targets:
            if base <= t < base + 0x800: return lbl
        return None

    # PC-relative hits conflate per-char DATA tables with jump/dispatch state
    # machines, so they are opt-in (--pcrel). The clean add-a-char checklist is
    # the addr-register POINTER/FLAT data-view tables.
    data_hits = [h for h in hits if h["kind"] in ("POINTER", "FLAT")]
    pcrel_hits = [h for h in hits if h["kind"] == "PCREL"]

    def emit(rows, title):
        print("\n%s" % title)
        print("%-10s %-8s %-6s %-7s %-4s %-9s %s" % ("TABLE", "KIND", "VIEW", "STRIDE", "ID?", "SITE", "build-port"))
        miss = 0
        for h in rows:
            t = tag(h["base"]); miss += 0 if t else 1
            print("0x%08X %-8s %-6s %-7s %-4s 0x%06X  %s" % (
                h["base"], h["kind"], h["view"],
                ("0x%X" % h["stride"]) if h["stride"] else "?",
                "yes" if h["id_sourced"] else "no", h["site"], t or "*** MISSED ***"))
        return miss

    print("id-keyed table audit of vsavj  (scan 0x%06X..0x%06X)" % (args.start, args.stop))
    missed = emit(data_hits, "PER-CHAR DATA TABLES (addr-register; the add-a-char checklist):")
    print("\n%d data table(s); %d MISSED by build-port." % (len(data_hits), missed))
    print("fix by KIND: POINTER=repoint the row (data view) · FLAT=write the row (palette_copies-style, data view)")
    if args.pcrel:
        # PC-RELATIVE per-char tables (opcode view) are flat per-char params/coords
        # (e.g. 0x055344: a facing-flipped X/Y offset into fp+16/fp+20, like 0xBE27A
        # but PC-relative) and the occasional jump table. The ADD-A-CHAR check for
        # these is: a ported slot that PHOTOCOPIES its base char (slot = base+0x10)
        # in a table that otherwise varies per char -> the ported char silently
        # inherits the base char's value. Unlike the data misses this is ADVISORY:
        # the port runs without it, and some inherited params are harmless -- but it
        # is the systematic list of per-char CODE/params the mirror does NOT cover.
        op = image.read(load_pack("vsav"), 0, 0x100000, view="opcode")
        slots = ported_slots(); res = _pcrel_resolutions()
        cand_bases = {c["base"] for c in pcrel_candidates(raw)}   # single source of truth
        pbases = {h["base"] for h in pcrel_hits}
        pr = [h for h in pcrel_hits if (h["base"] - 2) not in pbases]   # dedupe 32-bit +2 halves
        print("\nPER-CHAR PC-RELATIVE TABLES (opcode view; flat per-char params/coords + jump tables):")
        print("ADD-A-CHAR check for CODE/params -- a ported slot (base+0x10) that photocopies its base char:")
        print("%-10s %-6s %-9s %-10s %s" % ("TABLE", "STRIDE", "SITE", "ECHO-ALIAS", "CLASS"))
        cand = 0
        for h in sorted(pr, key=lambda h: h["base"]):
            b, s = h["base"], h["stride"] or 2
            t = tag(b)
            states = [_pcrel_slot_state(op, b, s, sl, ba, res) for sl, ba in slots]
            echo = " ".join("%-2s" % st for st in states) or "--"
            if t:                        cls = t
            elif b in cand_bases:        cls = "*** CANDIDATE: ported slot inherits base ***"; cand += 1
            elif any(st in ("P", "ok") for st in states):
                cls = "resolved: P = vs2 value patched in, ok = reviewed, correct to inherit"
            elif len({_pcrel_entry(op, b, s, i) for i in _PCREL_SAMPLE}) <= 1:
                cls = "const (not per-char)"
            else:                        cls = "per-char, ported slot already differs"
            print("0x%08X %-6s 0x%06X %-10s %s" % (
                b, ("0x%X" % h["stride"]) if h["stride"] else "?", h["site"], echo, cls))
        print("\n%d PC-relative CANDIDATE(s): per-char opcode-view tables a ported slot photocopies from its base." % cand)
        print("fix: write the donor char's entry into the echo slot (opcode-image patch + mbdcps2 re-encrypt,")
        print("     the same path as the PC-relative bank word 0x0282D4). ADVISORY -- confirm each matters before fixing.")
    else:
        print("\n(+%d PC-relative hits hidden -- opcode-view per-char tables; re-run with --pcrel)" % len(pcrel_hits))

    if args.slots:
        name = {0x13: "Victor-variant slot", 0x15: "Morrigan-variant slot", 0x18: "Oboro Bishamon slot"}
        inh = slot_inheritance(load_pack("vsav"))
        print("\nPER-SLOT INHERITANCE (opcode view; vanilla CHAR_ID==slot code checks the port must decide):")
        print("ADD-A-CHAR check for CODE the slot INHERITS -- the hardcoded twin of the table audit.")
        for sid in sorted(inh):
            rows = inh[sid]; un = [r for r in rows if not r["armed"]]
            print("\n  slot 0x%02X (%s): %d site(s), %d unreviewed" % (sid, name.get(sid, "?"), len(rows), len(un)))
            for r in rows:
                print("    0x%06X via %-6s %-8s %-20s %s" % (
                    r["addr"], r["via"], r["role"], r["status"], r["effect"]))
        tot = sum(1 for s in inh for r in inh[s] if not r["armed"])
        print("\n%d UNREVIEWED slot-id check(s): each needs a decision -- arm it (engine_arm / target_patch" % tot)
        print("neutralising the #slot compare) or mark inherit_ok after the vs2 oracle confirms the inherited")
        print("behaviour is right. (compares only; a slot reached as a table index is the data/--pcrel audit.)")


if __name__ == "__main__":
    main()

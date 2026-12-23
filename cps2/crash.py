"""Read a crash capture (probes/nbneo/crash-capture.lua) and name every address in it.

    from cps2 import crash
    cap = crash.load(Path(".cache/crashes/vsavj-illegal-..."))          # the capture.json, parsed
    syms = crash.Symbols.for_capture(cap)                               # labels, ports, thunk maps (+ the fact DB)
    syms.describe(0xA54CE2)   # -> Where(cls='donor', text='huitzil donor code ...', ...)

A capture is MEASURED: every byte in it was read off a live machine. Naming an address is not: a label is an
ANNOTATION, a port block is the hack's design record, a thunk map is ROM-derived. `Where.evidence` says which.

THE CLASSES an address falls in (only a vsavjx capture can be anything but stock/unknown):
  stock           vsavj's own program region (0x000000..0x3FFFFF) with no hack fact on it
  hack-patched    a vsavj site the hack rewrote (a port's target_patches / hooks / engine_arms / recogniser stubs)
  thunk           the entry of a vsavj routine donor code is redirected to (thunk-patch `new`, thunk-map `vsavj`,
                  hand_methods `vsavj`): a port THUNK target
  donor           the donor image (mapped at donor address + 0xA00000), inside a block a port config claims
  donor-unported  the donor image, but in NO port's block: code nobody ported is running
  unknown         anything else (work RAM, I/O, unmapped): the CPU is executing something that is not program ROM

  donor-image     (no fact DB) the donor image; which port's block it is in is ABSENT, not guessed
  stock?          (no fact DB) vsavj's program region; whether the hack patched it is ABSENT, not guessed

Stdlib only. Port facts come from the fact DB's port_* tables (built from the hack's committed configs by
cps2/db/typed/ports.py, the one sanctioned reader of hacks/ in the archival layer -- tools/deps.py). Without the DB
a vsavjx address is never called plain `stock`: that would be the silent-wrong-answer rule 1 forbids.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from cps2.gamepack import repo_root

MIRROR = 0xA00000
PROGRAM_END = 0x400000
DONOR_END = MIRROR + 0x400000
FORMAT = "gouki-crash-capture/1"

# calls whose last byte ends right before a return address: (bytes back, opcode word mask, value, name)
# 68000 PRM: jsr <ea> = 0100 1110 10 <mode><reg>; bsr = 0110 0001 <disp8> (disp8 0 -> .w, 0xFF is 68020 .l)
_CALLS = (
    (2, 0xFFF8, 0x4E90, "jsr (An)"),
    (4, 0xFFF8, 0x4EA8, "jsr d16(An)"),
    (4, 0xFFF8, 0x4EB0, "jsr d8(An,Xn)"),
    (4, 0xFFFF, 0x4EB8, "jsr abs.w"),
    (6, 0xFFFF, 0x4EB9, "jsr abs.l"),
    (4, 0xFFFF, 0x4EBA, "jsr d16(PC)"),
    (4, 0xFFFF, 0x4EBB, "jsr d8(PC,Xn)"),
    (4, 0xFFFF, 0x6100, "bsr.w"),
)


def h(v: int | None, w: int = 6) -> str:
    return "--" if v is None else "0x%0*X" % (w, v)


def num(v) -> int | None:
    if v is None:
        return None
    if isinstance(v, int):
        return v
    return int(str(v), 16)


def load(path: Path) -> dict:
    p = Path(path)
    if p.is_dir():
        p = p / "capture.json"
    cap = json.loads(p.read_text())
    if cap.get("format") != FORMAT:
        raise ValueError("%s: format %r, expected %r" % (p, cap.get("format"), FORMAT))
    return cap


# ---- the bytes a capture holds ----------------------------------------------------------------------------------

class CodeBytes:
    """the capture's code windows as one sparse address -> byte map (code view, as fetched)."""

    def __init__(self, cap: dict):
        self.b: dict[int, int] = {}
        for w in cap.get("code_windows") or []:
            if not w.get("hex"):
                continue
            base = num(w["base"])
            for i, x in enumerate(bytes.fromhex(w["hex"])):
                self.b[base + i] = x

    def get(self, a: int, n: int) -> bytes | None:
        try:
            return bytes(self.b[a + i] for i in range(n))
        except KeyError:
            return None

    def w16(self, a: int) -> int | None:
        x = self.get(a, 2)
        return None if x is None else int.from_bytes(x, "big")


def call_before(code: CodeBytes, ret: int) -> dict | None:
    """the call instruction that ENDS at `ret` (so `ret` is its return address), or None. Target when computable."""
    for back, mask, val, name in _CALLS:
        op = code.w16(ret - back)
        if op is None or (op & mask) != val:
            continue
        target = None
        if name == "jsr abs.l":
            target = int.from_bytes(code.get(ret - 4, 4), "big")
        elif name == "jsr abs.w":
            target = int.from_bytes(code.get(ret - 2, 2), "big", signed=True) & 0xFFFFFF
        elif name in ("jsr d16(PC)", "bsr.w"):
            target = (ret - 2 + int.from_bytes(code.get(ret - 2, 2), "big", signed=True)) & 0xFFFFFF
        return {"at": ret - back, "insn": name, "target": target}
    op = code.w16(ret - 2)
    if op is not None and (op & 0xFF00) == 0x6100 and (op & 0xFF) not in (0x00, 0xFF):
        d = op & 0xFF
        d = d - 256 if d >= 128 else d
        return {"at": ret - 2, "insn": "bsr.b", "target": (ret + d) & 0xFFFFFF}
    return None


# ---- naming addresses -------------------------------------------------------------------------------------------

@dataclass
class Where:
    addr: int
    cls: str
    text: str
    evidence: str
    label: str | None = None
    notes: list[str] = field(default_factory=list)

    def line(self) -> str:
        s = "%s  %-15s %s" % (h(self.addr), self.cls, self.text)
        if self.label:
            s += "  <%s>" % self.label
        return s


@dataclass
class Symbols:
    hack: bool                                   # the capture's set is a hack (vsavjx): port facts apply
    labels: dict[int, tuple[str, str, str]] = field(default_factory=dict)   # addr -> (label, comment, source)
    handlers: dict[int, str] = field(default_factory=dict)                  # move handler entry -> what
    blocks: list[tuple[int, int, str, str]] = field(default_factory=list)   # donor lo, hi, port, what
    thunks: dict[int, list[str]] = field(default_factory=dict)              # vsavj entry -> why
    patched: list[tuple[int, int, str, str]] = field(default_factory=list)  # vsavj lo, hi, port, why
    donor_twin: dict[int, tuple[int, str]] = field(default_factory=dict)    # donor addr -> (vsavj addr, port)
    sources: list[str] = field(default_factory=list)

    port_absent: str | None = None              # why the port facts are missing (a hack capture with no fact DB)

    @classmethod
    def for_capture(cls, cap: dict, root: Path | None = None, db: Path | str | bool | None = None) -> "Symbols":
        """`db`: None = the default fact DB if it exists, a path = that DB, False = none. The hack's port facts
        (blocks, thunks, patched sites) come ONLY from the DB's port_* tables -- the typed view of the hack's
        configs (cps2/db/typed/ports.py); archival code does not read the hack's files itself (tools/deps.py)."""
        root = root or repo_root()
        s = cls(hack=(cap.get("game") or {}).get("set") == "vsavjx")
        s._labels(root)
        path = None if db is False else (Path(db) if db else root / ".cache" / "gouki.sqlite")
        if path is not None and path.exists():
            s._db(path, (cap.get("game") or {}).get("set"))
        elif s.hack:
            s.port_absent = ("no fact DB (%s) -- run python3 tools/db_build.py --write" % path if path is not None
                             else "the fact DB was turned off (--no-db)")
        return s

    def _labels(self, root: Path):
        p = root / "games" / "vsav" / "vsavj-labels.json"
        if p.exists():
            for k, v in json.loads(p.read_text()).items():
                self.labels[int(k, 16)] = (v.get("label"), v.get("comment") or "", "games/vsav/vsavj-labels.json")
            self.sources.append("games/vsav/vsavj-labels.json")

    def _db(self, path: Path, set_name: str | None):
        try:
            conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        except sqlite3.Error as e:
            self.sources.append("%s unreadable: %s" % (path.name, e))
            self.port_absent = "fact DB unreadable: %s" % e
            return
        have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if {"character", "move"} <= have:
            names = dict(conn.execute("SELECT char_id, name FROM character WHERE game='vsav'"))
            for cid, n, move, handler in conn.execute(
                    "SELECT char_id, n, move, handler FROM move WHERE game='vsav' AND handler IS NOT NULL"):
                self.handlers.setdefault(handler, "%s special #%d handler: %s" % (names.get(cid, cid), n, move))
        if "label" in have:
            for a, label, comment, src in conn.execute("SELECT addr, label, comment, source_path FROM label "
                                                       "WHERE game='vsav'"):
                self.labels.setdefault(a, (label, comment or "", src))
        self.sources.append("%s (labels, move handlers%s)" % (path.name, ", port tables" if self.hack else ""))
        if not self.hack:
            conn.close()
            return
        need = {"port_block", "port_thunk_patch", "port_thunk_map", "port_hand_method", "port_site"}
        if not need <= have:
            self.port_absent = "the fact DB has no %s table -- rebuild it" % ", ".join(sorted(need - have))
            conn.close()
            return
        mine = "%%/%s/%%" % set_name                    # the hack's own directory is named after its set
        q = lambda sql: conn.execute(sql, (mine,)).fetchall()   # noqa: E731
        for lo, hi, port, what in q("SELECT start_addr, end_addr, port, what FROM port_block WHERE game='vsav' "
                                    "AND source_path LIKE ? ORDER BY port, ordinal"):
            self.blocks.append((lo, hi, port, what))
        for lo, hi, owner, kind, what, old in q("SELECT start_addr, end_addr, owner, kind, what, displaced FROM "
                                                "port_site WHERE game='vsav' AND source_path LIKE ?"):
            self.patched.append((lo, hi, owner, "%s: %s%s" % (kind, (what or "")[:120],
                                                              " (displaced %s)" % old if old else "")))
        for site, old, new, port, why in q("SELECT site, old_value, new_value, port, why FROM port_thunk_patch "
                                           "WHERE game='vsav' AND source_path LIKE ?"):
            self.thunks.setdefault(num(new), []).append("%s thunk-patch: donor site %s called donor %s (%s)" % (
                port, h(site), h(num(old)), why))
        for dn, tg, port, method in q("SELECT donor_addr, target_addr, port, method FROM port_thunk_map "
                                      "WHERE game='vsav' AND source_path LIKE ? AND target_addr IS NOT NULL"):
            self.thunks.setdefault(tg, []).append("%s thunk-map: donor %s (%s)" % (port, h(dn), method))
            if dn is not None:
                self.donor_twin.setdefault(dn, (tg, port))
        for dn, tg, port, kind, method in q("SELECT donor_addr, target_addr, port, kind, method FROM port_hand_method "
                                            "WHERE game='vsav' AND source_path LIKE ? AND target_addr IS NOT NULL"):
            self.thunks.setdefault(tg, []).append("%s %s: donor %s (%s)" % (port, kind, h(dn), method))
            self.donor_twin[dn] = (tg, port)
        if not self.blocks:
            self.port_absent = "the fact DB has no port rows for set %s" % set_name
        conn.close()

    def _label_near(self, a: int, reach: int = 0x400) -> str | None:
        best = None
        for la, (lab, _c, _s) in self.labels.items():
            if la <= a and a - la <= reach and (best is None or la > best[0]):
                best = (la, lab)
        if best is None:
            return None
        return best[1] if best[0] == a else "%s+0x%X" % (best[1], a - best[0])

    def describe(self, a: int) -> Where:
        lab = self._label_near(a)
        if a >= MIRROR and a < DONOR_END:
            d = a - MIRROR
            if not self.hack:
                return Where(a, "unknown", "the donor-mirror range, but this set has no mirror", "ROM", lab)
            if self.port_absent:
                return Where(a, "donor-image", "vsav2 %s; which port block, if any: ABSENT -- %s" % (h(d), self.port_absent),
                             "MEASURED", lab)
            for lo, hi, port, what in self.blocks:
                if lo <= d < hi:
                    w = Where(a, "donor", "%s donor code, vsav2 %s in block %s..%s (%s)" % (
                        port, h(d), h(lo), h(hi), what), "ANNOTATION", lab)
                    break
            else:
                w = Where(a, "donor-unported", "vsav2 %s: the donor image, in NO port's block" % h(d), "ANNOTATION", lab)
            if d in self.donor_twin:
                v, port = self.donor_twin[d]
                w.notes.append("vsavj twin of this donor entry: %s (%s maps)" % (h(v), port))
            return w
        if 0 <= a < PROGRAM_END:
            if self.hack and self.port_absent:
                w = Where(a, "stock?", "vsavj program region; hack-patched or thunk: ABSENT -- " + self.port_absent,
                          "MEASURED", lab)
                return w
            if self.hack:
                for lo, hi, port, why in self.patched:
                    if lo <= a < hi:
                        return Where(a, "hack-patched", "%s rewrote vsavj here: %s" % (port, why[:140]), "ANNOTATION", lab)
                if a in self.thunks:
                    return Where(a, "thunk", "vsavj routine entry donor code is redirected to: "
                                 + "; ".join(sorted(set(self.thunks[a]))[:3]), "ROM", lab)
            w = Where(a, "stock", "vsavj program", "ROM", lab)
            if a in self.handlers:
                w.notes.append(self.handlers[a])
            else:
                near = [(a - e, t) for e, t in self.handlers.items() if 0 < a - e <= 0x100]
                if near:
                    off, t = min(near)
                    w.notes.append("0x%X past %s" % (off, t))
            if self.hack:
                near = [(a - e, e) for e in self.thunks if 0 < a - e <= 0x80]
                if near:
                    off, e = min(near)
                    w.notes.append("0x%X past thunk target %s" % (off, h(e)))
            return w
        if 0xFF0000 <= a <= 0xFFFFFF:
            return Where(a, "unknown", "work RAM: the CPU is executing data", "MEASURED", lab)
        return Where(a, "unknown", "not program ROM, not the donor mirror", "MEASURED", lab)


# ---- the derived reading of one capture -------------------------------------------------------------------------

def stacked_pc(cap: dict) -> int | None:
    ef = cap.get("exception_frame")
    if ef and ef.get("pc"):
        return num(ef["pc"])
    return num((cap.get("registers") or {}).get("pc"))


def call_chain(cap: dict) -> tuple[list[dict], list[dict]]:
    """(validated, rejected) return-address candidates from the faulting stack. Validated = a call instruction ends
    exactly at the address, in the captured code bytes."""
    code = CodeBytes(cap)
    ok, bad = [], []
    for c in cap.get("return_candidates") or []:
        v = num(c["value"])
        call = call_before(code, v)
        (ok if call else bad).append({"offset": c["offset"], "addr": v, "call": call})
    return ok, bad


def saved_block_check(cap: dict) -> list[str]:
    """the game's own save (0xFF0018 d0 .. 0xFF0050 a6, 0xFF0054 SP) against the registers the hook read. [] = agree."""
    sb = cap.get("saved_block")
    regs = cap.get("registers") or {}
    if not sb or not sb.get("hex"):
        return ["saved block absent: " + str(cap.get("saved_block_absent"))]
    b = bytes.fromhex(sb["hex"])
    bad = []
    names = ["d%d" % i for i in range(8)] + ["a%d" % i for i in range(7)]
    for i, n in enumerate(names):
        got = int.from_bytes(b[0x18 + 4 * i: 0x1C + 4 * i], "big")
        if got != num(regs.get(n)):
            bad.append("%s saved %s, register %s" % (n, h(got, 8), regs.get(n)))
    ef = cap.get("exception_frame") or {}
    sp = int.from_bytes(b[0x54:0x58], "big")
    if ef.get("pre_exception_ssp") and sp != num(ef["pre_exception_ssp"]):
        bad.append("saved SP %s, pre-exception SSP %s" % (h(sp, 8), ef["pre_exception_ssp"]))
    fn = int.from_bytes(b[0:2], "big")
    if cap.get("fault") and fn != cap["fault"]["number"]:
        bad.append("fault word %d, fault number %d" % (fn, cap["fault"]["number"]))
    return bad


def sr_text(sr: int | None) -> str:
    if sr is None:
        return "--"
    f = "".join(c if sr & (1 << b) else "-" for c, b in (("X", 4), ("N", 3), ("Z", 2), ("V", 1), ("C", 0)))
    return "%s %s int%d %s" % (h(sr, 4), "supervisor" if sr & 0x2000 else "user", (sr >> 8) & 7, f) + \
        (" TRACE" if sr & 0x8000 else "")


def disasm_around(cap: dict, pc: int, before: int = 24, count: int = 14):
    """instructions around `pc` from the captured code bytes. The decode must be SYNCED to pc: the earliest start
    in [pc-before, pc] whose decode lands exactly on pc is used. Returns (insns, start) or (None, why)."""
    from cps2 import dasm
    code = CodeBytes(cap)
    lo = pc
    while code.get(lo - 2, 2) is not None and pc - lo < before:
        lo -= 2
    hi = pc
    while code.get(hi, 2) is not None and hi - pc < 64:
        hi += 2
    if hi == pc:
        return None, "no captured code bytes at %s" % h(pc)
    for start in range(lo, pc + 1, 2):
        insns = dasm.disassemble_bytes(code.get(start, hi - start), start)
        if any(i.addr == pc for i in insns):
            k = next(n for n, i in enumerate(insns) if i.addr == pc)
            return insns[:k + count], start
    return None, "no decode from %s..%s lands on %s" % (h(lo), h(pc), h(pc))

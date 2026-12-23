"""Disassemble the decrypted CPS2 image and verify claimed struct offsets
against it.

SFA3 has no Ghidra project and almost no published reverse engineering, so
every annotation this repo admits for it has to be checked against the
actual instruction stream -- not just against an outside author's comments.
This module wraps `m68k-linux-gnu-objdump` over the cached image file (see
cps2.image) and turns its output into small, queryable Insn records, then
provides a single formal admission test: `verify_offsets`.

    m68k-linux-gnu-objdump -D -b binary -m m68k:68000 -EB \\
        --start-address=0x2E37C --stop-address=0x2E3A0 program-code.bin

objdump prints displacements and immediates in DECIMAL:
`%a1@(605)` means offset 0x25D, not 0x605. Every value this module extracts
is converted to an int and compared as an int; hex only appears in text
this module emits for humans (evidence_insn strings, the --report doc).
"""
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

from cps2 import image as cps2_image
from cps2.gamepack import GamePack

_OBJDUMP = "m68k-linux-gnu-objdump"

# "   2e37c:\t326e 0038      \tmoveaw %fp@(56),%a1"
_LINE_RE = re.compile(r'^\s*([0-9a-fA-F]+):\t([0-9a-fA-F ]*)\t?(.*)$')
# %fp@(56), %a1@(605), %a3@(0,%d0:w) -- the leading integer right after "@("
_DISP_RE = re.compile(r'@\(\s*(-?\d+)')
# #516, #-256 -- NOT the ":4" scale-factor suffix on indexed operands, which
# has no "#".
_IMM_RE = re.compile(r'#(-?\d+)\b')

# Worst case for an m68k opcode + extension words under this ISA subset.
_MAX_INSN_BYTES = 12


class DisassemblerNotFound(FileNotFoundError):
    """m68k-linux-gnu-objdump is not on PATH."""


@dataclass
class Insn:
    addr: int
    raw_bytes: str
    mnemonic: str
    operands: str
    displacements: list[int] = field(default_factory=list)


@dataclass
class VerdictRecord:
    addr: int
    expected: list[int]
    found: dict            # expected value -> Insn where it was first seen
    missing: list[int]
    verdict: str


def _objdump_exe() -> str:
    exe = shutil.which(_OBJDUMP)
    if exe:
        return exe
    raise DisassemblerNotFound(
        f"{_OBJDUMP} not found on PATH. Install binutils-m68k-linux-gnu "
        "(or equivalent) -- there is no substitute for real disassembly here."
    )


def _image_path(pack: GamePack, view: str) -> Path:
    """Ensure the cached image exists and return the file objdump should read."""
    cps2_image.load(pack, view)                     # builds + populates cache (validates view)
    code_path, data_path = cps2_image.paths(pack)
    return code_path if cps2_image.normalize_view(view) == "opcode" else data_path


def _parse_line(line: str) -> tuple[int, str, str, str] | None:
    m = _LINE_RE.match(line)
    if not m:
        return None
    addr_hex, raw_bytes, rest = m.groups()
    raw_bytes = raw_bytes.strip()
    rest = rest.strip()
    if not raw_bytes or not rest:
        # objdump printed a bytes-only fragment (an undecodable tail word,
        # e.g. run into a stop-address mid-instruction) -- not a real insn.
        return None
    parts = rest.split(None, 1)
    mnemonic = parts[0]
    operands = parts[1] if len(parts) > 1 else ""
    return int(addr_hex, 16), raw_bytes, mnemonic, operands


def _extract_displacements(operands: str) -> list[int]:
    values: list[int] = []
    for m in _DISP_RE.finditer(operands):
        values.append(int(m.group(1)))
    for m in _IMM_RE.finditer(operands):
        values.append(int(m.group(1)))
    return values


def disassemble(pack: GamePack, addr: int, count: int = 24, *, view: str) -> list[Insn]:
    """Disassemble up to `count` instructions starting at `addr`.

    `view` follows cps2.image's rule: it is REQUIRED and keyword-only at
    every call site, never defaulted. Below the encryption bound the code
    and data views are different bytes and neither errors on the wrong
    pick -- a default here would silently reintroduce that bug.
    """
    path = _image_path(pack, view)
    size = path.stat().st_size
    if not (0 <= addr < size):
        raise ValueError(f"addr {addr:#x} is outside the image (0..{size:#x})")
    stop = min(addr + count * _MAX_INSN_BYTES, size)
    proc = subprocess.run(
        [
            _objdump_exe(), "-D", "-b", "binary", "-m", "m68k:68000", "-EB",
            f"--start-address={hex(addr)}", f"--stop-address={hex(stop)}",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    insns: list[Insn] = []
    for line in proc.stdout.splitlines():
        parsed = _parse_line(line)
        if parsed is None:
            continue
        a, raw_bytes, mnemonic, operands = parsed
        if a < addr:
            continue
        insns.append(Insn(
            addr=a, raw_bytes=raw_bytes, mnemonic=mnemonic, operands=operands,
            displacements=_extract_displacements(operands),
        ))
        if len(insns) >= count:
            break
    return insns


def iter_disassembly(pack: GamePack, start: int = 0, stop: int | None = None, *, view: str):
    """Disassemble an arbitrary range in ONE objdump pass and yield Insn.

    disassemble() is for a single small window (what verify_offsets needs);
    this is for tools that must search the whole image for where a claimed
    constant actually lives -- one objdump invocation over the full 4MB
    image takes about two seconds, so this is the efficient path for that,
    not a loop of disassemble() calls.

    `view` is REQUIRED and keyword-only, same as disassemble() -- see its
    docstring.
    """
    path = _image_path(pack, view)
    size = path.stat().st_size
    stop = size if stop is None else min(stop, size)
    proc = subprocess.run(
        [
            _objdump_exe(), "-D", "-b", "binary", "-m", "m68k:68000", "-EB",
            f"--start-address={hex(start)}", f"--stop-address={hex(stop)}",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    for line in proc.stdout.splitlines():
        parsed = _parse_line(line)
        if parsed is None:
            continue
        a, raw_bytes, mnemonic, operands = parsed
        if a < start:
            continue
        yield Insn(addr=a, raw_bytes=raw_bytes, mnemonic=mnemonic, operands=operands,
                   displacements=_extract_displacements(operands))


def disassemble_bytes(raw: bytes, base: int, count: int | None = None) -> list[Insn]:
    """Disassemble BYTES THE CALLER ALREADY HOLDS, as if they sat at `base`.

    For bytes that are not a game pack's image -- a crash capture's code window, read live from the emulator's
    fetch view (tools/crash_report.py). There is no `view` argument because there is no image to pick a view of:
    the caller's bytes ARE one view, and whoever read them must record which (a capture says `code`, as fetched).
    A trailing fragment objdump cannot decode is dropped, not padded.
    """
    import os
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(raw)
        path = f.name
    try:
        proc = subprocess.run(
            [_objdump_exe(), "-D", "-b", "binary", "-m", "m68k:68000", "-EB", f"--adjust-vma={hex(base)}", path],
            capture_output=True, text=True, check=True)
    finally:
        os.unlink(path)
    insns: list[Insn] = []
    end = base + len(raw)
    for line in proc.stdout.splitlines():
        parsed = _parse_line(line)
        if parsed is None:
            continue
        a, raw_bytes, mnemonic, operands = parsed
        if a < base or a + len(raw_bytes.replace(" ", "")) // 2 > end:
            continue
        insns.append(Insn(addr=a, raw_bytes=raw_bytes, mnemonic=mnemonic, operands=operands,
                          displacements=_extract_displacements(operands)))
        if count is not None and len(insns) >= count:
            break
    return insns


def verify_offsets(
    pack: GamePack, addr: int, expected: list[int], count: int = 8, *, view: str,
) -> VerdictRecord:
    """Disassemble `count` instructions at `addr` and check that every value
    in `expected` shows up as a displacement or immediate somewhere in them.

    `view` is REQUIRED and keyword-only, same as disassemble() -- see its
    docstring.

    Verdict is a CONJUNCTION over `expected`, not a per-value score -- one
    genuinely present offset proves little on its own (+0x38 and +0xA0 are
    ubiquitous engine idioms in this ROM), so admission requires the whole
    claimed set to show up together, in the same instruction window, as a
    unit:

        CONFIRMED   -- every expected value found
        PARTIAL     -- at least half, but not all
        UNCONFIRMED -- fewer than half (including the trivial "none")
    """
    expected_unique = list(dict.fromkeys(expected))   # de-dupe, keep order
    insns = disassemble(pack, addr, count=count, view=view)
    found: dict[int, Insn] = {}
    wanted = set(expected_unique)
    for insn in insns:
        for value in insn.displacements:
            if value in wanted and value not in found:
                found[value] = insn
    missing = [v for v in expected_unique if v not in found]
    total = len(expected_unique)
    n = len(found)
    if total == 0:
        verdict = "UNCONFIRMED"
    elif n == total:
        verdict = "CONFIRMED"
    elif n * 2 >= total:
        verdict = "PARTIAL"
    else:
        verdict = "UNCONFIRMED"
    return VerdictRecord(addr=addr, expected=expected_unique, found=found,
                          missing=missing, verdict=verdict)


# ---------------------------------------------------------------------------
# Region-aware listing: code AND data in one pass, with symbol substitution.
#
# objdump has no notion of a code/data boundary INSIDE a range: an inline jump
# table, a string, or any embedded data is decoded as garbage opcodes. A real
# disassembler must be told where the data is. `disassemble_region` takes a set
# of data spans (which the caller drives from its own annotation DB) and emits
# those ranges as DATA -- .short/.byte or via a caller-supplied decoder -- while
# disassembling everything else as instructions, with a symbol table substituted
# into operands. The contract that makes it trustworthy: concatenating `.raw`
# over every yielded Line reproduces image.read(pack, lo, hi, view) byte-exact.
# ---------------------------------------------------------------------------

_SYM_TOKEN = re.compile(r"0x([0-9a-fA-F]+)")

# A data-span decoder: (raw_bytes, base_addr, symbols) -> list of text lines.
Decoder = Callable[[bytes, int, Optional[dict]], list]


@dataclass
class Line:
    """One rendered listing line and the exact ROM bytes it accounts for.

    Label lines carry raw=b"" (they name an address, they do not consume bytes),
    so summing `raw` over all lines is the region's bytes and nothing else."""
    addr: int
    raw: bytes
    text: str
    kind: str            # "insn" | "data" | "label"


def substitute_symbols(operands: str, symbols: Optional[dict]) -> str:
    """Replace any `0x...` operand token that is a known symbol with its name.

    Catches branch/jsr targets and absolute references alike (objdump prints
    both as `0x...` in the operand text). Displacements/immediates are printed
    in decimal by objdump and are deliberately left untouched -- an offset like
    `%fp@(56)` is not an address and must not be symbolised."""
    if not symbols:
        return operands

    def repl(m):
        return symbols.get(int(m.group(1), 16), m.group(0))

    return _SYM_TOKEN.sub(repl, operands)


_DISP_TOKEN = re.compile(r"(%fp|%a[0-7])@\((-?\d+)\)")


def substitute_displacements(operands: str, fields: Optional[dict],
                             regs: tuple = ("%fp",)) -> str:
    """Name the `d16(An)` displacements of a structure the caller knows.

    objdump prints `d16(a6)` as `%fp@(265)`, decimal. With
    fields = {0x109: "PLAYER.METER_STOCKS"} that becomes
    `%fp@(PLAYER.METER_STOCKS)`. Only the plain `%reg@(N)` form is touched
    (not indexed `%fp@(N,%d0:w)`), only for a base register in `regs`, and an
    N the table does not hold is left as printed. Game-agnostic: the table
    is the caller's. A display helper -- never feed its output back to a
    parser that expects numbers."""
    if not fields:
        return operands

    def repl(m):
        if m.group(1) not in regs:
            return m.group(0)
        name = fields.get(int(m.group(2)))
        return f"{m.group(1)}@({name})" if name else m.group(0)

    return _DISP_TOKEN.sub(repl, operands)


def word_jump_table(base: int, *, relative: bool = True) -> Decoder:
    """Decoder for a table of 16-bit entries used as a jump table.

    relative=True (the common m68k `move.w pc@(tab,dN.w); jmp pc@(tab,dN.w)`
    idiom): each entry is a signed/unsigned word OFFSET from `base`; the target
    is base+entry. relative=False: the entry is the absolute address itself.
    Targets are symbolised through the supplied symbol table."""
    def dec(raw: bytes, addr: int, symbols: Optional[dict]) -> list:
        out = []
        for i in range(0, len(raw) - 1, 2):
            w = int.from_bytes(raw[i:i + 2], "big")
            tgt = (base + w) if relative else w
            name = (symbols or {}).get(tgt, f"0x{tgt:06X}")
            out.append(f"    0x{addr + i:06X}:  .short 0x{w:04X}    ; -> {name}")
        return out
    return dec


def _default_data_lines(raw: bytes, addr: int, symbols: Optional[dict]) -> list:
    """Emit .short for word-aligned data (annotating any word that is itself a
    known symbol address), and a trailing .byte for an odd leftover byte."""
    out = []
    i = 0
    while i + 2 <= len(raw):
        w = int.from_bytes(raw[i:i + 2], "big")
        note = ""
        if symbols and w in symbols:
            note = f"    ; {symbols[w]}"
        out.append(f"    0x{addr + i:06X}:  .short 0x{w:04X}{note}")
        i += 2
    if i < len(raw):
        out.append(f"    0x{addr + i:06X}:  .byte 0x{raw[i]:02X}")
    return out


def _normalise_spans(spans, lo, hi):
    """Clip spans to [lo,hi), drop empties, sort, and reject overlaps."""
    clean = []
    for s in spans or []:
        dlo, dhi = s[0], s[1]
        dlo, dhi = max(dlo, lo), min(dhi, hi)
        if dhi > dlo:
            clean.append((dlo, dhi))
    clean.sort()
    for (a0, a1), (b0, _b1) in zip(clean, clean[1:]):
        if b0 < a1:
            raise ValueError(f"overlapping data spans: {a0:#x}..{a1:#x} and {b0:#x}..")
    return clean


def disassemble_region(
    pack: GamePack,
    lo: int,
    hi: int,
    *,
    view: str,
    symbols: Optional[dict] = None,
    data_spans: Optional[Iterable] = None,
    decoders: Optional[dict] = None,
    labels: Optional[dict] = None,
) -> Iterator[Line]:
    """Yield a code+data listing for [lo, hi).

    `view` is REQUIRED and keyword-only (same rule as everywhere in this module).

    data_spans : iterable of (dlo, dhi) ranges to emit as DATA rather than
                 instructions -- this is what stops embedded data (a jump table,
                 a string, a pointer array) from being mis-decoded as opcodes.
    decoders   : optional {dlo: Decoder} keyed by a data span's start address, to
                 render that span structurally; the default is .short/.byte.
    symbols    : {addr: name} for THIS view -- substituted into operands and,
                 unless `labels` is given, used to emit `name:` label lines.
    labels     : {addr: name} emitted as standalone label lines when reached.

    Byte-exact contract: b"".join(l.raw for l in result) == image.read(lo,hi,view).
    """
    if hi <= lo:
        return
    spans = _normalise_spans(data_spans, lo, hi)
    decoders = decoders or {}
    labels = symbols if labels is None else labels
    region = cps2_image.read(pack, lo, hi, view=view)

    def label_at(a):
        if labels and a in labels:
            return Line(addr=a, raw=b"", text=f"{labels[a]}:", kind="label")
        return None

    cur = lo
    span_i = 0
    while cur < hi:
        next_data = spans[span_i][0] if span_i < len(spans) else hi
        # --- code interval [cur, next_data) ---
        if cur < next_data:
            c_hi = next_data
            expected = cur
            for insn in iter_disassembly(pack, cur, c_hi, view=view):
                if insn.addr < expected:
                    continue
                b = bytes.fromhex(insn.raw_bytes.replace(" ", ""))
                if insn.addr != expected or expected + len(b) > c_hi:
                    break                      # gap or overrun -> stop, emit tail below
                lab = label_at(expected)
                if lab:
                    yield lab
                text = (f"    0x{insn.addr:06X}:  {insn.raw_bytes:<20s}  "
                        f"{insn.mnemonic} {substitute_symbols(insn.operands, symbols)}").rstrip()
                yield Line(addr=insn.addr, raw=b, text=text, kind="insn")
                expected += len(b)
            if expected < c_hi:               # bytes objdump could not decode -> keep them
                tail = region[expected - lo:c_hi - lo]
                lab = label_at(expected)
                if lab:
                    yield lab
                for dl in _default_data_lines(tail, expected, symbols):
                    yield Line(addr=expected, raw=b"", text=dl, kind="data")
                yield Line(addr=expected, raw=bytes(tail), text="", kind="data")
            cur = c_hi
        # --- data span ---
        if span_i < len(spans) and cur == spans[span_i][0]:
            dlo, dhi = spans[span_i]
            raw = region[dlo - lo:dhi - lo]
            lab = label_at(dlo)
            if lab:
                yield lab
            dec = decoders.get(dlo, _default_data_lines)
            for dl in dec(raw, dlo, symbols):
                yield Line(addr=dlo, raw=b"", text=dl, kind="data")
            # one zero-text carrier Line holds the span's bytes for the round-trip
            yield Line(addr=dlo, raw=bytes(raw), text="", kind="data")
            cur = dhi
            span_i += 1


def region_text(lines: Iterable[Line]) -> str:
    """Join the non-empty text of a Line stream into a listing string."""
    return "\n".join(l.text for l in lines if l.text)

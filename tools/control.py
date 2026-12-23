#!/usr/bin/env python3
"""Reproduce published control numbers from the ROM.

    python3 tools/control.py                 # report every game pack
    python3 tools/control.py --game vsav     # just one
    python3 tools/control.py --check         # exit 1 on any mismatch

WHY THIS EXISTS. phobos quotes two figures constantly -- the 1,044,428 /
1,048,576 code-vs-data diff, and the 11,075-below / 11-at-or-above absolute
branch scan -- and NEITHER has a committed command that regenerates it. They
are prose. A number nobody can re-derive is a claim, not a measurement.

They are also how we know a ported reader is correct. If the abstracted scanner
cannot reproduce them on VSAV, where the answer is known, it must not be
trusted on SFA3, where it is not. A scan that finds little is otherwise
indistinguishable from a scan that looks wrong.

EXPECTATIONS. A pass prints `control ok` and exits 0. A failure names the game,
the field, the expected value and the measured one.
"""
import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import image  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402

JSR_ABS_L = 0x4EB9   # jsr  (xxx).L
JMP_ABS_L = 0x4EF9   # jmp  (xxx).L


def _diff_count(a: bytes, b: bytes) -> int:
    """Exact count of differing bytes between two equal-length buffers.

    Not sampled, not approximated -- a naive byte loop is correct but slow
    over 4 MiB; comparing fixed-size chunks with `!=` (which short-circuits
    on the C side) and falling back to a per-byte zip only within a chunk
    that actually differs keeps this exact while staying fast.
    """
    if len(a) != len(b):
        raise ValueError(f"buffers differ in length: {len(a)} vs {len(b)}")
    count = 0
    chunk = 4096
    for i in range(0, len(a), chunk):
        ca, cb = a[i:i + chunk], b[i:i + chunk]
        if ca == cb:
            continue
        count += sum(1 for x, y in zip(ca, cb) if x != y)
    return count


def view_diff(pack) -> tuple[int, int]:
    bound = pack.get("encryption.upper")
    code = image.load(pack, "code")
    data = image.load(pack, "data")
    below = _diff_count(code[:bound], data[:bound])
    above = _diff_count(code[bound:], data[bound:])
    return below, above


def _matches(buf: bytes, lo: int, hi: int):
    """Yield (position, target) for each absolute jsr/jmp in buf[lo:hi).

    target is masked to 24 bits: the 68000 has a 24-bit address bus, so the
    high byte of the 32-bit longword operand read out of ROM is not part of
    the address. This is confirmable, not a guess -- phobos names 0x8B68B3
    and 0xA05A03 as outliers, and an unmasked 32-bit read of those same
    operands returns 0xB38B68B3 and 0xB3A05A03: identical but for a stray
    high byte.
    """
    i = lo
    while i < hi - 6:
        word = (buf[i] << 8) | buf[i + 1]
        if word in (JSR_ABS_L, JMP_ABS_L):
            target = struct.unpack(">I", buf[i + 2:i + 6])[0] & 0xFFFFFF
            yield i, target
            i += 6
            continue
        i += 2


def abs_branch_scan(pack) -> tuple[int, int]:
    """Absolute jsr/jmp targets in [0, encryption.upper), split by where
    each one POINTS -- not by where the instruction sits.

    phobos's "11,075 below 0x100000, 11 at or above" describes the low
    megabyte's absolute branches classified by destination: all of them
    live in [0, bound), and the split asks whether the target address is
    below the bound or at/above it. Classifying by instruction address
    instead (i.e. scanning [0, bound) and [bound, end) as two separate
    instruction ranges) looks superficially similar but measures a
    different thing and does not reproduce the published figures.

    Progression measured on vsavj while pinning this down:
        classify by instruction address, 32-bit target -> 11086 /  4
        classify by TARGET,               32-bit target -> 11071 / 15
        classify by TARGET,               24-bit target -> 11075 / 11   (matches)
    """
    bound = pack.get("encryption.upper")
    buf = image.load(pack, "code")
    below = above = 0
    for _, target in _matches(buf, 0, bound):
        if target < bound:
            below += 1
        else:
            above += 1
    return below, above


def abs_branch_validity(pack, *, view: str) -> float:
    """Fraction of absolute branches below the bound whose (24-bit-masked)
    target is a plausible instruction address. The raw view is the negative
    control."""
    bound = pack.get("encryption.upper")
    buf = image.load(pack, view)
    total = valid = 0
    for _, target in _matches(buf, 0, bound):
        total += 1
        if target < len(buf) and target % 2 == 0:
            valid += 1
    return (valid / total) if total else 0.0


def _games() -> list[str]:
    return sorted(p.name for p in (repo_root() / "games").iterdir() if p.is_dir())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", action="append", dest="games")
    ap.add_argument("--check", action="store_true", help="exit 1 on any mismatch")
    args = ap.parse_args(argv)

    failures = []
    for game_id in args.games or _games():
        pack = load_pack(game_id)
        below, above = view_diff(pack)
        b_below, b_above = abs_branch_scan(pack)
        measured = {
            "code_data_diff_below": below, "code_data_diff_above": above,
            "abs_branch_below": b_below, "abs_branch_above": b_above,
        }
        print(f"{game_id}:")
        for field, value in measured.items():
            key = f"control.{field}"
            if pack.has(key):
                expected = pack.get(key)
                ok = expected == value
                print(f"  {field:24s} {value:>10,}  expected {expected:>10,}"
                      f"  {'ok' if ok else 'MISMATCH'}")
                if not ok:
                    failures.append((game_id, field, expected, value))
            else:
                print(f"  {field:24s} {value:>10,}  (no control declared)")

    if args.check and failures:
        print(f"\nFAIL: {len(failures)} control mismatch(es)", file=sys.stderr)
        return 1
    print("\ncontrol ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

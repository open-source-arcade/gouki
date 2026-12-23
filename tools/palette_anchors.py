#!/usr/bin/env python3
"""Palette-anchored structure discovery.

    python3 tools/palette_anchors.py --game vsav      # THE CONTROL -- run first
    python3 tools/palette_anchors.py --game sfa3

HYPOTHESIS, NOT A FINDING. CPS2 sprites do not reference palettes by ROM
address -- palette data is DMA'd to palette RAM and object records carry a
palette INDEX. So:

  1. PalMod offset -> index = (offset - CPS2_PHASE) / CPS2_STRIDE
  2. PalMod names give each character an index RANGE
  3. Scan the upper ROM region for tables whose values fall inside one
     character's range
  4. Those are candidate sprite/object records for that character

⚠️ PLAN CORRECTION 2026-08-06. An earlier draft hardcoded
`palette_index = (offset - 0x12) // 0x20`, generalised from SFA3 alone.
[MEASURED]: SFA3's 2896 offsets sit on exactly one residue mod 0x20 (0x12),
but VSAV's 4194 offsets sit on FOUR (0x02, 0x0A, 0x12, 0x1A) -- the SFA3
formula raises for 3929 of them. The invariant that holds across BOTH games,
zero exceptions, over all 7090 entries, is `offset === 2 (mod 8)`
(CPS2_PHASE=2, CPS2_STRIDE=8). That is used as the default here. SFA3's
tighter `0x12 mod 0x20` lattice is a game-specific property (see
tests/test_palette_anchors.py::test_sfa3_also_satisfies_its_tighter_lattice)
and must not be re-derived as a platform rule.

[OPEN] The absolute table base is unknown, so the index computed here is
correct only up to an unknown additive constant. A constant shifts every
character's range wholesale and so does not disturb step 3's GROUPING --
which is why step 3 (scanning for separated ranges) is worth running now,
before that constant is known.

EXPECTATIONS. VSAV first: a reference project (phobos) has already decoded
its sprite/animation structures, so a null result there means the mechanism
is wrong, not that VSAV is featureless -- STOP and record the negative result
rather than tuning MIN_RUN or widening ranges until something appears. On
SFA3 the pass condition is SEPARATION -- Ryu's and Sagat's candidates must
not coincide. Zero hits passes every downstream check by saying nothing;
that is what the separation requirement exists to expose.
"""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import image, palmod                       # noqa: E402
from cps2.gamepack import load_pack                  # noqa: E402

# The CPS2-general lattice. [MEASURED] 2026-08-06: offset === 2 (mod 8) holds
# for all 7090 PalMod palette-entry offsets across SFA3 and VSAV, zero
# exceptions. See the module docstring's PLAN CORRECTION for the SFA3-only
# formula this replaces.
CPS2_PHASE = 2
CPS2_STRIDE = 8

MIN_RUN = 4          # a "table" is at least this many consecutive in-range words


def palette_index(file_offset: int, phase: int = CPS2_PHASE, stride: int = CPS2_STRIDE) -> int:
    """PalMod byte offset -> palette-table index, up to an unknown additive
    constant ([OPEN], see module docstring).

    An offset that does not divide is a measurement error, never a row to
    skip silently -- this raises rather than returning a best guess.
    """
    if (file_offset - phase) % stride != 0:
        raise ValueError(
            f"0x{file_offset:x} is not on the measured alignment phase "
            f"(expected == 0x{phase:x} mod 0x{stride:x})"
        )
    return (file_offset - phase) // stride


def character_ranges(entries, phase: int = CPS2_PHASE, stride: int = CPS2_STRIDE) -> dict[str, tuple[int, int]]:
    """character -> (lowest index, highest index + 1)."""
    out: dict[str, tuple[int, int]] = {}
    for entry in entries:
        if not entry.character:
            continue
        idx = palette_index(entry.file_offset, phase, stride)
        lo, hi = out.get(entry.character, (idx, idx + 1))
        out[entry.character] = (min(lo, idx), max(hi, idx + 1))
    return out


@dataclass
class Candidate:
    addr: int
    length: int
    values: list[int]


def scan_for_index_tables(pack, lo: int, hi: int, ranges) -> dict[str, list[Candidate]]:
    """Runs of >= MIN_RUN consecutive 16-bit words inside one character's range.

    The upper region is unencrypted, so the code and data views are identical
    there; "data" is the honest label for what these bytes are.

    Every character in `ranges` gets a key in the returned dict, even when it
    produced zero candidates -- an empty list IS the result for that
    character, not an omission. A caller that wants "did anything scan
    positive at all" must check `any(hits.values())`, not `hits` itself
    (which is non-empty as long as `ranges` is non-empty).
    """
    buf = image.load(pack, "data")
    hits: dict[str, list[Candidate]] = {}
    for name, (rlo, rhi) in ranges.items():
        found, addr = [], lo
        while addr < hi - 2:
            run = 0
            while addr + run * 2 < hi - 2:
                word = int.from_bytes(buf[addr + run * 2:addr + run * 2 + 2], "big")
                if not (rlo <= word < rhi):
                    break
                run += 1
            if run >= MIN_RUN:
                found.append(Candidate(
                    addr, run,
                    [int.from_bytes(buf[addr + i * 2:addr + i * 2 + 2], "big")
                     for i in range(run)],
                ))
                addr += run * 2
            else:
                addr += 2
        hits[name] = found
    return hits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", required=True)
    ap.add_argument("--def-header", help="override the PalMod DEF header name")
    args = ap.parse_args(argv)

    pack = load_pack(args.game)
    header = args.def_header or f"{args.game.upper()}_A_DEF.h"
    entries = palmod.parse_def(palmod.find_palmod() / "palmod" / "Game" / header)
    ranges = character_ranges(entries)
    print(f"{args.game}: {len(entries)} palettes, {len(ranges)} characters")

    hits = scan_for_index_tables(pack, 0x100000, 0x400000, ranges)
    zero_candidate = sorted(name for name, candidates in hits.items() if not candidates)
    if not any(hits.values()):
        print("NO CANDIDATES for any character. On vsav this means the "
              "MECHANISM is wrong, not that the game has no structures.",
              file=sys.stderr)
        return 1
    for name, candidates in sorted(hits.items()):
        if not candidates:
            print(f"  {name:12s}     0 runs -- NO CANDIDATES")
            continue
        total = sum(c.length for c in candidates)
        print(f"  {name:12s} {len(candidates):>5} runs, {total:>6} words, "
              f"first at 0x{candidates[0].addr:06x}")
    if zero_candidate:
        print(f"ZERO CANDIDATES for {len(zero_candidate)}/{len(hits)} "
              f"character(s): {', '.join(zero_candidate)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

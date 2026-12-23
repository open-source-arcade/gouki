"""The donor-animation walk rules, shared by anim-relocs.py (which relocates every pointer the walk reaches) and
port_anim_export.py (which exports the same animations as frames and sprite lists for the fact database).

One copy of the rules, so the two cannot disagree about which records are an animation's frames. The rules
themselves (row tables, the stride rule, tagged pointers) are documented, with their measurements, in
anim-relocs.py's docstring and comments; this module only holds them.

    W = DonorAnims(image_bytes, {"main": 0x245872, ...}, fixed_rows={"main", ...})
    W.entries("main")          -> [(index, record address)] -- the row's animations, in table order
    W.detect_stride(rec, name) -> 0x08 / 0x10 / 0x18
    W.block_ok(ptr, rec)       -> is `ptr` (a record's +4) a sprite block
"""
import struct

TAGS = (0x01, 0x02)    # tagged record pointers: see anim-relocs.py, TAGGED POINTERS
BLOCK_HEADERS = (0x00, 0x02, 0x04, 0x06, 0x08, 0x0A, 0x0C)


def is_rom(p):
    return 0x100000 <= p < 0x400000


class DonorAnims:
    def __init__(self, im, rows, fixed_rows=()):
        self.im = im
        self.rows = dict(rows)                         # name -> row address (donor space)
        self.fixed = {k: 0x18 for k in fixed_rows}     # player rows: the fixed 24-byte steppers

    def u16(self, a):
        return struct.unpack_from('>H', self.im, a)[0]

    def u32(self, a):
        return struct.unpack_from('>I', self.im, a)[0]

    def block_ok(self, b, rec=None):
        if (b >> 24) in TAGS and rec is not None and not (self.im[rec + 1] & 0x3F) and self.u16(rec + 2) == 0:
            b &= 0xFFFFFF   # a TAGGED record pointer: the 68000 drives 24 address lines
        return is_rom(b) and not (b & 1) and self.u16(b) in BLOCK_HEADERS

    def detect_stride(self, rec, name=None):
        if name in self.fixed:
            return self.fixed[name]
        im, u32, block_ok = self.im, self.u32, self.block_ok
        best, best_n = 0x18, -1
        lo_row = max([v for v in self.rows.values() if v <= rec] or [0])        # the row this record belongs to ...
        hi_row = min([v for v in self.rows.values() if v > rec] or [0x400000])  # ... and where the next row begins
        for st in (0x08, 0x10, 0x18):
            n, r = 0, rec
            for _ in range(3):
                if not block_ok(u32(r + 4), r):
                    break
                n += 1
                f = im[r + 1]
                # The animation ends/loops before three records: accept -- but a LOOP only if its target (the long at
                # +stride) is a frame record of this same row. [MEASURED 2026-10-05] without that, Huitzil's fx75 entry
                # 0x2512BC (8-byte records) scored stride 0x10 (+0x10, +0x20 happen to hold valid blocks and +0x20 is
                # the looping record 0x2512DC), so its loop pointer at 0x2512E4 (0x2512C4) was never relocated: the
                # stock stepper 0x015092 then followed 0x002512C4 into vsavj's own bytes and the match crashed
                # (crash-capture seeds 11/13/14, wiki "Crash Capture -- Every Fault Written Down").
                if f & 0x80:
                    t = u32(r + st)
                    if lo_row <= t < hi_row and not (t & 1) and block_ok(u32(t + 4), t):
                        n += 3
                    break
                if f & 0x40:
                    n += 3
                    break
                r += st
            if n > best_n:
                best, best_n = st, n
        return best

    def entry_count(self, name):
        """how many word entries the row's table holds (anim-relocs.py's rule, unchanged)."""
        row, u16 = self.rows[name], self.u16
        n = u16(row) // 2                       # the first entry's record starts right after the table...
        nxt = [r for r in self.rows.values() if r > row]
        if nxt:
            n = min(n, (min(nxt) - row) // 2)   # ...never past the next row (throw's table ends where hurt's begins)
        i = 0
        while i < n:                             # ...and a later EVEN entry may point earlier; 0/odd = no animation
            o = u16(row + 2 * i)
            if o and not (o & 1) and 2 * (i + 1) <= o < 2 * n:
                n = o // 2
            i += 1
        return n

    def entries(self, name):
        """[(index, record address)] for every entry with an even non-zero offset (0 / odd = no animation)."""
        row = self.rows[name]
        out = []
        for i in range(self.entry_count(name)):
            o = self.u16(row + 2 * i)
            if o and not (o & 1):
                out.append((i, row + o))
        return out

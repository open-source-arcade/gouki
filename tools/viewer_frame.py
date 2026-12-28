#!/usr/bin/env python3
"""Draw the viewer's own window frame and the dithered dusk behind headings: docs/viewer/frame.png and docs/viewer/dusk.png.

    python3 tools/viewer_frame.py            # write both
    python3 tools/viewer_frame.py --check    # PASS: exit 0, the files are what this draws

Both are original: a thin amber line inside a violet one, with the corner brackets that a hitbox is drawn with here, and a 4x4 ordered dither.
viewer.css stretches frame.png as a border-image, 6 pixels a side, and repeats dusk.png along the bottom of a box.
"""
import struct
import sys
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs/viewer"
NIGHT, AMBER, BRIGHT, VIOLET, DEEP = "0a0612", "c98500", "ffd166", "7a4fd0", "3a2a5c"
FILL = "1c1250"
DUSK = (FILL, "35206f", "5a2f86", "8a4488")
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def png(rows):
    """rows of 'rrggbb' or None (clear)"""
    raw = b"".join(b"\0" + b"".join(bytes.fromhex(c + "ff") if c else bytes(4) for c in row) for row in rows)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def frame(size=14, corner=6):
    def at(x, y):
        a, b = min(x, size - 1 - x), min(y, size - 1 - y)
        ring = min(a, b)
        if a + b == 0:
            return None
        if ring in (1, 2) and max(a, b) < corner:
            return BRIGHT                                # the bracket
        return (NIGHT, AMBER, NIGHT, VIOLET, DEEP, FILL)[min(ring, 5)]
    return [[at(x, y) for x in range(size)] for y in range(size)]


def dusk(height=36):
    def at(x, y):
        v = y / (height - 1) * (len(DUSK) - 1)
        n = min(int(v), len(DUSK) - 2)
        return DUSK[n + ((v - n) * 16 > BAYER[y % 4][x] + .5)]
    return [[at(x, y) for x in range(4)] for y in range(height)]


def main():
    files = {"frame.png": png(frame()), "dusk.png": png(dusk())}
    if "--check" in sys.argv:
        bad = [n for n, b in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != b]
        print("frame and dusk: %s" % ("not what this draws: " + ", ".join(bad) if bad else "ok"))
        return bool(bad)
    for name, b in files.items():
        (OUT / name).write_bytes(b)
        print(OUT / name, len(b), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

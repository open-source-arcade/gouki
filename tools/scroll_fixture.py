#!/usr/bin/env python3
"""Pack a probes/nbneo/scroll-frame.lua capture into the compact JSON fixture tests/test_scroll.py reads.

    python3 tools/scroll_fixture.py --in frame.txt --out tests/data/vsav-scroll-frame.json

Fields (bytes are base64 of zlib): `source` (the nbneo fixture), `regs` {mask: 0x100 register bytes after the
step}, `video` (0x30000 bytes of video RAM after the step), `palette_prev` (palette RAM 0x90C000..0x90D7FF before the
step -- the picture uses it), `frames` {mask: 384 x 224 x rgb of the picture with only that layer mask on}.
"""
import argparse
import base64
import json
import zlib
from pathlib import Path

VIDEO_BYTES, PALETTE_FROM, PALETTE_BYTES, REG_BYTES = 0x30000, 0xC000, 0x1800, 0x100


def pack(b):
    return base64.b64encode(zlib.compress(bytes(b), 9)).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    regs, frames, video, pal, source = {}, {}, bytearray(VIDEO_BYTES), bytearray(PALETTE_BYTES), None
    for line in Path(a.src).read_text().splitlines():
        p = line.split()
        if len(p) < 3 or p[0] != "probe|":
            continue
        kind = p[1]
        if kind == "R":
            source = p[2]
        elif kind == "G":
            regs.setdefault(p[2], bytearray(REG_BYTES))[int(p[3], 16):int(p[3], 16) + 32] = bytes.fromhex(p[4])
        elif kind == "V":
            o = int(p[3], 16)
            video[o:o + len(p[4]) // 2] = bytes.fromhex(p[4])
        elif kind == "Q":
            o = int(p[3], 16) - PALETTE_FROM
            pal[o:o + len(p[4]) // 2] = bytes.fromhex(p[4])
        elif kind == "X":
            frames.setdefault(p[2], {})[int(p[3])] = bytes.fromhex(p[4])
    data = {"source": source, "regs": {m: pack(r) for m, r in regs.items()}, "video": pack(video),
            "palette_prev": pack(pal), "frames": {m: pack(b"".join(rows[y] for y in range(224)))
                                                  for m, rows in frames.items()}}
    Path(a.out).write_text(json.dumps(data, indent=0) + "\n")
    print("wrote %s (%d bytes)" % (a.out, Path(a.out).stat().st_size))


if __name__ == "__main__":
    main()

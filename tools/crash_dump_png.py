#!/usr/bin/env python3
"""Turn probes/nbneo/crash-dump.lua output into one PNG per captured picture.

    cd ~/dev/anita/nbneo-rr && PROBE_PATCH=1 PROBE_FAULT=illegal env -u DISPLAY SDL_VIDEODRIVER=offscreen \\
      timeout 300 ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \\
      --script ~/dev/gouki/probes/nbneo/crash-dump.lua 2>&1 | grep '^probe|' > crash.txt
    python3 tools/crash_dump_png.py --in crash.txt --out /tmp/crash --prefix illegal-patched

The probe prints `X <tag> <y> <384 x rrggbb>` for every row of every picture it
takes (fault / after / up / page / hidden / bank / back / stay / late). Each tag
becomes <out>/<prefix>-<tag>.png. A picture with a missing or short row is
REFUSED, not padded: a padded row would draw as black and read as part of the
screen.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.png import encode_png_rgb  # noqa: E402

W, H = 384, 224


def parse(lines) -> dict[str, dict[int, bytes]]:
    pics: dict[str, dict[int, bytes]] = {}
    for line in lines:
        p = line.split()
        if len(p) != 5 or p[0] != "probe|" or p[1] != "X":
            continue
        tag, y, hexrow = p[2], int(p[3]), p[4]
        row = bytes.fromhex(hexrow)
        if len(row) != 3 * W:
            raise ValueError(f"{tag} row {y}: {len(row) // 3} pixels, expected {W}")
        pics.setdefault(tag, {})[y] = row
    return pics


def to_png(rows: dict[int, bytes], tag: str) -> bytes:
    missing = [y for y in range(H) if y not in rows]
    if missing:
        raise ValueError(f"{tag}: {len(missing)} of {H} rows missing (first {missing[0]})")
    return encode_png_rgb(W, H, b"".join(rows[y] for y in range(H)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--in", dest="inp", required=True, help="probe output (the probe| lines)")
    ap.add_argument("--out", required=True, help="directory for the PNGs")
    ap.add_argument("--prefix", default="crash", help="file-name prefix")
    a = ap.parse_args(argv)
    pics = parse(Path(a.inp).read_text().splitlines())
    if not pics:
        print(f"no X lines in {a.inp}", file=sys.stderr)
        return 1
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for tag, rows in pics.items():
        path = out / f"{a.prefix}-{tag}.png"
        path.write_bytes(to_png(rows, tag))
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

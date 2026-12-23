#!/usr/bin/env python3
"""A tile sheet for every palette the census saw drawn -- moves, effects, hitsparks, stages, HUD -- so each palette can
be shown on the graphics it actually colours.

    python3 tools/vsav_palette_sheets.py --write    # games/vsav/palette-sheets.json (+ PNG previews with --png DIR)
    python3 tools/vsav_palette_sheets.py --check    # must equal a fresh generation

SOURCE [MEASURED]: games/vsav/palette-usage-measured.json -- every tile the palette census (probes/nbneo/palette-census.lua)
saw drawn with each ROM palette, and on how many frames, across the fight fixtures AND 30,000 frames of attract mode.
Per palette: up to MAX_TILES of its tiles, MOST DRAWN FIRST, laid out PER_ROW to a row, each 16x16 tile as decoded
INDEX hex digits (cps2/gfx.py tile_pixels; 0 = empty) -- the same pixel format as representative-sprites.json.
The ROM palette word a pixel is drawn in is (16 - v) % 16 (wiki "VSAV Palettes"): word 0 is the header (empty).
A SHEET IS NOT A POSE: tiles are placed in a grid, not where the game puts them (the census records which tiles a
palette is drawn on, not their arrangement). `ambiguous` palettes share their colours with others, so which of them
the game loaded is not known -- the tiles are right, the palette's identity is one of several.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, palette  # noqa: E402
from cps2 import png as png_mod  # noqa: E402

USAGE = ROOT / "games" / "vsav" / "palette-usage-measured.json"
PALETTES = ROOT / "games" / "vsav" / "palettes.json"
OUT = ROOT / "games" / "vsav" / "palette-sheets.json"
MAX_TILES, PER_ROW = 64, 8


def build():
    pal = {p["id"]: p for p in json.loads(PALETTES.read_text())["palettes"]}
    use = json.loads(USAGE.read_text())["per_palette"]
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    # COLLAPSE: palettes the census cannot tell apart (identical colours -> identical tile sets) become ONE sheet whose
    # `candidates` lists every palette it could be. DEGENERATE: a palette whose words 1..15 hold at most 2 distinct
    # colours (an all-black fade step) matches everything drawn during a fade -- flagged, never a "core" graphic.
    groups = {}
    for pid, u in use.items():
        key = tuple(sorted(u["tiles"].items()))
        groups.setdefault(key, []).append(pid)
    sheets = {}
    for key, pids in sorted(groups.items(), key=lambda kv: -use[kv[1][0]]["frames"]):
        pids = sorted(pids, key=int)
        pid, u = pids[0], use[pids[0]]
        p = pal[int(pid)]
        colours = {p["words"][i * 4 + 1:i * 4 + 4] for i in range(1, 16)}
        tiles = sorted(u["tiles"].items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_TILES]
        n = len(tiles)
        cols = min(PER_ROW, n)
        nrows = (n + PER_ROW - 1) // PER_ROW
        grid = [["0"] * (16 * cols) for _ in range(16 * nrows)]
        for k, (t, _f) in enumerate(tiles):
            px = gfx.tile_pixels(nib, int(t, 16))
            ox, oy = 16 * (k % PER_ROW), 16 * (k // PER_ROW)
            for i, v in enumerate(px):
                grid[oy + i // 16][ox + i % 16] = "%x" % v
        sheets[pid] = {"pretty": p["pretty"], "palmod_name": p["palmod_name"], "kind": p["kind"], "owner": p["owner"],
                       "cpu_address": p["cpu_address"], "ambiguous": len(pids) > 1 or u["ambiguous"],
                       "candidates": [{"id": int(q), "pretty": pal[int(q)]["pretty"]} for q in pids],
                       "degenerate": len(colours) <= 2, "frames": u["frames"],
                       "tile_count": u["tile_count"], "tiles_shown": [t for t, _ in tiles],
                       "width": 16 * cols, "height": 16 * nrows, "rows": ["".join(r) for r in grid]}
    meta = {"_generator": "tools/vsav_palette_sheets.py", "source": str(USAGE.relative_to(ROOT)),
            "pixel": "decoded INDEX hex, 0 = empty; ROM word drawn = (16 - v) % 16",
            "layout": "grid of the palette's most-drawn tiles, %d per row, at most %d -- not the game's arrangement" % (PER_ROW, MAX_TILES),
            "order": "palettes by tile-frames drawn, most first",
            "collapsed": "palettes with identical census tiles share one sheet; `candidates` lists them all",
            "degenerate": "true = at most 2 distinct colours (a fade step); it matches whatever was drawn during a fade"}
    return {"meta": meta, "sheets": sheets}


def png(path, rows, words, scale=2, bg=(40, 40, 48)):
    """a sheet (decoded-index rows) drawn in ROM palette line `words` -- cps2/palette.py's rule, cps2/png.py's writer."""
    line = palette.words(words)
    out = bytearray()
    for r in rows:
        line_px = b"".join(bytes(palette.colour_for_index(line, int(ch, 16)) or bg) * scale for ch in r)
        out += line_px * scale
    Path(path).write_bytes(png_mod.encode_png_rgb(len(rows[0]) * scale, len(rows) * scale, bytes(out)))


def html_escape(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


INDEX = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VSAV Palette Sheets</title><style>
:root{--bg:#0f0d14;--ink:#e9e4f2;--dim:#9a90ad;--line:#2d2638}
@media (prefers-color-scheme: light){:root{--bg:#f6f3f8;--ink:#1d1726;--dim:#6b6178;--line:#ddd5e6}}
body{margin:0;padding:16px;background:var(--bg);color:var(--ink);font:13px/1.4 system-ui,sans-serif}
h1{font-size:18px}p{color:var(--dim);max-width:70ch}main{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}
figure{margin:0;border:1px solid var(--line);border-radius:8px;padding:8px}img{max-width:100%;image-rendering:pixelated;display:block}
figcaption{margin-top:6px;overflow-wrap:anywhere}
</style></head><body><h1>VSAV palette sheets</h1>
<p>Each sheet: the tiles the palette census saw drawn with that palette, most-drawn first, 8 per row -- a grid, not the
game's arrangement. Generated by tools/vsav_palette_sheets.py from games/vsav/palette-usage-measured.json (fight fixtures +
30,000 attract-mode frames). Colours: ROM word (16 - index). Ambiguous = identical colours in several palettes.</p>
<main>
__CARDS__
</main></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--png", metavar="DIR", help="also write a PNG preview per sheet (not committed)")
    ap.add_argument("--top", type=int, default=40, help="with --png: how many sheets")
    a = ap.parse_args()
    data = build()
    text = json.dumps(data, separators=(",", ":")) + "\n"
    if a.write:
        OUT.write_text(text)
        print("wrote %s: %d sheets" % (OUT.relative_to(ROOT), len(data["sheets"])))
        if a.png:
            pal = {str(p["id"]): p for p in json.loads(PALETTES.read_text())["palettes"]}
            d = Path(a.png)
            d.mkdir(parents=True, exist_ok=True)
            items = [(pid, s) for pid, s in data["sheets"].items() if not s["degenerate"]][:a.top]
            cards = []
            for k, (pid, s) in enumerate(items):
                fn = "%03d-%s.png" % (k, pid)
                png(d / fn, s["rows"], pal[pid]["words"])
                names = "<br>".join(html_escape(c["pretty"]) for c in s["candidates"][:4]) + (
                    "<br>… %d more identical" % (len(s["candidates"]) - 4) if len(s["candidates"]) > 4 else "")
                cards.append('<figure><img src="%s" alt=""><figcaption><b>%s</b> · %s tiles drawn, %s shown%s<br>%s</figcaption></figure>'
                             % (fn, html_escape(s["kind"]), s["tile_count"], len(s["tiles_shown"]),
                                " · <i>ambiguous</i>" if s["ambiguous"] else "", names))
            (d / "index.html").write_text(INDEX.replace("__CARDS__", "\n".join(cards)))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_palette_sheets %s" % ("ok" if ok else "FAIL -- differs from a fresh generation"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

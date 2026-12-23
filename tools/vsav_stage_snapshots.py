#!/usr/bin/env python3
"""On-screen stage (scroll-layer) palette snapshots: for each background palette line in use, the pixels it colours
on one captured frame, as on screen -- the scroll-layer counterpart of tools/vsav_palette_snapshots.py.

    python3 tools/vsav_stage_snapshots.py --in scenes.txt --write   # pack the capture, then build
    python3 tools/vsav_stage_snapshots.py --write                   # rebuild from the committed capture
    python3 tools/vsav_stage_snapshots.py --check [--sabotage]      # the JSON must equal a fresh build (check_all)
    python3 tools/vsav_stage_snapshots.py --png DIR [--only ID,...] [--scale N]

INPUT: probes/nbneo/scroll-scenes.lua -- one capture per scene (stage id, CPS-B layer control) of attract mode:
registers, the three tile maps, the row-scroll table, and the palette RAM of the frame before. Packed into
games/vsav/sources/scroll-scenes.json (`--in`) so the build needs no emulator.

PER CAPTURE: cps2/scroll.py decodes every layer the frame enables (pixel-exact against the emulator --
tests/test_scroll.py). Each (layer, palette line) used is one candidate: the screen pixels of that layer drawn with
that line, cropped -- only that layer and line, nothing over or under it. The line's colours are palette page
1 / 2 / 3 (scroll1 / 2 / 3) of the previous frame's RAM, keyed by its 16 words; a content seen in several captures
keeps the one covering most pixels. Matched to ROM palettes exactly as the sprite census matches (cps2/palette.py
ram_key: RAM entries 0..14 = ROM words 1..15, 12 bits).
ALSO: which ROM palettes the sprite census saw (games/vsav/palette-usage-measured.json) -- a palette drawn here and
never there is `scroll_only`. Absent = not seen in what was played, never "unused".
"""
import argparse
import base64
import json
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, palette, scroll, sprites  # noqa: E402
from cps2 import png as png_mod  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

SOURCE = ROOT / "games" / "vsav" / "sources" / "scroll-scenes.json"
PALETTES = ROOT / "games" / "vsav" / "palettes.json"
SPRITE_USAGE = ROOT / "games" / "vsav" / "palette-usage-measured.json"
OUT = ROOT / "games" / "vsav" / "stage-snapshots.json"
PALETTE_FROM, PALETTE_BYTES, REG_BYTES, VIDEO_BYTES = 0xC000, 0x1800, 0x100, 0x30000


def z(b):
    return base64.b64encode(zlib.compress(bytes(b), 9)).decode()


def unz(s):
    return zlib.decompress(base64.b64decode(s))


def pack_capture(path):
    """probe text -> {"captures": [{frame, stage, layer_control, regs, palette_prev, video: [[offset, bytes]]}]}"""
    caps, cur = [], None
    for line in Path(path).read_text().splitlines():
        p = line.split()
        if len(p) < 3 or p[0] != "probe|":
            continue
        if p[1] == "C":
            cur = {"tag": p[2], "frame": int(p[3]), "stage": int(p[4], 16), "layer_control": int(p[5], 16),
                   "regs": bytearray(REG_BYTES), "pal": bytearray(PALETTE_BYTES), "video": {}}
            caps.append(cur)
        elif p[1] in ("G", "Q", "V") and cur and p[2] == cur["tag"]:
            o, b = int(p[3], 16), bytes.fromhex(p[4])
            if p[1] == "G":
                cur["regs"][o:o + len(b)] = b
            elif p[1] == "Q":
                cur["pal"][o - PALETTE_FROM:o - PALETTE_FROM + len(b)] = b
            else:
                cur["video"][o] = b
    out = []
    for c in caps:
        runs, start, buf = [], None, b""
        for o in sorted(c["video"]):
            if start is not None and o == start + len(buf):
                buf += c["video"][o]
            else:
                if start is not None:
                    runs.append([start, z(buf)])
                start, buf = o, c["video"][o]
        if start is not None:
            runs.append([start, z(buf)])
        out.append({"frame": c["frame"], "stage": c["stage"], "layer_control": c["layer_control"],
                    "regs": z(c["regs"]), "palette_prev": z(c["pal"]), "video": runs})
    return {"_generator": "probes/nbneo/scroll-scenes.lua via tools/vsav_stage_snapshots.py --in",
            "captures": out}


def build():
    pack = load_pack("vsav")
    src = json.loads(SOURCE.read_text())
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    read = scroll.tile_reader(lambda t: gfx.tile_pixels(nib, t), pack.get("stage.gfx_scroll_off"), len(nib) // 256)
    order_keys = scroll.layers_from_pack(pack)
    rom_lines = {}
    for p in json.loads(PALETTES.read_text())["palettes"]:
        w = p["words"]
        for k in range(0, len(w) - 63, 64):
            rom_lines.setdefault(palette.colours_key(palette.words(w[k:k + 64])), []).append(
                {"id": p["id"], "line": k // 64})
    sprite_seen = set(json.loads(SPRITE_USAGE.read_text())["per_palette"])
    best = {}
    for cap in src["captures"]:
        regs, pal = unz(cap["regs"]), unz(cap["palette_prev"])
        video = bytearray(VIDEO_BYTES)
        for o, b in cap["video"]:
            b = unz(b)
            video[o:o + len(b)] = b
        for layer in scroll.draw_order(regs, *order_keys):
            groups = {}
            for xy, (v, ln) in scroll.layer_indices(bytes(video), regs, layer, read).items():
                groups.setdefault(ln, {})[xy] = v
            for ln, px in groups.items():
                o = scroll.PALETTE_PAGE[layer] * scroll.PALETTE_PAGE_BYTES + ln * scroll.PALETTE_LINE_BYTES
                words = pal[o:o + scroll.PALETTE_LINE_BYTES].hex().upper()
                if words in best and best[words]["pixels"] >= len(px):
                    continue
                best[words] = {"pixels": len(px), "px": px, "from": {
                    "frame": cap["frame"], "stage": "%02X" % cap["stage"],
                    "layer_control": "%04X" % cap["layer_control"], "layer": layer, "line": ln}}
    snaps = []
    for words, b in sorted(best.items()):
        img = sprites.crop(b["px"])
        matches = rom_lines.get(palette.ram_key(palette.words(words)), [])
        snaps.append({"ram_words": words, "rom_palettes": matches, "ambiguous": len(matches) > 1,
                      "width": img["width"], "height": img["height"],
                      "origin": [-img["origin"][0], -img["origin"][1]],
                      "rows_z": z("".join(img["rows"]).encode()),
                      "from": dict(b["from"], pixels=b["pixels"])})
    by_palette = {}
    for i, s in enumerate(snaps):
        for m in s["rom_palettes"]:
            by_palette.setdefault(str(m["id"]), []).append(i)
    scroll_only = sorted((pid for pid in by_palette if pid not in sprite_seen), key=int)
    meta = {"_generator": "tools/vsav_stage_snapshots.py", "source": str(SOURCE.relative_to(ROOT)),
            "captures": len(src["captures"]),
            "stages": sorted({"%02X" % c["stage"] for c in src["captures"]}),
            "snapshots": len(snaps), "matched": sum(1 for s in snaps if s["rom_palettes"]),
            "palettes_with_a_snapshot": len(by_palette),
            "scroll_only": len(scroll_only),
            "also_on_sprites": len(by_palette) - len(scroll_only),
            "rows_z": "base64 of zlib(height rows of width hex digits): decoded tile index, 0 = transparent; colour = "
                      "ROM word (16 - v) % 16 of the palette line. Browser: DecompressionStream('deflate')",
            "origin": "the crop's top-left on the 384x224 screen",
            "scope": "one layer and one palette line per snapshot; attract mode only (the stages it reaches)"}
    return {"meta": meta, "by_palette": by_palette, "scroll_only": scroll_only, "snapshots": snaps}


def write_pngs(data, out, only, scale, bg=(40, 40, 48)):
    out.mkdir(parents=True, exist_ok=True)
    pals = {p["id"]: p for p in json.loads(PALETTES.read_text())["palettes"]}
    for pid, idxs in sorted(data["by_palette"].items(), key=lambda kv: int(kv[0])):
        if only and int(pid) not in only:
            continue
        for i in idxs:
            s = data["snapshots"][i]
            ln = next(m["line"] for m in s["rom_palettes"] if m["id"] == int(pid))
            line = palette.words(pals[int(pid)]["words"])[ln * 16:ln * 16 + 16]
            flat = unz(s["rows_z"]).decode()
            buf = bytearray()
            for r in range(s["height"]):
                row = flat[r * s["width"]:(r + 1) * s["width"]]
                buf += b"".join(bytes(palette.colour_for_index(line, int(ch, 16)) or bg) * scale for ch in row) * scale
            (out / ("%s-%d.png" % (pid, i))).write_bytes(
                png_mod.encode_png_rgb(s["width"] * scale, s["height"] * scale, bytes(buf)))
            print("%s-%d.png  %dx%d  %s  stage %s %s line %d" % (pid, i, s["width"], s["height"],
                  pals[int(pid)]["pretty"], s["from"]["stage"], s["from"]["layer"], s["from"]["line"]))


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--png", metavar="DIR")
    ap.add_argument("--in", dest="src")
    ap.add_argument("--only", default="")
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    if a.write and a.src:
        SOURCE.write_text(json.dumps(pack_capture(a.src), indent=0) + "\n")
    data = build()
    if a.png:
        write_pngs(data, Path(a.png), {int(x) for x in a.only.split(",") if x}, a.scale)
        return 0
    if a.sabotage:
        data["snapshots"][0]["from"]["pixels"] += 1
    text = json.dumps(data, separators=(",", ":")) + "\n"
    if a.write:
        OUT.write_text(text)
        print(json.dumps(data["meta"], indent=1), "\n%d bytes; source %d bytes" % (len(text), SOURCE.stat().st_size))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_stage_snapshots %s" % ("ok" if ok else "FAIL -- %s differs from a fresh build" % OUT.relative_to(ROOT)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

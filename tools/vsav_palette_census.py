#!/usr/bin/env python3
"""Join a palette census (probes/nbneo/palette-census.lua) to the ROM's palettes: which tiles each palette is drawn
on, how often, how many pixels per colour index -- MEASURED, from play.

    python3 tools/vsav_palette_census.py --in <census.txt> [--in <more.txt> ...] --write   # concatenate runs, join
    python3 tools/vsav_palette_census.py --check                      # the JSON must equal a fresh join (check_all)
    python3 tools/vsav_palette_census.py --check --sabotage

INPUT. The probe prints `P <64 hex>` for each distinct palette CONTENT drawn (the 16 words of the sprite's palette
slot, read from hardware palette RAM at 0x90C000 + slot*0x20) and `T <tile> <content#> <frames>` for each tile drawn
with that content. It is copied to games/vsav/sources/palette-census.txt so the join is reproducible.

THE JOIN [MEASURED]. Contents are the slot's 16 words in HARDWARE PALETTE RAM (0x90C000; see the probe). RAM entry k is
ROM word k + 1, so RAM entries 0..14 are matched to ROM words 1..15 (games/vsav/palettes.json), LOW 12 BITS:
RAM carries brightness nibble F where the ROM stores 0. A content can
match several ROM lines (identical palettes) -- every match is kept and flagged `ambiguous`; (words 1..15 are matched
because word 0's bookkeeping differs between buffer and ROM -- it is nonetheless DRAWN, see palette-word-order.lua); a content matching
nothing (empty or faded slots) is kept as unmatched. (The work-RAM staging buffer 0xFF4000 is NOT slot-indexed --
an earlier census read it and credited tiles to the wrong palettes; see the probe.) `S` lines (on-screen snapshots)
are read by tools/vsav_palette_snapshots.py, not here.

PER PALETTE: tiles drawn with it (and on how many frames), pixels per ROM palette WORD (tile_pixels gives the index v,
0 = empty; the ROM word drawn is (16 - v) % 16, empty -> word 0, the header -- see the wiki), weighted by frames, and
words 1..15 ordered by use. Per tile: how many different palette contents it was
drawn with -- the answer to "is this sprite ever shown in more than one colour".
COVERAGE: only what the census played. Absent = not seen, never "unused".
"""
import argparse
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import gfx, palette  # noqa: E402

CENSUS = ROOT / "games" / "vsav" / "sources" / "palette-census.txt"
PALETTES = ROOT / "games" / "vsav" / "palettes.json"
OUT = ROOT / "games" / "vsav" / "palette-usage-measured.json"
PIECES = ROOT / "games" / "vsav" / "piece-palettes.json"   # per ROM sprite list: each piece's palette content + flips


def build():
    pal = json.loads(PALETTES.read_text())["palettes"]
    rom_lines = defaultdict(list)                        # colours 1..15 (12-bit) -> [(palette id, line)]
    for p in pal:
        w = p["words"]
        for k in range(0, len(w) - 63, 64):
            rom_lines[palette.colours_key(palette.words(w[k:k + 64]))].append((p["id"], k // 64))
    # several census RUNS can be concatenated; each starts `R <name>` and numbers its contents from 1, so contents are
    # keyed (run, number) and identical contents across runs are merged by their words
    contents, uses, fixtures, list_obs = [], defaultdict(Counter), [], defaultdict(Counter)
    run, local, by_words = 0, {}, {}
    for line in CENSUS.read_text().splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] != "probe|":
            continue
        if parts[1] == "R":
            run += 1
            local = {}
        elif parts[1] == "P":
            n, w = int(parts[2]), parts[3]
            if w not in by_words:
                contents.append(w)
                by_words[w] = len(contents)
            local[n] = by_words[w]
        elif parts[1] == "T":
            uses[local[int(parts[3])]][int(parts[2], 16)] += int(parts[4])
        elif parts[1] == "L":
            sl, cid, n, cs, fs = parts[2], int(parts[3]), int(parts[4]), parts[5], parts[6]
            cs = ",".join(str(local[int(c)]) if c != "-" else "-" for c in cs.split(","))
            list_obs[(sl, cid)][(cs, fs)] += n
        elif parts[1] == "F":
            fixtures.append(parts[2])
    nib = gfx.build_pixel_nibbles("vsav", gfx.find_rom_repo() / gfx._VSAV_GFX_ZIP, gfx._VSAV_GFX_SET)
    hist_cache = {}

    def hist(t):
        if t not in hist_cache:
            hist_cache[t] = Counter(palette.rom_word_for_index(v) for v in gfx.tile_pixels(nib, t))   # index v -> ROM word 16 - v; empty -> 0
        return hist_cache[t]

    per_palette, tile_contents, unmatched = {}, defaultdict(set), []
    for ci, content in enumerate(contents, 1):
        matches = rom_lines.get(palette.ram_key(palette.words(content)), [])     # RAM entries 0..14 = ROM words 1..15
        tiles = uses.get(ci, Counter())
        for t in tiles:
            tile_contents[t].add(ci)
        if not matches:
            unmatched.append({"content": ci, "words": content, "tiles": len(tiles), "frames": sum(tiles.values())})
            continue
        px = Counter()
        for t, n in tiles.items():
            for k, v in hist(t).items():
                px[k] += v * n
        for pid, ln in matches:
            e = per_palette.setdefault(str(pid), {"line": ln, "ambiguous": len(matches) > 1, "contents": [],
                                                  "tiles": Counter(), "pixels_by_word": Counter()})
            e["contents"].append(ci)
            e["tiles"].update(tiles)
            e["pixels_by_word"].update(px)
    for e in per_palette.values():
        px = e["pixels_by_word"]
        e["tile_count"] = len(e["tiles"])
        e["frames"] = sum(e["tiles"].values())
        e["tiles"] = {"%05X" % t: n for t, n in sorted(e["tiles"].items())}
        e["pixels_by_word"] = {str(k): px.get(k, 0) for k in range(16)}
        e["order_by_use"] = [k for k, _ in sorted(((k, px.get(k, 0)) for k in range(1, 16)), key=lambda kv: (-kv[1], kv[0]))]
    multi = Counter(len(v) for v in tile_contents.values())
    # the same question by ROM palette: contents that match the same ROM palettes count once (a fade or flash of
    # one palette is several CONTENTS but not several palettes); unmatched contents (faded/empty) are left out
    content_key = {}
    for ci, content in enumerate(contents, 1):
        m = rom_lines.get(palette.ram_key(palette.words(content)))
        if m:
            content_key[ci] = tuple(sorted(pid for pid, _ in m))
    by_rom = Counter(len({content_key[c] for c in cs if c in content_key}) for cs in tile_contents.values())
    rom_of = {}
    for ci, content in enumerate(contents, 1):
        m = rom_lines.get(palette.ram_key(palette.words(content)), [])
        rom_of[ci] = [pid for pid, _ln in m]
    pieces = {}
    for (sl, cid), obs in sorted(list_obs.items()):
        pieces.setdefault(sl, {"char_id": cid, "observations": []})["observations"] += [
            {"frames": n, "contents": [None if c == "-" else int(c) for c in cs.split(",")],
             "flips": [None if f == "-" else int(f) for f in fs.split(",")]}
            for (cs, fs), n in sorted(obs.items(), key=lambda kv: (-kv[1], kv[0]))]   # ties by content: run order is not stable
    piece_palettes = {"lists": pieces,
                      "contents": {str(ci): {"ram_words": w, "rom_palette_ids": rom_of[ci]} for ci, w in enumerate(contents, 1)}}
    meta = {"_generator": "tools/vsav_palette_census.py", "census": str(CENSUS.relative_to(ROOT)) if CENSUS.is_relative_to(ROOT) else CENSUS.name,
            "fixtures": len(fixtures), "contents": len(contents),
            "contents_matched": len(contents) - len(unmatched), "palettes_seen": len(per_palette),
            "tiles_seen": len(tile_contents),
            "tiles_by_number_of_palette_contents": {str(k): v for k, v in sorted(multi.items())},
            "tiles_by_number_of_rom_palettes": {str(k): v for k, v in sorted(by_rom.items())},
            "buffer": "hardware palette RAM 0x90C000 + slot*0x20"}
    return {"meta": meta, "per_palette": per_palette, "unmatched": unmatched}, piece_palettes


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--in", dest="src", action="append")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    if a.write and a.src:
        CENSUS.write_text("".join(Path(p).read_text() for p in a.src))
    data, piece_palettes = build()
    if a.sabotage:
        k = next(iter(data["per_palette"]))
        data["per_palette"][k]["frames"] += 1
    text = json.dumps(data, separators=(",", ":")) + "\n"
    ptext = json.dumps(piece_palettes, separators=(",", ":")) + "\n"
    if a.write:
        OUT.write_text(text)
        PIECES.write_text(ptext)
        print(json.dumps(data["meta"], indent=1))
        return 0
    ok = OUT.exists() and OUT.read_text() == text and PIECES.exists() and PIECES.read_text() == ptext
    print("vsav_palette_census %s" % ("ok" if ok else "FAIL -- %s differs from a fresh join" % OUT.relative_to(ROOT)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

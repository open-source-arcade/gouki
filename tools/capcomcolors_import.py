#!/usr/bin/env python3
"""CLI: locate SFA3's per-character palette blocks in the ROM by matching an
external colour reference against ROM bytes.

    python3 tools/capcomcolors_import.py --game sfa3
        writes games/sfa3/sources/capcomcolors-sfa3.json

    python3 tools/capcomcolors_import.py --game sfa3 --check
        re-derives everything and diffs against the committed JSON,
        exiting 1 on any difference (other than `_generator`).

WHAT THIS ESTABLISHES, AND WHAT IT DOES NOT.

Establishes [MEASURED]: where each character's palette block sits in the
decrypted maincpu image, derived by matching capcomcolors.neocities.org's
per-ISM colour sets against ROM words. The layout that falls out of those
matches -- 16-word lines, six 5-line groups per character at 0xA0, whole
characters at 0x3C0 -- is checked, not assumed: every accepted block base
must land on the 0x3C0 grid measured from Ryu's, and blocks that do not are
reported rather than rounded onto it.

Does NOT establish: which animation-table slot belongs to which character.
This file deliberately stops at the palette table, and mixes in no second
source to go further -- the slot mapping needs the human answers in
`human-char-id.json`, and an importer that reached into those would stop
being reproducible from its own inputs. That alignment, and the five slot
predictions it yields, live in the wiki tiddler *SFA3 Palette Blocks
Located Against An External Colour Reference*. Per this repo's central rule
they stay predictions until a human confirms each slot. No identification is
asserted here.

Two facts worth carrying out of this file, because both contradict something
this repo previously wrote down:

  - WORD 0 OF EVERY PALETTE LINE IS NOT A COLOUR. It is a sequential line
    counter (`0000, 0001, 0002, ...` running across the whole region), and it
    sits in CPS2 index 0, which is the transparent index and is never
    sampled. Any procedure that treated a line as 16 colours was reading a
    counter as a colour; that is why the site's sets are 15-wide, never 16.
  - 0x3C0 IS THE PER-CHARACTER STRIDE. It was previously recorded as a dead
    end. It is not; it is 6 groups x 0xA0.

Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import capcomcolors as cc  # noqa: E402
from cps2 import gamepack, image  # noqa: E402

def build(game: str) -> dict:
    # The page name and the palette geometry both come from the pack now.
    # A game that has not declared [capcomcolors] raises MissingField here,
    # which is the correct answer rather than a hardcoded mapping that would
    # have to grow a row per game.
    pack = gamepack.load_pack(game)
    geom = cc.layout(pack)
    mirror = cc.find_mirror(geom["page"])
    html = (mirror / geom["page"]).read_text(encoding="utf-8", errors="replace")
    cells = cc.parse_page(html)

    # The palette region sits above the encryption bound, where the code and
    # data views are the same bytes -- but `view` is required on every read
    # in this repo precisely so that "it does not matter here" is a statement
    # someone wrote down rather than a default nobody chose. It is data.
    blob = image.read(pack, 0, pack.get("rom.program_size"), view="data")
    words = cc.rom_words(blob)
    index = cc.build_index(words)

    group_of = {g: i for i, g in enumerate(geom["group_order"])}
    records, votes = [], {}
    for cell in cells:
        rec = dict(cell)
        table = cc.gif_colour_table(mirror / cell["gif"])
        dirty = [c for c in table if not cc.is_nibble_exact(c)]
        rec["table_size"] = len(table)
        if dirty:
            # Re-saved at some point: the channels no longer sit on the
            # RGB444 grid, so these cannot be compared to ROM bytes at all.
            rec["status"] = "not-nibble-exact"
            rec["off_grid_entries"] = len(dirty)
            records.append(rec)
            continue
        colours = frozenset(cc.to_rgb444(c) for c in table) - cc.CHROME
        rec["colours"] = len(colours)
        hits, missing = cc.match_line(colours, words, index)
        rec["status"] = "ok"
        rec["missing_colours"] = missing
        rec["hits"] = ["0x%06X" % h for h in hits]
        records.append(rec)
        gi = group_of.get((cell["ism"], cell["button"]))
        if gi is not None:
            for h in hits:
                votes.setdefault(cell["character"], {}).setdefault(
                    h - gi * geom["group_stride"], 0)
                votes[cell["character"]][h - gi * geom["group_stride"]] += 1

    # Anchor the grid on the lowest base that any character voted for, then
    # keep only bases that sit exactly on it. A base off the grid is a bad
    # match, not a character at a strange address, and is dropped loudly.
    flat = [b for c in votes.values() for b in c]
    if not flat:
        raise SystemExit("no palette block matched -- refusing to write a source file")
    origin = min(flat)
    blocks, off_grid = {}, []
    for character, counter in votes.items():
        on_grid = {b: n for b, n in counter.items()
                   if b >= origin and (b - origin) % geom["block_stride"] == 0}
        if not on_grid:
            off_grid.append(character)
            continue
        base = max(on_grid, key=lambda b: (on_grid[b], -b))
        blocks[character] = {
            "index": (base - origin) // geom["block_stride"],
            "base": "0x%06X" % base,
            "agreeing_cells": on_grid[base],
            "matched_cells": sum(counter.values()),
            "groups": {cc.group_label(i, b): "0x%06X" % (base + g * geom["group_stride"])
                       for g, (i, b) in enumerate(geom["group_order"])},
        }

    collisions = {}
    for character, blk in blocks.items():
        collisions.setdefault(blk["index"], []).append(character)
    collisions = {k: v for k, v in collisions.items() if len(v) > 1}

    ok = [r for r in records if r.get("status") == "ok"]
    return {
        "_generator": "tools/capcomcolors_import.py",
        "_source": {
            "site": "capcomcolors.neocities.org",
            "page": geom["page"],
            "nature": "external human-made reference, matched against ROM bytes; "
                      "a second source, never an oracle",
        },
        "layout": {
            "line_stride": "0x%X" % geom["line_stride"],
            "group_stride": "0x%X" % geom["group_stride"],
            "block_stride": "0x%X" % geom["block_stride"],
            "group_order": [cc.group_label(i, b) for i, b in geom["group_order"]],
            "colours_per_line": 15,
            "word0": "sequential line counter, NOT a colour; occupies CPS2 index 0, "
                     "which is the transparent index and is never sampled",
        },
        "coverage": {
            "cells": len(records),
            "comparable": len(ok),
            "not_nibble_exact": len(records) - len(ok),
            "exact_match": sum(1 for r in ok if r.get("missing_colours") == 0),
            "tolerated_match": sum(1 for r in ok
                                   if (r.get("missing_colours") or 0) > 0 and r["hits"]),
            "unmatched": sum(1 for r in ok if not r["hits"]),
        },
        "blocks": dict(sorted(blocks.items(), key=lambda kv: kv[1]["index"])),
        "unplaced_characters": sorted(
            {r["character"] for r in records} - set(blocks) | set(off_grid)),
        "index_collisions": collisions,
        "cells": records,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="sfa3")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    out = REPO_ROOT / "games" / args.game / "sources" / f"capcomcolors-{args.game}.json"
    built = build(args.game)

    if args.check:
        if not out.exists():
            print(f"FAIL {out} does not exist", file=sys.stderr)
            return 1
        have = json.loads(out.read_text())
        a = {k: v for k, v in have.items() if k != "_generator"}
        b = {k: v for k, v in built.items() if k != "_generator"}
        if a != b:
            for key in sorted(set(a) | set(b)):
                if a.get(key) != b.get(key):
                    print(f"FAIL {out.name}: {key} differs", file=sys.stderr)
            return 1
        cov = built["coverage"]
        print(f"ok  capcomcolors-{args.game}: {len(built['blocks'])} palette blocks, "
              f"{cov['exact_match']}/{cov['comparable']} cells matched exactly")
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(built, indent=1) + "\n")
    cov = built["coverage"]
    print(f"wrote {out}")
    print(f"  {len(built['blocks'])} palette blocks on the "
          f"{built['layout']['block_stride']} grid")
    print(f"  cells: {cov['comparable']} comparable of {cov['cells']}, "
          f"{cov['exact_match']} exact, {cov['tolerated_match']} tolerated, "
          f"{cov['unmatched']} unmatched")
    if built["index_collisions"]:
        print(f"  COLLISIONS: {built['index_collisions']}")
    if built["unplaced_characters"]:
        print(f"  unplaced: {', '.join(built['unplaced_characters'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

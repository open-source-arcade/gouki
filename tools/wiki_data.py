#!/usr/bin/env python3
"""Emit one game's decoded ROM data as TiddlyWiki tiddlers.

    python3 tools/wiki_data.py --game sfa3
        writes wiki/generated/sfa3/*.tid

    python3 tools/wiki_data.py --game sfa3 --check
        rebuilds and reports, writing nothing

WHAT THIS REPLACES. Three generators (`sprite_viewer.py`,
`roster_contact_sheet.py`, `identify_page.py`) each emitted a standalone HTML
page carrying its own copy of the canvas JS, its own copy of the design-token
CSS, and its own copy of the tile atlas. The JS helpers were byte-identical
across all three; the atlas was 68-80% of every file. This emits the DATA
once, and `wiki/tiddlers/framework/` carries the code once.

WHY GENERATED TIDDLERS ARE NOT COMMITTED. `wiki/generated/` is git-ignored.
These files are a pure function of the ROM plus the committed sources, they
are large and binary-ish, and committing them would put a megabyte-scale diff
in every history entry that touches a sprite. `wiki/tiddlers/**` stays the
hand-written source of truth; this is build output, like `wiki/gouki-wiki.html`.

Stdlib only.
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import atlas as atlaslib  # noqa: E402
from cps2 import gfx, image  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
from cps2.roms import find_rom_repo  # noqa: E402
from tools import anim_from_rom as A  # noqa: E402
from tools import human_tasks as HT  # noqa: E402
from cps2 import anim  # noqa: E402

GENERATED_DIR = REPO_ROOT / "wiki" / "generated"

# Tiles sampled into the atlas index so the browser can prove its own decode.
# Three is what cps2.gfx.pixel_nibbles_selfcheck uses against phobos, for the
# same reason: enough to catch a systematic error, few enough to stay cheap.
PROBE_COUNT = 3


def write_tid(path: Path, fields: dict, text: str) -> None:
    """Serialise one tiddler. ALWAYS emits `title` first and ALWAYS separates
    the header from the body with exactly one blank line -- `wiki_build.
    parse_tid` reads `key: value` lines until the first blank one, so a body
    whose first line happens to look field-shaped would otherwise be silently
    swallowed into the header."""
    lines = [f"title: {fields['title']}"]
    for key, value in fields.items():
        if key != "title":
            lines.append(f"{key}: {value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n\n" + text, encoding="utf-8")


def build(game: str) -> dict:
    pack = load_pack(game)
    data_view = image.load(pack, "data")
    code_view = image.load(pack, "code")
    pixel_nibbles = gfx.build_pixel_nibbles(
        game, find_rom_repo() / pack.get("rom.zip"), pack.get("rom.set"))

    cards, abs_tiles = anim.build_cards(data_view, code_view)
    palettes = anim.build_palettes(data_view)

    png_bytes, index = atlaslib.build_atlas(pixel_nibbles, abs_tiles)

    # Probes: real pixels from real tiles, chosen deterministically so two
    # builds of the same ROM agree.
    probes = []
    for n in range(PROBE_COUNT):
        slot = (len(index["tiles"]) * (n + 1)) // (PROBE_COUNT + 1)
        abs_tile = index["tiles"][slot]
        block = gfx.tile_pixels(pixel_nibbles, abs_tile)
        x, y = 5, 7
        probes.append({"tile": abs_tile, "x": x, "y": y, "value": block[y * 16 + x]})
    index["probes"] = probes

    tables = [{
        "slot": c["idx"], "addr": c["addr"], "page": c["page"],
        "pageAnchor": c["pageAnchor"], "character": c["name"],
        "entries": [{"i": e["i"], "addr": e["addr"], "frames": e["frames"],
                     "summary": e["summary"]} for e in c["anims"]],
    } for c in cards]

    roster = [{
        "slot": c["idx"], "addr": c["addr"], "character": c["name"],
        "status": c["status"], "page": c["page"], "pageAnchor": c["pageAnchor"],
        "bankDerivedPage": c["bankDerivedPage"], "stats": c["stats"],
    } for c in cards]

    tasks = {topic: HT.load_source(game, topic).get("tasks", [])
             for topic in ("char-id", "entity-class", "default-palette")}

    return {
        "png": png_bytes, "index": index, "tables": tables,
        "palettes": palettes, "roster": roster, "tasks": tasks,
        "tickHz": anim.TICK_HZ,
    }


def emit(game: str, built: dict) -> list[Path]:
    out_dir = GENERATED_DIR / game
    prefix = f"$:/gouki/{game}"
    written = []

    def data_tiddler(name: str, payload) -> None:
        path = out_dir / f"{name}.tid"
        write_tid(path, {"title": f"{prefix}/{name}", "type": "application/json"},
                  json.dumps(payload, separators=(",", ":")))
        written.append(path)

    # The atlas image. TiddlyWiki stores image tiddlers as bare base64 in the
    # text field; the data: prefix is added by whatever consumes it.
    path = out_dir / "atlas.png.tid"
    write_tid(path, {"title": f"{prefix}/atlas.png", "type": "image/png"},
              base64.b64encode(built["png"]).decode("ascii"))
    written.append(path)

    data_tiddler("atlas-index", built["index"])
    data_tiddler("anim-tables", {"tables": built["tables"], "tickHz": built["tickHz"]})
    data_tiddler("palettes", built["palettes"])
    data_tiddler("roster", built["roster"])
    data_tiddler("tasks", built["tasks"])
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="sfa3")
    ap.add_argument("--check", action="store_true",
                    help="rebuild and report, writing nothing")
    args = ap.parse_args(argv)

    built = build(args.game)
    index = built["index"]
    b64 = len(base64.b64encode(built["png"]))
    print(f"-- {args.game} --")
    print(f"  atlas   {len(index['tiles'])} tiles, {index['width']}x{index['height']}, "
          f"{len(built['png'])} bytes png / {b64} base64")
    print(f"  tables  {len(built['tables'])}")
    print(f"  palettes {len(built['palettes'])}")
    print(f"  roster  {len(built['roster'])} slots, "
          f"{sum(1 for r in built['roster'] if r['character'])} identified")
    print(f"  tasks   {sum(len(v) for v in built['tasks'].values())}")

    if args.check:
        print("check ok (nothing written)")
        return 0
    written = emit(args.game, built)
    total = sum(p.stat().st_size for p in written)
    print(f"wrote {len(written)} tiddler(s) to {GENERATED_DIR / args.game} "
          f"({total} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

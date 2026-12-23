#!/usr/bin/env python3
"""Build docs/sfa3/sfa3-sprites.html -- the SFA3 sprite/animation viewer.

    python3 tools/sprite_viewer.py                # build the page
    python3 tools/sprite_viewer.py --selfcheck     # VSAV tile-decode cross-check only

WHAT THIS IS. Assembly over three already-decoded ingredients (nothing here
re-derives them):

  1. Animation records -- docs/sfa3/animation-records.md,
     tools/anim_from_rom.py (frame chain, sprite-list blocks, piece
     descriptors, all reused by import, not reimplemented).
  2. Palettes -- games/sfa3/sources/palmod-sfa3.json, read at
     0x300000+file_offset, big-endian 0xBRGB words (brightness nibble
     dropped, matching reference/phobos/docs/vsav-sprites.html's own
     romPalette() convention -- verified against this session's own read of
     Ryu's "X-Ism Punch" palette, see the module docstring in cps2/gfx.py
     for the tile-decode equivalent of this check).
  3. Tile pixels -- cps2/gfx.py, a from-scratch port of mbdcps2's GFX
     decode (not a shell-out -- see that module's docstring for why),
     VALIDATED against VSAV: `cps2.gfx.pixel_nibbles_selfcheck()` decodes
     VSAV's own GFX ROMs and diffs the result, byte-for-byte, against the
     pixel data already published in
     reference/phobos/docs/vsav-sprites.html's ROM_ATLAS. 3/3 sample tiles
     matched exactly before any SFA3 output was trusted (CLAUDE.md #3).

WHICH ANIMATIONS. Six tables from `anim_from_rom.scan_candidates()`'s
"main"-table band (score >= 60, first six by address; see TABLES below) --
one plausible character's worth each, all its entries, not just the one
worked example animation-records.md already covers. This is a sample, NOT
the roster: 157 candidate tables exist in total (`anim_from_rom.py --scan`),
most of this session's time went to verifying the decode chain, and 6 was
chosen to keep the page auditable rather than exhaustive.

GRAPHICS BANK (PAGE) PER TABLE. The bank/page field (docs/sfa3/animation-
records.md section 9) is carried on the PLAYER object, not the animation
record -- nothing in the frame chain says which of the 4 candidate pages
(0x00000/0x10000/0x20000/0x30000) a given table's character actually uses,
and character identity for these tables is [OPEN] (same wall
docs/sfa3/animation-records.md section 12 already hit). An automatic
"most non-transparent pixels" heuristic was tried and REJECTED: it picked
a font/debug-glyph tile page over a real character sprite for table
0x146218 (font tiles are near-solid blocks; character art has wide
transparent margins, so density is an anti-signal here). Every one of the
4 candidate pages was rendered to a PNG and visually inspected for each of
the 6 tables instead; each table's page below is the one that produced a
clean, coherently-assembled fighting-stance or attack sprite, and every
OTHER candidate page for that table produced font tiles, an unrelated
character's parts scrambled together, or noise. That inspection is not
re-run by this script (it produced a fixed answer per table, not a
recomputable one) -- which is exactly why it is written down here and
tagged [OBSERVED], not [MEASURED]: recorded, not automatically reproduced.

STANDARDS. `cps2/` and `tools/` are stdlib-only. Nothing here invents a
pixel, a coordinate, or a duration -- what is not decoded is rendered as a
gap and stated as one, both on the page and in this docstring.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import anim as anim_lib  # noqa: E402
from cps2 import atlas as atlaslib  # noqa: E402
from cps2 import jscheck  # noqa: E402
from cps2 import gfx, image  # noqa: E402
from cps2 import roms  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402
from tools import anim_from_rom as A  # noqa: E402

# The decode this file used to define now lives in cps2/anim.py -- several
# other modules needed it, and reaching a ROM decoder through a page
# generator is what kept these generators alive after the wiki replaced
# them. Re-exported here so existing call sites keep working unchanged.
from cps2.anim import (  # noqa: E402,F401
    HOLD_DURATION, PAGES, PAGE_PICK, PALETTE_HINT, SLOT_TABLES, TICK_HZ,
    ALT_PAGE_FRAMES, OBSERVED_ANCHOR_INDICES, TOP_K,
    SPRITE_VIEWER_TABLES as TABLES,
    build_cards, build_palettes, build_tables, build_tile_blob, decode_table,
    viewer_tables, viewer_page_tier, attach_boxes, BOX_CONVENTION,
    emit_frame, first_frame_piece_count, frame_data_summary, rom_palette_hex,
    table_stats, tile_at,
)


OUT_PATH = repo_root() / "docs" / "sfa3" / "sfa3-sprites.html"

# table addr -> graphics bank/page. See the module docstring: [OBSERVED] by
# rendering all 4 candidate pages per table and visually picking the one
# that assembles into a coherent sprite, not [MEASURED] by a rerunnable scan.

                  # measured this session. Only the TICK COUNT (frame duration
                  # byte) is [ROM]; converting it to milliseconds needs this.




# ---------------------------------------------------------------------------
# Animation dataset
# ---------------------------------------------------------------------------










# ---------------------------------------------------------------------------
# Palettes
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
def build_portraits(tables: list[dict]) -> dict:
    """character -> base64 select-screen portrait, for the characters present.

    SITE ART, NOT ROM ART. These come from the capcomcolors mirror; nothing
    in this repo decodes SFA3's portrait tiles. They are recognisable
    furniture for picking a character, never evidence, and the page says so.
    A character the mirror has no portrait for is simply absent from this
    dict and renders as a name -- never as somebody else's face."""
    from cps2 import capcomcolors as cc

    names = sorted({t["character"] for t in tables if t.get("character")})
    if not names:
        return {}
    try:
        mirror = cc.find_mirror("sfa3.html")
    except FileNotFoundError:
        return {}          # no mirror on this machine: names instead of faces
    out, missing = {}, []
    for name in names:
        path = cc.portrait_path(mirror, "sfa3", name)
        if path:
            out[name] = base64.b64encode(path.read_bytes()).decode("ascii")
        else:
            missing.append(name)
    # A missing portrait renders as a plain name, which looks deliberate. That
    # is how 9 of 22 disappeared unnoticed when the viewer switched from the
    # human answers' names to the ROM's. If the mirror is present at all, it
    # covers this roster -- so a gap now stops the build.
    if missing:
        raise SystemExit(
            "sprite_viewer: no portrait resolves for " + ", ".join(missing)
            + "\n    the mirror is present, so this is a NAME mismatch, not a "
              "missing file -- add an alias in cps2/names.py ALIASES rather "
              "than shipping a roster with holes in it")
    return out


def render_html(tables: list[dict], atlas_index: dict, atlas_b64: str,
                 palettes: list[list], stats: dict, selfcheck: dict,
                 box_sets: list) -> str:
    data = {
        "portraits": build_portraits(tables),
        "tables": tables,
        "atlasIndex": atlas_index,
        "atlasPng": atlas_b64,
        "palettes": palettes,
        "stats": stats,
        "selfcheck": selfcheck,
        "tickHz": TICK_HZ,
        # Rectangles, resolved in Python where they can be checked against the
        # ROM -- the page never turns an id into geometry itself.
        "boxSets": box_sets,
        "boxConvention": BOX_CONVENTION,
    }
    data_json = json.dumps(data, separators=(",", ":"))
    sc = selfcheck
    sc_line = ("PASS -- " + str(sum(1 for c in sc["checked"] if c["match"])) + "/" +
               str(len(sc["checked"])) + " sample VSAV tiles matched the published " +
               "ROM_ATLAS byte-for-byte") if sc["ok"] else "FAIL -- see detail below"
    # Fail the BUILD on a reference to a constant that no longer exists.
    # node --check cannot catch that -- it validates syntax and never
    # resolves a name -- and this page shipped once with TILE_INDEX left in
    # the draw loop after the atlas swap removed it: green everywhere, and
    # not one sprite rendered. Checked against the TEMPLATE, which is all the
    # code and none of the payload; the base64 atlas would otherwise supply
    # endless uppercase runs that look like identifiers.
    script = re.findall(r"<script>(.*?)</script>", HTML_TEMPLATE, re.S)[-1]
    missing = jscheck.undefined_constants(script)
    if missing:
        raise SystemExit(
            "sprite_viewer: the page references constants it never declares: "
            + ", ".join(missing)
            + "\n    this is the TILE_INDEX class of failure -- the page would "
              "throw ReferenceError and render nothing")
    return HTML_TEMPLATE.replace("__DATA_JSON__", data_json).replace("__SC_LINE__", sc_line)


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SFA3 sprites &amp; animation -- decoded</title>
<style>
  :root{
    --bg:#0c0910; --panel:#120c1a; --surface:#160f20; --surface-2:#1c1428; --raised:#221830;
    --border:#2a2138; --border-strong:#3a2f4b;
    --text:#ece7f2; --muted:#a99fb8; --faint:#7d7290;
    --accent:#ec2a8f; --accent-2:#a17bff; --blood:#e5476a; --teal:#35c9c9; --gold:#e8b04b; --lime:#8fd14f;
    --mono:ui-monospace,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
    --sans:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  }
  @media (prefers-color-scheme: light){
    :root{ --bg:#efe9f4; --panel:#e7dff0; --surface:#ffffff; --surface-2:#faf6fd; --raised:#fff;
      --border:#e2d7ee; --border-strong:#cdbde0; --text:#1b1424; --muted:#5f5372; --faint:#8b7d9d;
      --accent:#c4147c; --accent-2:#6d3fe0; --blood:#b1122b; --teal:#0d8a8a; --gold:#a9760f; --lime:#3f8f2f; }
  }
  :root[data-theme="light"]{ --bg:#efe9f4; --panel:#e7dff0; --surface:#ffffff; --surface-2:#faf6fd; --raised:#fff;
    --border:#e2d7ee; --border-strong:#cdbde0; --text:#1b1424; --muted:#5f5372; --faint:#8b7d9d;
    --accent:#c4147c; --accent-2:#6d3fe0; --blood:#b1122b; --teal:#0d8a8a; --gold:#a9760f; --lime:#3f8f2f; }
  :root[data-theme="dark"]{
    --bg:#0c0910; --panel:#120c1a; --surface:#160f20; --surface-2:#1c1428; --raised:#221830;
    --border:#2a2138; --border-strong:#3a2f4b; --text:#ece7f2; --muted:#a99fb8; --faint:#7d7290;
    --accent:#ec2a8f; --accent-2:#a17bff; --blood:#e5476a; --teal:#35c9c9; --gold:#e8b04b; --lime:#8fd14f; }
  *{box-sizing:border-box;}
  html,body{margin:0;}
  body{background:var(--bg);color:var(--text);font-family:var(--sans);line-height:1.55;padding:0 0 60px;}
  a{color:var(--accent);}
  code{font-family:var(--mono);font-size:12.5px;background:var(--surface-2);border:1px solid var(--border);
    border-radius:5px;padding:1px 6px;color:var(--accent);word-break:break-word;}
  header.top{padding:22px 26px 16px;border-bottom:1px solid var(--border);background:var(--panel);}
  header.top h1{margin:0 0 6px;font-size:22px;letter-spacing:-.02em;}
  header.top .sub{color:var(--muted);font-size:13.5px;font-family:var(--mono);}
  main{max-width:1180px;margin:0 auto;padding:20px 26px;}
  .card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px 20px;margin:0 0 18px;}
  .card h2{margin:0 0 10px;font-size:15px;border-left:3px solid var(--accent);padding-left:9px;}
  .ev{display:inline-block;font-family:var(--mono);font-size:10.5px;font-weight:700;letter-spacing:.05em;
    padding:1px 7px;border-radius:5px;margin:0 3px;border:1px solid transparent;}
  .ev.rom{background:color-mix(in srgb,var(--lime) 20%,transparent);color:var(--lime);border-color:color-mix(in srgb,var(--lime) 40%,transparent);}
  .ev.meas{background:color-mix(in srgb,var(--teal) 20%,transparent);color:var(--teal);border-color:color-mix(in srgb,var(--teal) 40%,transparent);}
  .ev.obs{background:color-mix(in srgb,var(--gold) 20%,transparent);color:var(--gold);border-color:color-mix(in srgb,var(--gold) 40%,transparent);}
  .ev.open{background:color-mix(in srgb,var(--accent) 18%,transparent);color:var(--accent);border-color:color-mix(in srgb,var(--accent) 38%,transparent);}
  .ev.assume{background:color-mix(in srgb,var(--accent-2) 18%,transparent);color:var(--accent-2);border-color:color-mix(in srgb,var(--accent-2) 38%,transparent);}
  .stats{display:flex;gap:8px;flex-wrap:wrap;}
  .stat{background:var(--surface-2);border:1px solid var(--border);border-radius:8px;padding:6px 11px;
    font-family:var(--mono);font-size:12px;color:var(--muted);}
  .stat b{color:var(--text);}
  .bar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}
  select,input[type=text],input[type=range]{background:var(--surface-2);border:1px solid var(--border-strong);
    border-radius:8px;color:var(--text);font-family:var(--mono);font-size:12.5px;padding:7px 9px;}
  select.anim{flex:1 1 260px;min-width:0;}
  /* ---- portrait roster ---- */
  .roster{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:8px;margin:0 0 10px;}
  .pcard{background:var(--surface-2);border:1px solid var(--border-strong);border-radius:10px;
    padding:5px 5px 4px;cursor:pointer;text-align:center;transition:border-color .12s,background .12s;}
  .pcard:hover{border-color:var(--accent-2);}
  .pcard.sel{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 14%,var(--surface-2));}
  .pcard img{width:100%;height:auto;display:block;border-radius:6px;image-rendering:auto;}
  .pcard .nm{font-family:var(--mono);font-size:11px;color:var(--text);margin-top:4px;
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
  .pcard .ct{font-family:var(--mono);font-size:10px;color:var(--faint);}
  .pcard .noart{display:flex;align-items:center;justify-content:center;height:64px;
    font-family:var(--mono);font-size:11px;color:var(--faint);
    border:1px dashed var(--border-strong);border-radius:6px;}
  /* ---- palette swatches ---- */
  .palstrip{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px;}
  .pchip{border:1px solid var(--border-strong);border-radius:8px;padding:4px 6px 5px;
    background:var(--surface-2);cursor:pointer;}
  .pchip:hover{border-color:var(--accent-2);}
  .pchip.sel{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 14%,var(--surface-2));}
  .pchip .sw{display:flex;height:12px;width:120px;border-radius:3px;overflow:hidden;}
  .pchip .sw i{flex:1 1 0;}
  .pchip .pl{font-family:var(--mono);font-size:10px;color:var(--muted);margin-top:3px;
    max-width:120px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
  .palpanel{border:1px solid var(--border);border-radius:10px;background:var(--surface-2);
    padding:9px;margin:0 0 12px;}
  .palpanel input{width:100%;box-sizing:border-box;margin-bottom:8px;}
  .pallist{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:5px;
    max-height:250px;overflow:auto;}
  .rosternote{font-family:var(--mono);font-size:11px;color:var(--faint);margin:0 0 10px;}
  /* ---- the unfurled animation list ---- */
  .unfurl{margin:0 0 12px;border:1px solid var(--border);border-radius:10px;
    background:var(--surface-2);overflow:hidden;}
  .unfurl .uh{font-family:var(--mono);font-size:11px;color:var(--faint);padding:7px 11px;
    border-bottom:1px solid var(--border);background:var(--surface);}
  .alist{display:grid;grid-template-columns:repeat(auto-fill,minmax(124px,1fr));gap:5px;padding:8px;
    max-height:330px;overflow:auto;}
  .achip{font-family:var(--mono);font-size:11px;padding:5px 8px;border-radius:6px;cursor:pointer;
    border:1px solid var(--border);background:var(--surface);color:var(--muted);
    display:flex;justify-content:space-between;gap:8px;align-items:baseline;}
  .achip:hover{border-color:var(--accent-2);color:var(--text);}
  .achip.sel{border-color:var(--accent);color:var(--text);
    background:color-mix(in srgb,var(--accent) 15%,var(--surface));}
  .achip .atk{color:var(--blood);}
  /* The four animation-set columns. Named, not numbered -- see the "what the
     four columns are" note in the explainer; the badge colour is stable per
     column so the same colour always means the same kind of animation. */
  .col{font-size:9px;padding:0 3px;border-radius:3px;color:#0b0b0b;font-weight:700;
    white-space:nowrap;}
  .col.c0{background:var(--faint);}
  .col.c1{background:var(--teal);}
  .col.c2{background:var(--gold);}
  .col.c3{background:var(--accent);}
  .sorts{float:right;display:flex;gap:4px;align-items:center;}
  .sortb{font-family:var(--mono);font-size:10px;padding:2px 6px;border-radius:5px;cursor:pointer;
    border:1px solid var(--border);background:var(--surface);color:var(--muted);}
  .sortb:hover{border-color:var(--accent-2);color:var(--text);}
  .sortb.on{border-color:var(--accent);color:var(--text);
    background:color-mix(in srgb,var(--accent) 18%,var(--surface));}
  .achip.bad{border-color:color-mix(in srgb,var(--blood) 45%,transparent);}
  .achip.bad .apv{background:color-mix(in srgb,var(--blood) 12%,var(--surface-2));}
  .achip .bad{color:var(--blood);}
  .achip.empty .apv{background:repeating-linear-gradient(45deg,var(--surface-2),
    var(--surface-2) 4px,var(--surface) 4px,var(--surface) 8px);}
  .achip{align-items:center;}
  .achip .apv{width:48px;height:48px;flex:0 0 48px;image-rendering:pixelated;
    background:var(--surface-2);border-radius:4px;}
  .achip .al{text-align:right;line-height:1.35;}
  .btn{font-family:var(--mono);font-size:12px;padding:6px 11px;border-radius:7px;border:1px solid var(--border-strong);
    background:var(--surface-2);color:var(--muted);cursor:pointer;}
  .btn:hover{color:var(--text);border-color:var(--accent);}
  .btn.on{border-color:var(--accent);color:var(--text);background:color-mix(in srgb,var(--accent) 18%,transparent);}
  .stage{display:grid;grid-template-columns:minmax(0,1fr) minmax(260px,400px);gap:16px;align-items:start;}
  @media (max-width:880px){.stage{grid-template-columns:1fr;}}
  .canvasbox{background:var(--surface-2);border:1px solid var(--border-strong);border-radius:10px;padding:10px;}
  canvas{display:block;width:100%;height:auto;image-rendering:pixelated;border-radius:6px;}
  .legend{font-family:var(--mono);font-size:11px;color:var(--faint);margin-top:8px;}
  .side-tbl{border:1px solid var(--border);border-radius:10px;overflow:hidden;background:var(--surface-2);}
  .side-tbl .hd{font-family:var(--mono);font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--faint);
    padding:8px 12px;border-bottom:1px solid var(--border);background:var(--surface);}
  .side-tbl .scroll{max-height:420px;overflow:auto;}
  table.pieces{border-collapse:collapse;width:100%;font-family:var(--mono);font-size:11px;}
  table.pieces th{position:sticky;top:0;background:var(--surface);color:var(--faint);font-weight:600;font-size:9.5px;
    text-transform:uppercase;padding:6px 7px;text-align:left;border-bottom:1px solid var(--border);}
  table.pieces td{padding:5px 7px;border-bottom:1px solid var(--border);color:var(--muted);white-space:nowrap;}
  table.pieces td.hot{color:var(--gold);}
  .framebar{font-family:var(--mono);font-size:11.5px;color:var(--muted);margin:10px 0;}
  .framebar b{color:var(--text);}
  .idstrip{display:flex;gap:1px;height:16px;margin-top:8px;border-radius:4px;overflow:hidden;
    border:1px solid var(--border-strong);cursor:pointer;}
  .idstrip .cell{flex:1 1 0;min-width:2px;background:var(--surface-2);position:relative;}
  .idstrip .cell.cur{outline:2px solid var(--text);outline-offset:-2px;z-index:1;}
  .framedata{font-family:var(--mono);font-size:11.5px;color:var(--muted);margin:6px 0 0;}
  .framedata b{color:var(--text);}
  .idbadge{display:inline-block;font-family:var(--mono);font-size:10.5px;font-weight:700;
    padding:1px 6px;border-radius:4px;margin-right:4px;color:#0b0b0b;}
  .warn{background:color-mix(in srgb,var(--blood) 14%,transparent);border:1px solid var(--blood);color:var(--blood);
    border-radius:9px;padding:8px 12px;font-family:var(--mono);font-size:11.5px;margin:10px 0 0;}
  ul{padding-left:20px;} li{margin:5px 0;}
  table.plain{border-collapse:collapse;width:100%;font-size:12.5px;}
  table.plain th,table.plain td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--border);}
  table.plain th{font-family:var(--mono);font-size:10.5px;color:var(--faint);text-transform:uppercase;}
</style>
</head>
<body>
<header class="top">
  <h1>SFA3 sprites &amp; animation &mdash; decoded</h1>
  <div class="sub">games/sfa3 &middot; assembled from docs/sfa3/animation-records.md + games/sfa3/sources/palmod-sfa3.json + cps2/gfx.py &middot; every pixel and coordinate below is read from the ROM, not invented</div>
</header>
<main>

  <div class="card">
    <h2>Scope &amp; verification <span class="ev meas">MEASURED</span></h2>
    <div class="stats" id="statsRow"></div>
    <p style="margin-top:12px;font-size:13px;color:var(--muted)">
      <b>VSAV cross-check</b> <span class="ev rom">ROM</span> &mdash; before any SFA3 tile was trusted, this repo's
      GFX decoder (<code>cps2/gfx.py</code>) was run against VSAV's own GFX ROMs and diffed byte-for-byte against
      the pixel data <a href="../../reference/phobos/docs/vsav-sprites.html" target="_blank">reference/phobos/docs/vsav-sprites.html</a>
      already publishes (its embedded <code>ROM_ATLAS</code>): <b>__SC_LINE__</b>.
      Reproduce with <code>python3 -m cps2.gfx</code> or <code>python3 tools/sprite_viewer.py --selfcheck</code>.
    </p>
  </div>

  <div class="card">
    <h2>Viewer</h2>
    <div class="roster" data-roster></div>
  <p class="rosternote" data-rosternote></p>
  <div class="bar">
      <select class="anim" data-anim></select>
      <button class="btn" data-prev>&#9664; prev</button>
      <button class="btn on" data-play>&#9208; pause</button>
      <button class="btn on" data-loop title="restart instead of freezing on an `end` frame">&#8635; loop: on</button>
      <button class="btn" data-next>next &#9654;</button>
      <button class="btn" data-prevanim title="previous animation">&#9664;&#9664; anim</button>
      <button class="btn" data-nextanim title="next animation">anim &#9654;&#9654;</button>
      <input type="range" data-slider min="0" max="0" value="0" style="flex:1 1 140px;min-width:110px">
      <span class="stat" data-fno>frame 1 / 1</span>
      <select data-speed title="playback rate. 1x is the ROM's own tick timing; everything else is a viewing aid."></select>
    </div>
    <div class="bar">
      <button class="btn" data-flip>Flip X: off</button>
      <button class="btn" data-palmore>palette&hellip;</button>
      <span class="stat" data-page>&nbsp;</span>
      <button class="btn" data-fit>size: fixed 3&times;</button>
      <button class="btn on" data-boxes>Hitboxes: on</button>
    </div>
  <div class="palstrip" data-palstrip></div>
  <div class="palpanel" data-palpanel hidden>
    <input type="text" data-palfilter placeholder="filter 1,044 palettes &mdash; try a character, a stage, or HUD">
    <div class="pallist" data-pallist></div>
  </div>
    <div class="stage">
      <div>
        <div class="canvasbox"><canvas data-canvas></canvas></div>
        <div class="idstrip" data-idstrip></div>
        <div class="framebar" data-framebar></div>
        <div class="framedata" data-framedata></div>
        <div class="warn" data-warn style="display:none"></div>
        <div class="legend">Grid is 16&nbsp;px = one tile. Crosshair = object origin, Y grows down.
          Hold duration is honoured during playback (<code data-tickinfo></code>); a per-frame ROM address and
          full piece list are on the right, for auditing against the ROM rather than trusting the picture.
          The speed selector defaults to <b>1&times; game speed</b> &mdash; that setting, and only that setting,
          plays each frame for the tick count the ROM gives it; the others are a viewing aid and are labelled
          as such. None of them is capped: the 4&nbsp;ms scheduler floor sits below even a 1-tick frame at
          4&times;, so the label never overstates the rate.
          <b>Hitbox rectangles</b> (<span class="ev rom">ROM</span>) are outlined on the sprite for every
          slot whose CHAR_ID resolves &mdash; <span style="color:#8888ff">&#9647;&nbsp;vulnerability&nbsp;&times;3</span>,
          <span style="color:#55dd55">&#9647;&nbsp;push/throwable</span>,
          <span style="color:#ff5555">&#9647;&nbsp;attack</span>, colours from
          <a href="../../reference/fbneo-rr/fbneo-training-mode/hitboxes/cps2-hitboxes.lua" target="_blank">cps2-hitboxes.lua</a>'s
          own palette. Each carries a small cross at its centre, because the ROM stores a centre and two
          radii, not a corner and a size. A slot with no CHAR_ID binding draws <b>no</b> boxes and says why
          on the line under the transport &mdash; an empty overlay never means "this frame has none".
          The strip below is one cell per frame, coloured by the frame's own ids.</div>
      </div>
      <div class="side-tbl">
        <div class="hd">pieces</div>
        <div class="scroll"><table class="pieces"><thead><tr>
          <th>#</th><th>tile</th><th>size</th><th>w&times;h</th><th>x</th><th>y</th><th>ctrl</th>
        </tr></thead><tbody data-rows></tbody></table></div>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>What is and isn't decoded here</h2>
    <ul style="font-size:13px;color:var(--muted)">
      <li><span class="ev meas">MEASURED</span> <span id="nTables"></span> per-character-shaped tables decoded (of 157 candidates
        <code>anim_from_rom.py --scan</code> finds in total &mdash; this page renders a sample, not the roster).</li>
      <li><span class="ev rom">ROM</span> Frame record chain, sprite-list block (header <code>0x0006</code>, the only form
        this session found in real data), and 4-byte piece descriptors: all from
        <a href="animation-records.md">docs/sfa3/animation-records.md</a>, reused via <code>tools/anim_from_rom.py</code>
        unmodified.</li>
      <li><span class="ev rom">ROM</span> Per-frame hold duration (leading byte of the 20-byte frame record) drives
        playback speed here, tick-for-tick.</li>
      <li><span class="ev assume">ASSUMED</span> Real-world playback speed: <code data-tickinfo2></code>. The tick
        <i>count</i> is ROM-confirmed; converting it to milliseconds assumes a standard CPS2/arcade NTSC refresh
        rate, not independently measured this session.</li>
      <li><span class="ev obs">OBSERVED</span> Graphics bank (page) per table was picked by rendering all 4 candidates and
        visually choosing the one that assembles into a coherent sprite &mdash; see the note in
        <code>tools/sprite_viewer.py</code>. An automatic "most non-transparent pixels" heuristic was tried first and
        rejected: it preferred a font/debug-glyph page over a real character sprite for table <code>0x146218</code>.</li>
      <li><span class="ev rom">ROM</span> <b>CHAR_ID</b> of 24 of the 27 tables, from the animation-set header
        table at <code>0x0DD412</code> (see the hitbox card below). The displayed roster NAME still comes only from the
        committed human answers &mdash; the ROM-derived body-palette name is shown beside it, labelled, and is
        never substituted for a human answer nor written back into
        <code>games/sfa3/sources/human-char-id.json</code>.</li>
      <li><span class="ev open">OPEN</span> Roster identity of the 6 tables no CHAR_ID names, and of the 2 slots
        (13, 26) that bind to a CHAR_ID nobody has visually identified &mdash; their ROM body-palette names read
        <b>M. Bison</b> and <b>Blanka</b>, which is evidence, not an answer, and is offered as a proposal in the
        wiki rather than committed here.</li>
      <li><span class="ev open">OPEN</span> Per-piece <code>ctrl</code> byte (nonzero on <span id="ctrlPct"></span> of pieces
        here): docs/sfa3/animation-records.md &sect;6 reads it, structurally, as a per-piece flip override XORed
        against the player's global flip. <b>Not applied</b> to rendering below &mdash; only the global Flip&nbsp;X
        toggle is. The <code>ctrl</code> byte is shown, unmodified, in the piece table so this gap is visible, not
        papered over.</li>
      <li><span class="ev open">OPEN</span> Sprite-list header forms other than <code>0x0006</code>. None occurred in
        the 6 tables decoded for this page; if a future table needs one, its pieces render as an explicit
        "undecoded sprite-list" gap, not silently as zero pieces.</li>
      <li><span class="ev meas">MEASURED</span> Palette: absolute maincpu address, big-endian words, R/G/B nibbles
        &times;17 (brightness nibble dropped, matching VSAV's own convention). <span id="nPals"></span> palettes:
        162 character (six ISM/button groups each, from <code>capcomcolors-sfa3.json</code>'s block bases, located
        by matching an external colour reference against ROM bytes and corroborated by the 30-line counter run at
        each address; layout line <code>0x20</code>, group <code>0xA0</code>, character block <code>0x3C0</code>),
        plus 384 stage and 498 UI palettes from PalMod's <code>Stages</code> and <code>Bonus Palettes</code> units,
        converted from sz3.09c file offsets through the pack's <code>[parts]</code> table. Only the first 16-colour
        line of each multi-line row is offered &mdash; a sprite is drawn with one line at a time.</li>
      <li><span class="ev open">OPEN</span> <b>No stage art comes with the stage palettes.</b> PalMod's rows carry
        a sprite index, but it points into PalMod's own asset files, not into anything this repo decodes. SFA3's
        stage tilemaps and layer geometry are undecoded, so a stage palette can be applied to a sprite and
        inspected &mdash; and that is all. Nothing here renders a stage.</li>
      <li><span class="ev open">OPEN</span> Selecting a character auto-loads that character's own palette. That is
        a <b>convenience, not a claim</b>: which palette the game uses for a given piece is runtime state
        (<code>w3 &amp; 0x1F</code>) that no static decode can recover, so every palette in the ROM stays one click
        away and the choice remains the reader's.</li>
      <li><span class="ev meas">MEASURED</span> <b>Word 0 of a palette line is not a colour.</b> It is a sequential
        line counter (<code>0000, 0001, 0002 &hellip;</code>) that resets every 30 lines, and it sits in CPS2 index 0
        &mdash; the transparent index, never sampled. A line therefore carries <b>15</b> colours, not 16. It is still
        included in the 16-entry table below: index 0 is never drawn, but removing it would shift every later colour
        down one.</li>
    </ul>
  </div>

  <div class="card">
    <h2>Hitbox ids &amp; frame data</h2>
    <ul style="font-size:13px;color:var(--muted)">
      <li><span class="ev rom">ROM</span> Attack box id (frame record <code>+0x09</code>) and the box-id
        <b>GROUP</b> index (<code>+0x08</code>) are read for <b>every</b> frame on this page:
        <span id="idFramesLine"></span>.
        <b>CORRECTION.</b> <code>+0x08</code> was published here as a "vulnerability box id" (and before that
        as a "suppression flag"). It is neither: <code>0x0331F8</code> shifts it left by <b>2</b>, not 3, and
        indexes a per-CHAR_ID table of <b>4-byte groups</b> at player <code>+0x88</code>, then writes the whole
        longword to player <code>+0xC8</code> &mdash; which is exactly the longword the collision code reads
        as four separate ids (vuln&times;3 + push). So one frame byte selects <b>four</b> boxes at once, and
        a group is not one id broadcast four ways: CHAR_ID 0's group 3 is <code>(3,0,0,3)</code>. The decoded
        <i>value</i> is unchanged, so every count published over it still stands &mdash; only its meaning did.
        Reproduce: <code>python3 tools/anim_from_rom.py --check</code>.</li>
      <li><span class="ev rom">ROM</span> Startup / active / recovery, in ticks, are <b>derived</b> from the attack-id
        span (first&ndash;last nonzero frame, inclusive) below, for every animation that has one: <span id="atkAnimsLine"></span>.
        A <code>0xFF</code> ("hold forever") duration inside a span is never summed as 255 ticks &mdash; it is reported
        as an open-ended hold (see the legend on the summary line).</li>
      <li><span class="ev rom">ROM</span> <b>Box TABLE addresses are now derived from ROM too</b>, generally: CHAR_ID
        (player <code>+0x102</code>) &rarr; a 32-entry pointer table at <code>0xDD012</code> &rarr; a costume/variant
        selector &rarr; 5 table addresses (vuln&times;3, push/throw, attack), matching
        <a href="../../reference/fbneo-rr/fbneo-training-mode/hitboxes/cps2-hitboxes.lua" target="_blank">cps2-hitboxes.lua</a>'s
        SFA3 <code>box_list</code> shift values exactly. Full derivation, worked for CHAR_ID 0 with real numeric boxes,
        in <a href="disassembly-notes.md#57-where-the-box-table-pointers-come-from-confirmed-rom">disassembly-notes.md &sect;5.7</a>.</li>
      <li><span class="ev rom">ROM</span> <b>The slot&rarr;CHAR_ID binding &mdash; what was missing, and where it was.</b>
        A 32-entry longword pointer table at <code>0x0DD412</code> (data view) maps CHAR_ID to a <b>0x30-byte
        animation-set header</b>: three ISM rows of four longword columns, the row chosen by player
        <code>+0x132</code> &mdash; the ISM byte. <b>Column 0 of a row is the animation table this page renders</b>,
        and it is the only column that ever holds one (checked over all 32&times;3&times;4 longwords). Reversing
        that is the whole binding: <span id="boxSlotLine"></span>.</li>
      <li><span class="ev meas">MEASURED</span> <b>What the four columns are &mdash; and why the badges say
        <span class="col c0">movement</span> <span class="col c1">reactions</span>
        <span class="col c2">specials</span> <span class="col c3">normals</span> rather than "c0..c3".</b>
        The loader at <code>0x02FC4A</code> caches the four longwords into the player struct
        <b>out of order</b> &mdash; column 0&rarr;<code>+0x2B0</code>, column 1&rarr;<code>+0x2B8</code>,
        column 2&rarr;<code>+0x2B4</code>, column 3&rarr;<code>+0x2BC</code> &mdash; and each cached pointer has
        its own call stub, so each column can be identified by <i>who calls it</i>.
        <b>Column 1</b> is 48 entries for 30 of 32 CHAR_IDs with <b>zero</b> attacking frames in 5,415, 38 of its 43
        call sites sit in the shared <code>+0x54</code> reel/knockdown state machine, and it is the only column ever
        read off the <i>opponent's</i> struct (<code>0x02FC36</code>) through a CHAR_ID&times;CHAR_ID pair table:
        a reaction bank. <b>Column 3</b> is the only column with per-animation cancel windows &mdash; one attribute
        entry per animation, exact for 28 of 32 CHAR_IDs &mdash; and the ROM's own developer overlay prints those
        two bytes under the literal ASCII label <code>CANCEL</code> (<code>0x01C992</code>): the normals grid.
        <b>Column 2</b> has 1,220 of its 1,223 call sites inside per-CHAR_ID code, varies 39&ndash;120 entries with
        the character, and is the column the projectile is thrown out of (<code>0x034D58</code>): the specials.
        Full derivation in the wiki tiddler <i>SFA3 &mdash; Which Animation Column Is Which</i>.
        &ldquo;CANCEL&rdquo; is the only one of these words the ROM itself contains.</li>
      <li><span class="ev rom">ROM</span> <b>The ISM row is why two roster slots can be one character &mdash; and
        it selects the box variant too.</b> <code>0x02AD52</code> picks the box <i>variant</i> (0/4/8) from the
        <i>same</i> <code>+0x132</code> byte that picks the header row, in the same A/X/V order. Slots <b>5</b> and
        <b>8</b> are the X-ism column 0 of CHAR_ID 4 (Chun-Li) and CHAR_ID 6 (Sodom) &mdash; which is why a human
        looking only at sprites answered "Chun-Li" and "Sodom" twice each. And CHAR_ID 4 is the <b>only</b> CHAR_ID
        in the ROM whose box anchor is variant-specific (<code>0x10846E</code> for X against <code>0x108464</code>
        for A and V), so slot 5 is drawn with variant 4: the one place this distinction is visible is the one place
        it is made.</li>
      <li><span class="ev meas">MEASURED</span> <b>Three independent things agree that the index is a CHAR_ID.</b>
        (1) Its CHAR_ID column agrees with the <code>0x32C094</code> body-palette table, whose rows were confirmed
        against <code>capcomcolors-sfa3.json</code>'s independently located palette blocks:
        <span id="charIdConfirmLine"></span>. (2) Read through that, the binding reproduces the committed human
        roster answers at <b>every one of the 22</b> slots where both exist, with <b>zero</b> disagreements &mdash;
        including the two that only look like disagreements ("Akuma"/"Gouki (Akuma)", "Edmond Honda"/"E. Honda").
        (3) The graphics page it implies &mdash; <code>bank_table[CHAR_ID]</code>, a table this repo already declares
        as per-CHAR_ID &mdash; matches the page picked <i>by eye</i> in an earlier session for <b>22 of the 24</b>
        bound slots, and the two that differ are precisely the two slots nobody was ever able to identify
        visually (13 and 26).</li>
      <li><span class="ev open">DEAD END</span> <b>A second table, right 30 times out of 32.</b>
        <code>0x0AA644</code> (code view, PC-relative) is also 32 longwords of animation-table addresses, indexed by
        a byte that <code>0x0A75B4</code> feeds straight into the per-CHAR_ID tile-bank lookup &mdash; so it too is
        CHAR_ID-indexed, and the binding was built on it first. It agrees with the header table's A-ism column 0 for
        30 of 32 CHAR_IDs and is wrong for the other two in the way that costs most: it sends CHAR_ID 19 and CHAR_ID
        21 to Ryu's table, silently losing slot 23 (Balrog) and mis-assigning Gen's alternate. Kept in
        <code>--check</code> with the disagreement pinned, because a table that is right 30 times out of 32 is
        exactly the kind a spot check blesses.</li>
      <li><span class="ev rom">ROM</span> <b>Rectangles are drawn: <span id="boxGeomLine"></span>.</b>
        Geometry is resolved in Python at build time, never in the browser: <span id="boxSetLine"></span>.
        The convention is taken from a <i>working</i> renderer, not assumed &mdash;
        <a href="../../reference/fbneo-rr/fbneo-training-mode/hitboxes/cps2-hitboxes.lua" target="_blank">cps2-hitboxes.lua</a>'s
        sfa3 profile declares no <code>box</code> overrides, so the four signed words are
        <code>(val_x, val_y, rad_x, rad_y)</code> at <code>+0/+2/+4/+6</code>, read as words with
        <code>radscale = 1</code>: a <b>centre and two radii</b>, not a corner and a size. Its
        <code>define_box</code> then does <code>val_y</code> <b>negated</b> (game Y grows up from the feet; this
        page's Y grows down from the same origin) and flip as <code>val_x * flip_x</code> &mdash; a reflection of
        the centre about the origin, radii untouched, which is the reflection this page's <code>screenX()</code>
        already applies to a sprite piece.</li>
      <li><span class="ev meas">MEASURED</span> <b>The convention is checked, and the check can fail.</b>
        A push box is the character's own body, so it must sit inside the pixels the frame actually draws.
        Over every frame that has one: <span id="boxConvLine"></span>. Flipping the Y sign in
        <code>cps2/anim.py</code>'s <code>frame_boxes()</code> collapses the first number and the build refuses to
        write the page &mdash; which is the only reason the first number means anything.</li>
      <li><span class="ev open">OPEN</span> <b>3 of the 27 slots still draw nothing</b>, and each says which and why
        on its own line under the transport: <span id="boxUnboundLine"></span>. Column 0 of no CHAR_ID's header, in
        any of its three ISM rows, is one of those three tables &mdash; nobody has a committed answer for them
        either, and all three are the tables whose frame chains run off the end of the ROM most often. Their
        addresses came from a heuristic scan, not from a CHAR_ID-indexed structure, and it is entirely possible they
        are not character animation tables at all. No name is guessed for them and no box is drawn.</li>
      <li><span class="ev open">OPEN</span> <b>a3 wiki cross-check: <span id="wikiLine"></span>.</b>
        <code>~/dev/anita/a3</code> publishes per-move <code>startup</code>/<code>active</code>/<code>adv_block</code>/etc.
        for 1,924 moves across 37 characters (9 are Alpha&nbsp;3 Upper/MAX console-only and do not exist in this
        arcade ROM &mdash; docs/sfa3/source-reconciliation.md). The character half of that match is now closed by the
        binding above; the <b>move</b> half is not. Nothing maps an animation-table INDEX to a named move, so 0 moves
        are matched and the number stays reported rather than omitted.</li>
    </ul>
  </div>

</main>
<script>
"use strict";
const DATA = __DATA_JSON__;

/* ---- flatten tables into one animation list ---- */
const ANIMS = [];
for (const t of DATA.tables) {
  for (const e of t.entries) {
    ANIMS.push({
      label: "#" + String(e.i).padStart(2, "0") +
        "  ·  0x" + e.addr.toString(16).toUpperCase() + "  ·  " + e.frames.length + "f" +
        (e.summary.hasAttack ? "  ⚔" : ""),
      character: t.character, paletteIds: t.paletteIds, table: t.addr, page: t.page, tier: t.pageTier,
      column: t.column, columnLabel: t.columnLabel, columnLabelLong: t.columnLabelLong,
      slot: t.slot, charId: t.charId, romName: t.romName, boxHow: t.boxHow, boxNote: t.boxNote,
      isms: t.isms, boxVariant: t.boxVariant,
      decodeError: !!e.decodeError,
      index: e.i, addr: e.addr, frames: e.frames, summary: e.summary
    });
  }
}

/* ---- hitbox id colours -- reference/fbneo-rr/fbneo-training-mode/hitboxes/
   cps2-hitboxes.lua's box-type palette, sfa3 block (vulnerability/attack) ---- */
const ID_COLOR = { atk: "#ff5555", vuln: "#8888ff", push: "#55dd55", none: "#78708a" };
/* Every rectangle drawn below is a [role, cx, cy, rx, ry] tuple resolved in
   Python -- CENTRE and RADII, cy already flipped into this page's Y-down
   world. Nothing here turns a box id into geometry; see cps2/anim.py's
   BOX_CONVENTION for where the convention came from. */
const BOX_SETS = DATA.boxSets;
function fmtTicks(v, hold) {
  if (v == null) return "&ndash;";
  return String(v) + (hold ? "+hold" : "");
}

/* ---- tile blob ---- */
/* ---- tile atlas ----
   The tiles arrive as ONE indexed PNG rather than base64-packed nibbles:
   2.76x smaller on this page's 40,768 tiles (2.5MB vs 6.9MB), because zlib
   compresses sprite data and base64 does not.

   Decoding it means drawing into a canvas and reading the pixels back, which
   is async -- hence boot() below. The palette is index i -> (17i,17i,17i), so
   the index is recovered as round(red / 17); the PNG carries no gAMA/sRGB
   chunk, so nothing colour-manages the samples on the way in. A data: URI is
   same-origin, so getImageData does not throw the way it would on a file://
   image loaded from disk. */
let ATLAS = null;                          /* Uint8Array of palette indices */
const ATLAS_INDEX = DATA.atlasIndex;
const TILE_SLOT = new Map(ATLAS_INDEX.tiles.map((t, i) => [t, i]));

function tilePixel(absTile, x, y) {
  const slot = TILE_SLOT.get(absTile);
  if (slot === undefined || ATLAS === null) return -1;   /* not bundled */
  const tx = (slot % ATLAS_INDEX.cols) * 16;
  const ty = ((slot / ATLAS_INDEX.cols) | 0) * 16;
  return ATLAS[(ty + y) * ATLAS_INDEX.width + (tx + x)];
}

function decodeAtlas(done) {
  const img = new Image();
  img.onload = () => {
    const c = document.createElement("canvas");
    c.width = ATLAS_INDEX.width; c.height = ATLAS_INDEX.height;
    const cx = c.getContext("2d", { willReadFrequently: true, colorSpace: "srgb" });
    cx.drawImage(img, 0, 0);
    let rgba;
    try {
      rgba = cx.getImageData(0, 0, ATLAS_INDEX.width, ATLAS_INDEX.height).data;
    } catch (e) {
      done("the tile atlas canvas is tainted -- getImageData threw: " + e.message);
      return;
    }
    const n = ATLAS_INDEX.width * ATLAS_INDEX.height;
    ATLAS = new Uint8Array(n);
    for (let i = 0; i < n; i++) ATLAS[i] = Math.round(rgba[i * 4] / 17);
    /* Prove the decode before drawing with it -- the in-browser counterpart
       of cps2.gfx.pixel_nibbles_selfcheck(). Probe values were baked in at
       build time from the same tiles. */
    const bad = (ATLAS_INDEX.probes || []).filter(
      pr => tilePixel(pr.tile, pr.x, pr.y) !== pr.value);
    done(bad.length ? "atlas selfcheck FAILED on " + bad.length + " of " +
         ATLAS_INDEX.probes.length + " probe pixels -- colours below are not trustworthy"
         : null);
  };
  img.onerror = () => done("the tile atlas image failed to decode");
  img.src = "data:image/png;base64," + DATA.atlasPng;
}
function tileAt(n, dx, dy) { return (n & ~0x0F) + (dy << 4) + ((n + dx) & 0x0F); }

/* ---- palettes ---- */
function palRGB(hexstr) {
  const out = new Array(16);
  for (let i = 0; i < 16; i++) {
    out[i] = [parseInt(hexstr[i * 3], 16) * 17, parseInt(hexstr[i * 3 + 1], 16) * 17, parseInt(hexstr[i * 3 + 2], 16) * 17];
  }
  return out;
}

/* ---- stats header ---- */
(function () {
  const s = DATA.stats;
  const row = document.getElementById("statsRow");
  const items = [
    ["tables", s.tables], ["animations", s.anims], ["frames", s.frames],
    ["pieces", s.pieces], ["distinct tiles bundled", s.tiles],
    ["pieces with nonzero ctrl", s.ctrlNonzero + " (" + s.ctrlPct + "%)"],
    ["frames with attack id", s.framesWithAtkId], ["frames with vuln id", s.framesWithVulnId],
    ["anims with an attack frame", s.animsWithAtkFrame + " / " + s.anims],
    ["slots bound to a CHAR_ID", s.boxSlotsBound + " / " + (s.boxSlotsBound + s.boxSlotsUnbound)],
    ["box geometry resolved", s.boxGeomResolvedAnims + " / " + s.anims],
    ["frames with rectangles", s.boxFrames],
    ["wiki moves matched", s.wikiMatched + " / " + s.wikiMovesTotal],
  ];
  row.innerHTML = items.map(([k, v]) => '<span class="stat">' + k + ' <b>' + v + '</b></span>').join("");
  document.getElementById("nTables").textContent = s.tables;
  document.getElementById("nPals").textContent = DATA.palettes.length;
  document.getElementById("ctrlPct").textContent = s.ctrlPct + "%";
  const tickMs = (1000 / DATA.tickHz).toFixed(2);
  document.querySelectorAll("[data-tickinfo]").forEach(e => e.textContent = tickMs + " ms/tick assumed (" + DATA.tickHz + " Hz)");
  document.querySelectorAll("[data-tickinfo2]").forEach(e => e.textContent = DATA.tickHz + " Hz → " + tickMs + " ms/tick");
  document.getElementById("idFramesLine").textContent =
    s.framesWithAtkId + " of " + s.frames + " frames carry a nonzero attack id, " +
    s.framesWithVulnId + " of " + s.frames + " carry a nonzero vulnerability id.";
  document.getElementById("atkAnimsLine").textContent =
    s.animsWithAtkFrame + " of " + s.anims + " animations on this page carry at least one attack frame " +
    "(the rest are movement/idle-shaped: attack id is 0 throughout).";
  document.getElementById("boxGeomLine").textContent =
    s.boxGeomResolvedAnims + " of " + s.anims + " animations have resolved rectangles, over " +
    s.boxFrames + " of " + s.frames + " frames";
  document.getElementById("boxSlotLine").textContent =
    s.boxSlotsBound + " of " + (s.boxSlotsBound + s.boxSlotsUnbound) + " animation-table slots bind to a " +
    "CHAR_ID \u2014 " + s.boxSlotsUnique + " named by exactly one CHAR_ID, " + s.boxSlotsIsm +
    " reached only through a non-A ISM row (and drawn with that row's box variant), " + s.boxSlotsShared +
    " sharing a table with alias CHAR_IDs and tie-broken by the committed human answer";
  document.getElementById("charIdConfirmLine").textContent =
    s.charIdConfirmed + " of 32 CHAR_ID rows land exactly on an independently located palette block base + 2" +
    (s.charIdConfirmed < 32 ? "; the remaining " + (32 - s.charIdConfirmed) +
      " sits at the one block stride the colour reference never placed, so it is confirmed by position only" : "");
  document.getElementById("boxSetLine").textContent =
    s.boxSets + " distinct box sets stand behind those " + s.boxFrames + " frames";
  document.getElementById("boxConvLine").textContent =
    s.boxConv.agree + " of " + s.boxConv.frames + " push boxes fall inside the sprite under the adopted sign, " +
    "against " + s.boxConv.flipped + " under the opposite one";
  document.getElementById("boxUnboundLine").textContent = s.boxUnboundSlots.join(", ");
  document.getElementById("wikiLine").textContent =
    s.wikiMatched + " of " + s.wikiMovesTotal + " published moves matched (" + s.wikiCharsArcade +
    " of " + s.wikiCharsTotal + " wiki characters exist in this arcade ROM).";
})();

/* ---- viz state ---- */
const VIZ = { anim: 0, frame: 0, flip: false, pal: 0, playing: true, timer: null, showBoxes: true, loop: true, fit: false, zoom: 3, sort: 0, speed: 1 };

/* ---- playback rate ----
   1x is the ROM's own timing: each frame's +0x00 duration byte, in ticks, at
   DATA.tickHz. It is the DEFAULT and it is labelled, because the only reason
   this page is worth anything is that its timings are read rather than
   invented -- a reader must never take a sped-up view for the real rate.

   MIN_FRAME_MS is a real floor, not a formality: setTimeout cannot be trusted
   below a few ms. It used to be 16, which silently CAPPED the rate -- a
   1-tick frame is 16.8 ms, so anything past ~1x stopped getting faster while
   the control still claimed it had. At 4 ms the fastest option offered below
   (4x -> 4.19 ms for a 1-tick frame) still clears it, so no option here lies.
   Anything faster would have to say so. */
const MIN_FRAME_MS = 4;
const SPEEDS = [
  [0.25, "0.25× slow"], [0.5, "0.5× slow"],
  [1, "1× game speed"], [2, "2× fast"], [4, "4× fast"],
];
const canvas = document.querySelector("[data-canvas]"), ctx = canvas.getContext("2d");
const selEl = document.querySelector("[data-anim]"), slider = document.querySelector("[data-slider]");
const fno = document.querySelector("[data-fno]"), rows = document.querySelector("[data-rows]");
const flipBtn = document.querySelector("[data-flip]"), playBtn = document.querySelector("[data-play]");
const loopBtn = document.querySelector("[data-loop]");
const fitBtn = document.querySelector("[data-fit]");
fitBtn.onclick = () => {
  VIZ.fit = !VIZ.fit;
  fitBtn.textContent = VIZ.fit ? "size: fit panel" : "size: fixed 3\u00d7";
  fitBtn.classList.toggle("on", VIZ.fit);
  draw();
};
const framebar = document.querySelector("[data-framebar]"), warnEl = document.querySelector("[data-warn]");
const pageStat = document.querySelector("[data-page]");
const boxesBtn = document.querySelector("[data-boxes]"), idstrip = document.querySelector("[data-idstrip]");
const framedataEl = document.querySelector("[data-framedata]");

/* ---- portrait roster: pick a character, their animations unfurl ----

   Grouped by CHARACTER, not by table address. The character comes from the
   committed human answers (games/sfa3/sources/human-char-id.json); a table
   nobody has identified is grouped under its address, never under a guess.

   The <select> is kept in the DOM as the accessible control and stays in
   sync -- the portraits drive it rather than replace it, so keyboard and
   screen-reader users get the same list. */
const rosterEl = document.querySelector("[data-roster]");
const rosterNote = document.querySelector("[data-rosternote]");
const esc = t => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");

const GROUPS = [];
(function group() {
  const by = new Map();
  ANIMS.forEach((a, i) => {
    const key = a.character || ("table 0x" + a.table.toString(16).toUpperCase());
    if (!by.has(key)) by.set(key, { name: key, named: !!a.character, idxs: [], paletteIds: a.paletteIds || [] });
    by.get(key).idxs.push(i);
  });
  GROUPS.push(...by.values());
})();

selEl.innerHTML = GROUPS.map(g =>
  '<optgroup label="' + esc(g.name) + '  (' + g.idxs.length + ')">' +
  g.idxs.map(i => '<option value="' + i + '">' + esc(ANIMS[i].label) + '</option>').join("") +
  '</optgroup>').join("");

rosterEl.innerHTML = GROUPS.map((g, gi) => {
  const art = DATA.portraits[g.name];
  const face = art
    ? '<img src="data:image/gif;base64,' + art + '" alt="' + esc(g.name) + '">'
    : '<div class="noart">no portrait</div>';
  return '<div class="pcard" data-g="' + gi + '">' + face +
         '<div class="nm">' + esc(g.name) + '</div>' +
         '<div class="ct">' + g.idxs.length + ' anims</div></div>';
}).join("");

const withArt = GROUPS.filter(g => DATA.portraits[g.name]).length;
rosterNote.innerHTML = GROUPS.length + " character" + (GROUPS.length === 1 ? "" : "s") +
  " in this page's " + DATA.tables.length + " decoded tables. Names come from the committed " +
  "human answers, never a guess. " + withArt + " portrait" + (withArt === 1 ? "" : "s") +
  " are SITE ART from the capcomcolors mirror, not ROM-decoded \u2014 nothing here " +
  "decodes SFA3's portrait tiles.";

/* The unfurl panel lives directly under the roster and is rebuilt on select. */
const unfurl = document.createElement("div");
unfurl.className = "unfurl";
unfurl.style.display = "none";
rosterNote.after(unfurl);

const SORTS = [
  { key: "rom",     label: "ROM order",  fn: (a, b) => a - b },
  { key: "frames",  label: "frames \u2193",
    fn: (a, b) => ANIMS[b].frames.length - ANIMS[a].frames.length || a - b },
  { key: "framesa", label: "frames \u2191",
    fn: (a, b) => ANIMS[a].frames.length - ANIMS[b].frames.length || a - b },
  { key: "attack",  label: "attacks first",
    fn: (a, b) => (ANIMS[b].summary.hasAttack ? 1 : 0) - (ANIMS[a].summary.hasAttack ? 1 : 0) || a - b },
];

/* One ordering, used by BOTH the chip list and the anim stepper -- if they
   disagreed, "next" would jump somewhere other than the next chip shown. */
function orderedIdxs(g) {
  return g.idxs.slice().sort(SORTS[VIZ.sort].fn);
}

/* `select` = "this is a user picking a CHARACTER, so move the canvas to that
   character's first animation".

   IT MUST BE A PARAMETER, not unconditional. setAnim() calls syncRoster(),
   which calls openGroup() whenever the group changed -- an openGroup that
   always selected would recurse through that path. The two callers that must
   NOT select are syncRoster (the animation is already chosen; only the panel
   is catching up) and the sort buttons (re-sorting a list is not a request to
   watch something else).

   THE BUG THIS FIXES. openGroup used to rebuild the chip list and set
   `VIZ.pal` to the new character's palette without ever calling setAnim or
   draw. Clicking a portrait therefore left the PREVIOUS character's animation
   on the canvas and repainted it, on the next playback tick, in the NEW
   character's colours -- which is why "the sprite doesn't change" and "the
   wrong palette is applied" were reported as two bugs. They were one omission.

   Setting `unfurl.dataset.g` HERE rather than in syncRoster is part of the
   same fix: renderPalettes() reads that attribute to decide whose swatches to
   show, so on a portrait click it used to render the OLD group's palette
   strip next to the NEW group's chips. */
function openGroup(gi, select) {
  const g = GROUPS[gi];
  document.querySelectorAll(".pcard").forEach(el =>
    el.classList.toggle("sel", Number(el.dataset.g) === gi));
  unfurl.style.display = "";
  unfurl.innerHTML =
    '<div class="uh">' + esc(g.name) + " \u00b7 " + g.idxs.length +
    " animations \u00b7 table 0x" + ANIMS[g.idxs[0]].table.toString(16).toUpperCase() +
    ' \u00b7 page 0x' + ANIMS[g.idxs[0]].page.toString(16).toUpperCase().padStart(5, "0") +
    ' (' + esc(ANIMS[g.idxs[0]].tier || "?") + ')' +
    (function () {
      /* Four animation tables per character, from the animation-set header at
         0x0DD412. Each is named for WHAT IT IS, not "column N": the four are
         movement (+0x2B0), reactions (+0x2B8), specials (+0x2B4) and normals
         (+0x2BC), established structurally -- see the wiki tiddler "SFA3 --
         Which Animation Column Is Which". The loader at 0x02FC4A writes them
         into the player struct out of order, so the column number and the
         struct offset do NOT run in step; the label is the reliable name. */
      const seen = new Map(), lbl = new Map(), lng = new Map();
      g.idxs.forEach(i => {
        const a = ANIMS[i];
        seen.set(a.column, (seen.get(a.column) || 0) + 1);
        lbl.set(a.column, a.columnLabel); lng.set(a.column, a.columnLabelLong);
      });
      return " &middot; " + [...seen.entries()].sort((a, b) => a[0] - b[0]).map(
        ([c, n]) => '<span class="col c' + c + '" title="' +
          esc((lng.get(c) || "?") + " — header column " + c) + '">' +
          esc(lbl.get(c) || ("c" + c)) + "</span> " + n).join("  ");
    })() +
    (ANIMS[g.idxs[0]].charId != null
      ? ' \u00b7 CHAR_ID ' + ANIMS[g.idxs[0]].charId +
        ' (' + (ANIMS[g.idxs[0]].isms || []).join("/") + '-ism)' +
        (ANIMS[g.idxs[0]].romName
          ? ' \u00b7 ROM palette name "' + esc(ANIMS[g.idxs[0]].romName) + '"' : "")
      : ' \u00b7 no CHAR_ID binding \u2014 no hitboxes') +
    '<span class="sorts">sort: ' + SORTS.map((so, k) =>
      '<button class="sortb' + (k === VIZ.sort ? " on" : "") + '" data-s="' + k + '">' +
      so.label + "</button>").join("") + "</span></div>" +
    '<div class="alist">' + orderedIdxs(g).map(i => {
      const a = ANIMS[i];
      /* An empty preview has two different causes and they must not look the
         same: the frame chain ran off the end of the ROM (decodeError, 155 of
         1,944 entries, all in tables nobody has identified), or it decoded
         cleanly and genuinely draws nothing (4 entries). Saying "blank" for
         both would hide a decode failure behind a plausible-looking gap. */
      const bad = a.decodeError ? ' bad' : (firstDrawableFrame(a) ? '' : ' empty');
      return '<div class="achip' + bad + '" data-a="' + i + '">' +
        '<canvas class="apv" data-pv="' + i + '" width="48" height="48"></canvas>' +
        '<span class="al"><span class="col c' + a.column + '" title="' +
        esc((a.columnLabelLong || "?") + " — header column " + a.column) + '">' +
        esc(a.columnLabel || ("c" + a.column)) + '</span> #' +
        String(a.index).padStart(2, "0") + "<br>" +
        (a.decodeError ? '<span class="bad">decode\u2717</span>'
                       : a.frames.length + "f") +
        (a.summary.hasAttack ? ' <span class="atk">\u2694</span>' : "") +
        "</span></div>";
    }).join("") + "</div>";
  unfurl.querySelectorAll(".achip").forEach(chip => {
    chip.onclick = () => setAnim(Number(chip.dataset.a));
  });
  unfurl.querySelectorAll(".sortb").forEach(b => {
    b.onclick = () => { VIZ.sort = Number(b.dataset.s); openGroup(gi, false); };
  });
  unfurl.dataset.g = String(gi);           /* before renderPalettes reads it */
  markChip();
  /* Their own colours, by default -- and ONLY on a group change, which is why
     this reset lives here and not in setAnim(): a palette the reader picked by
     hand must survive stepping through that character's animations. */
  const ids = g.paletteIds || [];
  if (ids.length) VIZ.pal = ids[0];
  renderPalettes();
  renderPreviews();
  if (select) {
    const list = orderedIdxs(g);
    if (list.length) setAnim(list[0]);
  }
}

function markChip() {
  unfurl.querySelectorAll(".achip").forEach(c => {
    const on = Number(c.dataset.a) === VIZ.anim;
    c.classList.toggle("sel", on);
    /* Keep the highlighted chip visible WITHOUT scrollIntoView, which scrolls
       every scrollable ancestor including the document -- nudging a chip
       inside .alist dragged the whole page to the bottom on the first click.
       Scroll only the list, by hand. */
    if (on) keepChipVisible(c);
  });
}

function keepChipVisible(chip) {
  const list = chip.parentElement;
  if (!list || list.scrollHeight <= list.clientHeight) return;
  const top = chip.offsetTop - list.offsetTop;
  const bottom = top + chip.offsetHeight;
  if (top < list.scrollTop) list.scrollTop = top;
  else if (bottom > list.scrollTop + list.clientHeight) {
    list.scrollTop = bottom - list.clientHeight;
  }
}

/* ---- chip previews ----
   One small canvas per animation, showing its first frame that actually has
   pieces. Drawn from the same atlas and the same palette as the main view, so
   a preview never shows colours the big render would not. */
function firstDrawableFrame(anim) {
  return anim.frames.find(f => f.pieces && f.pieces.length) || null;
}

function drawPreview(cv, anim, pal) {
  const frame = firstDrawableFrame(anim);
  const cx = cv.getContext("2d");
  cx.clearRect(0, 0, cv.width, cv.height);
  if (!frame) return;
  const [bx0, by0, bx1, by1] = animBounds(anim);
  const w = Math.max(1, Math.round(bx1 - bx0)), h = Math.max(1, Math.round(by1 - by0));
  const off = document.createElement("canvas");
  off.width = w; off.height = h;
  const ox = off.getContext("2d");
  const img = ox.createImageData(w, h);
  for (const [tile, size, x, y] of frame.pieces) {
    const [pw, ph] = pieceWH(size);
    const sx = screenX(x, pw, VIZ.flip);
    for (let dy = 0; dy < ph; dy++) for (let dx = 0; dx < pw; dx++) {
      const abs = anim.page | tileAt(tile, dx, dy);
      const cellDX = VIZ.flip ? (pw - 1 - dx) : dx;
      const baseX = Math.round(sx + cellDX * 16 - bx0), baseY = Math.round(y + dy * 16 - by0);
      for (let py = 0; py < 16; py++) for (let px = 0; px < 16; px++) {
        const v = tilePixel(abs, VIZ.flip ? (15 - px) : px, py);
        if (v <= 0) continue;
        const dxp = baseX + px, dyp = baseY + py;
        if (dxp < 0 || dyp < 0 || dxp >= w || dyp >= h) continue;
        const c = pal[v], o = (dyp * w + dxp) * 4;
        img.data[o] = c[0]; img.data[o+1] = c[1]; img.data[o+2] = c[2]; img.data[o+3] = 255;
      }
    }
  }
  ox.putImageData(img, 0, 0);
  /* Fit inside the chip, never upscale past 1:1 -- a 32px sprite blown up to
     48 looks like a different character's art. */
  const k = Math.min(cv.width / w, cv.height / h, 1);
  cx.imageSmoothingEnabled = false;
  cx.drawImage(off, 0, 0, w, h,
    (cv.width - w * k) / 2, (cv.height - h * k) / 2, w * k, h * k);
}

function renderPreviews() {
  const pal = palRGB(DATA.palettes[VIZ.pal][2]);
  if (!pal) return;
  unfurl.querySelectorAll(".apv").forEach(cv => {
    drawPreview(cv, ANIMS[Number(cv.dataset.pv)], pal);
  });
}

rosterEl.querySelectorAll(".pcard").forEach(card => {
  card.onclick = () => openGroup(Number(card.dataset.g), true);
});
/* ---- palettes ----
   No dropdown. Picking a character auto-loads that character's own palette;
   their six ISM/button variants sit under the sprite as swatches, and every
   other palette in the ROM -- stages and UI included -- is one click away in
   a filtered panel. Auto-selecting is a CONVENIENCE, never a claim: which
   palette the game actually uses per piece is runtime state this repo cannot
   derive, so the choice stays the user's. */
const palStrip = document.querySelector("[data-palstrip]");
const palPanel = document.querySelector("[data-palpanel]");
const palList = document.querySelector("[data-pallist]");
const palFilter = document.querySelector("[data-palfilter]");
const palMoreBtn = document.querySelector("[data-palmore]");

function swatchHTML(i, wide) {
  const p = DATA.palettes[i];
  const cells = [];
  for (let k = 1; k < 16; k++) {           /* index 0 is the counter word */
    cells.push('<i style="background:#' +
      p[2][k*3] + p[2][k*3] + p[2][k*3+1] + p[2][k*3+1] + p[2][k*3+2] + p[2][k*3+2] + '"></i>');
  }
  return '<div class="pchip' + (i === VIZ.pal ? " sel" : "") + '" data-p="' + i + '">' +
    '<div class="sw"' + (wide ? ' style="width:138px"' : "") + '>' + cells.join("") + '</div>' +
    '<div class="pl" title="' + esc(p[0]) + '">' + esc(p[0]) + "</div></div>";
}

function bindChips(root) {
  root.querySelectorAll(".pchip").forEach(c => {
    c.onclick = () => {
      VIZ.pal = Number(c.dataset.p);
      renderPalettes(); renderPreviews(); draw();
    };
  });
}

/* The six ISM/button variants belonging to whoever is selected. Resolved in
   Python at build time -- the two naming systems ("E. Honda" vs "Edmond
   Honda", "Ken" vs "Ken Masters") do not match by prefix, and the build now
   fails rather than let a character silently show someone else's colours. */
function paletteIdsFor(gi) {
  const g = GROUPS[gi];
  return (g && g.paletteIds) ? g.paletteIds : [];
}

function renderPalettes() {
  const g = GROUPS[Number(unfurl.dataset.g || 0)];
  let ids = paletteIdsFor(Number(unfurl.dataset.g || 0));
  /* An unidentified table has no character palette to offer -- show whatever
     is currently selected rather than somebody else's colours. */
  if (!ids.length) ids = [VIZ.pal];
  palStrip.innerHTML = ids.map(i => swatchHTML(i)).join("");
  bindChips(palStrip);
  if (!palPanel.hidden) renderPalList();
}

function renderPalList() {
  const q = palFilter.value.trim().toLowerCase();
  const hits = [];
  for (let i = 0; i < DATA.palettes.length && hits.length < 300; i++) {
    if (!q || DATA.palettes[i][0].toLowerCase().includes(q)) hits.push(i);
  }
  palList.innerHTML = hits.map(i => swatchHTML(i, true)).join("") ||
    '<div class="pl">nothing matches</div>';
  bindChips(palList);
}

/* Step within the SELECTED CHARACTER's animations and wrap, rather than
   running off into the next character's table -- the roster is the unit the
   reader is working in. */
function stepAnim(delta) {
  const g = GROUPS[Number(unfurl.dataset.g || 0)];
  const list = (g && g.idxs.length) ? orderedIdxs(g) : ANIMS.map((_, i) => i);
  const at = list.indexOf(VIZ.anim);
  const next = list[((at < 0 ? 0 : at + delta) % list.length + list.length) % list.length];
  setAnim(next);
}
document.querySelector("[data-nextanim]").onclick = () => stepAnim(1);
document.querySelector("[data-prevanim]").onclick = () => stepAnim(-1);

palMoreBtn.onclick = () => {
  palPanel.hidden = !palPanel.hidden;
  palMoreBtn.classList.toggle("on", !palPanel.hidden);
  if (!palPanel.hidden) { renderPalList(); palFilter.focus(); }
};
palFilter.addEventListener("input", renderPalList);

function pieceWH(size) { return [(size & 0x0F) + 1, (size >> 4) + 1]; }
function screenX(x, w, flip) { return flip ? -(x + w * 16) : x; }

function draw() {
  const anim = ANIMS[VIZ.anim];
  /* 155 of 1,944 entries decode to ZERO frames -- their chain ran off the end
     of the ROM. Reading frames[0] on one of those threw, and the throw
     happened inside setAnim BEFORE it started playback, which is why some
     animations "sometimes don't play by default": they had already crashed
     the selection. Say what happened and stop, do not render a blank canvas
     and do not take the transport down with it. */
  const frame = anim.frames[VIZ.frame];
  if (!frame) {
    stopPlay();
    framebar.innerHTML = anim.decodeError
      ? "this animation's frame chain runs past the end of the ROM &mdash; " +
        "<b>decode failed</b>, 0 frames. Nothing to draw, and that is a finding, not a gap."
      : "this animation decoded cleanly but carries <b>no frames</b>.";
    warnEl.style.display = "none";
    const c2 = canvas.getContext("2d");
    canvas.width = canvas.width;   /* clear */
    return;
  }
  const pal = palRGB(DATA.palettes[VIZ.pal][2]);

  /* WORLD BOUNDS ARE PER-ANIMATION, NOT PER-FRAME.
     They used to be recomputed from the current frame's pieces alone, so both
     the origin and the scale moved every frame: the character re-centred and
     re-sized continuously, different animations of the same character came out
     at different sizes, and -- worst -- real motion was cancelled out, because
     a sprite that rises 40px was re-centred back into the middle of the canvas.
     Taking the union over every frame of the animation, and always including
     the character's own origin (0,0), keeps the anchor fixed so a jump rises
     and a crouch drops. */
  const [x0, y0, x1, y1] = animBounds(anim);
  const worldW = Math.max(32, x1 - x0), worldH = Math.max(32, y1 - y0);
  const pad = 20;
  const box = canvas.parentElement;
  const cssW = Math.max(220, box.clientWidth - 20);
  /* Fixed zoom by default so a sprite is the same size everywhere and two
     characters can be compared; `fit` scales each animation to the panel. */
  let S = VIZ.fit ? (cssW - pad * 2) / worldW : VIZ.zoom;
  let cssH = worldH * S + pad * 2;
  const maxH = 480;
  if (cssH > maxH) { S = (maxH - pad * 2) / worldH; cssH = maxH; }
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = Math.round(cssW * dpr); canvas.height = Math.round(cssH * dpr);
  canvas.style.width = "100%"; canvas.style.height = "auto";
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const css = (n, fb) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || fb;
  const cSurface = css("--surface", "#160f20"), cGrid = css("--grid", "#241b33") || "#333",
    cFaint = css("--faint", "#888"), cAccent = css("--accent", "#ec2a8f");

  ctx.fillStyle = cSurface; ctx.fillRect(0, 0, cssW, cssH);
  const offX = pad + (cssW - pad * 2 - worldW * S) / 2;
  const X = wx => offX + (wx - x0) * S, Y = wy => pad + (wy - y0) * S;

  ctx.strokeStyle = cGrid; ctx.lineWidth = 1; ctx.beginPath();
  for (let gx = Math.ceil(x0 / 16) * 16; gx <= x1; gx += 16) { ctx.moveTo(X(gx), Y(y0)); ctx.lineTo(X(gx), Y(y1)); }
  for (let gy = Math.ceil(y0 / 16) * 16; gy <= y1; gy += 16) { ctx.moveTo(X(x0), Y(gy)); ctx.lineTo(X(x1), Y(gy)); }
  ctx.stroke();
  ctx.strokeStyle = cFaint; ctx.setLineDash([4, 4]); ctx.beginPath();
  ctx.moveTo(X(x0), Y(0)); ctx.lineTo(X(x1), Y(0));
  ctx.moveTo(X(0), Y(y0)); ctx.lineTo(X(0), Y(y1));
  ctx.stroke(); ctx.setLineDash([]);

  /* composite pieces into a 1:1 offscreen buffer, then blit once, scaled */
  const fw = Math.max(1, Math.round(worldW)), fh = Math.max(1, Math.round(worldH));
  const fc = VIZ.fc || (VIZ.fc = document.createElement("canvas"));
  fc.width = fw; fc.height = fh;
  const fx = fc.getContext("2d");
  const img = fx.createImageData(fw, fh);
  let hit = 0, tot = 0;
  for (const [tile, size, x, y, ctrl] of frame.pieces) {
    const [w, h] = pieceWH(size);
    const sx = screenX(x, w, VIZ.flip);
    for (let dy = 0; dy < h; dy++) for (let dx = 0; dx < w; dx++) {
      tot++;
      const t = tileAt(tile, dx, dy);
      const abs = anim.page | t;
      const cellDX = VIZ.flip ? (w - 1 - dx) : dx;
      const baseX = Math.round(sx + cellDX * 16 - x0), baseY = Math.round(y + dy * 16 - y0);
      for (let py = 0; py < 16; py++) for (let px = 0; px < 16; px++) {
        const srcX = VIZ.flip ? (15 - px) : px;
        const v = tilePixel(abs, srcX, py);
        if (v <= 0) continue;      /* -1 = not bundled, 0 = transparent */
        const dxp = baseX + px, dyp = baseY + py;
        if (dxp < 0 || dyp < 0 || dxp >= fw || dyp >= fh) continue;
        const c = pal[v]; const o = (dyp * fw + dxp) * 4;
        img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
      }
      if (TILE_SLOT.has(abs)) hit++;
    }
  }
  fx.putImageData(img, 0, 0);
  const sm = ctx.imageSmoothingEnabled; ctx.imageSmoothingEnabled = false;
  ctx.drawImage(fc, 0, 0, fw, fh, offX, pad, fw * S, fh * S);
  ctx.imageSmoothingEnabled = sm;

  /* ---- HITBOX RECTANGLES ----
     Drawn AFTER the sprite blit so an outline is never painted over, and as
     outlines only -- a filled box hides the pixels it is there to be compared
     against. Flip reflects the CENTRE about the object's own origin and
     leaves the radii alone, which is the same reflection screenX() applies to
     a piece, so boxes and sprite stay in one space. */
  const rects = boxesOf(frame);
  if (VIZ.showBoxes && rects) {
    ctx.lineWidth = 1;
    for (const [role, cx, cy, rx, ry] of rects) {
      const bx = VIZ.flip ? -cx : cx;
      ctx.strokeStyle = ID_COLOR[role] || ID_COLOR.none;
      ctx.strokeRect(X(bx - rx) + 0.5, Y(cy - ry) + 0.5, 2 * rx * S, 2 * ry * S);
    }
    /* A cross at each box centre: the ROM stores a centre and two radii, and
       showing only the rectangle would hide which of the four words moved. */
    ctx.setLineDash([]);
    for (const [role, cx, cy] of rects) {
      const bx = VIZ.flip ? -cx : cx;
      ctx.strokeStyle = ID_COLOR[role] || ID_COLOR.none;
      ctx.beginPath();
      ctx.moveTo(X(bx) - 3, Y(cy)); ctx.lineTo(X(bx) + 3, Y(cy));
      ctx.moveTo(X(bx), Y(cy) - 3); ctx.lineTo(X(bx), Y(cy) + 3);
      ctx.stroke();
    }
  }

  if (frame.undecoded) {
    warnEl.style.display = "";
    warnEl.innerHTML = "this frame's sprite-list header (0x" + (frame.hdr || 0).toString(16).toUpperCase() +
      ") is not one this session decoded (only 0x0006 is) &mdash; no pieces rendered for this frame. Not hidden.";
  } else if (hit < tot) {
    warnEl.style.display = "";
    warnEl.innerHTML = (tot - hit) + " of " + tot + " sub-tiles for this frame were not bundled into this page " +
      "(outside the tile set collected at build time) and are not drawn.";
  } else {
    warnEl.style.display = "none";
  }

  const durMs = (frame.dur === 255) ? "forever" : (frame.dur * (1000 / DATA.tickHz)).toFixed(0) + " ms (assumed)";
  const idBadges = VIZ.showBoxes
    ? ' &middot; <span class="idbadge" style="background:' + (frame.atk ? ID_COLOR.atk : ID_COLOR.none) +
      '">atk id ' + frame.atk + '</span>' +
      '<span class="idbadge" style="background:' + (frame.vuln ? ID_COLOR.vuln : ID_COLOR.none) +
      '">box-group id ' + frame.vuln + '</span>' +
      (rects ? '<span class="idbadge" style="background:' + ID_COLOR.push + '">' +
               rects.length + ' box' + (rects.length === 1 ? '' : 'es') + '</span>' : "")
    : "";
  framebar.innerHTML =
    "frame record <b>0x" + frame.addr.toString(16).toUpperCase() + "</b> &middot; " +
    "duration <b>" + frame.dur + "</b> ticks (" + durMs + ") &middot; " +
    "flags <b>0x" + frame.flags.toString(16).toUpperCase().padStart(2, "0") + "</b>" +
    (frame.end ? ' <span class="ev open">END</span>' : "") +
    (frame.loop != null ? ' <span class="ev rom">LOOP → 0x' + frame.loop.toString(16).toUpperCase() + '</span>' : "") +
    " &middot; sprite-list <b>0x" + frame.sl.toString(16).toUpperCase() + "</b> " +
    "(header 0x" + (frame.hdr || 0).toString(16).toUpperCase().padStart(4, "0") + ")" + idBadges;

  pageStat.innerHTML = "table <b>0x" + anim.table.toString(16).toUpperCase() + "</b> · page <b>0x" +
    anim.page.toString(16).toUpperCase() + "</b> <span class=\"ev obs\">OBSERVED</span>";

  fno.textContent = "frame " + (VIZ.frame + 1) + " / " + anim.frames.length;

  /* ---- hitbox id strip: one cell per frame, coloured by atk/vuln id ---- */
  idstrip.style.display = VIZ.showBoxes ? "flex" : "none";
  idstrip.innerHTML = anim.frames.map((f, i) => {
    const bg = f.atk ? ID_COLOR.atk : (f.vuln ? ID_COLOR.vuln : ID_COLOR.none);
    const title = "frame " + i + ": atk id " + f.atk + ", vuln id " + f.vuln + ", dur " + f.dur +
      (f.dur === 255 ? " (hold)" : " ticks");
    return '<div class="cell' + (i === VIZ.frame ? " cur" : "") + '" data-fi="' + i +
      '" style="background:' + bg + '" title="' + title + '"></div>';
  }).join("");
  idstrip.querySelectorAll("[data-fi]").forEach(el => {
    el.onclick = () => { stopPlay(); setFrame(+el.dataset.fi); };
  });

  /* ---- frame-data summary: cumulative ticks + startup/active/recovery ---- */
  if (VIZ.showBoxes) {
    const s = anim.summary;
    framedataEl.style.display = "";
    let line = "cumulative <b>" + fmtTicks(s.ticks, s.ticksHold) + "</b> ticks over " + anim.frames.length + " frames";
    if (s.hasAttack) {
      line += " &middot; startup <b>" + fmtTicks(s.startup, s.startupHold) + "</b>" +
        " · active <b>" + fmtTicks(s.active, s.activeHold) + "</b>" +
        " · recovery <b>" + fmtTicks(s.recovery, s.recoveryHold) + "</b> (ticks, derived from the attack-id span, frames " +
        s.activeSpan[0] + "–" + s.activeSpan[1] + ")";
    } else {
      line += " &middot; no attack-id frame in this animation (movement/idle-shaped)";
    }
    line += ' &middot; <span style="color:var(--faint)">"+hold" = a 0xFF frame in that span holds indefinitely; not summed as 255 ticks</span>';
    /* Say, on every animation, whether rectangles are being drawn and on what
       authority -- or, when they are not, exactly what is missing. A silent
       absence of boxes reads identically to "this frame has none". */
    line += "<br>" + (anim.charId != null
      ? 'boxes: <b>CHAR_ID ' + anim.charId + '</b> (slot ' + anim.slot +
        ', <span class="ev rom">ROM</span> header 0x0DD412, ' +
        (anim.isms || []).join("/") + '-ism row, box variant ' + anim.boxVariant +
        (anim.boxHow === "SHARED" ? ", alias tie broken by the committed human answer" : "") +
        ')' + (anim.romName ? ' &middot; ROM body-palette name <b>' + esc(anim.romName) + '</b>' : "")
      : '<span class="ev open">NO BOXES</span> ' + esc(anim.boxNote || "no CHAR_ID binding for this slot"));
    framedataEl.innerHTML = line;
  } else {
    framedataEl.style.display = "none";
  }

  rows.innerHTML = frame.pieces.map((p, i) => {
    const [tile, size, x, y, ctrl] = p;
    const [w, h] = pieceWH(size);
    return "<tr><td>" + i + "</td><td>0x" + tile.toString(16).toUpperCase() + "</td>" +
      "<td>0x" + size.toString(16).toUpperCase().padStart(2, "0") + "</td><td>" + w + "×" + h + "</td>" +
      "<td>" + x + "</td><td>" + y + "</td>" +
      '<td class="' + (ctrl ? "hot" : "") + '">0x' + ctrl.toString(16).toUpperCase().padStart(2, "0") + "</td></tr>";
  }).join("");
}

function stopPlay() {
  if (VIZ.timer) { clearTimeout(VIZ.timer); VIZ.timer = null; }
  VIZ.playing = false; playBtn.textContent = "▶ play"; playBtn.classList.remove("on");
}
function setAnim(i) {
  /* Preserve the transport across a selection change. stopPlay() clears the
     pending timer, which is necessary, but it used to leave playback off --
     so picking any animation silently paused, and with playback off the loop
     toggle had nothing to act on and read as a dead button. */
  const wasPlaying = VIZ.playing;
  stopPlay();
  VIZ.playing = wasPlaying;
  playBtn.textContent = VIZ.playing ? "\u23f8 pause" : "\u25b6 play";
  playBtn.classList.toggle("on", VIZ.playing);
  VIZ.anim = Math.max(0, Math.min(ANIMS.length - 1, i));
  VIZ.frame = 0; selEl.value = String(VIZ.anim);
  slider.max = String(Math.max(0, ANIMS[VIZ.anim].frames.length - 1)); slider.value = "0";
  /* Keep the roster honest whichever control was used -- portrait, chip,
     dropdown or keyboard all land here, so the highlight is set once. */
  syncRoster();
  draw();
  if (VIZ.playing) schedulePlay();
}

function syncRoster() {
  const gi = GROUPS.findIndex(g => g.idxs.includes(VIZ.anim));
  if (gi < 0) return;
  /* `false`: the animation is already decided -- this is the panel catching
     up with it. Selecting here would recurse (setAnim -> syncRoster ->
     openGroup -> setAnim) and would also override the animation the caller
     asked for. */
  if (!unfurl.dataset.g || Number(unfurl.dataset.g) !== gi) openGroup(gi, false);
  else markChip();
}
function boxesOf(frame) {
  return (frame && frame.bs != null && BOX_SETS[frame.bs]) || null;
}

function animBounds(anim) {
  if (anim._b && anim._bFlip === VIZ.flip) return anim._b;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, any = false;
  for (const f of anim.frames) {
    for (const [tile, size, x, y] of f.pieces) {
      const [w, h] = pieceWH(size);
      const sx = screenX(x, w, VIZ.flip);
      x0 = Math.min(x0, sx); x1 = Math.max(x1, sx + w * 16);
      y0 = Math.min(y0, y); y1 = Math.max(y1, y + h * 16);
      any = true;
    }
    /* Boxes count towards the world window whether or not they are currently
       shown: an attack box routinely reaches past the arm that throws it, and
       a window that changed size when the toggle flipped would rescale the
       sprite under the reader mid-comparison. */
    for (const [role, cx, cy, rx, ry] of (boxesOf(f) || [])) {
      const bx = VIZ.flip ? -cx : cx;
      x0 = Math.min(x0, bx - rx); x1 = Math.max(x1, bx + rx);
      y0 = Math.min(y0, cy - ry); y1 = Math.max(y1, cy + ry);
      any = true;
    }
  }
  if (!any) { x0 = -80; y0 = -160; x1 = 80; y1 = 20; }
  else { x0 -= 8; y0 -= 8; x1 += 8; y1 += 8; }
  /* Keep the character's own origin in frame: piece coordinates are relative
     to it, so it is the only fixed point motion can be read against. */
  x0 = Math.min(x0, -8); x1 = Math.max(x1, 8);
  y0 = Math.min(y0, -8); y1 = Math.max(y1, 8);
  anim._b = [x0, y0, x1, y1]; anim._bFlip = VIZ.flip;
  return anim._b;
}

function frameIndexForAddr(anim, addr) {
  for (let i = 0; i < anim.frames.length; i++) if (anim.frames[i].addr === addr) return i;
  return -1;
}
function advanceFrame() {
  const anim = ANIMS[VIZ.anim];
  if (!anim.frames.length) return false;
  const cur = anim.frames[VIZ.frame];
  if (!cur) { VIZ.frame = 0; return true; }
  /* A frame flagged `end` FREEZES in game -- the animation is over. With
     loop on, restart from frame 0 instead of stopping, so a one-shot move
     can be watched repeatedly. The ROM flag is unchanged either way; this is
     a playback choice, and the badge on the frame strip still says `end`. */
  if (cur.end) {
    if (!VIZ.loop) return false;
    VIZ.frame = 0;
    return true;
  }
  if (cur.loop != null) {
    const t = frameIndexForAddr(anim, cur.loop);
    VIZ.frame = t >= 0 ? t : 0;
  } else {
    VIZ.frame = (VIZ.frame + 1) % anim.frames.length;
  }
  return true;
}
function setFrame(i) {
  const n = ANIMS[VIZ.anim].frames.length;
  if (!n) return;
  VIZ.frame = ((i % n) + n) % n;
  slider.value = String(VIZ.frame);
  draw();
}
function schedulePlay() {
  if (!VIZ.playing) return;
  const anim = ANIMS[VIZ.anim];
  if (!anim.frames.length || !anim.frames[VIZ.frame]) return;
  const dur = anim.frames[VIZ.frame].dur;
  const gameMs = (dur === 255 ? 60 : dur) * (1000 / DATA.tickHz);
  const ms = Math.max(MIN_FRAME_MS, gameMs / VIZ.speed);
  VIZ.timer = setTimeout(() => {
    const cont = advanceFrame();
    slider.value = String(VIZ.frame);
    draw();
    if (cont) schedulePlay(); else stopPlay();
  }, ms);
}

selEl.addEventListener("change", () => setAnim(+selEl.value));
slider.addEventListener("input", () => { stopPlay(); setFrame(+slider.value); });
document.querySelector("[data-prev]").onclick = () => { stopPlay(); setFrame(VIZ.frame - 1); };
document.querySelector("[data-next]").onclick = () => { stopPlay(); setFrame(VIZ.frame + 1); };
loopBtn.onclick = () => {
  VIZ.loop = !VIZ.loop;
  loopBtn.textContent = VIZ.loop ? "\u21bb loop: on" : "\u21bb loop: off";
  loopBtn.classList.toggle("on", VIZ.loop);
};
playBtn.onclick = () => {
  VIZ.playing = !VIZ.playing;
  playBtn.textContent = VIZ.playing ? "⏸ pause" : "▶ play";
  playBtn.classList.toggle("on", VIZ.playing);
  if (VIZ.playing) schedulePlay(); else stopPlay();
};
flipBtn.onclick = () => { VIZ.flip = !VIZ.flip; flipBtn.textContent = "Flip X: " + (VIZ.flip ? "on" : "off"); flipBtn.classList.toggle("on", VIZ.flip); draw(); };

const speedSel = document.querySelector("[data-speed]");
speedSel.innerHTML = SPEEDS.map(([v, label]) =>
  '<option value="' + v + '"' + (v === VIZ.speed ? " selected" : "") + ">" +
  esc(label) + "</option>").join("");
speedSel.addEventListener("change", () => {
  VIZ.speed = Number(speedSel.value);
  /* Re-arm immediately so the new rate applies to the CURRENT frame rather
     than after the old timeout finally fires -- at 0.25x that wait is seconds
     long and reads as a dead control. */
  if (VIZ.playing) { clearTimeout(VIZ.timer); VIZ.timer = null; schedulePlay(); }
});

boxesBtn.onclick = () => {
  VIZ.showBoxes = !VIZ.showBoxes;
  boxesBtn.textContent = "Hitboxes: " + (VIZ.showBoxes ? "on" : "off");
  boxesBtn.classList.toggle("on", VIZ.showBoxes);
  draw();
};
window.addEventListener("resize", draw);

/* Nothing can be drawn until the atlas is decoded, so boot on it. A failure
   is stated on the page rather than left as an empty canvas. */
decodeAtlas(err => {
  if (err) {
    const warn = document.createElement("p");
    warn.className = "warn";
    warn.textContent = err;
    rosterEl.before(warn);
  }
  /* One call: openGroup(_, true) selects the group's first animation, which is
     exactly what the separate setAnim(0) used to do -- and now goes through
     the same path a portrait click does, so the boot state and a click cannot
     drift apart. */
  openGroup(0, true);
});
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def cmd_selfcheck() -> int:
    result = gfx.pixel_nibbles_selfcheck()
    for c in result["checked"]:
        print(f"  tile_field=0x{c['tile_field']:04X} abs=0x{c['abs_tile']:06X} "
              f"slot={c.get('slot')} match={c.get('match')} {c.get('reason', '')}")
    print("SELFCHECK", "PASS" if result["ok"] else "FAIL")
    return 0 if result["ok"] else 1


def build() -> int:
    print("-- VSAV cross-check (must pass before any SFA3 pixel is trusted) --")
    selfcheck = gfx.pixel_nibbles_selfcheck()
    for c in selfcheck["checked"]:
        print(f"  tile_field=0x{c['tile_field']:04X} abs=0x{c['abs_tile']:06X} "
              f"slot={c.get('slot')} match={c.get('match')} {c.get('reason', '')}")
    if not selfcheck["ok"]:
        print("VSAV cross-check FAILED -- refusing to build the SFA3 page on an unvalidated decoder",
              file=sys.stderr)
        return 1
    print("VSAV cross-check PASS\n")

    print("-- decoding SFA3 animation tables --")
    pack = load_pack("sfa3")
    b = A._buf("sfa3", "data")
    tables, abs_tiles = build_tables(b, viewer_tables(b))
    n_anims = sum(len(t["entries"]) for t in tables)
    n_frames = sum(len(e["frames"]) for t in tables for e in t["entries"])
    n_pieces = sum(len(f["pieces"]) for t in tables for e in t["entries"] for f in e["frames"])
    n_ctrl = sum(1 for t in tables for e in t["entries"] for f in e["frames"]
                 for p in f["pieces"] if p[4])
    n_atk_frames = sum(1 for t in tables for e in t["entries"] for f in e["frames"] if f["atk"])
    n_vuln_frames = sum(1 for t in tables for e in t["entries"] for f in e["frames"] if f["vuln"])
    n_anims_with_atk = sum(1 for t in tables for e in t["entries"] if e["summary"]["hasAttack"])
    print(f"  tables={len(tables)} anims={n_anims} frames={n_frames} pieces={n_pieces} "
          f"distinct_abs_tiles={len(abs_tiles)} ctrl_nonzero={n_ctrl}")
    print(f"  frames_with_attack_id={n_atk_frames} frames_with_vuln_id={n_vuln_frames} "
          f"anims_with_an_attack_frame={n_anims_with_atk}/{n_anims}")

    print("-- decoding SFA3 GFX (cached after first run) --")
    zip_path = roms.rom_zip(pack)
    pixel_nibbles = gfx.build_pixel_nibbles("sfa3", zip_path, pack.get("rom.set"))
    atlas_png, atlas_index = atlaslib.build_atlas(pixel_nibbles, abs_tiles)
    # Probe pixels the page re-checks after its own canvas decode. Without
    # these the in-browser selfcheck is a check that cannot fail, which this
    # repo treats as worse than no check (CLAUDE.md #4). Chosen
    # deterministically so two builds of the same ROM agree.
    atlas_index["probes"] = []
    for n in range(3):
        slot = (len(atlas_index["tiles"]) * (n + 1)) // 4
        abs_tile = atlas_index["tiles"][slot]
        block = gfx.tile_pixels(pixel_nibbles, abs_tile)
        # A transparent pixel proves nothing -- index 0 is what a MISSING
        # tile would read as too. Probe the first pixel that carries colour.
        pos = next((i for i, v in enumerate(block) if v), 0)
        atlas_index["probes"].append(
            {"tile": abs_tile, "x": pos % 16, "y": pos // 16, "value": block[pos]})
    atlas_b64 = base64.b64encode(atlas_png).decode("ascii")
    print(f"  atlas {len(atlas_index['tiles'])} tiles, "
          f"{atlas_index['width']}x{atlas_index['height']}, "
          f"{len(atlas_png)} bytes png / {len(atlas_b64)} base64 "
          f"({len(atlas_index['tiles']) * 128 * 4 // 3 / max(1, len(atlas_b64)):.2f}x "
          f"smaller than the packed-nibble blob it replaces)")

    print("-- palettes --")
    data_view = image.load(pack, "data")
    palettes = build_palettes(data_view)
    print(f"  {len(palettes)} palettes")
    # Resolve each table's own palettes HERE, where the two naming systems
    # can be reconciled and the result checked, instead of leaving the page
    # to match strings at run time -- a prefix match in JS silently found
    # nothing for 9 of 20 characters, and its fallback looked like success.
    unresolved = []
    for t in tables:
        ids = anim_lib.character_palette_ids(t["character"], palettes) if t.get("character") else []
        t["paletteIds"] = ids
        if t.get("character") and not ids:
            unresolved.append(t["character"])
    named = sum(1 for t in tables if t.get("character"))
    print(f"  {named - len(unresolved)}/{named} named tables resolved to their own palettes")
    if unresolved:
        raise SystemExit(
            "sprite_viewer: no palette resolves for " + ", ".join(sorted(set(unresolved)))
            + "\n    the roster answers and the capcomcolors block names disagree; "
              "add an alias in cps2.anim._NAME_ALIASES rather than shipping a page "
              "that silently shows the previous character's colours")

    print("-- hitbox geometry: slot -> CHAR_ID -> rectangles --")
    box_sets, box_stats = attach_boxes(tables, b)
    conv = box_stats["convention"]
    print(f"  slots bound {box_stats['slotsBound']} "
          f"(unique {box_stats['slotsBoundUnique']}, "
          f"ISM-row {box_stats['slotsBoundIsm']}, "
          f"alias-tiebreak {box_stats['slotsBoundShared']}), "
          f"unbound {box_stats['slotsUnbound']}")
    for slot, why in sorted(box_stats["unbound"].items(), key=lambda kv: int(kv[0])):
        print(f"    slot {slot}: {why}")
    print(f"  {box_stats['framesWithBoxes']} frames carry rectangles, "
          f"{box_stats['boxSets']} distinct box sets, "
          f"{box_stats['animsWithBoxes']} animations")
    # CLAUDE.md #4: a check that cannot fail reads exactly like a passing one.
    # This one fails the moment the Y sign is wrong -- flip it in
    # cps2.anim.frame_boxes and `agree` drops below `flipped`.
    print(f"  convention A/B: {conv['agree']}/{conv['frames']} push boxes inside the sprite "
          f"under the adopted Y sign, {conv['flipped']}/{conv['frames']} under the opposite one")
    if conv["frames"] and not conv["agree"] > max(conv["flipped"] * 4, conv["frames"] // 2):
        raise SystemExit(
            "sprite_viewer: the box coordinate convention does not survive its own check -- "
            f"{conv['agree']}/{conv['frames']} agree vs {conv['flipped']} flipped.\n"
            "    refusing to draw rectangles that do not land on the sprite they belong to")

    # CHAR_ID -> character, verified against a source that never saw the ROM
    # table: capcomcolors-sfa3.json's block bases were located by matching an
    # external colour reference against ROM bytes. Confirmed = the CHAR_ID's
    # body-palette pointer lands exactly on `block base + 2`.
    char_names = anim_lib.char_id_names(data_view)
    n_char_confirmed = sum(1 for n in char_names if n)
    print(f"  CHAR_ID -> character: {n_char_confirmed}/32 rows land on an independently "
          f"located capcomcolors block base + 2")

    stats = {
        "tables": len(tables), "anims": n_anims, "frames": n_frames, "pieces": n_pieces,
        "tiles": len(atlas_index["tiles"]), "ctrlNonzero": n_ctrl,
        "ctrlPct": round(100 * n_ctrl / n_pieces, 1) if n_pieces else 0,
        # Per-frame box IDs -- CONFIRMED [ROM] for every frame decoded here.
        # `framesWithVulnId` counts a nonzero +0x08, which is a box-id GROUP
        # index, not a vulnerability id: the count is unchanged, the name is
        # kept because cps2/claims.py publishes it under that name.
        "framesWithAtkId": n_atk_frames, "framesWithVulnId": n_vuln_frames,
        "animsWithAtkFrame": n_anims_with_atk,
        # Box GEOMETRY. Zero for as long as slot -> CHAR_ID was unresolved;
        # now a real number, and the slots that still resolve to nothing are
        # reported as a number too rather than by omission.
        "boxGeomResolvedAnims": box_stats["animsWithBoxes"],
        "boxFrames": box_stats["framesWithBoxes"],
        "boxSets": box_stats["boxSets"],
        "boxSlotsBound": box_stats["slotsBound"],
        "boxSlotsUnbound": box_stats["slotsUnbound"],
        "boxSlotsUnique": box_stats["slotsBoundUnique"],
        "boxSlotsShared": box_stats["slotsBoundShared"],
        "boxSlotsIsm": box_stats["slotsBoundIsm"],
        "boxUnboundSlots": ["slot " + s for s in sorted(box_stats["unbound"],
                                                        key=int)],
        "boxConv": conv,
        "charIdConfirmed": n_char_confirmed,
        # a3 wiki cross-check (docs/sfa3/source-reconciliation.md): the
        # CHARACTER half of the match is now bound, but nothing maps an
        # animation-table INDEX to a named move, so 0 moves are matched.
        "wikiMovesTotal": 1924, "wikiCharsTotal": 37, "wikiCharsArcade": 28,
        "wikiMatched": 0,
    }

    html = render_html(tables, atlas_index, atlas_b64, palettes, stats, selfcheck, box_sets)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(html, encoding="utf-8")
    print(f"\nwrote {OUT_PATH} ({len(html)} bytes)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selfcheck", action="store_true", help="run only the VSAV tile-decode cross-check")
    args = ap.parse_args()
    if args.selfcheck:
        return cmd_selfcheck()
    return build()


if __name__ == "__main__":
    raise SystemExit(main())

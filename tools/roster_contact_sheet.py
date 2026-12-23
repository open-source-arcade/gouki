#!/usr/bin/env python3
"""Build docs/sfa3/roster-check.html -- a HUMAN VERIFICATION contact sheet.

    python3 tools/roster_contact_sheet.py

THE HYPOTHESIS UNDER TEST (stated, never asserted true, on the page itself):

    animation-table order (by ROM address) == PalMod portrait order == CHAR_ID order

**One anchor is CONFIRMED**: table 0x146218 was user-identified as Ryu from a
rendered sprite (docs/sfa3/animation-records.md, "Table 0x146218 is Ryu
[OBSERVED]"). PalMod's portrait table (`Game_SFA3_A.cpp`, 0x300 stride from
0x4ce14) independently places Ryu at index 0 -- a game-internal order, not
alphabetical. Everything else on this page is the untested CONSEQUENCE of
assuming those two lines keep agreeing: a predicted 27-slot mapping, built by
clustering `tools/anim_from_rom.py --scan`'s candidate tables on address gaps
> 0x2000 and keeping cluster leaders with >=60 entries (one deliberate
CORRECTED 2026-08-07: slot 19 was previously 0x204474, which has only 29
entries and does not pass that bar. That came from a defect in the supplied
slot list -- each cluster's MAX entry count was printed beside the cluster's
FIRST address, and those coincide for every slot except 19. The real >=60
leader of that cluster is 0x2044B8 (70 entries), matching the 64-87 profile
of every other slot. 0x204474's failure to assemble was a symptom of the bad
input, not a property of the ROM. See docs/sfa3/char-id.md.)

NOTHING ON THIS PAGE MAY ASSERT AN IDENTIFICATION (CLAUDE.md's central rule
for this repo). Every character name below is a PREDICTION awaiting a human's
CONFIRMED/REFUTED verdict, rendered next to the ROM evidence, not in place of
it. Only slot 0 (Ryu) is marked CONFIRMED, and only because a human already
made that call from a rendered sprite -- not because this script re-derives
it.

THE DISCRIMINATING TEST (slots 18/19). PalMod lists 28 palette characters but
only 25 have a `Select Portraits` group (docs/palmod-cps2-data-model.md);
the three without one are Balrog, Juni, Juli. The portrait table's own empty
slots are exactly [18, 19] (docs/sfa3/animation-records.md). So the
hypothesis predicts slots 18 and 19 are two of those three characters --
most plausibly Juni and Juli (matching-uniform Dolls, visually distinctive,
and Balrog is a very different build) -- WITHOUT predicting which slot is
which Doll. If a human looks at slots 18/19 below and sees two similar,
military-uniform figures, that is real corroboration this ordering never had
to produce. If a human sees anything else, the mapping is wrong. This page
does not pre-judge that call.

GRAPHICS BANK (PAGE) PER TABLE -- an honestly-labelled two-tier situation:

  - For 6 slots (0 Ryu, 1 Ken, 2 Akuma/Gouki, 3 Charlie, 4 Chun-Li, 6 Sodom),
    `tools/sprite_viewer.py` already picked a graphics page by VISUAL
    inspection of all 4 candidates ([OBSERVED], its own docstring) -- entirely
    independent of any CHAR_ID reasoning.
  - `anim_from_rom.bank_table()` reads BANK_TABLE (0x02FC94), a genuine [ROM]
    CHAR_ID -> page table, general over CHAR_ID 0..31.
  - Feeding this page's predicted SLOT INDEX into BANK_TABLE as if it were
    CHAR_ID reproduces the independently-OBSERVED page for **all 6** of
    those anchors (`cps2.claims.anim_bank_table_observed_match_count`) --
    itself evidence for the "table order == CHAR_ID order" half of the
    hypothesis, not proof of it. The other 21 slots' default pages are this
    same derivation, UNCROSSCHECKED -- labelled DERIVED, not OBSERVED, and a
    per-card selector lets a human try the other 3 candidate pages by eye,
    same as the palette control below.

THE PALETTE PROBLEM -- restated on the page, not solved here. The per-piece
palette index is a RUNTIME value (CPS2 sprite-object word3 & 0x1F) that is
not present in the animation data in either game
(docs/sfa3/animation-records.md, "RESOLVED -- it is a RUNTIME value"; phobos
reaches the identical conclusion for VSAV). So colour is expected to be
wrong. Identification here is by SILHOUETTE, proportions and pose -- exactly
how the Ryu anchor was made. The palette dropdown is a manual override,
labelled as one, never a derived value.

WHAT THIS REUSES, NOT REIMPLEMENTS: `tools/anim_from_rom.py` for every frame/
sprite-list/piece decode and for BANK_TABLE, `tools/sprite_viewer.py` for
tile bundling (`build_tile_blob`), the sub-tile stepping rule (`tile_at`),
frame-data summarising and the OBSERVED page anchors (`TABLES`), and
`cps2/gfx.py` for pixel decode (VSAV-validated, CLAUDE.md #3) via the same
`--selfcheck` gate sprite_viewer.py exposes.

STANDARDS. `cps2/` and `tools/` are stdlib-only. A table that fails to
decode, or whose top-ranked frame has 0 pieces, is reported as 0 -- never a
blank card (CLAUDE.md's "zero is a result" rule).
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import gfx, image  # noqa: E402
from cps2 import roms  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402
from tools import anim_from_rom as A  # noqa: E402
from tools import sprite_viewer as SV  # noqa: E402

# The decode this file used to define now lives in cps2/anim.py -- several
# other modules needed it, and reaching a ROM decoder through a page
# generator is what kept these generators alive after the wiki replaced
# them. Re-exported here so existing call sites keep working unchanged.
from cps2.anim import (  # noqa: E402,F401
    HOLD_DURATION, PAGES, PAGE_PICK, PALETTE_HINT, SLOT_TABLES, TICK_HZ,
    ALT_PAGE_FRAMES, OBSERVED_ANCHOR_INDICES, TOP_K,
    SPRITE_VIEWER_TABLES as TABLES,
    build_cards, build_palettes, build_tables, build_tile_blob, decode_table,
    emit_frame, first_frame_piece_count, frame_data_summary, rom_palette_hex,
    table_stats, tile_at,
)


OUT_PATH = repo_root() / "docs" / "sfa3" / "roster-check.html"



# Slot index -> animation-table address. [MEASURED] -- produced by clustering
# `anim_from_rom.py --scan`'s candidate tables on address gaps > 0x2000 and
# keeping cluster leaders with >= 60 entries (see the module docstring; slot
# 19's leader was corrected from 0x204474 to 0x2044B8 on 2026-08-07).
#
# THE NAMES USED TO LIVE HERE TOO, AND THAT WAS THE BUG. This list carried a
# predicted `name` and `status` per slot, and nothing ever reconciled it with
# the human answers in games/sfa3/sources/human-char-id.json. It never learned
# that Chun-Li and Sodom each hold TWO animation slots, so from slot 5 onward
# it was shifted by one and later by two: 17 of 27 names disagreed with the
# committed answers, and the page shipped "Adon" for the table the user had
# identified as Chun-Li. Names now come from `human_tasks.answers()`, which is
# the sole authority; an unanswered slot renders as UNANSWERED and is never
# given a fabricated name.

# The 6 slots sprite_viewer.py already picked a page for by visual
# inspection ([OBSERVED]) -- keyed by predicted slot index, looked up
# through sprite_viewer.TABLES (addr -> page) so this cannot drift from
# that module's own record.

# Default-palette hint for names that don't string-match a palmod-sfa3.json
# character name directly (a starting point for the human override, never a
# derived value -- see the palette-problem note in the module docstring).

# ---------------------------------------------------------------------------
# Page pick, per predicted slot -- three DISTINCT provenances, kept visually
# and textually separate on the page (never collapsed into one "OBSERVED"):
#
#   ANCHOR    the 6 tables tools/sprite_viewer.py already assigned a page to
#             by visual inspection in an EARLIER session -- unchanged here,
#             looked up live from sprite_viewer.TABLES so it cannot drift.
#   SWEEP     THIS session: every one of the 27 default entries was rendered
#             at all 4 candidate pages (`--decode`'s own frame/piece chain,
#             cps2/gfx.py's pixel decode) and visually inspected by the agent
#             for whether it assembles into ONE connected, coherent humanoid
#             silhouette -- a PAGE/GRAPHICS-BANK judgement only, exactly the
#             kind sprite_viewer.py's own docstring already documents making
#             ("every one of the 4 candidate pages was rendered ... and
#             visually inspected"). This is NOT a character identification --
#             a coherent silhouette says nothing about who it predicts.
#   AMBIGUOUS no candidate page assembled into a single coherent figure for
#             that table's top-ranked entry (either the table's own decode is
#             too damaged to judge -- Dan, 83/129 hard decode errors -- or
#             the top-ranked frame itself is not body-shaped -- Rolento's is
#             a single giant hand, Juli/slot 19's are 1-3 disconnected
#             fragments at every page). The BANK_TABLE-derived page is kept
#             as the default in these cases for lack of a better one; this
#             is exactly the situation the page selector exists for.
#
# Recorded 2026-08-07 by `tools/roster_contact_sheet.py`'s own author while
# building this page (see the accompanying render-sweep script referenced in
# the git history) -- reproducible by anyone with the same ROM by rendering
# each (table, page) pair the same way and looking at the result; NOT
# re-derived automatically by this script on every run (same caveat
# sprite_viewer.py states for its own 6-table page pick).
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Per-table decode + ranking
# ---------------------------------------------------------------------------










# ---------------------------------------------------------------------------
# Palettes -- reuse sprite_viewer.py's builder verbatim (all X-Ism Punch
# index-0 palettes, one per PalMod character, 28 rows including Balrog/
# Juni/Juli/Gouki -- every one of this page's predicted names among them).
# ---------------------------------------------------------------------------
def build_palettes(data_view: bytes) -> list[list]:
    return SV.build_palettes(data_view)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
def render_html(cards: list[dict], tile_list: list[int], tile_blob_b64: str,
                 palettes: list[list], selfcheck: dict, bank_cross_check: dict) -> str:
    data = {
        "cards": cards, "tileList": tile_list, "tileBlob": tile_blob_b64,
        "palettes": palettes, "selfcheck": selfcheck, "tickHz": SV.TICK_HZ,
        "bankCrossCheck": bank_cross_check,
        "pages": list(PAGES),
    }
    data_json = json.dumps(data, separators=(",", ":"))
    sc = selfcheck
    sc_line = ("PASS -- " + str(sum(1 for c in sc["checked"] if c["match"])) + "/" +
               str(len(sc["checked"])) + " sample VSAV tiles matched the published " +
               "ROM_ATLAS byte-for-byte") if sc["ok"] else "FAIL -- see detail below"
    n_render = sum(1 for c in cards if c["maxFirstFramePieces"] > 0)
    n_fail = len(cards) - n_render
    fail_names = ", ".join(f"#{c['idx']} {c['name']}" for c in cards if c["maxFirstFramePieces"] == 0)
    n_anchor = sum(1 for c in cards if c["pageAnchor"] == "ANCHOR")
    n_sweep = sum(1 for c in cards if c["pageAnchor"] == "SWEEP")
    n_ambiguous = sum(1 for c in cards if c["pageAnchor"] == "AMBIGUOUS")
    n_sweep_differs = sum(1 for c in cards if c["pageAnchor"] == "SWEEP" and c["page"] != c["bankDerivedPage"])
    n_non_anchor = len(cards) - n_anchor
    return (HTML_TEMPLATE
            .replace("__DATA_JSON__", data_json)
            .replace("__SC_LINE__", sc_line)
            .replace("__N_TOTAL__", str(len(cards)))
            .replace("__N_RENDER__", str(n_render))
            .replace("__N_FAIL__", str(n_fail))
            .replace("__FAIL_NAMES__", fail_names or "(none)")
            .replace("__BANK_MATCH__", str(bank_cross_check["match"]))
            .replace("__BANK_ANCHOR__", str(bank_cross_check["anchors"]))
            .replace("__N_ANCHOR__", str(n_anchor))
            .replace("__N_SWEEP__", str(n_sweep))
            .replace("__N_AMBIGUOUS__", str(n_ambiguous))
            .replace("__N_SWEEP_DIFFERS__", str(n_sweep_differs))
            .replace("__N_NON_ANCHOR__", str(n_non_anchor)))


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SFA3 roster-order hypothesis &mdash; verification contact sheet</title>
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
  main{max-width:1500px;margin:0 auto;padding:20px 26px;}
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
  .warnbox{background:color-mix(in srgb,var(--blood) 14%,transparent);border:1px solid var(--blood);color:var(--text);
    border-radius:10px;padding:12px 16px;font-size:13.5px;margin:0 0 18px;}
  .warnbox b{color:var(--blood);}
  ul{padding-left:20px;} li{margin:5px 0;}

  /* ---- roster grid ---- */
  #grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(430px,1fr));gap:16px;}
  .rcard{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:8px;}
  .rcard.confirmed{border-color:var(--lime);box-shadow:0 0 0 1px color-mix(in srgb,var(--lime) 45%,transparent);}
  .rcard.test{border-color:var(--gold);box-shadow:0 0 0 1px color-mix(in srgb,var(--gold) 40%,transparent);}
  .rcard.nodata{opacity:.72;}
  .rhead{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;}
  .ridx{font-family:var(--mono);font-size:12px;color:var(--faint);background:var(--surface-2);
    border:1px solid var(--border-strong);border-radius:6px;padding:1px 7px;}
  .rname{font-size:16px;font-weight:700;}
  .badge{display:inline-block;font-family:var(--mono);font-size:10px;font-weight:800;letter-spacing:.06em;
    padding:2px 8px;border-radius:20px;text-transform:uppercase;}
  .badge.confirmed{background:color-mix(in srgb,var(--lime) 25%,transparent);color:var(--lime);border:1px solid var(--lime);}
  .badge.predicted{background:color-mix(in srgb,var(--accent-2) 20%,transparent);color:var(--accent-2);border:1px solid color-mix(in srgb,var(--accent-2) 55%,transparent);}
  .badge.test{background:color-mix(in srgb,var(--gold) 25%,transparent);color:var(--gold);border:1px solid var(--gold);}
  .rmeta{font-family:var(--mono);font-size:11px;color:var(--faint);}
  .rbar{display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-family:var(--mono);font-size:11px;}
  select,input[type=range]{background:var(--surface-2);border:1px solid var(--border-strong);
    border-radius:7px;color:var(--text);font-family:var(--mono);font-size:11.5px;padding:5px 7px;}
  select.rsel{flex:1 1 140px;min-width:0;}
  .btn{font-family:var(--mono);font-size:11px;padding:4px 9px;border-radius:6px;border:1px solid var(--border-strong);
    background:var(--surface-2);color:var(--muted);cursor:pointer;}
  .btn:hover{color:var(--text);border-color:var(--accent);}
  .btn.on{border-color:var(--accent);color:var(--text);background:color-mix(in srgb,var(--accent) 18%,transparent);}
  .rcanvasbox{background:var(--surface-2);border:1px solid var(--border-strong);border-radius:10px;padding:6px;}
  canvas.rcanvas{display:block;width:100%;height:auto;image-rendering:pixelated;border-radius:6px;}
  .rfoot{font-family:var(--mono);font-size:10.5px;color:var(--faint);display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px;}
  .rwarn{font-family:var(--mono);font-size:10.5px;color:var(--blood);}
  .pagepick{display:flex;gap:4px;flex-wrap:wrap;}
  .pagepick .btn{padding:3px 7px;}
  table.plain{border-collapse:collapse;width:100%;font-size:12.5px;}
  table.plain th,table.plain td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--border);}
  table.plain th{font-family:var(--mono);font-size:10.5px;color:var(--faint);text-transform:uppercase;}
#toc{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:4px 10px;margin-top:8px}
#toc a{display:flex;gap:7px;align-items:baseline;text-decoration:none;color:#cfd6e4;padding:3px 6px;border-radius:4px;border:1px solid transparent}
#toc a:hover{background:#1b2230;border-color:#2c3648}
#toc .ti{color:#7e8aa0;font-variant-numeric:tabular-nums;min-width:2.1em;text-align:right}
#toc .tn{flex:1}
#toc a.c{color:#8ef0a8;font-weight:600}
#toc a.t{color:#ffd479;font-weight:600}
#toc a.nd{color:#8b93a3;font-style:italic}
.rpage{font-size:12px;padding:5px 8px;margin:5px 0;border-radius:4px;border:1px solid #2c3648;background:#161c27;color:#b9c2d0}
.rpage.disagree{border-color:#6b4a1e;background:#221a10}
.rpage .warn{color:#ffb454}
.rpage .ok{color:#7fd18f}
</style>
</head>
<body>
<header class="top">
  <h1>SFA3 roster-order hypothesis &mdash; verification contact sheet</h1>
  <div class="sub">games/sfa3 &middot; built by tools/roster_contact_sheet.py from tools/anim_from_rom.py + cps2/gfx.py + games/sfa3/sources/palmod-sfa3.json &middot; every name below is a PREDICTION, not a finding</div>
</header>
<main>

  <div class="warnbox">
    <b>Every name on this page is a human identification, read from
    <code>games/sfa3/sources/human-char-id.json</code></b> &mdash; never predicted, never inferred from an
    ordering hypothesis. A slot nobody has answered renders as <b>&mdash; not yet identified</b>; it is never
    given a name to look at. Judge by silhouette, proportions and pose.
    <br><br>
    <b>This page used to work the other way, and it was wrong.</b> It carried its own hardcoded slot&rarr;name
    list and never read the answers. That list never learned that Chun-Li and Sodom each hold TWO animation
    slots, so from slot&nbsp;5 it was shifted by one and later by two: <b>17 of 27 names disagreed</b> with the
    committed answers, and this page shipped &ldquo;Adon&rdquo; over the table the user had identified as
    Chun-Li. The fix was not to correct the list &mdash; it was to delete it.
  </div>

  <div class="card">
    <h2>Scope &amp; verification <span class="ev meas">MEASURED</span></h2>
    <div class="stats" id="statsRow"></div>
    <p style="margin-top:12px;font-size:13px;color:var(--muted)">
      <b>VSAV cross-check</b> <span class="ev rom">ROM</span> &mdash; before any SFA3 tile was trusted, this repo's
      GFX decoder (<code>cps2/gfx.py</code>) was run against VSAV's own GFX ROMs and diffed byte-for-byte against
      the pixel data <a href="../../reference/phobos/docs/vsav-sprites.html" target="_blank">reference/phobos/docs/vsav-sprites.html</a>
      already publishes: <b>__SC_LINE__</b>. Reproduce with <code>python3 tools/roster_contact_sheet.py --selfcheck</code>.
    </p>
    <p style="font-size:13px;color:var(--muted)">
      <b>Graphics-bank derivation cross-check</b> <span class="ev meas">MEASURED</span> &mdash; <code>BANK_TABLE</code>
      (0x02FC94, <span class="ev rom">ROM</span>) read at the predicted slot index AS IF it were CHAR_ID. Of the 6
      tables <code>tools/sprite_viewer.py</code> already assigned a page to by independent VISUAL inspection, this
      derivation reproduces <b>__BANK_MATCH__ of __BANK_ANCHOR__</b>. That is evidence for "table order tracks
      CHAR_ID order" specifically &mdash; it says nothing about which character owns which CHAR_ID. Reproduce:
      <code>python3 -c "from cps2 import claims;print(claims.anim_bank_table_observed_match_count(game='sfa3'))"</code>.
    </p>
    <p style="font-size:13px;color:var(--muted)">
      <b>That 6/6 match is on the low-index anchors only (slots 0&ndash;4, 6).</b> This session additionally
      rendered all 4 candidate pages for the other __N_NON_ANCHOR__ default entries and picked, by eye, whichever
      assembles into one coherent connected silhouette (<span class="ev meas">SWEEP</span> tier below, distinct
      from the ANCHOR tier and from a character identification) &mdash; that succeeded for __N_SWEEP__ of them
      (__N_AMBIGUOUS__ had no coherent candidate at any page, see below), and for <b>__N_SWEEP_DIFFERS__ of those
      __N_SWEEP__</b>, the coherent page is NOT the one plain <code>BANK_TABLE[index]</code> derivation would have
      picked; each such card says so ("BANK_TABLE says 0x...&#8203;"). So the mechanism that is exactly right on
      the low end is demonstrably not a reliable predictor once you leave it &mdash; recorded here rather than
      smoothed over.
    </p>
  </div>

  <div class="card">
    <h2>Rendering outcome <span class="ev meas">MEASURED</span></h2>
    <p style="font-size:13.5px;color:var(--muted)">
      <b>__N_RENDER__ of __N_TOTAL__</b> predicted tables produced at least one piece in their top-ranked frame.
      <span id="failLine">__N_FAIL__ did not: __FAIL_NAMES__.</span> Zero is reported as a number here, never as a
      missing card &mdash; every predicted slot below has a card even if it has nothing to draw.
    </p>
  </div>

  <div class="card">
    <h2>The discriminating test: slots 18 and 19 <span class="ev obs">OBSERVED (page-coherence sweep)</span></h2>
    <p style="font-size:13.5px;color:var(--muted)">
      The hypothesis predicts slots 18/19 are two of Balrog/Juni/Juli, most plausibly the two visually-similar,
      matching-uniform Dolls. This session's page-coherence sweep (see the card above) found:
    </p>
    <ul style="font-size:13.5px;color:var(--muted)">
      <li><b>Slot 18</b> (0x1FE392): the derived page (0x00000) renders as disconnected fragments, but page
        0x20000 assembles into ONE coherent, fully-connected figure &mdash; a green-uniformed figure swinging a
        club/baton. That silhouette does not obviously read as either Doll to a human eye; card #18 below shows
        it as the default (page 0x20000, SWEEP tier) so you can judge directly.</li>
      <li><b>Slot 19</b> (0x2044B8, CORRECTED from 0x204474 which had only 29 entries): re-rendered. Prior note, now superseded &mdash; 0x204474's entries capped out at
        1&ndash;3 disconnected pieces per frame, single-frame, across all 29 entries and all 4 pages &mdash; a
        fundamentally sparser shape than every other table on this page (the next-smallest is 64 entries with
        dozens of pieces). This table may not be a full per-character moveset table at all; it was only included
        because its POSITION in the address sequence is where the hypothesis predicts the second empty portrait
        slot to fall, not because it structurally resembles the other 26.</li>
    </ul>
    <p style="font-size:13.5px;color:var(--muted)">
      Neither observation confirms or refutes the mapping by itself &mdash; a card render can be wrong for reasons
      unrelated to identity (wrong entry picked, wrong page, a non-idle pose). They are reported because this is
      exactly the test the hypothesis was built to pass, and what actually rendered should weigh more than what
      was predicted.
    </p>
  </div>

  <div class="card">
    <h2>What "standing pose" means here, and what does not exist yet</h2>
    <ul style="font-size:13px;color:var(--muted)">
      <li><span class="ev rom">ROM</span> Every frame/piece decode below is <code>tools/anim_from_rom.py</code>'s
        chain, unmodified: 20-byte frame records, header-0x0006 sprite lists, 4-byte pieces.</li>
      <li><span class="ev obs">OBSERVED (proxy)</span> The default animation shown per card is the entry whose
        FIRST FRAME has the most decoded pieces, among up to __TOPK__ entries offered on the stepper (chosen the
        same way, by first-frame piece count, descending) &mdash; a proxy for "standing/neutral pose picked
        automatically", not a semantic identification of an idle animation. Step through the others; one pose can
        be ambiguous.</li>
      <li><span class="ev open">OPEN</span> Per-piece palette selection is a RUNTIME value, not in this data, in
        either game (docs/sfa3/animation-records.md). The palette dropdown is a manual override, labelled as one.</li>
      <li>Graphics bank (page) &mdash; three DISTINCT provenances, never collapsed into one:
        <span class="ev obs">ANCHOR</span> (__N_ANCHOR__ cards: independently visually confirmed by
        <code>sprite_viewer.py</code> in an earlier session), <span class="ev meas">SWEEP</span> (__N_SWEEP__ cards:
        this session rendered all 4 candidate pages for the default entry and picked the one that assembles into
        ONE coherent, connected humanoid silhouette &mdash; a graphics-bank judgement only, NOT a character ID),
        and <span class="ev open">AMBIGUOUS</span> (__N_AMBIGUOUS__ cards: no candidate page assembled into a
        coherent figure -- the BANK_TABLE-derived page is shown for lack of a better one). Where the SWEEP/ANCHOR
        pick differs from the plain BANK_TABLE derivation, the card says so. The page selector on every card lets
        you check the other 3 candidates regardless of which tier it's in.</li>
      <li><span class="ev open">OPEN</span> Character identity of every table except slot 0. This entire page is
        the verification step for that gap, not a resolution of it.</li>
    </ul>
  </div>

  <div class="card" id="tocCard">
    <h2>Contents</h2>
    <p class="note">Names come from the committed human answers; unanswered slots are shown as such.
    Click a slot to jump to its card. Status: <span class="badge confirmed">IDENTIFIED</span>
    <span class="badge test">UNANSWERED</span></p>
    <div id="toc"></div>
  </div>

  <div id="grid"></div>

</main>
<script>
"use strict";
const DATA = __DATA_JSON__;

/* ---- tile blob ---- */
const TILE_BYTES = Uint8Array.from(atob(DATA.tileBlob), c => c.charCodeAt(0));
const TILE_INDEX = new Map(DATA.tileList.map((t, i) => [t, i]));
function tilePixel(absTile, x, y) {
  const idx = TILE_INDEX.get(absTile);
  if (idx === undefined) return -1;
  const p = idx * 128 + ((y * 16 + x) >> 1);
  const byte = TILE_BYTES[p];
  return ((y * 16 + x) & 1) === 0 ? (byte >> 4) : (byte & 0xF);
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
function pieceWH(size) { return [(size & 0x0F) + 1, (size >> 4) + 1]; }
function screenX(x, w, flip) { return flip ? -(x + w * 16) : x; }

/* ---- header stats ---- */
(function () {
  const row = document.getElementById("statsRow");
  const items = [
    ["predicted slots", DATA.cards.length],
    ["confirmed", DATA.cards.filter(c => c.status === "CONFIRMED").length],
    ["discriminating-test slots", DATA.cards.filter(c => c.status === "TEST").length],
    ["distinct tiles bundled", DATA.tileList.length],
    ["palettes available", DATA.palettes.length],
  ];
  row.innerHTML = items.map(([k, v]) => '<span class="stat">' + k + ' <b>' + v + '</b></span>').join("");
  document.querySelectorAll("[data-topk]").forEach(e => e.textContent = String(DATA.cards[0] ? Math.max(...DATA.cards.map(c=>c.anims.length)) : 0));
})();
document.querySelectorAll("body").forEach(() => {});
document.title = document.title; // no-op, keeps template simple

/* ---- one render state + drawer per card ---- */
const grid = document.getElementById("grid");

function statusLabel(s) {
  if (s === "ANSWERED") return "IDENTIFIED";
  return "UNANSWERED";
}

for (const card of DATA.cards) {
  const el = document.createElement("div");
  const cls = ["rcard"];
  if (card.status === "ANSWERED") cls.push("confirmed");
  if (card.status === "UNANSWERED") cls.push("test");
  if (!card.anims.length || card.maxFirstFramePieces === 0) cls.push("nodata");
  el.className = cls.join(" ");
  el.id = "slot" + card.idx;

  const badgeClass = card.status === "ANSWERED" ? "confirmed" : "test";
  el.innerHTML =
    '<div class="rhead">' +
      '<span class="ridx">#' + card.idx + '</span>' +
      '<span class="rname">' + (card.name || "\u2014 not yet identified") + '</span>' +
      '<span class="badge ' + badgeClass + '">' + statusLabel(card.status) + '</span>' +
    '</div>' +
    '<div class="rmeta">table 0x' + card.addr.toString(16).toUpperCase() + ' &middot; ' +
      card.stats.entries + ' entries (' + card.stats.entriesWithAnyPiece + ' with &ge;1 decoded piece' +
      (card.stats.decodeErrors ? ', ' + card.stats.decodeErrors + ' hard decode errors -- out-of-bounds frame chain' : '') +
      ') &middot; ' +
      card.stats.frames + ' frames (' + card.stats.framesWithPieces + ' with pieces) &middot; page 0x' +
      card.page.toString(16).toUpperCase().padStart(5,"0") + ' <span class="ev ' +
      (card.pageAnchor === "ANCHOR" ? "obs" : (card.pageAnchor === "SWEEP" ? "meas" : "open")) + '">' +
      card.pageAnchor + '</span>' +
      '</div>' +
    '<div class="rpage ' + (card.page !== card.bankDerivedPage ? 'disagree' : 'agree') + '">' +
      '<b>GFX page 0x' + card.page.toString(16).toUpperCase().padStart(5,"0") + '</b>' +
      ' &middot; chosen by <span class="ev ' +
      (card.pageAnchor === "ANCHOR" ? "obs" : (card.pageAnchor === "SWEEP" ? "meas" : "open")) + '">' +
      card.pageAnchor + '</span>' +
      (card.pageAnchor === "ANCHOR" ? ' (independently confirmed earlier)' :
       card.pageAnchor === "SWEEP"  ? ' (all 4 banks rendered; this one assembled)' :
                                      ' (all 4 banks rendered; NONE assembled &mdash; not a page-selection problem)') +
      ' &middot; BANK_TABLE derives 0x' + card.bankDerivedPage.toString(16).toUpperCase().padStart(5,"0") +
      (card.page !== card.bankDerivedPage
        ? ' <b class="warn">&#9888; DISAGREES with what renders</b>'
        : ' <span class="ok">&#10003; agrees</span>') +
      '</div>' +
    '<div class="rbar">' +
      '<select class="rsel" data-anim></select>' +
      '<button class="btn" data-prev>&#9664;</button>' +
      '<button class="btn" data-next>&#9654;</button>' +
      '<span data-fno>f 1/1</span>' +
    '</div>' +
    '<div class="rbar">' +
      '<label>pal <select data-pal style="max-width:170px"></select></label>' +
      '<span class="pagepick" data-pagepick></span>' +
      '<button class="btn" data-flip>flip</button>' +
    '</div>' +
    '<div class="rcanvasbox"><canvas class="rcanvas" data-canvas></canvas></div>' +
    '<div class="rfoot"><span data-piececount></span><span data-romaddr></span></div>' +
    '<div class="rwarn" data-warn></div>';
  grid.appendChild(el);

  const VIZ = { anim: 0, frame: 0, flip: false, pal: 0, page: card.page };
  const selEl = el.querySelector("[data-anim]");
  const palSel = el.querySelector("[data-pal]");
  const canvas = el.querySelector("[data-canvas]");
  const ctx = canvas.getContext("2d");
  const fno = el.querySelector("[data-fno]");
  const warnEl = el.querySelector("[data-warn]");
  const pagepick = el.querySelector("[data-pagepick]");
  const piececountEl = el.querySelector("[data-piececount]");
  const romaddrEl = el.querySelector("[data-romaddr]");

  selEl.innerHTML = card.anims.map((a, i) =>
    '<option value="' + i + '">#' + a.i + ' · ' + a.frames.length + 'f · ' + a.firstFramePieces + 'pc' +
    (a.summary.hasAttack ? ' ⚔' : '') + '</option>').join("") || '<option>(no entries)</option>';

  // default palette: try to match the predicted name against DATA.palettes'
  // character labels ("<Character> - X-Ism Punch"); falls back to index 0.
  // Purely a starting point for a HUMAN to override -- never presented as derived.
  let defaultPalIdx = 0;
  const simpleName = card.paletteHint || (card.name || "").split(" (")[0].split(" or ")[0].trim();
  for (let i = 0; i < DATA.palettes.length; i++) {
    if (DATA.palettes[i][0].toLowerCase().startsWith(simpleName.toLowerCase())) { defaultPalIdx = i; break; }
  }
  VIZ.pal = defaultPalIdx;
  palSel.innerHTML = DATA.palettes.map((p, i) => '<option value="' + i + '">' + (i + 1) + '. ' + p[0] + '</option>').join("");
  palSel.value = String(defaultPalIdx);

  pagepick.innerHTML = DATA.pages.map(p =>
    '<button class="btn' + (p === card.page ? ' on' : '') + '" data-p="' + p + '">0x' + p.toString(16).toUpperCase().padStart(5,"0") + '</button>').join("");
  pagepick.querySelectorAll("[data-p]").forEach(b => {
    b.onclick = () => {
      VIZ.page = +b.dataset.p;
      pagepick.querySelectorAll("[data-p]").forEach(x => x.classList.toggle("on", x === b));
      draw();
    };
  });

  function currentFrames(pageWanted) {
    const anim = card.anims[VIZ.anim];
    if (!anim) return [];
    if (pageWanted === card.page) return anim.frames;
    // alt page: only the default (index 0) animation's bundled alt frames exist
    if (VIZ.anim === 0 && card.altPages[String(pageWanted)]) return card.altPages[String(pageWanted)];
    return null; // not bundled for this (anim, page) combination
  }

  function draw() {
    const anim = card.anims[VIZ.anim];
    if (!anim) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      warnEl.textContent = "0 entries decoded for this table.";
      fno.textContent = "f 0/0";
      piececountEl.textContent = "0 pieces";
      romaddrEl.textContent = "";
      return;
    }
    const framesAtPage = currentFrames(VIZ.page);
    const notBundled = framesAtPage === null;
    const frames = framesAtPage || anim.frames;
    VIZ.frame = Math.max(0, Math.min(VIZ.frame, frames.length - 1));
    const frame = frames[VIZ.frame];
    const pal = palRGB(DATA.palettes[VIZ.pal][2]);

    let x0 = -80, y0 = -160, x1 = 80, y1 = 20;
    if (frame.pieces.length) {
      x0 = y0 = Infinity; x1 = y1 = -Infinity;
      for (const [tile, size, x, y] of frame.pieces) {
        const [w, h] = pieceWH(size);
        const sx = screenX(x, w, VIZ.flip);
        x0 = Math.min(x0, sx); x1 = Math.max(x1, sx + w * 16);
        y0 = Math.min(y0, y); y1 = Math.max(y1, y + h * 16);
      }
      x0 -= 8; y0 -= 8; x1 += 8; y1 += 8;
    }
    const worldW = Math.max(32, x1 - x0), worldH = Math.max(32, y1 - y0);
    const pad = 12;
    const box = canvas.parentElement;
    const cssW = Math.max(180, box.clientWidth - 12);
    let S = (cssW - pad * 2) / worldW;
    let cssH = worldH * S + pad * 2;
    const maxH = 340;
    if (cssH > maxH) { S = (maxH - pad * 2) / worldH; cssH = maxH; }
    S = Math.max(S, 2); // at least 2x -- brief requires "at least 2x, ideally 3x"
    cssH = worldH * S + pad * 2;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(cssW * dpr); canvas.height = Math.round(cssH * dpr);
    canvas.style.width = "100%"; canvas.style.height = "auto";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const css = (n, fb) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || fb;
    const cSurface = css("--surface-2", "#1c1428");
    ctx.fillStyle = cSurface; ctx.fillRect(0, 0, cssW, cssH);
    const offX = pad + (cssW - pad * 2 - worldW * S) / 2;
    const X0 = x0, Y0 = y0;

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
        const abs = VIZ.page | t;
        const cellDX = VIZ.flip ? (w - 1 - dx) : dx;
        const baseX = Math.round(sx + cellDX * 16 - X0), baseY = Math.round(y + dy * 16 - Y0);
        for (let py = 0; py < 16; py++) for (let px = 0; px < 16; px++) {
          const srcX = VIZ.flip ? (15 - px) : px;
          const v = tilePixel(abs, srcX, py);
          if (v <= 0) continue;
          const dxp = baseX + px, dyp = baseY + py;
          if (dxp < 0 || dyp < 0 || dxp >= fw || dyp >= fh) continue;
          const c = pal[v]; const o = (dyp * fw + dxp) * 4;
          img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
        }
        if (TILE_INDEX.has(abs)) hit++;
      }
    }
    fx.putImageData(img, 0, 0);
    const sm = ctx.imageSmoothingEnabled; ctx.imageSmoothingEnabled = false;
    ctx.drawImage(fc, 0, 0, fw, fh, offX, pad, fw * S, fh * S);
    ctx.imageSmoothingEnabled = sm;

    if (notBundled) {
      warnEl.textContent = "page 0x" + VIZ.page.toString(16).toUpperCase() + " not bundled for animation #" +
        anim.i + " — showing the default page's frame chain instead. Only the default animation's first " +
        "frame is bundled at alternate pages (see the page docstring).";
    } else if (frame.undecoded) {
      warnEl.textContent = "this frame's sprite-list header (0x" + (frame.hdr || 0).toString(16).toUpperCase() +
        ") was not decoded (only 0x0006 is) — no pieces rendered.";
    } else if (tot === 0) {
      warnEl.textContent = "0 pieces in this frame.";
    } else if (hit < tot) {
      warnEl.textContent = (tot - hit) + " of " + tot + " sub-tiles not bundled at this page; not drawn.";
    } else {
      warnEl.textContent = "";
    }
    fno.textContent = "f " + (VIZ.frame + 1) + "/" + frames.length;
    piececountEl.textContent = frame.pieces.length + " pieces";
    romaddrEl.textContent = "0x" + frame.addr.toString(16).toUpperCase();
  }

  selEl.addEventListener("change", () => { VIZ.anim = +selEl.value; VIZ.frame = 0; draw(); });
  el.querySelector("[data-prev]").onclick = () => {
    const n = (currentFrames(VIZ.page) || card.anims[VIZ.anim].frames).length;
    VIZ.frame = ((VIZ.frame - 1) % n + n) % n; draw();
  };
  el.querySelector("[data-next]").onclick = () => {
    const n = (currentFrames(VIZ.page) || card.anims[VIZ.anim].frames).length;
    VIZ.frame = (VIZ.frame + 1) % n; draw();
  };
  el.querySelector("[data-flip]").onclick = (ev) => { VIZ.flip = !VIZ.flip; ev.target.classList.toggle("on", VIZ.flip); draw(); };
  palSel.addEventListener("change", () => { VIZ.pal = +palSel.value; draw(); });
  window.addEventListener("resize", draw);

  draw();
}

/* ---- table of contents ---- */
(function () {
  const toc = document.getElementById("toc");
  if (!toc) return;
  toc.innerHTML = DATA.cards.map(function (c) {
    const cls = c.status === "CONFIRMED" ? "c" : (c.status === "TEST" ? "t" :
                ((!c.anims.length || c.maxFirstFramePieces === 0) ? "nd" : ""));
    return '<a class="' + cls + '" href="#slot' + c.idx + '">' +
           '<span class="ti">' + c.idx + '</span>' +
           '<span class="tn">' + c.name + '</span></a>';
  }).join("");
})();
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
        print("VSAV cross-check FAILED -- refusing to build on an unvalidated decoder", file=sys.stderr)
        return 1
    print("VSAV cross-check PASS\n")

    print("-- bank-table derivation cross-check --")
    from cps2 import claims
    bank_match = claims.anim_bank_table_observed_match_count(game="sfa3")
    bank_anchor = claims.anim_bank_table_observed_anchor_count(game="sfa3")
    print(f"  {bank_match}/{bank_anchor} OBSERVED anchors reproduced by BANK_TABLE[predicted-index]")
    bank_cross_check = {"match": bank_match, "anchors": bank_anchor}

    print("-- decoding 27 predicted animation tables --")
    pack = load_pack("sfa3")
    b = A._buf("sfa3", "data")
    b_code = A._buf("sfa3", "code")
    cards, abs_tiles = build_cards(b, b_code)
    for c in cards:
        print(f"  #{c['idx']:2d} 0x{c['addr']:06X} {c['name'] or '(unanswered)':24s} "
              f"entries={c['stats']['entries']:3d} withPieces={c['stats']['entriesWithAnyPiece']:3d} "
              f"maxFirstFramePieces={c['maxFirstFramePieces']:3d} page=0x{c['page']:05X} ({c['pageAnchor']})")

    n_render = sum(1 for c in cards if c["maxFirstFramePieces"] > 0)
    print(f"\n  {n_render}/{len(cards)} tables rendered at least 1 piece in their top-ranked frame")
    if n_render < len(cards):
        fails = [c["name"] for c in cards if c["maxFirstFramePieces"] == 0]
        print(f"  did NOT render: {fails}")

    print("\n-- decoding SFA3 GFX (cached after first run) --")
    zip_path = roms.rom_zip(pack)
    pixel_nibbles = gfx.build_pixel_nibbles("sfa3", zip_path, pack.get("rom.set"))
    tile_list, tile_blob_b64 = SV.build_tile_blob(pixel_nibbles, abs_tiles)
    print(f"  bundled {len(tile_list)} tiles, {len(tile_blob_b64)} base64 chars")

    print("-- palettes --")
    data_view = image.load(pack, "data")
    palettes = build_palettes(data_view)
    print(f"  {len(palettes)} palettes")

    html = render_html(cards, tile_list, tile_blob_b64, palettes, selfcheck, bank_cross_check)
    html = html.replace("__TOPK__", str(TOP_K))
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

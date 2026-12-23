#!/usr/bin/env python3
"""Build docs/sfa3/identify.html -- the human-identification task page.

    python3 -m tools.identify_page
    python3 tools/human_tasks.py --render --game sfa3     # normal entry point

Implements the page half of `docs/superpowers/specs/2026-08-07-human-
identification-tasks-design.md` section 6: a self-contained (no network, no
external asset), no-fetch page that shows the current `char_id_binding`,
`entity_class` AND `default_palette` task sets (`games/sfa3/sources/
human-char-id.json` / `human-entity-class.json` / `human-default-palette.
json`, the source of record) and lets a human answer what is still open.
Answers are collected as an in-page working buffer (never localStorage-only
as the record -- spec section 6) and exported as a downloaded JSON, merged
back with `tools/human_tasks.py --merge`.

`default_palette` is a COMPARISON task, not a single-sprite one: its
stimulus is a list of six pre-rendered PNGs (one per candidate ISM/button
palette, from `tools.human_tasks.render_palette_png()`), and the page shows
all six side by side, large enough to judge skin tone -- see `.palettebox`/
`.palette-compare` below. This is deliberately NOT re-rendered live from the
tile blob the way char_id_binding's silhouette stepper is: the six renders
are already the exact evidence `evidence_hash` covers, so showing them
verbatim (rather than re-deriving a seventh render client-side) keeps what
the human judges identical to what was hashed.

REUSE, NOT REIMPLEMENTATION: every pixel comes from
`tools.human_tasks.sfa3_context()`, which is `tools/roster_contact_sheet.py`'s
`build_cards()`/`build_palettes()`/`tools/sprite_viewer.py`'s
`build_tile_blob()`, called verbatim -- this module adds only the
task/answer UI around that data, not a second tile decoder.

WHY COLOURS ARE EXPECTED TO BE WRONG, restated on the page itself:
`docs/sfa3/animation-records.md`'s "Palette mismatch" section (2026-08-07,
`[MEASURED]`) ruled out four candidate causes (wrong transparent index, a
hidden header, a +1 shift/rotation, the brightness nibble) by rendering, and
rejected a per-character alias fix as a rule that "fixes only the cases
already examined". Its live, `[OPEN]` hypothesis: sprite sets are
ISM-paired, so a table may be getting a different ISM's palette than the one
it actually belongs to. Identification on this page is by silhouette,
proportion and pose -- exactly how all 22 of the user's existing answers
were made, before this page existed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.gamepack import repo_root  # noqa: E402
from tools import human_tasks as HT  # noqa: E402

OUT_PATH = repo_root() / "docs" / "sfa3" / "identify.html"


def _load_tasks_by_id(game: str, topic: str) -> dict[str, dict]:
    doc = HT.load_source(game, topic)
    return {t["id"]: t for t in doc["tasks"]}


def build_page_data(game: str = "sfa3") -> dict:
    ctx = HT.sfa3_context()
    char_id_tasks = _load_tasks_by_id(game, "char-id")
    entity_tasks = _load_tasks_by_id(game, "entity-class")
    palette_tasks = _load_tasks_by_id(game, "default-palette")

    slot_cards = []
    for idx, card in sorted(ctx["cards"].items()):
        task = char_id_tasks.get(f"{game}-char_id_binding-{idx:04d}")
        slot_cards.append({
            "idx": card["idx"], "addr": card["addr"], "predictedName": card["name"],
            "predictedStatus": card["status"], "page": card["page"], "pageAnchor": card["pageAnchor"],
            "bankDerivedPage": card["bankDerivedPage"], "altPages": card["altPages"],
            "stats": card["stats"], "anims": card["anims"],
            "task": task,
            "entityTask": entity_tasks.get(f"{game}-entity_class-{idx:04d}"),
            "paletteTask": palette_tasks.get(f"{game}-default_palette-{idx:04d}"),
        })

    n_total = len(slot_cards)
    n_answered = sum(1 for c in slot_cards if c["task"] and c["task"]["status"] == "answered")
    n_open = n_total - n_answered
    n_entity_open = sum(1 for c in slot_cards if c["entityTask"] and c["entityTask"]["status"] != "answered")
    n_palette_open = sum(1 for c in slot_cards if c["paletteTask"] and c["paletteTask"]["status"] != "answered")

    return {
        "game": game,
        "cards": slot_cards,
        "tileList": ctx["tile_list"], "tileBlob": ctx["tile_blob_b64"],
        "palettes": ctx["palettes"], "pages": list(RCS_PAGES()),
        "counts": {
            "total": n_total, "answered": n_answered, "open": n_open,
            "entityOpen": n_entity_open, "paletteOpen": n_palette_open,
        },
    }


def RCS_PAGES():
    from tools import roster_contact_sheet as RCS
    return RCS.PAGES


def without_addresses(node):
    """A copy of the page data with every "answered_by" e-mail address blanked. The page is published
    (fractal.mom/docs/sfa3/identify.html) and showed them until 2026-12-23; the committed answers keep them."""
    if isinstance(node, dict):
        return {k: "(address removed)" if k == "answered_by" and "@" in str(v) else without_addresses(v)
                for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return [without_addresses(v) for v in node]
    return node


def render_html(data: dict) -> str:
    data_json = json.dumps(without_addresses(data), separators=(",", ":"))
    counts = data["counts"]
    return (HTML_TEMPLATE
            .replace("__DATA_JSON__", data_json)
            .replace("__N_TOTAL__", str(counts["total"]))
            .replace("__N_ANSWERED__", str(counts["answered"]))
            .replace("__N_OPEN__", str(counts["open"]))
            .replace("__N_ENTITY_OPEN__", str(counts["entityOpen"]))
            .replace("__N_PALETTE_OPEN__", str(counts["paletteOpen"])))


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SFA3 human identification tasks</title>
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
  body{background:var(--bg);color:var(--text);font-family:var(--sans);line-height:1.55;padding:0 0 80px;}
  a{color:var(--accent);}
  code{font-family:var(--mono);font-size:12.5px;background:var(--surface-2);border:1px solid var(--border);
    border-radius:5px;padding:1px 6px;color:var(--accent);word-break:break-word;}
  header.top{position:sticky;top:0;z-index:5;padding:16px 24px;border-bottom:1px solid var(--border);
    background:var(--panel);display:flex;gap:16px;align-items:center;flex-wrap:wrap;}
  header.top h1{margin:0;font-size:18px;letter-spacing:-.02em;}
  .countpill{font-family:var(--mono);font-size:12.5px;background:var(--surface-2);border:1px solid var(--border-strong);
    border-radius:20px;padding:4px 12px;color:var(--muted);}
  .countpill b{color:var(--text);}
  .countpill.open{border-color:var(--gold);color:var(--gold);}
  .countpill.open b{color:var(--gold);}
  main{max-width:1500px;margin:0 auto;padding:20px 24px;}
  .card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px 20px;margin:0 0 18px;}
  .card h2{margin:0 0 10px;font-size:15px;border-left:3px solid var(--accent);padding-left:9px;}
  .warnbox{background:color-mix(in srgb,var(--blood) 14%,transparent);border:1px solid var(--blood);color:var(--text);
    border-radius:10px;padding:12px 16px;font-size:13.5px;margin:0 0 18px;}
  .warnbox b{color:var(--blood);}
  .exportbar{position:sticky;bottom:0;z-index:5;display:flex;gap:10px;align-items:center;flex-wrap:wrap;
    background:var(--panel);border-top:1px solid var(--border);padding:12px 24px;}
  input[type=text],input[type=email]{background:var(--surface-2);border:1px solid var(--border-strong);
    border-radius:7px;color:var(--text);font-family:var(--mono);font-size:12px;padding:6px 9px;}
  .btn{font-family:var(--mono);font-size:12px;padding:7px 13px;border-radius:7px;border:1px solid var(--border-strong);
    background:var(--surface-2);color:var(--text);cursor:pointer;}
  .btn:hover{border-color:var(--accent);}
  .btn.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:700;}
  .btn.small{font-size:11px;padding:4px 9px;}
  #grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(460px,1fr));gap:16px;margin-top:14px;}
  .tcard{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px;
    display:flex;flex-direction:column;gap:9px;}
  .tcard.answered{border-color:var(--lime);}
  .tcard.pending{border-color:var(--accent-2);box-shadow:0 0 0 1px color-mix(in srgb,var(--accent-2) 45%,transparent);}
  .tcard.stale{border-color:var(--gold);}
  .tcard.undecodable{opacity:.7;}
  .tcard.wide{grid-column:1/-1;}
  .thead{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;}
  .tidx{font-family:var(--mono);font-size:12px;color:var(--faint);background:var(--surface-2);
    border:1px solid var(--border-strong);border-radius:6px;padding:1px 7px;}
  .badge{display:inline-block;font-family:var(--mono);font-size:10px;font-weight:800;letter-spacing:.06em;
    padding:2px 8px;border-radius:20px;text-transform:uppercase;}
  .badge.answered{background:color-mix(in srgb,var(--lime) 25%,transparent);color:var(--lime);border:1px solid var(--lime);}
  .badge.pending{background:color-mix(in srgb,var(--accent-2) 25%,transparent);color:var(--accent-2);border:1px solid var(--accent-2);}
  .badge.stale{background:color-mix(in srgb,var(--gold) 25%,transparent);color:var(--gold);border:1px solid var(--gold);}
  .badge.open{background:color-mix(in srgb,var(--blood) 20%,transparent);color:var(--blood);border:1px solid var(--blood);}
  .badge.undecodable{background:var(--surface-2);color:var(--faint);border:1px solid var(--border-strong);}
  .badge.unanswered{background:var(--surface-2);color:var(--muted);border:1px solid var(--border-strong);}
  .badge.none{background:color-mix(in srgb,var(--faint) 25%,transparent);color:var(--text);border:1px solid var(--faint);}
  .prompt{font-size:13px;color:var(--muted);}
  .rbar{display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-family:var(--mono);font-size:11px;}
  select,input[type=range]{background:var(--surface-2);border:1px solid var(--border-strong);
    border-radius:7px;color:var(--text);font-family:var(--mono);font-size:11.5px;padding:5px 7px;}
  select.rsel{flex:1 1 140px;min-width:0;}
  .rcanvasbox{background:var(--surface-2);border:1px solid var(--border-strong);border-radius:10px;padding:6px;}
  canvas.rcanvas{display:block;width:100%;height:auto;image-rendering:pixelated;border-radius:6px;}
  .pagepick{display:flex;gap:4px;flex-wrap:wrap;}
  .pagepick .btn{padding:3px 7px;}
  .answerbox{border-top:1px dashed var(--border-strong);padding-top:9px;display:flex;flex-direction:column;gap:8px;}
  .candgrid{display:flex;flex-wrap:wrap;gap:5px;}
  .candbtn{font-family:var(--mono);font-size:11px;padding:4px 9px;border-radius:6px;border:1px solid var(--border-strong);
    background:var(--surface-2);color:var(--muted);cursor:pointer;}
  .candbtn:hover{border-color:var(--accent);color:var(--text);}
  .candbtn.sel{border-color:var(--accent);color:#fff;background:var(--accent);font-weight:700;}
  .candbtn.specialbtn{border-style:dashed;}
  .candbtn.specialbtn.sel{background:var(--blood);border-color:var(--blood);}
  .conf{display:flex;gap:10px;font-family:var(--mono);font-size:11px;color:var(--muted);flex-wrap:wrap;}
  .conf label{display:flex;gap:4px;align-items:center;cursor:pointer;}
  textarea{width:100%;background:var(--surface-2);border:1px solid var(--border-strong);border-radius:7px;
    color:var(--text);font-family:var(--mono);font-size:11.5px;padding:6px 8px;resize:vertical;min-height:38px;}
  .existing{font-family:var(--mono);font-size:11.5px;color:var(--muted);background:var(--surface-2);
    border-radius:8px;padding:8px 10px;}
  .existing b{color:var(--text);}
  .existing .val-NONE, .existing .val-UNSURE{color:var(--blood);font-weight:700;}
  .rfoot{font-family:var(--mono);font-size:10.5px;color:var(--faint);}
  .entitybox{border-top:1px dashed var(--border-strong);margin-top:4px;padding-top:9px;}
  .entitybox h3{margin:0 0 6px;font-size:12px;color:var(--gold);}
  .palettebox{border-top:1px dashed var(--border-strong);margin-top:4px;padding-top:9px;}
  .palettebox h3{margin:0 0 6px;font-size:12px;color:var(--teal);}
  .palette-compare{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:10px;}
  .palette-item{background:var(--surface-2);border:1px solid var(--border-strong);border-radius:10px;
    padding:8px;display:flex;flex-direction:column;gap:6px;align-items:center;}
  .palette-item img{width:100%;height:auto;min-height:120px;object-fit:contain;image-rendering:pixelated;
    background:var(--surface-2);border-radius:6px;}
  .palette-missing{width:100%;min-height:120px;display:flex;align-items:center;justify-content:center;
    color:var(--faint);font-family:var(--mono);font-size:11px;background:var(--raised);border-radius:6px;}
  .palette-label{font-family:var(--mono);font-size:11px;color:var(--muted);text-align:center;word-break:break-word;}
</style>
</head>
<body>
<header class="top">
  <h1>SFA3 human identification tasks</h1>
  <span class="countpill"><b>__N_ANSWERED__</b> / __N_TOTAL__ roster slots answered</span>
  <span class="countpill open"><b>__N_OPEN__</b> char-id + <b>__N_ENTITY_OPEN__</b> entity-class + <b>__N_PALETTE_OPEN__</b> default-palette question(s) remain</span>
</header>
<main>

  <div class="warnbox">
    <b>Colours are expected to be wrong.</b> <code>docs/sfa3/animation-records.md</code>'s
    "Palette mismatch" section (<code>[MEASURED]</code> 2026-08-07) ruled out four candidate
    causes by rendering (wrong transparent index, a hidden header, a &plusmn;1 shift/rotation,
    the brightness nibble) and rejected a per-character colour alias as a fix that "explains
    nothing, keyed on a name with no mechanism." The live, <code>[OPEN]</code> hypothesis is that
    sprite sets are <b>ISM-paired</b> and this page may be applying a different ISM's palette than
    the one a table actually belongs to. Every one of the 22 answers already recorded here was made
    by <b>silhouette, proportion and pose</b> &mdash; not colour &mdash; and that is what this page
    asks you to judge by too. A "(silhouette / no palette)" option is the default; the palette
    dropdown past it is a manual override, never a derived value. Slots with a confirmed
    identification also carry a <b>default-palette</b> comparison below their card &mdash; six
    renders, one per ISM/button palette &mdash; asking whether the ISM-pairing hypothesis is
    actually the fix. A correct answer there needs the gi, the skin tone, AND the accent colours
    (headband, gloves, belt) to look right <i>together</i>, not just one area; if none of the six
    do, <b>NONE</b> is a real, useful answer, not a placeholder.
  </div>

  <div class="card">
    <h2>Answering as</h2>
    <p class="prompt">Recorded on every answer you save below (spec: <code>Answer.answered_by</code>).
      Fill it in before saving; left empty, answers are recorded as "unknown".</p>
    <input type="text" id="answeredBy" placeholder="your name or e-mail" style="min-width:260px">
  </div>

  <div id="grid"></div>

</main>

<div class="exportbar">
  <span id="pendingLine" class="rfoot">0 answer(s) saved this session, not yet exported.</span>
  <button class="btn primary" id="exportBtn">Export answers (.json)</button>
  <span class="rfoot">Downloads a file for <code>python3 tools/human_tasks.py --merge &lt;file&gt; --game __GAME__</code>. Nothing on this page ever sends data over the network.</span>
</div>

<script>
"use strict";
const DATA = __DATA_JSON__;

/* ---- tile blob (identical to tools/roster_contact_sheet.py's JS) ---- */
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
function pieceWH(size) { return [(size & 0x0F) + 1, (size >> 4) + 1]; }
function screenX(x, w, flip) { return flip ? -(x + w * 16) : x; }
// "0x00000"-style GFX-bank label -- matches tools/human_tasks.py's _page_hex()
// and the roster contact sheet's own formatting, so a page value reads the
// same way everywhere it is shown (card header, pagepick buttons, answers).
function pageHex(n) { return "0x" + n.toString(16).toUpperCase().padStart(5, "0"); }

const SILHOUETTE = [235, 235, 240];
function palRGB(hexstr) {
  if (hexstr === null) return null; // silhouette mode
  const out = new Array(16);
  for (let i = 0; i < 16; i++) {
    out[i] = [parseInt(hexstr[i * 3], 16) * 17, parseInt(hexstr[i * 3 + 1], 16) * 17, parseInt(hexstr[i * 3 + 2], 16) * 17];
  }
  return out;
}

/* ---- working answer buffer -- session state, exported on demand, never
   the source of record (spec section 6). localStorage is a crash-recovery
   backup of this SAME buffer, not a separate source. ---- */
const LS_KEY = "gouki-identify-" + DATA.game;
let SESSION_ANSWERS = {};
try { SESSION_ANSWERS = JSON.parse(localStorage.getItem(LS_KEY) || "{}"); } catch (e) { SESSION_ANSWERS = {}; }

function persistSession() {
  try { localStorage.setItem(LS_KEY, JSON.stringify(SESSION_ANSWERS)); } catch (e) { /* storage unavailable -- export still works */ }
  const n = Object.keys(SESSION_ANSWERS).length;
  document.getElementById("pendingLine").textContent =
    n + " answer(s) saved this session, not yet exported.";
}
persistSession();

document.getElementById("exportBtn").onclick = () => {
  const out = {
    _exported_by: "docs/sfa3/identify.html",
    _exported_at: new Date().toISOString(),
    game: DATA.game,
    answers: SESSION_ANSWERS,
  };
  const blob = new Blob([JSON.stringify(out, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = DATA.game + "-identify-answers-" + Date.now() + ".json";
  document.body.appendChild(a); a.click(); a.remove();
};

/* ---- one renderer, reused for a char_id_binding card AND its entity_class
   sibling (if any) -- same tile/piece data, different question ---- */
function makeRenderer(container, card, silhouetteOnly) {
  const selEl = container.querySelector("[data-anim]");
  const palSel = container.querySelector("[data-pal]");
  const canvas = container.querySelector("[data-canvas]");
  const ctx = canvas.getContext("2d");
  const fno = container.querySelector("[data-fno]");
  const pagepick = container.querySelector("[data-pagepick]");
  const piececountEl = container.querySelector("[data-piececount]");

  const VIZ = { anim: 0, frame: 0, flip: false, pal: 0, page: card.page };
  const palOptions = [{ label: "(silhouette / no palette)", hex: null }, ...DATA.palettes.map(p => ({ label: p[0], hex: p[2] }))];

  selEl.innerHTML = card.anims.map((a, i) =>
    '<option value="' + i + '">#' + a.i + ' &middot; ' + a.frames.length + 'f &middot; ' + a.firstFramePieces + 'pc</option>').join("")
    || '<option>(no entries)</option>';
  palSel.innerHTML = palOptions.map((p, i) => '<option value="' + i + '">' + (i === 0 ? p.label : (i) + '. ' + p.label) + '</option>').join("");
  palSel.value = "0";

  pagepick.innerHTML = DATA.pages.map(p =>
    '<button type="button" class="btn small' + (p === card.page ? ' on' : '') + '" data-p="' + p + '">0x' + p.toString(16).toUpperCase().padStart(5, "0") + '</button>').join("");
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
    if (VIZ.anim === 0 && card.altPages[String(pageWanted)]) return card.altPages[String(pageWanted)];
    return null;
  }

  function draw() {
    const anim = card.anims[VIZ.anim];
    if (!anim) { ctx.clearRect(0, 0, canvas.width, canvas.height); fno.textContent = "f 0/0"; piececountEl.textContent = "0 pieces"; return; }
    const framesAtPage = currentFrames(VIZ.page);
    const frames = framesAtPage || anim.frames;
    VIZ.frame = Math.max(0, Math.min(VIZ.frame, frames.length - 1));
    const frame = frames[VIZ.frame];
    const palEntry = palOptions[VIZ.pal];
    const pal = palRGB(palEntry.hex);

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
    const maxH = 300;
    if (cssH > maxH) { S = (maxH - pad * 2) / worldH; cssH = maxH; }
    S = Math.max(S, 2);
    cssH = worldH * S + pad * 2;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(cssW * dpr); canvas.height = Math.round(cssH * dpr);
    canvas.style.width = "100%"; canvas.style.height = "auto";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const css = (n, fb) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || fb;
    ctx.fillStyle = css("--surface-2", "#1c1428"); ctx.fillRect(0, 0, cssW, cssH);
    const offX = pad + (cssW - pad * 2 - worldW * S) / 2;
    const X0 = x0, Y0 = y0;

    const fw = Math.max(1, Math.round(worldW)), fh = Math.max(1, Math.round(worldH));
    const fc = document.createElement("canvas"); fc.width = fw; fc.height = fh;
    const fx = fc.getContext("2d");
    const img = fx.createImageData(fw, fh);
    for (const [tile, size, x, y, ctrl] of frame.pieces) {
      const [w, h] = pieceWH(size);
      const sx = screenX(x, w, VIZ.flip);
      for (let dy = 0; dy < h; dy++) for (let dx = 0; dx < w; dx++) {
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
          const c = pal ? pal[v] : SILHOUETTE;
          const o = (dyp * fw + dxp) * 4;
          img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
        }
      }
    }
    fx.putImageData(img, 0, 0);
    const sm = ctx.imageSmoothingEnabled; ctx.imageSmoothingEnabled = false;
    ctx.drawImage(fc, 0, 0, fw, fh, offX, pad, fw * S, fh * S);
    ctx.imageSmoothingEnabled = sm;

    fno.textContent = "f " + (VIZ.frame + 1) + "/" + frames.length;
    piececountEl.textContent = frame.pieces.length + " pieces";
  }

  selEl.addEventListener("change", () => { VIZ.anim = +selEl.value; VIZ.frame = 0; draw(); });
  container.querySelector("[data-prev]").onclick = () => {
    const n = (currentFrames(VIZ.page) || card.anims[VIZ.anim].frames).length;
    VIZ.frame = ((VIZ.frame - 1) % n + n) % n; draw();
  };
  container.querySelector("[data-next]").onclick = () => {
    const n = (currentFrames(VIZ.page) || card.anims[VIZ.anim].frames).length;
    VIZ.frame = (VIZ.frame + 1) % n; draw();
  };
  container.querySelector("[data-flip]").onclick = (ev) => { VIZ.flip = !VIZ.flip; ev.target.classList.toggle("on", VIZ.flip); draw(); };
  palSel.addEventListener("change", () => { VIZ.pal = +palSel.value; draw(); });
  window.addEventListener("resize", draw);
  draw();
  // Exposed so buildAnswerBox can record the GFX bank actually on screen
  // when an answer is saved -- VIZ.page changes live as the pagepick
  // buttons are clicked, so this must be a live reference, not a snapshot.
  return VIZ;
}

const STEPPER_HTML =
  '<div class="rbar">' +
    '<select class="rsel" data-anim></select>' +
    '<button type="button" class="btn small" data-prev>&#9664;</button>' +
    '<button type="button" class="btn small" data-next>&#9654;</button>' +
    '<span data-fno>f 1/1</span>' +
  '</div>' +
  '<div class="rbar">' +
    '<label>pal <select data-pal style="max-width:190px"></select></label>' +
    '<span class="pagepick" data-pagepick></span>' +
    '<button type="button" class="btn small" data-flip>flip</button>' +
  '</div>' +
  '<div class="rcanvasbox"><canvas class="rcanvas" data-canvas></canvas></div>' +
  '<div class="rfoot" data-piececount></div>';

/* ---- answer UI: shared between char_id_binding and entity_class tasks ---- */
function statusOf(task) {
  if (!task) return "unanswered";
  if (SESSION_ANSWERS[task.id]) return "pending";
  return task.status;
}

function existingAnswerHtml(task) {
  if (!task || !task.answer) return "";
  const a = task.answer;
  const valCls = (a.value === "NONE" || a.value === "UNSURE") ? " val-" + a.value : "";
  return '<div class="existing">' +
    'recorded: <b class="' + valCls.trim() + '">' + a.value + '</b> &middot; confidence <b>' + a.confidence + '</b>' +
    (a.page ? ' &middot; page <b>' + a.page + '</b>' : '') +
    ' &middot; ' + a.answered_by + ' &middot; ' + a.answered_at +
    (a.note ? '<br>note: ' + a.note.replace(/</g, "&lt;") : "") +
    '</div>';
}

// `getPage`, if given, returns the GFX-bank int (0x00000/0x10000/0x20000/
// 0x30000) actually on screen when an answer is saved -- for char_id_binding/
// entity_class this is the SHARED card renderer's live VIZ.page (so clicking
// a different pagepick button before answering is reflected, not the
// generator's default); for default_palette there is no page control (the
// six renders are fixed at generation time), so callers pass a function
// returning that fixed page. Recording it closes the ambiguity
// tools/roster_contact_sheet.py's BANK_TABLE-disagreement finding named:
// "the user made all 22 roster identifications on whatever was default."
function buildAnswerBox(task, getPage) {
  if (!task) return "";
  const st = statusOf(task);
  const box = document.createElement("div");
  box.className = "answerbox";
  const pending = SESSION_ANSWERS[task.id];
  const already = task.answer;
  box.innerHTML =
    '<div class="prompt">' + task.prompt.replace(/</g, "&lt;") + '</div>' +
    (already ? existingAnswerHtml(task) : "") +
    (st === "undecodable" ? '<div class="rfoot">undecodable: ' +
      (task.stimulus[0].decode_error || "").replace(/</g, "&lt;") + '</div>' : "");
  if (st === "undecodable") return box;

  const editing = document.createElement("div");
  editing.style.display = (already && !pending) ? "none" : "flex";
  editing.style.flexDirection = "column";
  editing.style.gap = "6px";

  const candWrap = document.createElement("div");
  candWrap.className = "candgrid";
  const initial = pending ? pending.value : "";
  task.candidates.forEach(c => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "candbtn" + (["NONE", "UNSURE"].includes(c) ? " specialbtn" : "") + (c === initial ? " sel" : "");
    b.textContent = c;
    b.dataset.val = c;
    b.onclick = () => {
      candWrap.querySelectorAll(".candbtn").forEach(x => x.classList.toggle("sel", x === b));
    };
    candWrap.appendChild(b);
  });

  const confWrap = document.createElement("div");
  confWrap.className = "conf";
  const confName = "conf-" + task.id;
  ["certain", "probable", "hedged"].forEach(c => {
    const id = confName + "-" + c;
    const label = document.createElement("label");
    label.innerHTML = '<input type="radio" name="' + confName + '" id="' + id + '" value="' + c + '"' +
      ((pending ? pending.confidence : "certain") === c ? " checked" : "") + '> ' + c;
    confWrap.appendChild(label);
  });

  const note = document.createElement("textarea");
  note.placeholder = "optional note";
  note.value = pending ? (pending.note || "") : "";

  const saveRow = document.createElement("div");
  saveRow.className = "rbar";
  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  saveBtn.className = "btn small primary";
  saveBtn.textContent = already ? "Save correction" : "Save answer";
  const cancelBtn = document.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "btn small";
  cancelBtn.textContent = "cancel";
  cancelBtn.style.display = already ? "" : "none";
  cancelBtn.onclick = () => { editing.style.display = "none"; };
  saveRow.appendChild(saveBtn);
  if (already) saveRow.appendChild(cancelBtn);

  saveBtn.onclick = () => {
    const sel = candWrap.querySelector(".candbtn.sel");
    if (!sel) { alert("pick a candidate (including NONE or UNSURE) before saving"); return; }
    const confEl = confWrap.querySelector("input:checked");
    // getPage() returns either the live renderer's page (an int, for
    // char_id_binding/entity_class) or an already-formatted "0x00000"
    // string (default_palette's fixed per-task page) -- normalise either
    // shape to the same display string here, once.
    const rawPage = getPage ? getPage() : null;
    SESSION_ANSWERS[task.id] = {
      value: sel.dataset.val,
      confidence: confEl ? confEl.value : "certain",
      page: rawPage === null ? null : (typeof rawPage === "number" ? pageHex(rawPage) : rawPage),
      answered_by: document.getElementById("answeredBy").value || "unknown",
      answered_at: new Date().toISOString(),
      note: note.value,
    };
    persistSession();
    refreshCardChrome(task.id);
  };

  editing.appendChild(candWrap);
  editing.appendChild(confWrap);
  editing.appendChild(note);
  editing.appendChild(saveRow);
  box.appendChild(editing);

  if (already && !pending) {
    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn small";
    editBtn.textContent = "change answer";
    editBtn.onclick = () => { editing.style.display = "flex"; editBtn.style.display = "none"; };
    box.appendChild(editBtn);
  }
  return box;
}

const CARD_CHROME = {}; // task.id -> {el, task, extraClass}
function refreshCardChrome(taskId) {
  const rec = CARD_CHROME[taskId];
  if (!rec) return;
  const st = statusOf(rec.task);
  rec.el.className = "tcard " + st + (rec.extraClass || "");
  const badge = rec.el.querySelector("[data-statusbadge]");
  if (badge) { badge.className = "badge " + st; badge.textContent = st.toUpperCase(); }
}

/* ---- build the grid ---- */
const grid = document.getElementById("grid");
for (const card of DATA.cards) {
  const el = document.createElement("div");
  const task = card.task;
  const st = statusOf(task);
  // A card carrying a default_palette comparison task spans the full grid
  // row -- six side-by-side renders need real width, not the ~460px a
  // single-sprite card gets (spec: "large enough to judge skin tone").
  const extraClass = card.paletteTask ? " wide" : "";
  el.className = "tcard " + st + extraClass;
  el.innerHTML =
    '<div class="thead"><span class="tidx">#' + card.idx + '</span>' +
    '<span data-statusbadge class="badge ' + st + '">' + st.toUpperCase() + '</span>' +
    '<span class="rfoot">table 0x' + card.addr.toString(16).toUpperCase() + ' &middot; ' +
      card.stats.entries + ' entries &middot; page 0x' + card.page.toString(16).toUpperCase().padStart(5, "0") + '</span></div>' +
    STEPPER_HTML;
  grid.appendChild(el);
  // VIZ is the live renderer state -- card.page is only the GENERATOR's
  // default, but the pagepick buttons let a human switch banks before
  // answering, and it's VIZ.page (not card.page) that reflects what they
  // actually looked at.
  const VIZ = makeRenderer(el, card);
  const getVizPage = () => VIZ.page;

  const answerBox = buildAnswerBox(task, getVizPage);
  if (answerBox) el.appendChild(answerBox);
  if (task) CARD_CHROME[task.id] = { el, task, extraClass };

  if (card.entityTask) {
    const et = card.entityTask;
    const wrap = document.createElement("div");
    wrap.className = "entitybox";
    wrap.innerHTML = '<h3>Also asked: is this a character at all?</h3>';
    const etBox = buildAnswerBox(et, getVizPage);
    wrap.appendChild(etBox);
    el.appendChild(wrap);
    CARD_CHROME[et.id] = { el, task: et, extraClass };
  }

  if (card.paletteTask) {
    const pt = card.paletteTask;
    // Fixed at generation time -- no page control on this comparison (all
    // six renders share one page), so the page recorded on an answer is
    // always this one. Stated visibly, not just baked silently into the
    // evidence hash: an answer must never be ambiguous about what was seen.
    const ptPage = (pt.stimulus[0] && pt.stimulus[0].page) || null;
    const getPtPage = () => ptPage;
    const wrap = document.createElement("div");
    wrap.className = "palettebox";
    wrap.innerHTML = '<h3>Also asked: which is the default body palette?' +
      (ptPage ? ' <span class="rfoot">(all six rendered at page ' + ptPage + ')</span>' : '') +
      '</h3>';
    const compare = document.createElement("div");
    compare.className = "palette-compare";
    pt.stimulus.forEach(s => {
      const parts = (s.palette_ref || "?").split(":");
      const label = parts.length > 2 ? parts.slice(2).join(":") : (s.palette_ref || "?");
      const item = document.createElement("div");
      item.className = "palette-item";
      if (s.image_b64) {
        const img = document.createElement("img");
        img.src = "data:image/png;base64," + s.image_b64;
        img.alt = label;
        item.appendChild(img);
      } else {
        const missing = document.createElement("div");
        missing.className = "palette-missing";
        missing.textContent = "undecodable";
        item.appendChild(missing);
      }
      const labelEl = document.createElement("div");
      labelEl.className = "palette-label";
      labelEl.textContent = label;
      item.appendChild(labelEl);
      compare.appendChild(item);
    });
    wrap.appendChild(compare);
    const ptBox = buildAnswerBox(pt, getPtPage);
    wrap.appendChild(ptBox);
    el.appendChild(wrap);
    CARD_CHROME[pt.id] = { el, task: pt, extraClass };
  }
}
</script>
</body>
</html>
"""


def build(game: str = "sfa3") -> Path:
    data = build_page_data(game)
    html = render_html(data).replace("__GAME__", game)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(html, encoding="utf-8")
    return OUT_PATH


def main() -> int:
    path = build()
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

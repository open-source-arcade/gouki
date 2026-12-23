#!/usr/bin/env python3
"""Every VSAV palette, read from the ROM, with structured names -- and a viewer for them.

    python3 tools/vsav_palettes.py --write     # games/vsav/palettes.json + docs/vsav/vsav-palettes.html
    python3 tools/vsav_palettes.py --check     # both must equal a fresh generation (in check_all)
    python3 tools/vsav_palettes.py --check --sabotage   # perturb one colour: MUST exit 1

WHERE THE COLOURS COME FROM. PalMod's VSAV definitions (games/vsav/sources/palmod-vsav.json, imported by
tools/palmod_import.py) name 4,194 palettes by offset into the program ROM file vm3.10b; the vsavj set's file is
vm3j.10b with every offset +0xF4 (PalMod's CRC variant shift). The words are read little-endian from the file,
which is the convention docs/vsav/vsav-sprites.html renders with -- [MEASURED] all 18 of its ROM_PALS palettes equal
these words in DIRECT order (16 of 16 words each; none reversed, unlike SFA3 -- cps2/anim.py rom_palette_hex). Each
colour is 0xBRGB with the brightness nibble 0 in ROM; it is shown as R, G, B nibbles x 17. WHICH WORD IS DRAWN [OBSERVED]:
a pixel of decoded index v is drawn in ROM word (16 - v) % 16 -- word 0 is the line's header and never drawn, word 1
is the outline (the same rule SFA3 measured, cps2/anim.py rom_palette_hex). See the wiki palettes page.

NAMES. PalMod's own label is kept verbatim (`palmod_name`) and split into parts a reader can use:
  owner      the character (or "Stages" / "Bonus Palettes" ...)
  button     LP..AK: which colour SET -- the one chosen by picking the character with that button (PalMod "Button
             Labels"); PP/KK are two-button picks, AP/AK all three
  kind       body | effect-on-character | portrait | intro | move-or-part | unidentified | status | stage | ui
  subject    what the palette colours (the move, part, effect, portrait), from PalMod's label
  stage_code PalMod's <depth>BG.<layer>.<variant>.<frame> stage code, decoded (PalMod KB "Stage Naming Convention")
  pretty     one readable line built from the above
UNNAMED. Inside the region PalMod covers, any 32-byte line PalMod does not name whose 15 colour words all have a 0
brightness nibble is listed as `unnamed` -- it LOOKS like palette data; what uses it is not established. Each carries
its `run` (consecutive unnamed lines), the named palettes `between` which it sits, and an `owner` only when both
neighbours have the same owner (a hint from position, not an identification).
"""
import argparse
import html
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import roms  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

PALMOD = ROOT / "games" / "vsav" / "sources" / "palmod-vsav.json"
OUT_JSON = ROOT / "games" / "vsav" / "palettes.json"
OUT_HTML = ROOT / "docs" / "vsav" / "vsav-palettes.html"
ROM_FILE = "vm3j.10b"            # vsavj's copy of PalMod's vm3.10b
VARIANT_SHIFT = 0xF4             # PalMod rom_offset_shift for "Vampire Savior (CPS2 Japan 970519)"
FILE_CPU_BASE = 0x380000         # vm3j.10b is the eighth 512 KB program ROM: maincpu 0x380000..0x3FFFFF
BUTTONS = ["LP", "MP", "HP", "LK", "MK", "HK", "PP", "KK", "AP", "AK"]
EFFECTS = {"Poisoned": "poisoned", "Zapped": "electrocuted (zapped)", "Burned": "burned",
           "Pharaoh's Curse": "under Anakaris's Pharaoh's Curse", "Midnight Bliss": "turned by Demitri's Midnight Bliss"}
PORTRAITS = ("Select Portrait", "Win Portrait")
INTROS = ("Intro", "Intro/Outro")
UNIDENTIFIED = ("Unknown Extra", "Unused 1", "Unused 2")
STAGE_CODE = re.compile(r"^(\d+|SS)(BG)?\.(\d+)\.(\d+)\.(\d+)$")


def classify(p):
    """PalMod row -> the structured name parts (see the module docstring)."""
    ch, grp, nm = p["character"], p["group"], p["name"]
    out = {"owner": ch, "button": None, "kind": None, "subject": None, "stage_code": None}
    if grp in BUTTONS:
        out["button"] = grp
        rest = nm.split(" ", 1)[1] if nm.startswith(grp + " ") else nm
        if rest == ch:
            out.update(kind="body", subject=ch)
        elif rest in EFFECTS:
            out.update(kind="effect-on-character", subject=rest)
        elif rest in PORTRAITS:
            out.update(kind="portrait", subject=rest)
        elif rest in INTROS:
            out.update(kind="intro", subject=rest)
        elif rest in UNIDENTIFIED:
            out.update(kind="unidentified", subject=rest)
        else:
            out.update(kind="move-or-part", subject=rest)
    elif grp == "Status Effects":
        out.update(kind="status", subject=nm)
    elif ch == "Stages":
        m = STAGE_CODE.match(nm)
        out.update(kind="stage", subject=grp)
        if m:
            depth, _bg, layer, variant, frame = m.groups()
            out["stage_code"] = {"code": nm, "depth": depth, "layer": int(layer), "variant": int(variant), "frame": int(frame)}
    else:
        out.update(kind="ui", subject=grp)
    return out


def pretty(p, c):
    k = c["kind"]
    if k == "body":
        return "%s — colour set %s: body" % (c["owner"], c["button"])
    if k == "effect-on-character":
        return "%s — colour set %s: when %s" % (c["owner"], c["button"], EFFECTS[c["subject"]])
    if k in ("portrait", "intro", "move-or-part", "unidentified"):
        return "%s — colour set %s: %s" % (c["owner"], c["button"], c["subject"])
    if k == "stage" and c["stage_code"]:
        s = c["stage_code"]
        if s["depth"] == "SS":
            return "%s — scrolling/select palette, variant %d, frame %d" % (c["subject"], s["variant"], s["frame"])
        return "%s — %s-colour bank, layer %d, variant %d, frame %d" % (c["subject"], s["depth"], s["layer"], s["variant"], s["frame"])
    return "%s — %s: %s" % (c["owner"], c["subject"], p["name"])


def colours(rom, off, n):
    words = [int.from_bytes(rom[off + 2 * i:off + 2 * i + 2], "little") for i in range(n)]
    return words


def build():
    pm = json.loads(PALMOD.read_text())
    rom = zipfile.ZipFile(roms.rom_zip(load_pack("vsav"))).read(ROM_FILE)
    units = {u["unit_index"]: u for u in pm["units"]}
    rows, covered = [], set()
    for i, p in enumerate(pm["palettes"]):
        shift = VARIANT_SHIFT + (units.get(p["unit_index"], {}).get("rom_shift") or 0)
        off = p["file_offset"] + shift
        n = p["byte_length"] // 2
        words = colours(rom, off, n)
        covered.update(range(off, off + p["byte_length"]))
        c = classify(p)
        rows.append({
            "id": i, "source": "palmod", "palmod_name": p["name"], "group": p["group"], "array": p["array"],
            **c, "pretty": pretty(p, c),
            "file_offset": "0x%05X" % off, "cpu_address": "0x%06X" % (FILE_CPU_BASE + off),
            "colors": n, "words": "".join("%04X" % w for w in words),
            "sprite_set": p.get("image_set_name"),
        })
    lo = min(p["file_offset"] for p in pm["palettes"]) + VARIANT_SHIFT
    hi = max(p["end_offset"] for p in pm["palettes"]) + VARIANT_SHIFT
    unnamed = 0
    for off in range(lo, hi, 0x20):
        if any(o in covered for o in range(off, off + 0x20)):
            continue
        words = colours(rom, off, 16)
        if all(w < 0x1000 for w in words[1:]) and any(words[1:]):
            unnamed += 1
            rows.append({
                "id": len(rows), "source": "unnamed", "palmod_name": None, "group": None, "array": None,
                "owner": None, "button": None, "kind": "unnamed", "subject": None, "stage_code": None,
                "pretty": "unnamed line at 0x%06X (looks like palette data; not in PalMod)" % (FILE_CPU_BASE + off),
                "file_offset": "0x%05X" % off, "cpu_address": "0x%06X" % (FILE_CPU_BASE + off),
                "colors": 16, "words": "".join("%04X" % w for w in words), "sprite_set": None,
            })
    # each unnamed line: the run it belongs to (consecutive unnamed lines) and the named palettes either side
    named = sorted((int(r["file_offset"], 16), r) for r in rows if r["source"] == "palmod")
    offs = [o for o, _ in named]
    import bisect
    run, prev_off = 0, None
    for r in rows:
        if r["source"] != "unnamed":
            continue
        o = int(r["file_offset"], 16)
        if prev_off is None or o != prev_off + 0x20:
            run += 1
        prev_off = o
        i = bisect.bisect_left(offs, o)
        before = named[i - 1][1] if i > 0 else None
        after = named[i][1] if i < len(named) else None
        r["run"] = run
        r["between"] = [before["pretty"] if before else None, after["pretty"] if after else None]
        r["owner"] = before["owner"] if before and after and before["owner"] == after["owner"] else None
        r["pretty"] = "unnamed line at %s, between %s and %s" % (r["cpu_address"], r["between"][0], r["between"][1])
    meta = {"_generator": "tools/vsav_palettes.py", "rom_file": ROM_FILE, "variant_shift": "0x%X" % VARIANT_SHIFT,
            "cpu_base": "0x%06X" % FILE_CPU_BASE, "word_order": "a pixel of decoded index v (0 = empty) is drawn in ROM word (16 - v) % 16; word 0 is the line's header, never drawn; word 1 is the outline",
            "named": len(pm["palettes"]), "unnamed_lines": unnamed, "unnamed_runs": run,
            "region": ["0x%05X" % lo, "0x%05X" % hi]}
    return {"meta": meta, "palettes": rows}


HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VSAV Palettes</title>
<style>
:root{--bg:#0f0d14;--panel:#1a1622;--ink:#e9e4f2;--dim:#9a90ad;--line:#2d2638;--acc:#c03a5a;--acc2:#e0b050}
@media (prefers-color-scheme: light){:root:not([data-theme="dark"]){--bg:#f6f3f8;--panel:#fff;--ink:#1d1726;--dim:#6b6178;--line:#ddd5e6;--acc:#a8213f;--acc2:#9a6b00}}
:root[data-theme="light"]{--bg:#f6f3f8;--panel:#fff;--ink:#1d1726;--dim:#6b6178;--line:#ddd5e6;--acc:#a8213f;--acc2:#9a6b00}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 system-ui,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--panel);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
h1{font-size:16px;margin:0 12px 0 0;color:var(--acc)}
input,select,button{background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:6px 8px;font:inherit}
input[type=search]{flex:1 1 220px;min-width:0}
#count{color:var(--dim);font-size:12px}
main{padding:12px 16px;display:grid;gap:6px}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 10px;cursor:pointer}
.row:hover{border-color:var(--acc)}
.name{font-weight:600;overflow-wrap:anywhere}.sub{color:var(--dim);font-size:12px;overflow-wrap:anywhere}
.sw{display:flex;flex-wrap:wrap;gap:1px;grid-column:1/-1}.sw span{width:18px;height:18px;border-radius:2px;display:inline-block}
.sw span.t{background:repeating-conic-gradient(#888 0 25%,#ccc 0 50%) 0/8px 8px;opacity:.5}
.tag{font-size:11px;padding:1px 6px;border-radius:10px;border:1px solid var(--line);color:var(--dim);white-space:nowrap}
.tag.unnamed{color:var(--acc2);border-color:var(--acc2)}
#detail{position:fixed;inset:auto 0 0 0;max-height:55vh;overflow:auto;background:var(--panel);border-top:2px solid var(--acc);padding:12px 16px;display:none;z-index:3}
#detail.on{display:block}#detail table{border-collapse:collapse;font:12px ui-monospace,monospace}
#detail td{padding:2px 8px;border-bottom:1px solid var(--line)}#detail .big{width:40px;height:22px;border-radius:3px;display:inline-block;vertical-align:middle}
.k{color:var(--dim)}
</style></head><body>
<header><h1>VSAV Palettes</h1>
<input type="search" id="q" placeholder="search name, move, address…">
<select id="owner"><option value="">all owners</option></select>
<select id="kind"><option value="">all kinds</option></select>
<select id="button"><option value="">any colour set</option></select>
<label class="sub"><input type="checkbox" id="byuse"> colours by use</label>
<select id="used"><option value="">any use</option><option value="m">measured use</option><option value="any">any use data</option></select>
<button id="theme" title="toggle light/dark">◐</button>
<span id="count"></span></header>
<main id="list"></main>
<div id="detail"></div>
<script>
const DATA = __DATA__;
const P = DATA.palettes;
const col = h => { const w = parseInt(h, 16); const r = (w >> 8) & 15, g = (w >> 4) & 15, b = w & 15; return `rgb(${r*17},${g*17},${b*17})`; };
const words = p => p.words.match(/.{4}/g);
const opt = (sel, vals) => vals.forEach(v => { const o = document.createElement('option'); o.value = o.textContent = v; sel.appendChild(o); });
opt(owner, [...new Set(P.map(p => p.owner).filter(Boolean))]);
opt(kind, [...new Set(P.map(p => p.kind))]);
opt(button, ['LP','MP','HP','LK','MK','HK','PP','KK','AP','AK']);
try { const t = localStorage.getItem('pal-theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
theme.onclick = () => { const d = document.documentElement; d.dataset.theme = d.dataset.theme === 'light' ? 'dark' : 'light'; try { localStorage.setItem('pal-theme', d.dataset.theme); } catch (e) {} };
const U = DATA.usage || {};
function swatches(p) {
  const ws = words(p), u = U[p.id];
  let idx = ws.map((w, i) => i);
  if (byuse.checked && u && ws.length === 16) idx = [0].concat(u.order);
  return idx.map(i => (i % 16 === 0) ? `<span class="t" title="word 0: the line's header, never drawn (empty pixels)"></span>` : `<span style="background:${col(ws[i])}" title="${i}: ${ws[i]}${i % 16 === 1 ? ' (the outline)' : ''}${u ? ' -- ' + (u.px[String(i)] || 0) + ' px' : ''}"></span>`).join('');
}
function render() {
  const q = document.getElementById('q').value.toLowerCase(), o = owner.value, k = kind.value, b = button.value;
  const us = used.value;
  const hits = P.filter(p => (!o || p.owner === o) && (!k || p.kind === k) && (!b || p.button === b) &&
    (!us || (U[p.id] && (us === 'any' || U[p.id].basis.startsWith('measured')))) &&
    (!q || [p.pretty, p.palmod_name, p.cpu_address, p.file_offset, p.subject, p.group].join(' ').toLowerCase().includes(q)));
  count.textContent = `${hits.length} of ${P.length}`;
  list.innerHTML = hits.slice(0, 600).map(p => `<div class="row" data-id="${p.id}"><div><div class="name">${esc(p.pretty)}</div>
    <div class="sub">${p.palmod_name ? 'PalMod: ' + esc(p.palmod_name) + ' · ' : ''}${p.cpu_address} · ${p.colors} colours</div></div>
    <span class="tag ${p.kind === 'unnamed' ? 'unnamed' : ''}">${p.kind}${U[p.id] ? ' · ' + U[p.id].tiles + ' tiles' : ''}</span><div class="sw">${swatches(p)}</div></div>`).join('') +
    (hits.length > 600 ? `<div class="sub">showing 600 of ${hits.length} — narrow the search</div>` : '');
}
function esc(s) { return String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
list.onclick = e => { const r = e.target.closest('.row'); if (!r) return; const p = P[+r.dataset.id];
  detail.innerHTML = `<b>${esc(p.pretty)}</b> <button onclick="detail.classList.remove('on')">close</button>
  <p class="k">PalMod label: ${esc(p.palmod_name || '—')} · group ${esc(p.group || '—')} · array ${esc(p.array || '—')}<br>
  maincpu ${p.cpu_address} · ${DATA.meta.rom_file} offset ${p.file_offset} · sprite set ${esc(p.sprite_set || '—')}</p>
  ${U[p.id] ? `<p class="k">USE (${esc(U[p.id].basis)}): ${U[p.id].tiles} tiles${U[p.id].frames ? ', drawn on ' + U[p.id].frames + ' tile-frames' : ''}; indexes by use ${U[p.id].order.join(' ')}${U[p.id].tile_ids ? '<br>tiles: ' + U[p.id].tile_ids.join(' ') : ''}</p>` : '<p class="k">use: not seen yet (absent, not unused)</p>'}
  <table>${words(p).map((w, i) => `<tr><td class="k">${i}</td><td>${i % 16 === 0 ? '<span class="big t"></span> header (never drawn)' : `<span class="big" style="background:${col(w)}"></span>`}</td><td>${w}</td><td>${i % 16 === 0 ? '' : '#' + col(w).match(/\d+/g).map(x => (+x).toString(16).padStart(2,'0')).join('')}</td></tr>`).join('')}</table>`;
  detail.classList.add('on'); };
['q','owner','kind','button','used','byuse'].forEach(id => document.getElementById(id).addEventListener('input', render));
render();
</script></body></html>
"""


USAGE_MEASURED = ROOT / "games" / "vsav" / "palette-usage-measured.json"
USAGE_METADATA = ROOT / "games" / "vsav" / "palette-usage.json"


def usage_for_viewer():
    """palette id -> what the viewer shows about use: MEASURED (palette census) wins over BY-METADATA (the
    character's animation pixels attached to its body palettes). Only the viewer embeds this; palettes.json does
    not, so the census join (which reads palettes.json) never depends on its own output."""
    out = {}
    if USAGE_METADATA.exists():
        for pid, u in json.loads(USAGE_METADATA.read_text()).get("per_palette", {}).items():
            out[pid] = {"basis": "by metadata (the character's animations)", "tiles": u["tiles"],
                        "order": u["order_by_use"], "px": u["pixels_by_word"]}
    if USAGE_MEASURED.exists():
        for pid, u in json.loads(USAGE_MEASURED.read_text()).get("per_palette", {}).items():
            out[pid] = {"basis": "measured (palette census)" + (" -- ambiguous: identical palettes" if u["ambiguous"] else ""),
                        "tiles": u["tile_count"], "frames": u["frames"], "order": u["order_by_use"],
                        "px": u["pixels_by_word"], "tile_ids": list(u["tiles"])[:200]}
    return out


def render_html(data):
    view = dict(data, usage=usage_for_viewer())
    return HTML.replace("__DATA__", json.dumps(view, separators=(",", ":")))


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    data = build()
    if a.sabotage:
        w = data["palettes"][0]["words"]
        data["palettes"][0]["words"] = w[:4] + ("0000" if w[4:8] != "0000" else "0FFF") + w[8:]
    js = json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n"
    ht = render_html(data)
    if a.write:
        OUT_JSON.write_text(js)
        OUT_HTML.write_text(ht)
        m = data["meta"]
        print("wrote %s and %s: %d named + %d unnamed lines" % (OUT_JSON.relative_to(ROOT), OUT_HTML.relative_to(ROOT), m["named"], m["unnamed_lines"]))
        return 0
    bad = [p.relative_to(ROOT) for p, t in ((OUT_JSON, js), (OUT_HTML, ht)) if not p.exists() or p.read_text() != t]
    for b in bad:
        print("vsav_palettes: %s differs from a fresh generation (run --write)" % b)
    print("vsav_palettes %s" % ("ok" if not bad else "FAIL"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

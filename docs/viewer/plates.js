/* Names as the games draw them. Wherever a character's name turns up as text, on the page or on a canvas, the game's own picture of it goes in its place.
   The pictures are data/names.js: { game: { name: [PNG, width, height, times: how much larger it has to be to be read] } }, by tools/name_plates.py. A name without one stays text, and so does one inside the name of a move (keep). */
"use strict";
const Plates = (() => {
  const all = {}, kept = {}, rules = {}, pics = new Map(); let now = null;
  const plain = t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), longest = l => [...l].sort((a, b) => b.length - a.length).map(plain).join("|");
  function rule(game) {
    if (!(game in rules)) { const names = Object.keys(all[game] || {}), k = kept[game] || new Set(); rules[game] = names.length ? new RegExp((k.size ? "(?:" + longest(k) + ")|" : "") + "(?<![\\w-])(" + longest(names) + ")(?![\\w-])", "g") : null; }
    return rules[game];
  }
  /* -> [text or { name, png, w, h, n }], or null when no name is in it */
  function split(text, game = now) {
    const r = rule(game), out = []; let at = 0; if (!r) return null;
    for (const m of text.matchAll(r)) if (m[1]) { const [png, w, h, n] = all[game][m[1]]; if (m.index > at) out.push(text.slice(at, m.index)); out.push({ name: m[1], png, w, h, n }); at = m.index + m[0].length; }
    if (!out.length) return null;
    if (at < text.length) out.push(text.slice(at));
    return out;
  }
  function keep(game, phrases) {
    const names = Object.keys(all[game] || {}), k = kept[game] ||= new Set(), n = k.size;
    for (const t of phrases) if (names.some(x => t !== x && t.includes(x))) k.add(t);
    if (k.size !== n) delete rules[game];
  }

  const not = "option, script, style, textarea, title, .plate";
  function swap(node) {
    if (node.nodeType === 1) { if (node.matches(not)) return; const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), list = []; while (walk.nextNode()) list.push(walk.currentNode); list.forEach(swap); return; }
    const up = node.nodeType === 3 && node.parentElement; if (!up || up.closest(not)) return;
    const from = up.closest("[data-names]"), parts = split(node.data, from ? from.dataset.names : now); if (!parts) return;
    const out = []; for (const p of parts) {
      if (typeof p === "string") { const last = out[out.length - 1], tail = last && last.nodeType ? p.match(/^\S*/)[0] : ""; if (tail) { const s = document.createElement("span"); s.className = "whole"; s.append(last, tail); out[out.length - 1] = s; } out.push(p.slice(tail.length)); continue; }      /* no new line between a name and its 's */
      const i = new Image(); i.className = "plate"; i.alt = p.name; i.src = p.png; i.style.setProperty("--w", p.w); i.style.setProperty("--h", p.h); i.style.setProperty("--n", p.n); out.push(i);
    }
    node.replaceWith(...out);
  }
  const watch = root => new MutationObserver(l => l.forEach(m => m.addedNodes.forEach(n => n.isConnected && swap(n)))).observe(root, { childList: true, subtree: true });

  /* the same on a canvas: how wide, and from x on, around the line y */
  const width = (cx, text, cap = 9) => (split(text) || [text]).reduce((n, p) => n + (typeof p === "string" ? cx.measureText(p).width : p.w * Math.min(cap, p.n)), 0);
  function write(cx, text, x, y, most = Infinity, cap = 9, back = "") {
    const squeeze = Math.min(1, most / width(cx, text, cap)); cx.save(); cx.translate(x, y); cx.scale(squeeze, 1); cx.textAlign = "start"; cx.textBaseline = "middle"; cx.imageSmoothingEnabled = false; let at = 0;
    for (const p of split(text) || [text]) {
      if (typeof p === "string") { cx.fillText(p, at, 0); at += cx.measureText(p).width; continue; }
      const pic = pics.get(p.png); const n = Math.min(cap, p.n), w = p.w * n, h = p.h * n, top = -Math.round(h / 2); if (back) { const ink = cx.fillStyle; cx.fillStyle = back; cx.fillRect(Math.round(at) - 2, top - 1, w + 4, h + 2); cx.fillStyle = ink; }
      if (pic && pic.complete && pic.naturalWidth) cx.drawImage(pic, Math.round(at), top, w, h); at += w;
    }
    cx.restore();
  }
  function use(game) {
    if (now === game) return; now = game;
    for (const [png] of Object.values(all[game] || {})) if (!pics.has(png)) { const i = new Image(); i.src = png; pics.set(png, i); }
    Promise.all([...pics.values()].map(i => i.decode().catch(() => null))).then(() => dispatchEvent(new Event("resize")));      /* what was drawn before they were there */
  }
  return { add: d => Object.assign(all, d), use, keep, split, watch, width, write };
})();
if (typeof module !== "undefined") module.exports = Plates;

/* The sprite viewer. It draws the shape described in cps2/viewer/__init__.py and must never learn which game it shows:
   a game, character or move name in this file is a bug, and tests/test_viewer.py fails on one.
   Data arrives through <script> tags, so the page works from file:// with no server. */
"use strict";
const SpriteViewer = (() => {
  const $ = id => document.getElementById(id);
  const TILE = 16, FLIP_X = 1, FLIP_Y = 2;
  const SCREEN_W = 384, SCREEN_H = 224, STAGES = "Stages", COMPARE = "Compare", GUARD = "Guarding", CHAIN = "Chains";
  const games = {}, chars = {}, places = {}, waiting = {};
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;     /* then nothing plays until asked */
  const S = { move: "", game: null, ch: null, anim: null, k: 0, left: 0, playing: !calm, speed: 1, zoom: 3, loop: true, flip: false,
    grid: true, outline: false, roles: { hurt: true, push: true, attack: true, throw: false, throwable: false }, reach: "", pal: 0, filter: "all", q: "", hot: -1,
    section: null, place: null, scenePal: 0, sceneView: "screen", sceneZoom: 1, on: {},
    onstage: false, wants: true, auto: null, run: 0, tick: 0, moving: true, backdrop: null, back: null, path: true, poses: false, vs: null, guard: null, chain: null, scene: null };

  const hex = (n, w = 6) => "0x" + n.toString(16).toUpperCase().padStart(w, "0");
  const esc = t => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  function fail(text) { $("fail").textContent = text; $("fail").hidden = false; }

  function load(src) {
    return new Promise((ok, no) => {
      const s = document.createElement("script");
      s.src = src; s.onload = ok; s.onerror = () => no(new Error("could not load " + src));
      document.head.append(s);
    });
  }

  /* ---- atlas: one indexed PNG per character, read back once into palette indices ---- */
  function decode(c) {
    return new Promise((ok, no) => {
      const img = new Image();
      img.onerror = () => no(new Error("the tile image of " + c.name + " did not decode"));
      img.onload = () => {
        const { width, height, tiles, cols, probes } = c.atlas, cv = document.createElement("canvas");
        cv.width = width; cv.height = height;
        const cx = cv.getContext("2d", { willReadFrequently: true });
        cx.drawImage(img, 0, 0);
        const px = cx.getImageData(0, 0, width, height).data, out = new Uint8Array(width * height);
        for (let i = 0; i < out.length; i++) out[i] = Math.round(px[i * 4] / 17);
        c.px = out; c.slot = new Map(tiles.map((t, i) => [t, i])); c.png = null;
        c.at = t => { const n = c.slot.get(t); return n === undefined ? -1 : ((n / cols) | 0) * TILE * width + (n % cols) * TILE; };
        const bad = probes.filter(([t, x, y, v]) => out[c.at(t) + y * width + x] !== v).length;
        bad ? no(new Error("the browser changed the tile image of " + c.name + " (" + bad + " of " + probes.length + " test pixels differ)")) : ok(c);
      };
      img.src = "data:image/png;base64," + c.png;
    });
  }

  /* a PNG of palette indices back to numbers; the builder's sum of them says whether the browser kept them exact */
  function indices(png, width, height, sum, what) {
    return new Promise((ok, no) => {
      const img = new Image();
      img.onerror = () => no(new Error("the tile image of " + what + " did not decode"));
      img.onload = () => {
        const cv = document.createElement("canvas"); cv.width = width; cv.height = height;
        const cx = cv.getContext("2d", { willReadFrequently: true }); cx.drawImage(img, 0, 0);
        const px = cx.getImageData(0, 0, width, height).data, out = new Uint8Array(width * height);
        let n = 0;
        for (let i = 0; i < out.length; i++) n += out[i] = Math.round(px[i * 4] / 17);
        n === sum ? ok(out) : no(new Error("the browser changed the tile image of " + what));
      };
      img.src = "data:image/png;base64," + png;
    });
  }
  const decodePlace = p => Promise.all(p.layers.map(async y => { y.px = await indices(y.png, y.width, y.height, y.sum, p.name); y.png = null; y.pic = {}; }));

  /* ---- colours ---- */
  const rgbLine = h => { const o = []; for (let i = 0; i < 16; i++) o.push([0, 1, 2].map(j => parseInt(h[i * 3 + j], 16) * 17)); return o; };
  function colours(c, p) {
    const src = Object.assign({}, S.game.sharedLines, c.palettes[p].lines), out = {};
    for (const n in src) out[n] = rgbLine(src[n]);
    return out;
  }

  /* ---- colours borrowed from somebody else: a set like the character's own, added to their list ---- */
  const pool = { all: null, file: [], shown: 0, exact: false };
  async function openPool() { if (!pool.all) { await (pool.wait ||= load("data/palettes.js").catch(e => { pool.wait = null; throw e; })); pool.all = Borrow.list(pool.file); } return pool.all; }
  function borrowed(c, p, exact) { return { label: p.name + ", " + p.label + " (" + p.title + ")" + (exact ? ", copied exactly" : ""), group: "Borrowed", wear: p.key + (exact ? "/exact" : ""), lines: Borrow[exact ? "copy" : "fit"](c.palettes[0].lines, p.lines) }; }
  function wear(c, p, exact) {                                             /* its number in the character's list, where it stays until the page is left */
    const set = borrowed(c, p, exact), at = c.palettes.findIndex(q => q.wear === set.wear);
    return at < 0 ? c.palettes.push(set) - 1 : at;
  }
  async function wearing(c, key) {                                         /* from a link: the number, or 0 */
    const [, who, exact] = /^([^/]+\/[^/]+\/\d+)(\/exact)?$/.exec(key) || []; if (!who || !Object.keys(c.palettes[0].lines).length) return 0;
    const p = (await openPool()).find(p => p.key === who); return p ? wear(c, p, !!exact) : 0;
  }
  const recolour = pal => { S.pal = pal; renderPalettes(); renderSwatches(); renderList(); draw(); drawTravel(); remember(); };
  function fillPool(more) {
    const found = Borrow.search(pool.all, $("poolq").value), from = more ? pool.shown : 0, c = S.ch, frame = S.anim.frames.find(f => c.lists[f[0]].p.length) || c.anims.find(a => a.id === c.start).frames[0];
    const now = c.palettes[S.pal].wear, next = found.slice(from, from + 36), box = $("pooltiles"), run = { spots: [[0, 0, frame[0], frame[2]]], made: [], path: [] };
    pool.exact = $("poolexact").checked; pool.shown = from + next.length; if (!more) box.innerHTML = "";
    $("poolcount").textContent = found.length + " of " + pool.all.length + " colour sets."; $("poolmore").hidden = pool.shown >= found.length; $("pooldice").disabled = !found.length;
    $("poolhow").textContent = pool.exact ? "Each colour goes where its number says. That suits the same character in two games; on others it can look wild." : "Light stays light and dark stays dark, whatever order the other game keeps its colours in.";
    box.insertAdjacentHTML("beforeend", next.map(p => { const on = now === p.key + (pool.exact ? "/exact" : ""); return '<button class="tile' + (on ? " on" : "") + '" data-names="' + p.key.split("/")[0] + '" data-key="' + p.key + '" aria-pressed="' + on + '"><canvas></canvas><span>' + esc(p.name) + "</span><small>" + esc(p.label + ", " + p.title) + "</small></button>"; }).join("") || (found.length ? "" : '<p class="faint">Nothing matches.</p>'));
    next.forEach((p, i) => portrait(box.children[from + i].querySelector("canvas"), c, run, S.flip, colours({ palettes: [borrowed(c, p, pool.exact)] }, 0)));
    return found;
  }

  /* sprites already painted, forgotten when the character, colours or direction change */
  S.pics = { key: "", kept: new Map(), get(list, make) { const key = [S.ch.id, S.pal, S.flip].join(); if (key !== this.key) { this.key = key; this.kept.clear(); } if (!this.kept.has(list)) this.kept.set(list, make()); return this.kept.get(list); } };

  /* ---- geometry ---- */
  /* the boxes to draw with a frame: its own that are switched on, and the throw picked in the list */
  const boxesOf = (c, set) => [...c.boxes[set].filter(b => S.roles[b[0]]), ...(c.throws || []).filter((t, i) => String(i) === S.reach).map(t => ["throw", ...t.slice(1)])];
  function renderReach() {
    const has = role => S.ch.boxes.some(set => set.some(b => b[0] === role)), throws = S.ch.throws || [];
    for (const role of ["throw", "throwable"]) $("boxes").querySelector('[data-role="' + role + '"]').hidden = !has(role);
    S.reach = ""; $("reaches").hidden = !throws.length;
    $("reach").innerHTML = '<option value="">not shown</option>' + throws.map((t, i) => '<option value="' + i + '">' + esc(t[0]) + "</option>").join("");
  }
  const placeX = (p, flip) => flip ? -p[3] - p[1] * TILE : p[3];
  function bounds(c, a) {
    let x0 = -8, y0 = -8, x1 = 8, y1 = 8;
    const add = (a, b, c, d) => { x0 = Math.min(x0, a); y0 = Math.min(y0, b); x1 = Math.max(x1, c); y1 = Math.max(y1, d); };
    for (const f of a.frames) {
      for (const p of c.lists[f[0]].p) { const x = placeX(p, S.flip); add(x, p[4], x + p[1] * TILE, p[4] + p[2] * TILE); }
      for (const b of boxesOf(c, f[2])) { const cx = S.flip ? -b[1] : b[1]; add(cx - b[3], b[2] - b[4], cx + b[3], b[2] + b[4]); }
    }
    return [x0, y0, x1, y1];
  }

  /* paint the pieces of one sprite list 1:1 into a new canvas whose top-left is world (x0, y0) */
  function paint(c, list, pal, [x0, y0, x1, y1], flip, only = -1) {
    const w = x1 - x0, h = y1 - y0, cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    const cx = cv.getContext("2d"), img = cx.createImageData(w, h), d = img.data, W = c.atlas.width;
    let missing = 0;
    list.p.forEach((p, n) => {
      if (only >= 0 && n !== only) return;
      const [tile, pw, ph, , y, flips, line] = p, x = placeX(p, flip), line16 = pal[line];
      const mx = !!(flips & FLIP_X) !== flip, my = !!(flips & FLIP_Y), bw = pw * TILE, bh = ph * TILE;
      for (let r = 0; r < ph; r++) for (let q = 0; q < pw; q++) {
        const at = c.at((tile & ~15) + ((tile + q) & 15) + TILE * r);
        if (at < 0 || !line16) { missing++; continue; }
        for (let ty = 0; ty < TILE; ty++) for (let tx = 0; tx < TILE; tx++) {
          const v = c.px[at + ty * W + tx];
          if (!v) continue;
          const bx = q * TILE + tx, by = r * TILE + ty;
          const o = ((y - y0 + (my ? bh - 1 - by : by)) * w + (x - x0 + (mx ? bw - 1 - bx : bx))) * 4, rgb = line16[v];
          d[o] = rgb[0]; d[o + 1] = rgb[1]; d[o + 2] = rgb[2]; d[o + 3] = 255;
        }
      }
    });
    cx.putImageData(img, 0, 0);
    return { cv, missing };
  }

  /* ---- stages: whole backgrounds ---- */
  function layerPicture(y, pal, place = S.place) {
    if (y.pic[pal]) return y.pic[pal];
    const T = y.tile, W = y.cols * T, cv = document.createElement("canvas");
    cv.width = W; cv.height = y.rows * T;
    const cx = cv.getContext("2d"), img = cx.createImageData(W, cv.height), d = img.data, lines = place.palettes[pal].lines[y.id].map(rgbLine);
    y.cells.forEach((c, n) => {
      if (c < 0) return;
      const slot = c >> 7, mx = c >> 5 & FLIP_X, my = c >> 5 & FLIP_Y, rgb = lines[c & 31];
      const from = ((slot / y.across) | 0) * T * y.width + slot % y.across * T, to = ((n / y.cols) | 0) * T * W + n % y.cols * T;
      for (let r = 0; r < T; r++) for (let q = 0; q < T; q++) {
        const v = y.px[from + r * y.width + q];
        if (!v) continue;
        const o = (to + (my ? T - 1 - r : r) * W + (mx ? T - 1 - q : q)) * 4;
        d[o] = rgb[v][0]; d[o + 1] = rgb[v][1]; d[o + 2] = rgb[v][2]; d[o + 3] = 255;
      }
    });
    cx.putImageData(img, 0, 0);
    return y.pic[pal] = cv;
  }
  const mod = (a, n) => ((a % n) + n) % n;
  function drawPlace() {
    const p = S.place, cv = $("scenecanvas"), cx = cv.getContext("2d"), seen = p.frame !== null, on = p.layers.filter(y => S.on[y.id]);
    const screen = S.sceneView === "screen" && seen;
    const near = v => mod((v || 0) + 0x8000, 0x10000) - 0x8000, at = y => y.ends ? [-near(y.x), -near(y.y)] : [-(y.x || 0), -(y.y || 0)];
    let z = S.sceneZoom, x0 = 0, y0 = 0, w = SCREEN_W, h = SCREEN_H;
    if (screen) z = Math.max(1, Math.min(4, Math.floor(($("scenebox").clientWidth - 2) / SCREEN_W)));
    else {
      const all = on.length ? on : p.layers;
      x0 = Math.min(...all.map(y => at(y)[0])); y0 = Math.min(...all.map(y => at(y)[1]));
      w = Math.max(...all.map(y => at(y)[0] + y.cols * y.tile)) - x0; h = Math.max(...all.map(y => at(y)[1] + y.rows * y.tile)) - y0;
    }
    cv.width = w; cv.height = h; cv.style.width = w * z + "px"; cv.style.height = h * z + "px";
    for (const y of on) {
      const pic = layerPicture(y, S.scenePal);
      if (!screen) { cx.drawImage(pic, at(y)[0] - x0, at(y)[1] - y0); continue; }
      const W = pic.width, H = pic.height;
      for (let r = 0; r < SCREEN_H; r++) {
        const sy = y.ends ? topOf(y, H) + r : mod(y.y + r, H); if (sy < 0 || sy >= H) continue; const sx = mod(y.x + (y.shift ? y.shift[r] : 0), W), n = Math.min(SCREEN_W, W - sx);
        cx.drawImage(pic, sx, sy, n, 1, 0, r, n, 1);
        if (n < SCREEN_W) cx.drawImage(pic, 0, sy, SCREEN_W - n, 1, n, r, SCREEN_W - n, 1);
      }
    }
    if (!screen && seen) {
      cx.strokeStyle = css("--mark"); cx.lineWidth = Math.max(1, 2 / z); cx.strokeRect(-x0 - 1, -y0 - 1, SCREEN_W + 2, SCREEN_H + 2);
      const box = $("scenebox"), key = p.id + z + S.sceneView;
      if (box.dataset.at !== key) { box.dataset.at = key; box.scrollLeft = (-x0 + SCREEN_W / 2) * z - box.clientWidth / 2; box.scrollTop = (-y0 + SCREEN_H / 2) * z - box.clientHeight / 2; }
    } else $("scenebox").dataset.at = "";
    document.querySelectorAll("#sceneviews [data-view]").forEach(b => { b.classList.toggle("on", (b.dataset.view === "screen") === screen); b.disabled = b.dataset.view === "screen" && !seen; });
    $("scenezoomlabel").hidden = screen;
  }
  function placeLink() {
    const q = [S.scenePal && "colours=" + S.scenePal, S.sceneView === "whole" && "view=whole"].filter(Boolean).join("&");
    return "#" + S.game.id + "/stages/" + S.place.id + (q && "?" + q);
  }
  function showPlace(pal) {
    const p = S.place, front = [...p.layers].reverse();
    S.on = Object.fromEntries(p.layers.map(y => [y.id, y.shown])); S.scenePal = pal < p.palettes.length ? pal : 0;
    $("scenetitle").textContent = p.name; document.title = p.name + " - Gouki viewer";
    $("scenesub").textContent = "Stage " + hex(p.number, 2) + (p.also.length ? ", also used as: " + p.also.join(", ") : "");
    $("scenecolours").innerHTML = p.palettes.map((q, i) => '<option value="' + i + '">' + esc(q.label) + "</option>").join(""); $("scenecolours").value = S.scenePal;
    $("scenelayers").innerHTML = front.map(y => '<label class="layer"><input type="checkbox" data-layer="' + y.id + '"' + (y.shown ? " checked" : "") + "> " + esc(y.label) +
      " <small>" + y.cols * y.tile + " by " + y.rows * y.tile + (y.shown ? "" : ", not on screen in the captured moment") + "</small></label>").join("");
    $("scenenotes").innerHTML = p.notes.concat(p.frame === null ? [] : ["In Whole stage, the outline is what the screen showed when this was captured."]).map(n => "<li>" + esc(n) + "</li>").join("");
    drawPlace();
  }

  /* ---- animation ---- */
  function draw() {
    const cv = $("stage"), cx = cv.getContext("2d"), c = S.ch, a = S.anim, dpr = window.devicePixelRatio || 1;
    const vw = cv.clientWidth, vh = cv.clientHeight;
    cv.width = Math.round(vw * dpr); cv.height = Math.round(vh * dpr);
    cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.clearRect(0, 0, vw, vh);
    const f = a && a.frames[S.k], note = $("stagenote");
    if (!f) { note.textContent = a ? "Nothing to show: " + (a.end[1] || "no frames") + "." : ""; note.hidden = !a; return; }
    const list = c.lists[f[0]], b = S.view || (S.view = bounds(c, a)), pad = 24;
    const fit = Math.min((vw - pad) / (b[2] - b[0]), (vh - pad) / (b[3] - b[1]));
    const z = S.zoom && S.zoom <= fit ? S.zoom : Math.max(.1, fit >= 1 ? Math.floor(fit) : fit);
    const ox = Math.round((vw - (b[2] - b[0]) * z) / 2 - b[0] * z), oy = Math.round((vh - (b[3] - b[1]) * z) / 2 - b[1] * z);
    const X = x => ox + x * z, Y = y => oy + y * z;
    if (S.grid) {
      cx.strokeStyle = css("--grid"); cx.lineWidth = 1; cx.beginPath();
      for (let x = X(0) % (TILE * z); x < vw; x += TILE * z) { cx.moveTo(x + .5, 0); cx.lineTo(x + .5, vh); }
      for (let y = Y(0) % (TILE * z); y < vh; y += TILE * z) { cx.moveTo(0, y + .5); cx.lineTo(vw, y + .5); }
      cx.stroke(); cx.strokeStyle = css("--faint"); cx.setLineDash([4, 4]); cx.beginPath();
      cx.moveTo(0, Y(0) + .5); cx.lineTo(vw, Y(0) + .5); cx.moveTo(X(0) + .5, 0); cx.lineTo(X(0) + .5, vh); cx.stroke(); cx.setLineDash([]);
    }
    const pal = colours(c, S.pal), pic = paint(c, list, pal, b, S.flip);
    cx.imageSmoothingEnabled = false;
    cx.globalAlpha = S.hot >= 0 ? .3 : 1;
    cx.drawImage(pic.cv, X(b[0]), Y(b[1]), pic.cv.width * z, pic.cv.height * z);
    cx.globalAlpha = 1;
    if (S.hot >= 0) cx.drawImage(paint(c, list, pal, b, S.flip, S.hot).cv, X(b[0]), Y(b[1]), pic.cv.width * z, pic.cv.height * z);
    list.p.forEach((p, n) => {
      if (!S.outline && n !== S.hot) return;
      cx.strokeStyle = n === S.hot ? css("--mark") : css("--violet"); cx.lineWidth = n === S.hot ? 2 : 1;
      cx.strokeRect(X(placeX(p, S.flip)) + .5, Y(p[4]) + .5, p[1] * TILE * z, p[2] * TILE * z);
    });
    for (const [role, bx, by, rx, ry] of boxesOf(c, f[2])) {
      const mid = S.flip ? -bx : bx, col = css("--" + role);
      cx.globalAlpha = .18; cx.fillStyle = col; cx.fillRect(X(mid - rx), Y(by - ry), 2 * rx * z, 2 * ry * z);
      cx.globalAlpha = 1; cx.strokeStyle = col; cx.lineWidth = 1.5; cx.strokeRect(X(mid - rx), Y(by - ry), 2 * rx * z, 2 * ry * z);
    }
    const say = [];
    if (list.note) say.push(list.note[0].toUpperCase() + list.note.slice(1) + ".");
    if (pic.missing) say.push(pic.missing + " tiles have no data and are not drawn.");
    note.textContent = say.join(" "); note.hidden = !say.length;
  }

  /* scroll one box so that `el` shows, and never the page around it (scrollIntoView moves both) */
  function reveal(box, el) {
    const b = box.getBoundingClientRect(), e = el.getBoundingClientRect();
    if (e.top < b.top) box.scrollTop -= b.top - e.top + 40; else if (e.bottom > b.bottom) box.scrollTop += e.bottom - b.bottom + 40;
    if (e.left < b.left) box.scrollLeft -= b.left - e.left + 20; else if (e.right > b.right) box.scrollLeft += e.right - b.right + 20;
  }

  /* ---- a move as it was performed, on a stage. The recording gives a position and a frame for every tick ---- */
  const made = r => r.things.filter((o, i) => !(r.erasers || []).includes(i)).map(([first, path]) => [first, spots(path)]);      /* what can be seen of it */
  const theRun = () => { const m = S.ch && theMove(); return m && m.performed[S.run] || null; };
  const lengthOf = path => path.reduce((n, p) => n + p[4], 0);
  const spots = path => path.flatMap(p => Array(p[4]).fill(p));
  function runEnd(r) { return Math.max(lengthOf(r.path), ...r.things.map(t => t[0] - 1 + lengthOf(t[1]))); }
  /* what the stage shows: the jump that led to the move, when there was one, and then the move */
  function staged(r) { const lead = lengthOf(r.lead || []); return r.staged ||= { lead, spots: spots((r.lead || []).concat(r.path)), made: made(r).map(([first, path]) => [first + lead, path]) }; }
  const stageEnd = r => staged(r).lead + runEnd(r);
  function renderTravel() {
    const can = S.ch.moves.filter(m => m.performed.length);
    $("views").hidden = !can.length;
    if (S.onstage && !can.length) S.onstage = false;
    if (S.onstage && !can.includes(theMove())) { S.move = S.auto = can[0].id; S.run = S.tick = 0; renderMoves(); renderList(); }
    $("app").classList.toggle("onstage", S.onstage);
    $("views").querySelectorAll("[data-view]").forEach(b => b.classList.toggle("on", (b.dataset.view === "stage") === S.onstage));
    $("travel").hidden = !S.onstage; if (!S.onstage) return;
    const m = theMove();
    $("tmove").innerHTML = can.map(m => '<option value="' + m.id + '">' + esc(m.name) + "</option>").join(""); $("tmove").value = m.id;
    $("title").textContent = S.ch.name + ": " + m.name; $("sub").textContent = "As performed in the running game"; document.title = S.ch.name + " " + m.name + " - Gouki viewer";
    if (S.run >= m.performed.length) S.run = 0;
    const r = theRun();
    if (S.backdrop === null) backdrop(S.game.stages.length ? S.game.stages[0].id : "");
    $("trun").innerHTML = m.performed.map((p, i) => '<option value="' + i + '">' + esc(p.label) + "</option>").join(""); $("trun").value = S.run;
    $("tstage").innerHTML = '<option value="">None</option>' + S.game.stages.map(p => '<option value="' + p.id + '">' + esc(p.name) + "</option>").join(""); $("tstage").value = S.backdrop;
    $("tick").max = stageEnd(r); S.tick = Math.min(S.tick, stageEnd(r) - 1);
    $("tfacts").innerHTML = dl(r.facts.map(([k, v]) => [k[0].toUpperCase() + k.slice(1), esc(v)]));
    $("tplay").textContent = S.moving ? "Pause" : "Play"; drawTravel();
  }
  async function backdrop(id) {
    const at = S.game.id + "/stages/" + id;
    S.backdrop = id; S.back = null; drawTravel(); drawVersus(); drawGuard(); drawChain(); drawScene(); if (!id) return;
    try {
      waiting[at] ||= load("data/" + at + ".js").then(() => decodePlace(places[at])); await waiting[at];
      if (S.backdrop === id) { S.back = places[at]; drawTravel(); drawVersus(); drawGuard(); drawChain(); drawScene(); }
    } catch (e) { fail("This stage could not be shown: " + e.message); }
  }
  /* how far the screen has climbed on tick n when somebody is up(k) pixels high on tick k. Game.climb: its rule, nothing where it hardly climbs */
  function climbed(up, n) {
    const k = S.game.climb; let c = 0; if (!k || !S.back || !S.back.layers.some(y => y.rise !== undefined)) return 0;
    for (let i = 0; i <= n; i++) { const d = Math.max(0, Math.min(k.most, up(i) - k.above)) - c; c += Math.max(-k.step, Math.min(k.step, (d > 0 ? d + (1 << k.part) - 1 : d) >> k.part)); }
    return c;
  }
  /* the picture behind a move, drawn again when the screen climbs: the layers further away stay behind. Outside what the screen shows on this tick,
     a layer can end; what the screen shows there from the ground, or from the top, is put behind it */
  function behind(still, c) {
    if (!S.back || still.climb === c) return; still.climb = c; const cx = still.getContext("2d"); cx.clearRect(0, 0, still.width, still.height);
    const most = S.game.climb && S.back.layers.some(y => y.rise !== undefined) ? S.game.climb.most : 0, draw = (c, from, to) => drawBackdrop(cx, S.back, still.left, still.width, still.top, still.height, c, from, to);
    if (most) { draw(most, -1e9, Math.min(-1, -c - 1)); draw(0, Math.max(0, SCREEN_H - c), 1e9); } draw(c, -1e9, 1e9);
  }
  /* the row of a layer's picture that the top of the captured screen shows. A map with ends has nothing above and below it, others start again */
  const topOf = (y, high) => y.ends ? mod((y.y || 0) + 0x8000, 0x10000) - 0x8000 : mod(y.y || 0, high);
  function drawBackdrop(cx, p, left, width, top, height, c, first, last) {                 /* the layers where the captured screen had them, continued sideways, and up and down as far as their maps go */
    for (const y of p.layers.filter(y => y.shown)) {
      const pic = layerPicture(y, 0, p), px = y.x || 0, lag = Math.round(c * (1 - (y.rise ?? 1)));
      for (let r = 0; r < height; r++) {
        if (top + r < first || top + r > last) continue; const row = top + r + c, seen = row >= 0 && row < SCREEN_H, from = topOf(y, pic.height) + row - c + lag; if ((y.ends || !seen) && (from < 0 || from >= pic.height)) continue;
        let sx = mod(px + left + (y.shift ? y.shift[Math.max(0, Math.min(SCREEN_H - 1, row))] : 0), pic.width), x = 0;
        while (x < width) { const n = Math.min(width - x, pic.width - sx); cx.drawImage(pic, sx, mod(from, pic.height), n, 1, x, r, n, 1); x += n; sx = 0; }
      }
    }
  }
  function ruler(cx, x0, x1, y0, h, z) {                                   /* pixels sideways from 0 and up from the floor, every 50 */
    cx.font = "11px " + css("--mono"); cx.lineWidth = 1;
    const line = (a, b, c, d, strong) => { cx.strokeStyle = strong ? css("--mark") : css("--grid"); cx.globalAlpha = strong ? .8 : .7; cx.beginPath(); cx.moveTo(a, b); cx.lineTo(c, d); cx.stroke(); cx.globalAlpha = 1; };
    const say = (t, x, y) => { cx.lineWidth = 3; cx.strokeStyle = "#000"; cx.strokeText(t, x, y); cx.fillStyle = "#fff"; cx.fillText(t, x, y); cx.lineWidth = 1; };
    const each = 50 * Math.ceil(30 / (50 * z));                            /* numbers only as close as they can be read */
    for (let v = Math.ceil(x0 / 50) * 50; v < x1; v += 50) { const px = (v - x0) * z; line(px, 0, px, h * z, !v); if (v % each === 0) say(String(Math.abs(v)), px + 3, h * z - 5); }
    for (let v = 0; v > y0; v -= 50) { const py = (v - y0) * z; line(0, py, (x1 - x0) * z, py, !v); if (v && v % (z < .4 ? 100 : 50) === 0) say(String(-v), 3, py - 3); }
  }
  /* one sprite list with its boxes, the character's position at canvas (px, py) */
  function sprite(cx, ch, pics, pal, flip, px, py, z, listNo, setNo, solid, boxes, struck) {
    const list = ch.lists[listNo]; if (!list || !list.p.length) return;
    const pic = pics.get(flip ? list : list.p, () => { let b = [1e9, 1e9, -1e9, -1e9]; for (const q of list.p) { const x = placeX(q, flip); b = [Math.min(b[0], x), Math.min(b[1], q[4]), Math.max(b[2], x + q[1] * TILE), Math.max(b[3], q[4] + q[2] * TILE)]; } return { b, cv: paint(ch, list, pal, b, flip).cv }; });
    cx.globalAlpha = solid; cx.drawImage(pic.cv, px + pic.b[0] * z, py + pic.b[1] * z, pic.cv.width * z, pic.cv.height * z); cx.globalAlpha = 1;
    if (struck) {                                                          /* the side that is hit turns red */
      if (!pic.red) { pic.red = document.createElement("canvas"); pic.red.width = pic.cv.width; pic.red.height = pic.cv.height; const r = pic.red.getContext("2d"); r.drawImage(pic.cv, 0, 0); r.globalCompositeOperation = "source-atop"; r.fillStyle = "rgba(255,40,40,.6)"; r.fillRect(0, 0, pic.red.width, pic.red.height); }
      cx.drawImage(pic.red, px + pic.b[0] * z, py + pic.b[1] * z, pic.cv.width * z, pic.cv.height * z);
    }
    if (boxes) for (const [role, bx, by, rx, ry] of ch.boxes[setNo]) {
      if (boxes === "attack" ? role !== boxes : !(boxes.push === undefined ? S.roles : boxes)[role]) continue;
      cx.strokeStyle = css("--" + role); cx.lineWidth = 1.5; cx.strokeRect(px + ((flip ? -bx : bx) - rx) * z, py + (by - ry) * z, 2 * rx * z, 2 * ry * z);
    }
  }
  /* [first tick, path] of the part of a thing's path to draw. One that comes back elsewhere, as every hailstone, is many flights: only the one it is on now */
  function flight(path, at, first) {
    const breaks = path.map((p, i) => i).filter(i => i && Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]) > 100);
    if (breaks.length < 2) return [first, path];
    if (at < 0 || at >= path.length) return [first, []];
    const from = breaks.filter(i => i <= at).pop() || 0, to = breaks.find(i => i > at) || path.length;
    return [first + from, path.slice(from, to)];
  }
  /* how large a stage is shown: one choice for every page that has one, kept for the next visit */
  const SIZES = [["page", "As wide as the page"], ["window", "All of it in the window"], ["1", "1x"], ["2", "2x"], ["3", "3x"], ["4", "4x"]];
  let size = "page"; try { if (SIZES.some(s => s[0] === localStorage.stageSize)) size = localStorage.stageSize; } catch { /* the usual one */ }
  /* the canvas made ready for a stage of w by h; what is wider than its box is scrolled so that mid is seen, again on every new tick */
  function sized(cv, w, h, mid, tick) {
    const box = cv.parentElement, room = box.clientWidth, wide = room / w, z = size === "page" ? wide : size === "window" ? Math.min(wide, Math.max(160, innerHeight * .6) / h) : +size, vw = w * z, cx = cv.getContext("2d");
    const dpr = Math.min(window.devicePixelRatio || 1, Math.sqrt(16e6 / Math.max(1, vw * h * z)));       /* phones refuse larger ones */
    cv.width = Math.round(vw * dpr); cv.height = Math.round(h * z * dpr); cv.style.width = z === wide ? "100%" : vw + "px"; cv.style.height = h * z + "px";
    const at = [tick, size, w, room].join(); if (vw > room && box.dataset.at !== at) box.scrollLeft = mid * z - room / 2; box.dataset.at = at;
    cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.imageSmoothingEnabled = false; cx.clearRect(0, 0, vw, h * z); return { cx, z, vw };
  }
  function drawTravel() {
    const r = theRun(); if (!r || $("travel").hidden) return;
    const { spots: body, made: threw, lead } = staged(r), side = S.flip ? -1 : 1, all = body.concat(...threw.map(t => t[1])), xs = all.map(p => p[0] * side), ys = all.map(p => p[1]);
    let x0 = Math.min(...xs) - 90, x1 = Math.max(...xs) + 90, y0 = Math.min(-S.game.floor, Math.min(...ys) - 110);
    if (x1 - x0 < SCREEN_W) { const mid = (x0 + x1) / 2; x0 = Math.round(mid - SCREEN_W / 2); x1 = x0 + SCREEN_W; }
    x0 = Math.max(x0, -900); x1 = Math.min(x1, 900);
    const y1 = SCREEN_H - S.game.floor, w = x1 - x0, h = y1 - y0, key = [S.ch.id, S.move, S.run, S.flip, S.back && S.back.id].join();
    if (!r.still || r.still.key !== key) {
      const cv = document.createElement("canvas"); cv.width = w; cv.height = h; cv.key = key;
      cv.left = Math.round(SCREEN_W / 2 - (xs[0] + xs[xs.length - 1]) / 2) + x0; cv.top = S.game.floor + y0; r.still = cv;
    }
    behind(r.still, climbed(t => -body[Math.min(t, body.length - 1)][1], S.tick));
    const { cx, z, vw } = sized($("tcanvas"), w, h, body[Math.min(S.tick, body.length - 1)][0] * side - x0, S.tick), X = x => (x * side - x0) * z, Y = y => (y - y0) * z, pal = colours(S.ch, S.pal);
    cx.drawImage(r.still, 0, 0, vw, h * z);
    if (S.grid) ruler(cx, x0, x1, y0, h, z);
    const put = (p, solid, boxes) => sprite(cx, S.ch, S.pics, pal, S.flip !== !!p[6], X(p[0]), Y(p[1]), z, p[2], p[3], solid, boxes);
    if (S.poses) body.forEach((p, i) => { if (!i || body[i - 1][2] !== p[2]) put(p, .3, false); });
    if (S.path) [[1, body, "--mark"], ...threw.map(([first, path]) => [...flight(path, S.tick + 1 - first, first), "--violet"])].forEach(([first, path, colour]) => {
      cx.lineWidth = 2; cx.strokeStyle = cx.fillStyle = css(colour); cx.beginPath(); path.forEach((p, i) => i ? cx.lineTo(X(p[0]), Y(p[1])) : cx.moveTo(X(p[0]), Y(p[1]))); cx.stroke();
      path.forEach((p, i) => { if (first + i <= S.tick + 1) { cx.beginPath(); cx.arc(X(p[0]), Y(p[1]), 2.5, 0, 7); cx.fill(); } });
    });
    const now = body[Math.min(S.tick, body.length - 1)]; put(now, 1, true);
    for (const [first, path] of threw) { const p = path[S.tick + 1 - first]; if (p) put(p, 1, true); }
    $("tick").value = S.tick + 1;
    const away = -now[0];
    $("tnow").textContent = (S.tick < lead ? "On the way up to the move, " + ticksOf(lead - S.tick) + " before it: " : "Tick " + (Math.min(S.tick + 1, stageEnd(r)) - lead) + " of " + (stageEnd(r) - lead) + ": ") + Math.abs(away) + " pixels " + (away < 0 ? "back" : "forward") + ", " + -now[1] + " up" + (S.tick >= body.length && stageEnd(r) > body.length ? " (free again, the projectile goes on)" : "") + renderSpeed("t", stageEnd(r), Math.min(S.tick, stageEnd(r) - 1), { touch: null, names: [S.ch.name], total: stageEnd(r) });
  }

  /* ---- two moves against each other. The rule is compare.js; this only picks the sides and shows the answer.
     V: { sides: [{ ch, move, run, up }], apart, late, tick, playing, speed, r: the answer } ---- */
  const fit = p => !p.touched && (p.where === "ground" || p.where === "air");
  const usable = ch => ch.moves.filter(m => m.performed.some(fit));
  const cache = () => { const kept = new Map(); return { get(k, make) { if (!kept.has(k)) kept.set(k, make()); return kept.get(k); } }; };
  const runOf = s => s.move ? s.ch.moves.find(m => m.id === s.move).performed[s.run] : null;
  const titleOf = s => s.ch.name + (s.move ? " " + s.ch.moves.find(m => m.id === s.move).name : " standing still");
  const ticksOf = n => n + (Math.abs(n) === 1 ? " tick" : " ticks");
  const began = r => r.arc ? r.arc[1][r.arc[0]] : -r.path[0][1];          /* how high it was when it was recorded */
  function settle(s) {                                                     /* a side whose move or version does not exist gets the first that does */
    const m = s.move && (usable(s.ch).find(m => m.id === s.move) || usable(s.ch)[0]); s.move = m ? m.id : "";
    if (m && !(m.performed[s.run] && fit(m.performed[s.run]))) s.run = m.performed.findIndex(fit);
    const r = runOf(s); if (!r || r.where !== "air") s.up = null; else if (s.up === null) s.up = began(r);
  }
  const compareLink = V => "#" + S.game.id + "/compare?" + V.sides.map((s, i) => "ab"[i] + "=" + [s.ch.id, ...(s.move ? [s.move, s.run + 1] : [])].join("/") + (s.up === null ? "" : "&" + "ab"[i] + "up=" + s.up)).join("&") +
    "&apart=" + V.apart + (V.corner ? "&corner=" + V.corner : "") + (V.blocks ? "&block=1" : "") + (V.late ? "&late=" + V.late : "") + (S.backdrop && S.backdrop !== (S.game.stages[0] || {}).id ? "&stage=" + S.backdrop : "") + (rateLink() ? "&rate=" + rateLink() : "");
  /* ---- choosing by picture: the roster, then a tile per move. picker.done(character id or null, move id) ---- */
  const picker = { ch: null, right: false, move: "", done: null };
  function sample(ch, r) {                                                 /* the tick that shows a move best: the first with an attack box out, else its middle */
    r.spots ||= spots(r.path); r.made ||= made(r);
    const hits = p => ch.boxes[p[3]].some(b => b[0] === "attack"), own = r.spots.findIndex(hits), thing = Math.min(...r.made.map(([first, path]) => { const k = path.findIndex(hits); return k < 0 ? 1e9 : first - 1 + k; }));
    const t = own >= 0 ? own : thing < 1e9 ? thing : r.spots.length >> 1;
    return [r.spots[Math.min(t, r.spots.length - 1)], ...r.made.map(([first, path]) => path[t + 1 - first]).filter(Boolean)];
  }
  function portrait(cv, ch, r, right, pal) {                               /* one performance's best tick, or the character standing, fitted into a canvas */
    const still = ch.anims.find(a => a.id === ch.start).frames[0], shown = (r ? sample(ch, r) : [[0, 0, still[0], still[2]]]).filter(p => ch.lists[p[2]] && ch.lists[p[2]].p.length);
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; const side = right ? -1 : 1;
    for (const p of shown) for (const q of ch.lists[p[2]].p) { const x = p[0] * side + placeX(q, right !== !!p[6]); x0 = Math.min(x0, x); x1 = Math.max(x1, x + q[1] * TILE); y0 = Math.min(y0, p[1] + q[4]); y1 = Math.max(y1, p[1] + q[4] + q[2] * TILE); }
    const w = 128, h = 104, dpr = Math.max(1, window.devicePixelRatio || 1), cx = cv.getContext("2d"); cv.width = w * dpr; cv.height = h * dpr; if (x0 > x1) return;
    const z = Math.min(1.5, (w - 6) / (x1 - x0), (h - 6) / (y1 - y0)), left = (w - (x1 - x0) * z) / 2, top = h - 3 - (y1 - y0) * z;
    cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.imageSmoothingEnabled = z < 1; cx.imageSmoothingQuality = "high";
    for (const p of shown) sprite(cx, ch, cache(), pal, right !== !!p[6], left + (p[0] * side - x0) * z, top + (p[1] - y0) * z, z, p[2], p[3], 1, false);
  }
  function openPicker(title, ch, move, right, faces, part, done) {
    Object.assign(picker, { ch, move, right, done, faces, part }); $("ptitle").textContent = title; fillPicker(); $("picker").showModal();
    const at = document.querySelector(part === "moves" ? "#pmoves .on" : "#pfaces .on"); if (at) { at.focus({ preventScroll: true }); at.scrollIntoView({ block: "nearest" }); }
  }
  function fillPicker() {
    const { ch, move, right, faces } = picker, able = faces ? usable(ch) : ch.moves.filter(m => m.performed.length), pal = colours(ch, 0);
    $("pfaces").hidden = !faces;
    $("pfaces").innerHTML = faces ? S.game.characters.filter(c => c.performed).map(c => '<button class="face' + (c.id === ch.id ? " on" : "") + '" data-ch="' + c.id + '" aria-pressed="' + (c.id === ch.id) + '"><img alt="" src="' + c.thumb + '"><span>' + esc(c.name) + "</span></button>").join("") : "";
    const tile = (id, name, input) => '<button class="tile' + (id === move ? " on" : "") + '" data-move="' + id + '" aria-pressed="' + (id === move) + '"><canvas></canvas><span>' + esc(name) + "</span>" + (input ? "<small>" + esc(input) + "</small>" : "") + "</button>";
    $("pmoves").innerHTML = S.game.moveGroups.map(([group, across], n, all) => {
      const list = able.filter(m => m.group === group), still = faces && n === all.length - 1 ? tile("", "Stand still") : "";
      return list.length || still ? "<h3>" + esc(group) + '</h3><div class="tiles' + (across ? " across" : "") + '" style="--across:' + across + '">' + still + list.map(m => tile(m.id, m.name, (m.facts.find(f => f[0] === "input") || [])[1])).join("") + "</div>" : "";
    }).join("");
    document.querySelectorAll("#pmoves [data-move]").forEach(b => { const m = able.find(m => m.id === b.dataset.move); portrait(b.querySelector("canvas"), ch, m && (m.performed.find(faces ? fit : () => true)), right, pal); });
  }
  /* what every label ends or begins with is said once: "light, from the ground" and "ES, from the ground" -> "light", "ES" and "from the ground" */
  function shorten(labels) {
    const tail = l => l.slice(l.indexOf(", ") + 2), same = labels.length > 1 && labels.every(l => l.includes(", ") && tail(l) === tail(labels[0]));
    return same ? [labels.map(l => l.slice(0, l.indexOf(", "))), tail(labels[0])] : [labels, ""];
  }
  function renderVersus() {
    const V = S.vs, able = S.game.characters.filter(c => c.performed), opt = (v, t, on) => '<option value="' + v + '"' + (on ? " selected" : "") + ">" + esc(t) + "</option>";
    V.sides.forEach((s, i) => {
      settle(s); const m = s.move && s.ch.moves.find(m => m.id === s.move);
      const card = document.querySelector('[data-side="' + i + '"] .row'), who = able.find(c => c.id === s.ch.id), runs = m ? m.performed.map((p, n) => fit(p) ? n : -1).filter(n => n >= 0) : [], [short, shared] = shorten(runs.map(n => m.performed[n].label));
      card.innerHTML = '<div class="chosen"><button class="face" data-open="faces" title="Choose a character"><img alt="" src="' + who.thumb + '"><span>' + esc(s.ch.name) + "</span></button>" +
        '<button class="tile" data-open="moves" title="Choose a move"><canvas></canvas><span>' + esc(m ? m.name : "Stand still") + "</span></button></div>" +
        '<div class="versions" role="group" aria-label="Version">' + (runs.length > 4 ? '<label>Version <select data-pick="run">' + runs.map((n, k) => opt(n, short[k], n === s.run)).join("") + "</select></label>" : runs.map((n, k) => '<button class="btn' + (n === s.run ? " on" : "") + '" data-run="' + n + '" aria-pressed="' + (n === s.run) + '">' + esc(short[k]) + "</button>").join("")) + (shared ? '<span class="faint">' + esc(shared) + "</span>" : "") +
        (s.up === null ? "" : '<label>Start height <input data-pick="up" type="number" min="0" max="200" value="' + s.up + '"></label>') + "</div>";
      portrait(card.querySelector("canvas"), s.ch, m && m.performed[s.run], !i, colours(s.ch, 0));
    });
    V.pics = V.sides.map(cache);
    V.pals = V.sides.map((s, i) => colours(s.ch, i && s.ch === V.sides[0].ch && s.ch.palettes.length > 1 ? 1 : 0));
    $("vstage").innerHTML = opt("", "None") + S.game.stages.map(p => opt(p.id, p.name)).join(""); $("vstage").value = S.backdrop || "";
    $("vtitle").textContent = titleOf(V.sides[0]) + " against " + titleOf(V.sides[1]); document.title = $("vtitle").textContent + " - Gouki viewer";
    judge();
  }
  function judge() {
    const V = S.vs, [a, b] = V.sides, half = V.apart / 2;
    const side = (s, x, start, right) => ({ ch: s.ch, run: runOf(s), still: s.ch.anims.find(q => q.id === s.ch.start).frames[0], x, y: -(s.up || 0), start, right });
    const at = S.game.screen && (S.game.stages.find(p => p.id === S.backdrop) || {}), wide = at && ((S.game.screen.stages || {})[at.number] || S.game.screen.stage), body = wide && S.game.screen.body;
    V.ends = !wide ? null : V.corner === "left" ? [-Math.floor(half) - body, wide - Math.floor(half) - body] : V.corner === "right" ? [Math.ceil(half) + body - wide, Math.ceil(half) + body] : [-wide / 2, wide / 2];
    V.at = [side(a, -Math.floor(half), 1 + Math.max(0, -V.late), true), side(b, Math.ceil(half), 1 + Math.max(0, V.late), false)];
    const play = [...V.at, S.game.screen, V.ends && { walls: V.ends }]; V.steps = Matchup.going(play[0], play[1], play[2], play[3], V.blocks);      /* every contact up to the one that stuns; texts are about the first, the picture and the rows go on to the last */
    const r = V.steps[0], z = V.r = V.steps[V.steps.length - 1]; V.ready = z.sides;
    V.still = null; V.tick = Math.min(V.tick, z.tick ?? z.last);
    V.after = Matchup.aftermath(z, V.blocks); V.parry = q => q.tick === null ? null : Matchup.parry(q, q.hits[0] ? 1 : 0, S.game.screen);      /* null: on the ground, or a game without blocking in the air */
    V.stops = q => { if (!V.blocks || q.tick === null) return false; const p = V.parry(q); if (p) return !p.why; const f = Matchup.aftermath(q, true); return !["busy", "early", "nothing"].includes(f.why) && f.how !== "grab"; };      /* is this contact blocked? */
    V.guards = V.stops(r); const high = q => V.stops(q) && V.parry(q) ? " in the air" : "";
    V.armour = [0, 1].map(i => r.tick === null || V.guards ? null : Matchup.armour(r, i));
    const names = V.sides.map(titleOf), mirror = a.ch === b.ch, who = V.sides.map((s, i) => (mirror ? (i ? "the right " : "the left ") : "") + s.ch.name), moveOf = s => s.ch.moves.find(m => m.id === s.move).name, up = t => t[0].toUpperCase() + t.slice(1);
    V.who = V.sides.map((s, i) => (mirror ? (i ? "Right " : "Left ") : "") + s.ch.name); const maybe = r.doubts.length > 0;
    const say = !runOf(a) && !runOf(b) ? "Pick a move for at least one side." : r.winner === "none" ? "They never touch." :
      r.winner === "both" ? "Both get hit on the same tick: a trade." : up(who[r.winner === "first" ? 1 : 0]) + (r.hits.some(h => h && h.own) ? " gets hit by their own projectile, sent back by " : r.hits.some(h => h && h.grab) ? " gets grabbed by " : V.guards ? " blocks " : " gets hit by ") + who[r.winner === "first" ? 0 : 1] + "'s " + moveOf(V.sides[r.winner === "first" ? 0 : 1]) + high(r) + (V.armour.some(g => g && g.holds) ? ", but their armour holds." : ".");
    /* the later contacts, in words */
    const landed = q => q.hits[0] && q.hits[1] ? "both get hit at once" : (i => who[1 - i] + (q.hits[i].grab ? " gets grabbed by " : V.stops(q) ? " blocks " : " gets hit by ") + who[i] + "'s " + moveOf(V.sides[i]) + high(q) + (!V.blocks && Matchup.armour(q, 1 - i)?.holds ? " and the armour holds" : ""))(q.hits[0] ? 0 : 1);
    const later = V.steps.slice(1).filter(q => q.tick !== null), hurts = later.filter((q, n) => n === later.length - 1 || !V.blocks && !(Matchup.armour(q, q.hits[0] ? 1 : 0) || {}).holds), end = hurts[hurts.length - 1];
    const then = V.steps.length < 2 ? "" : !end ? V.blocks ? " Nothing else touches after that." : " Nothing else hits after that." : V.stops(end) ? " Then " + who[end.hits[0] ? 1 : 0] + " blocks " + (later.length > 1 ? later.length + " more hits" : "another hit") + " of it." : " " + (later.length > 1 ? "After " + later.length + " more hits: " : "Then ") + landed(end) + (end.doubts.length ? ", probably." : ".");
    document.querySelectorAll("#versus [data-side]").forEach((card, i) => {
      const struck = !!r.hits[1 - i], lands = !!r.hits[i];
      card.classList.toggle("hurt", struck);
      card.querySelector(".outcome").textContent = struck ? (r.hits[1 - i].grab ? maybe ? "May get grabbed" : "Gets grabbed" : V.guards ? "Blocks" : maybe ? "May get hit" : "Gets hit") + (V.armour[i] && V.armour[i].holds ? ", armour holds" : "") + (lands ? ", and hits too" : "") : lands ? (r.hits[i].grab ? maybe ? "May land the grab" : "Lands the grab" : V.guards ? "Is blocked" : maybe ? "May land the hit" : "Lands the hit") : "";
      if (end && end !== r && end.hits[1 - i] && lands || end && end !== r && V.guards && struck && !V.stops(end) && end.hits[1 - i]) card.querySelector(".outcome").textContent += ", then gets " + (end.hits[1 - i].grab ? "grabbed" : "hit");
    });
    const more = [];
    V.steps.forEach((q, n) => { if (n && q.tick !== null) more.push("On tick " + (q.tick - r.begin + 1) + " from the start, " + landed(q) + "."); });
    r.hits.forEach((h, i) => { if (h) { const other = 1 - i, late = r.tick - V.at[other].start + 1; more.push((h.own ? up(who[other]) + "'s own projectile" : up(who[i]) + "'s " + moveOf(V.sides[i]) + (h.thing ? " projectile" : "")) + (h.grab ? " grabs " : V.guards ? " touches " : " hits ") + who[other] + " on tick " + (r.tick - V.at[i].start + 1) + " of " + (h.own ? who[i] + "'s " + moveOf(V.sides[i]) : "the move") + (runOf(V.sides[other]) ? late < 1 ? ", before " + who[other] + "'s " + moveOf(V.sides[other]) + " starts" : ", which is tick " + late + " of " + who[other] + "'s " + moveOf(V.sides[other]) : "") + "."); } });
    V.sides.forEach((s, i) => {                                            /* the game picks some versions by distance */
      const q = runOf(s), t = V.at[i].start - 1; if (!q || !q.apart || (r.tick !== null && t >= r.tick)) return;
      const gap = Math.abs(Matchup.at(V.ready[1 - i], t)[0].x - Matchup.at(V.ready[i], t)[0].x);
      const body = q.body ? gap - Matchup.reach(V.ready, i, t) : 0, [least, most] = q.apart.map(n => n + body);      /* some count up to the edge of the other one's body */
      if (Matchup.comes(V.ready, i, t) === false) more.push("At " + gap + " pixels the game would use another version of " + names[i] + ": this one comes out " + (q.apart[0] ? "from about " + least + " pixels" : "closer than about " + (most + 1) + " pixels") + ".");
    });
    V.armour.forEach((g, i) => { if (g) more.push("The game holds back stun for " + who[i] + " here until the hits add up. " + (g.holds === null ? "How much this one counts is not known." : g.holds ? "This hit takes health but does not stun" + (r.sides[i].run && r.tick >= V.at[i].start ? ", and their move goes on." : ".") : "This hit is strong enough to stun on its own.")); });
    if (V.blocks) for (const q of [r, end].filter((q, n, l) => q && q.tick !== null && l.indexOf(q) === n)) {      /* why a guard in the air fails */
      const p = V.parry(q), it = who[q.hits[0] ? 1 : 0]; if (!p) continue;
      if (p.why) more.push({ grab: "A grab like this cannot be blocked, in the air either.", busy: up(it) + " cannot block here, in the middle of their own move. After an attack in a normal jump there is no blocking until the landing.", dash: up(it) + " cannot block during a dash in the air.",
        early: up(it) + " has only just left the ground, so the guard is not up yet.", spent: up(it) + " has already blocked once in this jump and is out of block stun: in a normal jump that is all until the landing. After a super jump it works any number of times.",
        crossed: "The attacker crosses over to the other side on this very tick, so the guard faces the wrong way.", unknown: "What this move does to a guard in the air is not known." }[p.why]);
      else if (p.maybe) more.push("This projectile touches on the tick it appears. In the running game that got through a guard in the air now and then, and why is not known.");
    }
    if (V.blocks && z.open) more.push("How it goes on after that block is not known.");
    const why = { grab: "This grab is put where the opponent stands. How it aims at one who moves is not known, so the real result can differ.",
      varies: "Where one of these moves goes depends on where the opponent is, or on chance. This shows one time it was made, so the real result can differ.", super: "A projectile meets a super here. Which one is left is not known, so the real result can differ.",
      unseen: "One of these moves has no attack box in what was recorded, but may still hit. The real result can differ.", projectiles: "A projectile is sent back here, and how this one flies afterwards is not known, so the real result can differ.",
      reach: "The game only uses this version of the move when the opponent is close enough to grab. Here they are not, so it would do something else.",
      waiting: "A side is touched in the air before its move starts, while this holds it there." };
    V.sides.forEach((s, i) => { const q = runOf(s); if (s.up !== null && !q.arc && s.up !== began(q)) more.push(names[i] + " was recorded from height " + began(q) + ", so its landing is approximate."); });
    for (const m of r.met) { const by = m.by === null ? "" : up(who[m.by]) + "'s ", on = " on tick " + m.tick;      /* two projectiles, or something that works on them */
      more.push(m.what === "push" ? "The projectiles meet" + on + (m.by === null ? " and stop each other." : ". " + by + "is the stronger or newer one: it slows down and pushes the other back.") :
        m.what === "break" ? m.by === null ? "The projectiles meet" + on + " and destroy each other." : by + "projectile destroys the other one" + on + "." :
        by + moveOf(V.sides[m.by]) + (m.what === "turn" ? " sends the projectile back" : m.what === "swallow" ? " takes the projectile away" : " erases the projectile") + on + "."); }
    if (r.sides.screened) more.push("The edge of the screen matters here. This starts with the screen centred between the two" + (V.corner ? ", as far as the corner allows." : ".") + "");
    $("verdict").innerHTML = "<b>" + esc(((r.doubts.length || V.guards && (V.parry(r) || {}).maybe) && r.winner !== "none" ? "Uncertain: " : "") + say + then) + "</b>";
    $("vmore").innerHTML = more.concat(r.doubts.map(d => why[d])).map(t => "<p>" + esc(t) + "</p>").join("");
    $("vapart").value = V.apart; $("vapartnow").textContent = V.apart + " pixels"; $("vlate").value = V.late;
    $("vlatenow").textContent = V.late ? ticksOf(Math.abs(V.late)) + (V.late > 0 ? " later" : " earlier") : "at the same time";
    $("vtick").min = r.begin; $("vtick").max = z.tick ?? z.last; $("vcontact").disabled = r.tick === null; $("vplay").textContent = V.playing ? "Pause" : "Play";
    V.rows = Matchup.strip(z, V.after, (S.game.phases || []).length - 1, (S.game.phases || []).findIndex(p => p[0] === "freeze"));
    for (const e of document.querySelectorAll("#versus [data-after]")) e.hidden = (e.dataset.after === "1") !== !!(S.game.phases || []).length;
    for (const e of document.querySelectorAll("#versus [data-strict]")) e.hidden = (e.dataset.strict === "1") !== !!S.game.screen.strict;      /* texts for games with and without what follows a contact */
    for (const e of document.querySelectorAll("#versus [data-air]")) e.hidden = !S.game.screen.air;      /* blocking in the air */
    $("vblock").checked = V.blocks; $("vcorner").value = V.corner; $("vfree").textContent = freeText(V);
    $("vkey").innerHTML = (S.game.phases || []).map(([name, colour], k) => colour && V.rows.some(l => l.includes(k)) ? '<span><i class="dot" style="background:' + colour + '"></i>' + esc(name) + "</span>" : "").join(" ");
    history.replaceState(null, "", compareLink(V)); drawVersus();
  }
  /* ---- game speed: which ticks are drawn (speed.js). One choice for all three views. at: "v" compare, "g" guarding, "t" on a stage ---- */
  const speedNow = () => { const l = S.game.speeds; if (!l) return null; S.rates ||= {}; const r = S.rates[S.game.id] ||= { k: l.usual, from: 0 }; r.speed = l.list[r.k]; const ok = Speeds.starts(r.speed); if (!ok.includes(r.from)) r.from = ok[0]; return r; };
  const rateLink = () => { const r = speedNow(), l = S.game.speeds; return !r || r.k === l.usual && r.from === Speeds.starts(l.list[l.usual])[0] ? null : r.k + "." + r.from; };
  const rateFrom = (G, text) => { const [k, from] = (text || "").split(".").map(Number); if (text && G.speeds && G.speeds.list[k]) (S.rates ||= {})[G.id] = { k, from: from || 0 }; };
  /* ticks that pass on screen in dt ms, at the game's own rate */
  const passed = (dt, speed) => { const r = speedNow(); return dt / 1000 * S.game.tickHz * speed * (r ? Speeds.rate(r.speed) : 1); };
  const onward = (k, end) => { const r = speedNow(); return r ? Speeds.next(r.speed, r.from, k, end) : k; };
  function stripes(cx, z, long, y, h) {                                    /* over the ticks nobody sees */
    const r = speedNow(); if (!r) return; cx.save(); cx.strokeStyle = "rgba(12,9,16,.8)"; cx.lineWidth = 1.5;
    for (let k = 0; k < long; k++) if (Speeds.hidden(r.speed, r.from, k)) { cx.save(); cx.beginPath(); cx.rect(k * z, y, Math.max(1, z - 1), h); cx.clip(); cx.beginPath(); for (let a = -h; a < z; a += 4) { cx.moveTo(k * z + a, y + h); cx.lineTo(k * z + a + h, y); } cx.stroke(); cx.restore(); }
    cx.restore();
  }
  function renderSpeed(at, long, k, about) {
    const box = $(at + "rate"), r = speedNow(); box.hidden = !r; if (!r) return "";
    const l = S.game.speeds, ok = Speeds.starts(r.speed), one = l.list.length < 2, key = [S.game.id, r.k, r.from].join();
    if (box.dataset.key !== key) {
      box.dataset.key = key; const w = document.activeElement, back = box.contains(w) && w.dataset.rate;
      box.querySelector(".pick").innerHTML = one ? "" : '<label>Game speed <select data-rate="k">' + l.list.map((s, i) => '<option value="' + i + '"' + (i === r.k ? " selected" : "") + ">" + esc(s.name) + "</option>").join("") + "</select></label>" +
        (ok.length < 2 ? "" : '<span>Moment <b>' + (ok.indexOf(r.from) + 1) + "</b> of " + ok.length + '</span><button class="btn" data-rate="less" aria-label="Begin a moment earlier">&minus;</button><button class="btn" data-rate="more" aria-label="Begin a moment later">+</button>');
      if (back) { const e = box.querySelector('[data-rate="' + back + '"]'); if (e) e.focus(); }
    }
    const cv = box.querySelector("canvas"); cv.hidden = one; if (!one) {
      const W = cv.clientWidth, H = 30, dpr = window.devicePixelRatio || 1, z = W / long, cx = cv.getContext("2d"); cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + "px"; cx.setTransform(dpr, 0, 0, dpr, 0, 0);
      cx.font = "600 11px " + css("--sans"); cx.fillStyle = css("--muted"); cx.textBaseline = "middle"; cx.fillText("Frames", 2, 7);
      for (let a = 0, n = 0; a < long; n++) { let b = a; while (b < long - 1 && Speeds.hidden(r.speed, r.from, b)) b++; b++; cx.fillStyle = css(b - a > 1 ? "--violet" : n % 2 ? "--muted" : "--faint"); cx.globalAlpha = b - a > 1 ? .9 : .5; cx.fillRect(a * z, 15, Math.max(1, (b - a) * z - 1), 12); a = b; }
      cx.globalAlpha = 1; stripes(cx, z, long, 15, 12); cx.fillStyle = css("--text"); cx.fillRect(Math.min(W - 2, k * z), 13, 2, 17);
    }
    const text = (one ? [l.note] : Speeds.say(r.speed, r.from, about).concat(l.note || [])).filter(Boolean).map(t => "<p>" + esc(t) + "</p>").join(""), p = box.querySelector(".words"); if (p.innerHTML !== text) p.innerHTML = text;
    return one || !r.speed.skip.length ? "" : ", frame " + Speeds.frame(r.speed, r.from, k) + (Speeds.hidden(r.speed, r.from, k) ? " (this tick is never drawn)" : "");
  }
  const redraw = () => S.section === COMPARE ? (history.replaceState(null, "", compareLink(S.vs)), drawVersus()) : S.section === GUARD ? guardShow() || drawGuard() : S.section === CHAIN ? drawChain() : S.section === sceneName() ? drawScene() : (remember(), drawTravel());
  const activeRuns = rows => { const n = (S.game.phases || []).findIndex(p => p[0] === "active"), out = []; rows.forEach((row, i) => { for (let k = 0; k < row.length; k++) if (row[k] === n) { let e = k; while (row[e] === n) e++; out.push([i, k, e]); k = e; } }); return out; };
  /* ---- the strip: a row of coloured ticks per side, what each does up to the contact and, where it was measured, until both are free ---- */
  function freeText(V) {
    const r = V.r, a = V.after, name = r.done.length ? "last hit" : null, hit = a.how === "grab" ? "grab" : V.blocks ? "block" : "hit"; if (!(S.game.phases || []).length || r.tick === null && !r.done.length) return "";
    const air = V.blocks && r.done.length ? r.done[r.done.length - 1] : null;
    if (air && (r.tick === null || a.why)) {                               /* after a block in the air: when can they act again */
      const i = 1 - air.by, q = r.sides[i], n = q.frees - air.tick, f = Matchup.free(V.steps); if (r.tick !== null && r.tick < q.frees) return "";
      return V.who[i] + " can act again " + ticksOf(n) + " after the " + (r.done.length > 1 ? "last " : "") + "block" + (q.run.leap.again ? ", even in the air after a super jump. " : ", once back on the ground. ") + (r.tick === null && f ? (d => d ? V.who[d > 0 ? air.by : i] + " can act " + ticksOf(Math.abs(d)) + " sooner. " : "Both can act on the same tick. ")(f[i] - f[air.by]) : "") + "This is worked out from the game's rules.";
    }
    if (r.tick === null) {
      const f = Matchup.free(V.steps), d = f && f[1] - f[0]; return r.done.length && f ? "After the last hit " + (d ? V.who[d > 0 ? 0 : 1] + " can act " + ticksOf(Math.abs(d)) + " sooner. " : "both can act on the same tick. ") + "This is worked out from the game's rules and from what was measured on others." : "";
    }
    if (a.why) return { nothing: "", early: "What follows is not known here: it was only measured on an opponent who stands on the ground.", height: "What follows is not known here: this jump was measured from another height.",
      armour: "What follows is not known here: later hits of this move may still land, and enough of them get through the armour.",
      busy: V.who[r.hits[0] ? 1 : 0] + " cannot block here, in the middle of their own move.",
      unknown: "What follows this " + hit + " was not measured for a contact on tick " + (r.tick - r.sides[r.hits[0] ? 0 : 1].start + 1) + " of the move." }[a.why];
    const sum = l => l.reduce((n, p) => n + p[1], 0), own = sum(a.own), other = sum(a.other), plus = other - own, me = V.who[a.by], it = V.who[1 - a.by];
    return "After the " + (name || hit) + ", " + me + (own ? " is free in " + ticksOf(own) + " and " + it + " in " : " is already free and " + it + " is in ") + ticksOf(other) + ": " + (plus ? (plus > 0 ? me : it) + " can act " + ticksOf(Math.abs(plus)) + " sooner." : "both can act on the same tick.") +
      (a.from === null ? " This projectile did the same at every distance it was measured at, " + S.game.phasesFrom + "." : " This was measured " + S.game.phasesFrom + ", from " + a.from + " pixels.") +
      (a.held ? " Hit " + a.held + " gets through the armour." : a.held === 0 ? " The armour takes this without stun: that part follows from the game's rule." : "") +
      (a.held === 0 && a.mid ? " " + it + "'s own move goes on meanwhile, and what it hits is not known here." : a.mid ? " Here " + it + " is hit in the middle of a move. That can change how many hits of a move land, and then the numbers are off." : "");
  }
  function drawStrip() {
    const V = S.vs, names = S.game.phases || [], cv = $("vstrip"); $("vstrip").hidden = $("vkey").hidden = !names.length; if (!names.length) return;
    const free = names.length - 1, rows = V.rows, long = V.long = Math.max(...rows.map(r => r.length), 1), W = cv.clientWidth, H = 74, dpr = window.devicePixelRatio || 1, z = W / long, cx = cv.getContext("2d");
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + "px"; cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.textBaseline = "middle";
    rows.forEach((row, i) => {
      const y = 18 + i * 36; cx.font = "600 11px " + css("--sans"); cx.fillStyle = css("--muted"); Plates.write(cx, V.who[i], 2, y - 9, W - 4, 1, css("--pic")); cx.fillStyle = css("--grid"); cx.fillRect(0, y, W, 18);
      for (let k = 0, n; k < row.length; k += n) {
        for (n = 1; row[k + n] === row[k];) n++;
        if (row[k] === free) continue;
        cx.fillStyle = names[row[k]][1]; cx.fillRect(k * z, y, Math.max(1, n * z - 1), 18); cx.font = "600 11px " + css("--mono");
        if (cx.measureText(n).width + 4 < n * z) { cx.fillStyle = "#0c0910"; cx.textAlign = "center"; cx.fillText(n, (k + n / 2) * z, y + 9.5); cx.textAlign = "start"; }
      }
    });
    stripes(cx, z, long, 18, 18); stripes(cx, z, long, 54, 18);
    const line = (t, colour, w) => { cx.fillStyle = colour; cx.fillRect(Math.min(W - w, (t - V.r.begin) * z), 8, w, H - 8); };
    for (const q of V.steps) if (q.tick !== null) line(q.tick, css("--attack"), 2);
    line(V.tick, css("--text"), 2);
  }
  /* the jump a side's move came out of, as places on the stage: known for the height it was recorded at */
  const cameFrom = (s, q) => s.up !== null && q.run && q.run.lead && Math.abs(s.up - began(q.run)) <= 2 ? spots(q.run.lead).map(p => ({ x: q.x + (q.right ? -1 : 1) * p[0], y: p[1] })) : [];
  function drawVersus() {
    const V = S.vs; if (!V || !V.r || $("versus").hidden) return;
    const end = V.r.tick ?? V.r.last;
    if (!V.still || V.still.back !== S.back) {                             /* the view holds everything that happens up to the end */
      const all = []; for (let t = V.r.begin; t <= end; t++) for (const q of V.ready) all.push(...Matchup.at(q, t)); V.sides.forEach((s, i) => all.push(...cameFrom(s, V.at[i])));
      const xs = all.map(p => p.x); const ends = V.ends || [-700, 700]; let x0 = Math.min(...xs) - 90, x1 = Math.max(...xs) + 90;
      if (x1 - x0 < SCREEN_W) { const mid = Math.round((x0 + x1) / 2); x0 = mid - SCREEN_W / 2; x1 = x0 + SCREEN_W; }
      if (x0 < ends[0]) { x1 = Math.max(x1, ends[0] + SCREEN_W); x0 = ends[0]; } if (x1 > ends[1]) { x0 = Math.max(ends[0], Math.min(x0, ends[1] - SCREEN_W)); x1 = ends[1]; }      /* nothing to see beyond the walls */
      const y0 = Math.min(-S.game.floor, Math.min(...all.map(p => p.y)) - 110), still = document.createElement("canvas");
      still.width = x1 - x0; still.height = SCREEN_H - S.game.floor - y0; Object.assign(still, { back: S.back, x0, x1, y0 });
      still.left = SCREEN_W / 2 + x0 - (V.ends ? Math.round((V.ends[0] + V.ends[1]) / 2) : 0); still.top = S.game.floor + y0; V.still = still;
    }
    behind(V.still, climbed(t => -Math.min(...V.ready.map(q => Matchup.at(q, V.r.begin + t)[0].y)), V.tick - V.r.begin));
    const { x0, x1, y0, width: w, height: h } = V.still, { cx, z, vw } = sized($("vcanvas"), w, h, V.ready.reduce((n, q) => n + Matchup.at(q, V.tick)[0].x / 2, 0) - x0, V.tick);
    cx.drawImage(V.still, 0, 0, vw, h * z);
    if (S.grid) ruler(cx, x0, x1, y0, h, z);
    if (V.ends) for (const e of V.ends) if (e === x0 || e === x1) { cx.fillStyle = css("--mark"); cx.fillRect(e === x0 ? 0 : vw - 4, 0, 4, h * z); }      /* the wall */
    V.sides.forEach((s, i) => { const way = cameFrom(s, V.at[i]); if (!way.length) return;                                     /* the whole jump: how it got there, in dots, and what it does from there on */
      const go = [], put = l => { cx.beginPath(); l.forEach((p, n) => cx[n ? "lineTo" : "moveTo"]((p.x - x0) * z, (p.y - y0) * z)); cx.stroke(); }; for (let t = V.at[i].start; t <= end; t++) go.push(Matchup.at(V.ready[i], t)[0]);
      cx.strokeStyle = css("--mark"); cx.fillStyle = css("--mark"); cx.lineWidth = 2; way.forEach(p => { cx.beginPath(); cx.arc((p.x - x0) * z, (p.y - y0) * z, 3, 0, 7); cx.fill(); }); put(go); cx.globalAlpha = 1; });
    const now = V.steps.find(q => q.tick === V.tick), contact = !!now, struck = i => contact && !!now.hits[1 - i];
    [0, 1].sort((i, j) => struck(i) - struck(j)).forEach(i => Matchup.at(V.ready[i], V.tick).forEach(p =>
      sprite(cx, V.ready[i].ch, V.pics[i], V.pals[i], p.right, (p.x - x0) * z, (p.y - y0) * z, z, p.list, p.set, p.safe ? .55 : 1, true, struck(i) && !p.thing)));
    if (contact) for (const hit of now.hits) if (hit) {        /* where the two boxes overlap */
      const [a, b] = hit.boxes, l = Math.max(a[0] - a[2], b[0] - b[2]), r = Math.min(a[0] + a[2], b[0] + b[2]), t = Math.max(a[1] - a[3], b[1] - b[3]), u = Math.min(a[1] + a[3], b[1] + b[3]);
      cx.fillStyle = css("--attack"); cx.globalAlpha = .55; cx.fillRect((l - x0) * z, (t - y0) * z, Math.max(2, (r - l) * z), Math.max(2, (u - t) * z)); cx.globalAlpha = 1;
    }
    const tags = V.ready.map((q, i) => {                                   /* a name over each side, and HIT over whoever was hit */
      const p = Matchup.at(q, V.tick)[0], list = q.ch.lists[p.list], top = list && list.p.length ? Math.min(...list.p.map(b => b[4])) : -90, text = V.who[i] + (struck(i) ? (now.hits[1 - i].grab ? ": GRABBED" : V.stops(now) ? ": BLOCKS" : ": HIT") + (now.doubts.length ? "?" : "") : "");
      cx.font = (struck(i) ? "700 20px " : "600 13px ") + css("--sans"); return { text, hit: struck(i), font: cx.font, w: Plates.width(cx, text) + 16, h: struck(i) ? 30 : 22, x: (p.x - x0) * z, y: (p.y + top - y0) * z - 8 };
    });
    for (const g of tags) { g.x = Math.max(g.w / 2 + 4, Math.min(vw - g.w / 2 - 4, g.x)); g.y = Math.max(g.h + 4, g.y); }
    const [g, k] = tags; if (Math.abs(g.x - k.x) < (g.w + k.w) / 2 && Math.abs(g.y - k.y) < 32) { const up = g.y < k.y ? g : k, low = up === g ? k : g; up.y = Math.max(up.h + 4, low.y - low.h - 4); if (low.y - low.h < up.y) low.y = up.y + low.h + 4; }
    for (const g of tags) { cx.font = g.font; cx.fillStyle = g.hit ? "#d11f2f" : "rgba(12,9,16,.8)"; cx.fillRect(g.x - g.w / 2, g.y - g.h, g.w, g.h); cx.fillStyle = "#fff"; Plates.write(cx, g.text, g.x - g.w / 2 + 8, g.y - g.h / 2); }
    $("vtick").value = V.tick; drawStrip();
    const safe = V.ready.map((q, i) => Matchup.at(q, V.tick)[0].safe ? titleOf(V.sides[i]) + " cannot be hit" : "").filter(Boolean);
    $("vnow").textContent = "Tick " + V.tick + " of " + end + (contact ? ": " + V.who.filter((n, i) => struck(i)).join(" and ") + (now.hits[0] && now.hits[1] ? " get hit" : now.hits.some(h => h && h.grab) ? " gets grabbed" : V.stops(now) ? " blocks" : " gets hit") : "") + (safe.length ? " (" + safe.join(", ") + ")" : "");
    const first = V.steps[0], done = V.r.tick !== null && V.after && !V.after.why, free = done ? V.rows.map(l => l.reduce((n, p, k) => p === S.game.phases.length - 1 ? n : k + 1, 0)) : null;
    const long = Math.max(...V.rows.map(l => l.length), end - V.r.begin + 1); $("vnow").textContent += renderSpeed("v", long, V.tick - V.r.begin, { touch: first.tick === null ? null : first.tick - V.r.begin, what: V.guards ? "block" : first.hits.some(h => h && h.grab) ? "grab" : "hit", free, names: V.who, active: activeRuns(V.rows), total: long });
  }
  async function person(G, id) {                                           /* a character's data, loaded and decoded once */
    const key = G.id + "/" + id;
    if (!chars[key]) waiting[key] ||= load("data/" + key + ".js").then(() => decode(chars[key]));
    await waiting[key]; return chars[key];
  }

  /* ---- saving pictures: the sprite alone, no boxes or grid, at the chosen zoom ---- */
  function cropped(frames) {
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const f of frames) for (const p of S.ch.lists[f[0]].p) {
      const x = placeX(p, S.flip); x0 = Math.min(x0, x); y0 = Math.min(y0, p[4]); x1 = Math.max(x1, x + p[1] * TILE); y1 = Math.max(y1, p[4] + p[2] * TILE);
    }
    return x1 > x0 ? [x0, y0, x1, y1] : null;
  }
  function pngOf(k) {
    const f = S.anim.frames[k], b = f && cropped([f]); if (!b) return null;
    const pic = paint(S.ch, S.ch.lists[f[0]], colours(S.ch, S.pal), b, S.flip).cv, z = S.zoom || 3, cv = document.createElement("canvas"), cx = cv.getContext("2d");
    cv.width = pic.width * z; cv.height = pic.height * z; cx.imageSmoothingEnabled = false; cx.drawImage(pic, 0, 0, cv.width, cv.height);
    return cv;
  }
  function gifOf(a) {
    const b = cropped(a.frames); if (!b) return null;
    const pal = colours(S.ch, S.pal), z = S.zoom || 3, w = b[2] - b[0], h = b[3] - b[1], seen = new Map(), list = [], frames = [];
    let due = 0, spent = 0;
    for (const f of a.frames) {
      const d = new Uint32Array(paint(S.ch, S.ch.lists[f[0]], pal, b, S.flip).cv.getContext("2d").getImageData(0, 0, w, h).data.buffer), px = new Uint8Array(w * h * z * z);
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const v = d[y * w + x]; if (!v) continue;
        if (!seen.has(v)) { list.push([v & 255, v >> 8 & 255, v >> 16 & 255]); if (list.length > 255) throw new Error("more than 255 colours"); seen.set(v, list.length); }
        for (let r = 0; r < z; r++) px.fill(seen.get(v), ((y * z + r) * w + x) * z, ((y * z + r) * w + x + 1) * z);
      }
      due += f[4] ? 100 : 100 * f[1] / S.game.tickHz;                       /* a held frame shows for a second */
      const delay = Math.max(2, Math.round(due - spent)); spent += delay;    /* browsers slow down anything under 2 */
      frames.push({ pixels: px, delay });
    }
    return gifBytes({ width: w * z, height: h * z, colours: list, frames });
  }
  async function save(kind) {
    const say = t => { $("savenote").textContent = t; };
    try {
      const png = kind === "png" ? pngOf(S.k) : null, gif = kind === "gif" ? gifOf(S.anim) : null;
      if (!png && !gif) return say("There is no picture to save here.");
      const blob = png ? await new Promise(r => png.toBlob(r, "image/png")) : new Blob([gif], { type: "image/gif" });
      const a = document.createElement("a"), url = URL.createObjectURL(blob);
      a.href = url; a.download = [S.game.id, S.ch.id, S.anim.id, ...(png ? [S.k + 1] : [])].join("-") + "." + kind; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000); say("Saved " + a.download);
    } catch (e) { say("This could not be saved: " + e.message); }
  }

  /* ---- list ---- */
  const nameOf = a => a.names.length ? a.names[0][0] : null;
  const attacks = a => a.frames.some(f => f[5]);
  const theMove = () => S.ch.moves.find(m => m.id === S.move) || null;
  function renderMoves() {
    const ms = S.ch.moves, m = theMove(), box = $("move");
    box.hidden = !ms.length;
    box.innerHTML = '<option value="">Every move</option>' + ms.map(m => '<option value="' + m.id + '">' + esc(m.name) + "</option>").join("");
    box.value = m ? m.id : "";
    $("movefacts").hidden = !m;
    $("movefacts").innerHTML = m ? m.facts.map(([k, v]) => k[0].toUpperCase() + k.slice(1) + ": " + esc(v)).concat(m.anims.length ? [] : ["None of its animations are known yet"]).join("<br>") : "";
  }
  /* a box in words: pixels from the character's position, x as the stored sprite faces, height up from the position */
  const where = b => "x " + (b[1] - b[3]) + " to " + (b[1] + b[3]) + ", height " + (-b[2] - b[4]) + " to " + (b[4] - b[2]);
  function shown() {
    const q = S.q.trim().toLowerCase();
    const m = theMove(), has = m && new Set(m.anims.map(x => x[0]));
    return S.ch.anims.filter(a => (!has || has.has(a.id)) && (S.filter === "all" || (S.filter === "named" ? a.names.length : S.filter === "unnamed" ? !a.names.length : attacks(a))) &&
      (!q || (a.names.map(n => n[0]).join(" ") + " " + a.id + " " + hex(a.addr)).toLowerCase().includes(q)));
  }
  let eye = null;
  function renderList() {
    const all = shown(), by = {};
    for (const a of all) (by[a.group] ||= []).push(a);
    $("count").textContent = all.length + " of " + S.ch.anims.length + " animations, " + S.ch.anims.filter(a => a.names.length).length + " named";
    $("list").innerHTML = S.game.groups.filter(g => by[g[0]]).map(([g, label]) => "<h3>" + esc(label) + " (" + by[g].length + ")</h3>" + by[g].map(a =>
      '<button class="item" data-a="' + a.id + '"><canvas width="44" height="44"></canvas><span>' +
      (nameOf(a) ? esc(nameOf(a)) : '<span class="un">Unnamed ' + a.index + "</span>") +
      "<small>" + a.index + " &middot; " + hex(a.addr) + " &middot; " + a.frames.length + "f</small></span></button>").join("")).join("") ||
      '<p class="faint" style="padding:0 8px">Nothing matches.</p>';
    eye && eye.disconnect();
    eye = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { eye.unobserve(e.target); mini(e.target); } }), { root: $("list"), rootMargin: "200px" });
    $("list").querySelectorAll(".item").forEach(el => eye.observe(el));
    markList(false);
  }
  function mini(el) {
    const c = S.ch, a = c.anims.find(a => a.id === el.dataset.a), f = a && a.frames.find(f => c.lists[f[0]].p.length);
    if (!f) return;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const p of c.lists[f[0]].p) { x0 = Math.min(x0, p[3]); y0 = Math.min(y0, p[4]); x1 = Math.max(x1, p[3] + p[1] * TILE); y1 = Math.max(y1, p[4] + p[2] * TILE); }
    const pic = paint(c, c.lists[f[0]], colours(c, S.pal), [x0, y0, x1, y1], false).cv, cv = el.querySelector("canvas"), cx = cv.getContext("2d");
    const z = Math.min(44 / pic.width, 44 / pic.height, 1);
    cv.width = 44; cx.drawImage(pic, (44 - pic.width * z) / 2, (44 - pic.height * z) / 2, pic.width * z, pic.height * z);
  }
  function markList(scroll) {
    $("list").querySelectorAll(".item").forEach(el => {
      const on = S.anim && el.dataset.a === S.anim.id;
      el.classList.toggle("on", on);
      if (on && scroll) reveal($("list"), el);
    });
  }

  /* ---- details ---- */
  const LEVEL = { MEASURED: "seen in play", TRACED: "followed from the move's code", LABEL: "named by hand, not checked", INFERRED: "guessed from its place in the table" };
  const dl = rows => "<dl>" + rows.map(([k, v]) => "<dt>" + esc(k) + "</dt><dd>" + v + "</dd>").join("") + "</dl>";
  function ending(a) {
    const [kind, v] = a.end;
    if (kind === "loop") return v ? "repeats from frame " + (v + 1) : "repeats";
    if (kind === "goto") { const t = S.ch.anims.find(b => b.addr === v); return t ? 'continues into <a href="' + link(t) + '">' + esc(nameOf(t) || t.id) + "</a>" : "continues at " + hex(v); }
    return kind === "hold" ? "stays on the last frame until the game moves on" : "unknown: " + esc(v);
  }
  function renderAnim() {
    const a = S.anim, c = S.ch, group = S.game.groups.find(g => g[0] === a.group)[1];
    $("title").textContent = c.name + ": " + (nameOf(a) || "unnamed animation");
    $("sub").textContent = group + ", number " + a.index;
    document.title = c.name + " " + (nameOf(a) || a.id) + " - Gouki viewer";
    const ticks = a.frames.reduce((n, f) => n + f[1], 0), same = c.anims.filter(b => b !== a && b.addr === a.addr);
    const rows = a.names.length ? a.names.map((n, i) => [i ? "Also" : "Name", esc(n[0]) + '<span class="tag" title="' + esc(n[2]) + '">' + LEVEL[n[1]] + "</span>"]) : [["Name", "nobody has named this one yet"]];
    rows.push(["Address", hex(a.addr)], ["Length", a.frames.length + (a.frames.length === 1 ? " frame, " : " frames, ") + ticks + (ticks === 1 ? " tick" : " ticks")], ["Ending", ending(a)]);
    if (same.length) rows.push(["Same as", same.slice(0, 8).map(b => '<a href="' + link(b) + '">' + esc(b.id) + "</a>").join(", ") + (same.length > 8 ? " and " + (same.length - 8) + " more" : "")]);
    const used = c.moves.map(m => [m, m.anims.find(x => x[0] === a.id)]).filter(x => x[1]);
    if (used.length) rows.push(["Played by", used.map(([m, x]) => '<a href="' + link(a, 0, m.id) + '">' + esc(m.name) + "</a>" + (x[1] ? " (" + esc(x[1]) + ")" : "")).join(", ")]);
    for (const [k, v] of a.facts) rows.push([k[0].toUpperCase() + k.slice(1), esc(v)]);
    $("about").innerHTML = dl(rows);
    $("timeline").innerHTML = a.frames.map((f, i) => '<button data-k="' + i + '" class="' + (f[5] ? "hit" : "") + '" style="flex-grow:' + Math.max(1, f[4] ? 12 : f[1]) +
      '" title="Frame ' + (i + 1) + ", " + (f[4] ? "held" : f[1] + " ticks") + '">' + (a.frames.length <= 24 ? i + 1 : "") + "</button>").join("");
    markList(true);
  }
  function renderFrame() {
    const f = S.anim.frames[S.k];
    $("timeline").querySelectorAll("button").forEach((b, i) => b.classList.toggle("on", i === S.k));
    if (!f) { $("frame").innerHTML = "none"; $("pieces").innerHTML = ""; return; }
    const list = S.ch.lists[f[0]], sets = S.ch.boxes[f[2]];
    $("frame").innerHTML = dl([["Number", (S.k + 1) + " of " + S.anim.frames.length], ["Shown for", f[4] ? "until the game moves on" : f[1] + (f[1] === 1 ? " tick" : " ticks")],
      ["Record", hex(f[3])], ["Boxes", sets.length ? sets.map(b => ({ throw: "throw reach", throwable: "can be thrown" }[b[0]] || b[0]) + ": " + where(b)).join("<br>") : "none"],
      ["Attack", f[5] ? esc(f[5]) : "none"]]);
    if (S.playing) return;
    renderPieces(list);
  }
  function renderPieces(list) {
    $("pieces").innerHTML = "<thead><tr><th>#</th><th>tile</th><th>size</th><th>x, y</th><th>mirrored</th><th>colour line</th></tr></thead><tbody>" + list.p.map((p, i) =>
      '<tr data-p="' + i + '"><td>' + (i + 1) + "</td><td>" + hex(p[0], 5) + "</td><td>" + p[1] + " by " + p[2] + "</td><td>" + p[3] + ", " + p[4] + "</td><td>" +
      (["no", "left-right", "up-down", "both"][p[5]]) + "</td><td>" + p[6] + "</td></tr>").join("") + "</tbody>";
  }
  function renderPalettes() {
    const groups = {};
    S.ch.palettes.forEach((p, i) => (groups[p.group] ||= []).push('<option value="' + i + '">' + esc(p.label) + "</option>"));
    $("palette").innerHTML = Object.entries(groups).map(([g, o]) => '<optgroup label="' + esc(g) + '">' + o.join("") + "</optgroup>").join("");
    $("palette").value = S.pal;
  }
  function renderSwatches() {
    const used = new Set(); S.anim.frames.forEach(f => S.ch.lists[f[0]].p.forEach(p => used.add(p[6])));
    const pal = colours(S.ch, S.pal), own = S.ch.palettes[S.pal].lines;
    $("swatches").innerHTML = Object.keys(pal).filter(n => n in own || used.has(+n)).map(n => '<span class="swatch' + (used.has(+n) ? " used" : "") + '" title="' + (used.has(+n) ? "used" : "not used") + ' by this animation">' + n +
      "<b>" + pal[n].slice(1).reverse().map(c => '<i style="background:rgb(' + c + ')"></i>').join("") + "</b></span>").join("");
  }

  /* ---- state ---- */
  const link = (a, k, move = S.move) => {
    const worn = S.ch.palettes[S.pal].wear, more = [worn ? "wear=" + worn : S.pal ? "colours=" + S.pal : "", move ? "move=" + move : "", S.onstage ? "view=stage" : "", S.onstage && move && S.run ? "version=" + (S.run + 1) : "", S.onstage && S.backdrop && S.backdrop !== S.game.stages[0].id ? "stage=" + S.backdrop : "", S.onstage && rateLink() ? "rate=" + rateLink() : ""].filter(Boolean).join("&");
    return "#" + [S.game.id, S.ch.id, a.id, ...(k ? [k + 1] : [])].join("/") + (more ? "?" + more : "");
  };
  function pickMove(id) {
    S.auto = null; S.move = id; S.run = S.tick = 0; const m = theMove(), first = m && m.anims.map(x => S.ch.anims.find(a => a.id === x[0])).find(Boolean);      /* the move's own first, not the table's: that can be what it throws */
    renderMoves(); renderList(); first ? setAnim(first.id) : (markList(true), renderAnim(), remember()); renderTravel();
  }
  const remember = () => history.replaceState(null, "", link(S.anim, S.playing ? 0 : S.k));
  function setFrame(k) { S.k = k; S.left = S.anim.frames[k] ? Math.max(1, S.anim.frames[k][4] ? 60 : S.anim.frames[k][1]) : 0; S.hot = -1; renderFrame(); draw(); }
  function setAnim(id, k = 0) {
    S.anim = S.ch.anims.find(a => a.id === id) || S.ch.anims[0]; S.view = null;
    renderAnim(); renderSwatches(); setFrame(Math.min(k, Math.max(0, S.anim.frames.length - 1))); remember();
  }
  function setPlaying(on) { S.playing = on; $("play").textContent = on ? "Pause" : "Play"; renderFrame(); if (on) $("pieces").innerHTML = '<tbody><tr><td class="faint">Pause to see the pieces.</td></tr></tbody>'; remember(); }
  function step(n) { const len = S.anim.frames.length; if (!len) return; if (S.playing) setPlaying(false); setFrame((S.k + n + len) % len); remember(); }
  function advance() {
    const a = S.anim, last = S.k === a.frames.length - 1;
    if (!last) return setFrame(S.k + 1);
    if (!S.loop) return setPlaying(false);
    setFrame(a.end[0] === "loop" ? a.end[1] : 0);
  }
  /* ---- guarding: recorded exchanges, explained by guard.js.
     G: { doc: the rows of one character, other: the character on the other side, want: { attacks, stance, button, act, again }, row, story, tick, wait, playing, speed } ---- */
  const SHOWN = ["hurt", "push", "attack", "sparks", "ruler"], showing = { hurt: false, push: false, attack: true, sparks: true, ruler: true }, usual = "attack.sparks.ruler";
  const guards = {}, phaseOf = name => S.game.phases.findIndex(p => p[0] === name), BUTTONS = ["lp", "mp", "hp", "lk", "mk", "hk"];
  const guardLink = V => "#" + S.game.id + "/guard?" + new URLSearchParams({ who: V.doc.id, side: V.want.attacks ? "attacks" : "guards", attack: V.want.stance + "-" + V.want.button, answer: V.want.act, ...(V.want.again ? { again: 1 } : {}), ...(V.want.corner ? { corner: 1 } : {}), ...((s => s === usual ? {} : { show: s || "none" })(SHOWN.filter(n => showing[n]).join("."))), ...(S.backdrop !== null && S.backdrop !== (S.game.stages[0] || {}).id ? { stage: S.backdrop || "none" } : {}), ...(rateLink() ? { rate: rateLink() } : {}) });
  const rowOf = (V, w) => V.doc.rows.find(r => r.attacks === w.attacks && r.stance === w.stance && r.button === w.button && r.act === w.act && r.again === (w.again || 0) && (r.corner || 0) === (w.corner || 0));
  const pictures = c => c.shows ||= new Map(c.anims.flatMap(a => a.frames.map(f => [f[3], [f[0], f[2]]])));
  function renderGuard() {
    const V = S.guard, w = V.want, btn = (key, value, text, on, able, title) => '<button class="btn' + (on ? " on" : "") + '" data-' + key + '="' + value + '" aria-pressed="' + on + '"' + (able ? "" : " disabled") + (title ? ' title="' + title + '"' : "") + ">" + esc(text) + "</button>";
    if (!V.doc.rows.some(r => r.attacks === w.attacks)) w.attacks = V.doc.rows[0].attacks;
    if (w.again && (!/^(stand|crouch)$/.test(w.stance) || !rowOf(V, w))) w.again = 0;
    V.row = rowOf(V, w) || rowOf(V, { ...w, act: Guarding.plainly(w, V.doc.rows), again: 0 }) || Guarding.find(V.doc.rows, w) || V.doc.rows.find(r => r.attacks === w.attacks);
    Object.assign(w, { stance: V.row.stance, button: V.row.button, act: V.row.act, again: V.row.again });
    const me = V.ch, it = V.other, mirror = me === it; V.chs = w.attacks ? [me, it] : [it, me];
    V.names = V.chs.map((c, i) => mirror ? (i ? "The guarding " : "The attacking ") + c.name : c.name);
    const special = Guarding.isSpecial(w), jumps = Guarding.isJump(w), attack = special ? V.row.name + (V.row.strength ? " (" + V.row.strength + ")" : "") + (w.stance === "superspecial" ? " from a super jump" : w.stance === "airspecial" && !/\bair\b/i.test(V.row.name) ? " from the air" : "") : ({ stand: "Standing ", crouch: "Crouching ", over: "Cross-up ", dash: "Air dash ", float: "Floating ", twice: "Second jump ", super: "Super jump " }[w.stance] || "Jumping ") + w.button.toUpperCase();
    if (jumps) V.jump = w.stance; const jump = V.jump || "jump";
    V.story = Guarding.story(V.row, V.names, attack, phaseOf, S.game.guards, rowOf(V, { ...w, act: Guarding.plainly(w, V.doc.rows), again: 0 }));
    const mid = t => t.replace(/([^.:!?]) The (attacking|guarding) /g, "$1 the $2 ");      /* two of the same character: their names begin with a word */
    V.story.say = mid(V.story.say); for (const s of V.story.steps) s.text = mid(s.text);
    /* a partner who takes over in the middle: their pictures are fetched when they are needed */
    const takes = V.row.sub && V.row.sub[1], had = V.subs ||= {}; V.sub = takes && had[takes] !== 1 && had[takes] || null;
    if (takes && !had[takes]) { had[takes] = 1; person(S.game, takes).then(c => { had[takes] = c; if (S.guard === V && !$("guard").hidden) renderGuard(); }, () => { had[takes] = 0; }); }
    V.sides = V.row.sides.map((s, i) => { const shows = pictures(V.chs[i]); const x = Guarding.spread(s.x), y = Guarding.spread(s.y);
      const sub = i && V.sub && pictures(V.sub); return Guarding.spread(s.r).map((r, k) => ({ x: x[k], y: -y[k], turned: r < 0, show: (sub && k + 1 >= V.row.sub[0] ? sub : i && V.row.sub && k + 1 >= V.row.sub[0] ? new Map() : shows).get(Math.abs(r)) })); });
    V.pics = V.chs.map(cache); V.pals = V.chs.map((c, i) => colours(c, i && mirror && c.palettes.length > 1 ? 1 : 0));  V.still = null;
    /* sparks and shots: each looks like something in the shared art, or like something of one of the two */
    const from = [V.art, ...V.chs, V.sub].filter(Boolean); V.loose = (V.row.fx || []).map(([first, xs, ys, rs]) => { const x = Guarding.spread(xs), y = Guarding.spread(ys);
      return { first, at: Guarding.spread(rs).map((r, k) => { const c = from.find(c => pictures(c).has(Math.abs(r))); return c && { c, x: x[k], y: -y[k], turned: r < 0, show: c.shows.get(Math.abs(r)) }; }) }; });
    V.tick = Math.min(V.tick, V.story.length);
    $("gtitle").textContent = V.names[1] + " guards against " + V.chs[0].name + "'s " + attack + (w.corner ? ", back to the wall" : ""); document.title = $("gtitle").textContent + " - Gouki viewer";
    const thumb = S.game.characters.find(c => c.id === me.id).thumb; $("gface").innerHTML = '<img alt="" src="' + thumb + '"><span>' + esc(me.name) + "</span>";
    $("groles").innerHTML = btn("role", 1, me.name + " attacks", !!w.attacks, true) + btn("role", 0, me.name + " guards", !w.attacks, V.doc.rows.some(r => !r.attacks)) + '<span class="faint">against ' + esc(it.name) + "</span>";
    $("gmoves").innerHTML = [["stand", "Standing"], ["crouch", "Crouching"], [jump, "Jumping"]].map(([st, label]) => '<span class="faint">' + label + "</span>" + BUTTONS.map(b => { const can = V.doc.rows.some(r => r.attacks === w.attacks && r.stance === st && r.button === b);
      return btn("attack", st + "-" + b, b.toUpperCase(), st === w.stance && b === w.button, can, can ? label + " " + b.toUpperCase() : "Does not reach at any distance that was recorded"); }).join("")).join("");
    const kinds = Object.entries(Guarding.JUMPS).filter(([k]) => V.doc.rows.some(r => r.attacks === w.attacks && r.stance === k));
    $("gjumps").innerHTML = '<span class="faint">Kind of jump</span>' + kinds.map(([k, [text]]) => btn("jump", k, text, jumps && w.stance === k, true)).join("");
    /* specials: one button a move, and below it the strengths of the one chosen */
    const listed = stance => { const list = new Map(); for (const r of V.doc.rows) if (r.stance === stance && r.attacks === w.attacks && (r.corner || 0) === w.corner) { if (!list.has(r.name)) list.set(r.name, new Map()); list.get(r.name).set(r.button, r); } return list; };
    const list = listed("special"), airs = listed("airspecial"), supers = listed("superspecial"), mine = special ? [...{ special: list, airspecial: airs, superspecial: supers }[w.stance].get(V.row.name)] : [];
    $("gspecials").innerHTML = '<span class="faint">Special moves</span>' + [...list].map(([name, rows]) => btn("attack", "special-" + [...rows.keys()][0], name, w.stance === "special" && name === V.row.name, true)).join("");
    $("gairs").innerHTML = [["airspecial", airs, "From a jump"], ["superspecial", supers, "From a super jump"]].map(([stance, of, label]) => of.size ? '<span class="faint">' + label + "</span>" + [...of].map(([name, rows]) => btn("attack", stance + "-" + [...rows.keys()][0], name, w.stance === stance && name === V.row.name, true)).join("") : "").join("");
    $("gstrength").innerHTML = mine.length > 1 ? '<span class="faint">Version</span>' + mine.map(([b, r]) => btn("attack", w.stance + "-" + b, r.strength || "only one", b === w.button, true)).join("") : "";
    const kind = w.act.startsWith("push") ? "push" : w.act, has = act => V.doc.rows.some(r => r.attacks === w.attacks && r.stance === w.stance && r.button === w.button && r.act === act);
    $("ganswers").innerHTML = '<span class="faint">' + esc(V.chs[1].name) + "'s answer</span>" + Guarding.ANSWERS.filter(([id]) => S.game.guards.window || id !== "push" && id !== "cancel" || (S.game.guards.answers || {})[id]).filter(([id]) => id !== "air-super" || V.doc.rows.some(r => r.attacks === w.attacks && r.act === id)).filter(([id]) => w.stance === "over" ? has(id) : id !== "stay").map(([id, text]) => { const can = has(id === "push" ? "push-m" : id) || has(id); return btn("act", id, w.stance === "over" && id === "stand" ? "Hold the other way" : (S.game.guards.name || {})[id] || text, kind === id, can, can ? "" : id.startsWith("air") || jumps && w.stance !== "jump" && id !== "crouch" ? "Not recorded with this attack" : special ? id === "crouch" || id === "stand" ? "The attack does not touch a " + (id === "crouch" ? "low" : "high") + " guard here" : V.row.needs === "nothing" ? "This attack cannot be guarded" : V.row.needs === "unknown" ? "It was never blocked in the recordings" : "Did not come out in the recordings" : jumps && id === "crouch" ? "At this moment the attack passes over a crouching guard" : "Did not come out in the recordings"); }).join("");
    $("gplace").innerHTML = btn("place", 0, "In the open", !w.corner, true) + btn("place", 1, "Back to the wall", !!w.corner, V.doc.rows.some(r => r.corner && r.attacks === w.attacks && r.stance === w.stance && r.button === w.button));
    $("gextra").innerHTML = kind === "push" && w.act !== "push" ? '<span class="faint">With presses that are</span>' + Guarding.PUSH.map(([id, text]) => btn("act", id, text, w.act === id, has(id))).join("") :
      !special && !jumps && has(w.act) && V.doc.rows.some(r => r.again && r.attacks === w.attacks && r.stance === w.stance && r.button === w.button && r.act === w.act && (r.corner || 0) === w.corner) ? '<label class="faint"><input type="checkbox" id="gagain"' + (w.again ? " checked" : "") + "> " + "The attacker keeps pressing " + w.button.toUpperCase() + "</label>" : "";
    $("gsay").innerHTML = "<b>" + esc(V.story.say) + "</b>";
    $("gsteps").innerHTML = V.story.steps.map((s, i) => '<li><button data-step="' + i + '"><small>' + (s.from === s.to ? "tick " + s.from : "ticks " + s.from + " to " + s.to) + "</small><b>" + esc(s.title) + "</b><span>" + esc(s.text) + "</span></button></li>").join("");
    const used = new Set(V.story.p.flat()); $("gkey").innerHTML = S.game.phases.map(([name, colour], k) => colour && used.has(k) ? '<span><i class="dot" style="background:' + colour + '"></i>' + esc(name) + "</span>" : "").join(" ") + (S.game.guards.window ? ' <span><i class="dot answer"></i>answer possible</span>' : "");
    $("gnotes").innerHTML = S.game.guards.notes.map(t => "<li>" + esc(t) + "</li>").join("");
    $("gtick").max = V.story.length; $("gplay").textContent = V.playing ? "Pause" : "Play";
    $("gstage").innerHTML = '<option value="">None</option>' + S.game.stages.map(p => '<option value="' + p.id + '">' + esc(p.name) + "</option>").join(""); $("gstage").value = S.backdrop || "";
    guardShow(); drawGuard();
  }
  function guardShow() {
    document.querySelectorAll("#gshow [data-show]").forEach(b => { const on = showing[b.dataset.show]; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    history.replaceState(null, "", guardLink(S.guard));
  }
  /* what each side is doing, above its head; the two are kept apart */
  function tagOf(cx, vw, text, x, top, struck, colour) { cx.font = "600 13px " + css("--sans"); const w = Plates.width(cx, text) + 14; return { text, w, struck, colour, x: Math.max(w / 2 + 4, Math.min(vw - w / 2 - 4, x)), y: Math.max(28, top - 6) }; }
  function drawTags(cx, tags) {
    if (Math.abs(tags[0].x - tags[1].x) < (tags[0].w + tags[1].w) / 2 + 4 && Math.abs(tags[0].y - tags[1].y) < 26) { const low = tags[0].y > 54 ? 1 : 0; tags[1 - low].y = tags[low].y + (tags[low].y > 54 ? -26 : 26); }
    for (const g of tags) { cx.font = "600 13px " + css("--sans"); cx.fillStyle = g.struck ? "#d11f2f" : "rgba(12,9,16,.85)"; cx.fillRect(g.x - g.w / 2, g.y - 22, g.w, 22); cx.fillStyle = g.colour || "#fff"; cx.fillRect(g.x - g.w / 2, g.y - 3, g.w, 3); cx.fillStyle = "#fff"; Plates.write(cx, g.text, g.x - g.w / 2 + 7, g.y - 12); }
  }
  const whoAt = (V, i, tick) => i && V.sub && tick >= V.row.sub[0] ? V.sub : V.chs[i];
  function drawGuard() {
    const V = S.guard; if (!V || !V.row || $("guard").hidden) return;
    const narrow = $("gcanvas").parentElement.clientWidth < 600, all = V.sides.flat(), k = V.tick - 1;
    if (!V.still || V.still.back !== S.back || V.still.near !== narrow) {
      const near = narrow, room = near ? 60 : 80, least = near ? 240 : SCREEN_W; let x0 = Math.min(...all.map(p => p.x)) - room, x1 = Math.max(...all.map(p => p.x)) + room; if (x1 - x0 < least) { const mid = Math.round((x0 + x1) / 2); x0 = mid - least / 2; x1 = x0 + least; }
      const { body, stage } = S.game.screen, wall = V.row.corner ? V.sides[1][0].x + body : null, middle = !S.game.guards.middle ? 0 : wall !== null ? wall - stage / 2 : S.game.guards.middle;      /* where the captured screen was */
      if (middle) { if (x0 < middle - stage / 2) { x1 = Math.max(x1, middle - stage / 2 + least); x0 = middle - stage / 2; } if (x1 > middle + stage / 2) { x0 = Math.max(middle - stage / 2, Math.min(x0, middle + stage / 2 - least)); x1 = middle + stage / 2; } }
      if (wall !== null) { x0 = Math.min(x0, wall - least); x1 = wall; }                  /* nothing to see beyond the wall */
      const y0 = Math.min(-150, Math.min(...all.map(p => p.y)) - 110), still = document.createElement("canvas"); still.width = x1 - x0; still.height = SCREEN_H - S.game.floor - y0; Object.assign(still, { back: S.back, x0, x1, y0, near, wall });
      still.left = SCREEN_W / 2 + x0 - middle; still.top = S.game.floor + y0; V.still = still;
    }
    behind(V.still, 0);
    const { x0, x1, y0, width: w, height: h } = V.still, { cx, z, vw } = sized($("gcanvas"), w, h, (V.sides[0][k].x + V.sides[1][k].x) / 2 - x0, V.tick), met = V.row.met.filter(m => m[0] === V.tick), struck = i => met.some(m => m[1] === "ad"[i] && m[2] === "hit");
    cx.drawImage(V.still, 0, 0, vw, h * z);
    if (showing.ruler) ruler(cx, x0, x1, y0, h, z);
    if (V.still.wall !== null) { cx.fillStyle = css("--mark"); cx.fillRect(vw - 4, 0, 4, h * z); }
    [1, 0].forEach(i => { const p = V.sides[i][k]; const c = whoAt(V, i, V.tick); if (p.show) sprite(cx, c, c === V.chs[i] ? V.pics[i] : c.guardPics ||= cache(), c === V.chs[i] ? V.pals[i] : colours(c, 0), (i === 0) !== p.turned, (p.x - x0) * z, (p.y - y0) * z, z, p.show[0], p.show[1], 1, showing, struck(i)); });
    if (showing.sparks) for (const o of V.loose) { const p = o.at[V.tick - o.first]; if (p) sprite(cx, p.c, p.c.loosePics ||= cache(), colours(p.c, 0), !p.turned, (p.x - x0) * z, (p.y - y0) * z, z, p.show[0], p.show[1], 1, p.c === V.art ? null : showing); }
    const doing = i => { const n = V.story.p[i][k]; return met.some(m => m[1] === "ad"[i]) ? (struck(i) ? "HIT" : "BLOCKS") : S.game.phases[n][0]; };
    const tall = (i, p) => { const l = p.show && whoAt(V, i, V.tick).lists[p.show[0]].p; return l && l.length ? Math.min(...l.map(b => b[4])) : -100; };
    const tags = [0, 1].map(i => { const p = V.sides[i][k]; return tagOf(cx, vw, whoAt(V, i, V.tick).name + ": " + doing(i), (p.x - x0) * z, (p.y + tall(i, p) - y0) * z, struck(i), S.game.phases[V.story.p[i][k]][1]); });
    drawTags(cx, tags);
    const open = V.story.window.find(([a, b]) => V.tick >= a && V.tick <= b);
    $("gtick").value = V.tick; $("gnow").textContent = "Tick " + V.tick + " of " + V.story.length + ", " + (n => n + (n === 1 ? " pixel" : " pixels"))(Math.abs(V.sides[1][k].x - V.sides[0][k].x)) + " apart" + (open ? ", " + ticksOf(open[1] - V.tick + 1) + " left to answer" : "") + renderSpeed("g", V.story.length, k, { touch: V.row.at - 1, what: V.row.met[0][2] === "block" ? "block" : V.row.met[0][2], free: V.story.free.every(t => t <= V.story.length) ? V.story.free.map(t => t - 1) : null, names: V.names, active: activeRuns(V.story.p), total: V.story.length });
    document.querySelectorAll("#gsteps button").forEach((b, i) => { const s = V.story.steps[i], on = V.tick >= s.from && V.tick <= s.to; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current"); });
    drawGuardStrip();
  }
  function drawGuardStrip() {
    const V = S.guard, cv = $("gstrip"), W = cv.clientWidth, H = S.game.guards.window ? 110 : 74, dpr = window.devicePixelRatio || 1, long = V.story.length, z = W / long, cx = cv.getContext("2d"), names = S.game.phases, free = names.length - 1;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + "px"; cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.textBaseline = "middle";
    const label = (t, y) => { cx.font = "600 11px " + css("--sans"); cx.fillStyle = css("--muted"); Plates.write(cx, t, 2, y - 9, W - 4, 1, css("--pic")); cx.fillStyle = css("--grid"); cx.fillRect(0, y, W, 18); }, count = (from, n, y) => { cx.font = "600 11px " + css("--mono"); if (cx.measureText(n).width + 4 < n * z) { cx.fillStyle = "#0c0910"; cx.textAlign = "center"; cx.fillText(n, (from + n / 2) * z, y + 9.5); cx.textAlign = "start"; } };
    V.story.p.forEach((row, i) => { const y = 18 + i * 36; label(V.names[i], y);
      for (let k = 0, n; k < row.length; k += n) { for (n = 1; row[k + n] === row[k];) n++; if (row[k] === free) continue; cx.fillStyle = names[row[k]][1]; cx.fillRect(k * z, y, Math.max(1, n * z - 1), 18); count(k, n, y); } });
    if (S.game.guards.window) label("Time to answer. Pale: too early for a push block to come out yet", 90);
    V.story.window.forEach(([a, b], k) => { const early = k ? 0 : Math.min(b - a + 1, S.game.guards.soonest - 1); cx.fillStyle = css("--violet"); cx.globalAlpha = .4; cx.fillRect((a - 1) * z, 90, early * z - 1, 18); cx.globalAlpha = 1; cx.fillRect((a - 1 + early) * z, 90, (b - a + 1 - early) * z - 1, 18); count(a - 1, b - a + 1, 90); });
    stripes(cx, z, long, 18, 18); stripes(cx, z, long, 54, 18);
    const line = (t, colour) => { cx.fillStyle = colour; cx.fillRect(Math.min(W - 2, (t - 1) * z), 8, 2, H - 8); };
    for (const m of V.row.met) line(m[0], css("--attack"));
    line(V.tick, css("--text"));
  }
  /* ---- chains: the rules and the player are chains.js. C: { game, doc, ch, foe, where, route, waits, gap, play: what the player says, sides, tick, wait, playing, speed } ---- */
  const linked = {}, WHERE = { ground: "On the ground", jump: "In a jump", super: "In a super jump" }, GAP = 45;
  const chainLink = C => "#" + S.game.id + "/chains?who=" + C.ch.id + (C.where === "ground" ? "" : "&where=" + C.where) + "&route=" + (Chains.write(C.route) || "none") + (C.gap === GAP ? "" : "&apart=" + C.gap) + (C.waits.some(Boolean) ? "&wait=" + C.waits.slice(0, C.route.length - 1).map(w => w || 0).join(".") : "") + (S.backdrop !== null && S.backdrop !== (S.game.stages[0] || {}).id ? "&stage=" + (S.backdrop || "none") : "");
  const stepName = (C, s) => (C.where !== "ground" ? "Jumping " : s.low ? "Crouching " : "Standing ") + s.b.toUpperCase();
  function chainRun(C, s) {                                                /* the recording that shows a step on its tile: the near one where near and far differ, as the chains were tried up close */
    const m = C.ch.moves.find(m => m.id === stepName(C, s).toLowerCase().replace(" ", "-")), able = m ? m.performed.filter(fit) : [];
    return (C.where === "super" && able.find(p => /super jump/.test(p.label))) || able.find(p => !p.apart || p.apart[0] <= 45 && p.apart[1] >= 45) || able[0] || null;
  }
  function chainPlay(C) {
    const both = [C.ch, C.foe].map(pictures), look = (side, r) => { const at = both[side].get(r); return at ? [C.ch, C.foe][side].boxes[at[1]] : []; };
    C.play = C.route.length ? Chains.play(C.doc, C.ch.id, C.where, C.route, { gap: C.gap, waits: C.waits, look, strict: C.doc.strict ? 1 : 0 }) : null;
    C.sides = C.play && C.play.sides.map((l, i) => l.map(([x, y, r, state]) => ({ x, y: -y, turned: r < 0, show: both[i].get(Math.abs(r)), state }))); C.spots = C.sides ? C.sides[0] : [];
  }
  /* what became of the route, in words */
  function chainSaid(C) {
    const P = C.play; if (!P) return C.route.length ? "This attack does not touch somebody at the same height." : ""; const name = i => stepName(C, C.route[i]), n = C.route.length, hit = P.steps.filter(s => s.touch !== null).length, bad = P.steps.findIndex(s => s.touch === null), lone = P.hits.find((h, k) => k && h.combo === 1 && h.step !== P.hits[k - 1].step);
    if (bad >= 0) { const s = P.steps[bad]; return (hit ? "Only " + (hit === 1 ? "the first attack touches" : "the first " + bad + " attacks touch") + ": " : "") + name(bad) + (s.from === null ? (C.where !== "ground" ? " does not come out any more before the landing." : " does not come out: the one before it touched nobody.") : s.short > 0 ? " misses by " + s.short + (s.short === 1 ? " pixel." : " pixels.") : s.doubt ? " starts from further away than it was recorded, and whether it touches is not known." : " misses."); }
    return n === 1 ? name(0) + " hits" + (P.hits.length > 1 ? " " + P.hits.length + " times." : ".") : lone ? "All " + n + " touch, but " + name(lone.step) + " comes too late for a combo: the other side was free again and could block it." : "All " + n + " hit, as one combo of " + P.hits.length + " hits.";
  }
  function renderChain() {
    const C = S.chain, ways = C.doc.who[C.ch.id], again = C.doc.touch, pal = colours(C.ch, 0), next = Chains.follow(C.doc, ways, C.where, C.route), open = next.filter(n => n.ok), ring = Chains.loop(C.doc, ways, C.where), best = Chains.longest(C.doc, ways, C.where);
    C.times = Chains.times(ways, C.where, C.route); chainPlay(C); C.tick = 1; C.wait = 0; C.still = null; C.pics ||= cache(); C.foePics ||= cache();
    const btn = (key, value, text, on, able = true) => '<button class="btn' + (on ? " on" : "") + '" data-' + key + '="' + value + '" aria-pressed="' + !!on + '"' + (able ? "" : " disabled") + ">" + esc(text) + "</button>";
    $("ctitle").textContent = C.ch.name + "'s chains"; document.title = C.ch.name + "'s chains - Gouki viewer";
    $("cface").innerHTML = '<img alt="" src="' + S.game.characters.find(c => c.id === C.ch.id).thumb + '"><span>' + esc(C.ch.name) + "</span>";
    $("cwhere").innerHTML = Object.keys(WHERE).filter(w => w === "ground" || ways[w]).map(w => btn("where", w, WHERE[w], w === C.where)).join("");
    const tile = (s, extra, small, on) => '<button class="tile' + (on ? " on" : "") + '" ' + extra + "><canvas></canvas><span>" + esc(stepName(C, s)) + "</span><small>" + esc(small) + "</small></button>";
    $("croute").innerHTML = C.route.map((s, i) => (i ? '<i aria-hidden="true">&#9658;</i>' : "") + tile(s, 'data-at="' + i + '" title="Show this attack"', !C.play || C.play.steps[i].from === null ? "" : i ? "tick " + (C.play.steps[i].from + 1) : "first", false)).join("") || '<p class="faint">Pick an attack below to start with.</p>';
    $("cedit").innerHTML = btn("undo", 1, "Take back the last", false, C.route.length > 0) + btn("clear", 1, "Start over", false, C.route.length > 0) + (best.length > 1 ? btn("best", 1, "Longest route", Chains.write(best) === Chains.write(C.route)) : "") + (ring ? btn("ring", 1, "Route that loops", false) : "");
    const said = C.route.map(s => (C.where === "ground" && s.low ? "crouching " : "") + s.b.toUpperCase()).join(" > "), fresh = open.filter(n => !n.again);
    const circle = ring && C.route.some((s, i) => C.route.findIndex(t => Chains.same(s, t)) < i && C.route.slice(0, i).some(t => !Chains.same(s, t)));
    $("csay").innerHTML = "<b>" + (!C.route.length ? "Nothing pressed yet." : esc(said[0].toUpperCase() + said.slice(1)) + ".") + "</b><p>" + esc(chainSaid(C)) + "</p><p>" + (!C.route.length ? "Every attack can come first." : C.play && C.play.steps.some(s => s.touch === null) ? "" : (open.length ? (fresh.length ? fresh.length + (fresh.length === 1 ? " attack" : " attacks") + " can follow" : "Only the same button again can follow") + (open.length > fresh.length && fresh.length ? ", or the same button again" : "") + (again ? ", once this one touches." : ", even when this one misses.") : "Nothing chains from here: the route ends.")
      + (circle ? " By the rule this can go round for ever: it ends when the other side is pushed out of reach." : "")) + "</p>";
    const row = (title, list) => "<h3>" + title + '</h3><div class="tiles across" style="--across:6">' + list.map(n => tile(n, 'data-add="' + Chains.write([n]) + '"' + (n.ok ? "" : ' disabled title="' + esc(n.why) + '"'), !n.ok ? "" : n.again ? "again" : n.untried ? "by the rule" : "", false)).join("") + "</div>";
    const reasons = [...new Set(next.filter(n => !n.ok && n.why).map(n => n.why))].map(why => { const all = next.filter(n => n.why === why).map(n => stepName(C, n)); return "<p>" + esc(all.join(", ").replace(/, ([^,]*)$/, " and $1") + ": " + why[0].toLowerCase() + why.slice(1)) + ".</p>"; }).join("");
    $("cnext").innerHTML = "<h2>" + (C.route.length ? "What can come next" : "What to start with") + "</h2>" + (C.where === "ground" ? row("Standing", next.filter(n => !n.low)) + row("Crouching", next.filter(n => n.low)) : row(C.where === "jump" ? "Jumping" : "Super jumping", next)) + reasons;
    $("cgap").value = C.gap; $("cgaps").textContent = C.gap + " pixels"; $("cgap").setAttribute("aria-valuetext", C.gap + " pixels");
    const step = (i, s) => { const at = Math.min(s.choices - 1, C.waits[i] || 0), one = s.choices === 1; return '<div class="when"><b>' + esc(stepName(C, C.route[i + 1])) + "</b>" + (one ? '<span class="faint">recorded with one timing only</span>' : '<input type="range" data-when="' + i + '" min="0" max="' + (s.choices - 1) + '" value="' + at + '" aria-label="When ' + esc(stepName(C, C.route[i + 1])) + ' is pressed" aria-valuetext="' + (at ? at + " ticks after the earliest" : "as early as possible") + '">')
      + "<span>" + (at ? at + (at === 1 ? " tick" : " ticks") + " after the earliest" : "earliest") + (one ? "" : ", of " + (s.choices - 1)) + '</span><span class="faint">pressed on tick ' + (s.from + s.press + 1) + ", comes out on tick " + (s.out + 1) + "</span>" + "</div>"; };
    const times = C.play ? C.play.steps.map((s, i) => s.press === null || i + 1 >= C.route.length ? "" : step(i, s)).join("") : "";
    $("ctimes").hidden = !times; $("ctimes").innerHTML = "<h2>When each button is pressed</h2>" + times + '<div class="row"><button class="btn" data-all="0">All as early as possible</button><button class="btn" data-all="1">All as late as possible</button></div>';
    document.querySelectorAll("#cshowing [data-show]").forEach(b => { const on = showing[b.dataset.show]; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    document.querySelectorAll("#croute .tile").forEach((b, i) => portrait(b.querySelector("canvas"), C.ch, chainRun(C, C.route[i]), false, pal));
    document.querySelectorAll("#cnext .tile").forEach(b => portrait(b.querySelector("canvas"), C.ch, chainRun(C, Chains.read(b.dataset.add)[0]), false, pal));
    $("cnotes").innerHTML = C.doc.notes.map(t => "<li>" + esc(t) + "</li>").join("");
    $("cshow").hidden = !C.spots.length; $("ctick").max = C.spots.length; $("cplay").textContent = C.playing ? "Pause" : "Play"; $("cspeed").value = C.speed;
    $("cstage").innerHTML = '<option value="">None</option>' + S.game.stages.map(p => '<option value="' + p.id + '">' + esc(p.name) + "</option>").join(""); $("cstage").value = S.backdrop || "";
    history.replaceState(null, "", chainLink(C)); drawChain();
  }
  const chainTo = tick => { const C = S.chain; C.playing = false; C.tick = Math.max(1, Math.min(C.spots.length, tick)); $("cplay").textContent = "Play"; drawChain(); };
  function drawChain() {
    const C = S.chain; if (!C || !C.spots || !C.spots.length || $("chain").hidden) return;
    const near = $("ccanvas").parentElement.clientWidth < 600, k = C.tick - 1, all = C.sides.flat(), P = C.play, met = P.hits.find(h => h.tick === k), i = P.steps.reduce((n, s, j) => s.from !== null && s.from <= k ? j : n, 0), s = P.steps[i];
    if (!C.still || C.still.back !== S.back || C.still.near !== near) {
      const least = near ? 240 : SCREEN_W; let x0 = Math.min(...all.map(p => p.x)) - 70, x1 = Math.max(...all.map(p => p.x)) + 80; if (x1 - x0 < least) { x0 = Math.round((x0 + x1 - least) / 2); x1 = x0 + least; }
      const y0 = Math.min(-150, Math.min(...all.map(p => p.y)) - 110), still = document.createElement("canvas"); still.width = x1 - x0; still.height = SCREEN_H - S.game.floor - y0;
      still.left = Math.round(SCREEN_W / 2 - (x0 + x1) / 2) + x0; still.top = S.game.floor + y0; C.still = Object.assign(still, { back: S.back, near, x0, y0 });
    }
    behind(C.still, 0);
    const [a, d] = C.sides.map(l => l[k]), { x0, y0, width: w, height: h } = C.still, { cx, z, vw } = sized($("ccanvas"), w, h, (a.x + d.x) / 2 - x0, C.tick);
    cx.drawImage(C.still, 0, 0, vw, h * z); if (showing.ruler) ruler(cx, x0, x0 + w, y0, h, z);
    const chs = [C.ch, C.foe], put = (n, p, red) => p.show && sprite(cx, chs[n], n ? C.foePics : C.pics, colours(chs[n], 0), p.turned === !!n ? true : false, (p.x - x0) * z, (p.y - y0) * z, z, p.show[0], p.show[1], 1, showing, red);
    put(1, d, !!met); put(0, a, false);
    const top = (n, p) => { const l = p.show && chs[n].lists[p.show[0]].p; return l && l.length ? Math.min(...l.map(b => b[4])) : -100; }, count = P.hits.filter(h => h.tick <= k).pop();
    drawTags(cx, [[0, a, i + 1 + ". " + stepName(C, C.route[i])], [1, d, met ? "hit " + met.combo : d.state ? "reeling, " + count.combo + (count.combo === 1 ? " hit" : " hits") : "free"]].map(([n, p, text]) => tagOf(cx, vw, text, (p.x - x0) * z, (p.y + top(n, p) - y0) * z, n && !!met, n && d.state ? css("--attack") : css("--accent"))));
    $("ctick").value = C.tick; $("cnow").textContent = "Tick " + C.tick + " of " + C.spots.length + ": " + stepName(C, C.route[i]) + (met ? ", touching" : a.state === 2 ? ", both stand still for the hit" : "") + (s.out !== null && k >= s.from + s.press && k < s.out ? ". The next one is pressed and comes out on tick " + (s.out + 1) : "") + ". " + Math.round(d.x - a.x) + " pixels apart";
    document.querySelectorAll("#croute .tile").forEach((b, j) => b.classList.toggle("on", j === i)); drawChainStrip();
  }
  /* above: the attacks, dark where the hit freezes them, a mark where a button goes down; below: how long the other side reels */
  function drawChainStrip() {
    const C = S.chain, cv = $("cstrip"), W = cv.clientWidth, H = 74, dpr = window.devicePixelRatio || 1, n = C.spots.length, z = W / n, cx = cv.getContext("2d"), P = C.play;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + "px"; cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.textBaseline = "middle";
    [C.ch.name, C.foe.name].forEach((t, i) => { const y = 18 + i * 36; cx.font = "600 11px " + css("--sans"); cx.fillStyle = css("--muted"); Plates.write(cx, t, 2, y - 9, W - 4, 1, css("--pic")); cx.fillStyle = css("--grid"); cx.fillRect(0, y, W, 18); });
    const box = (from, to, y, colour, text) => { cx.fillStyle = colour; cx.fillRect(from * z, y, Math.max(1, (to - from) * z - 1), 18); cx.font = "600 11px " + css("--mono"); if (text && cx.measureText(text).width + 4 < (to - from) * z) { cx.fillStyle = "#0c0910"; cx.textAlign = "center"; cx.fillText(text, (from + to) / 2 * z, y + 9.5); cx.textAlign = "start"; } };
    P.steps.forEach((s, i) => { if (s.from === null) return; const next = P.steps[i + 1], end = next && next.from !== null ? next.from : C.sides[0].findLastIndex(p => p.state) + 1; box(s.from, end, 18, css("--accent"), C.route[i].b.toUpperCase()); });
    C.sides[1].forEach((p, k) => { if (p.state) { cx.fillStyle = css("--attack"); cx.fillRect(k * z, 54, z + .5, 18); } }); C.sides[0].forEach((p, k) => { if (p.state === 2) { cx.fillStyle = "rgba(12,9,16,.45)"; cx.fillRect(k * z, 31, z + .5, 5); } });
    const line = (t, colour, y, h) => { cx.fillStyle = colour; cx.fillRect(Math.min(W - 2, t * z), y, 2, h); };
    for (const s of P.steps) if (s.press !== null) line(s.from + s.press, css("--violet"), 12, 26); for (const h of P.hits) line(h.tick, css("--text"), 40, 34); line(C.tick - 1, css("--text"), 8, H - 8);
  }
  /* ---- situations that were recorded as a whole. The page has no words for them: they come from data/air/<game>.js (cps2/viewer/air.py has the format).
     Q: { game, doc, chs, pick: what is chosen, case, sides, loose, tick, wait, playing, speed } ---- */
  const filmed = {}, filmOf = G => (SpriteViewer.known.find(k => k[0] === G.id) || [])[3] || null, sceneName = () => S.game && filmOf(S.game);
  const sceneLink = Q => "#" + S.game.id + "/scene?show=" + Q.pick + (S.backdrop !== null && S.backdrop !== (S.game.stages[0] || {}).id ? "&stage=" + (S.backdrop || "none") : "");
  /* the case that has this choice and as many of the others as there are */
  function nearest(doc, pick) { if (doc.cases[pick]) return pick; const want = pick.split("."), alike = k => k.split(".").reduce((n, v, i) => n * 2 + (v === want[i]), 0); return Object.keys(doc.cases).reduce((a, b) => alike(b) > alike(a) ? b : a); }
  function renderScene() {
    const Q = S.scene, d = Q.doc, [group, ...chosen] = Q.pick.split("."), G = d.groups.find(g => g.id === group), c = Q.case = d.cases[Q.pick], spread = Guarding.spread;
    const btn = (pick, text, on, able = true) => '<button class="btn' + (on ? " on" : "") + '" data-pick="' + pick + '" aria-pressed="' + on + '"' + (able ? "" : " disabled") + ">" + esc(text) + "</button>";
    const row = (label, inner) => '<div class="row" role="group" aria-label="' + esc(label) + '"><span class="faint">' + esc(label) + "</span>" + inner + "</div>";
    $("sset").innerHTML = '<div class="row" role="group" aria-label="Situation">' + d.groups.map(g => btn(g === G ? Q.pick : nearest(d, g.id), g.title, g === G)).join("") + "</div>" +
      G.choices.map(([label, options], i) => row(label, options.map(([id, text]) => { const pick = [group, ...chosen.map((v, k) => k === i ? id : v)].join("."); return btn(pick, text, id === chosen[i], !!d.cases[pick] || i === 0); }).join(""))).join("");
    $("stitle").textContent = G.title; document.title = G.title + " - Gouki viewer"; $("ssay").innerHTML = "<b>" + esc(c.say) + "</b><p>" + esc(c.more) + "</p>";
    Q.p = c.sides.map(s => spread(s.p)); Q.long = Q.p[0].length; Q.pics ||= Q.chs.map(cache); Q.pals ||= Q.chs.map(ch => colours(ch, 0)); Q.still = null; Q.tick = Math.min(Q.tick, Q.long);
    Q.sides = c.sides.map((s, i) => { const x = spread(s.x), y = spread(s.y), shows = pictures(Q.chs[i]); return spread(s.r).map((r, k) => ({ x: x[k], y: -y[k], turned: r < 0, show: shows.get(Math.abs(r)) })); });
    Q.loose = c.shots.map(([first, xs, ys, rs]) => { const x = spread(xs), y = spread(ys); return { first, at: spread(rs).map((r, k) => ({ x: x[k], y: -y[k], turned: r < 0, show: pictures(Q.chs[0]).get(Math.abs(r)), ghost: Q.chs[0].anims.some(a => a.group !== "projectiles" && a.frames.some(f => f[3] === Math.abs(r))) })) }; });
    $("ssteps").innerHTML = c.steps.map(([a, b, title, text], i) => '<li><button data-step="' + i + '"><small>' + (a === b ? "tick " + a : "ticks " + a + " to " + b) + "</small><b>" + esc(title) + "</b><span>" + esc(text) + "</span></button></li>").join("");
    const used = new Set(Q.p.flat()); $("skey").innerHTML = d.phases.map(([name, colour], k) => colour && used.has(k) ? '<span><i class="dot" style="background:' + colour + '"></i>' + esc(name) + "</span>" : "").join(" ") + (c.bar ? ' <span><i class="dot answer"></i>' + esc(c.bar[0].toLowerCase()) + "</span>" : "");
    $("stables").innerHTML = d.tables.map(t => '<section class="card"><h2>' + esc(t.title) + '</h2><div class="wide"><table class="facts"><thead><tr>' + t.head.map(h => "<th>" + esc(h) + "</th>").join("") + "</tr></thead><tbody>" + t.rows.map(r => "<tr>" + r.map((v, i) => i ? "<td>" + esc(v) + "</td>" : "<th>" + esc(v) + "</th>").join("") + "</tr>").join("") + '</tbody></table></div><p class="faint">' + esc(t.note) + "</p></section>").join("");
    $("snotes").innerHTML = d.notes.map(t => "<li>" + esc(t) + "</li>").join("");
    $("stick").max = Q.long; $("splay").textContent = Q.playing ? "Pause" : "Play"; $("sspeed").value = Q.speed;
    $("sstage").innerHTML = '<option value="">None</option>' + S.game.stages.map(p => '<option value="' + p.id + '">' + esc(p.name) + "</option>").join(""); $("sstage").value = S.backdrop || "";
    document.querySelectorAll("#sshow [data-show]").forEach(b => { const on = showing[b.dataset.show]; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    history.replaceState(null, "", sceneLink(Q)); drawScene();
  }
  const sceneTo = tick => { const Q = S.scene; Q.playing = false; Q.tick = Math.max(1, Math.min(Q.long, tick)); $("splay").textContent = "Play"; drawScene(); };
  function drawScene() {
    const Q = S.scene; if (!Q || !Q.sides || $("film").hidden) return;
    const c = Q.case, near = $("scanvas").parentElement.clientWidth < 600, all = Q.sides.flat(), k = Q.tick - 1, struck = c.touch.includes(Q.tick);
    if (!Q.still || Q.still.back !== S.back || Q.still.near !== near) {
      const room = near ? 60 : 80, least = near ? 240 : SCREEN_W; let x0 = Math.min(...all.map(p => p.x)) - room, x1 = Math.max(...all.map(p => p.x)) + room; if (x1 - x0 < least) { x0 = Math.round((x0 + x1 - least) / 2); x1 = x0 + least; }
      if (c.wall !== null) { x1 = c.wall + 24; x0 = Math.min(x0, x1 - least); }
      const y0 = Math.min(-150, Math.min(...all.map(p => p.y)) - 110), still = document.createElement("canvas"); still.width = x1 - x0; still.height = SCREEN_H - S.game.floor - y0;
      still.left = Math.round(SCREEN_W / 2 - (x0 + x1) / 2) + x0; still.top = S.game.floor + y0; Q.still = Object.assign(still, { back: S.back, near, x0, y0 });
    }
    behind(Q.still, 0);
    const { x0, y0, width: w, height: h } = Q.still, { cx, z, vw } = sized($("scanvas"), w, h, (Q.sides[0][k].x + Q.sides[1][k].x) / 2 - x0, Q.tick), hit = Q.sides.map((_, i) => struck && c.back.includes(Q.tick) === !i);
    cx.drawImage(Q.still, 0, 0, vw, h * z); if (showing.ruler) ruler(cx, x0, x0 + w, y0, h, z);
    if (c.wall !== null) { cx.fillStyle = css("--mark"); cx.fillRect(vw - 4, 0, 4, h * z); }
    const put = (ch, pics, pal, p, solid, boxes, red) => p.show && sprite(cx, ch, pics, pal, !p.turned, (p.x - x0) * z, (p.y - y0) * z, z, p.show[0], p.show[1], solid, boxes, red);
    for (const o of Q.loose) { const p = o.at[Q.tick - o.first]; if (p && p.ghost) put(Q.chs[0], Q.pics[0], Q.pals[0], p, .45, null, false); }
    for (const i of [1, 0]) put(Q.chs[i], Q.pics[i], Q.pals[i], Q.sides[i][k], 1, showing, hit[i]);
    for (const o of Q.loose) { const p = o.at[Q.tick - o.first]; if (p && !p.ghost) put(Q.chs[0], Q.pics[0], Q.pals[0], p, 1, null, false); }
    const top = (i, p) => { const l = p.show && Q.chs[i].lists[p.show[0]].p; return l && l.length ? Math.min(...l.map(b => b[4])) : -100; };
    drawTags(cx, [0, 1].map(i => { const p = Q.sides[i][k], [name, colour] = Q.doc.phases[Q.p[i][k]]; return tagOf(cx, vw, Q.chs[i].name + ": " + name, (p.x - x0) * z, (p.y + top(i, p) - y0) * z, hit[i], colour); }));
    $("stick").value = Q.tick; $("snow").textContent = "Tick " + Q.tick + " of " + Q.long + ", " + -Q.sides[1][k].y + " pixels up" + renderSpeed("s", Q.long, k, { touch: (c.touch[0] || 1) - 1, what: "hit", free: null, names: Q.chs.map(ch => ch.name), active: [], total: Q.long });
    document.querySelectorAll("#ssteps button").forEach((b, i) => { const [from, to] = c.steps[i], on = Q.tick >= from && Q.tick <= to; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current"); });
    drawSceneStrip();
  }
  function drawSceneStrip() {
    const Q = S.scene, cv = $("sstrip"), bar = Q.case.bar, W = cv.clientWidth, H = bar ? 110 : 74, dpr = window.devicePixelRatio || 1, z = W / Q.long, cx = cv.getContext("2d");
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + "px"; cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.textBaseline = "middle";
    const label = (t, y) => { cx.font = "600 11px " + css("--sans"); cx.fillStyle = css("--muted"); Plates.write(cx, t, 2, y - 9, W - 4, 1, css("--pic")); cx.fillStyle = css("--grid"); cx.fillRect(0, y, W, 18); };
    const part = (from, n, y, colour) => { cx.fillStyle = colour; cx.fillRect(from * z, y, Math.max(1, n * z - 1), 18); cx.font = "600 11px " + css("--mono"); if (cx.measureText(n).width + 4 < n * z) { cx.fillStyle = "#0c0910"; cx.textAlign = "center"; cx.fillText(n, (from + n / 2) * z, y + 9.5); cx.textAlign = "start"; } };
    Q.case.sides.forEach((s, i) => { const y = 18 + i * 36; let at = 0; label(Q.chs[i].name, y); for (const [v, n] of s.p) { if (Q.doc.phases[v][1]) part(at, n, y, Q.doc.phases[v][1]); at += n; } });
    if (bar) { label(bar[0], 90); for (const [a, b] of bar[1]) part(a - 1, b - a + 1, 90, css("--violet")); }
    const line = (t, colour) => { cx.fillStyle = colour; cx.fillRect(Math.min(W - 2, (t - 1) * z), 8, 2, H - 8); };
    for (const t of Q.case.touch) line(t, css("--attack")); line(Q.tick, css("--text"));
  }
  let then = 0, owed = 0, late = 0;
  function clock(now) {
    const dt = Math.min(100, now - then); then = now;
    if (!S.onstage && S.playing && S.anim && S.anim.frames.length && S.game) {
      owed += dt / 1000 * S.game.tickHz * S.speed;
      while (owed >= 1 && S.playing) { owed--; if (--S.left <= 0) advance(); }
    }
    const r = S.onstage && S.moving && S.game && theRun();
    if (r) {
      late += passed(dt, S.speed);
      if (late >= 1) { S.tick = (S.tick + Math.floor(late)) % (stageEnd(r) + 20); late %= 1; const to = onward(S.tick, stageEnd(r) - 1); if (S.tick < stageEnd(r)) { late -= to - S.tick; S.tick = to; } if (S.tick < stageEnd(r)) drawTravel(); }
    }
    const V = S.section === COMPARE && S.vs;
    if (V && V.playing && V.r) {
      late += passed(dt, V.speed);
      if (late >= 1) {                                                     /* stay on the contact for a moment, then start over */
        const end = V.r.tick ?? V.r.last, n = Math.floor(late); late %= 1;
        if (V.tick >= end) { V.wait += n; if (V.wait > 60 * V.speed) { V.wait = 0; V.tick = V.r.begin; drawVersus(); } } else { const to = V.tick + n, hit = V.steps.find(q => q.tick !== null && q.tick > V.tick && q.tick <= to); const now = Math.min(end, hit ? hit.tick : to), shown = hit ? now : V.r.begin + onward(now - V.r.begin, end - V.r.begin); late -= shown - now; V.tick = shown; drawVersus(); }
      }
    }
    const Q = S.section === GUARD && S.guard;
    if (Q && Q.playing && Q.row) {
      late += passed(dt, Q.speed);
      if (late >= 1) { const n = Math.floor(late); late %= 1; if (Q.tick >= Q.story.length) { Q.wait += n; if (Q.wait > 60 * Q.speed) { Q.wait = 0; Q.tick = 1; drawGuard(); } } else { const next = Q.row.met.find(m => m[0] > Q.tick && m[0] <= Q.tick + n); const now = Math.min(Q.story.length, next ? next[0] : Q.tick + n), shown = next ? now : 1 + onward(now - 1, Q.story.length - 1); late -= shown - now; Q.tick = shown; drawGuard(); } }
    }
    const C = S.section === CHAIN && S.chain;
    if (C && C.playing && C.spots.length) {
      late += passed(dt, C.speed);
      if (late >= 1) { const n = Math.floor(late); late %= 1; if (C.tick >= C.spots.length) { C.wait += n; if (C.wait > 40) { C.wait = 0; C.tick = 1; drawChain(); } } else { C.tick = Math.min(C.spots.length, C.tick + n); drawChain(); } }
    }
    const F = S.section && S.section === sceneName() && S.scene;
    if (F && F.playing && F.sides) {
      late += passed(dt, F.speed);
      if (late >= 1) { const n = Math.floor(late); late %= 1; if (F.tick >= F.long) { F.wait += n; if (F.wait > 60 * F.speed) { F.wait = 0; F.tick = 1; drawScene(); } } else { const now = Math.min(F.long, F.tick + n), shown = 1 + onward(now - 1, F.long - 1); late -= shown - now; F.tick = shown; drawScene(); } }
    }
    requestAnimationFrame(clock);
  }

  /* ---- sections: characters, art nobody owns, stages ---- */
  const sections = G => [...new Set(G.characters.map(c => c.section)), ...(G.stages.length ? [STAGES] : []), ...(G.screen && G.characters.some(c => c.performed) ? [COMPARE] : []), ...(G.guards ? [GUARD] : []), ...((SpriteViewer.known.find(k => k[0] === G.id) || [])[2] ? [CHAIN] : []), ...(filmOf(G) ? [filmOf(G)] : [])];
  function renderRoster(G, section, id) {
    document.querySelectorAll("#games .btn").forEach(b => { const on = b.dataset.g === G.id; b.classList.toggle("on", on); if (on) reveal($("games"), b); });
    $("sections").innerHTML = sections(G).map(s => '<button class="btn' + (s === section ? " on" : "") + '" data-s="' + esc(s) + '">' + esc(s) + "</button>").join(""); { const at = $("sections").querySelector(".on"); if (at) reveal($("sections"), at); }
    const face = (x, extra, title) => '<button class="face' + extra + '" data-c="' + x.id + '" title="' + esc(title) + '">' +
      (x.thumb ? '<img alt="" src="' + x.thumb + '">' : '<div class="none"></div>') + "<span>" + esc(x.name) + "</span></button>";
    $("roster").innerHTML = section === STAGES ? G.stages.map(x => face(x, " place", x.name)).join("") :
      G.characters.filter(x => x.section === section).map(x => face(x, section === G.characters[0].section ? "" : " place", x.name + ": " + x.anims + " animations, " + x.named + " named")).join("");
    const on = $("roster").querySelector('[data-c="' + id + '"]'); if (on) { on.classList.add("on"); reveal($("roster"), on); }
    S.section = section; $("roster").hidden = [COMPARE, GUARD, CHAIN, filmOf(G)].includes(section); $("app").hidden = [STAGES, COMPARE, GUARD, CHAIN, filmOf(G)].includes(section); $("film").hidden = section !== filmOf(G); $("chain").hidden = section !== CHAIN; $("guard").hidden = section !== GUARD; $("scene").hidden = section !== STAGES; $("versus").hidden = section !== COMPARE;
  }
  const home = (G, s) => "#" + G.id + "/" + (s === COMPARE ? "compare" : s === GUARD ? "guard" : s === CHAIN ? "chains" : s === filmOf(G) ? "scene" : s === STAGES ? "stages/" + G.stages[0].id : G.characters.find(c => c.section === s).id);

  let ticket = 0;
  async function go(hash) {
    const mine = ++ticket, [path, query] = hash.replace(/^#/, "").split("?"), [g, c, a, k] = path.split("/");
    try {
      const gid = SpriteViewer.known.some(x => x[0] === g) ? g : SpriteViewer.known[0][0];
      if (!games[gid]) await load("data/" + gid + "/game.js");
      if (mine !== ticket) return;
      if (c === "stages" && games[gid].stages.length) {
        const G = games[gid], pid = (G.stages.find(x => x.id === a) || G.stages[0]).id, at = gid + "/stages/" + pid;
        waiting[at] ||= load("data/" + at + ".js").then(() => decodePlace(places[at])); await waiting[at];
        if (mine !== ticket) return;
        S.game = G; Plates.use(G.id); S.place = places[at]; S.ch = S.anim = null; $("fail").hidden = true;
        const want = new URLSearchParams(query || "");
        if (query || S.section !== STAGES) S.sceneView = want.get("view") === "whole" ? "whole" : "screen";
        renderRoster(G, STAGES, pid); showPlace(+want.get("colours") || 0);
        history.replaceState(null, "", placeLink());
        return;
      }
      rateFrom(games[gid], new URLSearchParams(query || "").get("rate"));
      if (c === "guard" && games[gid].guards) {
        const G = games[gid], want = new URLSearchParams(query || ""), old = S.guard && S.guard.game === G && !query ? S.guard : null, ids = G.guards.with, id = old ? old.doc.id : ids.includes(want.get("who")) ? want.get("who") : G.guards.first, at = gid + "/guard/" + id;
        const [, me, art] = await Promise.all([waiting[at] ||= load("data/" + at + ".js"), person(G, id), person(G, G.guards.art)]), other = await person(G, guards[at].with);
        if (mine !== ticket) return;
        if (S.game !== G) S.backdrop = S.back = null;
        S.game = G; Plates.use(G.id); S.ch = S.anim = null; $("fail").hidden = $("gone").hidden = true; renderRoster(G, GUARD, "");
        const [stance, button] = (want.get("attack") || "stand-hp").replace(/\.-$/, "").split("-");
        S.guard = old || { game: G, doc: guards[at], ch: me, other, art, tick: 1, wait: 0, playing: !calm, speed: +$("gspeed").value, want: { attacks: want.get("side") === "guards" ? 0 : 1, stance, button, act: want.get("answer") || "crouch", again: want.get("again") === "1" ? 1 : 0, corner: want.get("corner") === "1" ? 1 : 0 } };
        if (want.get("show")) { const s = want.get("show").split("."); for (const n of SHOWN) showing[n] = s.includes(n); } else if (query) for (const n of SHOWN) showing[n] = usual.split(".").includes(n);
        const place = want.get("stage"); if (place === "none" || G.stages.some(p => p.id === place)) backdrop(place === "none" ? "" : place); else if (S.backdrop === null) backdrop(G.stages.length ? G.stages[0].id : "");
        renderGuard(); return;
      }
      if (c === "chains" && sections(games[gid]).includes(CHAIN)) {
        const G = games[gid], want = new URLSearchParams(query || ""), at = "chains/" + gid; await (waiting[at] ||= load("data/" + at + ".js"));
        const doc = linked[gid], able = G.characters.filter(x => doc.who[x.id]), old = S.chain && S.chain.game === G && !query ? S.chain : null, ch = old ? old.ch : await person(G, (able.find(x => x.id === want.get("who")) || able[0]).id);
        const foe = await person(G, doc.other); if (mine !== ticket) return;
        if (S.game !== G) S.backdrop = S.back = null;
        S.game = G; Plates.use(G.id); S.ch = S.anim = null; $("fail").hidden = $("gone").hidden = true; renderRoster(G, CHAIN, "");
        const where = want.get("where") in WHERE && doc.who[ch.id][want.get("where")] ? want.get("where") : "ground"; let route = [];      /* as much of a link's route as the game allows */
        for (const s of Chains.read(want.get("route")).slice(0, 30)) { if ((where !== "ground" && s.low) || !Chains.after(doc, doc.who[ch.id], where, route, s).ok) break; route.push(s); }
        if (!want.get("route")) route = Chains.longest(doc, doc.who[ch.id], where).slice(0, 1);
        const number = (v, low, high, usual) => /^\d+$/.test(v || "") ? Math.max(low, Math.min(high, +v)) : usual;
        S.chain = old || { game: G, doc, ch, foe, where, route, gap: number(want.get("apart"), 20, 150, GAP), waits: (want.get("wait") || "").split(".").slice(0, 30).map(v => number(v, 0, 90, 0)), playing: !calm, speed: +$("cspeed").value };
        const place = want.get("stage"); if (place === "none" || G.stages.some(p => p.id === place)) backdrop(place === "none" ? "" : place); else if (S.backdrop === null) backdrop(G.stages.length ? G.stages[0].id : "");
        renderChain(); return;
      }
      const scene = filmOf(games[gid]);
      if (c === "scene" && scene) {
        const G = games[gid], want = new URLSearchParams(query || ""), at = "air/" + gid; await (waiting[at] ||= load("data/" + at + ".js"));
        const doc = filmed[gid], old = S.scene && S.scene.game === G && !query ? S.scene : null, two = await Promise.all(doc.who.map(id => person(G, id)));
        if (mine !== ticket) return;
        if (S.game !== G) S.backdrop = S.back = null;
        S.game = G; Plates.use(G.id); S.ch = S.anim = null; $("fail").hidden = $("gone").hidden = true; renderRoster(G, scene, "");
        S.scene = old || { game: G, doc, chs: two, pick: nearest(doc, want.get("show") || Object.keys(doc.cases)[0]), tick: 1, wait: 0, playing: !calm, speed: +$("sspeed").value };
        const place = want.get("stage"); if (place === "none" || G.stages.some(p => p.id === place)) backdrop(place === "none" ? "" : place); else if (S.backdrop === null) backdrop(G.stages.length ? G.stages[0].id : "");
        renderScene(); return;
      }
      if (c === "compare" && sections(games[gid]).includes(COMPARE)) {
        const G = games[gid], want = new URLSearchParams(query || ""), able = G.characters.filter(x => x.performed), old = S.vs && S.vs.game === G && !query ? S.vs : null;
        const sides = old ? old.sides : await Promise.all(["a", "b"].map(async (n, i) => {
          const [id, move, version] = (want.get(n) || "").split("/"), known = able.find(x => x.id === id), ch = await person(G, (known || able[Math.min(i + 1, able.length - 1)]).id), up = want.get(n + "up");
          return { ch, move: known ? move || "" : usable(ch)[0].id, run: Math.max(0, +version - 1 || 0), up: up === null ? null : Math.max(0, Math.min(200, +up || 0)) };
        }));
        if (mine !== ticket) return;
        const within = (n, lo, hi, other) => want.get(n) === null || isNaN(+want.get(n)) ? other : Math.max(lo, Math.min(hi, Math.round(+want.get(n))));
        if (S.game !== G) S.backdrop = S.back = null;
        S.game = G; Plates.use(G.id); S.ch = S.anim = null; $("fail").hidden = true; renderRoster(G, COMPARE, "");
        S.vs = old || { game: G, sides, apart: within("apart", 30, 320, 120), late: within("late", -60, 60, 0), corner: ["left", "right"].includes(want.get("corner")) ? want.get("corner") : "", blocks: want.get("block") === "1" && !!(G.phases || []).length, tick: 0, wait: 0, playing: !calm, speed: 1 };
        const odd = able.length && !old ? ["a", "b"].filter((n, i) => { const [id, move, version] = (want.get(n) || "").split("/"), s = S.vs.sides[i]; return id && (s.ch.id !== id || (move || "") && !s.ch.moves.some(m => m.id === move && usable(s.ch).includes(m) && (!version || m.performed[version - 1] && fit(m.performed[version - 1])))); }) : [];
        $("gone").hidden = !odd.length; $("gone").textContent = "This link asks for something that is not here, so " + (odd.length > 1 ? "both sides show" : "the " + (odd[0] === "a" ? "left" : "right") + " side shows") + " something else.";
        renderVersus();
        const place = want.get("stage"); if (G.stages.some(p => p.id === place)) { if (place !== S.backdrop) backdrop(place); } else if (S.backdrop === null) backdrop(G.stages.length ? G.stages[0].id : "");
        $("vstage").value = S.backdrop; history.replaceState(null, "", compareLink(S.vs));
        return;
      }
      const G = games[gid], cid = (G.characters.find(x => x.id === c) || G.characters[0]).id, key = gid + "/" + cid;
      if (!chars[key]) { waiting[key] ||= load("data/" + key + ".js").then(() => decode(chars[key])); await waiting[key]; }
      else await waiting[key];
      if (mine !== ticket) return;
      const changed = S.ch !== chars[key];
      if (S.game !== G) { S.backdrop = S.back = null; }
      S.game = G; Plates.use(G.id); S.ch = chars[key];
      const asked = new URLSearchParams(query || ""), pal = +asked.get("colours") || 0, move = S.ch.moves.some(m => m.id === asked.get("move")) ? asked.get("move") : "";
      if (changed) {
        const own = S.ch.palettes.filter(p => !p.wear).length; let worn = 0;
        if (asked.get("wear")) { try { worn = await wearing(S.ch, asked.get("wear")); } catch { /* no such file: their own colours */ } if (mine !== ticket) return; }
        S.pal = worn || (pal < own ? pal : 0); $("borrow").hidden = !Object.keys(S.ch.palettes[0].lines).length;
        renderRoster(G, G.characters.find(x => x.id === cid).section, cid);
        $("notes").innerHTML = G.notes.map(n => "<li>" + esc(n) + "</li>").join("");
        const about = [S.ch.note, S.ch.source].filter(Boolean).join(" "); $("charnote").textContent = about; $("charnote").hidden = !about;
        S.move = move; S.run = Math.max(0, +asked.get("version") - 1 || 0); S.tick = 0; renderPalettes(); renderReach(); S.anim = null; renderMoves(); renderList();
      } else if (query && move !== S.move) { S.move = move; S.run = Math.max(0, +asked.get("version") - 1 || 0); S.tick = 0; renderMoves(); renderList(); }
      const want = asked.get("stage"); if (want && G.stages.some(p => p.id === want) && want !== S.backdrop) backdrop(want);
      /* a link says which view it is of; without one, moves on a stage, or animations when those were chosen last */
      S.onstage = asked.get("view") === "stage" || asked.has("version") || !a && !asked.has("view") && S.wants;
      if (k) S.playing = false;
      $("fail").hidden = true;
      setAnim(a || (S.move && theMove().anims[0] || [S.ch.start])[0], k ? Math.max(0, k - 1) : 0);
      setPlaying(S.playing); renderTravel(); remember();
    } catch (e) { if (mine === ticket) fail("This could not be shown: " + e.message); }
  }

  /* ---- controls ---- */
  function wire() {
    const on = (id, ev, fn) => $(id).addEventListener(ev, fn);
    const toggle = (id, key) => on(id, "click", () => { S[key] = !S[key]; $(id).classList.toggle("on", S[key]); S.view = null; draw(); drawTravel(); });
    on("prev", "click", () => step(-1)); on("next", "click", () => step(1)); on("play", "click", () => setPlaying(!S.playing));
    toggle("loop", "loop"); toggle("flip", "flip"); toggle("grid", "grid"); toggle("outline", "outline");
    on("speed", "change", e => { S.speed = +e.target.value; }); on("zoom", "change", e => { S.zoom = +e.target.value; draw(); });
    const chosen = key => { const p = pool.all.find(p => p.key === key); $("pool").close(); recolour(wear(S.ch, p, pool.exact)); };
    on("borrow", "click", async () => { try { await openPool(); } catch (e) { return fail("The colours could not be loaded: " + e.message); } setPlaying(false); $("pool").showModal(); fillPool(); $("poolq").focus(); });
    on("poolq", "input", () => fillPool()); on("poolexact", "change", () => fillPool()); on("poolmore", "click", () => { const at = pool.shown; fillPool(true); const b = $("pooltiles").children[at]; if (b) b.focus(); });
    on("pooldice", "click", () => { const l = Borrow.search(pool.all, $("poolq").value); chosen(l[Math.floor(Math.random() * l.length)].key); });
    on("poolclose", "click", () => $("pool").close()); on("pool", "click", e => { const b = e.target.closest("[data-key]"); if (b) chosen(b.dataset.key); else if (e.target === $("pool")) $("pool").close(); });
    on("pool", "close", () => $("borrow").focus({ preventScroll: true }));
    on("palette", "change", e => { S.pal = +e.target.value; renderSwatches(); renderList(); draw(); drawTravel(); remember(); });
    on("reach", "change", e => { S.reach = e.target.value; S.view = null; draw(); });
    on("boxes", "click", e => { const b = e.target.closest("[data-role]"); if (b) { S.roles[b.dataset.role] = b.classList.toggle("on"); S.view = null; draw(); drawTravel(); } });
    on("savepng", "click", () => save("png")); on("savegif", "click", () => save("gif"));
    const view = stage => { S.onstage = S.wants = stage; if (!stage && S.auto && S.auto === S.move) { S.move = ""; renderMoves(); renderList(); } if (stage) renderTravel(); setAnim(S.anim.id, S.k); renderTravel(); if (!stage) draw(); remember(); };
    on("views", "click", e => { const b = e.target.closest("[data-view]"); if (b) view(b.dataset.view === "stage"); });
    on("tmove", "change", e => pickMove(e.target.value));
    const stop = () => { S.moving = false; $("tplay").textContent = "Play"; };
    on("tplay", "click", () => { S.moving = !S.moving; $("tplay").textContent = S.moving ? "Pause" : "Play"; });
    on("trun", "change", e => { S.run = +e.target.value; S.tick = 0; renderTravel(); remember(); });
    document.querySelectorAll("select.size").forEach(s => { s.innerHTML = SIZES.map(([v, t]) => '<option value="' + v + '">' + t + "</option>").join(""); s.value = size;
      s.addEventListener("change", () => { size = s.value; document.querySelectorAll("select.size").forEach(o => { o.value = size; }); try { localStorage.stageSize = size; } catch { /* not kept then */ } drawTravel(); drawVersus(); drawGuard(); drawChain(); drawScene(); }); });
    on("tstage", "change", e => { backdrop(e.target.value); remember(); });
    const tick = d => { stop(); S.tick = mod(S.tick + d, stageEnd(theRun())); drawTravel(); };
    on("tback", "click", () => tick(-1)); on("tfore", "click", () => tick(1));
    on("tick", "input", e => { stop(); S.tick = e.target.value - 1; drawTravel(); });
    for (const [id, key] of [["tpath", "path"], ["tposes", "poses"]]) on(id, "click", () => { S[key] = !S[key]; $(id).classList.toggle("on", S[key]); drawTravel(); });
    on("move", "change", e => pickMove(e.target.value));
    on("search", "input", e => { S.q = e.target.value; renderList(); });
    const pick = f => { S.filter = f; document.querySelectorAll("[data-filter]").forEach(b => b.classList.toggle("on", b.dataset.filter === f)); if (S.ch) renderList(); };
    on("filters", "click", e => { const b = e.target.closest("[data-filter]"); if (b) pick(b.dataset.filter); }); pick("all");
    on("list", "click", e => { const b = e.target.closest(".item"); if (b) { if (S.onstage) view(false); setAnim(b.dataset.a); } });
    on("roster", "click", e => { const b = e.target.closest(".face"); if (b) go("#" + S.game.id + "/" + (S.section === STAGES ? "stages/" : "") + b.dataset.c); });
    on("sections", "click", e => { const b = e.target.closest("[data-s]"); if (b) go(home(S.game, b.dataset.s)); });
    on("sceneviews", "click", e => { const b = e.target.closest("[data-view]"); if (b) { S.sceneView = b.dataset.view; drawPlace(); history.replaceState(null, "", placeLink()); } });
    on("scenecolours", "change", e => { S.scenePal = +e.target.value; drawPlace(); history.replaceState(null, "", placeLink()); });
    on("scenezoom", "change", e => { S.sceneZoom = +e.target.value; drawPlace(); });
    on("scenelayers", "change", e => { S.on[e.target.dataset.layer] = e.target.checked; drawPlace(); });
    on("games", "click", e => { const b = e.target.closest("[data-g]"); if (b) go("#" + b.dataset.g); });
    on("timeline", "click", e => { const b = e.target.closest("[data-k]"); if (b) { setPlaying(false); setFrame(+b.dataset.k); remember(); } });
    on("pieces", "mouseover", e => { const r = e.target.closest("[data-p]"); if (r && S.hot !== +r.dataset.p) { S.hot = +r.dataset.p; draw(); } });
    on("pieces", "click", e => { const r = e.target.closest("[data-p]"); if (r) { S.hot = +r.dataset.p; draw(); $("stage").scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" }); } });
    on("pieces", "mouseleave", () => { S.hot = -1; draw(); });
    const rest = (tick = S.vs.tick) => { const V = S.vs; V.playing = false; V.tick = Math.max(V.r.begin, Math.min(V.r.tick ?? V.r.last, tick)); $("vplay").textContent = "Play"; drawVersus(); };
    on("versus", "change", e => {
      const what = e.target.dataset.pick; if (!what) return;
      const s = S.vs.sides[e.target.closest("[data-side]").dataset.side], v = e.target.value;
      if (what === "run") { s.run = +v; s.up = null; } else s.up = Math.max(0, Math.min(200, +v || 0));
      S.vs.tick = 0; renderVersus(); if (what === "run") document.querySelector('[data-side="' + S.vs.sides.indexOf(s) + '"] [data-pick="run"]').focus();
    });
    on("versus", "click", e => {
      const card = e.target.closest("[data-side]"), b = e.target.closest("[data-open],[data-run]"); if (!card || !b) return;
      const i = +card.dataset.side, s = S.vs.sides[i];
      if (b.dataset.run) { s.run = +b.dataset.run; s.up = null; S.vs.tick = 0; renderVersus(); document.querySelector('[data-side="' + i + '"] [data-run].on').focus(); return; }
      openPicker(i ? "Right side" : "Left side", s.ch, s.move, !i, true, b.dataset.open, (ch, move) => {
        if (ch) { s.ch = ch; s.move = s.move && (usable(ch).find(m => m.id === s.move) || usable(ch)[0]).id; } else s.move = move;
        s.run = 0; s.up = null; S.vs.tick = 0; renderVersus(); return s.move;
      });
    });
    const hold = tick => { const V = S.guard; V.playing = false; V.tick = Math.max(1, Math.min(V.story.length, tick)); $("gplay").textContent = "Play"; drawGuard(); };
    const guarded = (change, focus) => { const V = S.guard; Object.assign(V.want, change); V.tick = 1; V.wait = 0; renderGuard(); const b = document.querySelector(focus); if (b) b.focus({ preventScroll: true }); };
    on("guard", "click", e => {
      const b = e.target.closest("button"), V = S.guard; if (!b || !V) return; const d = b.dataset;
      if (d.role) guarded({ attacks: +d.role }, '#groles .on');
      else if (d.attack || d.jump) {
        const was = V.want, there = (stance, button) => V.doc.rows.find(r => r.attacks === was.attacks && r.stance === stance && (!button || r.button === button)), [stance, button] = d.attack ? d.attack.split("-") : [d.jump, (there(d.jump, was.button) || there(d.jump)).button];
        const next = { ...was, stance, button }, plain = w => Guarding.plainly(w, V.doc.rows), usual = was.act === "stay" || was.act.startsWith("air") || was.act === plain(was) && plain(next) !== plain(was);
        if (!V.doc.rows.some(r => r.corner && r.attacks === was.attacks && r.stance === stance && r.button === button)) next.corner = 0;
        guarded({ stance, button, corner: next.corner, again: Guarding.isSpecial(next) ? 0 : was.again, ...(stance === "over" ? { act: "stay" } : usual ? { act: plain(next) } : {}) }, d.jump ? "#gjumps .on" : b.closest("#gstrength") ? "#gstrength .on" : stance === "special" ? "#gspecials .on" : stance.endsWith("special") ? "#gairs .on" : "#gmoves .on");
      }
      else if (d.place) guarded({ corner: +d.place }, "#gplace .on");
      else if (d.act) guarded({ act: d.act === "push" && !(S.game.guards.answers || {}).push ? "push-m" : d.act, again: 0 }, b.closest("#gextra") ? "#gextra .on" : "#ganswers .on");
      else if (d.step) hold(V.story.steps[d.step].from);
    });
    on("guard", "change", e => { if (e.target.id === "gagain") guarded({ again: e.target.checked ? 1 : 0 }, "#gagain"); });
    on("gshow", "click", e => { const b = e.target.closest("[data-show]"); if (b) { showing[b.dataset.show] = !showing[b.dataset.show]; guardShow(); drawGuard(); } });
    on("gstage", "change", e => { backdrop(e.target.value); guardShow(); });
    on("gplay", "click", () => { const V = S.guard; V.playing = !V.playing; $("gplay").textContent = V.playing ? "Pause" : "Play"; });
    on("gback", "click", () => hold(S.guard.tick - 1)); on("gfore", "click", () => hold(S.guard.tick + 1)); on("gtick", "input", e => hold(+e.target.value)); on("gspeed", "change", e => { S.guard.speed = +e.target.value; });
    const touch = e => { const b = $("gstrip").getBoundingClientRect(); hold(1 + Math.floor((e.clientX - b.left) / b.width * S.guard.story.length)); };
    on("gstrip", "pointerdown", e => { touch(e); $("gstrip").setPointerCapture(e.pointerId); }); on("gstrip", "pointermove", e => { if (e.buttons) touch(e); });
    on("gface", "click", () => { $("ptitle").textContent = "Character"; picker.done = null; picker.faces = "guard"; $("pmoves").innerHTML = ""; $("pfaces").hidden = false;
      $("pfaces").innerHTML = S.game.characters.filter(c => S.game.guards.with.includes(c.id)).map(c => '<button class="face' + (c.id === S.guard.doc.id ? " on" : "") + '" data-guard="' + c.id + '"><img alt="" src="' + c.thumb + '"><span>' + esc(c.name) + "</span></button>").join(""); $("picker").showModal(); });
    on("chain", "click", e => {
      const b = e.target.closest("button"), C = S.chain; if (!b || !C) return; const d = b.dataset, ways = C.doc.who[C.ch.id]; let focus = "";
      if (d.show) { showing[d.show] = !showing[d.show]; const t = C.tick, on = C.playing; renderChain(); C.playing = on; C.tick = t; drawChain(); return; }
      if (d.at) { const s = C.play && C.play.steps[d.at]; return s && s.from !== null ? chainTo(s.from + 1) : undefined; }
      if (d.all) { C.waits = C.route.map(() => d.all === "1" ? 999 : 0); for (let n = 0; n < C.route.length && d.all === "1"; n++) chainPlay(C); if (d.all === "1") C.waits = C.play.steps.map(s => s.choices ? s.choices - 1 : 0); renderChain(); const b = document.querySelector('[data-all="' + d.all + '"]'); if (b) b.focus({ preventScroll: true }); return; }
      const kept = C.route.length;
      if (d.where) { C.where = d.where; C.route = Chains.longest(C.doc, ways, C.where).slice(0, 1); focus = "#cwhere .on"; }
      else if (d.add) { C.route = [...C.route, ...Chains.read(d.add)].slice(0, 30); focus = '[data-add="' + d.add + '"]:not(:disabled), #cnext .tile:not(:disabled), #cedit .btn'; }
      else if (d.undo) { C.route = C.route.slice(0, -1); focus = "[data-undo]:not(:disabled), #cnext .tile"; }
      else if (d.clear) { C.route = []; focus = "#cnext .tile"; }
      else if (d.best) { C.route = Chains.longest(C.doc, ways, C.where); focus = "[data-best]"; }
      else if (d.ring) { const [a, b] = Chains.loop(C.doc, ways, C.where); C.route = [a, b, a, b]; focus = "[data-ring]"; }
      else return;
      if (!d.add) C.waits = d.undo ? C.waits.slice(0, Math.max(0, kept - 2)) : [];
      const y = $("cnext").getBoundingClientRect().top; if (!calm) C.playing = true; renderChain(); const n = document.querySelector(focus); if (n) n.focus({ preventScroll: true });
      if (d.add) scrollBy(0, $("cnext").getBoundingClientRect().top - y);      /* the route grew above: the attacks stay under the finger */
    });
    on("sset", "click", e => { const b = e.target.closest("[data-pick]"); if (!b) return; const Q = S.scene, i = [...document.querySelectorAll("#sset .row")].indexOf(b.closest(".row")); Q.pick = nearest(Q.doc, b.dataset.pick); Q.tick = 1; Q.wait = 0; renderScene(); const on = document.querySelectorAll("#sset .row")[i].querySelector(".on"); if (on) on.focus({ preventScroll: true }); });
    on("ssteps", "click", e => { const b = e.target.closest("[data-step]"); if (b) sceneTo(S.scene.case.steps[b.dataset.step][0]); });
    on("sshow", "click", e => { const b = e.target.closest("[data-show]"); if (b) { showing[b.dataset.show] = !showing[b.dataset.show]; renderScene(); } });
    on("splay", "click", () => { const Q = S.scene; Q.playing = !Q.playing; $("splay").textContent = Q.playing ? "Pause" : "Play"; });
    on("sback", "click", () => sceneTo(S.scene.tick - 1)); on("sfore", "click", () => sceneTo(S.scene.tick + 1)); on("stick", "input", e => sceneTo(+e.target.value)); on("sspeed", "change", e => { S.scene.speed = +e.target.value; });
    on("sstage", "change", e => { backdrop(e.target.value); history.replaceState(null, "", sceneLink(S.scene)); });
    const onStrip = e => { const b = $("sstrip").getBoundingClientRect(); sceneTo(1 + Math.floor((e.clientX - b.left) / b.width * S.scene.long)); };
    on("sstrip", "pointerdown", e => { onStrip(e); $("sstrip").setPointerCapture(e.pointerId); }); on("sstrip", "pointermove", e => { if (e.buttons) onStrip(e); });
    on("ctimes", "input", e => { const i = e.target.dataset.when; if (i === undefined) return; const C = S.chain; C.waits[i] = +e.target.value; for (let k = 0; k < C.route.length; k++) C.waits[k] ||= 0; renderChain(); const r = document.querySelector('[data-when="' + i + '"]'); if (r) r.focus({ preventScroll: true }); });
    on("cgap", "input", e => { S.chain.gap = +e.target.value; renderChain(); });
    on("cstrip", "pointerdown", e => { const b = $("cstrip").getBoundingClientRect(); chainTo(1 + Math.floor((e.clientX - b.left) / b.width * S.chain.spots.length)); });
    on("cplay", "click", () => { const C = S.chain; C.playing = !C.playing; $("cplay").textContent = C.playing ? "Pause" : "Play"; });
    on("cback", "click", () => chainTo(S.chain.tick - 1)); on("cfore", "click", () => chainTo(S.chain.tick + 1)); on("ctick", "input", e => chainTo(+e.target.value)); on("cspeed", "change", e => { S.chain.speed = +e.target.value; });
    on("cstage", "change", e => { backdrop(e.target.value); history.replaceState(null, "", chainLink(S.chain)); });
    on("cface", "click", () => { const C = S.chain; $("ptitle").textContent = "Character"; picker.done = null; picker.faces = "chain"; $("pmoves").innerHTML = ""; $("pfaces").hidden = false;
      $("pfaces").innerHTML = S.game.characters.filter(c => C.doc.who[c.id]).map(c => '<button class="face' + (c.id === C.ch.id ? " on" : "") + '" data-link="' + c.id + '"><img alt="" src="' + c.thumb + '"><span>' + esc(c.name) + "</span></button>").join(""); $("picker").showModal(); });
    on("tpick", "click", () => openPicker(S.ch.name, S.ch, theMove().id, S.flip, false, "moves", (_, move) => { $("tmove").value = move; $("tmove").dispatchEvent(new Event("change")); }));
    on("pclose", "click", () => $("picker").close());
    on("picker", "close", () => { const b = picker.faces === "guard" ? $("gface") : picker.faces === "chain" ? $("cface") : picker.faces ? document.querySelector('[data-side="' + (picker.right ? 0 : 1) + '"] [data-open="' + picker.part + '"]') : $("tpick"); if (b) b.focus({ preventScroll: true }); });   /* its button was drawn anew */
    on("picker", "click", async e => {
      if (e.target === $("picker")) return $("picker").close();            /* outside the panel */
      const k = e.target.closest("[data-link]"); if (k) { $("picker").close(); return go("#" + S.game.id + "/chains?who=" + k.dataset.link + "&where=" + S.chain.where); }
      const g = e.target.closest("[data-guard]"); if (g) { const w = new URLSearchParams(guardLink(S.guard).split("?")[1]); w.set("who", g.dataset.guard); $("picker").close(); await go("#" + S.game.id + "/guard?" + w); return; }
      const c = e.target.closest("[data-ch]"), m = e.target.closest("[data-move]");
      if (m) { picker.done(null, m.dataset.move); $("picker").close(); }
      else if (c) {
        const id = picker.want = c.dataset.ch;
        try { const ch = await person(S.game, id); if (picker.want !== id || !$("picker").open) return; picker.ch = ch; picker.move = picker.done(ch); fillPicker(); document.querySelector("#pfaces .on").focus({ preventScroll: true }); }
        catch (x) { $("picker").close(); fail("This could not be shown: " + x.message); }
      }
    });
    on("vapart", "input", e => { S.vs.apart = +e.target.value; judge(); }); on("vlate", "input", e => { S.vs.late = +e.target.value; judge(); });
    on("vswap", "click", () => { S.vs.sides.reverse(); S.vs.late = -S.vs.late; S.vs.tick = 0; renderVersus(); });
    on("vplay", "click", () => { S.vs.playing = !S.vs.playing; $("vplay").textContent = S.vs.playing ? "Pause" : "Play"; });
    on("vback", "click", () => rest(S.vs.tick - 1)); on("vfore", "click", () => rest(S.vs.tick + 1));
    on("versus", "click", e => { const b = e.target.closest("[data-nudge]"); if (b) { const i = $(b.dataset.nudge); i.value = +i.value + +b.dataset.by; i.dispatchEvent(new Event("input")); } });
    on("vcontact", "click", () => { const l = S.vs.steps.map(q => q.tick).filter(t => t !== null); rest(l.find(t => t > S.vs.tick) ?? l[0]); });      /* the next one, and from the last back to the first */ on("vtick", "input", e => rest(+e.target.value));
    on("vcorner", "change", e => { S.vs.corner = e.target.value; judge(); });
    on("vblock", "change", e => { S.vs.blocks = e.target.checked; judge(); });
    const point = e => { const V = S.vs, b = $("vstrip").getBoundingClientRect(); if (V && V.long) rest(Math.max(V.r.begin, Math.min(V.r.tick ?? V.r.last, V.r.begin + Math.floor((e.clientX - b.left) / b.width * V.long)))); };
    on("vstrip", "pointerdown", e => { point(e); $("vstrip").setPointerCapture(e.pointerId); }); on("vstrip", "pointermove", e => { if (e.buttons) point(e); });
    on("vspeed", "change", e => { S.vs.speed = +e.target.value; }); on("vstage", "change", e => { backdrop(e.target.value); judge(); });
    for (const at of "vgt") $(at + "rate").addEventListener("change", e => { if (e.target.dataset.rate === "k") { speedNow().k = +e.target.value; redraw(); } });
    for (const at of "vgt") $(at + "rate").addEventListener("click", e => { const b = e.target.closest("button[data-rate]"); if (!b) return; const r = speedNow(), ok = Speeds.starts(r.speed), i = ok.indexOf(r.from); r.from = ok[mod(i + (b.dataset.rate === "more" ? 1 : -1), ok.length)]; redraw(); });
    const copy = id => on(id, "click", async () => {
      if (S.anim) remember();
      try { await navigator.clipboard.writeText(location.href); $(id).textContent = "Copied"; } catch { $(id).textContent = "Copy it from the address bar"; }
      setTimeout(() => { $(id).textContent = "Copy link"; }, 1600);
    });
    copy("copy"); copy("scenecopy"); copy("vcopy"); copy("gcopy"); copy("ccopy"); copy("scopy");
    on("theme", "click", () => { const r = document.documentElement; r.dataset.theme = r.dataset.theme === "light" ? "dark" : "light"; try { localStorage.theme = r.dataset.theme; } catch { /* not kept then */ } S.section === STAGES ? drawPlace() : S.section === COMPARE ? drawVersus() : S.section === GUARD ? drawGuard() : S.section === CHAIN ? drawChain() : S.section === sceneName() ? drawScene() : draw(); });
    addEventListener("hashchange", () => go(location.hash)); addEventListener("resize", () => S.section === STAGES ? drawPlace() : S.section === COMPARE ? drawVersus() : S.section === GUARD ? drawGuard() : S.section === CHAIN ? drawChain() : S.section === sceneName() ? drawScene() : S.anim && (draw(), drawTravel()));
    addEventListener("keydown", e => {
      if ($("picker").open || $("pool").open || e.target.tagName === "BUTTON" && e.key === " ") return;
      if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|SELECT)$/.test(e.target.tagName)) return;
      const duel = S.section === COMPARE && S.vs && { " ": () => $("vplay").click(), ArrowLeft: () => rest(S.vs.tick - 1), ArrowRight: () => rest(S.vs.tick + 1) }[e.key];
      const guard = S.section === GUARD && S.guard && { " ": () => $("gplay").click(), ArrowLeft: () => hold(S.guard.tick - 1), ArrowRight: () => hold(S.guard.tick + 1) }[e.key];
      const chain = S.section === CHAIN && S.chain && S.chain.spots.length && { " ": () => $("cplay").click(), ArrowLeft: () => chainTo(S.chain.tick - 1), ArrowRight: () => chainTo(S.chain.tick + 1) }[e.key];
      const film = S.section && S.section === sceneName() && S.scene && { " ": () => $("splay").click(), ArrowLeft: () => sceneTo(S.scene.tick - 1), ArrowRight: () => sceneTo(S.scene.tick + 1) }[e.key];
      if (film) { e.preventDefault(); return film(); }
      if (chain) { e.preventDefault(); return chain(); }
      if (guard) { e.preventDefault(); return guard(); }
      if (duel) { e.preventDefault(); return duel(); }
      if (!S.anim) return;
      const near = d => { const l = shown(), i = l.indexOf(S.anim); if (l.length) setAnim(l[(i + d + l.length) % l.length].id); };
      const act = { " ": () => S.onstage ? $("tplay").click() : setPlaying(!S.playing), ArrowLeft: () => S.onstage ? tick(-1) : step(-1), ArrowRight: () => S.onstage ? tick(1) : step(1), ArrowUp: () => S.onstage || near(-1), ArrowDown: () => S.onstage || near(1),
        f: () => $("flip").click(), g: () => $("grid").click(), p: () => $("outline").click() }[e.key];
      if (act) { e.preventDefault(); act(); }
    });
  }

  return {
    known: [],
    games(list) { this.known = list; }, palettes(file) { pool.file = file; }, game(g) { games[g.id] = g; }, character(c) { chars[c.game + "/" + c.id] = c; Plates.keep(c.game, [...c.moves.map(m => m.name), ...c.anims.flatMap(a => a.names.map(n => n[0] || n.name || ""))]); }, chains(d) { linked[d.game] = d; }, scenes(d) { filmed[d.game] = d; }, guard(d) { guards[d.game + "/guard/" + d.id] = d; Plates.keep(d.game, d.rows.map(r => r.name || "")); }, stage(p) { places[p.game + "/stages/" + p.id] = p; },
    state: S,
    async start() {
      try { await load("data/games.js"); } catch { return fail("No sprite data yet. Run: python3 tools/viewer_build.py"); }
      await load("data/names.js").catch(() => {}); Plates.watch(document.body);      /* without them names are text */
      if (!this.known.length) return fail("No sprite data yet. Run: python3 tools/viewer_build.py");
      $("games").innerHTML = this.known.map(([id, t]) => '<button class="btn" data-g="' + esc(id) + '">' + esc(t) + "</button>").join("");
      try { if (localStorage.theme) document.documentElement.dataset.theme = localStorage.theme; } catch { /* the usual one */ }
      wire(); if (document.fonts) document.fonts.ready.then(() => dispatchEvent(new Event("resize")));      /* the strips are drawn with it */
      await go(location.hash); requestAnimationFrame(t => { then = t; clock(t); });
    },
  };
})();
SpriteViewer.start();

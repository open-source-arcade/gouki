/* Chains: which attack may follow which, and the routes that makes. It works on data/chains/<game>.js (cps2/viewer/chains.py has the format). The view is in viewer.js. It must never learn which game it shows.
   A route is a list of steps { low: crouching, b: button }. where: "ground", "jump", "super". */
"use strict";
const Chains = (() => {
  const BUTTONS = ["lp", "mp", "hp", "lk", "mk", "hk"], SAY = ["lp", "lk", "mp", "mk", "hp", "hk"];      /* SAY: the order players name them in */
  const wayOf = (where, a, b) => where !== "ground" ? where : a.low === b.low ? (a.low ? "crouch" : "stand") : a.low ? "crouch>stand" : "stand>crouch";
  const cell = (ways, where, a, b) => (ways[wayOf(where, a, b)] || [])[BUTTONS.indexOf(a.b) * 6 + BUTTONS.indexOf(b.b)] || [0];
  const steps = where => (where === "ground" ? [false, true] : [false]).flatMap(low => SAY.map(b => ({ low, b })));
  const same = (a, b) => a.low === b.low && a.b === b.b;
  /* what happens when next is pressed at the end of route: { ok, again, untried, why } */
  function after(doc, ways, where, route, next) {
    if (!route.length) return { ok: true };
    const last = route[route.length - 1], [state] = cell(ways, where, last, next), untried = state >= 10, s = state % 10, kind = b => b[1];
    if (s && doc.once.includes(where) && route.some(r => kind(r.b) === kind(next.b))) return { ok: false, why: "This jump has room for one " + (kind(next.b) === "p" ? "punch" : "kick") + " only" };
    if (s === 1 || s === 2) return { ok: true, again: s === 2, untried };
    return { ok: false, untried, why: s === 3 ? "A special move comes out instead when these two are pressed close together" : s === 4 ? "By the rule it chains, but it did not come out when it was tried; why is not known" : "" };
  }
  const follow = (doc, ways, where, route) => steps(where).map(next => ({ ...next, ...after(doc, ways, where, route, next) }));
  /* the longest route from here in which no attack comes twice, standing where there is a choice */
  function longest(doc, ways, where, route = []) {
    let best = route;
    const walk = r => { if (r.length > best.length || r.length === best.length && r.filter(s => s.low).length < best.filter(s => s.low).length) best = r;
      for (const n of follow(doc, ways, where, r)) if (n.ok && !n.again && !r.some(s => same(s, n)) && r.length < 7) walk([...r, { low: n.low, b: n.b }]); };
    walk(route); return best;
  }
  /* two attacks that lead to each other, so that a route need never end; null when there are none. One light attack repeated is not meant */
  function loop(doc, ways, where) {
    if (doc.once.includes(where)) return null; const all = steps(where), ok = (a, b) => cell(ways, where, a, b)[0] % 10 === 1;
    for (const a of all) for (const b of all) if (!same(a, b) && ok(a, b) && ok(b, a)) return [a, b];
    return null;
  }
  /* when each step of a route begins, and when it touches: [{ from, touch, to }]. The last has to: null. guess: true where nobody measured it */
  function times(ways, where, route) {
    let at = 0; return route.map((s, i) => {
      const n = route[i + 1], row = BUTTONS.flatMap(b => [false, true].map(low => cell(ways, where, s, { low, b }))).filter(c => c.length > 1), c = n && cell(ways, where, s, n), known = c && c.length > 1 ? c : row[0], touch = known ? known[2] : null;
      const out = { from: at, touch: touch === null ? null : at + touch, to: null, guess: !!n && c.length < 2 }; if (n) out.to = at += known ? known[1] : 16; return out; });
  }
  /* ---- a route played against somebody who stands there (in a jump: who jumps along at the same height until the first touch). It is put together from recordings of single
     attacks, doc.hits and doc.windows (cps2/viewer/chain_hits.py has the format), tick by tick from 0. look(side, record) -> its boxes [[role, x, y, half width, half height]].
     waits: ticks each press after the first comes later than it could; at: or the ticks of the route themselves. gap: pixels apart at the start.
     -> { sides: the attacker and the other one, [x, height, record, state] a tick; state 0 free, 1 busy, 2 frozen. hits: [{ step, tick, combo }],
          steps: [{ from, touch, first, last, press, out, short }]: from, touch and out are ticks of the route; first to last are the ticks it can be pressed on, press the one it is; short: pixels it missed by, null = nobody knows } */
  const spread = runs => runs.flatMap(([v, n]) => Array(n).fill(v)), wide = new WeakMap(), HOLD = 24;
  const open = c => { if (!wide.has(c)) wide.set(c, { ...c, me: c.me.map(spread), it: c.it.map(spread), before: spread(c.before) }); return wide.get(c); };
  const place = (b, x, y, turned, right) => [x + (right !== turned ? -b[1] : b[1]), b[2] - y, b[3], b[4]];
  /* 0 = an attack box of a meets a hurt box of d, or the pixels it is short, or Infinity */
  function apart(look, strict, a, d) {
    const get = (side, p, role) => look(side, Math.abs(p[2])).filter(b => b[0] === role).map(b => place(b, p[0], p[1], p[2] < 0, !side)); let short = Infinity;
    for (const p of get(0, a, "attack")) for (const q of get(1, d, "hurt")) if (Math.abs(p[1] - q[1]) <= p[3] + q[3] - strict) short = Math.min(short, Math.max(0, Math.abs(p[0] - q[0]) - p[2] - q[2] + strict));
    return short;
  }
  /* ticks between the boxes meeting and the touch: as recorded, from close up. null: the boxes do not explain the touch (a shot, a grab) */
  function lag(c, look, strict) {
    if (c.lag !== undefined) return c.lag; const o = open(c), last = Math.max(0, c.at - 1), from = o.me[0][last] + c.apart; c.lag = null;
    for (let k = 0; k <= c.at && c.lag === null; k++) if (!apart(look, strict, [o.me[0][k], o.me[1][k], o.me[2][k]], [from, o.it[1][0] > HOLD ? o.me[1][Math.max(0, k - 1)] : o.it[1][0], o.before[Math.min(k, o.before.length - 1)]])) c.lag = o.lag = c.at - k;
    return c.lag;
  }
  /* the same for a later touch of one attack, p, as it was recorded: how many ticks back its boxes met. null: they never did, and yet it touched */
  function later(c, p, look, strict) {
    const known = c.later ||= []; if (known[p] !== undefined) return known[p]; const o = open(c), [u, start] = c.touches[p], from = o.me[0][Math.max(0, c.at - 1)] + c.apart; known[p] = null;
    for (let e = 0; e < 3 && known[p] === null; e++) { const k = u - e, q = Math.max(0, start - 1 - e); if (k >= 0 && !apart(look, strict, [o.me[0][k], o.me[1][k], o.me[2][k]], [from + o.it[0][q], o.it[1][q], o.it[2][q]])) known[p] = e; }
    return known[p];
  }
  /* when the next attack comes if its button goes down on tick p of this one, which touched on tick at (null: it missed). null: nothing comes */
  function out(w, stops, at, p, free) {
    const said = q => { const r = w[1].find(r => q >= r[0] && q <= r[1]); return r ? r[2] + r[3] * (q - r[0]) : null; }, was = w[0] - 1;
    if (at === null) { if (!free) return null; if (p < was) return said(p); const v = said(p + stops); return v === null ? null : v - stops; }
    if (p < at) return free && p < was ? said(p) : null;
    const first = said(was); if (first === null || p > w[1][w[1].length - 1][1]) return null; const least = at + first - was; if (p < least) return least; const v = said(p); return v === null ? null : Math.max(least, v);
  }
  function play(doc, who, where, route, { gap = 45, waits = [], at: downs = null, look, strict = 0 }) {
    const air = where !== "ground", ways = doc.who[who], all = s => ((doc.hits[who] || {})[air ? "air" : s.low ? "crouch" : "stand"] || {})[s.b] || [], free = !doc.touch, cards = [];
    if (!route.length) return null; const near = Math.max(gap, air ? 0 : ((doc.least || {})[who] || {})[route[0].low ? "crouch" : "stand"] || 0);      /* bodies do not go into each other */
    /* which of its versions an attack is, from so far away. One that touched nobody has no recording: the other one, unable to touch, stands in */
    const card = (s, far) => { const l = all(s), c = l.find(c => far >= c.from && far <= c.to) || l[l.length - 1], real = l.find(c => !c.none); return !c || !real ? null : c.none ? { ...real, from: c.from, dead: true } : c; };
    if (!(cards[0] = card(route[0], near))) return null;
    const first = open(cards[0]), A = [], D = [], hits = [], steps = route.map(() => ({ from: null, touch: null, first: null, last: null, press: null, out: null, short: null })), ground = air ? 0 : first.it[1][first.it[1].length - 1];
    let i = 0, u = 0, x = 0, frozen = 0, fly = 0, met = null, part = -1, tries = null, combo = 0, react = null, him = [near, air ? first.me[1][0] : ground, first.before[0], 0], next = null; steps[0].from = steps[0].base = 0;
    const settle = n => {                                                    /* the ticks the next button can go down on, once this attack touched or it is clear that it does not */
      const s = steps[i], after = route[i + 1]; if (!after || s.first !== null) return; const c = cell(ways, where, route[i], after), w = same(route[i], after) ? null : ((doc.windows[who] || {})[wayOf(where, route[i], after) + (cards[i].from > 0 ? "+" : "")] || (doc.windows[who] || {})[wayOf(where, route[i], after)] || {})[route[i].b], at = met === null ? null : met - s.base, can = [];
      if (w) for (let p = 1; p <= 90; p++) { const o = out(w, cards[i].touches[0][2], at, p, free); if (o !== null && s.base + o > n) can.push([p, o, 0]); }
      else if (c.length > 1 && at !== null) can.push([at, at + 1 + c[1] - c[2], 0]);
      if (!can.length) return; const seen = (((doc.begins[who] || {})[wayOf(where, route[i], after) + (cards[i].from > 0 ? "+" : "")] || (doc.begins[who] || {})[wayOf(where, route[i], after)] || {})[route[i].b] || {})[after.b];
      if (seen) for (const q of can) { const by = seen.reduce((a, b) => Math.abs(b[0] - (q[0] - (at ?? 0))) < Math.abs(a[0] - (q[0] - (at ?? 0))) ? b : a)[1]; if (by < 0) q[2] = -by; else q[1] += by; }
      let k = Math.min(can.length - 1, waits[i] || 0); if (downs) { k = can.findIndex(q => q[0] === downs[i + 1] - s.base); if (k < 0) return; } s.first = can[0][0]; s.last = can[can.length - 1][0]; s.choices = can.length; s.press = can[k][0]; s.press += s.base - s.from; s.out = s.base + can[k][1]; steps[i + 1].base = s.out - can[k][2]; next = s.out; };
    for (let n = 0; n < 700; n++) {
      if (next === n && (cards[i + 1] = card(route[i + 1], him[0] - A[n - 1][0]))) { x = A[n - 1][0]; i++; u = steps[i].base === undefined ? 0 : n - steps[i].base; frozen = 0; met = null; part = -1; tries = null; next = null; steps[i].from = n; }
      else if (n && frozen) frozen--; else if (n) { u++; fly++; }
      const c = open(cards[i]), s = steps[i], k = Math.min(u, c.me[0].length - 1), over = u >= c.me[0].length;
      if (air && i && fly >= first.me[0].length) break;
      const me = air ? [first.me[0][Math.min(fly, first.me[0].length - 1)], first.me[1][Math.min(fly, first.me[1].length - 1)], c.me[2][k]] : [x + c.me[0][k], c.me[1][k], c.me[2][k]], was = him;
      /* the other one: goes on with the reaction. One hit at another height than recorded falls further, or lands sooner */
      if (react) { const t = react, r = t.c.it, parts = t.c.touches, end = parts[t.part + 1];
        if (end && t.j + 1 > end[1]) { const last = parts[parts.length - 1][1], q = Math.min(last + t.j - parts[t.part][1], r[0].length - 1); t.x += r[0][Math.min(t.j, r[0].length - 1)] - r[0][q]; t.j = q; t.part = parts.length - 1; }      /* the next touch did not come: on as after the last one */
        const j = ++t.j, floor = r[1][r[1].length - 1], down = t.land > 0 && t.up !== null;
        if (down && j < t.land) { t.y += r[1][j] - r[1][j - 1]; if (t.y <= floor && r[1][j] < r[1][j - 1]) t.j = t.land; } else if (down && t.y > floor && j >= t.land) { t.y += Math.min(-1, r[1][t.land - 1] - r[1][Math.max(0, t.land - 2)]); t.j = t.land - 1; if (t.y <= floor) t.j = t.land; }
        const q = Math.min(t.j, r[0].length - 1); him = [t.x + r[0][q], down && t.j < t.land ? t.y : r[1][q], r[2][q], t.j < r[3].length ? r[3][q] : 0]; }
      else him = [air ? me[0] + gap : him[0], air ? me[1] : ground, first.before[n % first.before.length], 0];
      const target = react ? was : [was[0], air && n ? A[n - 1][1] : was[1], was[2], 0];
      /* an attack can touch several times, each from its own tick on. One that falls short does not stop the later ones */
      let hit = false; if (!frozen && !over) {
        const l = c.dead ? 99 : lag(cards[i], look, strict), due = c.touches.reduce((d, t, p) => t[0] <= u ? p : d, 0);
        if (l === null) { const p = part + 1; if (c.touches[p] && u >= c.touches[p][0]) { const far = target[0] - me[0] - c.apart; if (met !== null || far <= 0) { hit = true; part = p; } else { s.short = null; s.doubt = far > 0; } } }
        else if (due > part && !(met === null && react && react.c.falls && !air)) { const e = met === null || c.dead ? 0 : later(cards[i], due, look, strict), d = e === null ? 0 : e && n > e ? apart(look, strict, A[n - e], D[n - e - 1]) : apart(look, strict, me, target); if (d === 0 && !c.dead) tries ??= met === null ? Math.max(u, Math.min(u + l, c.at)) : u;      /* not before the tick it was recorded to touch on, after that at once */ else if (d < Infinity && met === null) s.near = Math.min(s.near ?? Infinity, d); if (tries !== null && u >= tries) { hit = true; part = due; tries = null; } } }
      if (hit) { const reeling = react && was[3], [, start, stops] = c.touches[part], y = c.it[1], floor = y[y.length - 1], top = y.findIndex((v, q) => q > start && v <= floor && y[q - 1] > floor), up = air || target[1] > floor + 1; combo = reeling ? combo + 1 : 1; hits.push({ step: i, tick: n, combo });
        react = { c, part, j: start, x: was[0] - (start ? c.it[0][start - 1] : 0), y: up ? target[1] : y[start], up: target[1], land: top }; him = [react.x + c.it[0][start], top > 0 ? react.y : y[start], c.it[2][start], 1];
        frozen = stops; if (met === null) { met = n; s.touch = n; settle(n); } if (frozen) frozen--; }
      if (free && i + 1 < route.length && next === null && met === null && u > c.at + 3 && tries === null) settle(n);
      A.push([...me, over ? 0 : frozen || hit ? 2 : 1]); D.push(him); s.gone = over;
      if (over && next === null && (!react || !him[3])) { if (react ? react.quiet = (react.quiet || 0) + 1 : true) if (!react || react.quiet > 12) break; }
      if (over && !react && u > c.me[0].length + 10) break;
    }
    steps.forEach(s => { if (s.from !== null && s.touch === null) s.short = s.near === undefined ? null : s.near; });
    return { sides: [A, D], hits, steps };
  }
  const write = route => route.map(s => (s.low ? "c" : "") + s.b).join("."), read = text => (text || "").split(".").map(t => t.match(/^(c?)([lmh][pk])$/)).filter(Boolean).map(m => ({ low: !!m[1], b: m[2] }));
  return { play, out, lag, BUTTONS, SAY, steps, after, follow, longest, loop, times, write, read, same };
})();
if (typeof module !== "undefined") module.exports = Chains;

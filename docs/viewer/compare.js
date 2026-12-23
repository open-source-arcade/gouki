"use strict";
/* Which of two performances touches the other first. No page and no game in here, so tests/test_compare.py can score the
   very code the page runs against matchups played in the emulator.

   A side: { ch: a character's data, run: one of its performances or null for standing still, still: the frame it stands in,
             x, y: where it starts (y grows down, 0 = the ground), start: the tick its move begins on, right: it faces right }
   Data faces left as stored, so a side that faces right is mirrored. Positions and boxes: cps2/viewer/__init__.py. */
const Matchup = (() => {
  const spots = path => path.flatMap(p => Array(p[4]).fill(p));
  function ready(side) {
    const r = side.run, body = r ? spots(r.path) : [], idle = side.still;
    return Object.assign({}, side, { body, things: r ? r.things.map(([first, path]) => [first, spots(path)]) : [], idle: [0, 0, idle[0], idle[2], 1, 0] });
  }
  /* where a side's body and things are on tick t: [{ x, y, list, set, safe, thing }] , body first */
  function at(s, t) {                      /* base: the height its recording began at, so another start height moves the whole path */
    const n = t - s.start, dir = s.right ? -1 : 1, end = s.body[s.body.length - 1];
    const put = (p, thing) => ({ x: s.x + dir * p[0], y: thing ? s.y + p[1] - s.base : Math.min(s.y + p[1] - s.base, 0), list: p[2], set: p[3], safe: !!p[5], thing, right: s.right });
    const wait = (x, y) => ({ x: s.x + dir * x, y, list: s.idle[2], set: s.idle[3], safe: false, thing: 0, right: s.right, waiting: true });
    const out = [s.body[n] ? put(s.body[n], 0) : n < 0 || !end ? wait(0, s.y) : wait(end[0], 0)];
    s.things.forEach(([first, path], i) => { const q = path[n + 1 - first]; if (q) out.push(put(q, i + 1)); });
    return out;
  }
  const boxes = (s, o, role) => s.ch.boxes[o.set].filter(b => b[0] === role).map(b => [o.x + (o.right ? -b[1] : b[1]), o.y + b[2], b[3], b[4]]);
  const meet = (a, b) => Math.abs(a[0] - b[0]) <= a[2] + b[2] && Math.abs(a[1] - b[1]) <= a[3] + b[3];      /* touching edges count */
  const any = (as, bs) => { for (const a of as) for (const b of bs) if (meet(a, b)) return [a, b]; return null; };
  const strikes = s => [s.body, ...s.things.map(t => t[1])].some(path => path.some(p => s.ch.boxes[p[3]].some(b => b[0] === "attack")));
  /* -> { winner: "first", "second", "both" or "none", tick, doubts: why the boxes alone do not settle it, and from:
          "grab" a move without an attack box, "projectiles" they met, "push" the bodies press on each other,
          "waiting" someone was touched in the air before their move began, hits: [first side hits second, second hits first], push: first tick the bodies press on each other,
          clash: first tick two projectiles touch, begin and last: the ticks looked at }; tick null = never */
  function first(a, b) {
    const s = [ready(a), ready(b)]; for (const q of s) q.base = q.body.length ? q.body[0][1] : 0;
    const last = Math.max(...s.map(q => q.start + Math.max(q.body.length, ...q.things.map(([f, p]) => f - 1 + p.length))), 1);
    const begin = Math.min(...s.filter(q => q.run).map(q => q.start), 1), out = { tick: null, winner: "none", doubts: [], hits: [null, null], push: null, clash: null, begin, last };
    for (let t = begin; t <= last; t++) {
      const now = s.map(q => at(q, t));
      if (out.push === null && any(boxes(s[0], now[0][0], "push"), boxes(s[1], now[1][0], "push"))) out.push = t;
      if (out.clash === null) for (const p of now[0].slice(1)) for (const q of now[1].slice(1)) if (any(boxes(s[0], p, "hurt"), boxes(s[1], q, "hurt"))) { out.clash = t; break; }
      [[0, 1], [1, 0]].forEach(([i, j]) => {
        if (now[j][0].safe) return;
        for (const o of now[i]) { const m = any(boxes(s[i], o, "attack"), boxes(s[j], now[j][0], "hurt")); if (m) { if (now[j][0].waiting && now[j][0].y < 0) out.doubts.push("waiting"); out.hits[i] = { thing: o.thing, boxes: m }; break; } }
      });
      if (out.hits[0] || out.hits[1]) { out.tick = t; break; }
    }
    if (out.tick !== null) out.winner = !out.hits[1] ? "first" : !out.hits[0] ? "second" : "both";
    if (s.some(q => q.run && !strikes(q))) out.doubts.push("grab");
    if (out.clash !== null) out.doubts.push("projectiles");
    if (out.push !== null && out.push !== out.tick) out.doubts.push("push");
    return out;
  }
  return { first, at, ready };
})();
if (typeof module !== "undefined") module.exports = Matchup;

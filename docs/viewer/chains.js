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
  const write = route => route.map(s => (s.low ? "c" : "") + s.b).join("."), read = text => (text || "").split(".").map(t => t.match(/^(c?)([lmh][pk])$/)).filter(Boolean).map(m => ({ low: !!m[1], b: m[2] }));
  return { BUTTONS, SAY, steps, after, follow, longest, loop, times, write, read, same };
})();
if (typeof module !== "undefined") module.exports = Chains;

/* The Chains page's player on random routes: node tests/chain_play.js <docs/viewer or a copy> <game> <routes a fighter> <seed> [who] -> JSON lines for tools/chain_routes.py and tests/test_chain_hits.py
   With "-" for the number it reads routes from stdin instead, one JSON { who, where, gap, waits, route } a line. */
"use strict";
const fs = require("fs"), path = require("path"), [, , dir, game, count, seed, only] = process.argv, page = path.resolve(dir), C = require(path.join(page, "chains.js"));
let doc; const chars = {}; global.SpriteViewer = { chains: d => { doc = d; }, character: c => { chars[c.id] = c; } };
const get = f => (0, eval)(fs.readFileSync(path.join(page, "data", f), "utf8")); get("chains/" + game + ".js");
const shows = c => c.shows ||= new Map(c.anims.flatMap(a => a.frames.map(f => [f[3], f[2]]))), one = id => { if (!chars[id]) get(game + "/" + id + ".js"); return chars[id]; };
function look(who) { const both = [one(who), one(doc.other)]; return (side, r) => { const at = shows(both[side]).get(r); return at === undefined ? [] : both[side].boxes[at]; }; }
let state = +seed || 1; const dice = n => { state = (state * 1103515245 + 12345) % 2147483648; return Math.floor(state / 65536) % n; };
function run(who, where, gap, waits, route, at) {
  const steps = C.read(route), r = C.play(doc, who, where, steps, { gap, waits, at, look: look(who), strict: doc.strict ? 1 : 0 }); if (!r) return;
  console.log(JSON.stringify({ who, where, gap, waits, route, steps: r.steps, hits: r.hits, x: r.sides[1].map((p, i) => p[0] - r.sides[0][i][0]), y: r.sides[1].map(p => p[1]) }));
}
if (count === "-") for (const l of fs.readFileSync(0, "utf8").split("\n").filter(Boolean)) { const q = JSON.parse(l); run(q.who, q.where, q.gap, q.waits, q.route, q.at); }
else for (const who of Object.keys(doc.who)) if (!only || who === only) for (let n = 0; n < +count; n++) {
  const where = n % 4 === 3 ? "jump" : "ground"; let route = [];
  for (let k = 0; k < 2 + dice(4); k++) { const next = C.follow(doc, doc.who[who], where, route).filter(s => s.ok && !s.again); if (!next.length) break; const s = next[dice(next.length)]; route.push({ low: s.low, b: s.b }); }
  run(who, where, [25, 35, 45, 55, 65, 75, 90][dice(7)], route.map(() => [0, 0, 3, 8, 99][dice(5)]), C.write(route));
}

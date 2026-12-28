/* the Chains page's rule on its data: node tests/chain_routes.js <docs/viewer or a copy> <game> -> JSON for tests/test_chain_page.py */
"use strict";
const fs = require("fs"), path = require("path"), page = path.resolve(process.argv[2]), C = require(path.join(page, "chains.js"));
let doc; global.SpriteViewer = { chains: d => { doc = d; } }; (0, eval)(fs.readFileSync(path.join(page, "data", "chains", process.argv[3] + ".js"), "utf8"));
const out = {};
for (const [who, ways] of Object.entries(doc.who)) for (const where of ["ground", "jump", "super"]) {
  if (where !== "ground" && !ways[where]) continue;
  const best = C.longest(doc, ways, where), loop = C.loop(doc, ways, where), next = {};
  for (const a of C.steps(where)) next[C.write([a])] = C.follow(doc, ways, where, [a]).filter(n => n.ok).map(n => C.write([n]));
  if (C.write(C.read(C.write(best))) !== C.write(best)) throw new Error("a link that loses its route");
  out[who + " " + where] = { best: C.write(best), loop: loop && C.write(loop), next, times: C.times(ways, where, best) };
}
console.log(JSON.stringify(out));

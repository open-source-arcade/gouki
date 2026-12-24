// Scores docs/viewer/compare.js against matchups played in the emulator. Run by tests/test_compare.py, which says what a pass is.
//   node tests/compare_score.js <docs/viewer> < questions.json  ->  {"<kind> | <result>": count, ..., "wrong": [lines]}
"use strict";
const fs = require("fs"), page = process.argv[2], Matchup = require(page + "/compare.js"), chars = {};
let screen; global.SpriteViewer = { character(c) { chars[c.id] = c; }, game(g) { screen = g.screen; } };
(0, eval)(fs.readFileSync(page + "/data/vsav/game.js", "utf8"));
const character = id => { if (!chars[id]) (0, eval)(fs.readFileSync(page + "/data/vsav/" + id + ".js", "utf8")); return chars[id]; };
const count = {}, wrong = [], late = [], add = k => { count[k] = (count[k] || 0) + 1; };
for (const q of JSON.parse(fs.readFileSync(0))) {
  const side = (id, move, strength, rest) => {
    const ch = character(id), run = move === null ? null : (typeof move === "number" ? ch.moves[move] : ch.moves.find(m => m.id === move)).performed.find(p => (rest.y || p.where === "ground") && !p.touched && p.label.startsWith(strength));
    return run === undefined ? null : Object.assign({ ch, run, still: ch.anims.find(a => a.id === ch.start).frames[0], y: 0 }, rest);
  };
  const a = side(q.a[0], q.a[1], q.a[2], { x: 0, y: -q.up, start: 1, right: true }), b = side(q.b[0], q.b[1], q.b[2], { x: q.apart, start: q.start || 0, right: false });
  if (!a || !b) { add("not recorded"); continue; }
  const r = Matchup.first(a, b, screen, { x: q.cam[0], y: q.cam[1], at: 1, walls: q.walls }), [hitA, hitB] = q.hit;                       // the first tick each was hit, or null
  const seen = Math.min(r.tick ?? 1e9, hitA ?? 1e9, hitB ?? 1e9);
  if (seen < 1e9 && seen < Math.max(1, q.start || 0)) { add("during the input"); continue; }     // that player crouches through the motion, the page has them standing
  const won = hitA === null ? hitB === null ? "none" : "first" : hitB === null || hitA < hitB ? "second" : hitA === hitB ? "both" : "first";
  const off = won === "none" ? 0 : Math.min(hitA ?? 1e9, hitB ?? 1e9) - r.tick, kind = r.doubts.length ? "doubt" : q.b[1] === null ? "still" : "both move";
  const res = won !== r.winner ? "wrong" : Math.abs(off) > 1 ? "late" : "right"; add(kind + " | " + res);
  const f = q.free && res === "right" && off === 0 ? Matchup.aftermath(r, false) : { why: "not asked" };                            // when is each free again? A projectile can land on somebody whose owner was free long before: that counts as free at the contact
  if (!f.why) {
    const end = l => r.tick + l.reduce((n, p) => n + p[1], 0), i = f.by, o = 1 - i, other = r.sides[o], d = [end(f.own) - Math.max(q.free[i], r.tick), end(f.other) - q.free[o]];
    const who = (i ? "the others" : "Morrigan") + (other.run && r.tick >= other.start ? " in a move" : " standing"), good = d[0] || d[1] ? "off" : "right"; add("free, " + who + " | " + good);
    if (good === "off") late.push(who + " by " + d + ": " + q.line);
  } else if (q.free) add("free | " + f.why);
  if (kind !== "doubt" && res !== "right") wrong.push(q.line + " -> " + r.winner + " " + r.tick);
}
console.log(JSON.stringify(Object.assign(count, { wrong, late })));

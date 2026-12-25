// Scores docs/viewer/compare.js against matchups played in the emulator. Run by tests/test_compare.py, which says what a pass is.
//   node tests/compare_score.js <docs/viewer> [game id, vsav] < questions.json  ->  {"<kind> | <result>": count, ..., "wrong": [lines]}
"use strict";
const fs = require("fs"), page = process.argv[2], game = process.argv[3] || "vsav", Matchup = require(page + "/compare.js"), chars = {};
let screen; global.SpriteViewer = { character(c) { chars[c.id] = c; }, game(g) { screen = g.screen; } };
(0, eval)(fs.readFileSync(page + "/data/" + game + "/game.js", "utf8"));
const character = id => { if (!chars[id]) (0, eval)(fs.readFileSync(page + "/data/" + game + "/" + id + ".js", "utf8")); return chars[id]; };
const count = {}, wrong = [], late = [], add = k => { count[k] = (count[k] || 0) + 1; };
for (const q of JSON.parse(fs.readFileSync(0))) {
  const side = (id, move, strength, rest) => {
    const ch = character(id), run = move === null ? null : (typeof move === "number" ? ch.moves[move] : ch.moves.find(m => m.id === move)).performed.find(p => (rest.y || p.where === "ground") && !p.touched && p.label.startsWith(strength));
    return run === undefined ? null : Object.assign({ ch, run, still: ch.anims.find(a => a.id === ch.start).frames[0], y: 0 }, rest);
  };
  const a = side(q.a[0], q.a[1], q.a[2], { x: 0, y: -q.up, start: 1, right: true }), b = side(q.b[0], q.b[1], q.b[2], { x: q.apart, y: -(q.upb || 0), start: q.start || 0, right: false });
  if (!a || !b) { add("not recorded"); continue; }
  const r = Matchup.first(a, b, screen, { x: q.cam[0], y: q.cam[1], at: q.at ?? 1, walls: q.walls }), [hitA, hitB] = q.hit;                       // the first tick each was hit, or null
  const seen = Math.min(r.tick ?? 1e9, hitA ?? 1e9, hitB ?? 1e9);
  if (seen < 1e9 && seen < Math.max(1, q.start || 0)) { add("during the input"); continue; }     // that player crouches through the motion, the page has them standing
  const won = hitA === null ? hitB === null ? "none" : "first" : hitB === null || hitA < hitB ? "second" : hitA === hitB ? "both" : "first";
  const off = won === "none" ? 0 : Math.min(hitA ?? 1e9, hitB ?? 1e9) - r.tick, kind = r.doubts.length ? "doubt" : q.b[1] === null ? "still" : "both move";
  const res = won !== r.winner ? "wrong" : Math.abs(off) > 1 ? "late" : "right"; add(kind + " | " + res);
  if (q.before && r.tick !== null && off === 0 && res === "right" && kind !== "doubt") {                  // where both stood on the tick before, and the screen
    const at = r.sides.map(s => Matchup.at(s, r.tick - 1)[0].x), cams = r.sides.cams, cam = cams[Math.min(Math.max(r.tick - 1 - r.sides.from, 0), cams.length - 1)].x;
    const d = Math.max(...at.map((x, i) => Math.abs(x - q.before[i]))), c = Math.abs(cam - q.before[2]);
    add("place | " + (d < 1 ? "same" : d <= 2 ? "near" : "off")); add("screen | " + (c < 1 ? "same" : c <= 2 ? "near" : "off")); if (d > 2 || c > 2) late.push(q.line + " -> " + at + "," + cam + " on " + r.tick);
  }
  if (q.stunned && res === "right" && kind !== "doubt") {               // does an armour hold the first hit?
    const i = hitA !== null ? 0 : 1, g = Matchup.armour(r, i), ok = g && g.holds === null ? "unknown" : (!g || !g.holds) === q.stunned[0] ? "right" : "wrong";
    add("armour, " + (q.stunned[0] ? "goes through" : "holds") + " | " + ok); if (ok === "wrong") late.push("armour " + JSON.stringify(g) + " " + r.tick + ": " + q.line);
  }
  if (q.then && q.stunned && !q.stunned[0] && res === "right" && off === 0 && kind !== "doubt") {      // an armour took it: what is the next hit, and where do both stand?
    const l = Matchup.going(a, b, screen, { x: q.cam[0], y: q.cam[1], at: q.at ?? 1, walls: q.walls }), n = l[1], g = q.then[0];
    if (!n || n.doubts.length) add("next | not known"); else {
      const hurt = n.tick === null ? 0 : n.hits[0] && n.hits[1] ? 3 : n.hits[1] ? 1 : 2, what = (g ? g[1] === (hitA !== null ? 1 : 2) ? "again" : "back" : "nothing");
      const ok = !g ? hurt === 0 : (hurt === g[1] || hurt === 3) && Math.abs(n.tick - g[0]) < 2; add("next, " + what + " | " + (ok ? "right" : "wrong"));
      if (!ok) late.push("next " + (n.tick === null ? "none" : n.tick + ":" + hurt) + " not " + JSON.stringify(g) + ": " + q.line);
      const f0 = Matchup.free(l); if (ok && !g && q.free && f0) { const d = f0.map((t, i) => Math.max(t, r.tick) - Math.max(q.free[i], r.tick)); add("next, free | " + (d.some(Boolean) ? "off" : "right")); if (d.some(Boolean)) late.push("after by " + d + ": " + q.line); }
      if (ok && g) { const d = Math.max(...n.sides.map((s, i) => Math.abs(Matchup.at(s, n.tick - 1)[0].x - g[2 + i]))); add("next place | " + (d < 1 ? "same" : d <= 5 ? "near" : "off")); if (d > 5) late.push("place " + n.sides.map(s => Matchup.at(s, n.tick - 1)[0].x) + " " + JSON.stringify(g) + ": " + q.line); }
    }
  }
  const f = q.free && res === "right" && off === 0 ? Matchup.aftermath(r, false) : { why: "not asked" };                            // when is each free again? A projectile can land on somebody whose owner was free long before: that counts as free at the contact
  if (!f.why) {
    const end = l => r.tick + l.reduce((n, p) => n + p[1], 0), i = f.by, o = 1 - i, other = r.sides[o], d = [end(f.own) - Math.max(q.free[i], r.tick), end(f.other) - q.free[o]];
    const who = (game !== "vsav" ? "the one hit" : i ? "the others" : "Morrigan") + (other.run && r.tick >= other.start ? " in a move" : " standing"), good = d[0] || d[1] ? "off" : "right"; add("free, " + who + " | " + good);
    if (good === "off") late.push(who + " by " + d + ": " + q.line);
  } else if (q.free) add("free | " + f.why);
  if (kind !== "doubt" && res !== "right") wrong.push(q.line + " -> " + r.winner + " " + r.tick);
}
console.log(JSON.stringify(Object.assign(count, { wrong, late })));

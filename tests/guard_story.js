/* every recorded exchange through docs/viewer/guard.js: node tests/guard_story.js <docs/viewer or a copy> -> JSON for tests/test_guard.py */
"use strict";
const fs = require("fs"), path = require("path"), page = path.resolve(process.argv[2]), Guarding = require(path.join(page, "guard.js")), data = path.resolve(process.argv[3] || path.join(page, "data", "vsav"));
let game; const docs = [], out = []; global.SpriteViewer = { game: g => { game = g; }, guard: d => docs.push(d) };
(0, eval)(fs.readFileSync(path.join(data, "game.js"), "utf8")); for (const f of fs.readdirSync(path.join(data, "guard"))) (0, eval)(fs.readFileSync(path.join(data, "guard", f), "utf8"));
const phase = n => { const k = game.phases.findIndex(p => p[0] === n); if (k < 0) throw new Error("no phase " + n); return k; };
for (const d of docs) for (const r of d.rows) {
  const plain = d.rows.find(q => q.act === Guarding.plainly(r.stance) && (q.corner || 0) === (r.corner || 0) && !q.again && q.attacks === r.attacks && q.button === r.button && q.stance === r.stance);
  const s = Guarding.story(r, ["ATT", "DEF"], "MOVE", phase, game.guards, plain);
  out.push({ id: d.id, attacks: r.attacks, stance: r.stance, button: r.button, act: r.act, again: r.again, corner: r.corner || 0, go: r.go || 1, at: r.at, press: r.press, cancel: r.cancel, met: r.met, say: s.say, steps: s.steps, free: s.free, length: s.length, gap: s.gap, window: s.window,
    lessons: Guarding.LESSONS.filter(l => Guarding.find(d.rows, { ...l.want, attacks: r.attacks })).length });
}
console.log(JSON.stringify({ rules: game.guards, rows: out, lessons: Guarding.LESSONS.length }));

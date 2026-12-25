/* every recorded exchange through docs/viewer/guard.js: node tests/guard_story.js <docs/viewer or a copy> [data [id,id: only these characters]] -> JSON for tests/test_guard.py */
"use strict";
const fs = require("fs"), path = require("path"), page = path.resolve(process.argv[2]), Guarding = require(path.join(page, "guard.js")), data = path.resolve(process.argv[3] || path.join(page, "data", "vsav"));
let game; const docs = [], out = []; global.SpriteViewer = { game: g => { game = g; }, guard: d => docs.push(d) };
(0, eval)(fs.readFileSync(path.join(data, "game.js"), "utf8")); for (const f of fs.readdirSync(path.join(data, "guard")).filter(f => !process.argv[4] || process.argv[4].split(",").includes(f.replace(".js", "")))) (0, eval)(fs.readFileSync(path.join(data, "guard", f), "utf8"));
const phase = n => { const k = game.phases.findIndex(p => p[0] === n); if (k < 0) throw new Error("no phase " + n); return k; };
for (const d of docs) { const taught = [0, 1].map(attacks => Guarding.LESSONS.filter(l => Guarding.find(d.rows, { ...l.want, attacks })).length); for (const r of d.rows) {
  const same = q => [q.attacks, q.stance, q.button, q.corner || 0, q.act, q.again].join(), key = same({ ...r, act: Guarding.plainly(r, d.rows), again: 0 });
  const plain = (d.byKey ||= new Map(d.rows.map(q => [same(q), q]))).get(key);
  const s = Guarding.story(r, ["ATT", "DEF"], "MOVE", phase, game.guards, plain);
  if (s.steps.some(q => q.to < q.from)) throw new Error("a step backwards");
  out.push({ id: d.id, attacks: r.attacks, stance: r.stance, button: r.button, name: r.name, needs: r.needs, act: r.act, again: r.again, corner: r.corner || 0, go: r.go || 1, at: r.at, press: r.press, cancel: r.cancel, met: r.met, say: s.say, steps: s.steps, free: s.free, length: s.length, gap: s.gap, window: s.window,
    lessons: taught[r.attacks] });
} }
console.log(JSON.stringify({ rules: game.guards, rows: out, lessons: Guarding.LESSONS.length }));

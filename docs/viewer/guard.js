/* Guarding, explained on recordings: nothing here is predicted, every tick was played by the game. This file turns one recorded exchange into the steps
   and sentences of the page (story), and knows the lessons. The view is in viewer.js. It must never learn which game it shows.
   A row: { attacks, stance, button, apart, act, again, at, press: [presses, tick], cancel: tick, met: [[tick, "a" or "d", "block" or "hit"]], sides: [attacker, defender] },
   a side: { x, y, r, p } runs of [value, ticks]; r = the animation record, negative = turned round; p = index into Game.phases. */
"use strict";
const Guarding = (() => {
  const spread = runs => runs.flatMap(([v, n]) => Array(n).fill(v));
  const ticks = n => n + (n === 1 ? " tick" : " ticks"), nth = n => n + (["th", "st", "nd", "rd"][n % 100 > 10 && n % 100 < 14 ? 0 : n % 10] || "th");
  const ANSWERS = [["crouch", "Guard low"], ["stand", "Guard high"], ["push", "Push block"], ["cancel", "Guard cancel"], ["strike", "Hit back"]];
  const PUSH = [["push-l", "light"], ["push-m", "medium"], ["push-h", "heavy"]];
  const LESSONS = [
    { title: "What a block is", text: "Hold back when an attack arrives and you block it. Both sides freeze for a moment, then you slide back, stuck. Watch who gets to move first.", want: { button: "hp", stance: "stand", act: "crouch" } },
    { title: "High and low", text: "A low attack goes under a standing guard. Guarding crouching stops nearly everything that comes along the ground, which is why most people do that. A few attacks are high and beat it.", want: { button: "mk", stance: "crouch", act: "stand" } },
    { title: "Is it my turn yet?", text: "The attacker presses again as fast as they can. An empty stretch between your two blocks is a gap: you were free there and could have acted. No gap means you have to keep guarding. Switch to Hit back to see who wins when you press into it.", want: { button: "lk", stance: "crouch", act: "crouch", again: 1 } },
    { title: "Hitting back", text: "The moment you are free you press a quick kick. It is only a sure hit when the attacker is still recovering, and only when it reaches: every block pushes you away.", want: { button: "hk", stance: "stand", act: "strike" } },
    { title: "Push block", text: "Tap attack buttons one after the other right after the touch. It throws the attacker back and ends your stun early. The first two presses never work, the sixth always does.", want: { button: "mp", stance: "stand", act: "push-h" } },
    { title: "Guard cancel", text: "Enter your character's guard cancel right after the touch, and a special move comes out in the middle of the block, often while the attacker is still stuck.", want: { button: "hp", stance: "stand", act: "cancel" } },
  ];
  /* the row that shows a lesson: the attack asked for, or the first of the others that reaches */
  function find(rows, w) {
    const fits = rows.filter(r => r.attacks === w.attacks && r.act === w.act && r.again === (w.again || 0));
    return fits.find(r => r.button === w.button && r.stance === w.stance) || fits.find(r => r.stance === w.stance && r.button[1] === w.button[1]) || fits.find(r => r.button[1] === w.button[1]) || fits[0] || null;
  }

  /* names: [attacker, defender]; attack: its name; phase: name -> index; rules: Game.guards; back(row): the same attack only held back against, for comparison.
     -> { say, steps: [{ from, to, title, text }], free: [first free tick of each], length, gap, p: [[], []] } */
  function story(row, names, attack, phase, rules, plain) {
    const [A, D] = names, p = row.sides.map(s => spread(s.p)), x = row.sides.map(s => spread(s.x)), length = p[0].length, FREE = phase("free"), at = row.at, steps = [];
    const freed = (i, from) => { let k = from - 1; while (k < length && p[i][k] !== FREE) k++; return k + 1; }, still = (i, from) => { let k = from - 1; while (p[i][k] === phase("freeze")) k++; return k - from + 1; };
    const how = row.met[0][2], add = (from, to, title, text) => steps.push({ from, to: Math.max(from, Math.min(length, to)), title, text });
    const free = [freed(0, at), freed(1, at)], far = t => Math.abs(x[1][t - 1] - x[0][t - 1]), sooner = (a, b) => a === b ? "Both can act on the same tick." : (a < b ? A : D) + " can act " + ticks(Math.abs(a - b)) + " sooner.";
    const mine = row.met.filter(m => m[1] === "d"), once = at + still(1, at), second = mine.find(m => m[0] >= once), twice = mine.filter(m => m[0] < once).length, onA = row.met.find(m => m[1] === "a"), clean = !row.press && !row.cancel;
    let say;
    add(1, at - 1, "It comes", A + "'s " + attack + " needs " + ticks(at - 1) + " before it can touch. " + D + " holds back" + (row.act === "stand" ? "" : " and down") + ", and takes the guard pose before anything has touched them.");
    const f = [still(0, at), still(1, at)];
    if (how === "hit") {
      say = D + " guards " + (row.act === "stand" ? "standing" : "low") + ", but " + A + "'s " + attack + " hits anyway.";
      add(at, free[1] - 1, "It hits", row.act === "stand" ? "This attack is low, so it has to be guarded crouching." : "This attack is high, so it has to be guarded standing.");
      return { say, steps, free, length, gap: null, p, window: [] };
    }
    add(at, at + Math.max(...f) - 1, "The freeze", "Both stand still: " + A + " for " + ticks(f[0]) + ", " + D + " for " + ticks(f[1]) + ". The clock for an answer is already running." + (twice > 1 ? " It touches " + twice + " times in a row, and the freeze and the clock start over each time." : ""));
    const last = Math.min(at + rules.window, row.press ? row.press[1] : 1e9, row.cancel || 1e9), left = at + rules.window - (at + f[1] - 1);
    add(at + 1, last, "The chance to answer", "For " + ticks(rules.window) + " after the touch " + D + " can still turn the block into a push block or a guard cancel. " + (clean ? (left > 0 ? "Only " + ticks(left) + " of that are left when the freeze ends" : "It is over before the freeze ends") + ", so the answer has to be entered during the freeze." : "It is used here."));
    if (row.press) {
      const [n, t] = row.press, k = PUSH.findIndex(q => q[0] === row.act), was = plain ? story(plain, names, attack, phase, rules).free : null, moved = Math.abs(Math.min(...x[0].slice(t - 1)) - x[0][at - 1]);
      let until = t; while (until < length && x[0][until] !== x[0][length - 1]) until++;
      add(t, Math.max(until, free[1] - 1), "The push", "The " + nth(n) + " press worked. Each new press gets its own try: " + rules.odds.map((o, i) => (o === 32 ? "the " + nth(i + 1) + " always works" : o ? "the " + nth(i + 1) + " works " + Math.round(100 * o / 32) + "% of the time" : i ? "" : "the first " + rules.odds.filter(o => !o).length + " never work")).filter(Boolean).join(", ") + ". A " + PUSH[k][1] + " press pushes the attacker " + rules.push[k] + " pixels, whatever they attacked with" + (moved < rules.push[k] - 6 ? " (here " + moved + ")" : "") + ". " +
        D + " stays where they are, and is busy for " + ticks(free[1] - t) + " more.");
      say = D + " push blocks " + A + "'s " + attack + ". " + sooner(...free) + (was && was[1] > free[1] ? " Without it " + D + " would be stuck " + ticks(was[1] - free[1]) + " longer." : "");
    } else if (row.cancel) {
      const hit = onA && onA[0] >= row.cancel, caught = !hit && p[0].slice(row.cancel).includes(phase("held"));
      add(row.cancel, hit ? onA[0] - 1 : freed(1, row.cancel) - 1, "The guard cancel", "It comes out " + ticks(row.cancel - at) + " after the touch, with the inputs entered at once. The freeze ends for both sides.");
      const open = freed(0, at), sure = hit && open >= onA[0];      /* was the attacker still busy when it arrived? */
      if (hit) add(onA[0], freed(0, onA[0]) - 1, "It connects", sure ? A + " is still in " + attack + " and cannot guard." : A + " was free " + ticks(onA[0] - open) + " before, and could have guarded or moved away.");
      const gone = freed(1, row.cancel), ready = hit || caught ? null : freed(0, at);
      say = D + " cancels the block of " + A + "'s " + attack + " into a special move. " + (hit ? sure ? "It hits, and " + A + " could do nothing about it." : "It hits, but only because " + A + " just stands there." : caught ? "It grabs." : "It does not hit " + A + " here" + (ready < gone ? ", who can act " + ticks(gone - ready) + " sooner." : "."));
      free[1] = gone; if (hit) free[0] = freed(0, onA[0]);
    } else {
      const until = Math.min(free[1], second ? second[0] : 1e9), slid = Math.abs(x[1][until - 2] - x[1][at - 1]);
      add(at + f[1], until - 1, "Stuck in the block", D + " slides back " + slid + " pixels and can do nothing for " + ticks(until - at - f[1]) + ". More attacks now are blocked without holding anything.");
      say = D + " blocks " + A + "'s " + attack + ". " + sooner(...free);
    }
    let gap = null;
    if (row.again && second) {
      const swing = second[0]; gap = 0; for (let k = at; k < swing - 1; k++) if (p[1][k] === FREE) gap++;
      const own = row.act === "strike" && p[1].slice(at, swing).some(v => v === phase("startup") || v === phase("active"));
      const caught = row.act === "strike" && !own && gap > 0;
      if (own) add(free[1], swing - 1, "The race", D + " starts to kick on tick " + (p[1].indexOf(phase("startup"), at) + 1) + ". The next attack touches on tick " + swing + ".");
      else if (gap) add(free[1], swing - 1, "The gap", D + " is free for " + ticks(gap) + " before the next attack touches." + (caught ? " That is too short to kick: pressing only lets go of the guard." : ""));
      add(swing, freed(1, swing) - 1, second[2] === "block" ? "Blocked again" : "Hit", second[2] === "block" ? "The freeze, the slide and the clock all start over." : D + " was " + (own ? "in the middle of their own kick." : "not guarding any more."));
      say = D + " blocks " + A + "'s " + attack + ", and " + A + " presses again. " + (own ? (onA && onA[0] <= swing ? D + "'s kick " + (onA[0] === swing ? "and the attack hit at once." : "wins.") : "The next attack beats " + D + "'s kick.") :
        caught ? "The gap is only " + ticks(gap) + ", so trying to kick gets " + D + " hit." : gap ? "There is a gap of " + ticks(gap) + ": " + D + " could have acted." : "There is no gap: " + D + " has to keep guarding.");
    }
    if (row.act === "strike" && !(second && !onA)) {
      const go = p[1].indexOf(phase("startup"), free[1] - 1) + 1, hits = p[1].indexOf(phase("active"), go) + 1;
      if (onA) {
        const sure = free[0] >= onA[0]; add(go, onA[0], "The kick", sure ? "It lands while " + A + " is still recovering, so nothing could stop it." : A + " was free " + ticks(onA[0] - free[0]) + " before it lands, and could have guarded.");
        if (!row.again || !second) say = D + " blocks " + A + "'s " + attack + " and kicks back on the first free tick. It hits, " + (sure ? "and " + A + " could do nothing about it." : "but only because " + A + " just stands there.");
        else if (onA[0] < second[0]) say = D + " blocks " + A + "'s " + attack + ", and kicks back into the next one. The kick wins.";
      } else if (go) {
        add(go, freed(1, go) - 1, "The kick", "It does not reach: the two are " + (hits ? far(hits) : far(go)) + " pixels apart.");
        say = D + " blocks " + A + "'s " + attack + " and kicks back on the first free tick, but is too far away.";
      }
    }
    const end = Math.max(...free); if (clean && !row.again && row.act !== "strike" || row.press) add(Math.min(...free), end, "Free again", A + " can act on tick " + free[0] + ", " + D + " on tick " + free[1] + ". " + sooner(...free));
    return { say, steps, free, length, gap, p, window: mine.filter(m => m[2] === "block" && (!row.press || m[0] < row.press[1])).map(m => [m[0] + 1, Math.min((mine.find(q => q[0] > m[0]) || [1e9])[0], m[0] + rules.window, length, row.press ? row.press[1] : 1e9, row.cancel && m[0] === at ? row.cancel : 1e9)]) };
  }
  return { ANSWERS, PUSH, LESSONS, find, story, spread };
})();
if (typeof module !== "undefined") module.exports = Guarding;

/* Guarding, explained on recordings: nothing here is predicted, every tick was played by the game. This file turns one recorded exchange into the steps
   and sentences of the page (story), and knows the lessons. The view is in viewer.js. It must never learn which game it shows.
   A row: { attacks, stance (stand, crouch; jump = forward and pressed late, and the other jumps in JUMPS; special, airspecial, superspecial = out of a super jump), button (of a special: its number and button, with name, strength and needs: the guard that stops it, "stand", "crouch", "nothing", "unknown" when only one was touched, or "" for either), apart, go: the first tick of the attack when a jump comes before it, corner: 1 = the back of the one who guards is to the wall, act, again, at, press: [presses, tick], cancel: tick, turn: jumped over, the last tick to change direction on, met: [[tick, "a" or "d", "block", "hit", "grab" or "armour" (it took health and nothing else)]], sides: [attacker, defender] },
   a side: { x, y, r, p } runs of [value, ticks]; r = the animation record, negative = turned round; p = index into Game.phases.
   rules: Game.guards. window, soonest, odds, push: of push blocks and guard cancels, absent = the game has neither, and nothing is said of them. answers: { push, cancel: what is said of them } in a game without such a clock; name: { cancel: another word for it }. tight: 1 = a
   contact shows on the tick after it. quick: 1 = somebody who acts at once has no free tick in between. aloft: 1 = a guard in the air stops attacks from the ground too, and goes on after landing.
   middle: x of the middle of the stage, when the rows have its coordinates.
   A row's sub: [tick, id of the partner who takes over then], by: the name of the move a cancel brought out. throws: why holding back does not stop a throw here. lessons: { title: other text, or null = not for this game }. */
"use strict";
const Guarding = (() => {
  const spread = runs => runs.flatMap(([v, n]) => Array(n).fill(v));
  const ticks = n => n + (n === 1 ? " tick" : " ticks"), nth = n => n + (["th", "st", "nd", "rd"][n % 100 > 10 && n % 100 < 14 ? 0 : n % 10] || "th");
  /* the ways to come down on someone: what to call it, and what is said of the way there */
  const JUMPS = { jump: ["Forward, late", "jumps forward"], early: ["Forward, early", "jumps forward"], up: ["Straight up", "jumps straight up"], over: ["Over their head", "jumps over them"], dash: ["Air dash", "jumps and dashes forward in the air"], twice: ["Second jump", "jumps a second time in the air"], float: ["Float", "jumps, holds up and floats"], super: ["Super jump", "does a super jump forward"] };
  const isJump = r => r.stance in JUMPS, isSpecial = r => r.stance === "special" || r.stance === "airspecial" || r.stance === "superspecial";
  const ANSWERS = [["stay", "Keep holding"], ["crouch", "Guard low"], ["stand", "Guard high"], ["air", "Guard in the air"], ["air-super", "Guard in a super jump"], ["push", "Push block"], ["cancel", "Guard cancel"], ["strike", "Hit back"]];
  const PUSH = [["push-l", "light"], ["push-m", "medium"], ["push-h", "heavy"]];
  const LESSONS = [
    { title: "What a block is", text: "Hold back when an attack arrives and you block it. Both sides freeze for a moment, then you slide back, stuck. Watch who gets to move first.", want: { button: "hp", stance: "stand", act: "crouch" } },
    { title: "High and low", text: "A low attack goes under a standing guard. Guarding crouching stops nearly everything that comes along the ground, which is why most people do that. A few attacks are high and beat it, and so does nearly everything from the air.", want: { button: "mk", stance: "crouch", act: "stand" } },
    { title: "Jumping in", text: "An attack from the air beats a low guard, so guard it standing. It holds you only as long as a light attack, but the attacker can press again on the very tick they land, while you are still stuck. Here a low kick follows, so you guard high, then low.", want: { button: "hk", stance: "jump", act: "stand", again: 1 } },
    { title: "Early or late", text: "The same jump, with the attack pressed as early as still touches. It holds just as long from the touch on, but the landing is further away, and every tick of that is taken from the attacker's head start. Compare it with Forward, late.", want: { button: "hk", stance: "early", act: "stand" } },
    { title: "Cross-ups", text: "Some jumping attacks touch from behind, after the jump has passed over you. Back is the other direction by then. Keep holding the old one and you are hit; change too early or too late and you are hit as well.", want: { button: "mk", stance: "over", act: "stay" } },
    { title: "Guarding in the air", text: "In a jump you can guard too, but only against someone who is in the air as well. Nothing done from the ground can be blocked up there, and while you block there is no push block and no guard cancel.", want: { button: "mp", stance: "stand", act: "air" } },
    { title: "Is it my turn yet?", text: "The attacker presses again as fast as they can. An empty stretch between your two blocks is a gap: you were free there and could have acted. No gap means you have to keep guarding. Switch to Hit back to see who wins when you press into it.", want: { button: "lk", stance: "crouch", act: "crouch", again: 1 } },
    { title: "Hitting back", text: "The moment you are free you press a quick kick. It is only a sure hit when the attacker is still recovering, and only when it reaches: every block pushes you away.", want: { button: "hk", stance: "stand", act: "strike" } },
    { title: "In the corner", text: "With your back to the wall you cannot slide away. The attacker slides instead, by the same distance, so you are stuck for just as long but gain no ground.", want: { button: "hp", stance: "stand", act: "crouch", corner: 1 } },
    { title: "Grabs", text: "A grab does not care about guarding, high or low. You have to not be there: jump, or hit first. That is what makes guarding risky up close.", want: { stance: "special", act: "crouch", grab: 1 } },
    { title: "Shots", text: "The attacker does not freeze with you when a shot touches, and has often recovered before it arrives. So the further away it was thrown, the better it is for them.", want: { stance: "special", act: "crouch", shot: 1 } },
    { title: "Push block", text: "Tap attack buttons one after the other right after the touch. It throws the attacker back and ends your stun early. The first two presses never work, the sixth always does. So it never comes out right away, and presses from before the touch do not count.", want: { button: "mp", stance: "stand", act: "push-h" } },
    { title: "Guard cancel", text: "Enter your character's guard cancel right after the touch, and a special move comes out in the middle of the block, often while the attacker is still stuck.", want: { button: "hp", stance: "stand", act: "cancel" } },
  ];
  /* a special that grabs or that is a shot is found by what happens: want.grab, want.shot (the attacker is never held by the freeze) */
  const when = (runs, t) => { for (const [v, n] of runs) if ((t -= n) < 1) return v; }, shot = r => r.met[0][2] === "block" && when(r.sides[0].p, r.at) !== when(r.sides[1].p, r.at);
  /* the row that shows a lesson: the attack asked for, or the first of the others that reaches */
  /* the plain guard against it, the one that works: standing against an attack from the air. rows: only needed for a special, which can be of either kind, or touch one of the two only */
  const plainly = (w, rows) => { if (!isSpecial(w)) return isJump(w) ? "stand" : "crouch";
    const of = act => rows.find(r => r.attacks === w.attacks && r.stance === w.stance && r.button === w.button && (r.corner || 0) === (w.corner || 0) && r.act === act), low = of("crouch"), high = of("stand");
    return !low || low.needs === "stand" ? high ? "stand" : "crouch" : "crouch"; };
  function find(rows, w) {
    const fits = rows.filter(r => r.attacks === w.attacks && (r.act === w.act || w.act === "push-h" && r.act === "push") && r.again === (w.again || 0) && (r.corner || 0) === (w.corner || 0) && (isJump(w) || isSpecial(w) ? r.stance === w.stance : !isJump(r) && !isSpecial(r)) && (!w.grab || r.met[0][2] === "grab") && (!w.shot || shot(r)));
    if (w.grab) return fits.find(r => r.button !== "throw") || fits[0] || null;                /* a plain throw only when there is no other */
    if (isSpecial(w)) return fits.find(r => r.button === w.button) || fits[0] || null;
    return fits.find(r => r.button === w.button && r.stance === w.stance) || fits.find(r => r.stance === w.stance && r.button[1] === w.button[1]) || fits.find(r => r.button[1] === w.button[1]) || fits[0] || null;
  }

  /* the lessons of a game, each with the place it has in LESSONS */
  const lessons = rules => LESSONS.map((l, i) => ({ ...l, i, text: rules.lessons && l.title in rules.lessons ? rules.lessons[l.title] : l.text })).filter(l => l.text !== null);
  /* names: [attacker, defender]; attack: its name; phase: name -> index; rules: Game.guards; back(row): the same attack only held back against, for comparison.
     -> { say, steps: [{ from, to, title, text }], free: [first free tick of each], length, gap, p: [[], []] } */
  function story(row, names, attack, phase, rules, plain) {
    const [A, D] = names, p = row.sides.map(s => spread(s.p)), x = row.sides.map(s => spread(s.x)), length = p[0].length, FREE = phase("free"), at = row.at, steps = [], able = v => v === FREE || v === phase("landing"), air = row.act.startsWith("air"), tight = rules.tight || 0, quick = rules.quick || 0, answers = rules.answers || {}, high = row.stance === "superspecial" ? "does a super jump " + (Math.abs(x[0][(row.go || 1) - 1] - x[0][0]) < 9 ? "straight up" : "forward") : null;
    const busy = phase("recovery"), stun = phase("block stun"), starts = v => v === phase("startup") || v === phase("active");
    const freed = (i, from) => { let k = from - 1; while (k < length && !able(p[i][k]) && !(quick && k >= from && starts(p[i][k]) && [busy, stun].includes(p[i][k - 1]))) k++; return k + 1; }, still = (i, from) => { let k = from - 1; while (p[i][k] === phase("freeze")) k++; return k - from + 1; };
    const how = row.met[0][2], add = (from, to, title, text) => steps.push({ from, to: Math.max(from, Math.min(length, to)), title, text });
    const special = isSpecial(row), all = row.met.filter(m => m[1] === "d" && (!row.cancel || m[0] < row.cancel)), final = (special ? all[all.length - 1][0] : at) + tight;      /* a special can touch again after a gap: free is after the last one */
    const free = [special ? freed(0, row.go || 1) : freed(0, at + tight), freed(1, final)], far = t => Math.abs(x[1][t - 1] - x[0][t - 1]), sooner = (a, b) => a === b ? "Both can act on the same tick." : (a < b ? A : D) + " can act " + ticks(Math.abs(a - b)) + " sooner.";
    const mine = row.met.filter(m => m[1] === "d"), once = at + tight + still(1, at + tight), second = mine.find(m => m[0] >= once), twice = mine.filter(m => m[0] < once).length, onA = row.met.find(m => m[1] === "a"), clean = !row.press && !row.cancel;
    let say;
    const go = row.go || 1, jump = isJump(row);
    if (go > 1 && air && !jump && !special) add(1, go - 1, "The jump", D + " jumps straight up and holds back. " + A + " attacks on tick " + go + ".");
    else if (go > 1) add(1, go - 1, "The jump", A + " " + (high || (JUMPS[row.stance] || JUMPS.jump)[1].replace("them", D)) + " and attacks after " + ticks(go - 1) + (air || special ? "." : row.stance === "early" ? ", the earliest that still touches." : row.stance === "over" ? ", so late that it touches from behind." : ", about as late as possible: any later and it would not touch."));
    const walked = Math.round(Math.abs(x[1][at - 1] - x[1][0])), grab = how === "grab", thrown = row.button === "throw";
    if (at > go) add(go, at - 1, "It comes", A + "'s " + attack + " " + (special ? "touches " + ticks(at - go) + " after it starts. " : "needs " + ticks(at - go) + " before it can touch. ") + D + (air ? " is in " + (row.act === "air" ? "the air" : "a super jump") + " and holds back" : row.stance === "over" ? row.act === "stay" ? " keeps holding the direction that was back when the jump began" : " holds back, and changes direction on tick " + row.turn + (row.turn < at ? ", " + ticks(at - row.turn) + " before the touch" : "") : " holds back") + (air || row.stance === "over" ? "" : row.act === "stand" || jump && row.act !== "crouch" ? "" : " and down") + (special ? (walked > 3 && !row.corner ? ", which moves them " + walked + " pixels in that time." : ".") : ", and takes the guard pose before anything has touched them."));
    const f = [still(0, at + tight), still(1, at + tight)], clock = rules.window ? " The clock for an answer is already running." : "", over2 = rules.window ? "the freeze and the clock start" : "the freeze starts";
    if (grab) {
      say = D + (thrown && rules.throws ? " holds back, but " : " guards, but ") + A + (thrown ? " grabs and throws them." : "'s " + attack + " grabs them anyway.");
      add(at, free[1] - 1, "It grabs", (thrown && rules.throws || "Guarding does nothing against a grab, high or low.") + (at - go < 3 ? " This one grabs at once, so there is no time to see it coming." : " " + D + " has " + ticks(at - go) + " to see it coming and leave.") + " It has to be avoided: jump, stay out of reach, or hit first.");
      return { say, steps, free, length, gap: null, p, window: [] };
    }
    if (how === "armour") {
      say = D + " guards " + (air ? "in the air" : row.act === "stand" ? "standing" : "low") + ", but " + A + "'s " + attack + " hits anyway. " + D + "'s armour holds.";
      add(at, Math.max(at, free[1] - 1), "The armour holds", "It takes health, but " + D + " is not stunned. Every such hit wears the armour down, and one of the next will stun.");
      return { say, steps, free, length, gap: null, p, window: [] };
    }
    if (air) {
      const over = p[1].indexOf(FREE, at) + 1 || length + 1, fell = rules.aloft ? p[1].lastIndexOf(stun) + 1 : 0;
      if (how === "hit") { say = D + " guards in the air, but " + A + "'s " + attack + " hits anyway."; add(at, over - 1, "It hits", jump || rules.aloft ? "This attack gets through a guard in the air." : "Nobody can block in the air what comes from someone standing on the ground."); }
      else { say = D + " blocks " + A + "'s " + attack + " in " + (row.act === "air" ? "the air." : "a super jump."); add(at, at + tight + Math.max(...f) - 1, "The freeze", (f[0] ? "Both hang still: " + A + " for " + ticks(f[0]) + ", " + D + " for " + ticks(f[1]) : D + " hangs still for " + ticks(f[1]) + ". " + A + " does not, because it was not their body that touched") + "." + (rules.window ? " The clock for an answer does not start in the air: no push block, no guard cancel." : ""));
        add(at + tight + f[1], (fell || over) - (fell ? 0 : 1), "Falling", D + " drops from where they were touched" + (fell ? ", and is stuck in the block for " + ticks(fell - at - tight - f[1] + 1) + ". Landing does not end it." : ".")); }
      return { say, steps, free, length, gap: null, p, window: [] };
    }
    if (row.stance === "over" && how === "hit") {
      say = D + " holds the direction that used to be back, and " + A + "'s " + attack + " hits from behind.";
      add(at, free[1] - 1, "It hits", A + " is on the other side now, so the old direction is no longer a guard.");
      return { say, steps, free, length, gap: null, p, window: [] };
    }
    if (how === "hit") {
      say = D + " guards " + (row.act === "stand" ? "standing" : "low") + ", but " + A + "'s " + attack + " hits anyway.";
      add(at, free[1] - 1, "It hits", special ? row.needs === "nothing" ? "This attack hits a high and a low guard alike. It has to be avoided." : row.needs === "unknown" ? "The other guard was never touched in the recordings, so whether it would have stopped this is not known." : "This attack has to be guarded " + (row.needs === "stand" ? "standing." : "crouching.") : jump ? "This attack comes from the air, so it has to be guarded standing." : row.act === "stand" ? "This attack is low, so it has to be guarded crouching." : "This attack is high, so it has to be guarded standing.");
      return { say, steps, free, length, gap: null, p, window: [] };
    }
    if (!f[1]) add(at, at, "The touch", "This attack freezes nobody." + (rules.window ? " The clock for an answer runs all the same." : ""));
    else add(at, at + tight + Math.max(...f) - 1, "The freeze", (f[0] ? "Both stand still: " + A + " for " + ticks(f[0]) + ", " + D + " for " + ticks(f[1]) : D + " stands still for " + ticks(f[1]) + ". " + A + " does not, because it was not their body that touched") + "." + clock + (twice > 1 && !special ? " It touches " + twice + " times in a row, and " + over2 + " over each time." : ""));
    if (rules.window) { const last = Math.min(at + rules.window, row.press ? row.press[1] : 1e9, row.cancel || 1e9), left = at + rules.window - (at + f[1] - 1);
    add(at + 1, last, "The chance to answer", "For " + ticks(rules.window) + " after the touch " + D + " can still turn the block into a push block or a guard cancel. Not at once, though: a push block needs three presses that all come after the touch, so it came out " + ticks(rules.soonest) + " after it at the earliest. " + (clean ? !f[1] ? "The answer has to be entered while " + D + " is already sliding." : (left > 0 ? "Only " + ticks(left) + " of that are left when the freeze ends" : "It is over before the freeze ends") + ", so the answer has to be entered during the freeze." : "It is used here.")); }
    if (row.press && answers.push) {
      const t = row.press[1], was = plain ? story(plain, names, attack, phase, rules).free : null, gone = Math.max(...x[0].slice(t - 1).map((v, k) => Math.abs(v - x[1][t - 1 + k]))), before = far(t);
      let until = t; while (until < length && x[0][until] !== x[0][length - 1]) until++;
      add(t, free[1] - 1, "The push", answers.push + " It begins " + ticks(t - at) + " after the touch here, and " + D + " is busy for " + ticks(free[1] - t) + " more. The two go from " + before + " to " + gone + " pixels apart.");
      say = D + " push blocks " + A + "'s " + attack + ". " + sooner(...free) + (was && was[1] < free[1] ? " It takes " + D + " " + ticks(free[1] - was[1]) + " longer than just blocking, but it ends " + gone + " pixels away." : "");
    } else if (row.press) {
      const [n, t] = row.press, k = PUSH.findIndex(q => q[0] === row.act), was = plain ? story(plain, names, attack, phase, rules).free : null, moved = Math.abs(Math.min(...x[0].slice(t - 1)) - x[0][t - 2]);
      let until = t; while (until < length && x[0][until] !== x[0][length - 1]) until++;
      add(t, Math.max(until, free[1] - 1), "The push", "The " + nth(n) + " press worked. Each new press gets its own try: " + rules.odds.map((o, i) => (o === 32 ? "the " + nth(i + 1) + " always works" : o ? "the " + nth(i + 1) + " works " + Math.round(100 * o / 32) + "% of the time" : i ? "" : "the first " + rules.odds.filter(o => !o).length + " never work")).filter(Boolean).join(", ") + ". A " + PUSH[k][1] + " press pushes the attacker " + rules.push[k] + " pixels, whatever they attacked with" + (moved < rules.push[k] - 6 ? " (here " + moved + ")" : "") + ". " +
        D + " stays where they are, and is busy for " + ticks(free[1] - t) + " more.");
      say = D + " push blocks " + A + "'s " + attack + ". " + sooner(...free) + (was && was[1] > free[1] ? " Without it " + D + " would be stuck " + ticks(was[1] - free[1]) + " longer." : "");
    } else if (row.cancel) {
      const hit = onA && onA[0] >= row.cancel, caught = !hit && p[0].slice(row.cancel).includes(phase("held"));
      add(row.cancel, hit ? onA[0] - 1 : freed(1, row.cancel) - 1, "The " + ((rules.name || {}).cancel || "Guard cancel").toLowerCase(), "It comes out " + ticks(row.cancel - at) + " after the touch, with the inputs entered at once. " + (answers.cancel || "The freeze ends for both sides."));
      const open = freed(0, at), sure = hit && open >= onA[0];      /* was the attacker still busy when it arrived? */
      if (hit) add(onA[0], freed(0, onA[0] + tight) - 1, "It connects", onA[2] === "armour" ? "It takes health, but " + A + "'s armour holds." : sure ? A + " is still in " + attack + " and cannot guard." : A + " was free " + ticks(onA[0] - open) + " before, and could have guarded or moved away.");
      const gone = freed(1, row.cancel), ready = hit || caught ? null : special ? freed(0, 1) : freed(0, at), after = row.met.find(m => m[1] === "d" && m[0] > row.cancel && m[2] !== "block");
      say = D + " cancels the block of " + A + "'s " + attack + (row.sub ? ": the partner jumps in. " : row.by ? " into " + row.by + ". " : " into a special move. ") + (hit ? onA[2] === "armour" ? "It lands, but " + A + "'s armour holds." : sure ? "It hits, and " + A + " could do nothing about it." : "It hits, but only because " + A + " just stands there." : caught ? "It grabs." : "It does not hit " + A + " here" + (!(special && after) && ready < gone ? ", who can act " + ticks(gone - ready) + " sooner." : ".")) + (special && after && !(hit && onA[0] < after[0]) ? hit && onA[0] === after[0] ? " On the same tick the attack hits " + D + "." : " The attack goes on and catches " + D + " on tick " + after[0] + "." : "");
      free[1] = gone; if (hit) free[0] = freed(0, onA[0] + tight);
    } else {
      const until = Math.min(free[1], second ? second[0] : 1e9), slid = Math.abs(x[1][until - 2] - x[1][at - 1]), stuck = at + tight + f[1], back = Math.max(0, x[0][at - 1] - Math.min(...x[0].slice(at - 1, until - 1)));
      if (stuck < until) add(stuck, until - 1, "Stuck in the block", (slid < 2 ? (row.corner ? D + " cannot slide into the wall" + (back > 5 && (!special || f[0]) ? ", so " + A + " slides back " + back + " pixels instead. " : ". ") : "") + D + " can do nothing" : D + " slides back " + slid + " pixels and can do nothing") + " for " + ticks(until - stuck) + ". More attacks now are blocked without holding anything.");
      say = D + " blocks " + A + "'s " + attack + ". " + sooner(...free);
      if (special && all.length > 1) {
        const bad = all.findIndex(m => m[2] !== "block"), gaps = []; let k = at; for (const m of all.slice(1)) { let g = 0; for (; k < m[0] - 1; k++) if (p[1][k] === FREE) g++; if (g) gaps.push([m[0], g]); }
        const good = bad < 0 ? all.length : bad; if (good > 1) say = D + " blocks " + A + "'s " + attack + ", " + (good === 2 ? "both" : "all " + good) + " touches. " + sooner(...free);
        if (good > 1) add(all[1][0], (bad < 0 ? free[1] : all[bad][0]) - 1, "Again and again", "It touches " + good + " times in all, and every touch starts the freeze" + (rules.window ? " and the clock" : "") + " over. " +
          (gaps.length ? "Before " + (gaps.length === 1 ? "the one on tick " + gaps[0][0] + " " + D + " is free for " + ticks(gaps[0][1]) : gaps.length + " of them " + D + " is free for a moment") + " and could act, or has to guard again." : D + " is never free in between."));
        if (bad > 0) { const m = all[bad]; say = D + " blocks the first " + (bad === 1 ? "touch" : bad + " touches") + " of " + A + "'s " + attack + ", but the next one " + (m[2] === "grab" ? "grabs." : "hits.");
          add(m[0], freed(1, m[0] + tight) - 1, m[2] === "grab" ? "Then it grabs" : "Then it hits", m[2] === "grab" ? "The guard does not help against this part." : row.act === "strike" ? D + " had let go of the guard to kick back, but the attack was not over." : "This one gets through the guard " + D + " holds" + (x[0][m[0] - 1] > x[1][m[0] - 1] !== x[0][0] > x[1][0] ? ": " + A + " is on the other side by now." : ".")); }
      }
    }
    let gap = null;
    if (row.again && second) {
      const swing = second[0]; gap = 0; for (let k = at; k < swing - 1; k++) if (p[1][k] === FREE) gap++;
      const own = row.act === "strike" && p[1].slice(at, swing).some(v => v === phase("startup") || v === phase("active"));
      const caught = row.act === "strike" && !own && gap > 0;
      if (own) add(free[1], swing - 1, "The race", D + " starts to kick on tick " + (p[1].indexOf(phase("startup"), at) + 1) + ". The next attack touches on tick " + swing + ".");
      else if (gap) add(free[1], swing - 1, "The gap", D + " is free for " + ticks(gap) + " before the next attack touches." + (caught ? " That is too short to kick: pressing only lets go of the guard." : ""));
      add(swing, freed(1, swing + tight) - 1, second[2] === "block" ? "Blocked again" : "Hit", second[2] === "block" ? (rules.window ? "The freeze, the slide and the clock all start over." : "The freeze and the slide start over.") + (jump ? " The kick is low, so " + D + " had to change to a low guard in time." : "") : D + " was " + (own ? "in the middle of their own kick." : "not guarding any more."));
      say = D + " blocks " + A + "'s " + attack + ", and " + A + (jump ? " lands into a low kick. " : " presses again. ") + (own ? (onA && onA[0] <= swing ? D + "'s kick " + (onA[0] === swing ? "and the attack hit at once." : "wins.") : "The next attack beats " + D + "'s kick.") :
        caught ? "The gap is only " + ticks(gap) + ", so trying to kick gets " + D + " hit." : gap ? "There is a gap of " + ticks(gap) + ": " + D + " could have acted." : "There is no gap: " + D + " has to keep guarding.");
    }
    if (row.act === "strike" && !(second && !onA)) {
      const go = p[1].indexOf(phase("startup"), special ? at : free[1] - 1) + 1, hits = p[1].indexOf(phase("active"), go) + 1;
      if (onA && onA[2] === "armour") {
        add(go, onA[0], "The kick", "It lands, but " + A + "'s armour holds: it takes health and stuns nobody.");
        say = D + " blocks " + A + "'s " + attack + " and kicks back on the first free tick. It lands, but " + A + "'s armour holds.";
      } else if (onA) {
        const sure = free[0] >= onA[0]; add(go, onA[0], "The kick", sure ? "It lands while " + A + " is still recovering, so nothing could stop it." : A + " was free " + ticks(onA[0] - free[0]) + " before it lands, and could have guarded.");
        if (!row.again || !second) say = D + " blocks " + A + "'s " + attack + " and kicks back on the first free tick. It hits, " + (sure ? "and " + A + " could do nothing about it." : "but only because " + A + " just stands there.");
        else if (onA[0] < second[0]) say = D + " blocks " + A + "'s " + attack + ", and kicks back into the next one. The kick wins.";
      } else if (go && special && row.met.some(m => m[1] === "d" && m[0] > go)) {
        const m = row.met.find(m => m[1] === "d" && m[0] > go); add(go, freed(1, m[0] + tight) - 1, "The kick", "The attack is not over: it touches again on tick " + m[0] + " and catches " + D + " in the middle of it.");
        say = D + " blocks the first part of " + A + "'s " + attack + " and kicks in the gap, but the attack is not over and catches them.";
      } else if (go) {
        add(go, freed(1, go) - 1, "The kick", "It does not reach: the two are " + (hits ? far(hits) : far(go)) + " pixels apart.");
        say = D + " blocks " + A + "'s " + attack + " and kicks back on the first free tick, but is too far away.";
      }
    }
    const end = Math.max(...free); if (clean && !row.again && row.act !== "strike" || row.press) add(Math.min(...free), end, "Free again", A + " can act on tick " + free[0] + ", " + D + " on tick " + free[1] + ". " + sooner(...free) + (p[0].includes(phase("landing")) ? " " + A + " can attack or guard from there on, but not walk until tick " + (p[0].lastIndexOf(phase("landing")) + 2) + "." : ""));
    return { say, steps, free, length, gap, p, window: !rules.window ? [] : mine.filter(m => m[2] === "block" && (!row.press || m[0] < row.press[1])).map(m => [m[0] + 1, Math.min((mine.find(q => q[0] > m[0]) || [1e9])[0], m[0] + rules.window, freed(1, m[0]) - 1, length, row.press ? row.press[1] : 1e9, row.cancel && m[0] === at ? row.cancel : 1e9)]) };
  }
  return { ANSWERS, lessons, JUMPS, isJump, isSpecial, PUSH, LESSONS, plainly, find, story, spread };
})();
if (typeof module !== "undefined") module.exports = Guarding;

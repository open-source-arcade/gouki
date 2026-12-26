"use strict";
/* Which of two performances touches the other first. No page and no game in here, so tests/test_compare.py can score the
   very code the page runs against matchups played in the emulator.

   A side: { ch: a character's data, run: one of its performances or null for standing still, still: the frame it stands in,
             x, y: where it starts (y grows down, 0 = the ground), start: the tick its move begins on, right: it faces right }
   Some moves go by the screen: they fly to its edge (run.edge) or bounce around inside it (the third part of a thing). For those
   pair() works the camera out tick by tick and replaces the recorded path. How the camera moves is data: Game.screen.
   Data faces left as stored, so a side that faces right is mirrored. Positions and boxes: cps2/viewer/__init__.py. */
const Matchup = (() => {
  const spots = path => path.flatMap(p => Array(p[4]).fill(p));
  let edge = 0;                                                            /* boxes that only touch count, or not (Game.screen.strict) */
  /* a super stops the other side for a while: run.stops = [[its first tick, ticks], ...] */
  const solo = q => q.solo || (q.run && q.run.phases || []).flatMap(([p, n]) => Array(n).fill(p));       /* what its move does tick by tick while nothing touches it */
  function halt(s) {
    const left = s.map(q => (q.run && q.run.stops || []).map(x => x.slice()));                 /* one that is itself held on the way there comes later */
    for (;;) {
      const next = [0, 1].filter(i => left[i].length).sort((i, j) => s[i].start + left[i][0][0] - s[j].start - left[j][0][0])[0]; if (next === undefined) return s;
      const [at, n] = left[next].shift(), o = s[1 - next], T = s[next].start + at - 1, k = T - o.start; if (!o.run) continue;
      if (k <= 0) { o.start += n; continue; }
      (o.halted ||= []).push([T, n]);
      const hold = (path, k) => k >= 1 && k < path.length ? [...path.slice(0, k), ...Array(n).fill(path[k - 1]), ...path.slice(k)] : path;
      o.solo = hold(solo(o), k); o.body = hold(o.body, k); o.things = o.things.map(([begins, path]) => k + 1 - begins < 1 ? [begins + n, path] : [begins, hold(path, k + 1 - begins)]);
      for (const x of left[1 - next]) if (x[0] > k) x[0] += n;
    }
  }
  const start = side => { const q = ready(side); q.whole = q.body.length; q.base = q.body.length ? q.body[0][1] : 0; if (q.run && q.run.arc) jump(q); return q; };
  /* a move that follows a jump, begun at another height on the way up: the rest of that jump, and a landing that comes earlier or later */
  function jump(q) {
    const [at, high] = q.run.arc, up = -q.y, old = q.body, k = up === high[at] ? at : up > Math.max(...high) ? high.indexOf(Math.max(...high)) : high.findIndex(h => h >= up);
    const lands = high.length - 2 - k, landed = high.length - 2 - at, step = landed > 1 ? old[1][0] - old[0][0] : 0;      /* the index of the tick it lands on, now and as recorded */
    const across = n => n < landed ? old[n][0] : old[landed - 1][0] + step * (n - landed + 1), by = lands === landed ? 0 : across(lands) - old[landed][0];
    q.body = [...Array(lands).keys()].map(n => [across(n), -high[k + 1 + n], ...old[Math.min(n, landed - 1)].slice(2)]).concat(old.slice(landed).map(p => [p[0] + by, ...p.slice(1)]));
    q.base = -up;
  }
  /* a move that was frozen is behind its recording: the index in it of the n-th tick since it began */
  const moved = (q, n) => (q.held || []).slice().reverse().reduce((n, [k, m]) => n > k ? Math.max(k, n - m) : n, n);
  const hot = (q, p) => !!p && q.ch.boxes[p[3]].some(b => b[0] === "attack");
  /* side q stays n ticks more on what it does on tick t. A frame can be loose: it runs on while the freeze counts, or for one tick. -> the ticks it really stays */
  function freeze(q, t, n) {
    const kind = k => ((q.run && q.run.loose || []).find(l => moved(q, k) + 1 >= l[0] && moved(q, k) + 1 <= l[1]) || [])[2];
    let k = t - q.start; if (k >= 0) { if (kind(k) === 0) while (kind(k) === 0 && n > 0) { k++; n--; } else if (kind(k) === 1) n--; }
    const stay = l => k < l.length ? [...l.slice(0, k + 1), ...Array(n).fill(l[k]), ...l.slice(k + 1)] : l;
    (q.frozen ||= []).push([k + q.start, n]); if (!q.run || k < 0) return n;
    q.solo = stay(solo(q)); q.body = stay(q.body); q.things = q.things.map(([begins, path]) => [begins - 1 > k ? begins + n : begins, path]); (q.held ||= []).push([k, n]); return n;
  }
  /* side o blocks in the air on tick d.tick (screen.air): it stands still, then it is pushed away and falls, stuck for a while, and lands. After a jump
     of the kind that can do anything again (leap.again) it is free before it lands */
  function parried(o, d, way, screen) {
    const w = screen.air, l = o.run.leap, k = d.tick - o.start, p = o.body[k], m = Math.min(4, k), up = (o.body[k - m][1] - p[1]) / m - l.fall * (m - 1) / 2, face = (o.right ? -1 : 1) * way;
    const push = Math.min(l.back, screen.slide.most, screen.slide.least + Math.min(15, Math.max(0, d.push + (d.thing ? 0 : screen.slide.lighter[o.ch.weight - d.weight + 7])))), look = [...l.guard, 1, 0, p[6] || 0];
    const body = Array(d.freeze).fill([p[0], p[1], ...look]), phase = Array(d.freeze).fill(w.phases[0]), fall = [p[0], p[2], p[3], 1, 0, p[6] || 0];
    o.slides = Object.fromEntries(Object.entries(o.slides || {}).filter(([t]) => t <= d.tick));
    let v = d.down !== undefined ? Math.min(0, d.down) / 16 : up > 0 ? -up / 16 : 0, y = p[1] - .5, far = 0, n = 0;
    while (y < 0 && n < 400) {
      v += v < 0 && l.steer ? l.steer[6] / 256 : l.fall; y += v; far += push; const stuck = n++ <= w.ticks;
      if (n <= w.ticks) o.slides[d.tick + d.freeze + n] = Math.floor(way * push * n) - Math.floor(way * push * (n - 1));      /* the second half of the push goes to the other side when this one is at the edge */
      body.push([p[0] + face * far, Math.min(0, Math.ceil(y)), ...(stuck ? look : [fall[1], fall[2], ...look.slice(2)])]); phase.push(w.phases[stuck ? 1 : l.again ? 4 : 2]);
    }
    phase.push(w.phases[3]); o.solo = [...solo(o).slice(0, k), ...phase]; o.body = [...o.body.slice(0, k + 1), ...body];
    o.guarded = d.tick + d.freeze + w.ticks + 1; o.frees = l.again ? Math.min(o.guarded, o.start + o.body.length) : o.start + o.body.length;
  }
  /* a hit an armour took, one of going()'s: both stand still, the attack that hit is spent, and the one who was hit slides back */
  function took(s, d, screen) {
    const q = s[d.by], o = s[1 - d.by], k = d.tick - q.start, way = d.way || (q.right ? 1 : -1), w = screen.slide;
    let speed = Math.min(15, Math.max(0, d.push + w.lighter[o.ch.weight - q.ch.weight + 7])) + w.least; const own = q.body[k] && q.body[k - 1] ? (q.body[k - 1][0] - q.body[k][0]) * (q.right ? 1 : -1) * way : 0;
    if (own > -1) speed = Math.min(w.most, speed + own);
    if (d.thing) { (q.spent ||= []).push(d.thing); if (rule(q, d.thing).as === "once") (q.gone ||= [])[d.thing - 1] = d.tick + d.freeze; }
    else {
      let m = k + 1; while (m < q.body.length && !(hot(q, q.body[m]) && !hot(q, q.body[m - 1])) && !(q.run.wears || []).some(r => !r[4] && r[0] === moved(q, m) + 1)) m++;
      const n0 = moved(q, k) + 1, seen = ((q.run.after || {})[d.air ? "block" : "hit"] || []).slice().sort((a, b) => (a[0] !== n0) - (b[0] !== n0)).find(e => e[0] === n0 || e[2].filter(p => p[0] === e[2][0][0]).length > 1), l = seen ? seen[2] : [], next = l.findIndex((p, n) => n && p[0] === l[0][0]);      /* one swing can hit twice: as often as it did when it was measured */
      const old = moved(q, k), m0 = moved(q, m), stays = freeze(q, d.tick, d.freeze);
      q.again = Math.min(m0, next > 0 ? old + l.slice(0, next).reduce((n, p) => n + p[1], 0) - stays : 1e9);
    }
    if (o.stopped === undefined) { o.stopped = d.tick; (d.edits || []).forEach(e => edit(o, e)); } if (d.air) return parried(o, { ...d, weight: q.ch.weight }, way, screen);
    freeze(o, d.tick, d.freeze + d.longer); o.slides = Object.fromEntries(Object.entries(o.slides || {}).filter(([t]) => t <= d.tick));
    for (let n = 1, far = 0; n <= w.ticks; n++) { const was = far; speed -= w.slow; if (speed <= 0) break; far += speed; o.slides[d.tick + d.freeze + d.longer + n] = Math.floor(way * far) - Math.floor(way * was); }
  }
  /* both sides, ready for at(). screen: the game's, or nothing: every path stays as recorded. from: the camera on the tick
     before the first move, { x: its left side, y, at: the tick it was seen on when that is a later one }, or nothing: centred on the two. from.walls: the two ends of the stage, or nothing: it never ends. .screened: a path depended on it */
  const TURNS = 4;                          /* fitted to the matchups in tests/test_compare.py: 3 is too few, 5 is as good */
  function pair(a, b, screen, from, done) {
    const s = halt([start(a), start(b)]), floor = screen && screen.floor;
    for (const d of done || []) took(s, d, screen);
    if (!screen || !s.some(q => q.run)) return s;
    s.forEach(q => { q.pushed = []; });
    const ahead = q => q.right ? 1 : -1, first = Math.min(...s.filter(q => q.run).map(q => q.start)), flights = [];
    const walls = from && from.walls, inside = x => walls ? Math.max(walls[0], Math.min(walls[1] - screen.width, x)) : x;
    let cam = from && from.x !== undefined ? { x: from.x, y: from.y } : { x: inside(Math.round((a.x + b.x) / 2) - screen.width / 2), y: 0 }, was = cam;
    for (const q of s) if (q.run) {
      q.body = q.body.map(p => p.slice()); q.recorded = spots(q.run.path); q.off = 0;
      q.run.things.forEach(([begins, , roam], i) => {
        if (!roam) return;
        const path = q.things[i][1] = q.things[i][1].slice(0, roam.at + 1), p = path[roam.at], tick = q.start + begins - 1 + roam.at;
        flights.push({ q, path, roam, tick, x: q.x + ahead(q) * p[0] * -1, y: floor - (q.y + p[1] - q.base), vx: roam.speed[0] * ahead(q), vy: roam.speed[1], left: roam.ticks, next: 0, turn: null, flip: 0 });
      });
    }
    let end = Math.max(...s.map(q => q.start + Math.max(q.body.length, ...q.things.map(([f, p]) => f + p.length))), ...flights.map(f => f.tick + f.roam.ticks + 100));
    for (let t = first; t <= end; t++) {
      for (const [i, q] of s.entries()) if (t === q.start && t >= first + TURNS && q.run && q.y === 0 && q.body[0][1] === 0) {      /* on the ground everybody turns to the other one, so whoever was jumped over begins the other way round, unless that was in the last ticks */
        const gone = at(s[1 - i], t - TURNS)[0].x - at(q, t - TURNS)[0].x; if (gone * ahead(q) >= 0) continue;
        q.right = !q.right; for (const f of flights) if (f.q === q) { f.x = 2 * q.x - f.x; f.vx = -f.vx; }
      }
      for (const q of s) if (t === q.start && q.run && q.run.crosses) { end += cross(q, cam, screen); s.screened = true; }
      for (const q of s) {
        const n = t - q.start; if (!q.run || !q.body[n]) continue;
        if (q.away) steer(q, s[q === s[0] ? 1 : 0], t, n);
        const e = q.run.edge, p = q.body[n], way = ahead(q);
        if (!e || n < e[0]) {                                              /* nobody leaves the screen: its edge stops a move, and the rest of it goes on from there */
          const x = q.x - way * (p[0] + q.off) + shift(q, t - 1), kept = holds(q, t).includes(0) ? x : Math.max(cam.x + screen.body, Math.min(cam.x + screen.width - screen.body, x));
          if (kept !== x) { q.off += (x - kept) * way; s.screened = true; if (q.run.swings) drop(q, n); }
          p[0] += q.off;
          q.run.things.forEach(([begins, , roam], i) => { if (q.off && !roam && begins === n + 1) q.things[i][1] = q.things[i][1].map(o => [o[0] + q.off, ...o.slice(1)]); });
          continue;
        }
        s.screened = true;
        const X = x => q.x - ahead(q) * x, back = q.right ? cam.x : cam.x + screen.width, stop = back + ahead(q) * screen.body;
        if (n > e[1]) { p[0] += q.body[e[1]][0] - q.recorded[e[1]][0]; continue; }
        if (n === e[0]) { q.at = X(q.body[Math.max(0, n - 1)][0]); q.speed = ((q.right ? was.x : was.x + screen.width) - q.at) / e[2]; q.seen = was.x; }
        q.at += q.speed + cam.x - q.seen; q.seen = cam.x;
        if ((q.at - stop) * ahead(q) < 0) q.at = stop;
        p[0] = (q.x - Math.floor(q.at)) * ahead(q);
      }
      press(s, t, cam, screen);
      for (const f of flights) if (t > f.tick) fly(f, cam, floor);
      for (const q of s) if (q.run && q.run.goes) for (const o of at(q, t).slice(1)) if (q.run.goes[o.thing - 1] && (o.x < cam.x - screen.beyond || o.x > cam.x + screen.width + screen.beyond)) (q.gone ||= [])[o.thing - 1] = t;
      (s.cams ||= [])[t - first] = cam; s.from = first; was = cam; if (!from || !(from.at > t)) cam = follow(cam, s.map(q => at(q, t)[0]), screen, Math.min(screen.step[0], ...s.flatMap(q => holds(q, t))), walls);
    }
    if (flights.length) s.screened = true;
    return s;
  }
  const threatens = (q, t) => !!q.run && (q.run.threat || []).some(([a, b, k]) => { const n = k ? t - q.start + 1 - q.things[k - 1][0] : t - q.start < 0 ? -1 : moved(q, t - q.start); return n >= a && n <= b && (!k || at(q, t).some(o => o.thing === k)); });
  /* side q holds away from the other one all through its super jump. run.leap.steer: 0 speed across as it leaves the ground, 1 what that gains a tick, 2 what holding
     away adds, 3 the most, 4 the ticks before that counts, 5 speed down, 6 gravity on the way up and 7 down, 8 the fastest fall, 9 what holding forward adds, which
     is away for somebody who got past the other one. The recorded body has nothing held, so only the difference goes on top. While anything of the other side's
     threatens (run.threat) it is in its guard pose: nothing is added to the speed, there is no fastest fall, and taking the pose is a tick further in the jump.
     What that does to the ticks of its body is kept in q.edits, for the time after a contact */
  function edit(q, [n, cut, low]) {
    if (cut) { q.solo = solo(q).slice(); q.body = q.body.slice(); q.body.splice(n, cut); q.solo.splice(n, cut); }
    if (low) { q.body = q.body.slice(); q.body[n] = q.body[n].slice(); q.body[n][1] += low; }
  }
  function steer(q, other, t, n) {
    const l = q.run.leap && q.run.leap.steer, drift = q.run.leap && q.run.leap.drift || 0; if (!l && !drift || t > (q.stopped ?? 1e9) || (q.halted || []).some(([a, m]) => t >= a && t < a + m)) return;
    const up = q.up ??= q.body.findIndex((p, k) => k > 3 && p[1] < 0); if (n < up || q.landed) return;
    if (!l) {                                                       /* a plain jump is steered by whoever has a drift of their own, run.leap.drift */
      if (n > up && q.body[n][1] < 0 && !threatens(other, t)) q.off += drift / 256 * (Math.sign(at(other, t - 1)[0].x - at(q, t - 1)[0].x) === (q.right ? -1 : 1) ? -1 : 1);
      return;
    }
    if (n === up) { q.across = [l[0], l[0], 0]; q.down = [l[5], l[5], 0]; q.aloft = 0; }
    const ahead = q.right ? 1 : -1, pose = threatens(other, t) && n > up, most = v => Math.max(-l[3], Math.min(l[3], v)), v = q.across, w = q.down, was = Math.round(v[2] / 256);
    const side = Math.sign(at(other, t - 1)[0].x - at(q, t - 1)[0].x) || ahead, change = e => { if (q.stopped === undefined) { edit(q, e); (q.edits ||= []).push(e); } };
    const go = () => {
      v[0] = most(v[0] + l[1]); v[1] = most(v[1] + l[1] + (pose || q.aloft < l[4] ? 0 : side === ahead ? l[2] : l[9])); v[2] += v[1] - v[0] - (pose ? 0 : side === ahead ? drift : -drift); q.aloft++;
      const g = w[0] >= 0 ? l[7] : l[6]; w[0] = Math.min(l[8], w[0] + g); w[1] = pose ? w[1] + g : Math.min(l[8], w[1] + g); w[2] += w[1] - w[0];
    };
    go(); if (pose && !q.posed && q.body.length > n + 2) { change([n, 1, 0]); go(); }
    q.posed = pose; (q.fell ||= [])[t] = w[1] / 256; q.off -= Math.round(v[2] / 256) - was;
    const low = Math.round(w[2] / 256); if (!low || q.body[n][1] >= 0 || q.stopped !== undefined) return;
    if (q.body[n][1] + low < 0) return change([n, 0, low]);
    const lands = q.body.findIndex((p, k) => k > n && p[1] >= 0); if (lands > n) change([n, lands - n, 0]);      /* down before the recording is */
    q.landed = true;
  }
  /* bodies that overlap are pushed apart [ROM 0x01926A]: half the overlap each, or all of it for the one in the air when the other
     stands. pushed: [tick] -> how far the other side has moved this one sideways since the start */
  const shift = (q, t) => { const w = q.pushed; if (!w || !w.length) return 0; const n = Math.min(t - w.from, w.length - 1); return n < 0 ? 0 : w[n]; };
  function press(s, t, cam, k) {
    const was = s.map(q => { const w = q.pushed; if (!w.length) w.from = t; const v = w.length ? w[w.length - 1] : 0; w.push(v); return v; });
    s.forEach((q, i) => {                                                  /* at the edge of the screen the other one slides, the other way */
      const by = q.slides && q.slides[t]; if (!by) return; const x = at(q, t)[0].x, k2 = by < 0 ? x <= cam.x + k.body : x >= cam.x + k.width - k.body, j = k2 ? 1 - i : i;
      was[j] += k2 ? -by : by; s[j].pushed[s[j].pushed.length - 1] = was[j];
    });
    const o = s.map(q => at(q, t)[0]), [a, b] = s.map((q, i) => boxes(q, o[i], "push")[0]); if (!a || !b) return;
    const deep = a[2] + b[2] - Math.abs(a[0] - b[0]); if (k.push) return part(s, was, o, a, b, deep, cam, k); if (deep <= 0 || Math.abs(a[1] - b[1]) >= a[3] + b[3]) return;
    const up = o.map(p => p.y < 0), share = up[0] === up[1] ? [.5, .5] : up[0] ? [1, 0] : [0, 1];
    const left = share[0] === .5 ? (o[0].x === o[1].x ? b[0] >= a[0] : o[0].x < o[1].x) : b[0] >= a[0];                  /* the even case goes by the positions, the other by the boxes */
    const by = share.map((h, i) => deep * h * (left === !i ? -1 : 1));
    const held = s.map((q, i) => holds(q, t).includes(0) ? 0 : o[i].x <= cam.x + k.body ? 1 : o[i].x >= cam.x + k.width - k.body ? -1 : 0);       /* who is at the edge of the screen gives no way: the other one takes it all, away from there */
    if (held[0] || held[1]) { const i = held[0] && !(held[1] && (up[0] || !up[1])) ? 1 : 0; by[i] = deep * held[1 - i]; by[1 - i] = 0; }
    s.forEach((q, i) => { q.pushed[q.pushed.length - 1] = was[i] + by[i]; });
  }
  /* the other rule (screen.push): half each whoever is in the air, k.push[0] pixels a tick at most. Who is at the edge of
     the screen gives no way, and the other one k.push[1] at most, unless both are in the air */
  function part(s, was, o, a, b, deep, cam, k) {
    if (deep <= 0 || Math.abs(a[1] - b[1]) > a[3] + b[3]) return;
    const both = o[0].y < 0 && o[1].y < 0, far = o.map(p => p.x <= cam.x + k.body ? 1 : p.x >= cam.x + k.width - k.body ? -1 : 0), i = both ? -1 : far.findIndex(f => f);
    const all = Math.min(deep, k.push[0]), half = all + 1 >> 1, left = k.odd ? all >> 1 : half, by = (k.odd ? o[0].x >= o[1].x : a[0] > b[0]) ? [left, -half] : [-left, half];      /* screen.odd: the odd pixel goes to the second side, and who is where goes by the positions */
    if (i >= 0) { by[i] = 0; by[1 - i] = far[i] * Math.min(deep, k.push[1]); }
    s.forEach((q, i) => { q.pushed[q.pushed.length - 1] = was[i] + by[i]; });
  }
  const holds = (q, t) => (q.run && q.run.camera || []).filter(c => t - q.start >= c[0] && t - q.start <= c[1] + (q.longer || 0)).map(c => c[2]);      /* a move can slow or stop the camera */
  function follow(cam, who, k, most, walls) {
    if (k.ease) {                                                          /* a part of the way each tick, once somebody leaves the middle (screen.ease) */
      const lo = Math.min(...who.map(p => p.x)) - cam.x, hi = Math.max(...who.map(p => p.x)) - cam.x, [shift, up] = k.ease;
      const d = lo > k.hold[0] ? Math.max(0, hi - k.hold[1]) : hi > k.hold[1] ? ((lo + hi) >> 1) - k.centre : lo - k.hold[0], x = cam.x + (d > 0 ? d + up >> shift : d >> shift);
      return { x: walls ? Math.max(walls[0], Math.min(walls[1] - k.width, x)) : x, y: cam.y };
    }
    const l = Math.min(...who.map(p => p.x)) - k.body, r = Math.max(...who.map(p => p.x)) + k.body, high = k.floor - Math.min(...who.map(p => p.y));
    const want = r - l >= k.centre ? ((l + r) >> 1) - k.width / 2 - cam.x : r - cam.x > k.hold[1] ? r - cam.x - k.hold[1] : Math.min(0, l - cam.x - k.hold[0]);
    const step = (d, most) => Math.max(-most, Math.min(most, d));
    const x = cam.x + step(want, most);
    return { x: walls ? Math.max(walls[0], Math.min(walls[1] - k.width, x)) : x, y: Math.max(0, Math.min(k.top, cam.y + step(high - k.above - cam.y, k.step[1]))) };
  }
  /* a swing that the edge of the screen ends at path index n: one more step of it, then down to the ground, and the landing as recorded */
  function drop(q, n) {
    const w = q.run.swings, last = q.body[n + 1]; if (q.dropped || n < w.from || n >= w.to || !last) return;
    q.dropped = true; const fall = [last], x = q.body[n][0], floor = q.body[w.land][1];
    for (let v = w.drop, y = last[1] + v; y < floor; v += w.drop, y += v) fall.push([x, Math.ceil(y), ...last.slice(2)]);
    q.body = [...q.body.slice(0, n + 1), ...fall.map(p => [x, ...p.slice(1)]), ...q.body.slice(w.land).map(p => [x, ...p.slice(1)])];
    q.things = q.things.map(([begins, path]) => [begins, path.slice(0, Math.max(0, n + 2 - begins + 1))]);
  }
  /* a flight across the whole screen, laid out anew from where the screen is: it takes more or fewer ticks than in the recording, which this returns */
  function cross(q, cam, screen) {
    const c = q.run.crosses, way = q.right ? 1 : -1, x0 = q.x + shift(q, q.start - 1), old = q.body, at = p => (x0 - p) * way, step = ((q.right ? cam.x + c.inside : cam.x + screen.width - c.inside) - x0) / c.ticks;
    const body = old.slice(0, c.back), put = (x, p) => body.push([at(Math.floor(x)), ...p.slice(1)]); let x = x0;
    for (let k = c.back; k < c.pause; k++) put(x += step, old[k]);
    x += c.speed * way; for (let k = c.pause; k < c.go; k++) put(x, old[k]);
    for (let k = c.go; x - cam.x <= screen.width + c.beyond && x - cam.x >= -c.beyond; k++) put(x += c.speed * way, old[Math.min(k, c.stop)]);
    q.longer = body.length - 1 - c.stop; const by = body[body.length - 1][0] - old[c.stop][0];
    q.body = body.concat(old.slice(c.stop + 1).map(p => [p[0] + by, ...p.slice(1)])); return Math.max(0, q.longer);
  }
  /* one tick of a thing that bounces around the screen */
  function fly(f, cam, floor) {
    const w = f.roam, whole = Math.floor, bound = (v, [lo, hi]) => v > 0 ? hi : lo;
    const put = (x, y, look) => f.path.push([(f.q.x - x) * (f.q.right ? 1 : -1), floor - whole(y) - f.q.y + f.q.base, look[0], look[1], 1, 0, f.flip]);
    const across = () => { f.x += f.vx; const at = whole(f.x) - cam.x, [lo, hi] = w.across;
      if (f.vx > 0 ? at < lo : at > hi) f.x = cam.x + (f.vx > 0 ? lo : hi);
      else if ((f.vx > 0 ? at >= hi : at <= lo) && f.left >= 0) { f.turn = { look: w.side, n: 0, x: bound(f.vx, w.across), dx: Math.sign(f.vx), y: whole(f.y) - cam.y, dy: 0 }; f.vx = -f.vx; } };
    const upward = () => { f.y += f.vy; const at = whole(f.y) - cam.y, [lo, hi] = w.up;
      if (f.vy > 0 ? at < lo : at > hi) f.y = cam.y + (f.vy > 0 ? lo : hi);
      else if ((f.vy > 0 ? at >= hi : at <= lo) && f.left >= 0) { f.turn = { look: w.top, n: 0, y: bound(f.vy, w.up), dy: Math.sign(f.vy), x: whole(f.x) - cam.x, dx: 0 }; f.vy = -f.vy; } };
    f.left--;
    if (f.turn && f.turn.n === f.turn.look.length) {                       /* the turn is over: it stands where it turned for a tick */
      const { x, y, dx } = f.turn, old = f.turn; f.turn = null; f.next = 0;
      if (dx) { f.flip ^= 1; upward(); } else across();
      f.turn = f.turn && f.turn !== old ? f.turn : null; f.x = cam.x + x + f.x - whole(f.x); f.y = cam.y + y + f.y - whole(f.y);
    } else if (f.turn) {
      const g = f.turn, [out, ...look] = g.look[g.n++]; f.x = cam.x + g.x + g.dx * out + f.x - whole(f.x); f.y = cam.y + g.y + g.dy * out + f.y - whole(f.y); put(whole(f.x), f.y, look); return;
    } else { across(); upward(); }
    if (f.turn) put(whole(f.x), f.y, f.turn.look[f.turn.n++].slice(1)); else put(whole(f.x), f.y, w.fly[1 - f.next++ % 2]);
  }
  const further = (path, by) => {                                          /* a thing that left the screen flies on: pair() ends it where this screen does */
    if (by) for (let n = path.length - 1, p = path[(path.length = n) - 1]; Math.abs(p[0]) < 800 && by[0];) { const look = path[n - 8]; p = [p[0] + by[0], p[1] + by[1], ...look.slice(2)]; path.push(p); n++; }
    return path;
  };
  function ready(side) {
    const r = side.run, body = r ? spots(r.path) : [], idle = side.still;
    return Object.assign({}, side, { body, things: r ? r.things.map(([begins, path], i) => [begins, further(spots(path), r.goes && r.goes[i])]) : [], idle: [0, 0, idle[0], idle[2], 1, 0] });
  }
  /* from the middle of side i to the nearest edge of the other one's hurt boxes on tick t. Infinity: it has none, and the game keeps an older answer */
  const reach = (s, i, t) => { const a = at(s[i], t)[0], o = s[1 - i], b = at(o, t)[0], way = Math.sign(b.x - a.x) || (s[i].right ? 1 : -1); return Math.min(...boxes(o, b, "hurt").map(h => (h[0] - a.x) * way - h[2])); };
  /* would the game use this version of side i's move at the distance of tick t? null: not known. An edge beyond the middle is not close: the game has no numbers below 0 there */
  function comes(s, i, t) {
    const q = s[i].run, d = q.body ? reach(s, i, t) : Math.abs(at(s[1 - i], t)[0].x - at(s[i], t)[0].x), n = d < 0 ? 65536 + d : d;
    return d === Infinity ? null : n >= q.apart[0] && (q.apart[1] === 9999 || n <= q.apart[1]);
  }
  /* where a side's body and things are on tick t: [{ x, y, list, set, safe, thing }] , body first */
  function at(s, t) {                      /* base: the height its recording began at, so another start height moves the whole path */
    const n = t - s.start, dir = s.right ? -1 : 1, end = s.body[s.body.length - 1];
    const by = s.pushed ? Math.floor(shift(s, t)) : 0;
    const put = (p, thing) => ({ x: s.x + dir * p[0] + (thing ? Math.floor(shift(s, s.start + s.things[thing - 1][0] - 1)) : by), y: thing ? s.y + p[1] - s.base : Math.min(s.y + p[1] - s.base, 0), list: p[2], set: p[3], safe: !thing && !!p[5], held: p[5] === 3, thing, right: s.right !== !!p[6], turned: !!p[8] });
    const wait = (x, y) => ({ x: s.x + dir * x + by, y, list: s.idle[2], set: s.idle[3], safe: false, thing: 0, right: s.right, waiting: true });
    const out = [s.body[n] ? put(s.body[n], 0) : n < 0 || !end ? wait(0, s.y) : wait(end[0], 0)];
    s.things.forEach(([first, path], i) => { const q = path[n + 1 - first]; if (q && !(s.gone && t >= s.gone[i])) out.push(Object.assign(put(q, i + 1), { fresh: !!(q[5] || q[7]) })); });
    return out;
  }
  const rule = (s, thing) => s.run && s.run.meets && s.run.meets[thing - 1] || {};
  const boxes = (s, o, role) => s.ch.boxes[o.set].filter(b => b[0] === role).map(b => [o.x + (o.right ? -b[1] : b[1]), o.y + b[2], b[3], b[4]]);
  const meet = (a, b) => Math.abs(a[0] - b[0]) <= a[2] + b[2] - edge && Math.abs(a[1] - b[1]) <= a[3] + b[3] - edge;
  const any = (as, bs) => { for (const a of as) for (const b of bs) if (meet(a, b)) return [a, b]; return null; };
  /* two things meet: their first hurt boxes, or (screen.strict) an attack box of one and a hurt box of the other */
  const touch = (s, p, q) => edge ? any(boxes(s[0], p, "attack"), boxes(s[1], q, "hurt")) || any(boxes(s[0], p, "hurt"), boxes(s[1], q, "attack")) : any(boxes(s[0], p, "hurt").slice(0, 1), boxes(s[1], q, "hurt").slice(0, 1));
  const strikes = s => [s.body, ...s.things.map(t => t[1])].some(path => path.some(p => s.ch.boxes[p[3]].some(b => b[0] === "attack")));
  /* What two things do that meet on tick t: Performance.meets says what each is. i, j: the sides, p, q: the things as at() gives them */
  function meeting(s, t, i, j, p, q, out) {
    const a = rule(s[i], p.thing), b = rule(s[j], q.thing), age = (i, o) => t - s[i].start + 1 - s[i].things[o.thing - 1][0], old = (i, o) => age(i, o) - (rule(s[i], o.thing).clock || 0);
    const flies = r => r.as === "push" || r.as === "trade" || r.as === "once", note = (what, by, lost) => { if (!out.met.some(m => m.what === what && m.by === by)) out.met.push({ what, by, lost, tick: t }); out.clash ??= t; };
    const path = (i, o) => { const q = s[i], k = o.thing - 1; if (!(q.moved ||= []).includes(k)) { q.moved.push(k); q.things[k] = [q.things[k][0], q.things[k][1].slice()]; if (q.gone) delete q.gone[k]; } return q.things[k][1]; };
    const vanish = (i, o, when) => { path(i, o); (s[i].gone ||= [])[o.thing - 1] = when; };
    const halt = (i, o) => { const w = path(i, o), n = age(i, o); w.splice(n + 1, 0, ...Array(rule(s[i], o.thing).still || 0).fill(w[n])); };
    const slide = (i, o, by) => { const w = path(i, o), d = s[i].right ? -by : by; for (let n = age(i, o); n < w.length; n++) w[n] = [w[n][0] + d, ...w[n].slice(1)]; };
    const loses = (a.power || 0) - (b.power || 0) || old(j, q) - old(i, p);                       /* below 0: p does, above 0: q does; the weaker, then the older */
    for (const [me, it, mine, its, x, y] of [[i, j, p, q, a, b], [j, i, q, p, b, a]]) {
      if (!flies(y)) continue;
      if (x.as === "eraser") { if (!y.lasting && (x.power || 0) >= (y.power || 0)) { vanish(it, its, t); note("erase", me, [it]); } return; }
      if (x.as === "swallow") { if (!y.kept) { vanish(it, its, t); note("swallow", me, [it]); } return; }
      if (x.as === "wall") { vanish(it, its, t + 1); halt(me, mine); note("break", me, [it]); return; }
      if (x.as === "mirror") {                                             /* it starts over where it is, the other way round and at the speed of whoever sent it back */
        if (y.fixed) return;
        if (!y.turn) out.doubts.push("projectiles");
        const w = path(it, its), n = age(it, its), own = w.map(e => e), speed = y.power || !y.turn ? own[1][0] - own[0][0] : y.turn[x.power ? 2 : x.level || 0], still = own[n];
        w.length = n; w.push([...still.slice(0, 7), 1]); halt(me, mine);
        for (let k = 0; k < y.still; k++) w.push([...still.slice(0, 7), 1, 1]);
        for (let k = 0; k < own.length && Math.abs(k * speed) < 800; k++) w.push([still[0] - speed * k, still[1], own[k][2], own[k][3], 1, 0, own[k][6] ? 0 : 1, k ? 0 : 1, 1]);
        note("turn", me, [it]); return;
      }
    }
    if (!flies(a) || !flies(b)) return;
    if (a.as === "push" && b.as === "push") {
      for (const [k, o, stops] of [[i, p, loses <= 0], [j, q, loses >= 0]]) if (stops) {      /* it stands, and speeds up again by half a pixel a tick unless they still touch */
        const w = path(k, o), n = age(k, o), full = (s[k].full ||= {})[o.thing] ??= Math.abs((w[n + 2] || w[n])[0] - (w[n + 1] || w[n])[0]);
        for (let m = n + 1, gone = 0, v = 0; m < w.length; m++) { w[m] = [w[n][0] - (s[k].right ? Math.floor(gone + v) : Math.ceil(gone + v)), ...w[m].slice(1)]; gone += v; v = Math.min(full, v + .5); }
      }
      const [x, y] = [boxes(s[i], p, "hurt")[0], boxes(s[j], q, "hurt")[0]], half = x[2] + y[2] - Math.abs(x[0] - y[0]) >> 1;
      slide(i, p, p.x >= q.x ? half : -half); slide(j, q, p.x >= q.x ? -half : half); note("push", loses < 0 ? j : loses > 0 ? i : null, []); return;
    }
    if (a.unsure || b.unsure) out.doubts.includes("super") || out.doubts.push("super");
    const ends = [a.as === "once" || loses <= 0, b.as === "once" || loses >= 0];
    [[i, p], [j, q]].forEach(([k, o], n) => { if (ends[n]) vanish(k, o, t + 1); halt(k, o); });
    note("break", ends[0] ? ends[1] ? null : j : i, [i, j].filter((k, n) => ends[n]));
  }
  /* a grab of side i on tick t: the box that touches the other's push box, or null. The first side acts before the second does */
  function grab(s, i, t, now) {
    const run = s[i].run, n = t - s[i].start + 1, j = 1 - i; if (!run || !run.grabs) return null;
    for (const g of run.grabs) if (n >= g.at && n < g.at + g.ticks) {
      const who = i ? now[1 - i][0] : at(s[j], t - 1)[0], me = now[i][0], w = s[i];
      if (who.held || who.y < 0 && !g.air || !boxes(s[j], who, "hurt").length) continue;
      const from = "aims" in g ? { x: who.x, y: me.y, right: me.right } : g.from ? { x: w.x + (w.right ? -1 : 1) * g.from[0], y: w.y + g.from[1] - w.base, right: me.right } : me, b = g.box;
      const m = any([[from.x + (from.right ? -b[0] : b[0]), from.y + b[1], b[2], b[3]]], boxes(s[j], who, "push")); if (m) return { thing: 0, boxes: m, grab: true, sure: g.aims !== null && (!g.aims || at(s[j], s[i].start)[0].x === who.x) };
    }
    return null;
  }
  /* -> { winner: "first", "second", "both" or "none", tick, doubts: why this does not settle it:
          "grab" where it grabs is not known, "unseen" nobody knows what that move does, "varies" where that one goes depends on the opponent or on chance, "super" a projectile meets that of a super, "reach" this version needs the other one closer,
          "projectiles" one is sent back in a way not known, "waiting" someone was touched in the air before their move began,
          hits: [first side hits second, second hits first] { thing, boxes, grab, own: it was hit by its own thing, sent back },
          push: first tick the bodies press on each other, clash: first tick two projectiles meet, met: [{ what, by: the side that wins, lost: the sides whose thing ends, tick }],
          begin and last: the ticks looked at }; tick null = never */
  function first(a, b, screen, from, done = []) {
    edge = screen && screen.strict ? 1 : 0;
    const s = pair(a, b, screen, from, done), over = done.length ? done[done.length - 1].tick : -1e9, ends = () => Math.max(...s.map(q => q.start + Math.max(q.body.length, ...q.things.map(([f, p]) => f - 1 + p.length))), ...s.flatMap(q => (q.frozen || []).map(([t, n]) => t + n)), 1);
    const begin = Math.min(...s.filter(q => q.run).map(q => q.start), 1), out = { tick: null, winner: "none", doubts: [], hits: [null, null], push: null, clash: null, met: [], begin, last: ends(), sides: s, done };
    const there = (i, o) => !(s[i].gone && t >= s[i].gone[o.thing - 1]); let t = begin;
    for (; t <= out.last; t++) {
      for (const q of s) for (const k of q.moved || []) if (s.cams) {      /* one that met something leaves the screen on another tick than pair() found */
        const o = at(q, t).find(o => o.thing === k + 1), cam = s.cams[Math.min(Math.max(t - s.from, 0), s.cams.length - 1)]; if (o && (o.x < cam.x - screen.beyond || o.x > cam.x + screen.width + screen.beyond)) q.gone = Object.assign(q.gone || [], { [k]: t });
      }
      let now = s.map(q => at(q, t));
      if (out.push === null && any(boxes(s[0], now[0][0], "push"), boxes(s[1], now[1][0], "push"))) out.push = t;
      const free = o => o.thing && !o.fresh && !o.turned;
      for (const p of now[0].filter(free)) for (const q of now[1].filter(free)) if (there(0, p) && there(1, q) && touch(s, p, q)) meeting(s, t, 0, 1, p, q, out);
      if (out.clash !== null) { now = s.map(q => at(q, t)); out.last = ends(); }
      if (t <= over) continue;
      for (const i of [0, 1]) { const g = grab(s, i, t, now); if (g) { out.hits[i] = g; if (!g.sure) out.doubts.push("grab"); break; } }
      if (!out.hits[0] && !out.hits[1]) [[0, 1], [1, 0]].forEach(([i, j]) => {
        if (now[j][0].safe) return;
        for (const [k, o] of [...now[i].map(o => [i, o]), ...now[j].map(o => [j, o])]) {
          if (k === i && (o.thing ? (s[i].spent || []).includes(o.thing) : moved(s[i], t - s[i].start) < (s[i].again || 0))) continue;
          if (o.fresh || o.turned === (k === i) || k === j && !o.turned) continue;
          const m = any(boxes(s[k], o, "attack"), boxes(s[j], now[j][0], "hurt")); if (m) { if (now[j][0].waiting && now[j][0].y < 0) out.doubts.push("waiting"); out.hits[i] = { thing: o.thing, boxes: m, own: k === j }; break; }
        }
      });
      if (out.hits[0] || out.hits[1]) { out.tick = t; break; }
    }
    if (out.tick !== null) out.winner = !out.hits[1] ? "first" : !out.hits[0] ? "second" : "both";
    if (s.some(q => q.run && q.run.unseen)) out.doubts.push("unseen");
    if (s.some(q => q.run && q.run.varies && (out.tick === null || out.tick >= q.start))) out.doubts.push("varies");
    s.forEach((q, i) => { if (q.run && q.run.touched && q.run.grabs && !(out.hits[i] && out.hits[i].grab) && (out.tick === null || out.tick >= q.start - 1 + q.run.grabs[0].at)) out.doubts.push("reach"); });
    return out;
  }
  /* the last hit data of its move that side i has touched with, as in run.wears, or nothing */
  const force = (r, i) => { const q = r.sides[i], h = r.hits[i], k = moved(q, r.tick - q.start) + 1, all = !q.run || h.own ? [] : (q.run.wears || []).filter(w => w[4] === (h.thing ? 1 : 0)); return all.filter(w => w[0] <= k).pop() || all[0]; };
  /* can side i, in the air, block what touches it (screen.air)? null: it is not in the air, or the game has no such thing. Otherwise why not, or why: null:
     "grab", "busy" (in a move of its own), "dash", "early" (only just off the ground), "spent" (it blocked before in this jump), "crossed" (the
     other one gets past it on that very tick), "unknown". maybe: a projectile touches as it appears, and gets through now and then: there was nothing to guard against before */
  function parry(r, i, screen) {
    const h = r.hits[1 - i]; if (!screen || !screen.air || r.tick === null || !h || r.hits[i] || at(r.sides[i], r.tick)[0].y >= 0) return null;
    const s = r.sides[i], q = r.sides[1 - i], n = r.tick - s.start, l = s.run && s.run.leap, no = why => ({ why }), side = t => Math.sign(at(q, t)[0].x - at(s, t)[0].x);
    if (h.grab || q.run.grips) return no("grab");
    if (!l || n < 1) return no("busy");
    if (l.dash !== undefined && n >= l.dash && !s.guarded) return no("dash");
    let maybe = false; if (s.guarded) { if (r.tick >= s.guarded && !l.again) return no("spent"); } else {
      if (!l.again && n < s.body.findIndex(p => p[1] < 0) + screen.air.early) return no("early");
      if (h.thing && !h.own) { const f = q.things[h.thing - 1], age = r.tick - q.start + 1 - f[0]; const k = f[1].findIndex(p => !(p[5] || p[7])); maybe = age <= k && k < 2 && !hot(q, q.body[r.tick - q.start - 1]); }
    }
    if (!h.thing && side(r.tick) && side(r.tick - 1) && side(r.tick) !== side(r.tick - 1)) return no("crossed");
    const w = force(r, 1 - i); return w ? { why: null, maybe, freeze: w[3], push: w[5] } : no("unknown");
  }
  /* what both do after the first contact, as it was measured: { by: the side that touches, own and other: [[phase, ticks], ...] from that
     tick on, from: the distance it was measured at }, or { why: "nothing" of this can follow, it is "early" (the other one is in the air),
     "armour": which hit goes through it depends on more than is known, held: an armour takes the hits up to this one, 0 = all of them,
     "height", "busy" (they cannot guard in their own move), or simply "unknown": nobody recorded this contact on this tick of the move } */
  /* a projectile that did the very same thing at every distance it was measured at (three or more), while its owner just finished the move: so it does at the others */
  function steady(run, how, tick) {
    const l = (run.after || {})[how] || [], sum = l => l.reduce((n, p) => n + p[1], 0), rest = t => Math.max(0, sum(run.phases) - t + 1), same = JSON.stringify((l[0] || [])[3]);
    if (new Set(l.map(e => e[0])).size < 3 || l.some(e => JSON.stringify(e[3]) !== same || sum(e[2]) !== rest(e[0]))) return null;
    let skip = tick - 1; const own = [];
    for (const [p, n] of run.phases) { if (n > skip) own.push([p, n - Math.max(0, skip)]); skip -= n; }
    return [tick, [], own, l[0][3]];
  }
  /* the armour of side i on the tick it is hit, or null: { holds: does it hold this hit (null = the armour damage of the hit is not known), breaks: which hit of
     the same move goes through it, as [at the earliest, at the latest], counted from 1, freeze: the ticks one hit freezes both, longer: so many more for the one with the armour, more: how often it
     attacks again after this } */
  function armour(r, i) {
    const h = r.hits[1 - i], s = r.sides[i], q = r.sides[1 - i], n = moved(s, r.tick - s.start); if (!h || h.grab) return null;
    const [limit, longer] = (s.run && s.run.armour && n >= 0 && r.tick - s.start < solo(s).length ? s.run.armour : s.ch.armour && (s.ch.armour[2] || at(s, r.tick)[0].y >= 0 && !(s.run && s.run.bare || []).includes(n + 1)) ? s.ch.armour : null) || []; if (!limit) return null;
    const k = moved(q, r.tick - q.start) + 1, all = h.own || !q.run ? [] : (q.run.wears || []).filter(w => w[4] === (h.thing ? 1 : 0)), now = all.filter(w => w[0] <= k).pop() || all[0]; if (!now) return { holds: null };
    const mine = (r.done || []).filter(d => d.by === 1 - i), sum = mine.reduce((n, d, k) => (k && d.tick - mine[k - 1].tick > mine[k - 1].freeze + longer + 50 ? 0 : n) + d.damage, 0), before = mine.length && r.tick - mine[mine.length - 1].tick <= mine[mine.length - 1].freeze + longer + 50 ? sum : 0;
    const next = q.run.wears.filter(w => w[1] > k).map(w => w[2]).concat(now[2]), when = by => before + now[2] >= limit ? 1 : by ? 1 + Math.ceil((limit - before - now[2]) / by) : Infinity;
    const more = q.body.filter((p, m) => m > r.tick - q.start && hot(q, p) && !hot(q, q.body[m - 1])).length + q.things.filter(([begins]) => begins > k).length;
    return { holds: before + now[2] < limit, damage: now[2], sum: before + now[2], limit, push: now[5], breaks: [when(Math.max(...next)), when(Math.min(...next))], freeze: now[3], longer, more };
  }
  /* what the one with the armour does from the contact on, when somebody without one does `other` then: its own move goes on between the freezes, until
     a hit goes through (hits: which one, 0 = none does). A phase of null is being free. null: which ones land is not known */
  function through(r, i, guard, other) {
    const s = r.sides[i], l = other.flatMap(([p, n]) => Array(n).fill(p)), n = r.tick - s.start, mine = n < 0 ? [] : solo(s).slice(n + 1), out = [], last = l.lastIndexOf(l[0]);
    let hits = 0, run = 0, frozen = 0;
    for (let t = 0; t <= last || frozen; t++) {
      if (t > last || l[t] !== l[0]) run = 0; else if (run++ % guard.freeze === 0) {
        if (++hits >= guard.breaks[0]) return hits >= guard.breaks[1] ? { list: out.concat(l.slice(t)), hits } : null;
        frozen = guard.freeze + (frozen ? 0 : guard.longer);
      }
      out.push(frozen ? l[0] : mine.length ? mine.shift() : null); if (frozen) frozen--;
    }
    return hits <= guard.more ? null : { list: out.concat(mine), hits: 0 };       /* who was measured got knocked out of the way of the rest, this one stands in it */
  }
  function aftermath(r, blocks) {
    if (r.tick === null || r.doubts.length || r.hits[0] && r.hits[1] || r.hits.some(h => h && h.own)) return { why: "nothing" };
    const by = r.hits[0] ? 0 : 1, q = r.sides[by], o = r.sides[1 - by], how = r.hits[by].grab ? "grab" : blocks ? "block" : "hit", x = s => at(s, q.start - 1)[0].x;
    if (at(o, r.tick)[0].y < 0) return { why: "early" };
    if (how === "block" && o.run && r.tick >= o.start && r.tick < o.start + o.body.length - 1) return { why: "busy" };
    if (q.run.where === "air" && Math.abs((q.run.arc ? q.run.arc[1][q.run.arc[0]] : -q.run.path[0][1]) + q.y) > 2) return { why: "height" };
    const seen = ((q.run.after || {})[how] || []).filter(e => e[0] === moved(q, r.tick - q.start) + 1).flatMap(e => e[1].map(d => [Math.abs(d - Math.abs(x(o) - x(q))), d, e])).sort((a, b) => a[0] - b[0])[0];
    const flown = seen || !r.hits[by].thing ? null : steady(q.run, how, moved(q, r.tick - q.start) + 1), found = seen ? seen[2] : flown;
    if (!found) return { why: "unknown" };
    let other = found[3].map(([p, n]) => [p, (o.ch.lasts || {})[p] ?? n]); const guard = how === "hit" ? armour(r, 1 - by) : null, held = guard && guard.holds !== false ? guard.holds && through(r, 1 - by, guard, other) : undefined;
    if (held === null && !r.open) return { by, how, own: found[2], other: [], from: seen ? seen[1] : null };
    if (held === null) return { why: "armour" };
    if (held) other = held.list.map(p => [p, 1]);
    return { by, how, own: found[2], other, ...(held ? { held: held.hits } : {}), from: seen ? seen[1] : null, mid: !!o.run && r.tick >= o.start && r.tick < o.start + o.body.length - 1 };
  }
  /* every contact until one stuns somebody: first()'s answers, one after the other. A hit that an armour takes stops both for a moment, and then both go on.
     The same for hits that are blocked in the air, when the one who is hit blocks. The last one has no tick when nothing touches after that. open: it is not known how it goes on from here */
  function going(a, b, screen, from, blocks) {
    if (blocks) [a, b] = [a, b].map(q => ({ ...q, away: true }));
    const steps = [first(a, b, screen, from)];
    while (steps.length < 12) {
      const r = steps[steps.length - 1], by = r.hits[0] ? 0 : 1, h = r.hits[by]; if (r.tick === null || r.doubts.length || !h || h.own || r.hits[1 - by] || !screen || !screen.slide) break;
      const air = blocks ? parry(r, 1 - by, screen) : null, g = blocks ? air && !air.why ? { ...air, longer: 0, damage: 0 } : null : armour(r, 1 - by), q = r.sides[by], o = r.sides[1 - by]; if (!g || !blocks && !g.holds) break;
      if (air) r.air = air;
      if (h.thing && rule(q, h.thing).unsure || r.sides.some(s => s.run && (s.run.stops || []).some(x => s.start + x[0] - 1 > r.tick)) || o.run && o.start > r.tick && o.start <= r.tick + g.freeze + g.longer) { r.open = true; break; }
      steps.push(first(a, b, screen, from, [...r.done, { by, tick: r.tick, thing: h.thing, freeze: g.freeze, longer: g.longer, damage: g.damage, push: g.push, air: !!air, edits: (o.edits || []).filter(e => e[0] <= r.tick - o.start), down: o.fell && o.fell[r.tick], way: Math.sign(at(o, r.tick)[0].x - at(q, r.tick)[0].x) }]));
    }
    return steps;
  }
  /* the first tick on which each side is free, when nothing touches after the hits that an armour took (steps: going()'s): for the attacker as it was
     measured after one hit, otherwise by the rules. null: a side lands from a jump, and when it can act then was not measured */
  function free(steps) {
    const r = steps[steps.length - 1], out = r.sides.map(q => q.frees ?? Math.max(q.start + (q.run ? solo(q).length : 0), ...(q.frozen || []).map(([t, n]) => t + n))), a = steps.length === 2 ? aftermath(steps[0], false) : { why: "more" };
    if (!a.why) out[a.by] = steps[0].tick + a.own.reduce((n, p) => n + p[1], 0);
    return r.sides.some((q, i) => q.run && q.run.where === "air" && !(i === a.by && !a.why)) ? null : out;
  }
  /* what each side does on every tick from r.begin on, as indexes into the game's phases (free = the last one): until the contact from the
     recorded move, from then on from aftermath(). frozen: the index for standing still after a hit that an armour took */
  function strip(r, after, free, frozen) {
    const long = list => list.flatMap(([p, n]) => Array(n).fill(p ?? free)), stop = r.tick ?? r.last;
    return r.sides.map((q, i) => {
      const mine = solo(q), out = [], grew = q.run && !q.solo ? q.body.length - q.whole : 0;
      for (let t = r.begin; t < stop + (r.tick === null ? 1 : 0); t++) { const n = t - q.start; if ((q.frozen || []).some(([a, m]) => t >= a && t < a + m)) out.push(frozen); else out.push(n < 0 || n >= mine.length + grew ? free : mine[Math.min(n, mine.length - 1)]); }
      return r.tick === null || after.why ? out : out.concat(long(i === after.by ? after.own : after.other));
    });
  }
  return { first, going, free, at, aftermath, strip, armour, parry, reach, comes };
})();
if (typeof module !== "undefined") module.exports = Matchup;

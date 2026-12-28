/* Ticks and frames. A game counts ticks; at a faster game speed some ticks are worked out and never drawn, so one frame then holds two of them.
   A speed: { name, of: ticks in one round of its pattern, skip: [places in the round that are never drawn] }. Which place a move starts on is luck: `from`.
   Ticks here are counted from 0 = the first of what is shown. This file must never learn which game it is for. */
"use strict";
const Speeds = (() => {
  const mod = (a, n) => ((a % n) + n) % n, hidden = (s, from, k) => s.skip.includes(mod(from + k, s.of));
  /* what a player starts begins on the first tick of a frame, because the buttons are read once a frame: the tick before was drawn */
  const starts = s => [...Array(s.of).keys()].filter(p => !s.skip.includes(mod(p - 1, s.of)));
  const count = (s, from, a, b) => { let n = 0; for (let k = a; k < b; k++) if (!hidden(s, from, k)) n++; return n; };      /* frames that ticks a up to b (not b) end in */
  const range = (s, a, b) => { const l = starts(s).map(p => count(s, p, a, b)); return [Math.min(...l), Math.max(...l)]; };
  const frame = (s, from, k) => count(s, from, 0, k) + 1;                /* the frame, from 1, that tick k is part of */
  const rate = s => s.of / (s.of - s.skip.length);
  /* the next tick to show when playing: never drawn ones are passed over, except the last */
  const next = (s, from, k, end) => { while (k < end && hidden(s, from, k)) k++; return k; };
  /* the same, in words. about: { touch: tick or null, what: "hit", free: [tick, tick] or null, names, active: [[side, first, after the last], ...], total } */
  function say(s, from, about) {
    const frames = ([a, b]) => a === b ? a + (a === 1 ? " frame" : " frames") : a + " to " + b + " frames", ticks = n => n + (n === 1 ? " tick" : " ticks"), out = [];
    const here = (n, r) => r[0] === r[1] ? frames(r) : n + (n === 1 ? " frame" : " frames") + " here, " + r[0] + " to " + r[1] + " depending on luck";
    if (!s.skip.length) return ["Every tick is drawn at this speed, so ticks and frames are the same."];
    out.push("At this speed " + (s.of - s.skip.length) + " frames hold " + s.of + " ticks. The striped ticks happen, but are never drawn. The skipping goes on all the time, whatever anybody does, so which ticks of a move it takes is luck: + and \u2212 show the other " + (starts(s).length - 1) + " moments the move could have begun at.");
    if (about.touch !== null && about.touch !== undefined) { const t = about.touch;
      out.push("The " + about.what + " comes after " + ticks(t) + ": " + here(count(s, from, 0, t), range(s, 0, t)) + "." + (hidden(s, from, t) ? " It falls on a tick that is never drawn: what you see first is the tick after it." : "")); }
    if (about.free && about.free[0] !== about.free[1]) { const [a, b] = [...about.free].sort((x, y) => x - y), r = range(s, a, b);
      out.push(about.names[about.free[0] < about.free[1] ? 0 : 1] + "'s " + ticks(b - a) + " of head start are " + here(count(s, from, a, b), r) + "." + (r[0] === 0 ? " When they are 0, the other side can press on the same frame." : "")); }
    for (const [side, a, b] of about.active || []) { const n = count(s, from, a, b), r = range(s, a, b);
      if (!n) out.push(about.names[side] + "'s attack is out for " + ticks(b - a) + ", and none of it is drawn here."); else if (r[0] === 0) out.push(about.names[side] + "'s attack is out for only " + ticks(b - a) + ". Begun at another moment, it would never be seen."); }
    if (!about.touch && about.total) out.push("All of it is " + ticks(about.total) + ": " + here(count(s, from, 0, about.total), range(s, 0, about.total)) + ".");
    return out;
  }
  return { hidden, starts, count, range, frame, rate, next, say };
})();
if (typeof module !== "undefined") module.exports = Speeds;

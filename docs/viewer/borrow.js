/* Colours borrowed from any character of any game for any other. A colour set is a few lines of 16 x "RGB" hex; entry 0 is see-through.
   Every game keeps skin, hair and cloth in an order of its own, so a plain copy shuffles light and dark. fit() cuts each line into ramps
   (neighbours that go steadily from dark to light in one hue), hands every ramp of the wearer one of the lender's, and keeps each colour
   at its own place between the dark and the light end. copy() takes the lines as they are: right when both store the same character.
   No game or character names here either. tests/test_borrow.py checks this file. */
"use strict";
const Borrow = (() => {
  const parse = h => Array.from({ length: 16 }, (_, i) => [0, 1, 2].map(j => parseInt(h[i * 3 + j], 16) * 17));
  const light = c => 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2];
  const digit = v => Math.max(0, Math.min(15, Math.round(v / 17))).toString(16).toUpperCase();
  function hue(c) {                                                        /* [degrees, how colourful 0..1, how bright 0..1] */
    const hi = Math.max(...c), lo = Math.min(...c), d = hi - lo; if (!d) return [0, 0, hi / 255];
    const h = hi === c[0] ? (c[1] - c[2]) / d : hi === c[1] ? 2 + (c[2] - c[0]) / d : 4 + (c[0] - c[1]) / d;
    return [(h * 60 + 360) % 360, d / hi, hi / 255];
  }
  function ramps(line) {                                                   /* lists of entries, each dark to light; the longest first */
    const out = []; let now = [1], way = 0;
    for (let i = 2; i < 16; i++) {
      const a = line[i - 1], b = line[i], step = light(b) - light(a), [ha, sa, va] = hue(a), [hb, sb, vb] = hue(b), apart = Math.abs((ha - hb + 540) % 360 - 180);
      const turns = way && Math.abs(step) > 6 && Math.sign(step) !== way, other = sa > .25 && sb > .25 && va > .2 && vb > .2 && apart > 50;
      if (turns || other || Math.abs(step) > 110) { out.push(now); now = [i]; way = 0; } else { now.push(i); if (Math.abs(step) > 6) way = Math.sign(step); }
    }
    out.push(now);
    return out.map(r => r.sort((p, q) => light(line[p]) - light(line[q]) || p - q)).sort((p, q) => q.length - p.length || p[0] - q[0]);
  }
  function fitLine(own, theirs) {
    const mine = ramps(own), all = ramps(theirs), lent = all.filter(r => r.length > 1), from = lent.length ? lent : all, out = ["000"];
    mine.forEach((r, n) => { const t = from[n % from.length]; r.forEach((i, k) => {
      const at = (r.length > 1 ? k / (r.length - 1) : light(own[i]) / 255) * (t.length - 1), a = theirs[t[Math.floor(at)]], b = theirs[t[Math.ceil(at)]];
      out[i] = a.map((v, j) => digit(v + (b[j] - v) * (at % 1))).join("");
    }); });
    return out.join("");
  }
  /* own = {line: hex}, theirs = [hex]; a lender with fewer lines lends them again */
  const each = (own, theirs, make) => Object.fromEntries(Object.keys(own).sort((a, b) => a - b).map((n, k) => [n, make(own[n], theirs[k % theirs.length])]));
  const fit = (own, theirs) => each(own, theirs, (a, b) => fitLine(parse(a), parse(b)));
  const copy = (own, theirs) => each(own, theirs, (_, b) => b);

  const NAMES = [[15, "red"], [42, "orange"], [68, "yellow"], [165, "green"], [198, "cyan"], [255, "blue"], [290, "purple"], [340, "pink"], [361, "red"]];
  function words(lines) {                                                  /* the colours somebody would call this set by, from its first two lines */
    const n = {}; let all = 0;
    for (const h of lines.slice(0, 2)) for (const c of parse(h).slice(1)) {
      const [deg, sat, val] = hue(c); if (val < .2) continue; all++;
      const w = sat < .18 ? (val > .8 ? "white" : "grey") : NAMES.find(x => deg < x[0])[1], name = w === "orange" && val < .7 ? "brown" : w; n[name] = (n[name] || 0) + 1;
    }
    return Object.keys(n).filter(w => n[w] >= 3 && n[w] / all >= .12).sort((a, b) => n[b] - n[a]);
  }
  /* the file's [game, title, [[character, name, [[number, label, lines]]]]] as a flat list, each with what it can be found by */
  const list = file => file.flatMap(([game, title, who]) => who.flatMap(([id, name, sets]) => sets.map(([n, label, lines]) => {
    const w = words(lines); return { key: [game, id, n].join("/"), title, name, label, lines, words: w, find: [name, title, label, ...w].join(" ").toLowerCase() };
  })));
  const search = (all, q) => { const t = q.toLowerCase().replace("gray", "grey").split(/\s+/).filter(Boolean); return all.filter(p => t.every(w => p.find.includes(w))); };
  return { fit, copy, ramps, parse, light, words, list, search };
})();
if (typeof module !== "undefined") module.exports = Borrow;

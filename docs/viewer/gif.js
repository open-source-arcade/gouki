"use strict";
/* A small animated GIF writer. gifBytes({ width, height, colours, frames }) -> Uint8Array
   colours: up to 255 [r, g, b]; pixel value 0 = transparent, n = colours[n - 1]
   frames:  [{ pixels: Uint8Array(width * height), delay }], delay in hundredths of a second. Repeats for ever. */
function gifBytes({ width, height, colours, frames }) {
  const out = [], word = n => out.push(n & 255, n >> 8 & 255), text = s => { for (const c of s) out.push(c.charCodeAt(0)); };
  let bits = 2; while (1 << bits < colours.length + 1) bits++;
  if (bits > 8) throw new Error("more than 255 colours");
  text("GIF89a"); word(width); word(height); out.push(0x80 | bits - 1, 0, 0);
  for (let i = 0; i < 1 << bits; i++) out.push(...(i && colours[i - 1] || [0, 0, 0]));
  out.push(0x21, 0xFF, 11); text("NETSCAPE2.0"); out.push(3, 1, 0, 0, 0);
  for (const f of frames) {
    out.push(0x21, 0xF9, 4, 2 << 2 | 1); word(f.delay); out.push(0, 0);      /* clear to transparent after each frame */
    out.push(0x2C, 0, 0, 0, 0); word(width); word(height); out.push(0, bits);
    const clear = 1 << bits, data = []; let size = bits + 1, next = clear + 2, dict = new Map(), hold = 0, held = 0;
    const put = code => { hold |= code << held; held += size; while (held >= 8) { data.push(hold & 255); hold >>>= 8; held -= 8; } };
    put(clear);
    let run = f.pixels[0];
    for (let i = 1; i < f.pixels.length; i++) {
      const key = run << 8 | f.pixels[i], known = dict.get(key);
      if (known !== undefined) { run = known; continue; }
      put(run);
      if (next === 4096) { put(clear); dict = new Map(); size = bits + 1; next = clear + 2; }
      else { if (next === 1 << size) size++; dict.set(key, next++); }
      run = f.pixels[i];
    }
    put(run); put(clear + 1); if (held) data.push(hold & 255);
    for (let i = 0; i < data.length; i += 255) { const part = data.slice(i, i + 255); out.push(part.length); for (const b of part) out.push(b); }
    out.push(0);
  }
  out.push(0x3B);
  return new Uint8Array(out);
}
if (typeof module !== "undefined") module.exports = gifBytes;

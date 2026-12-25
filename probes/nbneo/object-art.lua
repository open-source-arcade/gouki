-- object-art.lua -- WHICH TILES, GRAPHICS PAGE AND COLOURS THE GAME DRAWS EVERY LOOSE OBJECT WITH (vsavj). Loaded by special-travel.lua when PROBE_ART=1.
--
-- Run: as special-travel.lua's PROBE_CLASH=guard (its header has the whole command), with PROBE_ART=1; tools/vsav_object_art.py runs it for every character and reads it.
-- Hooked on the writes of a sprite, 16-bit registers d0-d3 = x, y | page, tile, attribute, a6 = the object, its animation record at +0x1C [ROM: list format 0 from
-- 0x01AFC6, format 2 from 0x01B234; format 10 = 0x01B7CC, an rts: it draws nothing]. The two fighters are left out. Output, one line for each animation record drawn:
--   art <record> <type>.<kind> <mode +0x0E> <line +0x0F> <page> <tile>/<attribute>,... <line>=<30 bytes hex>+...,...
-- the pieces of the first drawing, and up to 5 samples of the colours of each line, from palette RAM at the 1st, 2nd, 4th, 8th and 16th drawing. Then `art done <records>`.
-- PASS: `art done` with some hundred records for a character.
local W, V = nb.mem.view('work', 'uint8_t*'), nb.mem.view('video', 'uint8_t*')
local WRITES = { 0x1B020, 0x1B05C, 0x1B0B4, 0x1B0F6, 0x1B146, 0x1B188, 0x1B1DE, 0x1B226, 0x1B290, 0x1B2BE, 0x1B2FC, 0x1B360, 0x1B3A2, 0x1B3F4, 0x1B454, 0x1B496, 0x1B4E8, 0x1B558, 0x1B5AA, 0x1B60C,
  0x1B844, 0x1B87A }
local SAMPLE = { [1] = true, [2] = true, [4] = true, [8] = true, [16] = true }
local seen, order, hooks = {}, {}, {}
local function colours(line)
  local t, o = {}, 0xC000 + 32 * line
  for k = 0, 14 do t[#t + 1] = ('%02X%02X'):format(nb.mem.u8(V, o + 2 * k), nb.mem.u8(V, o + 2 * k + 1)) end
  return table.concat(t)
end
for _, pc in ipairs(WRITES) do hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, fr)
  if fr ~= nb.dbg.FRAME_PLAYER then return end
  local r = nb.dbg.regs(fr); if not r then return end
  local o = tonumber(r.a[6]) % 0x10000; if o == 0x8400 or o == 0x8800 then return end
  local rec, first = nb.mem.u32(W, o + 0x1C) % 0x1000000, tonumber(r.d[5]) % 0x10000
  local s = seen[rec]
  if not s then s = { n = 0, p = {}, c = {}, at = o, last = 0x10000, type = nb.mem.u8(W, o + 2), kind = nb.mem.u8(W, o + 3), mode = nb.mem.u8(W, o + 0x0E), line = nb.mem.u8(W, o + 0x0F), page = nb.mem.u16(W, o + 0x18) }; seen[rec] = s; order[#order + 1] = rec end
  if first >= s.last then s.n = s.n + 1 elseif s.n == 0 then s.n = 1 end      -- d5 counts the pieces down: not lower than before = drawn again
  s.last = first
  local attr = tonumber(r.d[3]) % 0x10000
  if s.n == 1 then s.p[#s.p + 1] = ('%04X/%02X'):format(tonumber(r.d[2]) % 0x10000, attr % 0x100) end
  if SAMPLE[s.n] then
    local line = attr % 32; local c = s.c[line] or {}; s.c[line] = c
    if c.at ~= s.n then c.at = s.n; c[#c + 1] = colours(line) end
  end
end) end
return function(say)
  for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
  for _, rec in ipairs(order) do
    local s, c = seen[rec], {}
    for line, t in pairs(s.c) do local u, got = {}, {}; for _, h in ipairs(t) do if not got[h] then got[h] = true; u[#u + 1] = h end end; c[#c + 1] = line .. '=' .. table.concat(u, '+') end
    table.sort(c)
    say(('art %06X %02X.%02X %02X %02X %04X %s %s'):format(rec, s.type, s.kind, s.mode, s.line, s.page, table.concat(s.p, ','), table.concat(c, ',')))
  end
  say('art done ' .. #order)
end

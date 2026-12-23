-- piece-colours.lua -- WHICH GRAPHICS PAGE AND WHICH COLOURS EVERY SPRITE PIECE IS DRAWN WITH (VSAV).
-- Run by tools/vsav_piece_colours.py, which feeds it attract mode, forced stages and character fixtures.
--
-- Hooked on every write of a header-0x0002 piece [ROM]: the 12 `movem.w d0-d3,(a2)` of the handler 0x01B234, which draws
-- the fighters, and the loops that draw the other object lists (0x01B7CE and what follows it: stage objects, screens).
-- a0 is just past the piece. WORDS sites: d1 = y word, d2 = tile, d3 = attribute; LONGS: d0 = x:y, d1 = tile:attribute.
-- Tile base = y word bits 13-14 << 3, plus what the loop added to the piece's tile (0x3800 in some) -- so it is the number
-- to add to the ROM's tile number. A write whose added amount is not one of those two is not a piece and is dropped.
-- Output: L <piece address> <tile base> <writes> then up to 4 x <30 bytes hex: that line's 15 colours when sampled>
-- (samples are taken at the 1st, 8th, 40th and 200th write, so a fade-in is outvoted), then DONE <pieces>.
-- PROBE_FRAMES, PROBE_RANDOM=1 (press random buttons), PROBE_SEED; PROBE_STAGE / PROBE_FROM / PROBE_AFTER / PROBE_ID as
-- in stage-force.lua (optional). PROBE_WEAK=<offset> keeps the 16-bit health at that work-RAM offset (and the word after
-- it) at 1 or less, so matches end and the win, versus and next-opponent screens are drawn.
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n') end
local band, bxor = bit.band, bit.bxor
local WORDS = {0x1B290, 0x1B2BE, 0x1B2FC, 0x1B360, 0x1B3A2, 0x1B3F4, 0x1B454, 0x1B496, 0x1B4E8, 0x1B558, 0x1B5AA, 0x1B60C, 0x1B7BE, 0x1BAFC, 0x1BD96}
local LONGS = {0x1B69C, 0x1B8BE, 0x1B8FC, 0x1B956, 0x1BA12, 0x1BB3C, 0x1BB66}
local ADDED = {[0] = true, [0x3800] = true}
local SAMPLE = {[1] = true, [8] = true, [40] = true, [200] = true}
local PALETTE = 0xC000
local FRAMES, RANDOM = tonumber(os.getenv('PROBE_FRAMES')), os.getenv('PROBE_RANDOM') == '1'
local STAGE, FROM, ID = tonumber(os.getenv('PROBE_STAGE') or ''), tonumber(os.getenv('PROBE_FROM') or '0'), tonumber(os.getenv('PROBE_ID') or '0')
local WEAK = tonumber(os.getenv('PROBE_WEAK') or '')
math.randomseed(tonumber(os.getenv('PROBE_SEED') or '1'))
nb.task(function()
  local ok, err = pcall(function()
    local W, V = nb.mem.view('work', 'uint8_t*'), nb.mem.view('video', 'uint8_t*')
    local ROM = nb.mem.view('prog_data', 'uint8_t*')
    local seen, order, hooks, now = {}, {}, {}, 0
    local function watch(pc, long)
      hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, fr)
        if fr ~= nb.dbg.FRAME_PLAYER then return end
        local r = nb.dbg.regs(fr)
        local p = band(tonumber(r.a[0]), 0xFFFFFF) - 4
        if p < 0x100000 or p >= 0x400000 then return end
        local y, tile, attr = tonumber(r.d[1]), tonumber(r.d[2]), tonumber(r.d[3])
        if long then y, tile, attr = tonumber(r.d[0]), math.floor(tonumber(r.d[1]) / 65536), tonumber(r.d[1]) end
        local added = band(tile - (ROM[bxor(p, 1)] * 256 + ROM[bxor(p + 1, 1)]), 0xFFFF)
        if not ADDED[added] then return end
        local s = seen[p]
        if not s then
          s = {n = 0, base = band(y, 0x6000) * 8 + added, c = {}}
          seen[p] = s; order[#order + 1] = p
        end
        s.n = s.n + 1
        if SAMPLE[s.n] then
          local o, t = PALETTE + 32 * band(attr, 31), {}
          for k = 0, 14 do t[#t + 1] = ('%02X%02X'):format(nb.mem.u8(V, o + 2 * k), nb.mem.u8(V, o + 2 * k + 1)) end
          s.c[#s.c + 1] = table.concat(t)
        end
      end)
    end
    for _, pc in ipairs(WORDS) do watch(pc, false) end
    for _, pc in ipairs(LONGS) do watch(pc, true) end
    if STAGE then
      for pc in os.getenv('PROBE_AFTER'):gmatch('[^,]+') do
        hooks[#hooks + 1] = nb.dbg.on_exec(tonumber(pc), function() if now >= FROM then nb.mem.set_u8(W, ID, STAGE) end end)
      end
    end
    local B = {'p1 fire 1','p1 fire 2','p1 fire 3','p1 fire 4','p1 fire 5','p1 fire 6','p2 fire 1','p2 fire 3','p2 fire 6',
               'p1 left','p1 right','p1 up','p1 down','p2 left','p2 right','p2 up','p2 down'}
    while now < FRAMES do
      local held = {}
      if RANDOM then for _, b in ipairs(B) do if math.random() < 0.18 then held[b] = true end end end
      for _ = 1, 4 do
        if RANDOM then for b in pairs(held) do nb.hold(b) end; nb.input.commit() end
        if WEAK then for o = WEAK, WEAK + 2, 2 do if nb.mem.u16(W, o) > 1 and nb.mem.u16(W, o) < 0x8000 then nb.mem.set_u16(W, o, 1) end end end
        now = now + 1; nb.step(1)
      end
    end
    for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
    for _, p in ipairs(order) do
      local s = seen[p]
      say(('L %06X %05X %d %s'):format(p, s.base, s.n, table.concat(s.c, ' ')))
    end
    say('DONE ' .. #order)
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  E:flush(); nb.emu.quit(0)
end, 'piece colours')

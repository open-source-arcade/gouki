-- lib/play-check.lua -- the reusable half of merged-play-check.lua: screen text, screenshots, frame-exact input, a
-- fault/hang watchdog, the character-select walk and the service-menu walk. VSAV-family (vsavj, vsavjx, vsavae15 and
-- the merged vsavjxae15); every address below is tagged with where it was read.
--
--   local PC = dofile(DIR .. '/lib/play-check.lua')
--
-- Input is driven with nb.hold + nb.input.commit + nb.step (never nb.wait: real-time pacing drops presses under
-- machine load -- nbneo-rr TODO.md "A TIMING-SENSITIVE GATE FAILS UNDER MACHINE LOAD").
local ffi = require 'ffi'
local vsav = require 'lua.game.vsav'
local M = {}

M.WORK = vsav.WORK_BASE
M.P = { [1] = vsav.player_base(1), [2] = vsav.player_base(2) }       -- 0xFF8400, 0xFF8800
-- player-struct offsets [phobos memory map via lua/data/vsav-offsets.lua; CSS meanings from
-- proposals/phobos-specs/state-char-select.md, gouki's ROM corrections]
M.OFF = {
  active = 0x001, cursor = 0x003, substate = 0x006, x = 0x010, anim = 0x01C, css_timer = 0x026, css_lock = 0x039,
  hp = 0x050, red = 0x052, init = 0x060, stocks = 0x109, char = 0x382, colour = 0x3AE,
}
M.SPECIAL_SUBSTATES = { [0x0E] = 'special', [0x10] = 'es', [0x12] = 'meter' }   -- probes/nbneo/vsav-names.lua
M.SYS = { mode = 0xFF8004, mode2 = 0xFF8008, to_css = 0xFF8005, coin = 0xFF8097, speed_menu = 0xFF80A3,
          toremo = 0xFF80A4, speed = 0xFF8116, clock = 0xFF8109 }
M.CSS_TABLE = 0x0211E4        -- [ROM vsavj] 32 rows x 8: right left down up dr dl ur ul, read through an a-reg (data view)
M.LOOPS = { 0x008E0C, 0x005050 }   -- [ROM] MainGameLoop top and the system loop (vsavjx-gameplay-ticks.lua TICKS)

local W = nil
function M.w() W = W or vsav.view(); return W end
function M.u8(a) return nb.mem.u8(M.w(), a - M.WORK) end
function M.u16(a) return nb.mem.u16(M.w(), a - M.WORK) end
function M.u32(a) return nb.mem.u32(M.w(), a - M.WORK) end
function M.set_u8(a, v) nb.mem.set_u8(M.w(), a - M.WORK, v) end
function M.pu8(p, o) return M.u8(M.P[p] + o) end
function M.pu16(p, o) return M.u16(M.P[p] + o) end
function M.pu32(p, o) return M.u32(M.P[p] + o) end

-- ---- output ------------------------------------------------------------------------------------------------------
function M.sayer(prefix)
  return function(s) io.stderr:write(prefix .. ' ' .. s .. '\n'); io.stderr:flush() end
end
local say = M.sayer('mpc|')
M.say = say

-- ---- frames and input --------------------------------------------------------------------------------------------
M.frame = 0
local held = {}
-- hold exactly `keys` (a list of nb.hold slugs) from the next frame on
function M.keys(keys)
  local want = {}
  for _, k in ipairs(keys or {}) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end
local per_frame = {}
-- fn(frame) is called after every stepped frame (watchdog, trackers)
function M.on_frame(fn) per_frame[#per_frame + 1] = fn end
function M.step(n)
  for _ = 1, n or 1 do
    nb.step(1); M.frame = M.frame + 1
    for _, fn in ipairs(per_frame) do fn(M.frame) end
  end
end
-- a tap: hold `keys` for `hold` frames, then release for `gap` frames (the select screen is edge-triggered)
function M.tap(keys, hold, gap)
  if type(keys) == 'string' then keys = { keys } end
  M.keys(keys); M.step(hold or 3); M.keys({}); M.step(gap or 10)
end

-- ---- watchdog: fault stubs and loop heads ------------------------------------------------------------------------
-- [ROM vsavj] the fault stubs (lib/cps2-crash.lua C.VSAV.stubs). A fault records the first stub hit; a hang is
-- neither loop head running for `hang` frames.
M.STUBS = { [0x0C0] = 'bus', [0x0D0] = 'address', [0x0DE] = 'illegal', [0x0EC] = 'zerodiv', [0x0FA] = 'chk',
            [0x108] = 'trapv', [0x116] = 'privilege', [0x124] = 'trace', [0x132] = 'linea', [0x140] = 'linef' }
M.fault = nil
local last_loop = 0
function M.install_watchdog(hang)
  local FP = nb.dbg.FRAME_PLAYER
  for stub, name in pairs(M.STUBS) do
    nb.dbg.on_exec(stub, function(_, fr)
      if FP and fr ~= FP then return end
      if not M.fault then
        -- the faulting PC is in the exception frame at the SSP: after SR for groups 1/2, after status word, access
        -- address, IR and SR for group 0 (bus/address) [68000 PRM; lib/cps2-crash.lua]
        local r = nb.dbg.regs(fr)
        local sp = r and r.a and r.a[7]
        local at = sp and (sp + ((stub == 0x0C0 or stub == 0x0D0) and 10 or 2))
        local pc = at and at >= 0xFF0000 and at + 3 <= 0xFFFFFF and M.u32(at) or nil
        M.fault = { kind = name, stub = stub, frame = M.frame, pc = pc }
      end
    end)
  end
  local hits = {}
  for _, a in ipairs(M.LOOPS) do hits[#hits + 1] = nb.dbg.on_exec(a, function() end) end
  local last = {}
  M.on_frame(function(f)
    local moved = false
    for i, h in ipairs(hits) do local n = nb.dbg.hits(h); if n ~= last[i] then moved = true; last[i] = n end end
    if moved then last_loop = f end
    if hang and hang > 0 and not M.fault and f - last_loop >= hang then
      M.fault = { kind = 'hang', frame = f, since = last_loop }
    end
  end)
end
function M.fault_text()
  local f = M.fault
  if not f then return 'none' end
  if f.kind == 'hang' then return ('hang: no loop head ran from frame %d to %d'):format(f.since, f.frame) end
  return ('%s at frame %d (stub 0x%03X, stacked pc %s)'):format(f.kind, f.frame, f.stub, f.pc and ('0x%06X'):format(f.pc) or '?')
end

-- ---- normal game speed (probes/nbneo/normal-speed.lua, without its nb.wait) ----------------------------------------
local pinned = false
function M.normal_speed()
  local Frameskip = require 'lua.model.frameskip'
  M.set_u8(Frameskip.MENU_ADDR, 0); M.set_u8(Frameskip.SPEED_ADDR, 0)
  if not pinned then
    Frameskip.pin({ on = nb.on, view = M.w(), set_u8 = nb.mem.set_u8, get = function() return 0x00 end,
                    tag = 'probe/merged-play-check' })
    pinned = true
  end
end

-- ---- the screen ----------------------------------------------------------------------------------------------------
-- scroll1 (the 8x8 text layer) as 32 strings of 64 characters. [MEASURED 2026-10-05] on vsavj and vsavae15 the boot,
-- version, warning and test-menu screens write plain ASCII tile codes (0x0020 space .. 0x007E); anything else reads
-- as '.'. Tile (row, col) is entry row + col*32 of the map at CPS-B register 0x02.
function M.text_rows()
  local G, V = nb.mem.view('cpsb', 'uint8_t*'), nb.mem.view('video', 'uint8_t*')
  local base = bit.band((nb.mem.u8(G, 2) * 256 + nb.mem.u8(G, 3)) * 256, 0xFFC000) - 0x900000
  local out = {}
  for row = 0, 31 do
    local t = {}
    for col = 0, 63 do
      local o = base + (row + col * 32) * 4
      local c = nb.mem.u8(V, o) * 256 + nb.mem.u8(V, o + 1)
      t[#t + 1] = (c >= 0x20 and c < 0x7F) and string.char(c) or '.'
    end
    out[row] = table.concat(t)
  end
  return out
end
function M.text_lines()
  local rows, t = M.text_rows(), {}
  for r = 0, 31 do
    local s = rows[r]:gsub('%.+$', ''):gsub('%s+$', ''):gsub('^%s+', '')
    if s:match('%w') then t[#t + 1] = s end
  end
  return t
end
function M.has_text(needle)
  for _, s in ipairs(M.text_lines()) do if s:find(needle, 1, true) then return s end end
  return nil
end
-- the dominant non-black colour of the picture the last step drew, as 'RRGGBB', with its count and the total
function M.dominant_colour(min_sum)
  local addr, w, h, pitch = nb.video.pixels()
  if not addr then return nil, 0, 0 end
  local p = ffi.cast('const uint8_t*', addr)
  local cnt, total = {}, 0
  for y = 0, h - 1 do
    for x = 0, w - 1 do
      local o = pitch * y + x * 4
      local b, g, r = p[o], p[o + 1], p[o + 2]
      if r + g + b > (min_sum or 60) then
        local k = r * 65536 + g * 256 + b
        cnt[k] = (cnt[k] or 0) + 1; total = total + 1
      end
    end
  end
  local best, bn = nil, 0
  for k, v in pairs(cnt) do if v > bn then best, bn = k, v end end
  return best and ('%06X'):format(best) or nil, bn, total
end
-- write the picture the last step drew as a binary PPM (tools/merged_play_check.py turns it into a PNG)
function M.shot(path)
  local addr, w, h, pitch = nb.video.pixels()
  if not addr then return nil, tostring(w) end
  local p = ffi.cast('const uint8_t*', addr)
  local f = assert(io.open(path, 'wb'))
  f:write(('P6\n%d %d\n255\n'):format(w, h))
  local buf = ffi.new('uint8_t[?]', w * 3)
  for y = 0, h - 1 do
    for x = 0, w - 1 do
      local o = pitch * y + x * 4
      buf[x * 3], buf[x * 3 + 1], buf[x * 3 + 2] = p[o + 2], p[o + 1], p[o]
    end
    f:write(ffi.string(buf, w * 3))
  end
  f:close()
  return path
end

-- ---- character select ----------------------------------------------------------------------------------------------
-- the 32-row neighbour table from the LOADED set's data view (never a copy: vsavjx and AE both patch it)
function M.css_table()
  local V = nb.mem.view('prog_data', 'uint8_t*')
  local t = {}
  for cell = 0, 31 do
    t[cell] = {}
    for d = 0, 7 do t[cell][d] = nb.mem.u8(V, M.CSS_TABLE + cell * 8 + d) end
  end
  return t
end
M.DIRS = { [0] = 'right', [1] = 'left', [2] = 'down', [3] = 'up' }
-- shortest cardinal route from cell `from` to cell `to`: a list of direction indices 0..3, or nil
function M.css_route(tab, from, to)
  if from == to then return {} end
  local prev, q = { [from] = false }, { from }
  while #q > 0 do
    local n = table.remove(q, 1)
    for d = 0, 3 do
      local m = tab[n] and tab[n][d]
      if m and m < 32 and prev[m] == nil then
        prev[m] = { n, d }
        if m == to then
          local route, c = {}, m
          while prev[c] do table.insert(route, 1, prev[c][2]); c = prev[c][1] end
          return route
        end
        q[#q + 1] = m
      end
    end
  end
  return nil
end
-- on the select screen: player p's cursor is live and the 30-second countdown is running
function M.on_css(p)
  return M.pu8(p, M.OFF.css_timer) ~= 0 and M.pu8(1, M.OFF.active) ~= 1 and M.pu8(2, M.OFF.active) ~= 1
         and M.pu32(1, M.OFF.init) == 0
end
-- walk player p's cursor to `target`, one tap per step, re-planning from the live cursor; returns ok, log
function M.css_walk(p, target, tab)
  local log = {}
  for _ = 1, 24 do
    local here = M.pu8(p, M.OFF.cursor)
    if here == target then return true, log end
    local route = M.css_route(tab, here, target)
    if not route or #route == 0 then return false, log end
    local d = route[1]
    M.tap(('p%d %s'):format(p, M.DIRS[d]), 3, 10)
    log[#log + 1] = ('%02X+%s->%02X'):format(here, M.DIRS[d], M.pu8(p, M.OFF.cursor))
  end
  return M.pu8(p, M.OFF.cursor) == target, log
end

-- ---- the service menu ----------------------------------------------------------------------------------------------
-- [MEASURED 2026-10-05, vsavj and vsavae15, x/explore8-9 in the harness tiddler] diag opens the TEST MENU; 1P up/down
-- move a cursor kept as 2 x index in work RAM -- 0xFF8005 on the main menu, 0xFF800D on the configuration menu,
-- 0xFF8015 on a configuration page -- and 1P shot 1 enters. On a page 1P left/right (and shot 1/2) change the value
-- LIVE in RAM; Up from the first row wraps to the page's EXIT row. The layout is the same on both sets; the TEXT is
-- not: vsavae15 (Euro) draws ASCII on scroll1, vsavj draws Japanese on another layer, so text is evidence only.
M.MENU = { main = 0xFF8005, config = 0xFF800D, page = 0xFF8015,
           CONFIGURATION = 6, EXIT_MAIN = 8, SYSTEM = 0, GAME = 1, SAVE_EXIT = 3, COIN_MODE = 0, LIVES = 4 }
-- the cursor row's text when the menu is ASCII (Euro), else nil
function M.menu_cursor()
  for _, s in ipairs(M.text_lines()) do
    local label = s:match('^>%s*(.*)$')
    if label then return label end
  end
  return nil
end
-- move the cursor kept at `addr` to row `index` with 1P down; returns ok
function M.menu_goto(addr, index)
  for _ = 1, 16 do
    if M.u8(addr) == index * 2 then return true end
    M.tap('p1 down', 3, 12)
  end
  return M.u8(addr) == index * 2
end
function M.menu_enter(addr, index)
  if not M.menu_goto(addr, index) then return false end
  M.tap('p1 fire 1', 3, 40)
  return true
end
-- leave a configuration page: to row 0, Up (wraps to EXIT), shot 1
function M.menu_page_exit()
  if not M.menu_goto(M.MENU.page, 0) then return false end
  M.tap('p1 up', 3, 12)
  local ok = M.u8(M.MENU.page) > 0
  M.tap('p1 fire 1', 3, 40)
  return ok
end
-- change the value on the current row with 1P left until read() == value (at most `max` presses)
function M.menu_set(read, value, max)
  for _ = 1, max or 40 do
    if read() == value then return true end
    M.tap('p1 left', 3, 12)
  end
  return read() == value
end

-- ---- a deterministic attack plan (character-agnostic) ----------------------------------------------------------------
-- motions are written facing right (6 = toward the opponent); `seg(p)` mirrors them by the live x positions
local MOTIONS = {
  { name = '236P', seq = { '2', '3', '6', '6+LP', '6+LP' } },
  { name = '214K', seq = { '2', '1', '4', '4+MK', '4+MK' } },
  { name = '623P', seq = { '6', '2', '3', '3+HP', '3+HP' } },
  { name = '236PP', seq = { '2', '3', '6', '6+LP+MP', '6+LP+MP' } },
  { name = '214P', seq = { '2', '1', '4', '4+MP', '4+MP' } },
  { name = '[4]6P', charge = '4', seq = { '6+HP', '6+HP' } },
  { name = '[2]8K', charge = '2', seq = { '8+HK', '8+HK' } },
  { name = '41236K', seq = { '4', '1', '2', '3', '6', '6+LK', '6+LK' } },
  { name = '22P', seq = { '2', '5', '2', '2+MP', '2+MP' } },
  { name = '236K', seq = { '2', '3', '6', '6+HK', '6+HK' } },
  { name = '623K', seq = { '6', '2', '3', '3+LK', '3+LK' } },
  { name = '[4]6K', charge = '4', seq = { '6+MK', '6+MK' } },
  { name = '63214P', seq = { '6', '3', '2', '1', '4', '4+HP', '4+HP' } },
  { name = '214KK', seq = { '2', '1', '4', '4+LK+MK', '4+LK+MK' } },
  { name = 'walk+normals', walk = 18, seq = { 'LP', '5', '5', 'MK', '5', '5', '2+HP', '5', '5', '5', 'HK' } },
}
local DIR_KEYS = { ['1'] = { 'down', 'B' }, ['2'] = { 'down' }, ['3'] = { 'down', 'F' }, ['4'] = { 'B' }, ['5'] = {},
                   ['6'] = { 'F' }, ['7'] = { 'up', 'B' }, ['8'] = { 'up' }, ['9'] = { 'up', 'F' } }
local BTN = { LP = 'fire 1', MP = 'fire 2', HP = 'fire 3', LK = 'fire 4', MK = 'fire 5', HK = 'fire 6' }
local function expand(p, tok, fwd)
  local keys = {}
  for part in tok:gmatch('[^+]+') do
    if DIR_KEYS[part] then
      for _, d in ipairs(DIR_KEYS[part]) do
        local name = d == 'F' and (fwd and 'right' or 'left') or d == 'B' and (fwd and 'left' or 'right') or d
        keys[#keys + 1] = ('p%d %s'):format(p, name)
      end
    elseif BTN[part] then keys[#keys + 1] = ('p%d %s'):format(p, BTN[part]) end
  end
  return keys
end
-- returns frames(p) -> a list of per-frame key lists for one segment (2 frames per token, 10 neutral after)
function M.plan(p, k)
  local m = MOTIONS[(k - 1) % #MOTIONS + 1]
  local other = p == 1 and 2 or 1
  local fwd = M.pu16(p, M.OFF.x) <= M.pu16(other, M.OFF.x)
  local frames = {}
  local gap = math.abs(M.pu16(p, M.OFF.x) - M.pu16(other, M.OFF.x))
  local walk = (m.walk or 0) + (gap > 90 and 24 or 0)        -- close the distance first when far apart
  for _ = 1, walk do frames[#frames + 1] = expand(p, '6', fwd) end
  if m.charge then for _ = 1, 50 do frames[#frames + 1] = expand(p, m.charge, fwd) end end
  for _, tok in ipairs(m.seq) do
    local keys = expand(p, tok, fwd)
    frames[#frames + 1] = keys; frames[#frames + 1] = keys
  end
  for _ = 1, 10 do frames[#frames + 1] = {} end
  return frames, m.name
end
-- a seeded LCG stream of random pad states for player p (the opponent's "aggression")
function M.random_pad(p, seed)
  local s = seed
  local function rnd(n) s = (s * 1103515245 + 12345) % 2147483648; return math.floor(s / 65536) % n end
  local cur = {}
  return function(f)
    if f % 6 == 0 then
      cur = {}
      local other = p == 1 and 2 or 1
      local toward = M.pu16(p, M.OFF.x) <= M.pu16(other, M.OFF.x) and 'right' or 'left'
      local d = rnd(6)
      if d <= 2 then cur[#cur + 1] = ('p%d %s'):format(p, toward)
      elseif d == 3 then cur[#cur + 1] = ('p%d down'):format(p) end
      for i = 1, 6 do if rnd(5) == 0 then cur[#cur + 1] = ('p%d fire %d'):format(p, i) end end
    end
    return cur
  end
end

return M

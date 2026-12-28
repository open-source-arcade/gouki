-- sfa3-air.lua: Street Fighter Alpha 3: what happens to somebody who is hit, or blocks, in the air: the fall, when they can recover, how, and who can be hit again.
--   PROBE_TMP=<an empty directory, its own for every run> PROBE_IDS=<attacker>,<victim> PROBE_ISM=<attacker>,<victim> (0 A, 1 V, 255 X) PROBE_PART=<part> ./nbneo-gui --set sfa3 --rom-dir <roms> --script probes/nbneo/sfa3-air.lua 2>&1 | grep -a '^air|'
--   (NBNEO_RECORD_ON_ARRIVAL=1 so that it does not start paused.) Parts: hits, recover, height, inputs, exact, floor, juggle, corner, custom, block, damage, timer, page. 5 to 40 seconds each. python3 tools/sfa3_air.py judges what they wrote.
--   PASS: no ERR line and a last line "air|done|<ticks>|<the same number of drawn frames>": at normal speed the two are the same.
-- air|<case>|<tick, 0 = the first one after the hit>|<name=value ...>   one line for each tick on which a value changed, all values each time:
--   s +0x04 long of the victim, r +0x54, c +0x55 the kind of reaction, h pixels above the floor, x, vx vy whole pixels, n +0xD6 cannot be hit, g +0x23F, i +0x25D ticks nobody can hit it,
--   L +0x26A no recovery while it is not 0, k +0x26C counter hit, j +0x2CA hit in the air before, w +0x270 the wall's count, q +0x27A recovery asked for, f +0x5F hit freeze, a +0x04 long of the attacker, u +0x5E hits
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM
local W, B = vsav.view(), 0xFF0000
local P = {0xFF8400, 0xFF8800}
local function pair(name, a, b) local x, y = (os.getenv(name) or ''):match('(%d+),(%d+)'); return {tonumber(x or a), tonumber(y or b)} end
local IDS, ISM, PART = pair('PROBE_IDS', 2, 2), pair('PROBE_ISM', 0, 0), os.getenv('PROBE_PART') or 'hits'      -- 2 is Akuma: air.txt was recorded with that, air-page.txt with 0,1 = Ryu against Ken
local FIGHT = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a directory of its own for every run') .. '/a3-air.nbs'      -- runs at the same time that share it fight each other's fight
local function say(s) io.stderr:write('air|' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function s16(a) local v = u16(a); return v >= 32768 and v - 65536 or v end
local function set8(a, v) nb.mem.set_u8(W, a - B, v) end
local function set16(a, v) nb.mem.set_u16(W, a - B, v % 65536) end
local held, frames, ticks0 = {}, 0, 0
local function hold(l) for _, k in ipairs(held) do nb.unhold(k) end; held = l; for _, k in ipairs(l) do nb.hold(k) end; nb.input.commit() end
local function normal() set8(0xFF80A3, 0); set8(0xFF8116, 0) end
local ticks, seen_tick = 0
local function step() normal(); nb.step(1); frames = frames + 1 end
local function high(p) return s16(p + 0x14) - s16(p + 0x64) end
local function free(p) return u8(p + 4) == 2 and u8(p + 5) == 0 and u8(p + 6) <= 4 end
local FIELDS = {{'r', 0x54}, {'c', 0x55}, {'n', 0xD6}, {'g', 0x23F}, {'i', 0x25D}, {'L', 0x26A}, {'k', 0x26C}, {'j', 0x2CA}, {'w', 0x270}, {'q', 0x27A}, {'f', 0x5F}, {'u', 0x5E}}
local KEY = {'r', 'c', 'n', 'L', 'k', 'j', 'w', 'q'}
-- one situation. place(t): before the tick; keys(t, hit): what is held, hit = ticks since the last hit or nil; ends after `long` ticks
local function play(name, long, keys, place)
  assert(nb.state.load(FIGHT)); hold({}); normal(); step(); step()
  local last, first, now, freeze = '', nil, nil, 0
  for t = 0, long do
    if place then place(t, now and t - now) end
    hold(keys(t, now and t - now, first and t - first) or {}); step()
    local v = P[2]
    if u8(v + 5) == 2 and u8(v + 0x5F) > freeze and u8(v + 7) <= 2 then now = t; first = first or t end
    freeze = u8(v + 0x5F)
    if first then
      local key = {('%02X%02X%02X%02X'):format(u8(v + 4), u8(v + 5), u8(v + 6), u8(v + 7)), u8(v + 0x25D) > 0 and 1 or 0, freeze > 0 and 1 or 0, high(v) <= 0 and 1 or 0, free(P[1]) and 1 or 0}
      local all = {('s=%s a=%02X%02X%02X%02X h=%d x=%d vx=%d vy=%d'):format(key[1], u8(P[1] + 4), u8(P[1] + 5), u8(P[1] + 6), u8(P[1] + 7), high(v), s16(v + 0x10) - s16(P[1] + 0x10), s16(v + 0x40), s16(v + 0x44))}
      for _, f in ipairs(FIELDS) do all[#all + 1] = f[1] .. '=' .. u8(v + f[2]) end
      for _, n in ipairs(KEY) do for _, f in ipairs(FIELDS) do if f[1] == n then key[#key + 1] = u8(v + f[2]) end end end
      local k = table.concat(key, ',')
      if k ~= last then say(('%s|%d|%s'):format(name, t - first, table.concat(all, ' '))); last = k end
    end
  end
  if not first then say(name .. '|-|') end
  return first
end
local function stand(gap, x) return function(t) if t == 0 then x = x or 620; set16(P[1] + 0x10, x); set16(P[2] + 0x10, x + gap) end end end
local function add(k, on, ...) if on then for _, q in ipairs({...}) do k[#k + 1] = q end end; return k end
local function within(t, a, n) return t and t >= a and t < a + n end
local PARTS = {}
-- every normal against a jumper who does nothing, and one who attacks
function PARTS.hits()
  for _, low in ipairs({false, true}) do for b = 1, 6 do for _, busy in ipairs({false, true}) do for _, gap in ipairs({40, 60}) do for _, d in ipairs({8, 16, 24, 30, 34}) do
    play(('hits,%s%d,%s,%d,%d'):format(low and 'c' or 's', b, busy and 'busy' or 'still', gap, d), 130, function(t)
      return add(add(add({}, t < 3, 'p2 up'), busy and within(t, d - 1, 2), 'p2 fire 1'), within(t, d, 2), 'p1 fire ' .. b, low and 'p1 down' or nil) end, stand(gap))
  end end end end end
end
local function near(t) stand(45)(t); if t >= 22 and t < 34 and u8(P[2] + 5) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - (tonumber(os.getenv('PROBE_NEAR')) or 45)) end end
local function counter(t) return add(add(add({}, t < 3, 'p2 up'), within(t, 21, 2), 'p2 fire 1'), within(t, 22, 2), 'p1 fire 3') end
-- the recovery, asked for on every second tick, in three directions
function PARTS.recover()
  for _, d in ipairs({'no', 'left', 'right'}) do play('recover,' .. d, 150, function(t, hit) local k = counter(t); add(k, hit and d ~= 'no', 'p2 ' .. d); return add(k, hit and hit % 4 < 2, 'p2 fire 1', 'p2 fire 2') end, stand(45)) end
end
-- asked for once, on each tick of the fall: how low is too low
function PARTS.height()
  for _, d in ipairs({'no', 'left', 'right'}) do for at = 30, 74 do play(('height,%s,%d'):format(d, at), 80 + at - 20, function(t, hit) local k = counter(t); add(k, within(hit, at - 2, 6) and d ~= 'no', 'p2 ' .. d); return add(k, within(hit, at, 2), 'p2 fire 1', 'p2 fire 2') end, near) end end
end
-- which buttons, how long before it is possible, and letting go of them
function PARTS.inputs()
  local function try(name, f) play('inputs,' .. name, 100, function(t, hit) return add(counter(t), hit and f(hit), unpack(hit and f(hit) or {})) end, stand(45)) end
  for _, c in ipairs({{1, 2}, {2, 3}, {1, 3}, {1, 2, 3}, {1}, {3}, {4, 5}, {5, 6}, {4, 5, 6}, {1, 4}}) do local k = {}; for i, b in ipairs(c) do k[i] = 'p2 fire ' .. b end; try('press ' .. table.concat(c, '+'), function(h) return within(h, 45, 2) and k end) end
  for _, at in ipairs({2, 6, 10, 12, 13, 14, 15, 16, 20, 30}) do try('early ' .. at, function(h) return within(h, at, 2) and {'p2 fire 1', 'p2 fire 2'} end) end
  try('one after the other', function(h) return h >= 45 and h < 60 and (h == 45 and {'p2 fire 1'} or {'p2 fire 1', 'p2 fire 2'}) end)
  try('released', function(h) return h >= 5 and h < 45 and {'p2 fire 1', 'p2 fire 2'} end)
  try('one released, one pressed', function(h) return h >= 5 and (h < 45 and {'p2 fire 1'} or h < 47 and {'p2 fire 2'}) end)
end
-- the heights the game looks at [ROM 0x02B3C2]: the last of a line is the one it said yes to, if "exact" shows a recovery (s=02000610)
function PARTS.exact()
  local seen
  nb.dbg.on_exec(0x02B3C2, function() if seen then seen[#seen + 1] = high(P[2]) end end)
  for _, d in ipairs({'no', 'left', 'right', 'down', 'up'}) do for at = 56, 76 do
    seen = {}; local n = 0
    play(('exact,%s,%d'):format(d, at), 120, function(t, hit) local k = counter(t); add(k, within(hit, at - 2, 8) and d ~= 'no', 'p2 ' .. d); return add(k, within(hit, at, 2), 'p2 fire 1', 'p2 fire 2') end, near)
    say(('tested,%s,%d|%s'):format(d, at, table.concat(seen, ' '))); seen = nil
  end end
end
-- close to the floor: two kicks, two punches, one kick
function PARTS.floor()
  for _, d in ipairs({'no', 'left', 'right'}) do for _, c in ipairs({{4, 5}, {1, 2}, {4}}) do for at = 50, 100, 2 do
    play(('floor,%s,%s,%d'):format(d, table.concat(c, '+'), at), 190, function(t, hit) local k = counter(t); add(k, within(hit, at - 2, 8) and d ~= 'no', 'p2 ' .. d); return add(k, within(hit, at, 2), 'p2 fire ' .. c[1], c[2] and 'p2 fire ' .. c[2]) end, near)
  end end end
end
-- hit again each time the attacker is free, without recovering: they are put below the falling one, near the wall in "corner".
-- custom: V-ism, with the mode started once the first hit is over [its own hits are never counter hits, so a normal in it cannot begin this]
local function again(name, x0, custom)
  local till, on, first = -1, nil, stand(45, x0)
  play(name, 700, function(t)
      local k = add(add({}, t < 3, 'p2 up'), within(t, 21, 2), 'p2 fire 1')
      if custom and on and t >= on and t < on + 2 then return {'p1 fire 1', 'p1 fire 4'} end
      return add(k, within(t, 22, 2) or t > 30 and t <= till and t > till - 2, 'p1 fire 3', t < 30 and 'p1 down' or t <= till and 'p1 down' or nil) end,
    function(t)
      first(t); if t == 0 and custom then set16(P[1] + 0x11E, 144) end
      if t >= 22 and t < 34 and u8(P[2] + 5) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 45) end
      local falling, ready = u8(P[2] + 5) == 2 and u8(P[2] + 0x5F) == 0 and s16(P[2] + 0x44) <= 0, free(P[1])
      if custom and not on and t > 40 and ready then on = t end
      if t > 30 and t > till + 8 and falling and ready and (not custom or u8(P[1] + 0xB9) > 0) and high(P[2]) > 60 and high(P[2]) < 130 then till = t + 1; if custom then say(('running|%d|%d'):format(t, u16(P[1] + 0xBA))) end end
      if t > 30 and t <= till + 8 and u8(P[2] + 0x5F) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 25) end end)
end
function PARTS.juggle() again('juggle', 560) end
function PARTS.corner() again('corner', 1100) end
function PARTS.custom() again('custom', 560, true); again('customwall', 1100, true) end      -- PROBE_ISM=1,<victim>
-- the jumper holds away: against somebody on the ground, somebody who jumps as well, and a fireball
function PARTS.block()
  local motion = {[0] = {'p1 down'}, {'p1 down', 'p1 right'}, {'p1 right', 'p1 fire 3'}}
  local function try(name, gap, keys, near) local at = stand(gap); play('block,' .. name, 130, function(t) return add({'p2 right'}, true, unpack(keys(t) or {})) end,
    function(t) at(t); if near and t >= near and t < near + 16 and high(P[2]) > 0 and u8(P[2] + 0x5F) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 30) end end) end
  for b = 1, 6 do for _, d in ipairs({24, 30, 34}) do
    try(('ground %d,%d'):format(b, d), 40, function(t) return add(add({}, t < 3, 'p2 up'), within(t, d, 2), 'p1 fire ' .. b) end, d)
    try(('low %d,%d'):format(b, d), 40, function(t) return add(add({}, t < 3, 'p2 up'), within(t, d, 2), 'p1 fire ' .. b, 'p1 down') end, d)
    try(('air %d,%d'):format(b, d - 14), 50, function(t) return add(add(add({}, t < 3, 'p2 up'), t < 3, 'p1 up', 'p1 right'), within(t, d - 14, 2), 'p1 fire ' .. b) end)
  end end
  for d = 6, 30, 4 do try('fireball,' .. d, 110, function(t) return add(add({}, t >= d and t < d + 3, 'p2 up'), t < 9, unpack(motion[math.floor(t / 3)] or {})) end) end
end
-- what a hit and a block cost, and give, in meter
function PARTS.damage()
  local function try(name, keys, long, gap, before)
    assert(nb.state.load(FIGHT)); hold({}); normal(); step(); step(); set16(P[1] + 0x10, 600); set16(P[2] + 0x10, 600 + gap)
    for i = 1, 2 do set16(P[i] + 0x50, 144); set16(P[i] + 0x11E, 0) end; if before then before() end
    local h, m1, m2, g = u16(P[2] + 0x50), u16(P[1] + 0x11E), u16(P[2] + 0x11E), u8(P[2] + 0x24C); local g0 = u8(P[2] + 0x24D)
    for t = 0, long do hold(keys(t) or {}); step() end
    say(('damage|%s|health %d|meter %d %d|guard size %d, %d to %d'):format(name, h - s16(P[2] + 0x50), u16(P[1] + 0x11E) - m1, u16(P[2] + 0x11E) - m2, g, g0, u8(P[2] + 0x24D)))
  end
  for b = 1, 6 do try('hit ' .. b, function(t) return within(t, 3, 2) and {'p1 fire ' .. b} end, 50, 45); try('block ' .. b, function(t) return add({'p2 right'}, within(t, 3, 2), 'p1 fire ' .. b) end, 50, 45) end
  local qcf = {{'p1 down'}, {'p1 down', 'p1 right'}, {'p1 right', 'p1 fire 3'}}
  try('fireball hit', function(t) return qcf[math.floor(t / 3)] end, 90, 100); try('fireball block', function(t) return add({'p2 right'}, true, unpack(qcf[math.floor(t / 3)] or {})) end, 90, 100)
end
-- the V-ism mode with different meters and buttons
function PARTS.timer()
  for _, m in ipairs({40, 71, 72, 100, 143, 144}) do for _, c in ipairs({{1, 4}, {2, 5}, {3, 6}, {1, 5}}) do
    assert(nb.state.load(FIGHT)); hold({}); normal(); step(); step(); set16(P[1] + 0x10, 500); set16(P[2] + 0x10, 800); set16(P[1] + 0x11E, m)
    local on, off, safe, still, shadow = nil, nil, 0, nil, u16(P[1] + 0xBA)
    for t = 0, 560 do hold(t >= 4 and t < 6 and {'p1 fire ' .. c[1], 'p1 fire ' .. c[2]} or {}); step()
      local v = u8(P[1] + 0xB9) > 0; if v and not on then on = t; shadow = u16(P[1] + 0xBA) end; if on and not v and not off then off = t end
      if on and u8(P[1] + 0x25D) > 0 then safe = safe + 1 end; if on and not still and free(P[1]) then still = t end end
    say(('timer|meter %d|%d+%d|on %s|lasts %s|timer %d|cannot be hit %d|free after %s|meter after %d'):format(m, c[1], c[2], tostring(on), tostring(off and on and off - on), shadow, safe, tostring(still and on and still - on), u16(P[1] + 0x11E)))
  end end
end
-- for the page In the air (cps2/viewer/sfa3_air_page.py): both fighters and their shots on every tick
--   air|page|<case>|<tick>|<attacker>|<victim>|<shots, "record:x:y:turned" with ; between>   a fighter: state,record,x,height,turned,freeze,attacking,+0xD6,+0x25D,+0x26A,+0x55,+0x270,health,meter,mode,mode's timer,hits,+0x2CA
local function u32(a) return u16(a) * 65536 + u16(a + 2) end
-- the ticks do not come evenly: some frames have none and others two. So a tick is written down where the next one begins, not once a frame
local filmed, flying = nil, 0
local function picture()
  local o = {}
  for i, p in ipairs(P) do o[i] = ('%02X%02X%02X%02X,%06X,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d'):format(u8(p + 4), u8(p + 5), u8(p + 6), u8(p + 7), u32(p + 0x1C) % 0x1000000, s16(p + 0x10), high(p), u8(p + 0x0B), u8(p + 0x5F), u8(p + 0xA9),
    u8(p + 0xD6), u8(p + 0x25D), u8(p + 0x26A), u8(p + 0x55), u8(p + 0x270), s16(p + 0x50), u16(p + 0x11E), u8(p + 0xB9), u16(p + 0xBA), u8(p + 0x5E), u8(p + 0x2CA)) end
  local shots = {}
  for _, from in ipairs({0xFF9400, 0xFFA000}) do for k = 0, 11 do local a = from + 256 * k
    if u8(a) == 1 and u32(a + 0x1C) > 0 then shots[#shots + 1] = ('%06X:%d:%d:%d'):format(u32(a + 0x1C) % 0x1000000, s16(a + 0x10), s16(a + 0x14) - s16(P[2] + 0x64), u8(a + 0x0B)) end end end
  flying = #shots; filmed[#filmed + 1] = o[1] .. '|' .. o[2] .. '|' .. table.concat(shots, ';')
end
seen_tick = function() if filmed then picture() end end
local function film(name, long, keys, place, from)
  assert(nb.state.load(FIGHT)); hold({}); normal(); step(); step()
  if from then for x = 600, from, 4 do set16(P[1] + 0x10, x); set16(P[2] + 0x10, x + 45); step() end; for _ = 1, 20 do step() end end      -- the screen has to come along: nobody can be put beyond its edge
  local first, freeze, quiet = nil, 0, 0; filmed = {}
  for t = 0, long do
    if place then place(t, first and t - first) end
    hold(keys(t, first and t - first) or {}); step()
    if not first and u8(P[2] + 0x5F) > freeze then first = t end
    freeze = u8(P[2] + 0x5F)
    quiet = first and free(P[1]) and free(P[2]) and high(P[2]) <= 0 and flying == 0 and quiet + 1 or 0
    if quiet > 14 and u8(P[1] + 0xB9) == 0 then break end
  end
  for t, l in ipairs(filmed) do say(('page|%s|%d|%s'):format(name, t - 1, l)) end
  filmed = nil
end
function PARTS.page()
  local function hits()
    for _, busy in ipairs({true, false}) do for name, how in pairs({nothing = {}, neutral = {44, {1, 2}}, forward = {44, {1, 2}, 'left'}, back = {44, {1, 2}, 'right'}, one = {44, {1}}, roll = {68, {4, 5}}}) do
      film(('hit,%s,%s'):format(busy and 'counter' or 'plain', name), 260, function(t, hit)
        local k = add(add(add({}, t < 3, 'p2 up'), busy and within(t, 21, 2), 'p2 fire 1'), within(t, 22, 2), 'p1 fire 3', not busy and 'p1 down' or nil)
        if how[1] and within(hit, how[1] - 2, 8) and how[3] then add(k, true, 'p2 ' .. how[3]) end
        if how[1] and within(hit, how[1], 2) then for _, b in ipairs(how[2]) do add(k, true, 'p2 fire ' .. b) end end
        return k end, busy and near or function(t) stand(40)(t); if t >= 22 and t < 36 and u8(P[2] + 5) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 30) end end)
    end end
  end
  local function juggles(mode)
    for _, wall in ipairs({false, true}) do
      local till, on, first = -1, nil, stand(45, wall and 1060 or 560)
      film(('juggle,%s,%s'):format(wall and 'wall' or 'open', mode and 'mode' or 'none'), 800, function(t)
          local k = add(add({}, t < 3, 'p2 up'), within(t, 25, 2), 'p2 fire 1')
          if mode and on and t >= on and t < on + 2 then return {'p1 fire 1', 'p1 fire 4'} end
          return add(k, within(t, 22, 2) or t > 30 and t <= till and t > till - 2, 'p1 fire 3', 'p1 down') end,
        function(t)
          first(t); if t == 0 and mode then set16(P[1] + 0x11E, 144) end
          if t >= 22 and t < 34 and u8(P[2] + 5) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 25) end
          local falling, ready = u8(P[2] + 5) == 2 and u8(P[2] + 0x5F) == 0 and s16(P[2] + 0x44) <= 0, free(P[1])
          if mode and not on and t > 40 and ready then on = t end
          if t > 30 and t > till + 8 and falling and ready and (not mode or u8(P[1] + 0xB9) > 0) and high(P[2]) > 60 and high(P[2]) < 130 then till = t + 1 end
          if t > 30 and t <= till + 8 and u8(P[2] + 0x5F) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 25) end end, wall and 1060)
    end
  end
  local function guards()
    local motion = {[0] = {'p1 down'}, {'p1 down', 'p1 right'}, {'p1 right', 'p1 fire 3'}}
    for d = 20, 30, 2 do
      local at = stand(40)
      film(('guard,ground,%d'):format(d), 150, function(t) return add(add({'p2 right'}, t < 3, 'p2 up'), within(t, d, 2), 'p1 fire 3', 'p1 down') end, function(t) at(t); if t >= d and t < d + 14 and high(P[2]) > 0 and u8(P[2] + 0x5F) == 0 then set16(P[1] + 0x10, s16(P[2] + 0x10) - 30) end end)
      film(('guard,air,%d'):format(d), 150, function(t) return add(add(add({'p2 right'}, t < 3, 'p2 up'), t < 3, 'p1 up', 'p1 right'), within(t, d - 10, 2), 'p1 fire 3') end, stand(50))
      film(('guard,shot,%d'):format(d), 190, function(t) return add(add({'p2 right'}, within(t, d - 12, 3), 'p2 up'), t < 9, unpack(motion[math.floor(t / 3)] or {})) end, stand(110))
    end
  end
  local function modes()
    for _, m in ipairs({72, 144}) do
      film(('mode,%d,nothing,0'):format(m), 560, function(t) return within(t, 4, 2) and {'p1 fire 3', 'p1 fire 6'} end, function(t) stand(60)(t); if t == 0 then set16(P[1] + 0x11E, m) end end)
      for at = 30, 74, 2 do film(('mode,%d,punch,%d'):format(m, at), at + 130, function(t) return add(add({}, within(t, 4, 2), 'p1 fire 3', 'p1 fire 6'), within(t, at, 2), 'p2 fire 3') end, function(t) stand(45)(t); if t == 0 then set16(P[1] + 0x11E, m) end end) end
    end
  end
  if ISM[1] == 0 and ISM[2] == 0 then hits(); juggles(false) end
  if ISM[1] == 0 then guards() end
  if ISM[1] == 1 then juggles(true); modes() end
end
nb.task(function()
  local ok, e = pcall(function()
    local keys, n = {'p1 coin', 'p1 start', 'p2 coin', 'p2 start', 'p1 fire 1', 'p2 fire 1'}, 0
    while not (u16(0xFF8004) == 4 and u16(0xFF8008) == 6 and u16(P[1] + 4) == 0x200 and u16(P[2] + 4) == 0x200) do
      n = n + 1; assert(n < 2600, 'no fight')
      if u16(0xFF8004) == 2 or n < 700 then if n > 300 and n % 30 == 0 then hold({keys[(n / 30) % 6 + 1]}) elseif n % 30 == 4 then hold({}) end end
      for i = 1, 2 do if u16(P[i] + 4) == 0x404 or u16(0xFF8004) == 4 and u16(0xFF8008) == 4 then set8(P[i] + 0x102, IDS[i]); set8(P[i] + 0x132, ISM[i]); set8(P[i] + 0x162, ISM[i]) end end
      nb.step(1)
    end
    hold({}); nb.step(30)                                 -- the announcer still talks: not before a held direction moves the character
    for t = 1, 400 do local x = u16(P[1] + 0x10); hold({'p1 left'}); nb.step(6); hold({}); if u16(P[1] + 0x10) ~= x then break end; assert(t < 400, 'nobody can move') end
    nb.step(20); assert(u8(P[1] + 0x102) == IDS[1] and u8(P[2] + 0x102) == IDS[2] and u8(P[1] + 0x132) == ISM[1] and u8(P[2] + 0x132) == ISM[2], 'not the fighters asked for')
    nb.state.save(FIGHT)
    say(('who|%d,%d|%d,%d'):format(IDS[1], IDS[2], ISM[1], ISM[2]))
    nb.dbg.on_exec(0x008BA8, function() ticks = ticks + 1; if seen_tick then seen_tick() end end)
    PARTS[PART](); say(('done|%d|%d'):format(ticks, frames))
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'air')

-- xmvsf-specials.lua: perform every motion with every button, on the ground and in the air, and print what each character plays.
--
--   for i in 0 1 2 3 4 5; do (cd <nbneo-rr checkout> && PROBE_PART=$i/6 PROBE_TMP=<new dir $i> SDL_AUDIODRIVER=dummy SDL_VIDEODRIVER=offscreen \
--     timeout 110 ./build/nbneo-gui --set xmvsf --rom-dir <roms> --config <new dir $i>/nbneo.conf --state-dir <new dir $i> \
--     --exit-on-script-error --script <gouki>/probes/nbneo/xmvsf-specials.lua 2>&1 | grep '^xmvsf| ' > part$i.txt) & done; wait
--   cat part?.txt | sort > games/xmvsf/sources/specials.txt && python3 tools/xmvsf_specials.py
--   PROBE_ONLY=<character number> for one character.
-- PASS: 18 "ready ... true" lines, one "special" line per character, stance, motion and button, no ERR, one "done" line per part.
--
-- The super meter is kept at 3 levels, both health bars full. "ground" and "air": the opponent is as far away as the round starts them,
-- so most moves miss. "near": the opponent is put right in front, so throws and what follows a hit are seen too.
-- special|character|ground, air or near|motion|buttons|meter used (levels)|own: group-number:first record+ticks ...|things: records ...
-- "things" = objects made by the character: slots of 0xC0 bytes up to 0xFFDBC0, +0x34 the frame, +0x52 the character doubled, +0x54 who made
-- it (the player, or another object that leads back to the player). A record is printed when an object jumps to it: the first
-- frame of each of its animations.
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM; the addresses below are this game's
local W, B = vsav.view(), 0xFF0000
local function say(s) io.stderr:write('xmvsf| ' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function u32(a) return nb.mem.u32(W, a - B) end
local P1, P2, LAST, SLOTS, METER, LEVELS = 0xFF4000, 0xFF4400, 0xFFDBC0, 100, 0x214, 3
local function anim(base) return u8(base + 0x60) / 2, u8(base + 0x61) / 2 end
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end

local WALK = {[1] = '', [0] = 'left', [9] = 'right', [10] = 'right right', [3] = 'up', [17] = 'up right', [16] = 'up right right', [4] = 'up left',
  [2] = 'up up', [11] = 'up up right', [13] = 'up up right right', [5] = 'up up left', [6] = 'up up up', [12] = 'up up up right',
  [14] = 'up up up right right', [7] = 'up up up left', [15] = 'up up up up', [18] = 'up up right'}
-- digits = the numeric pad facing right; [n] = held for 70 frames first; x5 = the button five times; 5 = the buttons alone
local FULL = {'LP', 'MP', 'HP', 'LK', 'MK', 'HK', 'PP', 'KK', 'PPP', 'KKK'}
local ONE, PAIR = {'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}, {'PPP', 'KKK', 'LP+LK', 'LP+MK', 'LP+HK', 'MP+LK', 'MP+MK', 'MP+HK', 'HP+LK', 'HP+MK', 'HP+HK'}
local PLANS = {
  ground = {{'236', FULL}, {'236', {'HP+HK'}}, {'214', FULL}, {'623', FULL}, {'421', FULL}, {'41236', FULL}, {'63214', FULL}, {'632', FULL}, {'360', FULL},
    {'[4]6', ONE}, {'[2]8', ONE}, {'x5', ONE}, {'5', PAIR}, {'656', {'HP+HK', 'LP+LK', 'LP+HK', 'LP+MK', 'HP+LK', 'HP+MK', 'MP+MK'}}, {'LP LP 6 LK HP', {'-'}}},
  air = {{'236', FULL}, {'214', FULL}, {'623', FULL}, {'421', FULL}, {'896', ONE}, {'41236', FULL}, {'63214', FULL}, {'360', ONE}, {'2', ONE}, {'x5', ONE}, {'5', PAIR}},
  near = {{'236', FULL}, {'214', FULL}, {'623', FULL}, {'41236', FULL}, {'63214', FULL}, {'632', FULL}, {'360', FULL}, {'[2]8', ONE}},
}
local ID = {LP = 1, MP = 2, HP = 3, LK = 4, MK = 5, HK = 6}
local MANY = {PP = {1, 2}, KK = {4, 5}, PPP = {1, 2, 3}, KKK = {4, 5, 6}}
local function buttons(s) if MANY[s] then return MANY[s] end; local o = {}; for n in s:gmatch('%u+') do o[#o + 1] = ID[n] end; return o end
local PAD = {['1'] = 'da', ['2'] = 'd', ['3'] = 'dt', ['4'] = 'a', ['5'] = '', ['6'] = 't', ['7'] = 'ua', ['8'] = 'u', ['9'] = 'ut'}

local held = {}
local function release() for _, k in ipairs(held) do nb.unhold(k) end; held = {} end
local function hold(list) release(); for _, k in ipairs(list) do nb.hold(k); held[#held + 1] = k end; nb.input.commit() end
local function pad(d)
  local left = u16(P1 + 0x0C) < u16(P2 + 0x0C); local names = {d = 'down', u = 'up', t = left and 'right' or 'left', a = left and 'left' or 'right'}
  local out = {}; for c in PAD[d]:gmatch('.') do out[#out + 1] = 'p1 ' .. names[c] end; return out
end

local run                                                  -- what is being recorded
local function tick()
  nb.mem.set_u8(W, P1 + 0x211 - B, 0x90); nb.mem.set_u8(W, P2 + 0x211 - B, 0x90)
  nb.step(1)
  if not run then return end
  local g, n = anim(P1); local r = u32(P1 + 0x34); local key = g .. '-' .. n
  if key ~= run.key then run.key = key; run.own[#run.own + 1] = {key, r, 0} end
  run.own[#run.own][3] = run.own[#run.own][3] + 1
  run.low = math.min(run.low, u8(P1 + METER))
  for k = 0, SLOTS do local a = LAST - 0xC0 * k; local rec = u32(a + 0x34)
    if rec > 0 and rec < 0x380000 and u16(a + 2) ~= 0 and u16(a + 0x52) == run.id2 then
      local up = a; for _ = 1, 20 do up = u32(up + 0x54); if up <= 0xFF5000 or up >= 0xFFE000 then break end end
      if up == P1 then
        local was = run.live[a]; run.live[a] = rec
        if was ~= rec and not run.seen[rec] and (not was or rec ~= was + 16) then run.seen[rec] = true; run.things[#run.things + 1] = rec end
      end
    end
  end
  run.t = run.t + 1
end
local function wait(n) for _ = 1, n do tick() end end

local function perform(motion, keys, air)
  if air then hold(pad('8')); wait(5); release(); nb.input.commit(); wait(16) end
  local idle0 = 0
  local names = {}; for _, b in ipairs(keys) do names[#names + 1] = 'p1 fire ' .. b end
  local function press(dir) local l = pad(dir); for _, k in ipairs(names) do l[#l + 1] = k end; hold(l) end
  run = {own = {}, things = {}, live = {}, seen = {}, low = LEVELS, t = 0, id2 = u16(P1 + 0x52)}
  if motion == 'x5' then
    for _ = 1, 6 do press('5'); wait(2); release(); nb.input.commit(); wait(2) end
  elseif motion:find(' ') then
    for w in motion:gmatch('%S+') do hold(ID[w] and {'p1 fire ' .. ID[w]} or pad(w)); wait(3); release(); nb.input.commit(); wait(2) end
  else
    local charge, rest = motion:match('^%[(%d)%](%d)$')
    if charge then hold(pad(charge)); wait(70); if rest == '6' then hold(pad(rest)); wait(2) end; press(rest); wait(3)   -- 6 and the button at once is no motion
    else
      local path, each = motion, 2
      if motion == '360' then path, each = '6321478', 1 end      -- quicker: up must not have become a jump yet
      for i = 1, #path do hold(pad(path:sub(i, i))); wait(each) end
      press(path:sub(-1)); wait(3)
    end
  end
  release(); nb.input.commit()
  for i = 1, 260 do                                        -- until standing again for 12 ticks, 260 at most
    tick(); local g, n = anim(P1); idle0 = (g == 0 and n == 0) and idle0 + 1 or 0
    if i > 30 and idle0 >= 12 then break end
  end
  local out = run; run = nil; return out
end

local function measure(id, dir)
  assert(nb.state.load(dir .. '/select.nbs')); nb.step(60)
  for k in WALK[id]:gmatch('%S+') do tap('p1 ' .. k) end
  tap('p1 fire 1')
  local ready, f = false, 0
  while not ready and f < 4000 do
    if f % 60 == 0 and u8(P1 + 0x211) ~= 0x90 then tap('p1 fire 1'); tap('p2 fire 1') end
    if id == 18 and u8(P1 + 0x211) ~= 0x90 then nb.mem.set_u16(W, P1 + 0x52 - B, 36) end
    nb.step(1); f = f + 1
    if f % 20 == 0 and u8(P1 + 0x211) == 0x90 and u8(P1 + 0x60) == 0 then
      nb.state.save(dir .. '/fight.nbs'); nb.hold('p1 fire 1'); nb.hold('p2 fire 1'); nb.input.commit()
      local a, b = false, false
      for _ = 1, 8 do nb.step(1); a = a or anim(P1) == 8; b = b or anim(P2) == 8 end
      nb.unhold('p1 fire 1'); nb.unhold('p2 fire 1'); nb.input.commit(); assert(nb.state.load(dir .. '/fight.nbs')); ready = a and b
    end
  end
  say(('ready|%d|%s'):format(id, tostring(ready and u8(P1 + 0x53) / 2 == id)))
  if not ready then return end
  nb.mem.set_u8(W, P1 + METER - B, LEVELS); nb.step(20); nb.state.save(dir .. '/fight.nbs')
  for _, stance in ipairs({'ground', 'air', 'near'}) do for _, plan in ipairs(PLANS[stance]) do for _, b in ipairs(plan[2]) do
    assert(nb.state.load(dir .. '/fight.nbs'))
    if stance == 'near' then
      local x1, x2 = u16(P1 + 0x0C), u16(P2 + 0x0C); nb.mem.set_u16(W, P2 + 0x0C - B, x1 + (x1 < x2 and 52 or -52)); nb.step(3)
    end
    local r = perform(plan[1], buttons(b), stance == 'air'); local own, things = {}, {}
    for _, o in ipairs(r.own) do own[#own + 1] = ('%s:%06X+%d'):format(o[1], o[2], o[3]) end
    for _, o in ipairs(r.things) do things[#things + 1] = ('%06X'):format(o) end
    say(('special|%d|%s|%s|%s|%d|%s|%s'):format(id, stance, plan[1], b, LEVELS - r.low, table.concat(own, ' '), table.concat(things, ' ')))
  end end end
end

nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  local only = tonumber(os.getenv('PROBE_ONLY') or '')
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for id = 0, 18 do if WALK[id] and (only and id == only or not only and id % parts == part % parts) then measure(id, dir) end end
  say('done|' .. part)
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmvsf-specials')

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
-- stance|character|byte +0xA4 (0 standing, 2 crouching, 4 in the air, 6 held or falling)|records seen with it+ticks ...: which push box a
-- frame has [ROM 0x010514]. Both kinds of run print it.
-- "things" = objects made by the character: slots of 0xC0 bytes up to 0xFFDBC0, +0x34 the frame, +0x52 the character doubled, +0x54 who made
-- it (the player, or another object that leads back to the player). A record is printed when an object jumps to it: the first
-- frame of each of its animations.
--
-- PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt: only the moves of that list and the plain attacks, tick by tick:
--   grep -h travel part?.txt | sort -t'|' -k2,2 -k3,3 > games/xmvsf/sources/travel.txt; python3 tools/xmvsf_travel.py --stances part?.txt <the
--   part files of a run without PROBE_TRAVEL> gathers the stance lines of both, --objects part?.txt the object lines (object|character|frame|sprite list:page:colours:box
--   table:8 box numbers|ticks); python3 tools/xmvsf_travel.py checks it all
--   With PROBE_TRAVEL=<gouki>/games/xmvsf/sources/jump-names.txt PROBE_NORMALS=0 its travel lines are games/xmvsf/sources/jump-travel.txt.
--   PASS: 18 "ready ... true" lines and one "travel" line per move, button and stance, no "none", no ERR.
-- travel|character|name|ground or air|motion|button|F=ticks until standing again, - = not within 400|gap=smallest,largest[,touched: the opponent was caught][,halt=ticks in which the opponent stood still, as in the
--   flash of a super]|hits=first-last tick:attack
--   number[p],...|path|things; attack number = +0x80, a row of the table at 0x08AA22, while an attack box is out; p = a projectile's
--   path = runs of dx:dy:record[s][~]*ticks: dx forward and dy down from where it stood (the ground below, in the air), counted from the
--   first tick of the move's own animation. s = the game takes no hits for it on that tick (+0x83 is 0 [ROM 0x07C7F2]). ~ = it faces the other way.
--   things = each tick:path of the same kind, but s = it touches nothing (+0x82 is 0 [ROM 0x07C7D6],
--   or it is not in the list the hit pass goes through, 0xFFE274, where a new one is a tick or two late)
-- The game runs at normal speed for this, one tick a frame (0xFF5118 = 0 [ROM 0x00A50A]); its default is 11 ticks in 10 frames. The
-- opponent stays GAP pixels ahead, takes no hits (its +0x83 is cleared as the hit pass starts, 0x07C600) and does not push (0xFF4105, 0xFF4505
-- hold the push pass off [ROM 0x0104D0]): these are misses, with nothing in the way.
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
local TRAVEL, GAP, HIT_PASS = os.getenv('PROBE_TRAVEL'), tonumber(os.getenv('PROBE_GAP') or 200), 0x07C600
local function s16(a) local v = u16(a); return v < 32768 and v or v - 65536 end
local trip                                                 -- the same, tick by tick
local function strikes(a)                                  -- the attack record in use while one of its attack boxes is out
  if u8(a + 0x82) == 0 or u16(a + 0x70) == 0 and s16(a + 0x72) <= 0 then return end
  local n = u8(a + 0x80) % 128; local l = trip.hits; if l[#l] and l[#l][2] == n and l[#l][4] == a then l[#l][3] = trip.t - trip.start + 1 else l[#l + 1] = {trip.t - trip.start + 1, n, trip.t - trip.start + 1, a} end
end
-- the objects in use, by the game's own two lists of them [ROM 0x003974, 0x0037C0]: newest first, each naming the one before it at +0x2C.
-- Nothing in a slot says that it is free: it keeps the frame, owner and place of what was there last
local function objects()
  local out = {}
  for _, l in ipairs({{0xFFDF14, 0xFFDF1C}, {0xFFDF00, 0xFFDF08}}) do
    local a = u32(l[1]); for _ = 1, math.min(u16(l[2]), 80) do if a < 0xFF7080 or a > 0xFFDBC0 then break end; out[#out + 1] = a; a = u32(a + 0x2C) end
  end
  table.sort(out, function(x, y) return x > y end); return out
end
local function mine(a) local up = a; for _ = 1, 20 do up = u32(up + 0x54); if up <= 0xFF5000 or up >= 0xFFE000 then break end end; return up == P1 end
local idle = {}                                            -- frames of what comes off somebody who only stands, crouches or jumps, as Cyclops's glints: no part of a move
local parts = {}                                           -- what an object had at every record: its sprite list, page, colours and boxes
local function part_of(a)
  local r, ids = u32(a + 0x34), {}; for k = 0, 7 do ids[#ids + 1] = ('%04X'):format(u16(a + 0x70 + 2 * k)) end
  local s = ('%06X:%02X:%02X%02X:%06X:%s'):format(u32(a + 0x40), u8(a + 0x47), u8(a + 0x48), u8(a + 0x4A), u32(a + 0x6C), table.concat(ids, ','))
  parts[r] = parts[r] or {}; parts[r][s] = (parts[r][s] or 0) + 1
end
local function say_parts(id)
  local l = {}; for r, ss in pairs(parts) do for s, n in pairs(ss) do l[#l + 1] = ('object|%d|%06X|%s|%d'):format(id, r, s, n) end end
  table.sort(l); for _, s in ipairs(l) do say(s) end
end
local states = {}                                          -- frame record -> {stance byte +0xA4 -> ticks}, for the push boxes
local function stance_of() local r, s = u32(P1 + 0x34), u8(P1 + 0xA4); states[r] = states[r] or {}; states[r][s] = (states[r][s] or 0) + 1 end
local function idles() for _, a in ipairs(objects()) do if mine(a) and u16(a + 2) ~= 0 then local r = u32(a + 0x34); idle[r] = true; if u16(a + 0x52) == states.id2 and r > 0 and r < 0x380000 and (r < 0x0FA000 or r >= 0x0FC000) then part_of(a) end end end end
local function say_states(id)
  local by = {}; for r, ss in pairs(states) do if r ~= 'id2' then for s, n in pairs(ss) do by[s] = by[s] or {}; by[s][#by[s] + 1] = ('%06X+%d'):format(r, n) end end end
  for s, l in pairs(by) do table.sort(l); say(('stance|%d|%d|%s'):format(id, s, table.concat(l, ' '))) end
end
local function add(path, a, safe, face)
  local s = ('%d:%d:%06X%s%s'):format((s16(a + 0x0C) - trip.x) * trip.side, s16(a + 0x10) - trip.y, u32(a + 0x34), safe and 's' or '', u8(a + 0x4B) ~= face and '~' or '')
  if path.last == s then path.n = path.n + 1 else if path.last then path[#path + 1] = path.last .. '*' .. path.n end; path.last, path.n = s, 1 end
end
local function finish(path) if path.last then path[#path + 1] = path.last .. '*' .. path.n; path.last = nil end; return table.concat(path, ' ') end
-- lead|character|name|air|motion|button|<x:y:record*ticks ...>: the jump up to the tick before the move, from the first tick that is not standing. x and y as in the travel line
local function lead(id, name, motion, button)
  local l, from = trip.before, 1; if not trip.start then return end
  for k, v in ipairs(l) do if v[2] == 0 and v[5] == 0 then from = k + 1 end end
  local out, last, n = {}, nil, 0
  for k = from, #l + 1 do local v = l[k]; local s = v and ('%d:%d:%06X%s'):format((v[1] - trip.x) * trip.side, v[2], v[3], v[4] ~= trip.face and '~' or '')
    if s == last then n = n + 1 else if last then out[#out + 1] = last .. '*' .. n end; last, n = s, 1 end end
  say(('lead|%d|%s|air|%s|%s|%s'):format(id, name, motion, button, table.concat(out, ' ')))
end
local function step()
  nb.mem.set_u8(W, 0xFF5118 - B, 0); nb.mem.set_u8(W, P1 + 0x211 - B, 0x90); nb.mem.set_u8(W, P1 + 0x105 - B, 2); nb.mem.set_u8(W, P2 + 0x105 - B, 2)
  local side = trip.side; nb.mem.set_u16(W, P2 + 0x0C - B, (s16(P1 + 0x0C) + GAP * side) % 65536)
  nb.step(1); trip.t = trip.t + 1; stance_of()
  local g = anim(P1)
  if not trip.start and trip.armed and (g >= 14 or trip.normal and g >= 8) then trip.start = trip.t; trip.x = trip.was or s16(P1 + 0x0C); trip.face = u8(P1 + 0x4B) end
  if not trip.start then trip.before[#trip.before + 1] = {s16(P1 + 0x0C), s16(P1 + 0x10) - trip.y, u32(P1 + 0x34), u8(P1 + 0x4B), g} end
  trip.was = s16(P1 + 0x0C); local other = anim(P2); if other >= 14 and other <= 18 then trip.touched = true end
  local rest = u32(P2 + 0x34) * 256 + u16(P2 + 0x3E); local stands = rest == trip.rest; trip.rest = rest
  if not trip.start then return end
  if stands and other < 14 then local l, n = trip.halts, trip.t - trip.start + 1; if l[#l] and l[#l][2] == n - 1 then l[#l][2] = n else l[#l + 1] = {n, n} end end
  local gap = (s16(P2 + 0x0C) - s16(P1 + 0x0C)) * side; trip.low, trip.high = math.min(trip.low, gap), math.max(trip.high, gap)
  if not trip.free then
    if g == 0 and trip.t - trip.start > 3 then trip.free = trip.t - trip.start else add(trip.path, P1, u8(P1 + 0x83) == 0, trip.face); strikes(P1) end
  end
  trip.alive = false
  local used = {}
  for _, a in ipairs(objects()) do local rec = u32(a + 0x34); used[a] = true
    if rec > 0 and rec < 0x380000 and u16(a + 2) ~= 0 and u16(a + 0x52) == trip.id2 and not trip.old[a] and (rec < 0x0FA000 or rec >= 0x0FC000) then  -- not the sparks and flashes everybody shares
      if mine(a) and (trip.live[a] or not idle[rec]) then local o = trip.live[a]
        if not o then o = {first = trip.t - trip.start + 1}; trip.live[a] = o; trip.things[#trip.things + 1] = o end
        add(o, a, u8(a + 0x82) == 0 or not (trip.live_now or {})[a], trip.face); if (trip.live_now or {})[a] then strikes(a) end; part_of(a); trip.alive = true
      end
    else trip.old[a] = rec > 0 and u16(a + 2) ~= 0 and trip.old[a] or nil; trip.live[a] = nil end   -- one that is always there, as Ken's flame, begins again when it had nothing to show
  end
  for a in pairs(trip.old) do if not used[a] then trip.old[a] = nil end end
  for a in pairs(trip.live) do if not used[a] then trip.live[a] = nil end end
end
local function tick()
  if trip then return step() end
  nb.mem.set_u8(W, P1 + 0x211 - B, 0x90); nb.mem.set_u8(W, P2 + 0x211 - B, 0x90)
  nb.step(1); if u16(P1 + 0x52) == states.id2 then stance_of() end
  if not run then return end
  local g, n = anim(P1); local r = u32(P1 + 0x34); local key = g .. '-' .. n
  if key ~= run.key then run.key = key; run.own[#run.own + 1] = {key, r, 0} end
  run.own[#run.own][3] = run.own[#run.own][3] + 1
  run.low = math.min(run.low, u8(P1 + METER))
  local used = {}
  for _, a in ipairs(objects()) do local rec = u32(a + 0x34); used[a] = true
    if rec > 0 and rec < 0x380000 and u16(a + 2) ~= 0 and u16(a + 0x52) == run.id2 then
      if mine(a) then
        local was = run.live[a]; run.live[a] = rec
        if was ~= rec and not run.seen[rec] and (not was or rec ~= was + 16) then run.seen[rec] = true; run.things[#run.things + 1] = rec end
      end
    end
  end
  for a in pairs(run.live) do if not used[a] then run.live[a] = nil end end
  run.t = run.t + 1
end
local function wait(n) for _ = 1, n do tick() end end

local function perform(motion, keys, air)
  local way, on, rest = motion:match('^(%d)/(%d+)/?(.*)$')     -- in a jump that way, the button two ticks after that tick of it, and the motion just before
  if way then motion = rest == '' and '5' or rest
    hold(pad(way)); wait(5); release(); nb.input.commit(); wait(math.max(0, on - 4 - (({['360'] = 7, x5 = 18})[motion] or 2 * #motion)))
  elseif air then hold(pad('8')); wait(5); release(); nb.input.commit(); wait(16) end
  local idle0 = 0
  local names = {}; for _, b in ipairs(keys) do names[#names + 1] = 'p1 fire ' .. b end
  local function press(dir) local l = pad(dir); for _, k in ipairs(names) do l[#l + 1] = k end; hold(l) end
  if trip then trip.armed = true end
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
  if trip then for _ = 1, 400 do tick(); if trip.free and (not trip.alive or trip.t - trip.start > trip.free + 150) then break end end; run = nil; return end
  for i = 1, 260 do                                        -- until standing again for 12 ticks, 260 at most
    tick(); local g, n = anim(P1); idle0 = (g == 0 and n == 0) and idle0 + 1 or 0
    if i > 30 and idle0 >= 12 then break end
  end
  local out = run; run = nil; return out
end

local OTHER = tonumber(os.getenv('PROBE_OTHER') or '')      -- a character number: only save fight.nbs, with that one picked by player two instead of Ryu. Writing the number
                                                            -- into +0x52 is not enough: +0xAA, +0xB4, +0x252 and others stay Ryu's, and hits miss
local function measure(id, dir)
  assert(nb.state.load(dir .. '/select.nbs')); nb.step(60)
  for k in WALK[id]:gmatch('%S+') do tap('p1 ' .. k) end
  if OTHER then for k in ('left ' .. WALK[OTHER]):gmatch('%S+') do tap('p2 ' .. k) end end      -- player two begins on Ryu, one to the right of where player one begins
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
  nb.mem.set_u8(W, P1 + METER - B, LEVELS); nb.step(20); nb.state.save(dir .. '/fight.nbs'); local id2 = u16(P1 + 0x52); states = {id2 = id2}
  if OTHER then say(('against|%d|%d'):format(id, u16(P2 + 0x52) / 2)); return end
  if TRAVEL then
    local list = {}; for line in io.lines(TRAVEL) do list[#list + 1] = line end
    for _, l in ipairs(os.getenv('PROBE_NORMALS') == '0' and {} or {'Standing|ground|5', 'Crouching|ground|2', 'Jumping|air|5'}) do local n, w, m = l:match('(.*)|(.*)|(.*)')
      list[#list + 1] = ('%d|%s|normal|%s|%s|P K|'):format(id, n, w, m) end
    for _, dir8 in ipairs({'5', '2', '8'}) do assert(nb.state.load(dir .. '/fight.nbs')); hold(pad(dir8))
      for _ = 1, 240 do nb.mem.set_u8(W, 0xFF5118 - B, 0); nb.step(1); idles() end; release(); nb.input.commit() end
    for _, line in ipairs(list) do
      local n, name, kind, where, motions, bs = line:match('^(%d+)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|')
      if n and (tonumber(n) == id or id == 18 and n == '11') then
        for _, stance in ipairs({'ground', 'air'}) do if where == 'both' or where == stance then
          local list = {}; for m in motions:gmatch(motions:find('LP') and '.+' or '%S+') do for w in bs:gmatch('%S+') do
            for _, b in ipairs(w == 'P' and {'LP', 'MP', 'HP'} or w == 'K' and {'LK', 'MK', 'HK'} or {w}) do list[#list + 1] = {m, b} end end end
          for _, c in ipairs(list) do
            assert(nb.state.load(dir .. '/fight.nbs'))
            local side = u16(P1 + 0x0C) < u16(P2 + 0x0C) and 1 or -1
            trip = {t = 0, side = side, x = 0, y = s16(P1 + 0x10), id2 = u16(P1 + 0x52), path = {}, before = {}, things = {}, live = {}, old = {}, hits = {}, halts = {}, normal = kind == 'normal', low = 9999, high = -9999}
            for _, a in ipairs(objects()) do if u32(a + 0x34) > 0 and u16(a + 2) ~= 0 then trip.old[a] = true end end
            for _ = 1, tonumber(os.getenv('PROBE_WAIT') or 40) do step() end                                 -- the camera settles between the two
            perform(c[1], buttons(c[2]), stance == 'air')
            local things = {}; for _, o in ipairs(trip.things) do things[#things + 1] = ('%d;%s'):format(o.first, finish(o)) end
            local hits = {}; for _, h in ipairs(trip.hits) do hits[#hits + 1] = ('%d-%d:%d%s'):format(h[1], h[3], h[2], h[4] == P1 and '' or 'p') end
            local halts = ''; for _, h in ipairs(trip.halts) do halts = halts .. (',halt=%d-%d'):format(h[1], h[2]) end
            say(('travel|%d|%s|%s|%s|%s|F=%s|gap=%d,%d%s|hits=%s|%s|%s'):format(id, name, stance, c[1], c[2], trip.free or '-', trip.low, trip.high, (trip.touched and ',touched' or '') .. halts, table.concat(hits, ','), trip.start and finish(trip.path) or 'none', table.concat(things, ',')))
            if stance == 'air' then lead(id, name, c[1], c[2]) end
            trip = nil; release(); nb.input.commit()
          end
        end end
      end
    end
    say_parts(id); return say_states(id)
  end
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
  say_states(id)
end

nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  local only = tonumber(os.getenv('PROBE_ONLY') or '')
  if TRAVEL then nb.dbg.on_exec(HIT_PASS, function() if trip then nb.mem.set_u8(W, P2 + 0x83 - B, 0)
    trip.live_now = {}                                       -- everything of the first side that this tick's hit pass looks at
    for i = 0, math.min(u16(0xFFE270), 80) - 1 do trip.live_now[u32(u32(0xFFE274) + 4 * i)] = true end end end) end
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for id = 0, 18 do if WALK[id] and (only and id == only or not only and id % parts == part % parts) then measure(id, dir) end end
  say('done|' .. part)
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmvsf-specials')

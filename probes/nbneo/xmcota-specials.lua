-- xmcota-specials.lua: perform every motion with every button, on the ground, in the air and up close, and print what each fighter of
-- X-Men: Children of the Atom plays. Made from xmvsf-specials.lua, where the method is explained.
--
--   for k in 0 1 2 3 4 5 6 7 8 9 10 11 12; do (cd <nbneo-rr checkout> && PROBE_ONLY=$k PROBE_TMP=<new dir $k> NBNEO_RECORD_ON_ARRIVAL=1 SDL_AUDIODRIVER=dummy \
--     SDL_VIDEODRIVER=offscreen env -u DISPLAY timeout 110 ./build/nbneo-gui --set xmcota --rom-dir <roms> --config <new dir $k>/nbneo.conf --state-dir <new dir $k> \
--     --exit-on-script-error --script <gouki>/probes/nbneo/xmcota-specials.lua 2>&1 | grep '^xmcota| ' > part$k.txt) & done; wait
--   cat part*.txt | grep -v 'done|' | LC_ALL=C sort > games/xmcota/sources/specials.txt && python3 tools/xmvsf_specials.py --game xmcota
-- About 40 seconds, one process a fighter. PASS: 13 "ready ... true" lines, 4,472 "special" lines, no ERR; then the tool's own line.
--
-- special|character|ground, air or near|motion|buttons|meter used, of 142|own: group-number:first record+ticks ...|things: records ...
-- An "own" entry begins when the animation's number changes, or when the frame is not the one the last frame names as its next: some
-- moves set the frame and leave the number as it was. "after 236" = once Spiral's swords are out, "hurt 214" = with less health, ST = Start.
-- PROBE_TRAVEL=<the file tools/xmcota_travel.py --list writes>: those performances tick by tick, on a stage, about 5 seconds with one process a fighter:
--   cat part*.txt | grep -v 'done|' > all.txt; python3 tools/xmcota_travel.py --gather all.txt; python3 tools/xmcota_travel.py
--   PASS: 13 "ready ... true", 450 "travel" lines, none of them "|none|", no ERR, the same twice; then the tool's own line.
--   PROBE_WAIT=53 (begin 13 ticks later) and PROBE_GAP=120 (the opponent nearer) are the two others for its --varies.
-- travel|character|move|ground or air|motion|button|F=ticks until it stands again, - = not within 400|gap=smallest,largest[,touched groups the opponent played][,halt=ticks the opponent
--   stood still]|hits=first-last tick:attack number[p],...|path|things; p = something it threw. path = dx:dy:frame[s][~]*ticks from where it stood on the floor (Magneto bobs above and below it), s = it cannot be hit (+0x84 is 0),
--   ~ = it faces the other way. things = first tick;path of the same kind, but with the PICTURE record it shows (+0x40), and s = it cannot hit
-- object|character|frame|picture:graphics page:8 box ids|ticks. stance|character|byte +0xA2|frames seen with it
-- The game skips no tick and adds none for this (0xFF4824 = 0 [ROM 0x00367E]). The opponent stays GAP pixels ahead, takes no hits (+0x84) and pushes nobody (+0x10A counts down to it [ROM 0x00A010]).
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM; the addresses below are this game's
local W, B = vsav.view(), 0xFF0000
local function say(s) io.stderr:write('xmcota| ' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function u32(a) return nb.mem.u32(W, a - B) end
local P1, P2, METER, FULL_METER, HEALTH = 0xFF4000, 0xFF4400, 0x195, 0x8E, 0x8F
local function fighting() return u8(0xFF4800) == 4 end
local function anim(base) return u8(base + 0x56) / 2, u8(base + 0x57) / 2 end
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end

local WALK = {[0] = '', [1] = 'down', [2] = 'left down', [3] = 'left', [4] = 'left left', [5] = 'left left down', [6] = 'left left left', [7] = 'right down',
  [8] = 'right', [9] = 'right right', [10] = '', [11] = '', [12] = ''}
-- digits = the numeric pad facing right; [n] = held for 70 frames first; x5 = the button five times; 5 = the buttons alone
local FULL = {'LP', 'MP', 'HP', 'LK', 'MK', 'HK', 'PP', 'KK', 'PPP', 'KKK'}
local ONE, PAIR = {'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}, {'PPP', 'KKK', 'LP+LK', 'LP+MK', 'LP+HK', 'MP+LK', 'MP+MK', 'MP+HK', 'HP+LK', 'HP+MK', 'HP+HK', 'PP', 'KK'}
local PLANS = {
  ground = {{'236', FULL}, {'236', {'HP+HK', 'ST'}}, {'after 236', FULL}, {'hurt 214', FULL}, {'66', ONE}, {'236236', ONE}, {'623623', ONE}, {'2', ONE}, {'6', {'LP+LK', 'MP+MK', 'HP+HK'}}, {'214', FULL}, {'623', FULL}, {'421', FULL}, {'41236', FULL}, {'63214', FULL}, {'632', FULL}, {'360', FULL},
    {'[4]6', ONE}, {'[2]8', ONE}, {'x5', ONE}, {'5', PAIR}, {'656', {'HP+HK', 'LP+LK', 'LP+HK', 'LP+MK', 'HP+LK', 'HP+MK', 'MP+MK'}}, {'LP LP 6 LK HP', {'-'}}},
  air = {{'6', {'LP+LK', 'MP+MK', 'HP+HK'}}, {'236', FULL}, {'214', FULL}, {'623', FULL}, {'421', FULL}, {'896', ONE}, {'41236', FULL}, {'63214', FULL}, {'360', ONE}, {'2', ONE}, {'x5', ONE}, {'5', PAIR}},
  near = {{'236', FULL}, {'214', FULL}, {'623', FULL}, {'41236', FULL}, {'63214', FULL}, {'632', FULL}, {'360', FULL}, {'[2]8', ONE}},
}
local ID = {LP = 1, MP = 2, HP = 3, LK = 4, MK = 5, HK = 6, ST = 7}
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
local TRAVEL, GAP, HIT_PASS = os.getenv('PROBE_TRAVEL'), tonumber(os.getenv('PROBE_GAP') or 200), 0x014F4A
local function s16(a) local v = u16(a); return v < 32768 and v or v - 65536 end
local trip                                                 -- the same, tick by tick
local function strikes(a)                                  -- the attack record in use while one of its attack boxes is out
  if u8(a + 0x83) == 0 or u16(a + 0x70) == 0 and s16(a + 0x72) <= 0 then return end
  local n = u8(a + 0x80) % 128; local l = trip.hits; if l[#l] and l[#l][2] == n and l[#l][4] == a then l[#l][3] = trip.t - trip.start + 1 else l[#l + 1] = {trip.t - trip.start + 1, n, trip.t - trip.start + 1, a} end
end
-- the objects in use, by the game's own two lists of them [ROM 0x002980, 0x002ABC]: newest first, each naming the one before it at +0x2C.
-- Nothing in a slot says that it is free: it keeps the frame, owner and place of what was there last
local function objects()
  local out = {}
  for _, l in ipairs({{0xFFD204, 0xFFD20C}, {0xFFD20E, 0xFFD216}}) do
    local a = u32(l[1]); for _ = 1, math.min(u16(l[2]), 112) do if a < 0xFF5004 or a >= 0xFFD204 then break end; out[#out + 1] = a; a = u32(a + 0x2C) end
  end
  table.sort(out, function(x, y) return x > y end); return out
end
local function mine(a) local up = a; for _ = 1, 20 do up = u32(up + 0x52); if up < 0xFF5004 or up >= 0xFFD204 then break end end; return up == P1 end
local idle = {}                                            -- frames of what comes off somebody who only stands, crouches or jumps: no part of a move
local parts = {}                                           -- what an object had at every record: its picture record, page and boxes
local function part_of(a)
  local r, ids = u32(a + 0x34), {}; for k = 0, 7 do ids[#ids + 1] = ('%04X'):format(u16(a + 0x70 + 2 * k)) end
  local s = ('%06X:%04X:%s'):format(u32(a + 0x40) % 0x1000000, u16(a + 0x48), table.concat(ids, ','))
  parts[r] = parts[r] or {}; parts[r][s] = (parts[r][s] or 0) + 1
end
local function say_parts(id)
  local l = {}; for r, ss in pairs(parts) do for s, n in pairs(ss) do l[#l + 1] = ('object|%d|%06X|%s|%d'):format(id, r, s, n) end end
  table.sort(l); for _, s in ipairs(l) do say(s) end
end
local states = {}                                          -- frame record -> {stance byte +0xA2 -> ticks}, for the push boxes
local function stance_of() local r, s = u32(P1 + 0x34), u8(P1 + 0xA2); states[r] = states[r] or {}; states[r][s] = (states[r][s] or 0) + 1 end
local function idles() for _, a in ipairs(objects()) do if mine(a) then local r = u32(a + 0x34); idle[r] = true; if r > 0 and r < 0x380000 then part_of(a) end end end end
local function say_states(id)
  local by = {}; for r, ss in pairs(states) do if r ~= 'id2' then for s, n in pairs(ss) do by[s] = by[s] or {}; by[s][#by[s] + 1] = ('%06X+%d'):format(r, n) end end end
  for s, l in pairs(by) do table.sort(l); say(('stance|%d|%d|%s'):format(id, s, table.concat(l, ' '))) end
end
local function add(path, a, safe, face, shown)
  local s = ('%d:%d:%06X%s%s'):format((s16(a + 0x0C) - trip.x) * trip.side, s16(a + 0x10) - trip.y, shown or u32(a + 0x34), safe and 's' or '', u8(a + 0x4D) ~= face and '~' or '')
  if path.last == s then path.n = path.n + 1 else if path.last then path[#path + 1] = path.last .. '*' .. path.n end; path.last, path.n = s, 1 end
end
local function finish(path) if path.last then path[#path + 1] = path.last .. '*' .. path.n; path.last = nil end; return table.concat(path, ' ') end
-- lead|character|name|air|motion|button|<x:y:record*ticks ...>: the jump up to the tick before the move, from the first tick that is not standing. x and y as in the travel line
local function lead(id, name, motion, button)
  local l, from = trip.before, 1; if not trip.start then return end
  for k, v in ipairs(l) do if math.abs(v[2]) < 4 and v[5] == 0 then from = k + 1 end end
  local out, last, n = {}, nil, 0
  for k = from, #l + 1 do local v = l[k]; local s = v and ('%d:%d:%06X%s'):format((v[1] - trip.x) * trip.side, v[2], v[3], v[4] ~= trip.face and '~' or '')
    if s == last then n = n + 1 else if last then out[#out + 1] = last .. '*' .. n end; last, n = s, 1 end end
  say(('lead|%d|%s|air|%s|%s|%s'):format(id, name, motion, button, table.concat(out, ' ')))
end
local function step()
  nb.mem.set_u8(W, 0xFF4824 - B, 0); nb.mem.set_u8(W, P1 + 0x191 - B, HEALTH); nb.mem.set_u16(W, P1 + 0x10A - B, 2); nb.mem.set_u16(W, P2 + 0x10A - B, 2)
  local side = trip.side; nb.mem.set_u16(W, P2 + 0x0C - B, (s16(P1 + 0x0C) + GAP * side) % 65536)
  nb.step(1)
end
-- Called as the hit pass starts, when both fighters and everything they made have moved. Not after nb.step: a frame ends in the middle of a tick here, between
-- the two fighters, and the game lets the other one go first every other tick [ROM 0x006D9A], so what is read then is of two ticks [MEASURED].
local function sample()
  local side = trip.side; trip.t = trip.t + 1; stance_of()
  local g, n = anim(P1)
  if not trip.start and trip.armed and (trip.anims[g .. '-' .. n] or trip.anims[('%06X'):format(u32(P1 + 0x34))]) then trip.start = trip.t; trip.x = trip.was or s16(P1 + 0x0C); trip.face = u8(P1 + 0x4D) end
  if not trip.start then trip.before[#trip.before + 1] = {s16(P1 + 0x0C), s16(P1 + 0x10) - trip.y, u32(P1 + 0x34), u8(P1 + 0x4D), g} end
  trip.was = s16(P1 + 0x0C); local other = anim(P2)
  local rest = u32(P2 + 0x34) * 256 + u16(P2 + 0x3E); local stands = rest == trip.rest; trip.rest = rest
  if not trip.start then return end
  if other ~= 0 then trip.touched = trip.touched or {}; trip.touched[other] = true end
  if stands and other == 0 then local l, n = trip.halts, trip.t - trip.start + 1; if l[#l] and l[#l][2] == n - 1 then l[#l][2] = n else l[#l + 1] = {n, n} end end
  local gap = (s16(P2 + 0x0C) - s16(P1 + 0x0C)) * side; trip.low, trip.high = math.min(trip.low, gap), math.max(trip.high, gap)
  if not trip.free then
    if g == 0 and trip.t - trip.start > 3 then trip.free = trip.t - trip.start else add(trip.path, P1, u8(P1 + 0x84) == 0, trip.face); strikes(P1) end
  end
  trip.alive = false
  local used, now = {}, trip.live_now or {}
  for _, a in ipairs(objects()) do local rec = u32(a + 0x34); used[a] = true
    if rec > 0 and rec < 0x380000 and u32(a + 0x40) % 0x1000000 > 0 and not trip.old[a] then
      if mine(a) and (trip.live[a] or not idle[rec]) then local o = trip.live[a]
        if not o then o = {first = trip.t - trip.start + 1}; trip.live[a] = o; trip.things[#trip.things + 1] = o end
        add(o, a, u8(a + 0x83) == 0 or not now[a] or u16(a + 0x70) == 0 and s16(a + 0x72) <= 0, trip.face, u32(a + 0x40) % 0x1000000); if now[a] then strikes(a) end; part_of(a); trip.alive = true
      end
    else trip.old[a] = rec > 0 and trip.old[a] or nil; trip.live[a] = nil end
  end
  for a in pairs(trip.old) do if not used[a] then trip.old[a] = nil end end
  for a in pairs(trip.live) do if not used[a] then trip.live[a] = nil end end
end
local function tick()
  if trip then return step() end
  nb.mem.set_u8(W, P1 + 0x191 - B, HEALTH); nb.mem.set_u8(W, P2 + 0x191 - B, HEALTH)
  nb.step(1); if u16(P1 + 0x50) == states.id2 then stance_of() end
  if not run then return end
  local g, n = anim(P1); local r = u32(P1 + 0x34); local key = g .. '-' .. n
  local jumped = run.rec and r ~= run.rec and r ~= run.next; run.rec, run.next = r, u32(P1 + 0x38)   -- some moves set the frame and leave the numbers as they were
  if key ~= run.key or jumped then run.key = key; run.own[#run.own + 1] = {key, r, 0} end
  run.own[#run.own][3] = run.own[#run.own][3] + 1
  run.low = math.min(run.low, u8(P1 + METER))
  local used = {}
  for _, a in ipairs(objects()) do local rec = u32(a + 0x34); used[a] = true
    if rec > 0 and rec < 0x380000 and u16(a + 0x50) == run.id2 then
      if mine(a) then
        local was = run.live[a]; run.live[a] = rec
        if was ~= rec and not run.seen[rec] and (not was or rec ~= was + 8) then run.seen[rec] = true; run.things[#run.things + 1] = rec end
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
  local names = {}; for _, b in ipairs(keys) do names[#names + 1] = b == 7 and 'p1 start' or 'p1 fire ' .. b end
  local function press(dir) local l = pad(dir); for _, k in ipairs(names) do l[#l + 1] = k end; hold(l) end
  if trip then trip.armed = true end
  run = {own = {}, things = {}, live = {}, seen = {}, low = FULL_METER, t = 0, id2 = u16(P1 + 0x50)}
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
    if f % 60 == 0 and not fighting() then tap('p1 fire 1'); tap('p2 fire 1') end
    if id > 9 and not fighting() then nb.mem.set_u16(W, P1 + 0x50 - B, id * 2) end
    nb.step(1); f = f + 1
    if f % 20 == 0 and fighting() and u8(P1 + 0x56) == 0 and u8(P2 + 0x56) == 0 then
      nb.state.save(dir .. '/fight.nbs'); nb.hold('p1 fire 1'); nb.hold('p2 fire 1'); nb.input.commit()
      local a, b = false, false
      for _ = 1, 8 do nb.step(1); a = a or anim(P1) == 7; b = b or anim(P2) == 7 end
      nb.unhold('p1 fire 1'); nb.unhold('p2 fire 1'); nb.input.commit(); assert(nb.state.load(dir .. '/fight.nbs')); ready = a and b
    end
  end
  say(('ready|%d|%s'):format(id, tostring(ready and u8(P1 + 0x51) / 2 == id)))
  if not ready then return end
  nb.mem.set_u8(W, P1 + METER - B, FULL_METER); nb.step(20); nb.state.save(dir .. '/fight.nbs'); local id2 = u16(P1 + 0x50); states = {id2 = id2}
  if OTHER then say(('against|%d|%d'):format(id, u16(P2 + 0x50) / 2)); return end
  if TRAVEL then
    for _, dir8 in ipairs({'5', '2', '8'}) do assert(nb.state.load(dir .. '/fight.nbs')); hold(pad(dir8))
      for _ = 1, 240 do nb.mem.set_u8(W, 0xFF4824 - B, 0); nb.step(1); idles() end; release(); nb.input.commit() end
    for line in io.lines(TRAVEL) do
      local n, name, stance, motion, button, anims = line:match('^(%d+)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)$')
      if tonumber(n) == id then
        assert(nb.state.load(dir .. '/fight.nbs')); local before, rest = motion:match('^(%a+) (%d+)$')
        if before == 'after' then perform('63214', MANY.PP, false); nb.mem.set_u8(W, P1 + METER - B, FULL_METER) elseif before == 'hurt' then HEALTH = 0x40 end
        local side = u16(P1 + 0x0C) < u16(P2 + 0x0C) and 1 or -1
        trip = {t = 0, side = side, x = 0, y = 468, path = {}, before = {}, things = {}, live = {}, old = {}, hits = {}, halts = {}, anims = {}, low = 9999, high = -9999}
        for k in anims:gmatch('%S+') do trip.anims[k] = true end
        if before ~= 'after' then for _, a in ipairs(objects()) do if u32(a + 0x34) > 0 then trip.old[a] = true end end end      -- Spiral's swords are part of what follows
        for _ = 1, tonumber(os.getenv('PROBE_WAIT') or 40) do step() end                                 -- the camera settles between the two
        perform(rest or motion, buttons(button), stance == 'air'); HEALTH = 0x8F
        local things = {}; for _, o in ipairs(trip.things) do things[#things + 1] = ('%d;%s'):format(o.first, finish(o)) end
        local hits = {}; for _, h in ipairs(trip.hits) do hits[#hits + 1] = ('%d-%d:%d%s'):format(h[1], h[3], h[2], h[4] == P1 and '' or 'p') end
        local halts = ''; for _, h in ipairs(trip.halts) do halts = halts .. (',halt=%d-%d'):format(h[1], h[2]) end
        if trip.touched then local l = {}; for g in pairs(trip.touched) do l[#l + 1] = g end; table.sort(l); halts = ',touched ' .. table.concat(l, ' ') .. halts end
        say(('travel|%d|%s|%s|%s|%s|F=%s|gap=%d,%d%s|hits=%s|%s|%s'):format(id, name, stance, motion, button, trip.free or '-', trip.low, trip.high, halts, table.concat(hits, ','), trip.start and finish(trip.path) or 'none', table.concat(things, ',')))
        if stance == 'air' then lead(id, name, motion, button) end
        trip = nil; release(); nb.input.commit()
      end
    end
    say_parts(id); return say_states(id)
  end
  for _, stance in ipairs({'ground', 'air', 'near'}) do for _, plan in ipairs(PLANS[stance]) do for _, b in ipairs(plan[2]) do
    assert(nb.state.load(dir .. '/fight.nbs'))
    if stance == 'near' then
      local x1, x2 = u16(P1 + 0x0C), u16(P2 + 0x0C); nb.mem.set_u16(W, P2 + 0x0C - B, x1 + (x1 < x2 and 52 or -52)); nb.step(3)
    end
    local before, motion = plan[1]:match('^(%a+) (%d+)$')
    if before == 'after' then perform('63214', MANY.PP, false); nb.mem.set_u8(W, P1 + METER - B, FULL_METER)   -- Spiral's swords have to be out
    elseif before == 'hurt' then HEALTH = 0x40 end
    local r = perform(motion or plan[1], buttons(b), stance == 'air'); HEALTH = 0x8F; local own, things = {}, {}
    for _, o in ipairs(r.own) do own[#own + 1] = ('%s:%06X+%d'):format(o[1], o[2], o[3]) end
    for _, o in ipairs(r.things) do things[#things + 1] = ('%06X'):format(o) end
    say(('special|%d|%s|%s|%s|%d|%s|%s'):format(id, stance, plan[1], b, FULL_METER - r.low, table.concat(own, ' '), table.concat(things, ' ')))
  end end end
  say_states(id)
end

nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  local only = tonumber(os.getenv('PROBE_ONLY') or '')
  if TRAVEL then nb.dbg.on_exec(HIT_PASS, function() if trip then nb.mem.set_u8(W, P2 + 0x84 - B, 0)
    trip.live_now = {}                                       -- everything of the first side that this tick's hit pass looks at
    for i = 0, math.min(u16(0xFFD4E4), 113) - 1 do trip.live_now[u32(u32(0xFFD4E8) + 4 * i)] = true end end; sample() end) end
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for id = 0, 12 do if WALK[id] and (only and id == only or not only and id % parts == part % parts) then measure(id, dir) end end
  say('done|' .. part)
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmcota-specials')

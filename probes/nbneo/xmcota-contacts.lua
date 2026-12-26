-- X-Men: Children of the Atom: what both sides do from the first contact of a move until both can act again, hit, blocked and thrown, at many distances.
--   python3 tools/xmcota_travel.py --list <list>       # the moves and how each begins
--   PROBE_TMP=<the directory of one character that xmcota-specials.lua left its fight.nbs in> PROBE_TRAVEL=<list> PROBE_PART=0/2 NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-contacts.lua 2>&1 | grep -a '^contact|\|^press|\|^ERR' > <number>-0.txt      # and 1/2; once per character
--   PROBE_FROM, PROBE_TO, PROBE_BY: distances. PASS: no ERR line, the same twice, and python3 tools/xmcota_contacts.py exits 0 on what all of them wrote.
--   PROBE_PRESS=early tries the attacker's from the contact on: a move that a punch can follow at once, a chain. PROBE_PRESS=down crouches instead, which chains with nothing.
--   PROBE_PRESS=1 presses light punch around the tick each side is said to be free on, and prints press| lines instead: the first tick a new move shows.
-- contact|character|move|ground or air|motion|button|hit, block or throw|at=tick of the move|d=pixels apart when it began|attacker's ticks|the other one's ticks
-- press|character|move|ground or air|button|hit, block or throw|attacker's last stuck tick,the tick a new move showed|the same of the other one
-- A tick is the word +0x06 * 256 + the byte +0xA0 (0 = free, 2 = walking, 16 = falling and free, 1C = guard, 20 and more = attacking, 28 = down, 1A = getting up, C00 = hit, 800 = held), then f = frozen by the contact (+0x82), a = an attack box is out,
-- ^ = off the ground, g = guarding for good (+0x19A). Equal ticks in a row are written once, with *how many. The opponent is the one of fight.nbs, who stands still or guards.
-- Everything is read as the hit pass starts: a frame of the emulator ends in the middle of a tick here.
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')      -- memory, inputs and lists; none of its addresses
local W, B, P, say, u8, u16, s16, u32, runs = X.W, X.B, X.P, X.say, X.u8, X.u16, X.s16, X.u32, X.runs
local DIR, PRESS, DOWN, FLOOR = os.getenv('PROBE_TMP'), os.getenv('PROBE_PRESS'), os.getenv('PROBE_PRESS') == 'down', 468
local function env(n, d) return tonumber(os.getenv(n) or d) end
local function code(p) return u16(p + 0x06) * 256 + u8(p + 0xA0) end
local function word(p)
  local out = u8(p + 0x83) > 0 and (u16(p + 0x70) > 0 or s16(p + 0x72) > 0)
  return ('%X%s%s%s%s'):format(code(p), u8(p + 0x82) > 0 and 'f' or '', out and 'a' or '', s16(p + 0x10) < FLOOR and '^' or '', u8(p + 0x19A) > 0 and 'g' or '')
end
-- something of the first side that can still hit. The two lists of objects: [ROM 0x002980, 0x002ABC]
local function busy()
  for _, l in ipairs({{0xFFD204, 0xFFD20C}, {0xFFD20E, 0xFFD216}}) do
    local a = u32(l[1]); for _ = 1, math.min(u16(l[2]), 112) do if a < 0xFF5004 or a >= 0xFFD204 then break end
      if u8(a + 0x83) > 0 and (u16(a + 0x70) > 0 or s16(a + 0x72) > 0) and u32(a + 0x34) > 0 then return true end; a = u32(a + 0x2C) end
  end
end
local now
local function look()
  now = {w = {word(P[1]), word(P[2])}, c = {code(P[1]), code(P[2])}, x = {s16(P[1] + 0x0C), s16(P[2] + 0x0C)}, r = {u32(P[1] + 0x34), u32(P[2] + 0x34)}, g = {u8(P[1] + 0x56) / 2, u8(P[2] + 0x56) / 2},
    n = u8(P[1] + 0x57) / 2, f = u8(P[1] + 0x82), busy = busy()}
end
local function step(n) for _ = 1, n or 1 do nb.mem.set_u8(W, 0xFF4824 - B, 0); nb.mem.set_u8(W, P[1] + 0x195 - B, 0x8E); nb.step(1) end end
local function stuck(c, w) return c >= 0x800 or c == 0x1A or c == 0x28 or w:find('g') end
local NORMAL = {[7] = true, [8] = true, [15] = true, [16] = true, [17] = true, [18] = true}

-- one performance from the saved moment of a distance. guard = {from tick, keys}: player two holds them. tap = {who, tick}
local function play(moment, m, guard, tap)
  assert(nb.state.load(moment)); X.hold()
  local r, quiet, was = {own = {}, other = {}, frames = {}, guard = guard}, 0, nil
  if m.hurt then nb.mem.set_u8(W, P[1] + 0x191 - B, 0x40) end
  for t = 1, 420 do
    local two = {}; if guard and t >= guard[1] then for _, k in ipairs(guard[2]) do two[#two + 1] = k end end
    if tap and t >= tap[2] and t < tap[2] + 2 then two[#two + 1] = 'p' .. tap[1] .. (DOWN and ' down' or ' fire 1') end
    if tap and tap[1] == 2 and t >= tap[2] - 1 then two = t < tap[2] and {} or {DOWN and 'p2 down' or 'p2 fire 1'} end
    X.hold(m.keys[t] or {}, two); step()
    if not r.start and t > m.late and (m.throw and now.c[1] >= 0x400 or not m.throw and (m.anims[now.g[1] .. '-' .. now.n] or m.anims[('%06X'):format(now.r[1])])) then r.start, r.apart = t, was and was[2] - was[1] or 0 end
    was = now.x; r.frames[t] = now.r
    if not r.hit and (now.c[2] >= 0x800 or now.w[2]:find('g')) then r.hit = t; r.how = now.c[2] >= 0x800 and now.c[2] < 0xC00 and 'throw' or now.c[2] >= 0xC00 and 'hit' or 'block' end
    if r.hit then r.own[#r.own + 1], r.other[#r.other + 1] = now.w[1], now.w[2]
      if tap and t == tap[2] + 1 then r.g = now.g[tap[1]]; return r end
      quiet = now.c[1] == 0 and (now.c[2] == 0 or r.guard and not stuck(now.c[2], now.w[2])) and now.f == 0 and not now.busy and quiet + 1 or 0
      if quiet > 6 then r.done = true; break end
    elseif r.start and now.g[1] == 0 and t > r.start + 5 and not now.busy then break
    elseif not r.start and t > #m.keys + 6 then break end
    if u8(P[2] + 0x191) < 48 then nb.mem.set_u8(W, P[2] + 0x191 - B, 0x8F) end
  end
  return r
end

-- the first tick on which a light punch of either side shows, as the nth from the contact on, beside the last tick of being stuck
local function press(moment, m, r)
  local out = {}
  for who, l in ipairs({r.own, r.other}) do
    local last = 1; for i, w in ipairs(l) do local c = tonumber(w:match('^%x+'), 16); if c >= 0x400 or c >= 0x20 or c == 0x1A or w:find('g') then last = i end end
    local shows
    for i = PRESS == 'early' and who == 1 and 2 or math.max(1, last - 1), math.min(last + 40, #l) do                 -- pressed on the tick before, to show on the ith
      local t = r.hit - 1 + i - 1; local q = play(moment, m, r.guard, {who, t})
      if q.g and (DOWN or NORMAL[q.g]) and q.frames[t + 1] and r.frames[t + 1] and q.frames[t + 1][who] ~= r.frames[t + 1][who] then shows = i; break end
    end
    out[who] = ('%d,%s'):format(last, shows or '-')
  end
  return table.concat(out, '|')
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(DIR .. '/fight.nbs')); nb.dbg.on_exec(0x014F4A, look); step(2)
    local id, moments = u16(P[1] + 0x50) / 2, {}
    for d = env('PROBE_FROM', 44), env('PROBE_TO', 284), env('PROBE_BY', 12) do
      assert(nb.state.load(DIR .. '/fight.nbs')); X.hold()
      nb.mem.set_u16(W, P[1] + 0x0C - B, 384 - math.floor(d / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, 384 + math.ceil(d / 2)); step(40)
      moments[#moments + 1] = ('%s/apart%s-%d.nbs'):format(DIR, (os.getenv('PROBE_PART') or '0'):sub(1, 1), d); assert(nb.state.save(moments[#moments]))
    end
    local list, part, parts = {}, (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)')
    for line in io.lines(os.getenv('PROBE_TRAVEL')) do
      local n, name, stance, motion, button, anims = line:match('^(%d+)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)$')
      local before, rest = (motion or ''):match('^(%a+) (%d+)$')
      if tonumber(n) == id and before ~= 'after' then                         -- Spiral's sword moves need the swords out first: not measured
        local m = {name = name, stance = stance, motion = motion, button = button, anims = {}, hurt = before == 'hurt', late = stance == 'air' and X.wait({name, stance, rest or motion, button}) or 0}
        for k in anims:gmatch('%S+') do m.anims[k] = true end
        m.keys = X.script(1, {name, stance, rest or motion, button}, 0); list[#list + 1] = m
      end
    end
    for _, b in ipairs({'MP', 'HP', 'MK', 'HK'}) do list[#list + 1] = {name = 'Throw', stance = 'ground', motion = '6', button = b, throw = true, late = 0, keys = X.script(1, {'Throw', 'ground', '6', b}, 0)} end
    for k, m in ipairs(list) do if k % parts == tonumber(part) then
      local reached, missed = false, 0
      for _, moment in ipairs(moments) do if missed >= (reached and 2 or m.stance == 'air' and 99 or 5) or m.throw and reached then break end      -- out of reach
        local r = play(moment, m); if r.hit then reached, missed = true, 0 else missed = missed + 1 end
        for pass = 1, 2 do
          if r.hit and r.start and r.hit >= r.start - 1 and r.done and r.apart > 0 then
            if PRESS then say(('press|%d|%s|%s|%s|%s|%s'):format(id, m.name, m.stance, m.button, r.how, press(moment, m, r)))
            else say(('contact|%d|%s|%s|%s|%s|%s|at=%d|d=%d|%s|%s'):format(id, m.name, m.stance, m.motion, m.button, r.how, r.hit - r.start + 1, r.apart, runs(r.own), runs(r.other))) end
          end
          if pass == 2 or m.throw or r.how == 'throw' or not (r.hit and r.done) then break end
          local c = r.hit; r = nil
          for _, k2 in ipairs({{'p2 right'}, {'p2 right', 'p2 down'}}) do
            local q = play(moment, m, {c - 2, k2}); if q.hit and q.how == 'block' then r = q; break end
          end
          if not r then break end
        end
      end
    end end
    say(('contact-done|%d|%s'):format(id, part))
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'contacts')

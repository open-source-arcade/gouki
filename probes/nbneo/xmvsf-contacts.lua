-- X-Men vs. Street Fighter: what both sides do from the first contact of a move until both can act again, hit and blocked, at many distances.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu, who stands still).
--   PROBE_TMP=<that directory> PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt ./nbneo-gui --set xmvsf --rom-dir <roms>
--     --script probes/nbneo/xmvsf-contacts.lua 2>&1 | grep -a '^contact|' > <number>.txt   # once per character; PROBE_FROM, PROBE_TO, PROBE_BY: distances
--   python3 tools/xmvsf_contacts.py <all of them>
--   PASS: no ERR line, and tools/xmvsf_contacts.py exits 0. PROBE_PRESS=1 presses light punch around the tick each is said to be free on, and
--   prints press| lines instead: the first tick a new move shows. Every one of them has to be the tick the contact line gives.
-- contact|character|move|ground or air|motion|button|hit or block|at=tick of the move|d=pixels apart when it began|attacker's ticks|the other one's ticks
-- A tick is the byte +0xA0 (0 = free, 2 = walking; what they are doing), then f = frozen by the contact (+0x85), a = an attack box is out, ^ = off the ground,
-- g = guarding for good (+0x11C). Equal ticks in a row are written once, with *how many. One tick a frame (0xFF5118 = 0).
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local W, B, P, say, u8, u16, s16, hold, step, word, runs, STUCK = X.W, X.B, X.P, X.say, X.u8, X.u16, X.s16, X.hold, X.step, X.word, X.runs, X.STUCK
local DIR, PRESS = os.getenv('PROBE_TMP'), os.getenv('PROBE_PRESS')
local function env(n, d) return tonumber(os.getenv(n) or d) end

-- the flash of a super sets +0x85 of the other one as well, who is still free then: no contact
local function touched() local a, g = u8(P[2] + 0xA0), u8(P[2] + 0x60) / 2; return u8(P[2] + 0x11C) > 0 or STUCK[a] or g >= 14 and g <= 18 end

-- one performance from the saved moment of a distance. guard = {from tick, keys}: player two holds them. tap = {who, tick}
local NORMAL                                              -- the move is one: a kick that comes out on the way to a special move is not its start
local function play(moment, keys, late, guard, tap)
  assert(nb.state.load(moment)); hold()
  local r, was = {own = {}, other = {}, frames = {}, guards = guard}, {s16(P[1] + 0x0C), s16(P[2] + 0x0C)}; local quiet = 0
  for t = 1, 420 do
    local two = {}; if guard and t >= guard[1] then for _, k in ipairs(guard[2]) do two[#two + 1] = k end end
    if tap and t >= tap[2] and t < tap[2] + 2 then two[#two + 1] = 'p' .. tap[1] .. ' fire 1' end
    if tap and tap[1] == 2 and t >= tap[2] - 1 then two = t < tap[2] and {} or {'p2 fire 1'} end
    hold(keys[t] or {}, two); step()
    local g = u8(P[1] + 0x60) / 2
    if not r.start and t > late and (g >= 19 or NORMAL and g >= 8 and g <= 13) then r.start, r.apart = t, was[2] - was[1] end
    was = {s16(P[1] + 0x0C), s16(P[2] + 0x0C)}
    if not r.hit and touched() then r.hit = t end
    r.frames[t] = {X.u32(P[1] + 0x34), X.u32(P[2] + 0x34)}
    if r.hit then r.own[#r.own + 1], r.other[#r.other + 1] = word(P[1]), word(P[2])
      if tap and t == tap[2] + 1 then r.g = u8(P[tap[1]] + 0x60) / 2; return r end
      quiet = u8(P[1] + 0xA0) == 0 and (u8(P[2] + 0xA0) == 0 or r.guards and not STUCK[u8(P[2] + 0xA0)] and u8(P[2] + 0xA0) ~= 0x24) and u8(P[1] + 0x85) == 0 and not X.busy() and quiet + 1 or 0
      if quiet > 6 then r.done = true; break end
    elseif r.start and g == 0 and t > r.start + 5 and not X.busy() then break
    elseif not r.start and t > #keys + 6 then break end
    if u8(P[2] + 0x211) < 48 then nb.mem.set_u8(W, P[2] + 0x211 - B, 0x90); nb.mem.set_u8(W, P[2] + 0x213 - B, 0) end
  end
  return r
end

-- the first tick on which a light punch of either side shows, as the nth from the contact on, beside the last tick of being stuck and what followed it
local LANDS = {['0'] = true, ['2'] = true, ['6'] = true, ['8'] = true, ['C'] = true, ['E'] = true, ['10'] = true, ['1C'] = true, ['1E'] = true}
local function press(moment, keys, late, guard, r)
  local out = {}
  for who, l in ipairs({r.own, r.other}) do
    local last = 1; for i, w in ipairs(l) do local code = w:match('^%x+'); if not LANDS[code] and not (code == '24' and not w:find('g')) or w:find('f') and code ~= '0' then last = i end end
    local shows
    for i = math.max(1, last - 1), math.min(last + 45, #l) do                  -- pressed on the tick before, to show on the ith
      local t = r.hit - 1 + i - 1; local q = play(moment, keys, late, guard, {who, t})
      if q.g and q.g >= 8 and q.g <= 13 and q.frames[t + 1] and r.frames[t + 1] and q.frames[t + 1][who] ~= r.frames[t + 1][who] then shows = i; break end
    end
    out[who] = ('%d,%s,%s'):format(last, shows or '-', runs({(table.unpack or unpack)(l, last, math.min(#l, last + 45))}))
  end
  return table.concat(out, '|')
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(DIR .. '/fight.nbs')); nb.step(2)
    local id, moments = u16(P[1] + 0x52) / 2, {}
    for d = env('PROBE_FROM', 44), env('PROBE_TO', 284), env('PROBE_BY', 12) do
      assert(nb.state.load(DIR .. '/fight.nbs')); hold()
      nb.mem.set_u16(W, P[1] + 0x0C - B, 384 - math.floor(d / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, 384 + math.ceil(d / 2)); for _ = 1, 40 do step() end
      moments[#moments + 1] = ('%s/apart-%d.nbs'):format(DIR, d); assert(nb.state.save(moments[#moments]))
    end
    local only = os.getenv('PROBE_ONLY'); only = only and io.open(only):read('*a')          -- a file of lines character|move|ground or air|button|
    for _, m in ipairs(X.moves(id)) do if not only or only:find(('\n%d|%s|%s|%s|'):format(id, m[1], m[2], m[4]), 1, true) then
      local late = m[2] == 'air' and X.wait(m) or 0; local jumps = m[3]:find('/'); local keys = X.script(1, m, 0)
      NORMAL = m[1]:match('^Standing') or m[1]:match('^Crouching') or m[1]:match('^Jumping'); local reached, missed = false, 0
      for _, moment in ipairs(moments) do if missed >= (reached and 2 or jumps and 99 or 5) then break end    -- out of reach
        local r, how = play(moment, keys, late), 'hit'; if r.hit then reached, missed = true, 0 else missed = missed + 1 end
        for pass = 1, 2 do
          if r.hit and r.start and r.hit >= r.start and r.done and r.apart > 0 then
            say(('contact|%d|%s|%s|%s|%s|%s|at=%d|d=%d|%s|%s'):format(id, m[1], m[2], m[3], m[4], how, r.hit - r.start + 1, r.apart, runs(r.own), runs(r.other)))
          end
          if PRESS and r.hit and r.done and r.start then say(('press|%d|%s|%s|%s|%s|%s'):format(id, m[1], m[2], m[4], how, press(moment, keys, late, r.guard, r))) end
          if pass == 2 or not (r.hit and r.done) then break end
          local c = r.hit; how, r = 'block', nil
          for _, k in ipairs({{'p2 right'}, {'p2 right', 'p2 down'}}) do                       -- just long enough before to have the guard up, so nobody walks far
            local q = play(moment, keys, late, {c - 2, k}); if q.hit and q.other[1]:match('g') then r = q; r.guard = {c - 2, k}; break end
          end
          if not r then break end
        end
      end end
    end
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'contacts')

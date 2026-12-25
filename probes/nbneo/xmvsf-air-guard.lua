-- X-Men vs. Street Fighter: guarding in the air. Which moves can be blocked there, what follows, and how often in one jump.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu).
--   PROBE_TMP=<that directory> PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt ./nbneo-gui --set xmvsf --rom-dir <roms>
--     --script probes/nbneo/xmvsf-air-guard.lua 2>&1 | grep -a '^airguard|'   # once per character
--   PROBE_PART=moves (every move of the character against a Ryu who jumps straight up and holds away), rule (the character jumps in seven ways and holds
--   away while Ryu attacks at random, one time in three with the back to the wall; PROBE_TRIES of each), press (a light punch on every tick after a block), again (whether a
--   second guard comes up in the same jump). Without it all four.
--   all of it, sorted, is games/xmvsf/sources/air-guard.txt. PASS: no ERR, each part says done, the same again on a second run, and
--   python3 -m unittest tests.test_xmvsf_air_guard: the ROM's rule [0x0121CC] foretells every touch of `rule`.
-- airguard|character|move|ground or air|motion|button|touches blocked|hits through the guard pose|hits outside of it: grabs, and before it was up|height, +0xA0.+8 of the tick before, pixels from the attacker then, and ticks of both from a block on (see xmvsf-contacts.lua)|the same for either kind of hit
-- airguard|character|rule|way|the tick before a touch: +A0 +A4 +AA +D7 +130 +102 +145 +06, height, ticks away was held so far, +08, pixels apart|block, hit or grab|the same of the tick before the guard pose began
-- airguard|character|again|way|guards or falls|ticks held away again with the other's attack still out|+145
-- airguard|character|press|way|height of the block|tick of the block's end|first tick a light punch shows, from the touch
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local W, B, P, say, u8, u16, s16, hold, step, word, runs, STUCK = X.W, X.B, X.P, X.say, X.u8, X.u16, X.s16, X.hold, X.step, X.word, X.runs, X.STUCK
local DIR, PART = os.getenv('PROBE_TMP'), os.getenv('PROBE_PART')
local function x(p) return s16(p + 0x0C) end
local function height(p) return X.FLOOR - s16(p + 0x10) end
local function away(who) return x(P[who]) >= x(P[3 - who]) and 'right' or 'left' end          -- in the same place it is right [ROM 0x01232E]
local function blocked(p) return u8(p + 0x11C) > 0 end
local function posed(p) local a = u8(p + 0xA0); return a == 0x24 or a == 0x26 end          -- +0x11C can stay set after a landing
local function hurt(p) return STUCK[u8(p + 0xA0)] or false end
local function health() for _, p in ipairs(P) do if u8(p + 0x211) < 48 then nb.mem.set_u8(W, p + 0x211 - B, 0x90); nb.mem.set_u8(W, p + 0x213 - B, 0) end end end
local function apart(d)
  assert(nb.state.load(DIR .. '/fight.nbs')); hold()
  nb.mem.set_u16(W, P[1] + 0x0C - B, 384 - math.floor(d / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, 384 + math.ceil(d / 2)); for _ = 1, 40 do step() end
  local name = ('%s/air-%s-%d.nbs'):format(DIR, PART or 'all', d); assert(nb.state.save(name)); return name
end

local LEAD = 50
-- player one's keys against a Ryu who jumps on tick `up`, then holds away
local function play(moment, keys, up, guard)
  assert(nb.state.load(moment)); hold()
  local r, over = {own = {}, other = {}}, 0
  for t = 1, 330 do
    local two = {}
    if up and t >= up and t < up + 5 then two = {'p2 up'} elseif up and guard and t >= up + 5 then two = {'p2 ' .. away(2)} end
    hold(keys[t] or {}, two)
    local h, a0 = height(P[2]), ('%X.%d %d'):format(u8(P[2] + 0xA0), u16(P[2] + 8), x(P[2]) - x(P[1])); step(); health()
    if not up and not r.at then for _, p in ipairs({P[1]}) do if t > LEAD and word(p):find('a') then r.box = r.box or t end end end
    if not r.at and (blocked(P[2]) or hurt(P[2])) then r.at, r.pose, r.how, r.height = t, a0, blocked(P[2]) and 'block' or 'hit', height(P[2])
      if not up then return r end; if h <= 0 or r.height <= 0 or r.how == 'hit' and t < up + 8 then r.how = nil; return r end end          -- on the ground, or not yet holding away
    if r.at then
      r.own[#r.own + 1], r.other[#r.other + 1] = word(P[1]), word(P[2])
      over = u8(P[1] + 0xA0) == 0 and height(P[2]) <= 0 and not hurt(P[2]) and not posed(P[2]) and over + 1 or 0
      if over > 4 then break end
    elseif t > (up or 0) + 60 and t > #keys + 12 and not X.busy() and u8(P[1] + 0xA0) == 0 then break end
  end
  return r
end

local function moves(id)
  local moments = {}; for _, d in ipairs({52, 84, 132, 200}) do moments[#moments + 1] = apart(d) end
  for _, m in ipairs(X.moves(id)) do if not os.getenv("PROBE_MOVE") or m[1] == os.getenv("PROBE_MOVE") then
    local keys = X.script(1, m, LEAD); local n, first = {block = 0, hit = 0, open = 0}, {}
    for _, moment in ipairs(moments) do local g = play(moment, keys); local c = g.at or g.box or #keys + 12      -- when it reaches somebody standing, or has a box out
      local ups = {}; if c > #keys + 30 then for up = #keys - 44, #keys + 2, 5 do ups[#ups + 1] = up end end      -- nobody can jump in the standstill of a super
      for up = c - 44, c - 9, 5 do ups[#ups + 1] = up end
      for _, up in ipairs(ups) do if up > 0 then
      local r = play(moment, keys, up, true)
      if r.how == 'hit' and not r.pose:match('^26') then r.how = 'open' end
      if r.how then n[r.how] = n[r.how] + 1; if not first[r.how] or r.height > 40 and tonumber(first[r.how]:match('^%d+')) <= 40 then first[r.how] = ('%d %s: %s / %s'):format(r.height, r.pose, runs(r.own), runs(r.other)) end end
    end end; if n.block + n.hit + n.open > 9 then break end end
    say(('airguard|%d|%s|%s|%s|%s|%d|%d|%d|%s|%s|%s'):format(id, m[1], m[2], m[3], m[4], n.block, n.hit, n.open, first.block or '-', first.hit or '-', first.open or '-'))
  end
  end
end

-- seven ways to be in the air, and what is pressed there: {direction, ticks, button}
local WAYS = {{'up', {{'up', 5}}}, {'super', {{'down', 2}, {'up', 5}}}, {'attack', {{'up', 5}, {'', 6}, {'', 3, 1}}}, {'super attack', {{'down', 2}, {'up', 5}, {'', 12}, {'', 3, 1}}},
  {'twice', {{'up', 5}, {'', 14}, {'up', 5}}}, {'dash', {{'up', 5}, {'', 9}, {'right', 2}, {'', 2}, {'right', 3}}}, {'late', {{'up', 5}, {'', 22}}}}
local function route(way) local out = {}
  for _, p in ipairs(way) do for _ = 1, p[2] do local l = {}; if p[1] ~= '' then l[1] = 'p1 ' .. p[1] end; if p[3] then l[#l + 1] = 'p1 fire ' .. p[3] end; out[#out + 1] = l end end; return out end
local seed; local function any(n) seed = (seed * 1103515245 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
-- the character walked back to the wall, Ryu 50 pixels away: some steer in the air, and holding away would take them out of reach
local function cornered()
  assert(nb.state.load(DIR .. '/fight.nbs')); for t = 1, 260 do hold({'p1 left'}, t < 200 and {'p2 left'} or {}); step(); if x(P[2]) < x(P[1]) + 50 then nb.mem.set_u16(W, P[2] + 0x0C - B, x(P[1]) + 50) end end
  hold(); for _ = 1, 30 do step() end; nb.mem.set_u16(W, P[2] + 0x0C - B, x(P[1]) + 50); for _ = 1, 10 do step() end
  local name = ('%s/air-%s-wall.nbs'):format(DIR, PART or 'all'); assert(nb.state.save(name)); return name
end

local function rule(id)
  local moments = {cornered()}; for _, d in ipairs({60, 100}) do moments[#moments + 1] = apart(d) end
  seed = 1000 + id
  for _, way in ipairs(WAYS) do local go = route(way[2]); for try = 1, tonumber(os.getenv('PROBE_TRIES') or 40) do
    assert(nb.state.load(moments[try % #moments + 1])); hold()
    local plan, t = {}, any(12)                                                      -- Ryu: jumps now and then, a button every few ticks
    if any(3) > 1 then for i = 1, 5 do plan[t + i] = {'p2 up', any(2) == 1 and 'p2 left' or nil} end end
    t = t + 6
    while t < 150 do t = t + 2 + any(8); local k = 'p2 fire ' .. any(6); plan[t], plan[t + 1] = {k}, {k} end
    local was, off, entry, pose = {false, false}, false, '-', false
    for tick = 1, 150 do
      local keys = go[tick] or {'p1 ' .. away(1)}; local p = P[1]
      local before = ('%X %X %X %X %X %02X %X %X %d %d %X %d'):format(u8(p + 0xA0), u8(p + 0xA4), u8(p + 0xAA), u8(p + 0xD7), u8(p + 0x130), u8(p + 0x102), u8(p + 0x145), u16(p + 0x06), height(p), math.max(0, tick - #go), u16(p + 0x08), math.abs(x(P[2]) - x(p)))
      local freeze, h, stun = u8(p + 0x85), height(p), u8(p + 0xF1)
      hold(keys, plan[tick] or {}); step(); health()
      if u8(p + 0xA0) == 0x26 and not pose then entry = before end; pose = u8(p + 0xA0) == 0x26
      local b, a = blocked(p), hurt(p); if height(p) > 0 then off = true end
      if off and (a and not was[2] or b and (not was[1] or u8(p + 0xF1) > stun or u8(p + 0x85) > freeze)) and (h > 0 or height(p) > 0) then
        say(('airguard|%d|rule|%s|%s|%s|%s'):format(id, way[1], before, a and (u8(p + 0xA0) == 0x36 and 'hit' or 'grab') or 'block', before:match('^26') and entry or '-')) end
      was = {b, a}; if a or off and height(p) <= 0 then break end
    end
  end end
end

local function press(id)
  for _, name in ipairs({'up', 'super'}) do local go = route(name == 'up' and {{'up', 5}} or {{'down', 2}, {'up', 5}})
    for _, d in ipairs({60}) do local moment = apart(d); local shown = 0
      local function once(up2, on, tap)                                               -- Ryu jumps on tick up2, kicks on tick `on`; tap: the tick of the punch
        assert(nb.state.load(moment)); hold(); local at, ends, h, f
        for t = 1, 170 do
          local keys = go[t] or {'p1 ' .. away(1)}; if tap and t >= tap - 1 then keys = t >= tap and t < tap + 2 and {'p1 fire 1'} or {} end
          hold(keys, t >= up2 and t < up2 + 5 and {'p2 up', 'p2 left'} or t >= on and t < on + 2 and {'p2 fire 6'} or {}); step(); health()
          if not at and hurt(P[1]) then return end
          if not at and blocked(P[1]) then at, h = t, height(P[1]) end
          if at and not blocked(P[1]) and not ends then ends = t end
          if tap and t >= tap and u8(P[1] + 0xA0) == 0x28 and height(P[1]) > 0 then return at, ends, h, t end
          if at and height(P[1]) <= 0 then break end
        end
        return at, ends, h
      end
      for up2 = 1, name == 'up' and 31 or 81, 6 do for on = up2 + 12, up2 + 36, 8 do if shown < 6 then
        local at, ends, h = once(up2, on)
        if at and ends and h > (name == 'up' and 60 or 100) then local shows
          for tap = ends - 3, ends + 12 do local _, _, _, s = once(up2, on, tap); if s then shows = s; break end end
          shown = shown + 1; say(('airguard|%d|press|%s|%d|%d|%s'):format(id, name, h, ends - at, shows and shows - at or '-'))
        end
      end end end
    end
  end
end

-- a second guard in the same jump: Ryu, in the same kind of jump, has a light kick blocked and goes on with a heavy punch; the character lets go for six ticks as the block ends,
-- then holds away again while the box of the punch is out. Held on to, the first guard would last for as long as anything threatens
local function again(id)
  for _, name in ipairs({'up', 'super'}) do local go = route(name == 'up' and {{'up', 5}} or {{'down', 2}, {'up', 5}})
    local moment, got = apart(60), 0
    for up2 = 1, 25, 3 do for on = up2 + 14, up2 + (name == 'up' and 34 or 74), name == 'up' and 4 or 6 do local reached = true; for _, second in ipairs({12, 16, 20}) do if got < 3 and reached then
      assert(nb.state.load(moment)); hold(); local p, at, held, back, over, n = P[1], nil, 0, nil, false, 0
      for t = 1, 170 do
        local off = at and t > at + 18 and t < at + 25
        hold(go[t] or off and {} or {'p1 ' .. away(1)}, name == 'super' and t >= up2 - 2 and t < up2 and {'p2 down'} or t >= up2 and t < up2 + 5 and {'p2 up'} or t >= on and t < on + 2 and {'p2 fire 4'} or at and t >= at + second and t < at + second + 3 and {'p2 fire 3'} or {})
        local live, up = word(P[2]):find('a') and height(P[2]) > 0, height(p); step(); health()
        if not at and hurt(p) then break end
        if not at and blocked(p) and height(p) > 0 then at = t end
        if off and not posed(p) then over = true end
        if over and not off and height(p) > 0 and live then held, n = held + 1, u8(p + 0x145); if posed(p) then back = held; break end end
        if at and height(p) <= 0 then break end
      end
      if at and (back or held > 2) then got = got + 1; say(('airguard|%d|again|%s|%s|%d|%d'):format(id, name, back and 'guards' or 'falls', held, n)) end; reached = at
    end end end end
  end
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(DIR .. '/fight.nbs')); nb.step(2); local id = u16(P[1] + 0x52) / 2
    for _, part in ipairs({{'rule', rule}, {'press', press}, {'again', again}, {'moves', moves}}) do if not PART or PART == part[1] then part[2](id); say(('airguard|%d|done|%s'):format(id, part[1])) end end
  end)
  if not ok then say('airguard|ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'air-guard')

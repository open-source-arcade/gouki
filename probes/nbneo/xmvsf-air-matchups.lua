-- X-Men vs. Street Fighter: a move against somebody who jumps and then holds away, for tests/test_xmvsf_compare.py: what is blocked, and where both are.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu).
--   PROBE_TMP=<that directory> PROBE_COUNT=60 PROBE_SEED=1 PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt ./nbneo-gui --set xmvsf
--     --rom-dir <roms> --script probes/nbneo/xmvsf-air-matchups.lua 2>&1 | grep -a '^airclash|'   # once per character, about 30 s
--   One time in two it is the character who jumps and Ryu who attacks. seeds 1 and up differ; 2 and 5 (60 for each) together, sorted by character and without the last lines, are games/xmvsf/sources/air-guard-matchups.txt, followed by seed 7 (40 for each) in the same order
--   PASS: PROBE_COUNT lines and no ERR, over a third of them with a touch, and the same text a second time.
-- airclash|character|1 or 2: who attacks (2 is Ryu)|move|ground or air|button|jump|S=first tick of the move, of the jump's input|x=where each stood on the tick before that, attacker first|
--   y=height of the attacker on S|cam=left edge of the screen then (64 = not known: the word is 0 while somebody is high up in a super jump)|touches: tick:b blocked, h hit or g grabbed:where both stood on the tick before:height of the jumper then|
--   land=tick the jumper is down|free=first tick a light punch of the jumper shows, tried on every tick from 14 after the last block on (- = not tried: hit, or landed before a touch)|
--   path=places and heights of the jumper from the first touch on, one a tick
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local W, B, P, FLOOR, say, u8, u16, s16, hold, step = X.W, X.B, X.P, X.FLOOR, X.say, X.u8, X.u16, X.s16, X.hold, X.step
local seed = tonumber(os.getenv('PROBE_SEED') or 1)
local function rnd(n) seed = (seed * 1103515245 % 2147483648 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
local function x(p) return s16(p + 0x0C) end
local function height(p) return FLOOR - s16(p + 0x10) end
-- the jumps of xmvsf-air.lua, with its times: {direction, ticks}
local JUMPS = {{'up', {{'8', 5}}}, {'forward', {{'9', 5}}}, {'back', {{'7', 5}}}, {'super', {{'2', 2}, {'8', 5}}}, {'super-forward', {{'2', 2}, {'9', 5}}}, {'super-back', {{'2', 2}, {'7', 5}}}}
local TWICE, DASH = {'twice', {{'8', 5}, {'5', 19}, {'8', 5}}}, {'dash-forward', {{'8', 5}, {'5', 19}, {'6', 2}, {'5', 2}, {'6', 3}}}
local MORE = {[1] = {TWICE}, [3] = {DASH}, [11] = {TWICE, DASH}, [17] = {TWICE}, [18] = {TWICE, DASH}}
local NAMES = {['2'] = {'down'}, ['5'] = {}, ['6'] = {'t'}, ['7'] = {'up', 'a'}, ['8'] = {'up'}, ['9'] = {'up', 't'}}

local function play(by, a, jump, apart, from, tap)
  assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); hold()
  nb.mem.set_u16(W, P[1] + 0x0C - B, 384 - math.floor(apart / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, 384 + math.ceil(apart / 2)); for _ = 1, 40 do step() end
  local on = 3 - by; local q, o, keys, list = P[by], P[on], X.script(by, a, math.max(0, 1 - from)), {}; if from < 1 then from = 1 end
  local to, off = on == 1 and 'right' or 'left', on == 1 and 'left' or 'right'
  for _, w in ipairs(jump[2]) do local l = {}; for _, n in ipairs(NAMES[w[1]]) do l[#l + 1] = 'p' .. on .. ' ' .. (n == 't' and to or n == 'a' and off or n) end; for _ = 1, w[2] do list[#list + 1] = l end end
  local r = {touches = {}, path = {}, from = from}; local flew, seen, over = false, nil, 0
  for t = 1, 420 do
    local two = list[t - from + 1] or {}
    if t >= from + #list then two = {'p' .. on .. ' ' .. (x(o) >= x(q) and 'right' or 'left')} end
    if tap and t >= tap - 1 then two = t >= tap and t < tap + 2 and {'p' .. on .. ' fire 1'} or {} end
    local was, h, freeze, stun = {x(q), x(o)}, height(o), u8(o + 0x85), u8(o + 0xF1)
    if t == from then r.o = x(o) end
    hold(keys[t] or {}, two); step()
    local g = u8(q + 0x60) / 2
    if not r.S and t > (a[2] == 'air' and X.wait(a) or 0) and (g >= 19 or g >= 8 and (#a[3] == 1 or a[3]:match('^%d/%d+$')) and g <= 13) then r.S, r.q, r.y, r.cam = t, was[1], height(q), s16(0xFFFA96) + 64; if #a[3] == 1 and a[2] == 'ground' then r.q = was[1] end end
    for _, p in ipairs(P) do if u8(p + 0x211) < 48 then nb.mem.set_u8(W, p + 0x211 - B, 0x90); nb.mem.set_u8(W, p + 0x213 - B, 0) end end
    local up = height(o) > 0; flew = flew or up
    local code, now = u8(o + 0xA0), nil
    if code == 0x36 then now = 'h' elseif code == 0x34 or code == 0x32 or code == 0x30 then now = 'g'
    elseif (code == 0x26 or code == 0x24) and u8(o + 0x11C) > 0 and (u8(o + 0xF1) > stun or u8(o + 0x85) > freeze) then now = 'b' end
    if now and not (now == 'b' and u8(o + 0x85) == 0) and #r.touches < 12 then r.touches[#r.touches + 1] = ('%d:%s:%d:%d:%d'):format(t, now, was[1], was[2], h); r.how, r.last = now, t; r.first = r.first or t end
    if r.first and #r.path < 90 then r.path[#r.path + 1] = ('%d,%d'):format(x(o), height(o)) end
    if tap and t >= tap and u8(o + 0xA0) == 0x28 then r.shows = t; return r end
    if u8(q + 0xA0) == 0x36 or now == 'h' or now == 'g' then return r end
    if flew and not up then r.land = r.land or t; over = over + 1; if over > 12 or tap and over > 6 then return r end end
    if t > 380 then return r end
  end
  return r
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.step(2)
    local id = u16(P[1] + 0x52) / 2; seed = seed * 7919 + id * 104729
    local lists = {X.moves(id), X.moves(9)}
    for _ = 1, tonumber(os.getenv('PROBE_COUNT') or 60) do
      local by = rnd(2); local a, kinds = lists[by][rnd(#lists[by])], {}; for _, j in ipairs(JUMPS) do kinds[#kinds + 1] = j end
      if by == 2 then for _, j in ipairs(MORE[id] or {}) do kinds[#kinds + 1] = j; kinds[#kinds + 1] = j end end
      local jump, apart = kinds[rnd(#kinds)], 40 + rnd(150)
      local from = #X.script(by, a, 0) + (a[2] == 'air' and 4 or 6) - rnd(jump[1]:match('^[ud]') and 46 or jump[1]:match('^super') and 90 or 50)
      local r = play(by, a, jump, apart, from)
      if r.S then
        local free; if r.how == 'b' then for t = r.last + 14, (r.land or r.last + 60) + 4 do local s = play(by, a, jump, apart, from, t); if s.shows then free = s.shows; break end end end
        say(('airclash|%d|%d|%s|%s|%s|%s|S=%d,%d|x=%d,%d|y=%d|cam=%d|%s|land=%s|free=%s|path=%s'):format(id, by, a[1], a[2], a[4], jump[1], r.S, r.from, r.q, r.o or 0, r.y, r.cam, #r.touches > 0 and table.concat(r.touches, ' ') or '-', r.land or '-', free or '-', #r.path > 0 and table.concat(r.path, ' ') or '-'))
      end
    end
    say(('airclash|%d|done'):format(id))
  end)
  if not ok then say('airclash|ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'air-matchups')

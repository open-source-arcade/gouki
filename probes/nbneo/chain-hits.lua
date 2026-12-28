-- chain-hits.lua: Vampire Savior, X-Men: Children of the Atom, X-Men vs. Street Fighter: what a normal attack does to somebody who stands there, and when the next attack may be pressed. For the Chains page (cps2/viewer/chain_hits.py).
--   PROBE_GAME=vsav PROBE_ONLY=<slug> PROBE_TMP=<own empty directory>      or PROBE_GAME=xmcota|xmvsf PROBE_TMP=<the directory of one character that xmcota-specials.lua or xmvsf-specials.lua left its fight.nbs in>
--     PROBE_PART=hits|windows|pairs|least|routes NBNEO_RECORD_ON_ARRIVAL=1 ./nbneo-gui --set vsavj|xmcota|xmvsf --rom-dir <roms> --script probes/nbneo/chain-hits.lua 2>&1 | grep -a '^ch|'
--   PASS: no "ch|ERR", a last line "ch|done", and the same twice. Then python3 -m unittest tests.test_chain_hits. One tick a frame throughout.
-- ch|who|<character>|<the other one>
-- ch|hits|way|button|gap|first tick it touched|sides       way: stand, crouch, air. Tick 1 = the first of the attack. A side is x,height,record,frozen,stuck: runs of value*ticks; x from where the attacker began, record ~ = turned round
--   air: both jump, and the other one is kept at the same height until the touch; from then on it falls by itself. gap: pixels apart at the first tick
--   and which pixels apart this version of the attack is for: some have a close and a far one; and every tick it touched, the first and later ones
-- ch|windows|way|first|second|tick it touched|press:came out ...      the second button is pressed once, for two ticks, on that tick of the first attack; only presses out of which it came. The other one is kept near. way+: the first one's far version
-- ch|pairs|way|first|second|tick it touched|press:tick:records on 14 ticks from there,...    the same for every pair, pressed three times: tools find in it on which tick the second attack really began
-- ch|least|way|pixels apart at the least, the other one standing
-- ch|routes|number|tick each attack came, c = chained|tick:pixels apart:height at every touch, and ch|trace|number|record of the attacker, of the other one, pixels apart, height of the other one: runs over the first 150 ticks        PROBE_ROUTES: a file of number|way|gap|button@press ..., first press on tick 0
local here, GAME, PART = debug.getinfo(1, 'S').source:match('^@(.*/)'), os.getenv('PROBE_GAME'), os.getenv('PROBE_PART') or 'hits'
local vsav = require 'lua.game.vsav'                       -- its view of work RAM serves every game
local W, B = vsav.view(), 0xFF0000
local function say(...) io.stderr:write('ch|' .. table.concat({...}, '|') .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function s16(a) local v = u16(a); return v > 32767 and v - 65536 or v end
local function u32(a) return nb.mem.u32(W, a - B) end
local function set8(a, v) nb.mem.set_u8(W, a - B, v) end
local function set16(a, v) nb.mem.set_u16(W, a - B, v % 65536) end
local G, NS
if GAME == 'vsav' then
  NS = dofile(here .. 'normal-speed.lua')
  G = {P = {0xFF8400, 0xFF8800}, freeze = 0x5C, x = 0x10, y = 0x14, up = 1, rec = 0x1C, face = 0x0B, floor = 40, fight = ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(os.getenv('PROBE_ONLY')), who = function(p) return u8(p + 0x382) end,
    frozen = function(p) return u8(p + 0x5C) > 0 end, stuck = function(p) return u8(p + 5) == 2 end, busy = function(p) return u8(p + 5) == 0 and u8(p + 6) == 0x0A or u8(p + 5) == 0 and u8(p + 6) == 6 and u8(p + 0x105) > 0 end,
    first = {0x027EB8}, next = {0x028ED0, 0x028FF0}, before = function(P) set8(0xFF8116, 0); for _, p in ipairs(P) do set16(p + 0x50, 288); set16(p + 0x52, 288) end end, from = 400}
else
  local cota = GAME == 'xmcota'; local at = cota and 0x20 or 0x28
  G = {P = {0xFF4000, 0xFF4400}, freeze = cota and 0x82 or 0x85, x = 0x0C, y = 0x10, up = -1, rec = 0x34, face = cota and 0x4D or 0x4B, floor = cota and 468 or 472, fight = os.getenv('PROBE_TMP') .. '/fight.nbs', who = function(p) return u16(p + (cota and 0x50 or 0x52)) / 2 end,
    frozen = function(p) return u8(p + (cota and 0x82 or 0x85)) > 0 end, stuck = cota and function(p) return u8(p + 6) * 256 + u8(p + 7) >= 8 end or function(p) return u8(p + 0xA0) == 0x36 or u8(p + 0xA0) == 0x34 end, attacking = at,
    choose = cota and 0x00BE8A or 0x013128, from = 300,
    before = cota and function(P) set8(0xFF4824, 0); for _, p in ipairs(P) do set8(p + 0x195, 0x8E); set8(p + 0x191, 0x8F) end end or function(P) set8(0xFF5118, 0); for _, p in ipairs(P) do set8(p + 0x214, 3); set8(p + 0x211, 0x90); set8(p + 0x213, 0) end end}
end
local P, KEYS = G.P, {'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}
local events, now, held = {}, 0, {}
local function mine() local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER); return r and r.a[6] % 0x1000000 == P[1] end
local function hold(...) for _, k in ipairs(held) do nb.unhold(k) end; held = {}; for _, l in ipairs({...}) do for _, k in ipairs(l) do held[#held + 1] = k; nb.hold(k) end end; nb.input.commit() end
local near                                                 -- keep the other one this far away, at the same height
local function step() G.before(P); if near then set16(P[2] + G.x, u16(P[1] + G.x) + near); if near ~= 0 and G.air then set16(P[2] + G.y, u16(P[1] + G.y)) end end; nb.step(1); now = now + 1 end
local function high(p) return (s16(p + G.y) - G.floor) * G.up end
local function runs(l) local o, n = {}, 0; for i = 1, #l do n = n + 1; if l[i + 1] ~= l[i] then o[#o + 1] = l[i] .. (n > 1 and '*' .. n or ''); n = 0 end end; return table.concat(o, ' ') end
local function load(f) hold({}); assert(nb.state.load(f)); if NS then NS.apply() end end
local TMP = os.getenv('PROBE_TMP')
-- the start of each way: standing, crouching, a while into a jump or super jump
local WAYS = {stand = {{}, {}}, crouch = {{'p1 down'}, {'p1 down'}}, ['stand>crouch'] = {{}, {'p1 down'}}, ['crouch>stand'] = {{'p1 down'}, {}}, jump = {{}, {}, 1}, super = {{}, {}, 2}}
local function ready(way, gap) local w = WAYS[way]; load(G.fight); near, G.air = nil, false
  if not G.x0 then G.x0 = NS and u16(P[1] + G.x) or G.from end
  for _ = 1, 24 do set16(P[1] + G.x, G.x0); set16(P[2] + G.x, G.x0 + 200); step() end
  if w[3] == 2 then hold({'p1 down', 'p2 down'}); step(); step(); step() end
  if w[3] then hold({'p1 up', 'p2 up'}); for _ = 1, NS and 5 or 12 do step() end; hold({}); for _ = 1, NS and 11 or w[3] == 2 and 8 or 2 do step() end; G.air = true; near = gap; step() else hold(w[1]); for _ = 1, 8 do near = gap; step() end end
  near = nil; local b = nb.state.save_blob(); return b, w end
local PARTS = {}
-- one attack from a distance, up to its first tick: the record it begins with. blob: that distance is set by the caller's ready()
local function record(p) return u32(p + G.rec) % 0x1000000 end
local function press(at, w, b, gap) nb.state.load_blob(at); events, now, near, G.air = {}, 0, gap, w[3]; hold(w[1], {'p1 fire ' .. b}); for t = 1, 12 do if t == 3 then hold(w[1]) end; step(); if events[1] then return record(P[1]) end end end
-- the versions of an attack: {{first record, from, to pixels apart}}. A close and a far one at most, as cps2/viewer has them
local function versions(way, b, starts) local function first(gap) if not starts[gap] then starts[gap] = {ready(way, gap)} end; return press(starts[gap][1], starts[gap][2], b, gap) end
  local lo, hi = 24, 140; local a, z = first(lo), first(hi); if WAYS[way][3] or a == z then return {{a or z, 0, 999}} end
  while hi - lo > 1 do local m = math.floor((lo + hi) / 2); if first(m) == a then lo = m else hi = m end end; return {{a, 0, lo}, {z, hi, 999}} end
local FIRST = {}                                           -- way .. button -> the versions
local function learn() for _, way in ipairs({'stand', 'crouch', 'jump'}) do local starts = {}; for b = 1, 6 do FIRST[way .. b] = versions(way, b, starts) end end; FIRST.known = true end
function PARTS.hits() learn()
  for _, way in ipairs({'stand', 'crouch', 'jump'}) do for b = 1, 6 do for _, v in ipairs(FIRST[way .. b]) do local got
    local gaps = {}; for _, g in ipairs({45, 30, 60, 75, 90, 105}) do if g >= v[2] and g <= v[3] then gaps[#gaps + 1] = g end end; if v[2] > 45 then table.insert(gaps, 1, v[2] + 2) elseif v[3] < 45 then table.insert(gaps, v[3]) end
    for _, gap in ipairs(gaps) do if not got then local at, w = ready(way, gap); events, now = {}, 0; hold(w[1], {'p1 fire ' .. b}); G.air = w[3]; near = gap
      local s, x0, face = {{x = {}, y = {}, r = {}, f = {}, k = {}}, {x = {}, y = {}, r = {}, f = {}, k = {}}}, nil, {u8(P[1] + G.face), u8(P[2] + G.face)}; local touch, n, calm, left, all = nil, 0, 0, 0, {}
      for t = 1, 200 do if t == 3 then hold(w[1]) end; if not touch and w[3] then near = gap else near = nil end; step()
        if events[1] then x0 = x0 or s16(P[1] + G.x); n = n + 1
          for i, p in ipairs(P) do local q = s[i]; q.x[n] = s16(p + G.x) - x0; q.y[n] = high(p); q.r[n] = (u8(p + G.face) ~= face[i] and '~' or '') .. ('%X'):format(record(p)); q.f[n] = G.frozen(p) and 1 or 0; q.k[n] = i == 2 and (G.stuck(p) and 1 or 0) or 0 end
          if not touch and s[2].k[n] == 1 then touch = n end
          local f = u8(P[2] + G.freeze); if touch and (f > left or n == touch) then all[#all + 1] = n end; left = f
          calm = touch and s[2].k[n] == 0 and high(P[2]) <= 0 and calm + 1 or 0; if calm > 3 or not touch and n > 45 then break end
        elseif t > 12 then break end end
      if touch then got = true; local o = {}; for i = 1, 2 do local q = s[i]; o[i] = table.concat({runs(q.x), runs(q.y), runs(q.r), runs(q.f), runs(q.k)}, ',') end; say('hits', w[3] and 'air' or way, KEYS[b], gap, touch, o[1], o[2], v[2] .. '-' .. v[3], table.concat(all, ' ')) end end end
    if not got then say('hits', way == 'jump' and 'air' or way, KEYS[b], 0, 'none', '', '', v[2] .. '-' .. v[3]) end end end end
end
-- a, then b on tick `down` of a, the two kept `gap` apart. -> the tick the game chains, the tick a touched, and with look the attacker's records on 14 ticks from there
local function try(at, w, gap, a, b, down, look) nb.state.load_blob(at); events, now, near, G.air = {}, 0, gap, w[3]; hold(w[1], {'p1 fire ' .. a}); local first, touch, called; local seen = {}
  for t = 1, 125 do if t == 3 then hold(w[1]) end; if first and now - first == down then hold(w[2], {'p1 fire ' .. b}) elseif first and now - first == down + 2 then hold(w[2]) end; step()
    first = first or events[1] and events[1].t; if first and not touch and G.frozen(P[2]) then touch = now - first end
    for i = 2, #events do if not called and events[i].t - first >= down then if events[i].chained then called = events[i].t else return nil, touch end end end
    if called and not look then return called - first, touch end
    if called then seen[#seen + 1] = ('%X'):format(record(P[1])); if #seen > 13 then return called - first, touch, runs(seen) end end
    if not first and t > 12 or first and not called and now - first > down + 30 then return nil, touch end end end
local LINKS = {{'stand', 'stand'}, {'crouch', 'crouch'}, {'stand>crouch', 'crouch'}, {'crouch>stand', 'stand'}, {'jump', 'jump'}, {'super', 'jump'}}
local function each(f) learn(); for i, l in ipairs(LINKS) do if not (NS and i == 6) then local from = i > 4 and 'jump' or l[1]:match('^%a+')
  for a = 1, 6 do for n, v in ipairs(FIRST[from .. a]) do local gap = NS and 45 or 60; if gap < v[2] then gap = v[2] + 2 elseif gap > v[3] then gap = v[3] - 2 end; local at, w = ready(l[1], gap); f(l[1] .. (v[2] > 0 and '+' or ''), at, w, gap, a) end end end end end
-- how close two fighters can stand: put on top of each other almost, then left alone
function PARTS.least() for _, way in ipairs({'stand', 'crouch'}) do local at, w = ready(way, 20); hold(w[1]); for _ = 1, 30 do step() end; say('least', way, math.abs(s16(P[2] + G.x) - s16(P[1] + G.x))) end end
function PARTS.windows() each(function(way, at, w, gap, a) local found
  for _, b in ipairs({6, 3, 5, 2, 4, 1}) do if b ~= a and not found then for _, down in ipairs({8, 12, 16, 20}) do if try(at, w, gap, a, b, down) then found = b; break end end end end
  if found then local l, touched, miss, any = {}, nil, 0, false; for down = 1, 75 do local out, touch = try(at, w, gap, a, found, down); touched = touched or touch; if out then l[#l + 1] = down .. ':' .. out; any, miss = true, 0 else miss = miss + 1; if any and miss > 12 then break end end end
    say('windows', way, KEYS[a], KEYS[found], touched or '-', table.concat(l, ' ')) end end) end
function PARTS.pairs() each(function(way, at, w, gap, a)
  for b = 1, 6 do if b ~= a then local l = {}; local _, touch = try(at, w, gap, a, b, 40); if touch then for _, down in ipairs({touch - 1, touch + 5, touch + 14}) do local out, _, seen = try(at, w, gap, a, b, down, true); if out then l[#l + 1] = down .. ':' .. out .. ':' .. seen end end; if #l > 0 then say('pairs', way, KEYS[a], KEYS[b], touch, table.concat(l, ',')) end end end end end) end
function PARTS.routes()
  for line in io.lines(os.getenv('PROBE_ROUTES')) do local id, who, way, gap, steps = line:match('^(%d+)|(%w+)|(%w+)|(%d+)|(.*)$')
    if who == tostring(G.who(P[1])) or who == os.getenv('PROBE_ONLY') then local at, w = ready(way, tonumber(gap)); events, now = {}, 0
      local list, k = {}, 1; for low, b, t in steps:gmatch('(c?)(%w%w)@(%d+)') do for i, n in ipairs(KEYS) do if n:lower() == b then list[#list + 1] = {i, tonumber(t), low == 'c' and {'p1 down'} or {}} end end end
      hold(list[1][3], {'p1 fire ' .. list[1][1]}); local out, was, first, came, trace = {}, false, nil, {}, {{}, {}, {}, {}}
      for t = 1, 260 do local rel = first and now - first; if t == 3 then hold(list[1][3]) end
        for i = 2, #list do if rel == list[i][2] then hold(list[i][3], {'p1 fire ' .. list[i][1]}) elseif rel == list[i][2] + 2 then hold(list[i][3]) end end
        if w[3] then near = #out == 0 and tonumber(gap) or nil end; local before = u8(P[2] + G.freeze); step(); first = first or events[1] and events[1].t; local v = u8(P[2] + G.freeze)
        if first and now - first <= 150 then local n = #trace[1] + 1; trace[1][n], trace[2][n], trace[3][n], trace[4][n] = ('%X'):format(u32(P[1] + G.rec) % 0x1000000), ('%X'):format(u32(P[2] + G.rec) % 0x1000000), s16(P[2] + G.x) - s16(P[1] + G.x), high(P[2]) end
        if first and v > before and G.stuck(P[2]) then out[#out + 1] = ('%d:%d:%d'):format(now - first, s16(P[2] + G.x) - s16(P[1] + G.x), high(P[2])) end end
      for _, e in ipairs(events) do came[#came + 1] = e.t - (first or 0) .. (e.chained and 'c' or '') end
      say('routes', id, table.concat(came, ' '), table.concat(out, ' ')); say('trace', id, runs(trace[1]), runs(trace[2]), runs(trace[3]), runs(trace[4])) end end
end
nb.task(function() local ok, e = pcall(function()
  nb.step(60); load(G.fight); nb.step(2)
  if G.first then for _, a in ipairs(G.first) do nb.dbg.on_exec(a, function() if mine() then events[#events + 1] = {t = now} end end) end; for _, a in ipairs(G.next) do nb.dbg.on_exec(a, function() if mine() then events[#events + 1] = {t = now, chained = true} end end) end
  else nb.dbg.on_exec(G.choose, function() if mine() then events[#events + 1] = {t = now, chained = u8(P[1] + 0xA0) == G.attacking} end end) end
  say('who', os.getenv('PROBE_ONLY') or G.who(P[1]), G.who(P[2])); PARTS[PART](); say('done')
end); if not ok then say('ERR', tostring(e)) end; nb.emu.quit(0) end, 'chain-hits')

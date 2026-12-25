-- X-Men vs. Street Fighter: two moves against each other, at random distances and times, for tests/test_xmvsf_compare.py.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu).
--   PROBE_TMP=<that directory> PROBE_COUNT=60 PROBE_SEED=1 PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt ./nbneo-gui --set xmvsf
--     --rom-dir <roms> --script probes/nbneo/xmvsf-matchups.lua 2>&1 | grep -a '^clash|'   # about 10 s; once per character
--   grep -ah '^clash|' part?.txt | sort -t'|' -k2,2n -s > games/xmvsf/sources/matchups.txt
--   PASS: PROBE_COUNT lines and no ERR; over a third of them name a tick in hit=. All "-" would mean that nothing was pressed.
-- clash|character|move|ground or air|button|Ryu's move|ground or air|button|S=first tick of each move|x=where each stood on the tick before|
--   y=height there|cam=left edge of the screen on that first tick|hit=first tick each lost health or was caught, - = never|
--   before=where each stood on the tick before that, and the left edge of the screen
-- PROBE_WALLS=1: one of the two at the end of the stage, or 30 pixels from it, instead of both around its middle.
-- "Standing still" is a move that is never made. One tick a frame (0xFF5118 = 0). Player one is on the left. Stops at the first contact.
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM
local W, B = vsav.view(), 0xFF0000
local function say(s) io.stderr:write(s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function s16(a) local v = u16(a); return v < 32768 and v or v - 65536 end
local function u32(a) return nb.mem.u32(W, a - B) end
local P, FLOOR = {0xFF4000, 0xFF4400}, 472
-- the objects in use, by the game's own two lists of them [ROM 0x003974, 0x0037C0]: newest first, each naming the one before it at +0x2C.
-- Nothing in a slot says that it is free: it keeps the frame, owner and place of what was there last
local function objects()
  local out = {}
  for _, l in ipairs({{0xFFDF14, 0xFFDF1C}, {0xFFDF00, 0xFFDF08}}) do
    local a = u32(l[1]); for _ = 1, math.min(u16(l[2]), 80) do if a < 0xFF7080 or a > 0xFFDBC0 then break end; out[#out + 1] = a; a = u32(a + 0x2C) end
  end
  table.sort(out, function(x, y) return x > y end); return out
end
local ID = {LP = 1, MP = 2, HP = 3, LK = 4, MK = 5, HK = 6}
local MANY = {PP = {1, 2}, KK = {4, 5}, PPP = {1, 2, 3}, KKK = {4, 5, 6}}
local PAD = {['1'] = 'da', ['2'] = 'd', ['3'] = 'dt', ['4'] = 'a', ['5'] = '', ['6'] = 't', ['7'] = 'ua', ['8'] = 'u', ['9'] = 'ut'}
local seed = tonumber(os.getenv('PROBE_SEED') or 1)
local function rnd(n) seed = (seed * 1103515245 % 2147483648 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end

local function moves(id)
  local out = {}
  for line in io.lines(os.getenv('PROBE_TRAVEL')) do
    local n, name, _, where, motions, bs = line:match('^(%d+)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|')
    if n and (tonumber(n) == id or id == 18 and n == '11') then
      for _, stance in ipairs({'ground', 'air'}) do if where == 'both' or where == stance then
        for m in motions:gmatch(motions:find('LP') and '.+' or '%S+') do for w in bs:gmatch('%S+') do
          for _, b in ipairs(w == 'P' and {'LP', 'MP', 'HP'} or w == 'K' and {'LK', 'MK', 'HK'} or {w}) do out[#out + 1] = {name, stance, m, b} end end end
      end end
    end
  end
  for _, b in ipairs({'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}) do out[#out + 1] = {'Standing', 'ground', '5', b}; out[#out + 1] = {'Crouching', 'ground', '2', b}; out[#out + 1] = {'Jumping', 'air', '5', b} end
  return out
end

-- the inputs of a move as one list of keys per tick, as xmvsf-specials.lua makes them
local function script(who, move, late)
  local out = {}; if not move then return out end
  local names = {d = 'down', u = 'up', t = who == 1 and 'right' or 'left', a = who == 1 and 'left' or 'right'}
  local function put(dir, keys, n)
    local l = {}; for c in PAD[dir]:gmatch('.') do l[#l + 1] = 'p' .. who .. ' ' .. names[c] end
    for _, k in ipairs(keys) do l[#l + 1] = 'p' .. who .. ' fire ' .. k end
    for _ = 1, n do out[#out + 1] = l end
  end
  local keys = MANY[move[4]] or {}; if #keys == 0 then for n in move[4]:gmatch('%u+') do keys[#keys + 1] = ID[n] end end
  put('5', {}, late)
  if move[2] == 'air' then put('8', {}, 5); put('5', {}, 16) end
  local motion = move[3]
  if motion == 'x5' then for _ = 1, 6 do put('5', keys, 2); put('5', {}, 2) end
  elseif motion:find(' ') then for w in motion:gmatch('%S+') do if ID[w] then put('5', {ID[w]}, 3) else put(w, {}, 3) end; put('5', {}, 2) end
  else
    local charge, rest = motion:match('^%[(%d)%](%d)$')
    if charge then put(charge, {}, 70); if rest == '6' then put(rest, {}, 2) end; put(rest, keys, 3)
    else local path, each = motion, 2; if motion == '360' then path, each = '6321478', 1 end
      for i = 1, #path do put(path:sub(i, i), {}, each) end; put(path:sub(-1), keys, 3) end
  end
  return out
end

local held = {}
local function hold(...) for _, k in ipairs(held) do nb.unhold(k) end; held = {}
  for _, l in ipairs({...}) do for _, k in ipairs(l) do nb.hold(k); held[#held + 1] = k end end; nb.input.commit() end
local function step() nb.mem.set_u8(W, 0xFF5118 - B, 0); for _, p in ipairs(P) do nb.mem.set_u8(W, p + 0x214 - B, 3) end; nb.step(1) end
local function busy() for _, a in ipairs(objects()) do local r = u32(a + 0x34)
  if r > 0 and r < 0x380000 and u8(a + 0x82) ~= 0 and (r < 0x0FA000 or r >= 0x0FC000) then return true end end end

local function clash(id, a, b, apart, late)
  assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); hold()
  local wall = os.getenv('PROBE_WALLS') and (rnd(2) == 1 and 1 or 2); local gone = wall and rnd(3) == 1 and 30 or 0
  local x1 = wall == 1 and 21 + gone or wall == 2 and 747 - gone - apart or 384 - math.floor(apart / 2)
  for _ = 1, wall and 130 or 1 do nb.mem.set_u16(W, P[1] + 0x0C - B, x1); nb.mem.set_u16(W, P[2] + 0x0C - B, x1 + apart); if wall then step() end end
  for _ = 1, 40 do step() end
  local s = {script(1, a, math.max(0, -late)), script(2, b, math.max(0, late))}; local mv, S, x, y, hit, was, cam = {a, b}, {}, {}, {}, {}, {}, nil
  local last, before
  local idle, health = 0, {u8(P[1] + 0x211), u8(P[2] + 0x211)}
  for i = 1, 2 do was[i] = {s16(P[i] + 0x0C), s16(P[i] + 0x10)} end
  for t = 1, 520 do
    hold(s[1][t] or {}, s[2][t] or {}); step()
    for i, p in ipairs(P) do
      local g = u8(p + 0x60) / 2
      if u8(p + 0x211) < health[i] or g >= 14 and g <= 18 then hit[i] = hit[i] or t
      elseif mv[i] and not S[i] and t > math.max(0, i == 1 and -late or late) + (mv[i][2] == 'air' and 21 or 0) and (g >= 19 or g >= 8 and #mv[i][3] == 1 and g <= 13) then
        S[i], x[i], y[i] = t, was[i][1], FLOOR - was[i][2]; cam = cam or s16(0xFFFA96) + 64
      end
      was[i] = {s16(p + 0x0C), s16(p + 0x10)}
    end
    if hit[1] or hit[2] then before = last; break end
    last = ('%d,%d,%d'):format(was[1][1], was[2][1], s16(0xFFFA96) + 64)
    idle = u8(P[1] + 0x60) == 0 and u8(P[2] + 0x60) == 0 and t > math.max(#s[1], #s[2]) + 5 and not busy() and idle + 1 or 0
    if idle > 20 then break end
  end
  for i = 1, 2 do x[i] = x[i] or was[i][1]; y[i] = y[i] or 0 end
  local still = {'Standing still', 'ground', '', '-'}; a, b = a or still, b or still
  say(('clash|%d|%s|%s|%s|%s|%s|%s|S=%s,%s|x=%d,%d|y=%d,%d|cam=%s|hit=%s,%s|before=%s'):format(id, a[1], a[2], a[4], b[1], b[2], b[4], S[1] or '-', S[2] or '-', x[1], x[2], y[1], y[2], cam or '-', hit[1] or '-', hit[2] or '-', before or '-'))
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.step(2)
    local id = u16(P[1] + 0x52) / 2; seed = seed * 7919 + id * 104729
    local mine, ryus = moves(id), moves(9)
    local only = os.getenv('PROBE_ONLY')                     -- names of moves, |A|B|: both sides make one of these
    if only then for _, l in ipairs({mine, ryus}) do for i = #l, 1, -1 do if not only:find('|' .. l[i][1] .. '|', 1, true) then table.remove(l, i) end end end end
    if #mine > 0 then for _ = 1, tonumber(os.getenv('PROBE_COUNT') or 60) do
      local a, b = mine[rnd(#mine)], (only or rnd(4) > 1) and ryus[rnd(#ryus)] or nil
      clash(id, a, b, (only and 150 or 50) + rnd(only and 180 or 250), rnd(61) - 31)
    end end
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'matchups')

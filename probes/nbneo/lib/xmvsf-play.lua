-- X-Men vs. Street Fighter, shared by the probes that play its moves: memory, the objects in use, the list of moves and their inputs.
--   Loaded by them with dofile; not run by itself.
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
  for _, b in ipairs(os.getenv('PROBE_NORMALS') == '0' and {} or {'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}) do out[#out + 1] = {'Standing', 'ground', '5', b}; out[#out + 1] = {'Crouching', 'ground', '2', b}; out[#out + 1] = {'Jumping', 'air', '5', b} end
  return out
end

-- a move in a jump, as tools/xmvsf_jumps.py writes it: the way to jump, the motion, and the ticks before the motion begins
local function jump(move)
  local way, on, rest = move[3]:match('^(%d)/(%d+)/?(.*)$'); if not way then return nil, move[3], 21 end
  local motion = rest == '' and '5' or rest; return way, motion, math.max(5, on + 1 - (({['360'] = 7, x5 = 18})[motion] or 2 * #motion))
end
local function wait(move) return ({jump(move)})[3] end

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
  local way, motion, ticks = jump(move)
  if move[2] == 'air' then put(way or '8', {}, 5); put('5', {}, ticks - 5) end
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

-- what a character does on a tick, as xmvsf-contacts.lua explains it, and a list of those with equal ones in a row written once
local STUCK = {[0x36] = true, [0x2E] = true, [0x22] = true, [0x34] = true, [0x32] = true, [0x30] = true}
local function word(p)
  local boxes, live = u16(p + 0x70) > 0 or u16(p + 0x72) > 0 and u16(p + 0x72) < 0x8000, u8(p + 0x82) ~= 0
  return ('%X%s%s%s%s'):format(u8(p + 0xA0), u8(p + 0x85) > 0 and 'f' or '', boxes and live and 'a' or '', FLOOR - s16(p + 0x10) > 0 and '^' or '', u8(p + 0x11C) > 0 and 'g' or '')
end
local function runs(l) local o, n = {}, 0
  for i = 1, #l do n = n + 1; if l[i + 1] ~= l[i] then o[#o + 1] = l[i] .. (n > 1 and '*' .. n or ''); n = 0 end end; return table.concat(o, ' ') end

return {wait = wait, word = word, runs = runs, STUCK = STUCK, W = W, B = B, P = P, FLOOR = FLOOR, say = say, u8 = u8, u16 = u16, s16 = s16, u32 = u32, objects = objects, moves = moves, script = script, hold = hold, step = step, busy = busy}

-- X-Men: Children of the Atom: two moves against each other, at random distances and times, for tests/test_xmcota_compare.py.
--   python3 tools/xmcota_travel.py --list <list>       # the moves and how each begins; with `both` at the end those of Akuma up close too, for near-matchups.txt
--   PROBE_TMP=<the directory of one character that xmcota-specials.lua left its fight.nbs in> PROBE_TRAVEL=<list> PROBE_COUNT=60 PROBE_SEED=1 NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-matchups.lua 2>&1 | grep -a '^clash|\|^ERR'      # once per character
--   sort -t'|' -k2,2n -s <all of them> > games/xmcota/sources/matchups.txt
--   PASS: PROBE_COUNT lines each, no ERR, the same twice; over a third name a tick in hit=. All "-" would mean that nothing was pressed.
-- PROBE_ARMOUR=1: only one line, armour|character|limit|crouching HK by crouching HK. PASS for number 10: holds, holds, stuns; for anybody else: stuns.
-- PROBE_LEAST, PROBE_RANGE: distances, 51 to 300 pixels without. near-matchups.txt: PROBE_LEAST=40 PROBE_RANGE=80, the lines `12|Standing` and `1|` of the list with `both`, seeds 1 to 8.
-- PROBE_WALLS=1: one of the two at an end of the stage, or 30 pixels from it.
-- clash|character/opponent|move|ground or air|button|the opponent's move|ground or air|button|S=first tick of each move|x=where each stood on the tick before, or for who only stands
--   until a normal, before the first move|y=height on that first tick|cam=left edge of the screen on that first tick|hit=first tick each lost health or was caught, - = never|how=hit, throw, armour or block|
--   before=where each stood on the tick before that, and the left edge of the screen|came=the animation a standing attack began with, of each: which of two came out
-- "Standing still" is a move that is never made. Player one is on the left. It stops at the first contact. Everything is read as the hit pass starts [ROM 0x014F4A],
-- so a contact shows on the tick after it: that is taken off here.
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')      -- memory and inputs; none of its addresses
local W, B, P, say, u8, u16, s16, u32 = X.W, X.B, X.P, X.say, X.u8, X.u16, X.s16, X.u32
local FLOOR, CAMERA, FULL = 468, 0xFF4B84, 0x8F         -- the camera of stage 1, where fight.nbs stands: its 16 px layer
local function env(n, d) return tonumber(os.getenv(n) or d) end
local seed = env('PROBE_SEED', 1)
local function rnd(n) seed = (seed * 1103515245 % 2147483648 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
local now
local function busy()
  for _, l in ipairs({{0xFFD204, 0xFFD20C}, {0xFFD20E, 0xFFD216}}) do
    local a = u32(l[1]); for _ = 1, math.min(u16(l[2]), 112) do if a < 0xFF5004 or a >= 0xFFD204 then break end
      if u8(a + 0x83) > 0 and (u16(a + 0x70) > 0 or s16(a + 0x72) > 0) and u32(a + 0x34) > 0 then return true end; a = u32(a + 0x2C) end
  end
end
local function look()
  now = {cam = s16(CAMERA) + 64, busy = busy()}
  for i, p in ipairs(P) do now[i] = {x = s16(p + 0x0C), y = FLOOR - s16(p + 0x10), c = u16(p + 0x06) * 256 + u8(p + 0xA0), g = u8(p + 0x56) / 2, n = u8(p + 0x57) / 2, r = u32(p + 0x34), guard = u8(p + 0x19A) > 0} end
end
local low, hurt = {FULL, FULL}, {}                         -- hurt: lost health on the last tick. Looked at before the health is filled up again
local function step(n) for _ = 1, n or 1 do nb.mem.set_u8(W, 0xFF4824 - B, 0); for i, p in ipairs(P) do nb.mem.set_u8(W, p + 0x195 - B, 0x8E); nb.mem.set_u8(W, p + 0x191 - B, low[i]) end; nb.step(1); for i, p in ipairs(P) do hurt[i] = u8(p + 0x191) < low[i] end end end

local function list(id)
  local out = {}
  for line in io.lines(os.getenv('PROBE_TRAVEL')) do
    local n, name, stance, motion, button, anims = line:match('^(%d+)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)$')
    local before, rest = (motion or ''):match('^(%a+) (%d+)$')
    if tonumber(n) == id and before ~= 'after' then          -- Spiral's sword moves need the swords out first
      local m = {name = name, stance = stance, motion = motion, button = button, anims = {}, hurt = before == 'hurt', plain = name == 'Standing' or name == 'Crouching', late = stance == 'air' and X.wait({name, stance, rest or motion, button}) or 0}
      for k in anims:gmatch('%S+') do m.anims[k] = true end
      m.input = {name, stance, rest or motion, button}; out[#out + 1] = m
    end
  end
  return out
end

local function clash(id, a, b, apart, late)
  low = {a and a.hurt and 0x40 or FULL, b and b.hurt and 0x40 or FULL}
  assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); X.hold()
  local wall = os.getenv('PROBE_WALLS') and rnd(2); local gone = wall and rnd(3) == 1 and 30 or 0
  local x1 = wall == 1 and 85 + gone or wall == 2 and 811 - gone - apart or 384 - math.floor(apart / 2)
  for _ = 1, wall and 130 or 1 do nb.mem.set_u16(W, P[1] + 0x0C - B, x1); nb.mem.set_u16(W, P[2] + 0x0C - B, x1 + apart); if wall then step() end end
  step(40)
  hurt = {}; local mv, wait = {a, b}, {math.max(0, -late), math.max(0, late)}
  local s = {a and X.script(1, a.input, wait[1]) or {}, b and X.script(2, b.input, wait[2]) or {}}
  local shown = {}; local S, x, y, hit, how, cam, last, was, idle = {}, {}, {}, {}, '-', nil, '-', now, 0; local prior = now
  for t = 1, 520 do
    local lost = {hurt[1], hurt[2]}; X.hold(s[1][t] or {}, s[2][t] or {}); step()      -- on the last tick; what it does to somebody shows on this one
    for i = 1, 2 do local p, m = now[i], mv[i]
      if p.c >= 0x800 or lost[i] then hit[i] = t - 1; how = p.c >= 0xC00 and 'hit' or p.c >= 0x800 and 'throw' or 'armour'
      elseif p.guard then hit[i] = t - 1; how = 'block'
      elseif m and not S[i] and t > wait[i] + m.late and (m.anims[p.g .. '-' .. p.n] or m.anims[('%06X'):format(p.r)]) then
        S[i], x[i], y[i], shown[i] = t, x[i] or was[i].x, p.y, m.name == 'Standing' and p.g .. '-' .. p.n; cam = cam or now.cam
        local o = 3 - i; if not x[o] and (not mv[o] or mv[o].plain) then x[o] = was[o].x end
      end
    end
    if hit[1] or hit[2] then last = ('%d,%d,%d'):format(prior[1].x, prior[2].x, prior.cam); break end
    prior, was = was, now
    idle = now[1].c == 0 and now[2].c == 0 and t > math.max(#s[1], #s[2]) + 5 and not now.busy and idle + 1 or 0; if idle > 20 then break end
  end
  for i = 1, 2 do x[i] = x[i] or was[i].x; y[i] = y[i] or 0 end
  local still = {name = 'Standing still', stance = 'ground', button = '-'}; a, b = a or still, b or still
  say(('clash|%s|%s|%s|%s|%s|%s|%s|S=%s,%s|x=%d,%d|y=%d,%d|cam=%s|hit=%s,%s|how=%s|before=%s|came=%s,%s'):format(id, a.name, a.stance, a.button, b.name, b.stance, b.button, S[1] or '-', S[2] or '-', x[1], x[2], y[1], y[2], cam or '-', hit[1] or '-', hit[2] or '-', how, last, shown[1] or '-', shown[2] or '-'))
end

-- how many crouching HK in a row does somebody's armour hold? Player one stands still
local function armour(id)
  assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); X.hold(); low, hurt = {FULL, FULL}, {}; step(40); local l = {}
  for k = 1, 5 do
    nb.mem.set_u16(W, P[1] + 0x0C - B, 334); nb.mem.set_u16(W, P[2] + 0x0C - B, 384); step(4); local took, worst = false, 0
    for t = 1, 55 do X.hold({}, t < 4 and {'p2 down'} or t < 8 and {'p2 down', 'p2 fire 6'} or {}); step(); took = took or hurt[1]; worst = math.max(worst, now[1].c) end
    l[k] = ('%s sum %d'):format(not took and 'missed' or worst >= 0x800 and 'stuns' or 'holds', u8(P[1] + 0x304)); if worst >= 0x800 then break end
  end
  say(('armour|%d|limit %d|%s'):format(id, u8(P[1] + 0x305), table.concat(l, '|')))
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.dbg.on_exec(0x014F4A, look); step(2)
    local id, other = u16(P[1] + 0x50) / 2, u16(P[2] + 0x50) / 2; seed = seed * 7919 + id * 104729
    if os.getenv('PROBE_ARMOUR') then armour(id); nb.emu.quit(0); return end
    local mine, theirs = list(id), list(other)
    for _ = 1, env('PROBE_COUNT', 60) do
      local a, b = mine[rnd(#mine)], rnd(4) > 1 and theirs[rnd(#theirs)] or nil
      clash(('%d/%d'):format(id, other), a, b, env('PROBE_LEAST', 50) + rnd(env('PROBE_RANGE', 250)), rnd(61) - 31)
    end
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'matchups')

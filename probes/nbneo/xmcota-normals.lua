-- xmcota-normals.lua: which animation does each fighter of X-Men: Children of the Atom play for each button in each stance?
--
-- As xmvsf-normals.lua. Ten fighters are picked on the select screen; Juggernaut, Magneto and Akuma have no square there, so their number is
-- written over player 1's until the match begins.
--
--   for i in 0 1 2 3 4 5 6; do (cd <nbneo-rr checkout> && PROBE_PART=$i/7 PROBE_TMP=<new dir $i> NBNEO_RECORD_ON_ARRIVAL=1 SDL_AUDIODRIVER=dummy \
--     SDL_VIDEODRIVER=offscreen env -u DISPLAY timeout 110 ./build/nbneo-gui --set xmcota --rom-dir <roms> --config <new dir $i>/nbneo.conf \
--     --state-dir <new dir $i> --exit-on-script-error --script <gouki>/probes/nbneo/xmcota-normals.lua 2>&1 | grep '^xmcota| ' > part$i.txt) & done; wait
--   cat part?.txt | sort > games/xmcota/sources/normals.txt && python3 tools/xmvsf_normals.py --game xmcota
--
-- PASS: 13 "ready" lines ending in "true", 702 "press" lines (13 fighters, 9 stances, 6 buttons), no ERR; then the tool's own line.
-- press|character|stance|button 1..6 = LP MP HP LK MK HK|animation before|animations after, each group-number:frame record|distance between the two[|what else of the fighter's
-- could hit in the 40 ticks after: frame records of objects with an attack box out]
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM; the addresses below are this game's
local W, B = vsav.view(), 0xFF0000
local function say(s) io.stderr:write('xmcota| ' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u32(a) return nb.mem.u32(W, a - B) end
local P1, P2 = 0xFF4000, 0xFF4400
local function x(base) return nb.mem.u16(W, base + 0x0C - B) end
local function anim(base) return u8(base + 0x56) / 2, u8(base + 0x57) / 2 end   -- the game keeps both doubled
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end

-- the way from player 1's starting square to each fighter [MEASURED: every square]; the last three have none
local WALK = {[0] = '', [1] = 'down', [2] = 'left down', [3] = 'left', [4] = 'left left', [5] = 'left left down', [6] = 'left left left', [7] = 'right down',
  [8] = 'right', [9] = 'right right', [10] = '', [11] = '', [12] = ''}
local function fighting() return u8(0xFF4800) == 4 end
-- objects of player 1 that the hit pass goes through [ROM 0x002EC0, 0x014F18: list 0xFFD4F4, count 0xFFD4F0] with an attack box out
local function reaching(out)
  for i = 0, math.min(nb.mem.u16(W, 0xFFD4F0 - B), 60) - 1 do local a = u32(u32(0xFFD4F4) + 4 * i)
    if a >= 0xFF5004 and a < 0xFFD204 and u8(a + 0x83) ~= 0 and (nb.mem.u16(W, a + 0x70 - B) ~= 0 or nb.mem.u16(W, a + 0x72 - B) % 0x8000 ~= 0) then
      local r = ('%06X'):format(u32(a + 0x34)); if not out[r] then out[r] = true; out[#out + 1] = r end end end
end
local ATTACK = 7           -- the groups before it are standing, walking, jumping, guarding and being hit [OBSERVED]
local STANCES = {'stand', 'crouch', 'jump', 'jump forward', 'jump back', 'near', 'near crouch', 'hold back', 'hold forward'}

local function measure(id, dir)
  assert(nb.state.load(dir .. '/select.nbs')); nb.step(60)
  for k in WALK[id]:gmatch('%S+') do tap('p1 ' .. k) end
  tap('p1 fire 1')
  local ready, f = false, 0
  while not ready and f < 4000 do
    if f % 60 == 0 and not fighting() then tap('p1 fire 1'); tap('p2 fire 1') end
    if id > 9 and not fighting() then nb.mem.set_u16(W, P1 + 0x50 - B, id * 2) end
    nb.step(1); f = f + 1
    if f % 20 == 0 and fighting() and u8(P1 + 0x56) == 0 and u8(P2 + 0x56) == 0 then
      nb.state.save(dir .. '/fight.nbs'); nb.hold('p1 fire 1'); nb.hold('p2 fire 1'); nb.input.commit()
      local a, b = false, false
      for _ = 1, 8 do nb.step(1); a = a or anim(P1) >= ATTACK; b = b or anim(P2) >= ATTACK end
      nb.unhold('p1 fire 1'); nb.unhold('p2 fire 1'); nb.input.commit(); assert(nb.state.load(dir .. '/fight.nbs')); ready = a and b
    end
  end
  say(('ready|%d|%s'):format(id, tostring(ready and u8(P1 + 0x51) / 2 == id)))
  if not ready then return end
  for _, stance in ipairs(STANCES) do for b = 1, 6 do
    assert(nb.state.load(dir .. '/fight.nbs')); nb.step(30)
    local left = x(P1) < x(P2); local toward, away = left and 'p1 right' or 'p1 left', left and 'p1 left' or 'p1 right'
    local keys = {}
    if stance:find('near') then nb.hold(toward); nb.input.commit(); nb.step(150); nb.unhold(toward); nb.input.commit(); nb.step(12) end
    if stance:find('crouch') then keys = {'p1 down'} elseif stance:find('jump') then keys = {'p1 up'} end
    if stance:find('forward') then keys[#keys + 1] = toward elseif stance:find('back') then keys[#keys + 1] = away end
    for _, k in ipairs(keys) do nb.hold(k) end; nb.input.commit(); nb.step(stance:find('crouch') and 20 or 6)
    if stance:find('jump') then for _, k in ipairs(keys) do nb.unhold(k) end; nb.input.commit(); nb.step(14) end
    local before = ('%d-%d'):format(anim(P1)); local last, seen, was, apart = before, {}, before, math.abs(x(P1) - x(P2))
    nb.hold('p1 fire ' .. b); nb.input.commit()
    local reach = {}
    for i = 1, 40 do nb.step(1); reaching(reach); if i == 3 then nb.unhold('p1 fire ' .. b); nb.input.commit() end
      local now = ('%d-%d'):format(anim(P1)); 
      if now ~= last and now == was then seen[#seen + 1] = ('%s:%06X'):format(now, u32(P1 + 0x34)); last = now end; was = now end   -- the numbers can change a tick before the frame does
    say(('press|%d|%s|%d|%s|%s|%d'):format(id, stance, b, before, table.concat(seen, ' '), apart) .. (#reach > 0 and '|' .. table.concat(reach, ' ') or ''))
    for _, k in ipairs(keys) do nb.unhold(k) end; nb.input.commit()
  end end
end

nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for id = 0, 12 do if WALK[id] and id % parts == part % parts then measure(id, dir) end end
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmcota-normals')

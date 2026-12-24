-- xmvsf-normals.lua: which animation does each X-Men vs. Street Fighter character play for each button in each stance?
--
-- Powers on, picks the characters on the select screen (nothing is written to the game, except for Chun-Li's alternate,
-- number 18, who has no square of their own), waits until both fighters answer a button, then presses every button in
-- every stance and prints which animation (group and number of the character's own table) came out.
--
--   for i in 0 1 2 3 4 5; do (cd <nbneo-rr checkout> && PROBE_PART=$i/6 PROBE_TMP=<new dir $i> SDL_AUDIODRIVER=dummy SDL_VIDEODRIVER=offscreen \
--     timeout 110 ./build/nbneo-gui --set xmvsf --rom-dir <roms> --config <new dir $i>/nbneo.conf --state-dir <new dir $i> \
--     --exit-on-script-error --script <gouki>/probes/nbneo/xmvsf-normals.lua 2>&1 | grep '^xmvsf| ' > part$i.txt) & done; wait
--   cat part?.txt | sort > games/xmvsf/sources/normals.txt && python3 tools/xmvsf_normals.py
--
-- About 15 seconds for the six parts together. PASS: 18 "ready" lines, 972 "press" lines (18 characters, 9 stances, 6 buttons),
-- no ERR; tools/xmvsf_normals.py then finds every frame seen inside the animation that was named (it fails otherwise).
-- press|character|stance|button 1..6 = LP MP HP LK MK HK|animation before|animations after, each group-number:frame record
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM; the addresses below are this game's
local W, B = vsav.view(), 0xFF0000
local function say(s) io.stderr:write('xmvsf| ' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u32(a) return nb.mem.u32(W, a - B) end
local P1, P2 = 0xFF4000, 0xFF4400
local function x(base) return nb.mem.u16(W, base + 0x0C - B) end
local function anim(base) return u8(base + 0x60) / 2, u8(base + 0x61) / 2 end   -- the game keeps both doubled
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end

-- the way from player 1's starting square to each character [MEASURED: every square, pressed]
local WALK = {[1] = '', [0] = 'left', [9] = 'right', [10] = 'right right', [3] = 'up', [17] = 'up right', [16] = 'up right right', [4] = 'up left',
  [2] = 'up up', [11] = 'up up right', [13] = 'up up right right', [5] = 'up up left', [6] = 'up up up', [12] = 'up up up right',
  [14] = 'up up up right right', [7] = 'up up up left', [15] = 'up up up up', [18] = 'up up right'}
local STANCES = {'stand', 'crouch', 'jump', 'jump forward', 'jump back', 'near', 'near crouch', 'hold back', 'hold forward'}

local function measure(id, dir)
  assert(nb.state.load(dir .. '/select.nbs')); nb.step(60)
  for k in WALK[id]:gmatch('%S+') do tap('p1 ' .. k) end
  tap('p1 fire 1')
  local ready, f = false, 0
  while not ready and f < 4000 do
    if f % 60 == 0 and u8(P1 + 0x211) ~= 0x90 then tap('p1 fire 1'); tap('p2 fire 1') end
    if id == 18 and u8(P1 + 0x211) ~= 0x90 then nb.mem.set_u16(W, P1 + 0x52 - B, 36) end
    nb.step(1); f = f + 1
    if f % 20 == 0 and u8(P1 + 0x211) == 0x90 and u8(P1 + 0x60) == 0 then
      nb.state.save(dir .. '/fight.nbs'); nb.hold('p1 fire 1'); nb.hold('p2 fire 1'); nb.input.commit()
      local a, b = false, false
      for _ = 1, 8 do nb.step(1); a = a or anim(P1) == 8; b = b or anim(P2) == 8 end
      nb.unhold('p1 fire 1'); nb.unhold('p2 fire 1'); nb.input.commit(); assert(nb.state.load(dir .. '/fight.nbs')); ready = a and b
    end
  end
  say(('ready|%d|%s'):format(id, tostring(ready and u8(P1 + 0x53) / 2 == id)))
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
    local before = ('%d-%d'):format(anim(P1)); local last, seen = before, {}
    nb.hold('p1 fire ' .. b); nb.input.commit()
    for i = 1, 14 do nb.step(1); if i == 3 then nb.unhold('p1 fire ' .. b); nb.input.commit() end
      local now = ('%d-%d'):format(anim(P1)); if now ~= last then seen[#seen + 1] = ('%s:%06X'):format(now, u32(P1 + 0x34)); last = now end end
    say(('press|%d|%s|%d|%s|%s'):format(id, stance, b, before, table.concat(seen, ' ')))
    for _, k in ipairs(keys) do nb.unhold(k) end; nb.input.commit()
  end end
end

nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for id = 0, 18 do if WALK[id] and id % parts == part % parts then measure(id, dir) end end
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmvsf-normals')

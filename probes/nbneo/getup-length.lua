-- getup-length.lua -- HOW LONG DOES EACH CHARACTER TAKE TO GET UP, AND DOES THE KNOCKDOWN'S HIT TYPE CHANGE IT?
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && timeout 1800 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/getup-length.lua 2>&1 | grep '^gl|' > getup-census.txt
--   PROBE_ONLY=<slug> one character; PROBE_LEGS=kd|drive only one half; PROBE_SABOTAGE=state reads the state word one
--   byte late (+0x05..+0x08), which must make tools/vsav_getup.py refuse (no handoff, no standing tick).
--   [MEASURED 2026-10-05] ends with nb.emu.quit(0): with nb.quit() the run printed `done` and then sat until the
--   `timeout` killed it (exit 124).
--
-- WHAT IS LOGGED. No interpretation here: tools/vsav_getup.py derives every number. One snapshot of P1 per game tick
-- at MainGameLoop's top (0x008E0C) -- snapshot k is the state tick k-1 left behind -- compressed into runs of equal
--   st  the state word +0x04..+0x07 (ACTION_STATE, STATUS_1, SUB_STATE, LANDED_STATE; phobos memory-map)
--   ms  +0x140 MOVE_SUBSTATE (4 = the knockdown machine 0x024B24, 0x0A = the downed / get-up machine 0x024E5C)
--   air +0x38 AIR_STATE; ht +0x54 GET_HIT_TYPE; kt +0x5A KNOCKDOWN_TYPE; rd +0x0A ROLL_DIRECTION; rf +0x186 GROUND_ROLL_FLAG
-- and P1 events by PC (a6 = P1, the tick they ran in -- their effect shows in the NEXT snapshot) [ROM, gouki objdump]:
--   hit      0x02384E  the hit-reaction assigner reading +0x54 (past its blocked / cursed guards): the hit type at contact
--   downtime 0x027D50  GroundRollCheck's rts, just after `move.b (a0,d0.w),$26(a6)`: the down-time it loaded, by +0x54
--   handoff  0x027D52  `move.l #$02020200,4(a6)` + `move.b #10,$140(a6)`: knockdown machine -> downed / get-up machine
--
-- LEGS, all at NORMAL SPEED (normal-speed.lua, forced after every load, every leg NS.check'd), input frame-exact
-- (nb.hold + nb.input.commit + nb.step(1), one game tick per step):
--   kd     fixtures/vsavj/vsavj_kd_<slug>_{air,down,getup}.nbs, NO input: the knockdown the fixture holds (P2 Morrigan's
--          crouching HK, RECIPE.toml: hit_type 3, kd_type 0), from three different moments of it.
--   drive  fixtures/vsavj/vsavj_p1_<slug>.nbs (P1 = <slug> idle, P2 = Morrigan at round start, 176 px apart): P2 walks
--          toward P1 until within reach, then does ACTION; P1 never presses anything. ACTION = sweep (2+HK, the
--          control: must reproduce the kd fixtures' hit type), throw (6+HP), blade (623+HP, Shadow Blade).
--          The walk ends at the reach distance, or when four ticks of walking no longer close the distance.
--          A leg whose action never knocks P1 down ends at tick 500 and the generator reports it, not drops it.
local vsav   = require 'lua.game.vsav'
local Driver = require 'lua.run.phase-driver'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local E = io.stderr
local function say(s) E:write('gl| ' .. s .. '\n'); E:flush() end

local SLUGS = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon',
  'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
local ONLY = os.getenv('PROBE_ONLY')
local LEGS = os.getenv('PROBE_LEGS')
local SHIFT = os.getenv('PROBE_SABOTAGE') == 'state' and 1 or 0
local TICK, HIT, DOWNTIME, HANDOFF = 0x008E0C, 0x02384E, 0x027D50, 0x027D52

local W = function() return vsav.view() end
local B1, B2
local function u8(b, o) return nb.mem.u8(W(), b - vsav.WORK_BASE + o) end
local function u16(b, o) return u8(b, o) * 256 + u8(b, o + 1) end
local function is_p1(frame)
  local r = nb.dbg.regs(frame); return r and (r.a[6] % 0x1000000) == B1
end

local held = {}
local function hold(keys)
  local want = {}
  for _, k in ipairs(keys) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end

local function load(fx)
  local ok, err = nb.state.load(fx); if not ok then error('load ' .. fx .. ': ' .. tostring(err)) end
  hold({}); B1, B2 = vsav.player_base(1), vsav.player_base(2); NS.apply()
end

-- one leg: `plan(t)` returns the keys for tick t (nil = none) and may return 'stop'. Logs runs + events.
local function leg(slug, name, fx, max, plan)
  load(fx)
  local tick, rows, events = 0, {}, {}
  local hooks = {}
  local function snap()
    local b = B1
    return { st = ('%02X%02X%02X%02X'):format(u8(b, 4 + SHIFT), u8(b, 5 + SHIFT), u8(b, 6 + SHIFT), u8(b, 7 + SHIFT)),
             ms = u8(b, 0x140), air = u8(b, 0x38), ht = u8(b, 0x54), kt = u8(b, 0x5A), rd = u8(b, 0x0A), rf = u8(b, 0x186) }
  end
  rows[0] = snap()
  hooks[#hooks + 1] = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W(), 0xFF8116 - vsav.WORK_BASE, 0)
    tick = tick + 1; rows[tick] = snap()
  end)
  hooks[#hooks + 1] = nb.dbg.on_exec(HIT, function(_, fr)
    if is_p1(fr) then events[#events + 1] = ('hit t=%d ht=%d kt=%d'):format(tick, u8(B1, 0x54), u8(B1, 0x5A)) end
  end)
  hooks[#hooks + 1] = nb.dbg.on_exec(DOWNTIME, function(_, fr)
    if is_p1(fr) then events[#events + 1] = ('downtime t=%d ht=%d timer=%d rd=%d f1a8=%d'):format(tick, u8(B1, 0x54),
      u8(B1, 0x26), u8(B1, 0x0A), u8(B1, 0x1A8)) end
  end)
  hooks[#hooks + 1] = nb.dbg.on_exec(HANDOFF, function(_, fr)
    if is_p1(fr) then events[#events + 1] = ('handoff t=%d'):format(tick) end
  end)
  NS.mark()
  local steps, stood = 0, nil
  for t = 1, max do
    local keys, stop = plan(t, rows[tick])
    if stop then break end
    hold(keys or {}); nb.step(1); steps = steps + 1
    local s = rows[tick]
    -- stop 20 ticks after P1 is standing (+0x04/05 = 0x0200) once the downed machine has been seen
    if s and s.st:sub(1, 4) == '0200' and stood == nil and steps > 1 then
      for k = 0, tick - 1 do if rows[k] and rows[k].ms == 0x0A then stood = tick; break end end
    end
    if stood and tick >= stood + 20 then break end
  end
  hold({})
  for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
  NS.check(steps, slug .. ' ' .. name)
  -- runs
  local function key(r) return ('st=%s ms=%02X air=%02X ht=%02X kt=%02X rd=%02X rf=%02X'):format(r.st, r.ms, r.air, r.ht, r.kt, r.rd, r.rf) end
  local a, cur = 0, key(rows[0])
  for k = 1, tick + 1 do
    local kk = rows[k] and key(rows[k]) or nil
    if kk ~= cur then
      say(('run %s %s t=%d-%d %s'):format(slug, name, a, k - 1, cur)); a, cur = k, kk
    end
  end
  for _, e in ipairs(events) do say(('ev %s %s %s'):format(slug, name, e)) end
  say(('end %s %s ticks=%d steps=%d char=0x%02X'):format(slug, name, tick, steps, u8(B1, 0x382)))
end

-- ---------------------------------------------------------------- the drive legs
local P2 = {}
for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk', 'left', 'right', 'down', 'up' }) do P2[b] = assert(Driver.slug(b, 2)) end
local function p2_toward() return u16(B1, 0x10) > u16(B2, 0x10) and P2.right or P2.left end
local function p2_away() return u16(B1, 0x10) > u16(B2, 0x10) and P2.left or P2.right end
local function dist() return math.abs(u16(B1, 0x10) - u16(B2, 0x10)) end
-- ACTIONS: reach (walk until dist <= reach), then the scripted keys tick by tick (fwd/back resolved when the walk ends)
local ACTIONS = {
  sweep = { reach = 80, seq = { { 'down', 'hk' }, { 'down', 'hk' }, { 'down' }, { 'down' } } },
  throw = { reach = 40, seq = { { 'fwd' }, { 'fwd', 'hp' }, { 'fwd', 'hp' } } },
  blade = { reach = 60, seq = { { 'fwd' }, { 'fwd' }, { 'down' }, { 'down' }, { 'down', 'fwd' }, { 'down', 'fwd', 'hp' }, { 'down', 'fwd', 'hp' } } },
}
local ORDER = { 'sweep', 'throw', 'blade' }

local function drive_plan(act)
  local phase, i, fwd, back, kd_at, last_d, still = 'walk', 0, nil, nil, nil, nil, 0
  return function(t, s)
    -- knocked down / thrown: P1 left the plain hit-reaction sub-state (+0x140 non-zero: 4 knockdown, 0x0E thrown)
    if s and s.ms ~= 0 and not kd_at then kd_at = t end
    if t > 500 and not kd_at then return nil, true end
    if phase == 'walk' then
      -- walk until within reach, or until the walk stops closing the distance (push boxes touching: a wide
      -- defender such as Sasquatch never lets the attacker reach 40 px)
      local d = dist()
      still = (d == last_d) and still + 1 or 0; last_d = d
      if d > act.reach and still < 4 and t < 300 then return { p2_toward() } end
      phase, fwd, back = 'act', p2_toward(), p2_away()
    end
    if phase == 'act' then
      i = i + 1
      local step = act.seq[i]
      if not step then phase = 'done'; return {} end
      local keys = {}
      for _, k in ipairs(step) do keys[#keys + 1] = (k == 'fwd') and fwd or ((k == 'back') and back or P2[k]) end
      return keys
    end
    return {}
  end
end

nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs(SLUGS) do
      if not ONLY or ONLY == slug then
        if not LEGS or LEGS == 'kd' then
          for _, which in ipairs({ 'air', 'down', 'getup' }) do
            leg(slug, 'kd_' .. which, ('fixtures/vsavj/vsavj_kd_%s_%s.nbs'):format(slug, which), 300, function() return {} end)
          end
        end
        if not LEGS or LEGS == 'drive' then
          for _, a in ipairs(ORDER) do
            leg(slug, 'drive_' .. a, ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(slug), 700, drive_plan(ACTIONS[a]))
          end
        end
      end
    end
  end)
  if not ok then say('ERROR ' .. tostring(err)) end
  say('done'); nb.emu.quit(0)
end)

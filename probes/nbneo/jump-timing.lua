-- jump-timing.lua -- PREJUMP, AIRTIME AND LANDING, PER CHARACTER AND JUMP DIRECTION, AT NORMAL SPEED.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && timeout 1800 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/jump-timing.lua 2>&1 | grep '^probe|'
--   (<scratch>/nbneo.conf: a copy of a config with `speed = 50` -- emulator PACING only; the game's own speed is
--    forced to NORMAL below and every leg is NS.check'd one tick per drawn frame.)
--   PROBE_ONLY=anakaris ... to run one character.
--
-- The output is the source of games/vsav/sources/jump-timing-census.txt; tools/vsav_jump_timing.py turns it into
-- games/vsav/jump-timing.json (tracked) and the fact database reads that.
--
-- FIXTURES: fixtures/vsavj/vsavj_p1_<slug>.nbs (P1 = that character, standing). char_id is read through
-- vsav.field (nb.mem.u8, xor-aware) -- a raw byte read reports 0 (Bulleta) for everyone.
--
-- WHAT IS COUNTED. Game speed forced NORMAL after every load, every leg NS.check'd (one tick per drawn frame).
-- Input is scheduled by drawn FRAME; everything MEASURED is a TICK snapshot taken by a hook on MainGameLoop's top
-- (0x008E0C), because a tick straddles the frame boundary (tick-frame-straddle.lua). Snapshot k is the state tick
-- k-1 left behind, so only differences are meaningful. The boundaries are the game's own bytes (wiki "Jump Timing,
-- Per Character -- Measured at Normal Speed"):
--   inp    first snapshot with UP in +0x123 (bit 3) -- the game read the input
--   js     first snapshot with ACTION_SUB_STATE (+0x06) == 6 -- the ground machine read UP held (0x0272D2) and wrote
--          0x02000600 (0x027314). inp == js on every row: read and acted on in the same tick
--   air    first snapshot with AIR_STATE (+0x38) ~= 0 -- prejump's anim ended (0x022A38..0x022A48), or Anakaris's
--          float (0x0267CC) / diagonal (0x026A9C) arm set it
--   land   first snapshot after `air` with AIR_STATE == 0 -- Physics_IntegrateAndGroundTest reported the floor
--          (0x022A72..0x022A7C); LANDED_STATE becomes 4 (the landing animation)
--   free   first snapshot after `land` with ACTION_SUB_STATE ~= 6 -- the landing animation ended (0x026D36)
-- LEGS per (character, direction):
--   base    hold the digit from frame HOLD until the frame AIR_STATE is seen, then nothing: inp, js, air, land, free
--   rejump  as base, then the digit held again from the base leg's landing FRAME on: the first tick a NEW jump state
--           starts (sub-state 6 with LANDED_STATE 0 after the landing)
--   attack  as base, plus LP on one frame: landing frame -1, 0, +1. Reports which TICK read LP (+0x126 bit 0)
--           relative to the landing tick, and the state window around it (A = attacking, p = LP pressed)
--   airjump (neutral only) UP pressed again 15 frames after take-off: does the jump re-arm in the air?
--   Anakaris also: his float's Y and +0x152/+0x153 per tick, and a leg with UP held throughout.
local vsav  = require 'lua.game.vsav'
local Tour  = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER = N.PLAYER

local SLUGS = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon',
  'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
local DIRS = { { 'neutral', '8' }, { 'forward', '9' }, { 'back', '7' } }
local HOLD, LIMIT = 6, 260
local ONLY = os.getenv('PROBE_ONLY')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local B1, tr
local function u8(off) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + off) end
local function f(name) return vsav.field(vsav.view(), B1, name) end

local function load(slug)
  local fx = ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(slug)
  -- release everything the last leg held FIRST: nb.hold survives a state load, so a leg that ended holding UP
  -- (rejump) or LP (attack) would start the next leg mid-jump or mid-attack [MEASURED: it did, first run]
  NS.release()
  local ok, err = nb.state.load(fx); if not ok then error('load ' .. fx .. ': ' .. tostring(err)) end
  nb.wait(1); B1 = vsav.player_base(1); tr = tr or Tour.new(1)
  NS.apply()
end

local function snap()
  local yv = vsav.s32(f('y_vel'))
  return { sub = f('status2'), landed = f('landed'), air = f('air'), y = bit.band(bit.rshift(f('y_full'), 16), 0xFFFF) - f('floor'),
           yv = yv, up = bit.band(bit.rshift(u8(PLAYER.INPUT_HELD + 1), 3), 1), att = f('attacking'), x = f('x_pos'),
           x2 = vsav.field(vsav.view(), vsav.player_base(2), 'x_pos'), facing = f('facing'),
           ft = u8(0x152), fc = u8(0x153), b3b4 = u8(0x3B4),
           lp = bit.band(u8(PLAYER.INPUT_PRESSED), 1) }   -- LP's press bit: +0x126 (high byte) bit 0 -- the lag probe
                                                           -- saw LP as 0x0100 in the +0x122 word
end

-- run one leg; plan(frame, fev, right) returns the keys to hold on that drawn frame (fev = frame-sampled events,
-- used only to schedule input). Everything MEASURED is TICK-sampled: a hook on MainGameLoop's top (0x008E0C)
-- snapshots P1 once per tick, because a tick straddles the frame boundary (tick-frame-straddle.lua) and a
-- per-frame sample can put a state change in the wrong frame. Snapshot k = the state tick k-1 left behind.
-- A forward jump from the fixture's spacing (P1 x 552, P2 x 728) CROSSES the opponent for two characters [MEASURED,
-- first full run: Jedah lands at x 786 and turns round (sub-state 0x08) instead of playing the landing animation;
-- Anakaris at 803]. For those forward legs only, P1 is moved back to x MOVE_X right after the load (before the
-- normal-speed settle) so the jump lands short of the opponent; the output says so (`moved=`).
local MOVE_X, MOVE_FOR = 440, { jedah = true, anakaris = true }
local move_x
local function leg(slug, plan)
  load(slug)
  if move_x then vsav.poke(vsav.view(), B1, 'x_pos', move_x); NS.step({}); NS.step({}) end
  local right = tr:side_right()
  local ticks, ftick = {}, {}
  local h = nb.dbg.on_exec(N.ROUTINE.MAIN_LOOP_TICK, function() ticks[#ticks + 1] = snap() end)
  local fev = { right = right }
  NS.mark()
  local n, stop = 0, nil
  for fr = 1, LIMIT do
    NS.step(plan(fr, fev, right)); n = fr; ftick[fr] = #ticks
    local s = snap()
    if s.air ~= 0 and not fev.air then fev.air = fr end
    if fev.air and not fev.land and s.air == 0 then fev.land = fr end
    if fev.land and not stop and s.sub ~= 6 then stop = fr + 6 end
    if stop and fr >= stop then break end
  end
  NS.check(n, slug)
  nb.dbg.off_exec(h)
  local ev = { right = right, start = ticks[1] }
  for k, s in ipairs(ticks) do
    if s.up == 1 and not ev.inp then ev.inp = k end
    if s.lp == 1 and not ev.lp then ev.lp = k end
    if s.sub == 6 and not ev.js then ev.js = k; ev.js_yv = s.yv end
    if s.air ~= 0 and not ev.air then ev.air = k; ev.air_yv = s.yv end
    if ev.air and not ev.land and s.air == 0 then ev.land = k; ev.land_landed = s.landed end
    if ev.land and not ev.free and s.sub ~= 6 then ev.free = k; ev.free_sub = s.sub end
    if ev.land and not ev.rejump and k > ev.land and s.sub == 6 and s.landed == 0 then ev.rejump = k end
  end
  return ev, ticks, fev, ftick
end

-- run-length encoding of the trace over (sub, landed, air) -- the state walk, compactly
local function walk(trace)
  local out, last, from = {}, nil, 1
  for t = 1, #trace + 1 do
    local s = trace[t]
    local k = s and ('%02X/%02X/%02X'):format(s.sub, s.landed, s.air)
    if k ~= last then
      if last then out[#out + 1] = ('%s@%d-%d'):format(last, from, t - 1) end
      last, from = k, t
    end
  end
  return table.concat(out, ' ')
end

local function v(x) return x == nil and '-' or tostring(x) end

local function window(ticks, a, b)
  local out = {}
  for k = math.max(1, a), math.min(#ticks, b) do
    local s = ticks[k]
    out[#out + 1] = ('%d:%02X/%02X/%02X%s%s'):format(k, s.sub, s.landed, s.air, s.att ~= 0 and 'A' or '', s.lp == 1 and 'p' or '')
  end
  return table.concat(out, ' ')
end

nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs(SLUGS) do
      if not ONLY or ONLY == slug then
        for _, d in ipairs(DIRS) do
          local dir, digit = d[1], d[2]
          move_x = (dir == 'forward' and MOVE_FOR[slug]) and MOVE_X or nil
          -- BASE: hold the digit from frame HOLD until the frame AIR_STATE is seen non-zero, then nothing
          local base, ticks, bf = leg(slug, function(fr, fev, right)
            if fr >= HOLD and not fev.air then return tr:sticks(digit, right) end
            return {}
          end)
          local chr = vsav.field(vsav.view(), B1, 'char')
          local peak = 0
          for _, s in ipairs(ticks) do if s.y > peak then peak = s.y end end
          say(('base %s char=0x%02X dir=%s inp=%s js=%s air=%s land=%s free=%s free_sub=%s land_landed=%s '
               .. 'js_yv=%s air_yv=%s peak=%d start_sub=%d start_air=%d b3b4=%d right=%s')
              :format(slug, chr, dir, v(base.inp), v(base.js), v(base.air), v(base.land), v(base.free),
                      v(base.free_sub), v(base.land_landed), v(base.js_yv), v(base.air_yv), peak,
                      base.start.sub, base.start.air, base.start.b3b4, tostring(base.right)))
          -- positions: a forward jump that CROSSES the opponent lands into a turn-around, not the landing animation
          local s0, sl = ticks[1], ticks[base.land or #ticks]
          say(('pos %s dir=%s moved=%s x1=%d x2=%d facing=%d  at_land x1=%d x2=%d facing=%d crossed=%s')
              :format(slug, dir, v(move_x), s0.x, s0.x2, s0.facing, sl.x, sl.x2, sl.facing,
                      tostring((s0.x < s0.x2) ~= (sl.x < sl.x2))))
          say(('walk %s %s %s'):format(slug, dir, walk(ticks)))
          if slug == 'anakaris' then
            local ys, fts = {}, {}
            for k = base.js or 1, math.min(#ticks, (base.free or #ticks)) do
              ys[#ys + 1] = ticks[k].y; fts[#fts + 1] = ('%d:%d'):format(ticks[k].ft, ticks[k].fc)
            end
            say(('ytrace %s %s from=%s %s'):format(slug, dir, v(base.js), table.concat(ys, ',')))
            say(('floattimer %s %s from=%s %s'):format(slug, dir, v(base.js), table.concat(fts, ',')))
          end
          if base.land and bf.land then
            local FA, FL = bf.air, bf.land
            -- REJUMP: the digit again from the landing frame on (released while airborne, so no air input)
            local rj = leg(slug, function(fr, fev, right)
              if fr >= HOLD and fr < FA then return tr:sticks(digit, right) end
              if fr >= FL then return tr:sticks(digit, right) end
              return {}
            end)
            say(('rejump %s dir=%s land=%s inp_again=%s rejump=%s free=%s'):format(slug, dir, v(rj.land), '-', v(rj.rejump), v(rj.free)))
            -- ATTACK: LP pressed on one frame around the landing frame; which TICK read it, and what it became
            for _, dd in ipairs({ -1, 0, 1 }) do
              local at, atk = leg(slug, function(fr, fev, right)
                if fr >= HOLD and fr < FA then return tr:sticks(digit, right) end
                if fr == FL + dd then return { tr.S.lp } end
                return {}
              end)
              say(('attack %s dir=%s frame=FL%+d land=%s lp=%s lp-land=%s free=%s free_sub=%s  %s')
                  :format(slug, dir, dd, v(at.land), v(at.lp), at.lp and at.land and (at.lp - at.land) or '-',
                          v(at.free), v(at.free_sub), window(atk, (at.land or 2) - 2, (at.land or 2) + 3)))
            end
          end
        end
        -- AIR JUMP: a neutral jump, UP released after take-off and PRESSED again 15 frames later for 3 frames. The
        -- airborne ladder calls 0x0272F6 (UP pressed, CHAR_ID == 0, +0x197 == 0) -> 0x02738A [ROM]; does anyone
        -- else re-arm? `rearm` = the first tick Y_VELOCITY rises while airborne (a new take-off), `l12` = ticks in
        -- LANDED_STATE 0x12, `rearm_yv` = the velocity it re-armed to.
        do
          local aj, ajt = leg(slug, function(fr, fev, right)
            if fr >= HOLD and not fev.air then return tr:sticks('8', right) end
            if fev.air and fr >= fev.air + 15 and fr < fev.air + 18 then return tr:sticks('8', right) end
            return {}
          end)
          local rearm, ryv, l12 = nil, nil, 0
          for k = (aj.air or 1) + 1, math.min(#ajt, aj.land or #ajt) do
            if ajt[k].landed == 0x12 then l12 = l12 + 1 end
            if not rearm and ajt[k].air ~= 0 and ajt[k].yv > ajt[k - 1].yv then rearm, ryv = k, ajt[k].yv end
          end
          say(('airjump %s air=%s land=%s rearm=%s rearm_yv=%s l12=%d'):format(slug, v(aj.air), v(aj.land), v(rearm), v(ryv), l12))
        end
        -- Anakaris: also the float with UP held throughout (does holding extend or change it?)
        if slug == 'anakaris' then
          local held, ticks = leg(slug, function(fr) if fr >= HOLD and fr < 200 then return tr:sticks('8') end return {} end)
          say(('heldfloat %s js=%s air=%s land=%s free=%s'):format(slug, v(held.js), v(held.air), v(held.land), v(held.free)))
          say(('walk %s neutral-held %s'):format(slug, walk(ticks)))
        end
      end
    end
    say('done')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe jump timing')

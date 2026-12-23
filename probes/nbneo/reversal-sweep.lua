-- reversal-sweep.lua -- THE REVERSAL (a special on the first frame the character can act), PER CHARACTER: for each stock character knocked down
-- (fixtures/vsavj/vsavj_kd_<slug>_down.nbs, P1 = that character), buffer one single-button special's
-- motion during the knockdown and find the EARLIEST frame the game accepts it.
--
--   cd ~/dev/anita/nbneo-rr && timeout 3000 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/reversal-sweep.lua 2>&1 | grep '^probe|'
--   PROBE_ONLY=morrigan ... to run one character.
--
-- Cases: probes/nbneo/reversal-sweep-cases.lua (generated: motion + handler from gouki
-- tools/attempt-table.py --stock, move ids from phobos MOVE_MOTION). Method:
-- F = first frame lua.model.phase-model stops reporting P1 `downed`; the button lands on P = F+d for
-- d = PROBE_LO..PROBE_HI (default -4..3), each direction digit held 2 frames before it, the last digit held
-- with the button. NORMAL SPEED and frame-exact input via normal-speed.lua (every leg NS.check'd).
-- ACCEPTED = one of the move's ids at +0x106, a move sub-state at +0x06 (SPECIAL 0x0E, ES_SPECIAL 0x10, or METER_MOVE 0x12 -- every
-- accepted meter move enters 0x12, meter-move-gates.lua), and P1 attacking, by F+30.
-- Per character: A = earliest accepted P; whether A-1 is refused; and a CONTROL (button alone at A)
-- that must NOT publish the move. The move's own handler is hooked too (ran vs accepted).
local vsav  = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour  = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, SUB_STATE, ROUTINE = N.PLAYER, N.SUB_STATE, N.ROUTINE

local CASES = dofile(os.getenv('PROBE_CASES') or '/home/nbee/dev/gouki/probes/nbneo/reversal-sweep-cases.lua')
local ONLY  = os.getenv('PROBE_ONLY')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local B1, tr, C
local function role1() local ok, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); return ok and r or 'err' end
local function moveid() return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.MOVE_ID) end
local function u8(off) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + off) end
local function is_move_sub(v) return v == SUB_STATE.SPECIAL or v == SUB_STATE.ES_SPECIAL or v == SUB_STATE.METER_MOVE end
local function is_id(v) for _, i in ipairs(C.ids) do if i == v then return true end end return false end

local function load(fx)
  local ok, err = nb.state.load(fx); if not ok then error('load ' .. fx .. ': ' .. tostring(err)) end
  nb.wait(1); B1 = vsav.player_base(1); tr = tr or Tour.new(1)
  NS.apply()          -- NORMAL SPEED after every load; every leg ends in NS.check
  -- PROBE_STOCKS=n: set P1's METER_STOCKS (+0x109) after the load -- an EX/ES handler refuses at 0 (0x02923A)
  if os.getenv('PROBE_STOCKS') then nb.mem.set_u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, tonumber(os.getenv('PROBE_STOCKS'))) end
  if os.getenv('PROBE_SHOW') then
    local W = vsav.view(); local b = B1 - vsav.WORK_BASE
    E:write(('probe| state after load: +0x109 stocks %d  +0xA6 %02X%02X\n'):format(nb.mem.u8(W, b + PLAYER.METER_STOCKS), nb.mem.u8(W, b + PLAYER.INJECTED_MOVE_DATA_1), nb.mem.u8(W, b + PLAYER.INJECTED_MOVE_DATA_1 + 1)))
  end
end

local function find_F(fx)
  load(fx)
  for f = 1, 300 do NS.step({}); if role1() ~= 'downed' then return f end end
  return nil
end

local function with(list, x) local t = {} for _, v in ipairs(list) do t[#t + 1] = v end t[#t + 1] = x; return t end
-- PROBE_BUTTONS=2: press two of the family together (LP+MP / LK+MK) -- a meter move's handler refuses one (0x02923A)
local function buttons()
  local two = os.getenv('PROBE_BUTTONS') == '2'
  if C.family == 'P' then return two and { tr.S.lp, tr.S.mp } or { tr.S.lp } end
  return two and { tr.S.lk, tr.S.mk } or { tr.S.lk }
end
local function withb(list) local t = with(list, nil) for _, b in ipairs(buttons()) do t[#t + 1] = b end return t end

-- one leg; motion=false presses the button alone at P. Returns accepted_frame, handler_ran_frame
local function leg(fx, F, P, motion)
  load(fx)
  local h = nb.dbg.on_exec(C.handler, function() end); local h0 = nb.dbg.hits(h)
  local sched = {}
  if motion and C.type == 'charge' then
    -- CHARGE: hold the charge digit from frame 1 (the first frame after the load) up to P-1, then the release
    -- digit + button at P. Whether the hold counts while knocked down is what the sweep window measures.
    local hold, rel = C.motion:sub(1, 1), C.motion:sub(2, 2)
    for f = 1, P - 1 do sched[f] = tr:sticks(hold) end
    sched[P] = withb(tr:sticks(rel))
  elseif motion and C.type == 'rotation' then
    -- ROTATION: the circle 6 3 2 1 4 7 8 9 (twice for a 720), 2 frames a step, ending at P-1; the button at P.
    local ring = { '6', '3', '2', '1', '4', '7', '8', '9' }
    local seq = {}
    for _ = 1, (C.motion == '720' and 2 or 1) do for _, dg in ipairs(ring) do seq[#seq + 1] = dg end end
    for i, dg in ipairs(seq) do local f0 = P - 2 * (#seq - i + 1); sched[f0] = tr:sticks(dg); sched[f0 + 1] = tr:sticks(dg) end
    sched[P] = buttons()
  elseif motion then
    local d = C.motion; local n = #d
    -- LEAD: also hold the LAST digit for 2 frames before the button (PROBE_LEAD=1); without it the last
    -- direction and the button arrive on the same frame.
    local lead = (os.getenv('PROBE_LEAD') == '1') and 1 or 0
    for i = 1, n - 1 + lead do
      local dg = d:sub(math.min(i, n), math.min(i, n))
      local f0 = P - 2 * (n - 1 + lead - i + 1)
      sched[f0] = tr:sticks(dg); sched[f0 + 1] = tr:sticks(dg)
    end
    sched[P] = withb(tr:sticks(d:sub(n, n)))
  else
    sched[P] = buttons()
  end
  local acc, ran, rolled
  -- PER-TICK LOG (PROBE_TICKS=1): every P1 move-list check (0x027B6C, attributed by a6) records the tick, the state
  -- bytes +0x04..+0x07, the press byte +0x126 and the handler's hits so far -- independent of frame boundaries.
  local tlog, th, dh = {}, nil, nil
  if os.getenv('PROBE_TICKS') then
    local tick = 0
    -- each tick top also records P1's +0x06, so "did the special start" does not depend on the move list
    -- still being walked afterwards (it is not, once a special is under way)
    th = nb.dbg.on_exec(ROUTINE.MAIN_LOOP_TICK, function() tick = tick + 1; tlog[#tlog + 1] = { t = tick, top = true, s6 = u8(PLAYER.SUB_STATE) } end)
    dh = nb.dbg.on_exec(ROUTINE.SPECIAL_ATTEMPT_DISPATCH, function(pc, fr)
      local r = nb.dbg.regs(fr)
      if r and r.a[6] % 0x1000000 == B1 then
        tlog[#tlog + 1] = { t = tick, s4 = u8(PLAYER.ACTION_STATE), s5 = u8(PLAYER.STATUS_1), s6 = u8(PLAYER.SUB_STATE), s7 = u8(PLAYER.LANDED_STATE),
                             btn = u8(PLAYER.INPUT_PRESSED), hits = nb.dbg.hits(h) - h0 }
      end
    end)
  end
  NS.mark()
  local LAST = math.max(F, P) + 30
  for f = 1, LAST do
    NS.step(sched[f] or {})
    if not ran and nb.dbg.hits(h) > h0 then ran = f end
    -- ACCEPTED: the move's id published AND a move sub-state (SPECIAL, or METER_MOVE for a meter move) AND attacking.
    -- The id alone is not enough: several moves are id 0x00, which is also +0x106's resting value.
    if not acc and is_id(moveid()) and is_move_sub(u8(PLAYER.SUB_STATE)) and role1() == 'attacking' then acc = f end
    -- ROLLED: GROUND_ROLL_FLAG (+0x186) set, or ROLL_DIRECTION (+0x0A) non-zero WHILE STILL DOWNED --
    -- +0x0A is also the jump type, so outside the knockdown it says nothing about a roll.
    local r = u8(PLAYER.ROLL_DIRECTION)
    if u8(PLAYER.GROUND_ROLL_FLAG) == 1 or (r ~= 0 and role1() == 'downed') then rolled = rolled or (r >= 0x80 and 'away' or (r ~= 0 and 'toward' or 'flag')) end
  end
  NS.check(LAST, C.slug)
  nb.dbg.off_exec(h)
  if th then nb.dbg.off_exec(th); nb.dbg.off_exec(dh) end
  -- the tick that first saw the button (+0x126 non-zero) and its starting state; and whether the special state
  -- (+0x06 == 0x0E) appeared at a later P1 check
  local tinfo
  for i, e in ipairs(tlog) do
    if not e.top and e.btn ~= 0 then
      local special = false
      for j = i + 1, #tlog do if is_move_sub(tlog[j].s6) then special = true; break end end
      tinfo = ('btn@t%d start %02X%02X%02X%02X -> %s'):format(e.t, e.s4, e.s5, e.s6, e.s7, special and 'special' or 'no special')
      break
    end
  end
  return acc, ran, rolled, tinfo
end

nb.task(function()
  local ok, err = pcall(function()
    for _, c in ipairs(CASES) do
      C = c
      if (not ONLY or ONLY == c.slug) and (not os.getenv('PROBE_TYPE') or os.getenv('PROBE_TYPE') == (c.type or 'motion')) then
        local fx = ('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(c.slug)
        local F = find_F(fx)
        if not F then say(('%-9s FAIL never left downed'):format(c.slug)) else
          local chr = vsav.field(vsav.view(), B1, 'char')
          local results, A = {}, nil
          local LO, HI = tonumber(os.getenv('PROBE_LO') or '-4'), tonumber(os.getenv('PROBE_HI') or '3')
          for d = LO, HI do                            -- earliest first
            local P = F + d
            local acc, ran, rolled, tinfo = leg(fx, F, P, true)
            results[#results + 1] = ('F%+d:%s%s'):format(d, acc and (acc == P and 'Y' or ('Y@%+d'):format(acc - P)) or (ran and 'r' or '.'),
                                                         rolled and ('(roll ' .. rolled .. ')') or '')
            if tinfo then say(('          tick  F%+d  %s'):format(d, tinfo)) end
            if acc and not A then A = P end
          end
          local verdict
          if not A then
            verdict = 'NEVER accepted in the swept window'
          else
            local prev_acc, prev_ran = leg(fx, F, A - 1, true)
            local ctl_acc = leg(fx, F, A, false)
            verdict = ('first accepted F%+d; one frame earlier %s; control (button alone at A) %s')
              :format(A - F, prev_acc and 'ALSO accepted (window starts earlier than swept)' or (prev_ran and 'handler ran, REFUSED' or 'not reached'),
                      ctl_acc and 'PUBLISHED THE MOVE (witness not discriminating)' or 'no move')
          end
          say(('%-9s char 0x%02X  %s%s+%s (%s)  F=%d  %s'):format(c.slug, chr, c.type == 'charge' and ('[' .. c.motion:sub(1,1) .. ']' .. c.motion:sub(2) .. ' charge ' .. c.charge .. ' ') or (c.type == 'rotation' and 'rotation ' or ''), c.type == 'charge' and '' or c.motion, c.family, c.name, F, verdict))
          say(('          sweep %s   (Y accepted on the press frame, r handler ran but refused, . neither)'):format(table.concat(results, ' ')))
        end
      end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe reversal sweep')

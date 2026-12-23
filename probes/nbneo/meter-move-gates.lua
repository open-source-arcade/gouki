-- meter-move-gates.lua -- DO ALL 31 METER MOVES REALLY NEED TWO BUTTONS AND A STOCK? (measures the ROM claim)
--
--   cd ~/dev/anita/nbneo-rr && timeout 3000 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/meter-move-gates.lua 2>&1 | grep '^probe|'
--   PROBE_ONLY=<slug> runs one character; PROBE_AT=n presses n frames after standing (default 6);
--   PROBE_NAME=<substring> runs only the moves whose name contains it; PROBE_STEP=n holds each motion digit n frames.
--
-- [ROM] each case's handler calls 0x02923A (gouki tools/attempt_block_wiki.py meter_check): a single button is
-- refused (table 0x029382), and METER_STOCKS +0x109 must be non-zero. Cases: meter-move-cases.lua (generated).
-- Per move, three legs from the character's knockdown fixture (vsavj_kd_<slug>_down), NORMAL SPEED, frame-exact:
--   ONE  : motion + one button (LP / LK), cost stocks      -- expected refused
--   TWO  : motion + two buttons (LP+MP / LK+MK), cost stocks -- expected accepted, spending `cost` (printed -n)
--   NONE : motion + two buttons, cost-1 stocks             -- expected refused
-- cost = the case's `cost` (meter stocks the move takes), 1 when absent.
-- The button lands at P = F + PROBE_AT, F = first frame the phase model stops reporting P1 `downed`; the motion
-- digits are held 2 frames each before P (a repeated digit gets a neutral frame between), a charge [2]8 holds 2
-- from the load, a 720 is two rings 6321478 9 ending at P-1. HANDLER RAN = the handler's entry was executed at
-- least once (the recogniser nominated the move: the input itself was right). ACCEPTED = a stock was spent
-- (+0x109 dropped) within 40 frames; only the meter check spends it, so a refused leg cannot. Printed with the
-- frame offset and P1's sub-state +0x06 at that frame (not required: Water Jail is 0x12, not the 0x0E of a special). A leg whose handler never ran says
-- nothing about the gate and is reported as `no-input`, not as refused. A refusal is attributed: `refused` = the
-- meter check took its refusal exit 0x029316; `pre-check` = the handler refused before calling it (no verdict).
local vsav  = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour  = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
local CASES = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/meter-move-cases.lua')
local ONLY = os.getenv('PROBE_ONLY')
local AT = tonumber(os.getenv('PROBE_AT') or '6')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local B1, tr
local function u8(o) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + o) end
local function role1() local ok, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); return ok and r or 'err' end
local function with(list, xs) local t = {} for _, v in ipairs(list) do t[#t + 1] = v end for _, x in ipairs(xs) do t[#t + 1] = x end return t end

local function load(fx, stocks)
  assert(nb.state.load(fx)); nb.wait(1)
  B1 = vsav.player_base(1); tr = tr or Tour.new(1); NS.apply()
  if stocks then nb.mem.set_u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, stocks) end
end

local function find_F(fx)
  load(fx)
  for f = 1, 300 do NS.step({}); if role1() ~= 'downed' then return f end end
end

local function schedule(C, P, buttons)
  local s = {}
  if C.motion:find(' ') then                              -- button SEQUENCE ('LP MP 6 MK MK'): each token held
    local seq = {}                                          -- PROBE_STEP frames, a free frame after each, last at P
    for t in C.motion:gmatch('%S+') do seq[#seq + 1] = t end
    local W = tonumber(os.getenv('PROBE_STEP') or '1')
    for i, t in ipairs(seq) do
      local f0 = P - (W + 1) * (#seq - i)
      local k = t:match('^%d$') and tr:sticks(t) or { tr.S[t:lower()] }
      for j = 0, W - 1 do s[f0 + j] = k end
    end
  elseif C.motion:sub(1, 1) == '[' then                   -- charge [h]r
    local hold, rel = C.motion:sub(2, 2), C.motion:sub(4, 4)
    for f = 1, P - 1 do s[f] = tr:sticks(hold) end
    s[P] = with(tr:sticks(rel), buttons)
  elseif C.motion == '720' then
    -- the ring STARTS at up-back and ENDS on back: a ring ending on 9 starts a jump the moment the character
    -- stands (sub-state 0x0A), and the kicks then arrive in pre-jump [MEASURED: Sasquatch, diag of 0x029ED2].
    -- PROBE_STEP frames per step (default 2): a short get-up (Sasquatch F=29) cannot fit 32 frames of ring
    -- after the load, and the steps that fall before frame 1 are silently lost.
    local ring = { '7', '8', '9', '6', '3', '2', '1', '4' }
    local W = tonumber(os.getenv('PROBE_STEP') or '2')
    local seq = {}
    for _ = 1, 2 do for _, d in ipairs(ring) do seq[#seq + 1] = d end end
    if P - W * #seq < 1 then error(('720 ring needs %d frames before P=%d; lower PROBE_STEP or raise PROBE_AT'):format(W * #seq, P)) end
    for i, d in ipairs(seq) do local f0 = P - W * (#seq - i + 1); for j = 0, W - 1 do s[f0 + j] = tr:sticks(d) end end
    s[P] = buttons
  else
    local seq = {}
    for i = 1, #C.motion do
      local d = C.motion:sub(i, i)
      if seq[#seq] == d then seq[#seq + 1] = '5' end      -- 22: down, neutral, down
      seq[#seq + 1] = d
    end
    local W = tonumber(os.getenv('PROBE_STEP') or '2')   -- frames each digit is held (PROBE_STEP)
    local E = C.split and P - W or P                       -- the frame the last direction starts
    for i = 1, #seq - 1 do
      local f0 = E - W * (#seq - i)
      local k = seq[i] == '5' and {} or tr:sticks(seq[i]); for j = 0, W - 1 do s[f0 + j] = k end
    end
    if C.split then
      -- SPLIT (the 22 moves): recogniser 0x02A030 takes ONE pattern step per tick and every step needs a NEW
      -- press in +0x1AC -- pattern 0x02A6A8 (data view) = 0x0084 down, 0x0084 down, 0x0F90 punch (bit 4 = last).
      -- The last direction and the button on one frame satisfy only the down step; the button goes one frame later.
      for j = 0, W - 1 do s[E + j] = tr:sticks(seq[#seq]) end
      s[P] = buttons
    else
      s[P] = with(tr:sticks(seq[#seq]), buttons)
    end
  end
  return s
end

local function leg(C, fx, F, buttons, stocks)
  load(fx, stocks)
  local h = nb.dbg.on_exec(C.handler, function(pc, fr) end); local h0 = nb.dbg.hits(h)
  -- WHO REFUSED: the meter check's entries (ground 0x02923A, air 0x029244) and its refusal exit 0x029316, P1 only.
  -- 'refused' alone cannot tell the meter check from a gate the handler applies before calling it (range, air...)
  local mc, mx = 0, 0
  local function mine(fr) local r = nb.dbg.regs(fr); return r and r.a[6] % 0x1000000 == B1 end
  local mh = { nb.dbg.on_exec(ROUTINE.METER_CHECK, function(pc, fr) if mine(fr) then mc = mc + 1 end end),
               nb.dbg.on_exec(ROUTINE.METER_CHECK_AIR, function(pc, fr) if mine(fr) then mc = mc + 1 end end),
               nb.dbg.on_exec(ROUTINE.METER_CHECK_REFUSE, function(pc, fr) if mine(fr) then mx = mx + 1 end end) }
  local P = F + AT
  local s = schedule(C, P, buttons)
  NS.mark()
  local LAST = P + 40
  local acc, sub
  for f = 1, LAST do
    NS.step(s[f] or {})
    if not acc and f >= P and u8(PLAYER.METER_STOCKS) < stocks then acc = f - P; sub = u8(PLAYER.SUB_STATE) end
  end
  NS.check(LAST, C.slug .. ' ' .. C.name)
  local ran = nb.dbg.hits(h) - h0
  nb.dbg.off_exec(h); for _, x in ipairs(mh) do nb.dbg.off_exec(x) end
  if ran == 0 then return 'no-input' end
  if acc then return ('ACCEPTED@+%d/%02X-%d'):format(acc, sub, stocks - u8(PLAYER.METER_STOCKS)) end
  -- refused BY the meter check (it ran and took its refusal exit) vs refused before reaching it
  return mx > 0 and 'refused' or (mc > 0 and 'refused?' or 'pre-check')
end

nb.task(function()
  local ok, err = pcall(function()
    local Fs, tally = {}, { pass = 0, fail = 0, noinput = 0 }
    for _, C in ipairs(CASES) do
      if (not ONLY or ONLY == C.slug) and (not os.getenv('PROBE_NAME') or C.name:find(os.getenv('PROBE_NAME'), 1, true)) then
        local fx = ('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(C.slug)
        Fs[C.slug] = Fs[C.slug] or find_F(fx)
        local F = Fs[C.slug]
        local one = C.family == 'P' and { tr.S.lp } or { tr.S.lk }
        local two = C.family == 'P' and { tr.S.lp, tr.S.mp } or { tr.S.lk, tr.S.mk }
        -- a move costing n stocks is given exactly n; NONE gives n-1, which a multi-stock handler refuses itself
        -- (cmpi #n,+0x109) before the meter check -- so its NONE leg reads `pre-check`, and that is the expected answer
        local cost = C.cost or 1
        local r1, r2, r0
        if C.motion:find(' ') then   -- a sequence has no one-vs-two-buttons leg: ONE is reported 'refused' by definition
          r1, r2, r0 = 'refused', leg(C, fx, F, {}, cost), leg(C, fx, F, {}, cost - 1)
        else
          r1, r2, r0 = leg(C, fx, F, one, cost), leg(C, fx, F, two, cost), leg(C, fx, F, two, cost - 1)
        end
        local none_ok = r0 == 'refused' or (cost > 1 and r0 == 'pre-check')
        local good = r1 == 'refused' and r2:sub(1, 8) == 'ACCEPTED' and none_ok
        if r0 == 'pre-check' and cost > 1 then r0 = 'refused<' .. cost end
        local noin = r1 == 'no-input' or r2 == 'no-input' or r0 == 'no-input'
                  or r1 == 'pre-check' or r2 == 'pre-check' or (r0 == 'pre-check' and cost == 1)
        if good then tally.pass = tally.pass + 1 elseif noin then tally.noinput = tally.noinput + 1 else tally.fail = tally.fail + 1 end
        local lbl = C.motion:find(' ') and C.motion or (C.motion .. C.family .. C.family)
        say(('%-9s %06X %-14s %-22s ONE %-9s TWO %-12s NONE %-9s %s'):format(C.slug, C.handler, lbl,
              C.name, r1, r2, r0, good and 'as the ROM says' or (noin and 'NO VERDICT (input not recognised, or refused before the meter check)' or 'DISAGREES')))
      end
    end
    say(('SUMMARY %d as the ROM says, %d disagree, %d no verdict (input not recognised)'):format(tally.pass, tally.fail, tally.noinput))
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'meter move gates')

-- es-special-gates.lua -- THE ES VERSION OF AN ORDINARY SPECIAL: two buttons of the family + a stock.
--
--   cd ~/dev/anita/nbneo-rr && timeout 1800 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/es-special-gates.lua 2>&1 | grep '^probe|'
--   PROBE_ONLY=<slug>
--
-- [ROM] An ES-capable special's handler reads its button strength through ROUTINE.BUTTON_STRENGTH (0x02904A,
-- punches) / BUTTON_STRENGTH_KICK (0x029062): one button -> PLAYER.STRENGTH (+0x102) 0/2/4; two or three -> 6 (ES)
-- IF METER_STOCKS is non-zero, else downgraded to the weakest pressed (LM, LH, LMH -> 0; MH -> 2; table 0x0290AE).
-- It then ends in ROUTINE.START_SPECIAL (0x02984C): sub-state 0x0E, or -- strength 6 -- sub-state 0x10 and one
-- stock spent (0x029864). Here, per move, three legs from the character's knockdown fixture, normal speed:
--   ONE  : motion + one button, 1 stock   -- expected sub-state 0x0E, strength 0/2/4, no stock spent
--   TWO  : motion + two buttons, 1 stock  -- expected sub-state 0x10, strength 6, one stock spent
--   NONE : motion + two buttons, 0 stocks -- expected sub-state 0x0E, strength downgraded, nothing spent
-- Recorded at START_SPECIAL's entry (P1 only): +0x102 and the stocks; then the sub-state the move entered (the
-- first of 0x0E / 0x10 / 0x12 seen after the press) and the stocks 30 frames later.
local vsav = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE, SUB_STATE = N.PLAYER, N.ROUTINE, N.SUB_STATE
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local ONLY = os.getenv('PROBE_ONLY')
local AT = 6

-- handler addresses from the move-priority pages; all read strength and end in START_SPECIAL (ROM scan)
local CASES = {
  { slug = 'morrigan', motion = '236', fam = 'P', name = 'Soul Fist',        handler = 0x039920 },
  { slug = 'demitri',  motion = '236', fam = 'P', name = 'Chaos Flare',      handler = 0x030026 },
  { slug = 'bulleta',  motion = '214', fam = 'P', name = 'Basket',           handler = 0x02E0A4 },
  { slug = 'victor',   motion = '623', fam = 'K', name = 'Giga Burn',        handler = 0x034502 },
  { slug = 'qbee',     motion = '214', fam = 'K', name = 'Delta-A',          handler = 0x049266 },
  { slug = 'anakaris', motion = '22',  fam = 'P', name = 'Coffin',           handler = 0x03B910, split = true },
  { slug = 'lilith',   motion = '214', fam = 'K', name = 'Merry Twirl',      handler = 0x04DEDE },
}

local B1, tr
local function u8(o) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + o) end
local function load(fx, stocks)
  assert(nb.state.load(fx)); nb.wait(1); NS.apply()
  B1 = vsav.player_base(1); tr = tr or Tour.new(1)
  nb.mem.set_u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, stocks)
end
local function find_F(fx)
  load(fx, 0)
  for f = 1, 300 do NS.step({}); local ok, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); if ok and r ~= 'downed' then return f end end
end
local function with(a, b) local t = {} for _, v in ipairs(a) do t[#t + 1] = v end for _, v in ipairs(b) do t[#t + 1] = v end return t end

local function schedule(C, P, buttons)
  local s, seq, W = {}, {}, 2
  for i = 1, #C.motion do local d = C.motion:sub(i, i); if seq[#seq] == d then seq[#seq + 1] = '5' end; seq[#seq + 1] = d end
  local Ef = C.split and P - W or P                 -- the 22 recogniser needs the button a tick after the last down
  for i = 1, #seq - 1 do local f0 = Ef - W * (#seq - i); local k = seq[i] == '5' and {} or tr:sticks(seq[i]); for j = 0, W - 1 do s[f0 + j] = k end end
  if C.split then for j = 0, W - 1 do s[Ef + j] = tr:sticks(seq[#seq]) end; s[P] = buttons
  else s[P] = with(tr:sticks(seq[#seq]), buttons) end
  return s
end

local function leg(C, fx, F, buttons, stocks)
  load(fx, stocks)
  local at
  local h = nb.dbg.on_exec(ROUTINE.START_SPECIAL, function(pc, fr) local r = nb.dbg.regs(fr)
    if r and r.a[6] % 0x1000000 == B1 and not at then at = { str = u8(PLAYER.STRENGTH), stocks = u8(PLAYER.METER_STOCKS) } end end)
  local hh = nb.dbg.on_exec(C.handler, function() end); local h0 = nb.dbg.hits(hh)
  local P = F + AT
  local s = schedule(C, P, buttons)
  NS.mark()
  local sub
  for f = 1, P + 30 do
    NS.step(s[f] or {})
    local v = u8(PLAYER.SUB_STATE)
    if f >= P and not sub and (v == SUB_STATE.SPECIAL or v == SUB_STATE.ES_SPECIAL or v == SUB_STATE.METER_MOVE) then sub = v end
  end
  NS.check(P + 30, C.slug .. ' ' .. C.name)
  local ran = nb.dbg.hits(hh) - h0
  nb.dbg.off_exec(h); nb.dbg.off_exec(hh)
  if ran == 0 then return 'no-input' end
  if not at then return 'refused' end
  return ('sub %s str %d spent %d'):format(sub and ('%02X'):format(sub) or '--', at.str, stocks - u8(PLAYER.METER_STOCKS)), sub, at.str, stocks - u8(PLAYER.METER_STOCKS)
end

nb.task(function()
  local ok, err = pcall(function()
    local pass, n = 0, 0
    for _, C in ipairs(CASES) do
      if not ONLY or ONLY == C.slug then
        local fx = ('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(C.slug)
        local F = find_F(fx)
        local one = C.fam == 'P' and { tr.S.lp } or { tr.S.lk }
        local two = C.fam == 'P' and { tr.S.lp, tr.S.mp } or { tr.S.lk, tr.S.mk }
        local r1, s1, t1, x1 = leg(C, fx, F, one, 1)
        local r2, s2, t2, x2 = leg(C, fx, F, two, 1)
        local r0, s0, t0, x0 = leg(C, fx, F, two, 0)
        local good = s1 == SUB_STATE.SPECIAL and t1 == 0 and x1 == 0
                 and s2 == SUB_STATE.ES_SPECIAL and t2 == 6 and x2 == 1
                 and s0 == SUB_STATE.SPECIAL and t0 == 0 and x0 == 0
        n = n + 1; if good then pass = pass + 1 end
        say(('%-9s %-12s %s+%s  ONE[%s]  TWO[%s]  NONE[%s]  %s'):format(C.slug, C.name, C.motion, C.fam, r1, r2, r0, good and 'as the ROM says' or 'DIFFERS / no verdict'))
      end
    end
    say(('SUMMARY %d of %d as the ROM says'):format(pass, n))
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'es special gates')

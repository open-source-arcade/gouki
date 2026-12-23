-- throw-reversal-gates.lua -- WHY DO COMMAND-THROW REVERSALS REFUSE? (the rotation legs of reversal-sweep.lua)
--
--   cd ~/dev/anita/nbneo-rr && timeout 1200 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/throw-reversal-gates.lua 2>&1 | grep '^probe|'
--
-- [ROM] 360+P (Demitri 0x02FFB2, Bishamon 0x0418D6): needs an MP or HP press (andi.b #6 on +0x126|+0x128 -- LP
-- is masked out), then 0x029406 "can I throw them" on the OPPONENT (a1 = +0x32): state word 0x0200 or 0x0204,
-- +0x143 throw-protection 0, +0x38 grounded, +0x147 invincibility 0, +0x11E 0, a hurtbox, and a box overlap
-- (0x019172) -- refusing at 0x02947A; then the grounded check 0x0290B2.
-- 720+K (Victor 0x034612, Sasquatch 0x046E32): 0x02923A with d1 = 1 -- the meter check with TWO KICKS.
-- Here: each character knocked down; the circle (twice for 720) entered during the knockdown, the button(s) on a
-- standing frame; optional meter stock poked. Logs the opponent's fields at the handler entry, every refusal at
-- 0x02947A with the ppc of the test that sent it there, and whether the move came out (+0x106).
local vsav = require 'lua.game.vsav'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local CASES = {
  { slug = 'demitri',   handler = 0x02FFB2, id = 0x08, laps = 1, buttons = { 'hp' },       stocks = nil },
  { slug = 'bishamon',  handler = 0x0418D6, id = 0x0A, laps = 1, buttons = { 'hp' },       stocks = nil },
  -- 720s: the circle must END WHILE STILL DOWN, or its up-directions jump the player (0x02923A then refuses on
  -- +0x38 airborne). P = the first standing frame from reversal-sweep.lua's F; 1 frame per step.
  { slug = 'victor',    handler = 0x034612, id = 0x18, laps = 2, buttons = { 'lk', 'mk' }, stocks = 1, press = 35, step = 1 },
  { slug = 'sasquatch', handler = 0x046E32, id = 0x0E, laps = 2, buttons = { 'lk', 'mk' }, stocks = 1, press = 29, step = 1 },
}
local RING = { '6', '3', '2', '1', '4', '7', '8', '9' }

nb.task(function()
  local ok, err = pcall(function()
    local tr
    for _, c in ipairs(CASES) do
      assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(c.slug))); nb.wait(1)
      local B1, B2 = vsav.player_base(1), vsav.player_base(2); tr = tr or Tour.new(1); NS.apply()
      local function u8(b, o) return nb.mem.u8(vsav.view(), b - vsav.WORK_BASE + o) end
      local function s16(b, o) local v = u8(b, o) * 256 + u8(b, o + 1); return v >= 0x8000 and v - 0x10000 or v end
      if c.stocks then nb.mem.set_u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, c.stocks) end
      local log = {}
      local hh = nb.dbg.on_exec(c.handler, function(pc, fr) local r = nb.dbg.regs(fr)
        if r and r.a[6] % 0x1000000 == B1 then
          log[#log + 1] = ('ENTRY  opp state %02X%02X%02X%02X +143 %d +38 %d +147 %d +11E %d | dx %d | stocks %d')
            :format(u8(B2, PLAYER.ACTION_STATE), u8(B2, PLAYER.STATUS_1), u8(B2, PLAYER.SUB_STATE), u8(B2, PLAYER.LANDED_STATE),
                    u8(B2, PLAYER.THROW_PROTECTION), u8(B2, PLAYER.AIR_STATE), u8(B2, PLAYER.INVULN_TIMER),
                    u8(B2, 0x11E),   -- +0x11E: unnamed -- no VSAV name in phobos or the wiki; one of 0x029406's gates
                    math.abs(s16(B2, PLAYER.X_POS) - s16(B1, PLAYER.X_POS)), u8(B1, PLAYER.METER_STOCKS))
        end end)
      local mh = nb.dbg.on_exec(ROUTINE.METER_CHECK_REFUSE, function(pc, fr) local r = nb.dbg.regs(fr)
        if r and r.a[6] % 0x1000000 == B1 then log[#log + 1] = ('METER/BUTTON CHECK REFUSED (0x029316 from ppc %06X) state %02X%02X%02X%02X'):format(r.ppc % 0x1000000, u8(B1, PLAYER.ACTION_STATE), u8(B1, PLAYER.STATUS_1), u8(B1, PLAYER.SUB_STATE), u8(B1, PLAYER.LANDED_STATE)) end end)
      local fh = nb.dbg.on_exec(ROUTINE.THROW_CHECK_REFUSE, function(pc, fr) local r = nb.dbg.regs(fr)
        if r and r.a[6] % 0x1000000 == B1 then log[#log + 1] = ('THROW CHECK REFUSED (0x02947A from ppc %06X)'):format(r.ppc % 0x1000000) end end)
      -- circle during the knockdown, ending on frame P-1; the button(s) on frame P (P well after standing)
      local P = c.press or tonumber(os.getenv('PROBE_PRESS') or '40')
      local ST = c.step or 2
      local seq = {}
      for _ = 1, c.laps do for _, d in ipairs(RING) do seq[#seq + 1] = d end end
      local sched = {}
      for i, d in ipairs(seq) do local f0 = P - ST * (#seq - i + 1); for k = 0, ST - 1 do sched[f0 + k] = tr:sticks(d) end end
      local keys = {}; for _, b in ipairs(c.buttons) do keys[#keys + 1] = tr.S[b] end; sched[P] = keys
      NS.mark()
      local came
      -- +0x06 == 0x02 stays a literal: what sub-state 0x02 means outside the hurt state is not established here
      for f = 1, P + 30 do NS.step(sched[f] or {}); if not came and u8(B1, PLAYER.MOVE_ID) == c.id and u8(B1, PLAYER.SUB_STATE) ~= 0x02 then came = f end end
      NS.check(P + 30, c.slug)
      nb.dbg.off_exec(hh); nb.dbg.off_exec(fh); nb.dbg.off_exec(mh)
      say(('%-9s %s+%s%s  press frame %d  -> %s'):format(c.slug, c.laps == 2 and '720' or '360', table.concat(c.buttons, '+'),
            c.stocks and (' (stock ' .. c.stocks .. ')') or '', P, came and ('CAME OUT (+0x106 = 0x%02X)'):format(c.id) or 'no move'))
      for _, l in ipairs(log) do say('          ' .. l) end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'throw reversal gates')

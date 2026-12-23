-- water-jail-gates.lua -- WHICH CONDITION REFUSES AULBATH'S WATER JAIL (623+P, handler 0x044D52) AS A REVERSAL?
--
--   cd ~/dev/anita/nbneo-rr && timeout 600 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/water-jail-gates.lua 2>&1 | grep '^probe|'
--
-- [ROM] 0x044D52: refuse if +0x14C or +0x115 (IS_DASHING); else jsr 0x02923A (d1 = 0), which refuses (moveq #0 at
-- its exit 0x029316) unless: +0x38 == 0 (grounded), +0x175, +0x171, +0x119 all 0; a5 bytes +0x10E/+0x10D/+0x8A/
-- +0x15D all 0; +0x111 == 0 or == +0x110; METER_STOCKS +0x109 != 0; then a state test on +0x04 (0x02020400 takes
-- a separate path at 0x02931A) / +0x04.w == 0x0200 with +0x06 not in {14,16,18,22,26} ... (see the disassembly).
-- Here: Aulbath knocked down, one meter stock poked after the load, 623+LP buffered during the knockdown, the
-- button pressed on a standing frame. Hooks the handler entry and 0x02923A's refusal exit 0x029316 and logs every
-- field above at each, so the failing gate can be read off. Normal speed, frame-exact input.
local vsav = require 'lua.game.vsav'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, GLOBAL, ROUTINE = N.PLAYER, N.GLOBAL, N.ROUTINE
local WATER_JAIL = 0x044D52   -- Aulbath's Water Jail handler (wiki "Move Priority — Aulbath")
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

nb.task(function()
  local ok, err = pcall(function()
    assert(nb.state.load('fixtures/vsavj/vsavj_kd_aulbath_down.nbs')); nb.wait(1)
    local B1 = vsav.player_base(1); local tr = Tour.new(1); NS.apply()
    local W = function() return vsav.view() end
    local function p(o) return nb.mem.u8(W(), B1 - vsav.WORK_BASE + o) end
    local function a5(o) return nb.mem.u8(W(), N.SYSTEM_BASE - vsav.WORK_BASE + o) end
    nb.mem.set_u8(W(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, 1)
    local function fields()
      return ('state %02X%02X%02X%02X  +14C %d +115 %d | +38 %d +175 %d +171 %d +119 %d | a5 10E %d 10D %d 8A %d 15D %d | +111 %d +110 %d | stocks %d')
        :format(p(PLAYER.ACTION_STATE), p(PLAYER.STATUS_1), p(PLAYER.SUB_STATE), p(PLAYER.LANDED_STATE),
                p(0x14C),   -- +0x14C: unnamed -- no name in phobos or the wiki (the attempt-block page reads it, unnamed)
                p(PLAYER.IS_DASHING), p(PLAYER.AIR_STATE), p(PLAYER.DASH_ATTACK), p(PLAYER.IS_TECH_HIT), p(PLAYER.CHAIN_FLAG),
                a5(GLOBAL.DISARMAMENT), a5(GLOBAL.TIME_OVER_LOSE), a5(GLOBAL.TIME_OVER_WIN), a5(GLOBAL.DISARMAMENT_INTRO),
                p(0x111),   -- +0x111: unnamed -- wiki "VSAV Dark Force" lists it as (unnamed), paired with +0x110
                p(PLAYER.IN_DARK_FORCE), p(PLAYER.METER_STOCKS))
    end
    local log = {}
    local hh = nb.dbg.on_exec(WATER_JAIL, function(pc, fr) local r = nb.dbg.regs(fr)
      if r and r.a[6] % 0x1000000 == B1 then log[#log + 1] = 'ENTRY   ' .. fields() end end)
    local rh = nb.dbg.on_exec(ROUTINE.METER_CHECK_REFUSE, function(pc, fr) local r = nb.dbg.regs(fr)
      if r and r.a[6] % 0x1000000 == B1 then log[#log + 1] = ('REFUSED at 0x029316 (from ppc %06X)  '):format(r.ppc % 0x1000000) .. fields() end end)
    -- 623+LP: 6,6 2,2 then 3+LP at frame P (standing: F was ~32 for this fixture)
    local P = tonumber(os.getenv('PROBE_PRESS') or '36')
    local sched = { [P - 4] = tr:sticks('6'), [P - 3] = tr:sticks('6'), [P - 2] = tr:sticks('2'), [P - 1] = tr:sticks('2') }
    -- PROBE_PP=1: press LP+MP together (0x029350 refuses any single punch: table 0x029382 maps 1/2/4 -> 0xFF)
    -- PROBE_BTNS="lp,hp" etc: the punches pressed together (default LP; PROBE_PP=1 = LP+MP, kept for the first runs)
    local btns = os.getenv('PROBE_BTNS') or (os.getenv('PROBE_PP') == '1' and 'lp,mp' or 'lp')
    local keys = tr:sticks('3'); for b in btns:gmatch('[^,]+') do keys[#keys + 1] = tr.S[b] end; sched[P] = keys
    NS.mark()
    for f = 1, P + 20 do NS.step(sched[f] or {}) end
    NS.check(P + 20, 'water jail')
    nb.dbg.off_exec(hh); nb.dbg.off_exec(rh)
    say(('press at frame %d (%s); %d logged event(s); after: +0x06 %02X +0x106 %02X +0x107 strength %d stocks %d')
          :format(P, btns, #log, p(PLAYER.SUB_STATE), p(PLAYER.MOVE_ID), p(PLAYER.MOVE_STRENGTH), p(PLAYER.METER_STOCKS)))
    for _, l in ipairs(log) do say(l) end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'water jail gates')

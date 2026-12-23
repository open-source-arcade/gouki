-- wakeup-protection.lua -- THROW PROTECTION (+0x143) AND THE REVERSAL WINDOW (+0x174) AROUND A KNOCKDOWN GET-UP,
-- per character.
--
--   cd ~/dev/anita/nbneo-rr && timeout 1800 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/wakeup-protection.lua 2>&1 | grep '^probe|'
--
-- [ROM] The generic standing transition (0x025FBA..0x025FDE) sets +0x143 = 5 and ADDS 5 to +0x174 (and, after a
-- roll, gives the OPPONENT +0x143 = 4); Q-Bee's get-up handler does the same pair itself (0x04A776 / 0x04A77C);
-- Morrigan's sets +0x174 = 5 one tick earlier (0x039180). All three timers (+0x147, +0x174, +0x143) count down
-- once per tick at 0x02246E..0x022488, after the move-list check. +0x143 is read by the opponent's throw checks.
-- Here: each stock character knocked down (vsavj_kd_<name>_down), NO input, normal speed, every leg tick-checked.
-- At each tick top (MainGameLoop 0x008E0C): P1's state +0x04..+0x07, +0x143, +0x174, +0x147. Hooks record which of
-- the three writers fired, on which tick. Prints the ticks from 2 before standing to the first tick both are 0.
local vsav = require 'lua.game.vsav'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local SLUGS = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon',
  'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
local WRITERS = { [ROUTINE.RECOVER_FROM_HITSTUN_THROW_PROTECTION_WRITE] = 'generic',
                  [ROUTINE.QBEE_GETUP_THROW_PROTECTION_WRITE] = 'qbee-handler',
                  [ROUTINE.MORRIGAN_GETUP_REVERSAL_WRITE] = 'morrigan-handler' }
local ONLY = os.getenv('PROBE_ONLY')

nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs(SLUGS) do
      if not ONLY or ONLY == slug then
        assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(slug))); nb.wait(1)
        local B1 = vsav.player_base(1); NS.apply()
        local function u8(o) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + o) end
        local tick, rows, fired = 0, {}, {}
        local th = nb.dbg.on_exec(ROUTINE.MAIN_LOOP_TICK, function()
          tick = tick + 1
          rows[tick] = { s = ('%02X%02X%02X%02X'):format(u8(PLAYER.ACTION_STATE), u8(PLAYER.STATUS_1), u8(PLAYER.SUB_STATE), u8(PLAYER.LANDED_STATE)),
                        tp = u8(PLAYER.THROW_PROTECTION), rw = u8(PLAYER.REVERSAL_WINDOW), iv = u8(PLAYER.INVULN_TIMER) }
        end)
        local wh = {}
        for addr, name in pairs(WRITERS) do
          wh[#wh + 1] = nb.dbg.on_exec(addr, function(pc, fr) local r = nb.dbg.regs(fr)
            if r and r.a[6] % 0x1000000 == B1 then fired[#fired + 1] = ('%s@t%d'):format(name, tick) end end)
        end
        NS.mark()
        for f = 1, 80 do NS.step({}) end
        NS.check(80, slug)
        nb.dbg.off_exec(th); for _, h in ipairs(wh) do nb.dbg.off_exec(h) end
        local S
        for t = 1, tick do if rows[t].s:sub(1, 4) == '0200' then S = t; break end end
        local out = {}
        if S then
          for t = math.max(1, S - 2), tick do
            local r = rows[t]
            out[#out + 1] = ('t%+d:%s/tp%d/rw%d%s'):format(t - S, r.s:sub(1, 4) == '0200' and 'up' or 'dn', r.tp, r.rw, r.iv > 0 and ('/iv' .. r.iv) or '')
            if t > S and r.tp == 0 and r.rw == 0 then break end
          end
        end
        say(('%-9s first standing tick S=%s  writers: %s'):format(slug, tostring(S), #fired > 0 and table.concat(fired, ' ') or 'none'))
        say('          ' .. table.concat(out, ' '))
      end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'wakeup protection')

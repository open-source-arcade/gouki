-- reversal-window-writers.lua -- who opens the +0x174 reversal window (phobos REVERSAL) during a knockdown get-up,
-- per character: a write-watch on P1+0x174 records each non-zero write's value, tick and writer (ppc). Normal speed,
-- no input. Run from the nbneo-rr root with --script. Behind the Bishamon note on the gouki wiki page
-- "Knockdown -- What Each Player Can Do" (his Kienzan refuses unless the window is open).
local vsav = require 'lua.game.vsav'
local NS = dofile('/home/nbee/dev/gouki/probes/nbneo/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs({ 'bishamon', 'morrigan' }) do
      assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(slug))); nb.wait(1)
      local B1 = vsav.player_base(1); NS.apply()
      local tick, out = 0, {}
      local th = nb.dbg.on_exec(ROUTINE.MAIN_LOOP_TICK, function() tick = tick + 1 end)
      local wh = nb.dbg.on_watch(B1 + PLAYER.REVERSAL_WINDOW, B1 + PLAYER.REVERSAL_WINDOW, 'write', function(addr, size, value, is_write)
        local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER)
        if value ~= 0 and r then out[#out + 1] = ('t%d value %d ppc %06X'):format(tick, value, r.ppc % 0x1000000) end
      end)
      for f = 1, 40 do NS.step({}) end
      nb.dbg.off_watch(wh); nb.dbg.off_exec(th)
      local seen, uniq = {}, {}
      for _, o in ipairs(out) do local p = o:match('ppc (%x+)'); local v = o:match('value (%d+)')
        if not seen[p .. v] then seen[p .. v] = true; uniq[#uniq + 1] = o end end
      say(slug .. ' non-zero writes to +0x174 (first per writer): ' .. table.concat(uniq, ' | '))
    end
  end)
  if not ok then say('ERR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'revwriter')

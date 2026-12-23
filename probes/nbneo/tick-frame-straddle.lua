-- tick-frame-straddle.lua -- for each game tick: the drawn frame the tick began in vs the frame P1's move-list
-- check (0x027B6C) ran in. Shows the frame-sampling artefact behind a per-FRAME 'first accepted' (gouki
-- wiki "Knockdown -- What Each Player Can Do", correction 2026-10-04). Run from the nbneo-rr root with --script.
local vsav = require 'lua.game.vsav'
local Frameskip = require 'lua.model.frameskip'
local NS = dofile('/home/nbee/dev/gouki/probes/nbneo/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs({ 'demitri', 'morrigan' }) do
      assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(slug))); nb.wait(1)
      local B1 = vsav.player_base(1); NS.apply()
      local frame = 0; local log = {}
      local th = nb.dbg.on_exec(Frameskip.TICK_ADDR, function() log[#log + 1] = { kind = 'T', frame = frame } end)
      local dh = nb.dbg.on_exec(ROUTINE.SPECIAL_ATTEMPT_DISPATCH, function(pc, fr)
        local r = nb.dbg.regs(fr); if r and r.a[6] % 0x1000000 == B1 then
          local W = vsav.view(); local b = B1 - vsav.WORK_BASE
          log[#log + 1] = { kind = 'P1', frame = frame, st = ('%02X%02X%02X%02X'):format(nb.mem.u8(W,b+PLAYER.ACTION_STATE),nb.mem.u8(W,b+PLAYER.STATUS_1),
                                                                                  nb.mem.u8(W,b+PLAYER.SUB_STATE),nb.mem.u8(W,b+PLAYER.LANDED_STATE)) }
        end end)
      for f = 1, 40 do frame = f; NS.step({}) end
      nb.dbg.off_exec(th); nb.dbg.off_exec(dh)
      -- tick index for each P1 dispatch, and the frame it ran in vs the frame its tick began in
      local t, tick_frame, out = 0, nil, {}
      for _, e in ipairs(log) do
        if e.kind == 'T' then t = t + 1; tick_frame = e.frame
        elseif t >= 1 then out[#out + 1] = ('t%d:tickF%d/P1F%d%s'):format(t, tick_frame, e.frame, e.st:sub(1,4) == '0202' and 'd' or 'S') end
      end
      say(slug .. ': ' .. table.concat(out, ' ', math.max(1, #out - 14)))
    end
  end)
  if not ok then say('ERR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'straddle')

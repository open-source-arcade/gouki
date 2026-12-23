-- throw-hits.lua -- WHAT HAPPENS AFTER A THROW CONNECTS: the grab, the hits while held, the final hit and release.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_ONLY=zabel PROBE_BTN=hp timeout 300 xvfb-run -a ./build/nbneo-gui --set vsavj \
--     --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/throw-hits.lua 2>&1 | grep '^probe|'
--
-- [ROM] ROUTINE.THROW_TEST_AND_GRAB grabs (defender 0x02060000); ROUTINE.THROW_HIT is a hit while holding;
-- ROUTINE.THROW_HIT_AND_RELEASE the final hit and release; ROUTINE.THROW_RELEASE a release with no hit.
-- Here: P1 (PROBE_ONLY, default Morrigan) stood idle 60 frames, P2 placed 30 px away, forward + PROBE_BTN, no
-- mashing, normal speed. Every call of those routines for P1 is logged with the frame (0 = the press), the box id
-- in d0, and P2's life (+0x50, read at the call -- the hit's damage shows at the NEXT line) and state.
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local ROUTINE, PLAYER = N.ROUTINE, N.PLAYER
local vsav = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local ENT = { [ROUTINE.THROW_TEST_AND_GRAB] = 'test+grab', [ROUTINE.THROW_HIT_AND_RELEASE] = 'hit+release',
  [ROUTINE.THROW_HIT] = 'hit', [ROUTINE.THROW_RELEASE] = 'release', [ROUTINE.THROW_TEST_ACCEPT] = 'test-ok' }
local SLUG = os.getenv('PROBE_ONLY') or 'morrigan'
local BTN = os.getenv('PROBE_BTN') or 'hp'
nb.task(function()
  local ok, err = pcall(function()
    local fx = ('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(SLUG)
    assert(nb.state.load(fx)); nb.wait(1); NS.apply()
    local B1, B2 = vsav.player_base(1), vsav.player_base(2); local tr = Tour.new(1)
    local F
    for f = 1, 300 do NS.step({}); local okr, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); if okr and r ~= 'downed' then F = f; break end end
    assert(nb.state.load(fx)); nb.wait(1); NS.apply()
    local W = function() return vsav.view() end
    local function u16(b, o) return nb.mem.u8(W(), b - vsav.WORK_BASE + o) * 256 + nb.mem.u8(W(), b - vsav.WORK_BASE + o + 1) end
    local frame, log = 0, {}
    local hs = {}
    for a, nm in pairs(ENT) do
      hs[#hs + 1] = nb.dbg.on_exec(a, function(pc, fr) local r = nb.dbg.regs(fr)
        if r and r.a[6] % 0x1000000 == B1 then log[#log + 1] = ('f%d %s(d0=%d) P2 life %d state %02X%02X%02X%02X'):format(frame, nm, r.d[0] % 256, u16(B2, PLAYER.WHITE_LIFE),
          nb.mem.u8(W(), B2 - vsav.WORK_BASE + 4), nb.mem.u8(W(), B2 - vsav.WORK_BASE + 5), nb.mem.u8(W(), B2 - vsav.WORK_BASE + 6), nb.mem.u8(W(), B2 - vsav.WORK_BASE + 7)) end end)
    end
    local P = F + 60
    for f = 1, P + 120 do
      frame = f - P
      if f >= P - 4 and f <= P then local x1 = u16(B1, PLAYER.X_POS); local x2 = x1 + 30; nb.mem.set_u8(W(), B2 - vsav.WORK_BASE + PLAYER.X_POS, math.floor(x2 / 256)); nb.mem.set_u8(W(), B2 - vsav.WORK_BASE + PLAYER.X_POS + 1, x2 % 256) end
      local keys = {}
      if f == P - 2 or f == P - 1 then keys = tr:sticks('6') end
      if f == P then keys = tr:sticks('6'); keys[#keys + 1] = tr.S[BTN] end
      NS.step(keys)
    end
    for _, h in ipairs(hs) do nb.dbg.off_exec(h) end
    for _, l in ipairs(log) do say(l) end
    say(('P2 life after %d'):format(u16(B2, PLAYER.WHITE_LIFE)))
  end)
  if not ok then say('ERR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'throw hits')

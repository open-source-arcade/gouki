-- reg-write-in-hook.lua -- MINIMAL REPRO: does nb.dbg.reg_write(M, 'pc', X) made INSIDE an on_exec callback take effect
-- once or twice?  And does nb.dbg.hits count per HANDLE or per ADDRESS?
--
--   cd ~/dev/anita/nbneo-rr && PROBE_MODE=hook env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 120 \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/reg-write-in-hook.lua 2>&1 \
--     | grep '^probe|'
--   PROBE_MODE=hook     the redirect is written from inside an on_exec callback on the main-loop head 0x8E0C,
--                       on its FIRST hit only (a guard flag), then the callback never writes again
--   PROBE_MODE=between  the same redirect written between frames (regs().at == 'running')
--   PROBE_MODE=none     no redirect: the baseline per-step counts
--
-- The redirect is PC -> 0x17C52, a 0x4AFC (ILLEGAL) word in the code view [ROM vsavj; see crash-dump.lua]. The
-- illegal stub 0xDE then runs, the join 0x150 saves the registers, and the unpatched game reboots through 0x608 ->
-- 0x926. "Takes effect twice" would show as the stub running in TWO steps, or twice in one, from one write.
--
-- Output (stderr, 'probe| ' prefix):
--   S <step> pc_before=<pc,at> stub=<n> join=<n> reboot=<n> reset=<n> loop=<n> stub_sp=<sp,...> stub_pc=<stacked pc,...>
--          per-step DELTAS of each hook's own handle count, plus every stub hit's SP and stacked PC
--   W <where> pc=<pc> sp=<sp> at=<at>        the write (and the register file it was made into)
--   HITS a=<n> b=<n> calls_a=<n> calls_b=<n>  two handles on one address (0x8E0C) over 10 frames
--   DONE
local vsav = require 'lua.game.vsav'
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local FIX = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local MODE = os.getenv('PROBE_MODE') or 'hook'
local TARGET = 0x017C52
local LOOP = 0x8E0C

nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    local W = vsav.view()
    local function ram(a, n)
      local v = 0
      for i = 0, n - 1 do v = v * 256 + nb.mem.u8(W, a - vsav.WORK_BASE + i) end
      return v
    end
    assert(nb.state.load(FIX)); nb.step(2)

    -- per-handle vs per-address: two hooks on one address, each counting its own callbacks
    local ca, cb = 0, 0
    local ha = nb.dbg.on_exec(LOOP, function(_, fr) if fr == M then ca = ca + 1 end end)
    local hb = nb.dbg.on_exec(LOOP, function(_, fr) if fr == M then cb = cb + 1 end end)
    nb.step(10)
    say(('HITS a=%d b=%d calls_a=%d calls_b=%d'):format(nb.dbg.hits(ha), nb.dbg.hits(hb), ca, cb))
    nb.dbg.off_exec(ha); nb.dbg.off_exec(hb)

    local stub_sp, stub_pc = {}, {}
    local hs = nb.dbg.on_exec(0xDE, function(_, fr)
      if fr ~= M then return end
      local sp = nb.dbg.regs(fr).a[7]
      stub_sp[#stub_sp + 1] = ('%08X'):format(sp)
      stub_pc[#stub_pc + 1] = ('%08X'):format(ram(sp + 2, 4))
    end)
    local hj = nb.dbg.on_exec(0x150, function() end)
    local hr = nb.dbg.on_exec(0x608, function() end)
    local hz = nb.dbg.on_exec(0x926, function() end)
    local written = false
    local hl = nb.dbg.on_exec(LOOP, function(_, fr)
      if fr ~= M or written or MODE ~= 'hook' then return end
      written = true
      local r = nb.dbg.regs(fr)
      say(('W hook pc=%08X sp=%08X at=%s'):format(r.pc, r.a[7], r.at))
      assert(nb.dbg.reg_write(fr, 'pc', TARGET))
    end)
    local prev = { stub = 0, join = 0, reboot = 0, reset = 0, loop = 0 }
    local H = { stub = hs, join = hj, reboot = hr, reset = hz, loop = hl }
    for step = 1, 6 do
      local r = nb.dbg.regs(M)
      local before = ('%08X,%s'):format(r.pc, r.at)
      if step == 2 and MODE == 'between' then
        say(('W between pc=%08X sp=%08X at=%s'):format(r.pc, r.a[7], r.at))
        assert(nb.dbg.reg_write(M, 'pc', TARGET)); written = true
      end
      stub_sp, stub_pc = {}, {}
      nb.step(1)
      local t = {}
      for _, k in ipairs({ 'stub', 'join', 'reboot', 'reset', 'loop' }) do
        local n = nb.dbg.hits(H[k]); t[#t + 1] = ('%s=%d'):format(k, n - prev[k]); prev[k] = n
      end
      say(('S %d pc_before=%s %s stub_sp=%s stub_pc=%s'):format(step, before, table.concat(t, ' '),
        table.concat(stub_sp, ','), table.concat(stub_pc, ',')))
    end
    for _, h in ipairs({ hs, hj, hr, hz, hl }) do nb.dbg.off_exec(h) end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'reg-write-in-hook')

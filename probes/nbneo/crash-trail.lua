-- crash-trail.lua -- REPLAY A CAPTURE AND LIST THE LAST INSTRUCTIONS EXECUTED INSIDE CHOSEN ADDRESS RANGES before the
-- fault: a stopgap for nbneo's PC ring (nb.dbg.pc_ring, not yet built) when a capture's ring is absent.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_REPLAY_FROM=~/dev/gouki/.cache/crashes/<name> \
--     PROBE_TRAIL="$(python3 ~/dev/gouki/tools/crash_report.py --trail-ranges vsavjx)" \
--     env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 600 ./build/nbneo-gui --set vsavjx --rom-dir ~/ROMs \
--     --config <scratch>/nbneo.conf --script ~/dev/gouki/probes/nbneo/crash-trail.lua 2>&1 | grep '^trail|'
--
-- HOW. The capture's pre-crash.blob is loaded and its replay.tsv re-driven up to the frame BEFORE the fault, with no
-- extra hooks. Then an on_exec hook goes on EVERY EVEN ADDRESS in PROBE_TRAIL ("lo-hi,lo-hi", hex, hi exclusive;
-- a hook on an address that is not an instruction start never fires) and on every fault stub, and the fault frame
-- runs. Each hit appends (pc, a7, usp, PROBE_TRAIL_REGS) to a list; recording stops at the first stub.
--
-- WHAT IT CANNOT SAY. It sees only the ranges given: a jump from outside them into garbage shows as the last
-- in-range PC followed by the stub. And it is NOT a PC ring: nbneo's exec_hook.cpp documents that two Musashi paths
-- can dispatch the same PC, so a PC may appear twice in a row here -- consecutive repeats are collapsed and counted,
-- never read as two executions. nbneo-rr's nb.dbg.pc_ring (one true exec seam) supersedes this when it lands.
--
-- PROBE_TRAIL_LAST  how many entries to print (default 120)
-- PROBE_TRAIL_STOP  stop recording at the END of this frame (default: at the first stub) -- to look at where a run
--                   derailed when that was frames before it faulted (capture.json main_loop_last_frame says where)
-- PROBE_TRAIL_UNTIL_PC  hex: stop recording at the FIRST hit of this PC -- to see how a run reached a loop it
--                   then stayed in (the last entries are then the path into it)
-- PROBE_TRAIL_UNTIL_REG  rN=hex: with UNTIL_PC, stop only at a hit where that register (as the hook read it) is the value
-- PROBE_WATCH       lo-hi (hex, inclusive): ALSO report every WRITE to that work-RAM range over the whole replay
--                   window (blob to fault): W frame=<f> pc=<writer pc> ppc=<..> size=<n> old=<..> new=<..> at=<addr>.
--                   on_watch fires before the write lands (API.md), so `old` is read from memory and `new` is its value.
--                   PROBE_TRAIL may be '' when only the watch is wanted.
-- PROBE_TRAIL_FRAMES  arm the hooks this many frames before the fault frame's end (default 1 = the fault frame only)
--                    -- the CPU can wander for frames before it faults, because nbneo raises no address error
-- PROBE_TRAIL_REGS  registers to print per entry (default d0,a0,a4,a6)
-- Output: 'trail| ' prefix. ARMED <hooks> <ranges>; T <n> frame=<f> <pc> x<repeats> a7 usp <PROBE_TRAIL_REGS> (as the hook
-- read them: BEFORE the instruction at pc ran); STUB <addr>; DONE
local DIR = os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo'
local C = dofile(DIR .. '/lib/cps2-crash.lua')
local G = C.VSAV
local E = io.stderr
local function say(s) E:write('trail| ' .. s .. '\n'); E:flush() end
local FROM = assert(os.getenv('PROBE_REPLAY_FROM'), 'PROBE_REPLAY_FROM=<capture dir> is required')
local RANGES = os.getenv('PROBE_TRAIL') or ''
local WATCH = os.getenv('PROBE_WATCH')
local REGS = {}
for n in (os.getenv('PROBE_TRAIL_REGS') or 'd0,a0,a4,a6'):gmatch('[ad]%d') do REGS[#REGS + 1] = n end
local LAST = tonumber(os.getenv('PROBE_TRAIL_LAST') or '120')
local BACK = tonumber(os.getenv('PROBE_TRAIL_FRAMES') or '1')
local STOP = tonumber(os.getenv('PROBE_TRAIL_STOP') or '-1')
local UNTIL_PC = tonumber(os.getenv('PROBE_TRAIL_UNTIL_PC') or '', 16)
local UNTIL_REG, UNTIL_VAL = (os.getenv('PROBE_TRAIL_UNTIL_REG') or ''):match('^([ad]%d)=(%x+)$')
UNTIL_VAL = UNTIL_VAL and tonumber(UNTIL_VAL, 16)
local code = 0
local cur_frame = 0
local until_hit

nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    local meta, events = C.read_replay(FROM)
    assert(meta.set == nb.emu.game().set, 'capture set ' .. tostring(meta.set) .. ' is not this process')
    if meta.patch == '1' then assert(nb.rom.patch('prog_opcode', G.branch_disp, 0x0002, 2)); assert(nb.rom.invalidate()) end
    local bf = assert(io.open(FROM .. '/pre-crash.blob', 'rb')); local blob = bf:read('*a'); bf:close()
    assert(#blob == nb.state.size(), 'blob size does not match this driver')
    assert(nb.state.load_blob(blob))
    local held = {}
    local function drive(f)
      local ev = events[f] or { keys = {} }
      local want = {}
      for _, k in ipairs(ev.keys) do want[k] = true end
      for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
      for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
      nb.input.commit()
      if ev.inject then
        for k, v in pairs(ev.inject.regs) do assert(nb.dbg.reg_write(M, k, v)) end
        assert(nb.dbg.reg_write(M, 'pc', ev.inject.pc))
      end
      nb.step(1)
    end
    local wh
    if WATCH then
      local lo, hi = WATCH:match('^(%x+)-(%x+)$')
      lo, hi = tonumber(lo, 16), tonumber(hi or lo, 16)
      wh = nb.dbg.on_watch(lo, hi, 'write', function(addr, size, value)
        local r = nb.dbg.regs(M)
        if not r then return end
        say(('W frame=%d pc=%06X ppc=%06X size=%d old=%s new=%X at=%06X'):format(cur_frame, r.pc, r.ppc or 0, size,
          tostring(C.ram(addr, size) and ('%X'):format(C.ram(addr, size)) or '?'), value, addr))
      end)
    end
    for f = meta.start_frame, meta.fault_frame - BACK do cur_frame = f; drive(f) end

    local trail, stopped, stub_at = {}, false, nil
    local hooks = {}
    local function rec(pc, fr)
      if fr ~= M or stopped then return end
      local r = nb.dbg.regs(fr)
      local frame_no = cur_frame
      local last = trail[#trail]
      if last and last.pc == pc then last.n = last.n + 1
      else
        local t = { pc = pc, n = 1, a7 = r.a[7], usp = r.usp, f = frame_no, regs = {} }
        for _, rn in ipairs(REGS) do t.regs[#t.regs + 1] = ('%s=%08X'):format(rn, r[rn:sub(1, 1)][tonumber(rn:sub(2))]) end
        trail[#trail + 1] = t
      end
      if #trail > 4 * LAST then table.remove(trail, 1) end
      if UNTIL_PC and pc == UNTIL_PC and (not UNTIL_REG
          or r[UNTIL_REG:sub(1, 1)][tonumber(UNTIL_REG:sub(2))] == UNTIL_VAL) then
        stopped = true; until_hit = cur_frame
      end
    end
    local nranges = 0
    for lo, hi in RANGES:gmatch('(%x+)-(%x+)') do
      lo, hi = tonumber(lo, 16), tonumber(hi, 16)
      nranges = nranges + 1
      for a = lo - lo % 2, hi - 1, 2 do hooks[#hooks + 1] = nb.dbg.on_exec(a, rec) end
    end
    for a in pairs(G.stubs) do
      hooks[#hooks + 1] = nb.dbg.on_exec(a, function(_, fr)
        if fr ~= M or stopped then return end
        stopped, stub_at = true, a
      end)
    end
    say(('ARMED %d hooks over %d ranges, replaying frames %d..%d'):format(#hooks, nranges,
      meta.fault_frame - BACK + 1, meta.fault_frame))
    for f = meta.fault_frame - BACK + 1, meta.fault_frame do
      cur_frame = f
      if not stopped then drive(f) end
      if f == STOP then stopped = true end
    end
    local first = math.max(1, #trail - LAST + 1)
    for i = first, #trail do
      local t = trail[i]
      say(('T %d frame=%d %06X x%d a7=%08X usp=%08X %s'):format(i - #trail, t.f, t.pc, t.n, t.a7, t.usp,
        table.concat(t.regs, ' ')))
    end
    if UNTIL_PC then say(until_hit and ('STOPPED at the first %06X, frame %d'):format(UNTIL_PC, until_hit)
                         or ('UNTIL_PC %06X never ran'):format(UNTIL_PC))
    elseif STOP >= 0 then say(('STOPPED at the end of frame %d'):format(STOP))
    else
      say(stub_at and ('STUB %06X'):format(stub_at) or 'STUB none: the fault did not recur in this frame')
      if not stub_at then code = 1 end
    end
    -- off_exec_all, not a loop of off_exec: this probe owns every hook it made, and tearing down ~400k hooks one
    -- handle at a time took longer than registering them [OBSERVED 2026-10-05: the process sat in teardown for minutes]
    nb.dbg.off_exec_all()
    if wh then say(('WATCH hits %d'):format(nb.dbg.watch_hits(wh))); nb.dbg.off_watch(wh) end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)); code = 1 end
  nb.emu.quit(code)
end, 'crash trail')

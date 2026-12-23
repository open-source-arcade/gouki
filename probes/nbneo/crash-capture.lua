-- crash-capture.lua -- RUN A GAME AND, IF IT CRASHES, WRITE EVERYTHING THE MACHINE KNEW TO A CAPTURE DIRECTORY.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_INJECT=illegal env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 600 \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/crash-capture.lua 2>&1 | grep '^crash|'
--   python3 ~/dev/gouki/tools/crash_report.py ~/dev/gouki/.cache/crashes/<name>      # the human report
--
-- (Always pass --config: nbneo-gui writes its config back on exit -- probes/nbneo/README.md.)
--
-- THE TRIGGERS. An on_exec hook on every fault stub of the game (lib/cps2-crash.lua C.VSAV.stubs): it fires before
-- one instruction of the stub runs, so it is AHEAD of the reboot (0x608) and of the dump screen, and it does not
-- depend on the 0x166 patch being applied (whether it was is recorded). Two more, with no exception frame:
--   hang   the main-loop head 0x8E0C has not run for PROBE_HANG frames (default 300; 0 = off)
--   reset  the reset entry 0x926 ran with no fault before it (fixture runs only: a boot runs it legitimately)
--
-- ENVIRONMENT
--   PROBE_FIXTURE      .nbs to start from (default fixtures/vsavj/vsavj_p1_morrigan.nbs), or 'boot' (power-on)
--   PROBE_FRAMES       frames to run looking for a crash (default 600)
--   PROBE_OUT          output root (default <gouki>/.cache/crashes, git-ignored); PROBE_NAME the directory name
--   PROBE_BLOB_EVERY   frames between pre-crash save_blobs (default 60); a 3-slot ring, the OLDEST is written
--   PROBE_INJECT       illegal | zerodiv | linea -- a fault injected for testing (crash-dump.lua's targets; the
--                      target bytes are checked first and the run refuses if they are not what the injector expects)
--   PROBE_INJECT_AT    frame to inject at (default 30). Written BETWEEN frames, never from inside a hook: a
--                      reg_write('pc') made inside an on_exec callback is applied twice (probes/nbneo/reg-write-in-hook.lua)
--   PROBE_INPUT        none (default) | random:<seed>[:<hold frames>] | <file.lua> returning function(frame) -> {keys}
--   PROBE_PATCH=1      apply the 0x166 dump-screen patch (nb.rom.patch + nb.rom.invalidate)
--   PROBE_POST         frames to run after the fault frame before the second picture (default 3)
--   PROBE_PC_RING      1/0: arm nbneo's PC ring (default 1 when nb.dbg.pc_ring_arm/off/pc_ring all exist)
--   PROBE_PC_RING_N    ring size asked for (default 1024; the capacity it RETURNS is what is recorded and used)
--   PROBE_REPLAY       1/0: after capturing, reload the pre-crash blob, re-drive the recorded inputs and injections,
--                      and check the same fault recurs with the same registers (default 1)
--   PROBE_REPLAY_SABOTAGE=1  re-drive WITHOUT the recorded inputs/injections: the replay check MUST then fail
--   PROBE_REPLAY_FROM  <capture dir>: replay that capture's pre-crash.blob + replay.tsv only, and report the fault
--   PROBE_ROM_DIR      where <set>.zip is, for its sha256 (default $HOME/ROMs)
--   PROBE_DIR          this directory (default /home/nbee/dev/gouki/probes/nbneo)
--
-- A CAPTURE DIRECTORY (format gouki-crash-capture/1; tools/crash_report.py reads it):
--   capture.json         the record: game/set, frame, speed byte, fault, exception frame, registers, stacks, RAM
--                        windows, saved block 0xFF0000..0xFF005B, code bytes as fetched, input history, PC ring or
--                        its absence, dump-patch status, nbneo/ROM identity, the replay verdict
--   pre-crash.blob       nb.state.save_blob() from the oldest ring slot (raw: no header; set + size are in the JSON)
--   pre-crash.nbs        the same machine through nb.state.save (self-describing) -- absent while ROM is patched
--   replay.tsv           the frames to re-drive from the blob: frame, held keys, injection
--   work.bin             the 64 KB of work RAM at the fault (0xFF0000..0xFFFFFF)
--   screen-at-fault.bgrx / screen-after.bgrx   raw framebuffers ([B,G,R,X], pitch in the JSON); crash_report.py
--                        --finalize turns them into .png (run automatically at the end)
--
-- Output lines: 'crash| ' prefix. CAPTURED <dir>, REPLAY OK|MISMATCH <why>, NOCRASH <frames>, DONE.
-- Exit status: 0 = ran (crash or not); 1 = a script error or a replay MISMATCH.
local DIR = os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo'
local GOUKI = DIR:gsub('/probes/nbneo/?$', '')
local C = dofile(DIR .. '/lib/cps2-crash.lua')
local J = dofile(DIR .. '/lib/json-write.lua')
local G = C.VSAV
local E = io.stderr
local function say(s) E:write('crash| ' .. s .. '\n'); E:flush() end
local h = C.hex

local FIX = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '600')
local OUT = os.getenv('PROBE_OUT') or (GOUKI .. '/.cache/crashes')
local EVERY = tonumber(os.getenv('PROBE_BLOB_EVERY') or '60')
local INJECT = os.getenv('PROBE_INJECT')
local INJECT_AT = tonumber(os.getenv('PROBE_INJECT_AT') or '30')
local INPUT = os.getenv('PROBE_INPUT') or 'none'
local PATCH = os.getenv('PROBE_PATCH') == '1'
local POST = tonumber(os.getenv('PROBE_POST') or '3')
local HANG = tonumber(os.getenv('PROBE_HANG') or '300')
local RING_N = tonumber(os.getenv('PROBE_PC_RING_N') or '1024')
local REPLAY = os.getenv('PROBE_REPLAY') ~= '0'
local SABOTAGE = os.getenv('PROBE_REPLAY_SABOTAGE') == '1'
local REPLAY_FROM = os.getenv('PROBE_REPLAY_FROM')
local ROM_DIR = os.getenv('PROBE_ROM_DIR') or ((os.getenv('HOME') or '') .. '/ROMs')

-- [ROM vsavj] the injector's targets (crash-dump.lua): each is checked against the code view before it is used
local INJECTORS = {
  illegal = { pc = 0x017C52, regs = {}, check = function(w) return w == 0x4AFC end, want = '0x4AFC' },
  zerodiv = { pc = 0x00BA68, regs = { d3 = 0 }, check = function(w) return w == 0x85C3 end, want = '0x85C3 divs.w d3,d2' },
  linea   = { pc = 0x001036, regs = {}, check = function(w) return bit.rshift(w, 12) == 0xA end, want = '0xAxxx' },
}
local DIRS = { 'p1 up', 'p1 down', 'p1 left', 'p1 right' }
local BUTTONS = { 'p1 fire 1', 'p1 fire 2', 'p1 fire 3', 'p1 fire 4', 'p1 fire 5', 'p1 fire 6' }

local function sh1(cmd)
  local f = io.popen(cmd .. ' 2>/dev/null')
  if not f then return nil end
  local s = f:read('*l'); f:close(); return s
end
local function write(path, bytes)
  local f = assert(io.open(path, 'wb')); f:write(bytes); f:close()
end
local function code_w16(a)
  local hi, lo = C.code_u8(a), C.code_u8(a + 1)
  return hi and lo and hi * 256 + lo or nil
end

-- the input source: a function(frame) -> list of nb.hold key names
local function input_source()
  if INPUT == 'none' then return function() return {} end, { mode = 'none' } end
  local seed, hold = INPUT:match('^random:(%d+):?(%d*)$')
  if seed then
    hold = tonumber(hold) or 6
    math.randomseed(tonumber(seed))
    local cur = {}
    return function(f)
      if f % hold == 0 then
        cur = {}
        local d = math.random(0, 8)               -- 0 = neutral, 1..4 = a direction, 5..8 = a diagonal
        if d >= 1 and d <= 4 then cur[#cur + 1] = DIRS[d]
        elseif d >= 5 then cur[#cur + 1] = DIRS[(d - 5) < 2 and 1 or 2]; cur[#cur + 1] = DIRS[(d % 2) + 3] end
        for _, b in ipairs(BUTTONS) do if math.random() < 0.2 then cur[#cur + 1] = b end end
      end
      return cur
    end, { mode = 'random', seed = tonumber(seed), hold = hold }
  end
  local fn = dofile(INPUT)
  assert(type(fn) == 'function', 'PROBE_INPUT file must return function(frame) -> {keys}')
  return fn, { mode = 'script', path = INPUT }
end

local exit_code = 0
nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    local game = nb.emu.game()
    local regs_at_start

    -- ---- state of the run, shared by the live pass and the replay pass ----------------------------------------
    local frame = 0                  -- frames stepped since the start (the replay restamps it from the blob)
    local snap, saved_after, fault_frame, extra_stub_hits = nil, nil, nil, 0
    local outcome = { reboot = 0, dump = 0, reset = 0 }
    local last_loop = 0
    local armed_reset = false
    local ring_live = false

    local held = {}
    local function apply(keys)
      local want = {}
      for _, k in ipairs(keys) do want[k] = true end
      for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
      for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
      nb.input.commit()
    end

    -- ---- the hooks ----------------------------------------------------------------------------------------------
    local hooks = {}
    for stub in pairs(G.stubs) do
      hooks[#hooks + 1] = nb.dbg.on_exec(stub, function(_, fr)
        if fr ~= M then return end
        if snap then extra_stub_hits = extra_stub_hits + 1; return end
        snap = C.snapshot_fault(G, stub, fr)
        snap.trigger = 'fault'
        fault_frame = frame
        snap.pc_ring = ring_live and C.pc_ring_read('exec_hook on the stub') or nil
        snap.screen_at_fault = C.screen()
        snap.work = C.work_bytes()
      end)
    end
    hooks[#hooks + 1] = nb.dbg.on_exec(G.saved_branch, function(_, fr)
      if fr ~= M or not snap or saved_after or snap.trigger ~= 'fault' then return end
      local b, x = C.ram_hex(G.saved_lo, G.saved_hi - G.saved_lo + 1)
      saved_after = { base = h(b), hex = x, captured_at = h(G.saved_branch, 6) }
    end)
    hooks[#hooks + 1] = nb.dbg.on_exec(G.reboot, function(_, fr) if fr == M and snap then outcome.reboot = outcome.reboot + 1 end end)
    hooks[#hooks + 1] = nb.dbg.on_exec(G.dump, function(_, fr) if fr == M and snap then outcome.dump = outcome.dump + 1 end end)
    hooks[#hooks + 1] = nb.dbg.on_exec(G.loop, function(_, fr) if fr == M then last_loop = frame end end)
    hooks[#hooks + 1] = nb.dbg.on_exec(G.reset, function(_, fr)
      if fr ~= M then return end
      if snap then outcome.reset = outcome.reset + 1; return end
      if not armed_reset then return end
      snap = C.snapshot_context(G, assert(nb.dbg.regs(fr)), 'the reset entry ran with no fault before it')
      snap.trigger = 'reset'; snap.stub = nil
      fault_frame = frame
      snap.pc_ring = ring_live and C.pc_ring_read('exec_hook on the reset entry') or nil
      snap.screen_at_fault = C.screen(); snap.work = C.work_bytes()
    end)

    -- ---- one pass: drive frames until a capture or the end -------------------------------------------------------
    -- events[f] = { keys = {...}, inject = {...} } is what frame f was driven with; the replay re-drives it
    local function drive(first, last, events, ring)
      for f = first, last do
        frame = f
        if ring and f % EVERY == 0 then
          ring[#ring + 1] = { frame = f, blob = assert(nb.state.save_blob()) }
          if #ring > 3 then table.remove(ring, 1) end
        end
        local ev = events[f] or { keys = {} }
        apply(ev.keys)
        if ev.inject then
          for k, v in pairs(ev.inject.regs) do assert(nb.dbg.reg_write(M, k, v)) end
          assert(nb.dbg.reg_write(M, 'pc', ev.inject.pc))
        end
        nb.step(1)
        if snap then return f end
        if HANG > 0 and f - last_loop >= HANG then
          snap = C.snapshot_context(G, assert(nb.dbg.regs(M)),
            ('the main-loop head 0x%06X has not run for %d frames (last at frame %d)'):format(G.loop, f - last_loop, last_loop))
          snap.trigger = 'hang'
          snap.pc_ring = ring_live and C.pc_ring_read('between frames, at hang detection') or nil
          snap.screen_at_fault = C.screen(); snap.work = C.work_bytes()
          fault_frame = f
          return f
        end
      end
      return nil
    end

    -- ---- REPLAY-ONLY MODE --------------------------------------------------------------------------------------
    if REPLAY_FROM then
      local meta, events = C.read_replay(REPLAY_FROM)
      assert(meta.set == game.set, ('capture is from set %s, this process runs %s'):format(meta.set, game.set))
      if meta.patch == '1' then
        assert(nb.rom.patch('prog_opcode', G.branch_disp, 0x0002, 2)); assert(nb.rom.invalidate())
      end
      local bf = assert(io.open(REPLAY_FROM .. '/pre-crash.blob', 'rb')); local blob = bf:read('*a'); bf:close()
      assert(#blob == nb.state.size(), ('blob is %d bytes, this driver scans %d'):format(#blob, nb.state.size()))
      assert(nb.state.load_blob(blob))
      local start, stop = tonumber(meta.start_frame), tonumber(meta.fault_frame)
      last_loop = start
      local got = drive(start, stop + 30, events, nil)
      if got and snap then
        say(('REPLAYED %s at frame %d stub=%s stacked_pc=%s'):format(snap.trigger, got, tostring(snap.stub),
          snap.exception_frame and snap.exception_frame.pc or snap.regs.pc))
      else say(('REPLAYED nothing: no capture trigger by frame %d'):format(stop + 30)) end
      for _, hh in ipairs(hooks) do nb.dbg.off_exec(hh) end
      say('DONE')
      return
    end

    -- ---- THE LIVE PASS -----------------------------------------------------------------------------------------
    local fixture = FIX ~= 'boot' and FIX or nil
    if fixture then assert(nb.state.load(fixture)) end
    armed_reset = fixture ~= nil
    local before_patch = code_w16(G.branch_disp)
    if PATCH then
      assert(nb.rom.patch('prog_opcode', G.branch_disp, 0x0002, 2)); assert(nb.rom.invalidate())
    end
    local ring_api, ring_why = C.pc_ring_api()
    local ring_cap, ring_arm_why
    if ring_api and os.getenv('PROBE_PC_RING') ~= '0' then
      ring_cap, ring_arm_why = nb.dbg.pc_ring_arm(RING_N)
      ring_live = ring_cap ~= nil
    end
    local speed_at_start = C.ram(G.speed, 1)
    regs_at_start = C.regs_table(assert(nb.dbg.regs(M)))
    local source, input_meta = input_source()
    local events = {}
    for f = 0, FRAMES - 1 do events[f] = { keys = source(f) } end
    local inject
    if INJECT then
      local T = assert(INJECTORS[INJECT], 'PROBE_INJECT must be illegal|zerodiv|linea')
      local w = code_w16(T.pc)
      assert(w and T.check(w), ('injector %s: code view at 0x%06X reads %s, expected %s -- not injecting into a '
        .. 'ROM it was not measured on'):format(INJECT, T.pc, w and ('0x%04X'):format(w) or 'nothing', T.want))
      inject = { kind = INJECT, frame = INJECT_AT, pc = T.pc, regs = T.regs }
      events[INJECT_AT].inject = inject
    end
    local ring = {}
    local got = drive(0, FRAMES - 1, events, ring)
    if not got then
      say(('NOCRASH %d frames, no fault stub ran, no hang, no reset'):format(FRAMES))
      for _, hh in ipairs(hooks) do nb.dbg.off_exec(hh) end
      if ring_live then nb.dbg.pc_ring_off() end
      say('DONE'); return
    end

    -- ---- the capture -------------------------------------------------------------------------------------------
    local live = snap
    local live_last_loop = last_loop
    local post_ring = ring_live and C.pc_ring_read('between frames, after the fault frame') or nil
    apply({})
    if POST > 0 then nb.step(POST) end
    local screen_after = C.screen()
    local prov = nb.rom.provenance()
    local stamp = os.date('!%Y%m%d-%H%M%S')
    local kindname = live.trigger == 'fault' and live.info.name or live.trigger
    local name = os.getenv('PROBE_NAME') or ('%s-%s-%s'):format(game.set, kindname, stamp)
    local dir = OUT .. '/' .. name
    assert(os.execute(('mkdir -p %q'):format(dir)))
    local oldest = ring[1]
    write(dir .. '/pre-crash.blob', oldest.blob)
    write(dir .. '/work.bin', live.work)
    local files = { pre_crash_blob = 'pre-crash.blob', work_ram = 'work.bin', replay = 'replay.tsv' }
    local function raw_screen(s, fname)
      if type(s) ~= 'table' then return { absent = tostring(s or 'nb.video.pixels returned nothing') } end
      write(dir .. '/' .. fname .. '.bgrx', s.bytes)
      return { raw = fname .. '.bgrx', png = fname .. '.png', w = s.w, h = s.h, pitch = s.pitch, target = s.target,
               order = s.order }
    end
    files.screen_at_fault = raw_screen(live.screen_at_fault, 'screen-at-fault')
    files.screen_at_fault.meaning = 'the framebuffer when the trigger fired: the LAST COMPLETED frame before it'
    files.screen_after = raw_screen(screen_after, 'screen-after')
    files.screen_after.meaning = ('after the trigger frame plus %d more (reboot or dump screen)'):format(POST)

    -- replay.tsv: what the replay re-drives
    local rt = { '# set ' .. game.set, '# start_frame ' .. oldest.frame, '# fault_frame ' .. fault_frame,
                 '# patch ' .. (PATCH and '1' or '0'), '# trigger ' .. live.trigger }
    local history = {}
    for f = oldest.frame, fault_frame do
      local ev = events[f]
      local inj = ''
      if ev.inject then
        local t = { ('pc=%06X'):format(ev.inject.pc) }
        for k, v in pairs(ev.inject.regs) do t[#t + 1] = ('%s=%X'):format(k, v) end
        inj = table.concat(t, ' ')
      end
      rt[#rt + 1] = ('%d\t%s\t%s'):format(f, table.concat(ev.keys, ','), inj)
      history[#history + 1] = { frame = f, keys = #ev.keys > 0 and ev.keys or J.EMPTY_ARRAY,
                                inject = ev.inject and inj or nil }
    end
    write(dir .. '/replay.tsv', table.concat(rt, '\n') .. '\n')

    -- the replay: the oldest blob, the same frames driven the same way, the same trigger?
    local replay = { ran = false }
    if REPLAY then
      if prov.pristine then
        assert(nb.state.load_blob(oldest.blob))
        local okn, why = nb.state.save(dir .. '/pre-crash.nbs')
        if okn then files.pre_crash_nbs = 'pre-crash.nbs' else files.pre_crash_nbs_absent = tostring(why) end
      else
        files.pre_crash_nbs_absent = ('nb.state.save refuses while the program ROM is patched (%d words, seal %s)')
          :format(prov.patched_words, prov.seal)
      end
      local fault_frame_live = fault_frame
      snap, fault_frame, extra_stub_hits = nil, nil, 0
      local o_live = outcome
      outcome = { reboot = 0, dump = 0, reset = 0 }
      assert(nb.state.load_blob(oldest.blob))
      last_loop = oldest.frame
      local rev = events
      if SABOTAGE then rev = {} end
      local rgot = drive(oldest.frame, fault_frame_live + 30, rev, nil)
      local diffs = {}
      if not rgot then diffs[#diffs + 1] = ('no trigger by frame %d'):format(fault_frame_live + 30)
      else
        if snap.trigger ~= live.trigger then diffs[#diffs + 1] = 'trigger ' .. snap.trigger end
        if rgot ~= fault_frame_live then diffs[#diffs + 1] = ('frame %d vs %d'):format(rgot, fault_frame_live) end
        if snap.stub ~= live.stub then diffs[#diffs + 1] = ('stub %s vs %s'):format(tostring(snap.stub), tostring(live.stub)) end
        for k, v in pairs(live.regs) do
          if snap.regs[k] ~= v then diffs[#diffs + 1] = ('%s %s vs %s'):format(k, tostring(snap.regs[k]), tostring(v)) end
        end
        local a, b = live.exception_frame, snap.exception_frame
        if a and b and (a.pc ~= b.pc or a.sr ~= b.sr) then diffs[#diffs + 1] = 'exception frame differs' end
        if snap.work ~= live.work then diffs[#diffs + 1] = 'work RAM at the trigger differs' end
      end
      replay = { ran = true, from_frame = oldest.frame, sabotaged = SABOTAGE or nil, reproduced = #diffs == 0,
                 differences = #diffs > 0 and diffs or J.EMPTY_ARRAY,
                 compared = 'trigger, frame, stub, every register, exception-frame SR/PC, all 64 KB of work RAM' }
      outcome = o_live
      say(#diffs == 0 and ('REPLAY OK from frame %d: same trigger at frame %d, registers and work RAM identical')
        :format(oldest.frame, fault_frame_live) or ('REPLAY MISMATCH: %s'):format(table.concat(diffs, '; ')))
      fault_frame = fault_frame_live
    end

    -- identity
    local nbneo_git = sh1('git rev-parse HEAD')
    local nbneo_dirty = sh1('git status --porcelain --untracked-files=no | wc -l')
    local exe = sh1('readlink /proc/$PPID/exe')
    local zip = ROM_DIR .. '/' .. game.set .. '.zip'
    local zip_sha = sh1(('sha256sum %q | cut -d" " -f1'):format(zip))
    local doc = {
      format = 'gouki-crash-capture/1',
      name = name,
      captured_utc = os.date('!%Y-%m-%dT%H:%M:%SZ'),
      trigger = live.trigger,
      game = { set = game.set, parent = game.parent, title = game.title, pack = G.name },
      fault = live.trigger == 'fault' and { name = live.info.name, number = live.info.number, stub = live.stub,
        group = live.info.group, stacked_pc_is = live.info.pc_is } or J.NULL,
      why = live.why,
      frame = fault_frame,
      main_loop_last_frame = live_last_loop,
      main_loop_note = ('the last frame the main-loop head 0x%06X ran in, before the trigger'):format(G.loop),
      speed = { addr = h(G.speed, 6), at_trigger = live.speed, at_start = speed_at_start },
      registers = live.regs,
      registers_note = live.trigger == 'fault' and 'read in the on_exec callback on the stub before it ran: the '
        .. 'faulting register file, except pc (= the stub) and sr (exception entry; the faulting SR is the stacked one)'
        or nil,
      registers_at_start = regs_at_start,
      exception_frame = live.exception_frame or J.NULL,
      exception_frame_absent = live.exception_frame == nil and ('a %s has no exception frame'):format(live.trigger) or nil,
      fault_stack = live.fault_stack, fault_sp = live.fault_sp,
      stacks = live.stacks,
      return_candidates = #live.return_candidates > 0 and live.return_candidates or J.EMPTY_ARRAY,
      code_windows = live.code_windows,
      code_view = 'every code window is program bytes AS FETCHED: prog_opcode below the decrypted bound, prog_data '
        .. 'above it (the fetch mapping is the data buffer there); *_mirror for the donor image at 0xA00000 on vsavjx',
      ram_windows = live.ram_windows,
      saved_block = saved_after or J.NULL,
      saved_block_absent = saved_after == nil and ('the join never reached 0x%06X after the trigger'):format(G.saved_branch) or nil,
      saved_block_at_entry = live.saved_block_at_entry,
      input_history = { source = input_meta, frames = history, game_word = h(G.input_word, 6),
        note = 'keys = what this harness held (nb.hold) for each frame from the pre-crash blob to the trigger' },
      injection = inject and { kind = inject.kind, frame = inject.frame, pc = h(inject.pc, 6) } or J.NULL,
      pc_ring = live.pc_ring or { present = false, reason = ring_api and (ring_live and 'armed but not read'
        or ('not armed: ' .. tostring(ring_arm_why or 'PROBE_PC_RING=0'))) or ring_why },
      pc_ring_after_frame = post_ring,
      pc_ring_capacity_returned = ring_cap,
      dump_patch = { applied = PATCH, word_before = before_patch and h(before_patch, 4) or J.NULL,
        word_now = h(code_w16(G.branch_disp), 4), view = 'code', addr = h(G.branch_disp, 6) },
      outcome = { reboot_608_runs = outcome.reboot, dump_168_runs = outcome.dump, reset_926_runs = outcome.reset,
        further_stub_hits = extra_stub_hits, post_frames = POST },
      run = { fixture = fixture or 'boot', frames_requested = FRAMES, blob_every = EVERY, blob_ring = #ring,
        pre_crash_frame = oldest.frame, hang_frames = HANG },
      machine = { nb_version = nb.version, nbneo_git = nbneo_git, nbneo_dirty_files = tonumber(nbneo_dirty),
        nbneo_exe = exe, state_size = nb.state.size(),
        rom_provenance = { pristine = prov.pristine, patched_words = prov.patched_words, seal = prov.seal, epoch = prov.epoch },
        rom_zip = { path = zip, sha256 = zip_sha or J.NULL } },
      files = files,
      replay = replay,
    }
    write(dir .. '/capture.json', J.encode(doc, ' ') .. '\n')
    say('CAPTURED ' .. dir)
    local rc = os.execute(('python3 %q --finalize %q >/dev/null'):format(GOUKI .. '/tools/crash_report.py', dir))
    say('FINALIZE ' .. tostring(rc))
    for _, hh in ipairs(hooks) do nb.dbg.off_exec(hh) end
    if ring_live then nb.dbg.pc_ring_off() end
    if replay.ran and not replay.reproduced then exit_code = 1 end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)); exit_code = 1 end
  nb.emu.quit(exit_code)
end, 'crash capture')

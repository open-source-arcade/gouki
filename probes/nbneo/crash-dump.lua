-- crash-dump.lua -- WHAT VSAV DOES ON A CPU FAULT, with and without the crash-dump screen re-enabled.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_PATCH=1 PROBE_FAULT=illegal env -u DISPLAY SDL_VIDEODRIVER=offscreen \
--     timeout 300 ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/crash-dump.lua 2>&1 | grep '^probe|' > crash.txt
--   python3 tools/crash_dump_png.py --in crash.txt --out <dir>      # one PNG per X-tag
--
-- [ROM vsavj] every fault vector (bus error 0xC0 .. line-F 0x140, read from the DATA view) stores its fault number
-- at 0xFF0000 and joins 0x150, which saves SP at 0xFF0054 and pushes d0-a6 below it (d0 at 0xFF0018), then 0x164
-- `bra.w 0x608` -- 0x608 zeroes the registers and jumps to the reset entry 0x926: a crash silently reboots. The AE
-- 1.5 notes (MBD) re-enable the dump by changing the branch displacement at 0x166 from 0x04A2 to 0x0002, so 0x164
-- falls through to the dump program at 0x168.
--
-- PROBE_PATCH=1  patches the OPCODE view word at 0x166 with nb.rom.patch + nb.rom.invalidate (the sanctioned ROM
--                write; nb.mem.set_u8 on 'prog_opcode' is refused -- the view is const). nb.rom.patch derives the
--                ENCRYPTED word the EPROM would need; P prints it. Unset = the control (unpatched: reboot).
-- PROBE_FAULT    illegal (default: PC -> 0x17C52, a 0x4AFC word in the code view), address (PC -> 0x000001),
--                zerodiv (PC -> 0xBA68 `divs.w d3,d2` with d3 = 0), linea (PC -> 0x1036, an 0xAxxx word),
--                oddread (PC -> 0x14034 `move.w (a0),d1` with a0 = 0xFF8001, a word read at an odd address).
--                On nbneo `address` and `oddread` do NOT give an address error: the core is built with
--                M68K_EMULATE_ADDRESS_ERROR OPT_OFF (core/src/cpu/m68k/m68kconf.h:193). `address` runs garbage
--                from 0x0 and ends as an ILLEGAL instruction at 0x11; `oddread` does not fault (NOFAULT line).
--                The registers are written BETWEEN frames (PROBE_ARM frames after the load), so the fault is taken
--                at the start of the next frame with every other register as the game left it.
-- PROBE_FRAMES   frames to run after the fault before the first picture (default 30).
--
-- Output (stderr, 'probe| ' prefix):
--   B <opcode word @0x166> <data word @0x166>          as loaded
--   P <opcode word> <data word> seal=<..>              after the patch (data word = the encrypted bytes to burn)
--   R <pc> <sr> d0..d7 a0..a7 at=<context>            the register file just before the redirect
--   V <kind> <stub> sp=<sp> frame=<7 words at SP>      which fault stub ran, and the raw exception frame
--   H150 <fault word @0xFF0000> sp=<sp>                every pass through the common join
--   NOFAULT <kind>                                     no fault stub ran in the frame after the redirect
--   H164 <28 longs from 0xFF0000>                      the save block at the branch (fault no., state, d0-a6, SP, ...)
--   N <name> <hits> ...                                exec hits at the routines that decide the outcome
--   W <tag> <0xFF0000 word> <state @0xFF0002> <view addr @0xFF0010> <SR> <PC from frame>   per picture
--   X <tag> <y> <384 x rrggbb>                         the picture
--   DONE
local vsav = require 'lua.game.vsav'
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local FIX = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '30')
local ARM = tonumber(os.getenv('PROBE_ARM') or '2')
local FAULT = os.getenv('PROBE_FAULT') or 'illegal'
local PATCH = os.getenv('PROBE_PATCH')
local BRANCH_DISP, PATCHED_DISP = 0x166, 0x0002
local LOOP_HEAD = 0x8E0C                         -- MainGameLoop top (lua/model/frameskip.lua TICK_ADDR)
local TARGETS = {
  address = { pc = 0x000001 },
  illegal = { pc = 0x017C52 },
  zerodiv = { pc = 0x00BA68, regs = { d3 = 0 } },
  linea   = { pc = 0x001036 },
  oddread = { pc = 0x014034, regs = { a0 = 0xFF8001 } },
}
local T = assert(TARGETS[FAULT], 'PROBE_FAULT must be address|illegal|zerodiv|linea|oddread')

nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    local OP = nb.mem.view('prog_opcode', 'uint8_t*')
    local DA = nb.mem.view('prog_data', 'uint8_t*')
    local function w16(v, a) return nb.mem.u8(v, a) * 256 + nb.mem.u8(v, a + 1) end
    local function ram(a, n)
      local W = vsav.view(); local v = 0
      for i = 0, n - 1 do v = v * 256 + nb.mem.u8(W, a - vsav.WORK_BASE + i) end
      return v
    end
    assert(nb.state.load(FIX)); nb.step(1)
    say(('B %04X %04X'):format(w16(OP, BRANCH_DISP), w16(DA, BRANCH_DISP)))
    if PATCH then
      assert(nb.rom.patch('prog_opcode', BRANCH_DISP, PATCHED_DISP, 2))
      assert(nb.rom.invalidate())
      say(('P %04X %04X seal=%s'):format(w16(OP, BRANCH_DISP), w16(DA, BRANCH_DISP), nb.rom.provenance().seal))
    end

    -- outcome hooks: who runs after the fault
    local names = { [0x150] = 'join150', [0x164] = 'branch164', [0x168] = 'dump168', [0x608] = 'reboot608',
                    [0x926] = 'reset926', [0x1F6] = 'state0', [0x262] = 'state2', [LOOP_HEAD] = 'loop8E0C' }
    local h = {}
    -- one hook per address. [CORRECTED 2026-10-05] this said nb.dbg.hits counts the ADDRESS; it counts the HANDLE
    -- (nbneo-rr; re-measured by reg-write-in-hook.lua: two handles on 0x8E0C, 10 frames -> 12 and 12). The 24 seen
    -- here was a counter shared by two hooks in this script.
    for a, _ in pairs(names) do if a ~= 0x150 and a ~= 0x164 then h[a] = nb.dbg.on_exec(a, function() end) end end
    local seen164 = false
    -- every fault stub: which vector the CPU took, and the raw exception frame it pushed (14 bytes at SP)
    local STUBS = { [0xC0] = 'bus', [0xD0] = 'address', [0xDE] = 'illegal', [0xEC] = 'zerodiv', [0xFA] = 'chk',
                    [0x108] = 'trapv', [0x116] = 'privilege', [0x124] = 'trace', [0x132] = 'linea', [0x140] = 'linef' }
    local stubh, nstub = {}, 0
    for a, nm in pairs(STUBS) do
      stubh[#stubh + 1] = nb.dbg.on_exec(a, function(_, fr)
        if fr ~= M then return end
        nstub = nstub + 1
        if nstub > 4 then return end
        local sp = nb.dbg.regs(fr).a[7]
        local t = {}
        for i = 0, 6 do t[#t + 1] = ('%04X'):format(ram(sp + 2 * i, 2)) end
        say(('V %s %06X sp=%08X frame=%s'):format(nm, a, sp, table.concat(t, ' ')))
      end)
    end
    local h150 = nb.dbg.on_exec(0x150, function(_, fr)
      if fr ~= M then return end
      local r = nb.dbg.regs(fr)
      say(('H150 %04X sp=%08X'):format(ram(0xFF0000, 2), r.a[7]))
    end)
    local h164 = nb.dbg.on_exec(0x164, function(_, fr)
      if seen164 or fr ~= M then return end
      seen164 = true
      local t = {}
      for i = 0, 27 do t[#t + 1] = ('%08X'):format(ram(0xFF0000 + 4 * i, 4)) end
      say('H164 ' .. table.concat(t, ' '))
    end)

    local function hits(tag)
      local t = {}
      for _, a in ipairs({ 0x8E0C, 0x150, 0x164, 0x168, 0x608, 0x926, 0x1F6, 0x262 }) do
        local hh = h[a] or (a == 0x150 and h150) or h164
        t[#t + 1] = ('%s=%d'):format(names[a], nb.dbg.hits(hh))
      end
      say('N ' .. tag .. ' ' .. table.concat(t, ' '))
    end
    local function shot(tag)
      local sp = ram(0xFF0054, 4)
      local sr, pc = 0, 0
      if sp >= 0xFF0006 and sp <= 0xFFFFFF then sr = ram(sp - 6, 2); pc = ram(sp - 4, 4) end
      say(('W %s %04X %04X %08X %04X %08X'):format(tag, ram(0xFF0000, 2), ram(0xFF0002, 2), ram(0xFF0010, 4), sr, pc))
      hits(tag)
      for y = 0, 223 do
        local t = {}
        for x = 0, 383 do local r, g, b = nb.video.pixel(x, y); t[#t + 1] = ('%02X%02X%02X'):format(r, g, b) end
        say(('X %s %d %s'):format(tag, y, table.concat(t)))
      end
    end
    local held = {}
    local function frames(n, keys)
      local want = {}
      for _, k in ipairs(keys or {}) do want[k] = true end
      for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
      for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
      nb.input.commit()
      nb.step(n)
    end

    -- the trigger, BETWEEN frames: write the registers the next frame resumes from. Not from inside an exec hook:
    -- [MEASURED 2026-10-05, minimal repro reg-write-in-hook.lua] a reg_write('pc') made inside an on_exec callback is applied TWICE -- the next nb.step
    -- re-runs the fault from the hook-time register file (same SP, same stacked SR/PC) -- so the fault, the save and
    -- the reboot all happen twice. Written between frames, they happen once (see the wiki tiddler
    -- "VSAV Crash-Dump Screen — Re-enabled, and What It Shows", dead ends).
    frames(ARM)
    local r = nb.dbg.regs(M)
    local t = {}
    for i = 0, 7 do t[#t + 1] = ('%08X'):format(r.d[i]) end
    for i = 0, 7 do t[#t + 1] = ('%08X'):format(r.a[i]) end
    say(('R %08X %04X %s at=%s'):format(r.pc, r.sr, table.concat(t, ' '), r.at))
    for k, v in pairs(T.regs or {}) do assert(nb.dbg.reg_write(M, k, v)) end
    assert(nb.dbg.reg_write(M, 'pc', T.pc))
    say(('T %s pc->%06X'):format(FAULT, T.pc))
    frames(1)
    if nb.dbg.hits(h150) == 0 then
      -- [SOURCE nbneo core/src/cpu/m68k/m68kconf.h:193] M68K_EMULATE_ADDRESS_ERROR is OPT_OFF: an odd PC or an
      -- odd word access does not fault on this core, so the bus/address-error page cannot be shown here.
      say('NOFAULT ' .. FAULT .. ': no fault stub ran -- the game carried on')
    end
    shot('fault')                                      -- the frame the fault happened in
    frames(FRAMES)
    shot('after')
    if PATCH then
      -- the dump program's controls ([ROM] 0x2D2 / 0x262; FF8058 bits from the IRQ input read at 0x15C8)
      frames(1, { 'p1 up' }); frames(2)                 -- up: view address +0x10
      frames(1, { 'p1 fire 1', 'p1 up' }); frames(2)    -- LP held + up: +0x100
      shot('up')
      frames(1, { 'p1 fire 2' }); frames(2)            -- MP: next preset page (FF8000 -> FF8400)
      shot('page')
      frames(1, { 'p1 fire 5' }); frames(3)            -- MK: hide the dump, show the game's frozen picture
      shot('hidden')
      frames(1, { 'p1 fire 3' }); frames(3)            -- HP (while hidden): flip the object bank
      shot('bank')
      frames(1, { 'p1 fire 5' }); frames(3)            -- MK again: back to the dump
      shot('back')
      frames(1, { 'p1 start' }); frames(1, { 'p1 coin' }); frames(120) -- does anything leave it? (start, coin)
      shot('stay')
    else
      frames(600)
      shot('late')
    end
    for k in pairs(held) do nb.unhold(k) end; nb.input.commit()
    for _, hh in ipairs({ h150, h164 }) do nb.dbg.off_exec(hh) end
    for _, hh in ipairs(stubh) do nb.dbg.off_exec(hh) end
    for _, hh in pairs(h) do nb.dbg.off_exec(hh) end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'crash dump')

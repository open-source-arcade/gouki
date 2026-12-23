-- lib/cps2-crash.lua -- read a CPS2 game's crash out of a live nbneo machine: the reusable half of crash-capture.lua.
--
--   local C = dofile(DIR .. '/lib/cps2-crash.lua')
--   local G = C.VSAV                                    -- the game's addresses (only VSAV is measured)
--   local snap = C.snapshot_fault(G, stub_addr, frame)  -- INSIDE the on_exec callback on a fault stub
--   local hex = C.code_hex(addr, n)                     -- program bytes AS FETCHED (the code view)
--
-- EVERY READ NAMES ITS VIEW (gouki rule 2). Program bytes come from the CODE view -- what the 68000 fetched -- which
-- in nbneo is `prog_opcode` below the decrypted bound (that region's size; 0x100000 on vsavj) and `prog_data` above
-- it, where the fetch mapping IS the data buffer. On vsavjx the donor image at 0xA00000 has the same split in
-- `prog_opcode_mirror` / `prog_data_mirror`. Work RAM goes through lua.game.vsav's view (nb.mem.u8 is xor-aware).
-- An address no region covers reads as nil -- ABSENT, never 0.
local vsav = require 'lua.game.vsav'
local M = {}

-- [ROM vsavj] the fault stubs (vectors read from the DATA view; wiki "VSAV Crash-Dump Screen -- Re-enabled, and What
-- It Shows"). number = the word the stub stores at 0xFF0000. group 0 = bus/address: a 14-byte frame
-- (status word, access address, IR, SR, PC); the others push 6 bytes (SR, PC). `pc_is` says what the stacked PC
-- means: 'fault' = the faulting instruction, 'next' = the instruction after it (68000 PRM, exception processing).
M.VSAV = {
  name = 'vsav',
  stubs = {
    [0x0C0] = { name = 'bus', number = 0, group = 0, pc_is = 'near' },
    [0x0D0] = { name = 'address', number = 1, group = 0, pc_is = 'near' },
    [0x0DE] = { name = 'illegal', number = 2, group = 1, pc_is = 'fault' },
    [0x0EC] = { name = 'zerodiv', number = 3, group = 2, pc_is = 'next' },
    [0x0FA] = { name = 'chk', number = 4, group = 2, pc_is = 'next' },
    [0x108] = { name = 'trapv', number = 5, group = 2, pc_is = 'next' },
    [0x116] = { name = 'privilege', number = 6, group = 1, pc_is = 'fault' },
    [0x124] = { name = 'trace', number = 7, group = 1, pc_is = 'next' },
    [0x132] = { name = 'linea', number = 8, group = 1, pc_is = 'fault' },
    [0x140] = { name = 'linef', number = 9, group = 1, pc_is = 'fault' },
  },
  join = 0x150,            -- saves SP at 0xFF0054, d0-a6 at 0xFF0018..
  saved_branch = 0x164,    -- `bra.w 0x608`: the save block is complete here
  dump = 0x168,            -- the dump program (reached only with the 0x166 patch)
  reboot = 0x608,          -- zero the registers, jmp 0x926
  reset = 0x926,           -- the reset entry
  branch_disp = 0x166,     -- 0x04A2 shipped; 0x0002 = show the dump screen
  saved_lo = 0xFF0000, saved_hi = 0xFF005B,
  speed = 0xFF8116,        -- the game-speed byte (nbneo-rr's format request: every timing number depends on it)
  input_word = 0xFF8058,   -- P1 input word the vblank handler fills [ROM 0x15C8-0x15E2]
  loop = 0x8E0C,           -- MainGameLoop top (nbneo lua/model/frameskip.lua TICK_ADDR)
  work_lo = 0xFF0000, work_hi = 0xFFFFFF,
}

local VIEW = {}
local function view(name)
  if VIEW[name] == nil then
    local ok, v = pcall(nb.mem.view, name, 'uint8_t*')
    VIEW[name] = ok and v or false
  end
  return VIEW[name] or nil
end
local SIZE = {}
function M.region_sizes()
  if next(SIZE) == nil then for _, r in ipairs(nb.mem.regions()) do SIZE[r.name] = r.size end end
  return SIZE
end
M.MIRROR = 0xA00000

-- one program byte as fetched, or nil (no region covers it)
function M.code_u8(a)
  local S = M.region_sizes()
  local op, da, off = 'prog_opcode', 'prog_data', a
  if a >= M.MIRROR and S.prog_data_mirror then op, da, off = 'prog_opcode_mirror', 'prog_data_mirror', a - M.MIRROR end
  if off < 0 then return nil end
  if S[op] and off < S[op] then return nb.mem.u8(view(op), off) end
  if S[da] and off < S[da] then return nb.mem.u8(view(da), off) end
  return nil
end
function M.code_view_name(a)
  local S = M.region_sizes()
  local op, da, off = 'prog_opcode', 'prog_data', a
  if a >= M.MIRROR and S.prog_data_mirror then op, da, off = 'prog_opcode_mirror', 'prog_data_mirror', a - M.MIRROR end
  if S[op] and off >= 0 and off < S[op] then return op end
  if S[da] and off >= 0 and off < S[da] then return da end
  return nil
end
-- n bytes from a as hex; nil when ANY byte is outside every region (a partial window would read as data)
function M.code_hex(a, n)
  local t = {}
  for i = 0, n - 1 do
    local b = M.code_u8(a + i)
    if b == nil then return nil end
    t[#t + 1] = ('%02X'):format(b)
  end
  return table.concat(t)
end
function M.is_code_addr(v)
  if v % 2 ~= 0 or v < 0x400 then return false end
  return M.code_view_name(v) ~= nil
end

local W
local function work() W = W or vsav.view(); return W end
function M.ram_ok(a, n) return a >= 0xFF0000 and a + n - 1 <= 0xFFFFFF end
function M.ram(a, n)
  if not M.ram_ok(a, n) then return nil end
  local v = 0
  for i = 0, n - 1 do v = v * 256 + nb.mem.u8(work(), a - vsav.WORK_BASE + i) end
  return v
end
-- n bytes of work RAM from a, clipped to 0xFF0000..0xFFFFFF; returns base, hex (nil when nothing is inside)
function M.ram_hex(a, n)
  local lo, hi = math.max(a, 0xFF0000), math.min(a + n - 1, 0xFFFFFF)
  if lo > hi then return nil end
  local t = {}
  for x = lo, hi do t[#t + 1] = ('%02X'):format(nb.mem.u8(work(), x - vsav.WORK_BASE)) end
  return lo, table.concat(t)
end
function M.work_bytes()
  local t = {}
  for i = 0, 0xFFFF do t[#t + 1] = string.char(nb.mem.u8(work(), i)) end
  return table.concat(t)
end

local function h(v, w) if v == nil then return nil end return ('0x%0' .. (w or 8) .. 'X'):format(v) end
M.hex = h

function M.regs_table(r)
  local t = {}
  for i = 0, 7 do t['d' .. i] = h(r.d[i]); t['a' .. i] = h(r.a[i]) end
  t.pc, t.ppc, t.sr, t.usp, t.ssp, t.at = h(r.pc), h(r.ppc), h(r.sr, 4), h(r.usp), h(r.isp), r.at
  return t
end

-- the framebuffer as a string: [B,G,R,X] rows of `pitch` bytes (API.md nb.video.pixels; never cached)
function M.screen()
  local ok, addr, w, hgt, pitch, target = pcall(nb.video.pixels)
  if not ok or not addr then return nil, tostring(w or addr or 'nb.video.pixels refused') end
  local ffi = require 'ffi'
  local s = ffi.string(ffi.cast('const uint8_t*', addr), pitch * hgt)
  return { bytes = s, w = w, h = hgt, pitch = pitch, target = target, order = 'BGRX' }
end

-- the PC ring (nbneo-rr's API, 2026-10-05): present only when all three functions exist
function M.pc_ring_api()
  local d = nb.dbg
  local missing = {}
  for _, f in ipairs({ 'pc_ring_arm', 'pc_ring_off', 'pc_ring' }) do if type(d[f]) ~= 'function' then missing[#missing + 1] = 'nb.dbg.' .. f end end
  if #missing > 0 then return false, 'not in this nbneo build: ' .. table.concat(missing, ', ') .. ' is nil' end
  return true
end
function M.pc_ring_read(where)
  local ok, pcs, dropped, capacity = pcall(nb.dbg.pc_ring)
  if not ok then return { present = false, reason = 'nb.dbg.pc_ring raised at ' .. where .. ': ' .. tostring(pcs) } end
  if type(pcs) ~= 'table' then return { present = false, reason = 'nb.dbg.pc_ring returned ' .. tostring(pcs) .. ' at ' .. where } end
  local t = {}
  for i, v in ipairs(pcs) do t[i] = h(v, 6) end
  return { present = true, read_at = where, pcs = t, shown = #t, dropped = dropped, capacity = capacity,
           summary = ('%d shown, %s dropped'):format(#t, tostring(dropped)), order = 'oldest first' }
end

-- EVERYTHING the fault stub can see, read INSIDE its on_exec callback, before one instruction of it has run: the
-- register file is the faulting one except PC (= the stub) and SR (supervisor, the CPU's exception entry).
function M.snapshot_fault(G, stub, fr)
  local info = G.stubs[stub]
  local r = assert(nb.dbg.regs(fr))
  local sp = r.a[7]
  local ef = { sp_at_entry = h(sp), group = info.group }
  local pre_sp
  if info.group == 0 then
    ef.status_word = h(M.ram(sp, 2), 4); ef.access_address = h(M.ram(sp + 2, 4)); ef.ir = h(M.ram(sp + 6, 2), 4)
    ef.sr = h(M.ram(sp + 8, 2), 4); ef.pc = h(M.ram(sp + 10, 4)); pre_sp = sp + 14
  else
    ef.sr = h(M.ram(sp, 2), 4); ef.pc = h(M.ram(sp + 2, 4)); pre_sp = sp + 6
    ef.status_word = nil; ef.access_address = nil; ef.ir = nil
    ef.absent = 'status_word, access_address, ir: a group-1/2 exception pushes only SR and PC (6 bytes)'
  end
  ef.pc_is = info.pc_is
  local stacked_sr = M.ram(sp + (info.group == 0 and 8 or 0), 2)
  local user = stacked_sr ~= nil and bit.band(stacked_sr, 0x2000) == 0
  local fault_sp = user and r.usp or pre_sp
  ef.mode = stacked_sr == nil and nil or (user and 'user' or 'supervisor')
  ef.pre_exception_ssp = h(pre_sp)
  local stacks = {}
  local function win(name, base, below, above)
    local b, x = M.ram_hex(base - below, below + above)
    if b then stacks[name] = { sp = h(base), base = h(b), hex = x } end
  end
  win('ssp', sp, 32, 256)
  win('usp', r.usp, 32, 256)
  -- candidate return addresses: every even longword on the FAULTING stack that lands in program bytes. The report
  -- keeps only those preceded by a call instruction; the bytes before each are captured so it can check that offline.
  local cands, cw = {}, {}
  for off = 0, 254, 2 do
    local v = M.ram(fault_sp + off, 4)
    if v and M.is_code_addr(v) then
      cands[#cands + 1] = { offset = off, value = h(v) }
      if not cw[v] and #cands <= 48 then cw[v] = { base = h(v - 8), hex = M.code_hex(v - 8, 16), why = 'stack candidate' } end
    end
  end
  local code = {}
  local fpc = M.ram(sp + (info.group == 0 and 10 or 2), 4)
  if fpc then
    local base = fpc - 48
    code[#code + 1] = { base = h(base), hex = M.code_hex(base, 112), why = 'stacked pc', view = M.code_view_name(fpc) }
  end
  for v, w in pairs(cw) do w.view = M.code_view_name(v); code[#code + 1] = w end
  table.sort(code, function(a, b) return a.base < b.base end)
  local ramw = {}
  for _, rn in ipairs({ 'a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6' }) do
    local v = r.a[tonumber(rn:sub(2))]
    local lo = rn == 'a6' and 0x100 or 0x40
    local b, x = M.ram_hex(v - lo, lo + 0x100)
    if b then ramw[#ramw + 1] = { reg = rn, value = h(v), base = h(b), hex = x } end
  end
  local sb, sx = M.ram_hex(G.saved_lo, G.saved_hi - G.saved_lo + 1)
  return {
    stub = h(stub, 6), info = info, regs = M.regs_table(r), exception_frame = ef, fault_stack = user and 'usp' or 'ssp',
    fault_sp = h(fault_sp), stacks = stacks, return_candidates = cands, code_windows = code, ram_windows = ramw,
    saved_block_at_entry = { base = h(sb), hex = sx, note = 'read at the stub, BEFORE the join saves this fault: '
      .. 'whatever an earlier fault or the reset path left' },
    speed = M.ram(G.speed, 1), stacked_pc = fpc,
  }
end
-- the same reading for a capture with NO exception frame (a hang, or a reset nobody faulted into): `r` is
-- nb.dbg.regs(...) wherever the trigger stood; `at` (exec_hook | running) says how exact its pc is.
function M.snapshot_context(G, r, why)
  local stacks = {}
  local function win(name, base)
    local b, x = M.ram_hex(base - 32, 288)
    if b then stacks[name] = { sp = h(base), base = h(b), hex = x } end
  end
  win('ssp', r.isp or r.a[7]); win('usp', r.usp)
  local user = bit.band(r.sr, 0x2000) == 0
  local fault_sp = user and r.usp or r.a[7]
  local cands, code = {}, {}
  for off = 0, 254, 2 do
    local v = M.ram(fault_sp + off, 4)
    if v and M.is_code_addr(v) then
      cands[#cands + 1] = { offset = off, value = h(v) }
      if #cands <= 48 then code[#code + 1] = { base = h(v - 8), hex = M.code_hex(v - 8, 16), why = 'stack candidate',
                                               view = M.code_view_name(v) } end
    end
  end
  code[#code + 1] = { base = h(r.pc - 48), hex = M.code_hex(r.pc - 48, 112), why = 'pc', view = M.code_view_name(r.pc) }
  table.sort(code, function(a, b) return a.base < b.base end)
  local ramw = {}
  for i = 0, 6 do
    local v = r.a[i]
    local lo = i == 6 and 0x100 or 0x40
    local b, x = M.ram_hex(v - lo, lo + 0x100)
    if b then ramw[#ramw + 1] = { reg = 'a' .. i, value = h(v), base = h(b), hex = x } end
  end
  local sb, sx = M.ram_hex(G.saved_lo, G.saved_hi - G.saved_lo + 1)
  return { regs = M.regs_table(r), why = why, fault_stack = user and 'usp' or 'ssp', fault_sp = h(fault_sp),
           stacks = stacks, return_candidates = cands, code_windows = code, ram_windows = ramw,
           saved_block_at_entry = { base = h(sb), hex = sx }, speed = M.ram(G.speed, 1) }
end
-- a capture's replay.tsv: meta (set, start_frame, fault_frame, patch, trigger) and events[frame] = {keys, inject}
function M.read_replay(dir)
  local f = assert(io.open(dir .. '/replay.tsv'))
  local meta, events = {}, {}
  for line in f:lines() do
    local k, v = line:match('^# (%S+) (.*)$')
    if k then meta[k] = v
    elseif line ~= '' then
      local fr, keys, inj = line:match('^(%d+)\t([^\t]*)\t?(.*)$')
      local ev = { keys = {} }
      for key in keys:gmatch('[^,]+') do ev.keys[#ev.keys + 1] = key end
      if inj and inj ~= '' then
        local pc, rest = inj:match('^pc=(%x+)(.*)$')
        ev.inject = { pc = tonumber(pc, 16), regs = {} }
        for rn, rv in rest:gmatch(' (%w+)=(%x+)') do ev.inject.regs[rn] = tonumber(rv, 16) end
      end
      events[tonumber(fr)] = ev
    end
  end
  f:close()
  meta.start_frame, meta.fault_frame = tonumber(meta.start_frame), tonumber(meta.fault_frame)
  return meta, events
end
return M

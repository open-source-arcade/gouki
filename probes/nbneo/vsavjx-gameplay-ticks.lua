-- vsavjx-gameplay-ticks.lua -- DO STOCK CHARACTERS PLAY THE SAME GAME on a port build as on vsavj?
--
-- The question the user asked ("the ports SHOULD NOT SHIFT TIMING" = GAMEPLAY timing, not CPU cycles). nbneo-rr's
-- vsavjx_room gate hashes the whole savestate per emulator frame, which includes the 68000 register file, the cycle
-- counters and the stack residue: two different programs always differ there, so that hash is the wrong oracle.
-- This one compares GAME state per GAME TICK.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   PROBE_MODE=record  PROBE_OUT=<scratch>/gt timeout 600 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavj  --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-gameplay-ticks.lua 2>&1 | grep '^gt|'
--   PROBE_MODE=compare PROBE_OUT=<scratch>/gt timeout 600 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavjx --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-gameplay-ticks.lua 2>&1 | grep '^gt|'
--
-- Knobs: PROBE_FIXTURE (default fixtures/vsavj/vsavj_p1_morrigan.nbs), PROBE_FRAMES (600), PROBE_SEED (1; the input
-- plan is a seeded LCG, both players, so record and compare replay the same inputs), PROBE_SPEED (normal | fixture;
-- normal forces game speed 0 = one tick per drawn frame, and FAILS if any frame ran another number of ticks),
-- PROBE_SABOTAGE=poke (compare side only: P1 x_pos += 1 after frame 60 -- the check must go red at that tick, on
-- P1 +0x10), PROBE_RAW=1 (no exclusions: shows what the exclusion list hides).
--
-- WHAT IS SAMPLED. The whole work RAM (0xFF0000..0xFFFFFF) once per game tick, at MainGameLoop's top 0x008E0C
-- and the system loop's 0x005050 (see TICKS). Ticks are aligned by INDEX (tick k on one build vs tick k on the
-- other), never by emulator frame. The drawn frame each tick began in is recorded and compared separately: a tick
-- that begins in a different frame is a game-visible timing shift (a lag frame) even if the state matches.
--
-- WHAT IS NOT COMPARED, each with its reason (EXCLUDE below). Everything else in work RAM is compared, which is
-- stricter than the "player structs, pools, timer, RNG, camera" list -- a difference anywhere is reported.
--
-- Input is scheduled per drawn frame with nb.hold + nb.input.commit + nb.step(1) (the vsavjx-check.lua shape).
-- Wiki: "vsavjx Is Not Invisible to Stock Play" and the merged-build tiddler.
local ffi = require 'ffi'
local MODE    = os.getenv('PROBE_MODE') or 'compare'
local OUT     = assert(os.getenv('PROBE_OUT'), 'PROBE_OUT is required (a path prefix in a scratch directory)')
local FIX     = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local FRAMES  = tonumber(os.getenv('PROBE_FRAMES') or '600')
local SEED    = tonumber(os.getenv('PROBE_SEED') or '1')
local SPEED   = os.getenv('PROBE_SPEED') or 'normal'
local SAB     = os.getenv('PROBE_SABOTAGE') or ''
local RAW     = os.getenv('PROBE_RAW') == '1'
local PLAN    = os.getenv('PROBE_PLAN') or 'random'   -- random | aggro (P1 walks in and attacks: reaches KOs, round starts, CSS)
-- A GAME TICK is one increment of the tick counter 0xFF8081 (`addq.b #1,(0x81,a5)`). Two loops do it [ROM]: the
-- in-game MainGameLoop (0x008E10, right after its top 0x008E0C = nbneo Frameskip.TICK_ADDR) and the system loop
-- that runs boot, title, attract and the screens between matches (0x005050). Both are hooked; each hit is one tick.
local TICKS   = { 0x008E10, 0x005050 }
local WORK    = 0xFF0000
local function say(s) io.stderr:write('gt| ' .. s .. '\n'); io.stderr:flush() end
local Rollout = require 'lua.run.scenario-rollout'
local Scenario = require 'lua.analysis.scenario'

-- EXCLUDE: {lo, hi (exclusive), why}. Machine addresses. Each entry names the writer that makes it non-gameplay.
local EXCLUDE = {
  -- none fixed: the one exclusion is per tick, below (DEAD STACK)
}
-- DEAD STACK. The supervisor stack starts at 0xFF8000 (reset vector 0 = 0x00FF8000, opcode view [ROM]) and grows
-- down. At every tick top the live SSP is read (nb.dbg.regs); bytes in [STACK_FLOOR, SSP) are below the stack
-- pointer, so no instruction reads them before writing them (68000 stack discipline: the vblank handler's
-- `movem.l d0-d7/a0-a6,-(a7)` at 0x001234 and every jsr/bsr write before any read). What is there is the residue of
-- finished calls and interrupts: saved registers and return PCs, which differ between two programs by construction.
-- The SSP itself must be EQUAL on both builds at every tick (else that is reported). The bytes AT and ABOVE the SSP
-- (the live frames) are compared like everything else. STACK_FLOOR is the deepest the stack was seen to reach.
local STACK_FLOOR = 0xFF7F00

local W, WN = nb.mem.view('work', 'uint8_t*')
assert(W and WN == 0x10000, 'work view')
local function u8(a) return W[bit.bxor(a - WORK, 1)] end
local function setu16(a, v) nb.mem.set_u16(W, a - WORK, v) end
local function u16(a) return u8(a) * 256 + u8(a + 1) end

-- PROBE_FIXTURE=none: no state load -- the run starts at power-on (boot, title, attract demos, VS screens), which the
-- match fixtures never reach. Both sets boot from the driver's defaults; record-vs-record on vsavj proves it repeats.
if FIX ~= 'none' then
  local g, e = nb.state.load(FIX)
  if not g then say('FAIL load ' .. FIX .. ': ' .. tostring(e)); nb.emu.quit(1); return end
end
if SPEED == 'normal' then
  nb.mem.set_u8(W, 0xFF80A3 - WORK, 0); nb.mem.set_u8(W, 0xFF8116 - WORK, 0)
end
-- PROBE_SETUP=lowlife: both players' life words (+0x50 white, +0x52 red) set to 0x18 after the load, the same on both
-- builds, so the aggro plan reaches KOs, new rounds and the end of the match inside a short run
if os.getenv('PROBE_SETUP') == 'lowlife' then
  for _, b in ipairs{ 0xFF8400, 0xFF8800 } do setu16(b + 0x50, 0x18); setu16(b + 0x52, 0x18) end
end
nb.input.commit(); nb.step(2)

-- the input plan, one row per drawn frame, from a seeded LCG (the same sequence on both builds)
local s = SEED
local function rnd(n) s = (s * 1103515245 + 12345) % 2147483648; return math.floor(s / 65536) % n end
local seg_left, d1, d2, b1, b2 = 0
local function plan_row(t)
  if seg_left == 0 then
    seg_left = 3 + rnd(8)
    d1, d2 = 1 + rnd(9), 1 + rnd(9)
    if PLAN == 'aggro' then d1 = (rnd(4) == 0) and (1 + rnd(9)) or ((u16(0xFF8410) < u16(0xFF8810)) and 6 or 4) end
    b1, b2 = {}, {}
    for _, b in ipairs(Scenario.BUTTONS) do
      b1[b] = rnd(PLAN == 'aggro' and 3 or 7) == 0; b2[b] = rnd(9) == 0
    end
    b1.first, b2.first = true, true
  end
  seg_left = seg_left - 1
  local r1, r2 = { dir = d1 }, { dir = d2 }
  if b1.first or (PLAN == 'aggro' and t % 4 == 0) then
    for _, b in ipairs(Scenario.BUTTONS) do r1[b] = b1[b] end
  end
  if b2.first then for _, b in ipairs(Scenario.BUTTONS) do r2[b] = b2[b] end end
  b1.first, b2.first = false, false
  return Scenario.row{ p1 = r1, p2 = r2 }
end

-- streaming: record writes each tick's snapshot as it happens; compare reads the control's tick and compares at once
local fo, fi, fb, fx
if MODE == 'record' then
  fo = assert(io.open(OUT .. '.bin', 'wb')); fx = assert(io.open(OUT .. '.idx', 'w'))
else
  fb = io.open(OUT .. '.bin', 'rb'); fi = io.open(OUT .. '.idx', 'r')
  if not fb or not fi then say('FAIL no record at ' .. OUT .. ' -- run PROBE_MODE=record on vsavj first'); nb.emu.quit(1); return end
end
local function name(a)
  if a >= 0xFF8400 and a < 0xFF8800 then return ('P1+%03X'):format(a - 0xFF8400) end
  if a >= 0xFF8800 and a < 0xFF8C00 then return ('P2+%03X'):format(a - 0xFF8800) end
  if a >= 0xFF8000 and a < 0xFF8400 then return ('a5+%03X'):format(a - 0xFF8000) end
  return ('%06X'):format(a)
end
local excl = ffi.new('uint8_t[65536]')
if not RAW then for _, x in ipairs(EXCLUDE) do for a = x[1], x[2] - 1 do excl[bit.bxor(a - WORK, 1)] = 1 end end end
local nt, cur, badspeed = 0, 0, 0
local first, first_shift, spdiff, ref_eof, ndiff_ticks, deadstack, detailed = nil, nil, nil, false, 0, 0, 0
local union, modes = {}, {}
local cov = { clock_min = 255, l1 = 0xFFFF, l2 = 0xFFFF, refills = 0 }
local spmin, spmax = 0x1000000, 0
local function on_tick(_, fr)
  if fr ~= nb.dbg.FRAME_PLAYER then return end
  nt = nt + 1
  local snap = ffi.string(W, WN)
  -- the SUPERVISOR stack pointer: a7 in supervisor mode, else the saved ISP (the game's tasks run on USP stacks)
  local r = nb.dbg.regs(fr)
  local ssp = (r and ((bit.band(r.sr, 0x2000) ~= 0) and r.a[7] or r.isp) or -1) % 0x1000000
  if nt == 1 then say(('tick-top registers: sr %04X a7 %08X usp %08X isp %08X'):format(r.sr, r.a[7], r.usp or -1, r.isp or -1)) end
  if SPEED == 'normal' and u8(0xFF8116) ~= 0 then badspeed = badspeed + 1 end
  local mode = ('%X/%X'):format(u16(0xFF8004), u16(0xFF8008)); modes[mode] = (modes[mode] or 0) + 1
  -- coverage: how much of a match this run saw (round clock 0xFF8109, life +0x50, refills = a new round)
  local clock, l1, l2 = u8(0xFF8109), u16(0xFF8450), u16(0xFF8850)
  cov.clock_min = math.min(cov.clock_min, clock); cov.l1 = math.min(cov.l1, l1); cov.l2 = math.min(cov.l2, l2)
  if cov.last and (l1 > cov.last[1] + 0x20 or l2 > cov.last[2] + 0x20) then cov.refills = cov.refills + 1 end
  cov.last = { l1, l2 }
  if MODE == 'record' then fo:write(snap); fx:write(cur, ' ', ssp, '\n'); return end
  local ref = fb:read(65536); local line = fi:read('*l')
  if not ref or #ref < 65536 or not line then ref_eof = true; return end
  local rf, rs = line:match('(%d+) (%-?%d+)'); rf, rs = tonumber(rf), tonumber(rs)
  spmin = math.min(spmin, rs, ssp); spmax = math.max(spmax, rs, ssp)
  if rs ~= ssp and not spdiff then spdiff = { nt, rs, ssp } end
  if rf ~= cur and not first_shift then first_shift = { nt, rf, cur } end
  if ref == snap then return end
  local lo, hi = STACK_FLOOR - WORK, math.min(rs, ssp) - WORK      -- both even: the ^1 word swap stays inside
  if not RAW and ref:sub(1, lo) == snap:sub(1, lo) and ref:sub(hi + 1) == snap:sub(hi + 1) then
    deadstack = deadstack + 1; return
  end
  ndiff_ticks = ndiff_ticks + 1
  if detailed >= 200 then return end
  detailed = detailed + 1
  local diffs = {}
  for o = 0, 65535 do
    if excl[o] == 0 and ref:byte(o + 1) ~= snap:byte(o + 1) then
      local a = WORK + bit.bxor(o, 1)
      if RAW or not (a >= STACK_FLOOR and a < WORK + hi) then diffs[#diffs + 1] = a; union[a] = (union[a] or 0) + 1 end
    end
  end
  if not first and #diffs > 0 then
    table.sort(diffs)
    local show = {}
    for j = 1, math.min(#diffs, 24) do
      local a = diffs[j]; local o = bit.bxor(a - WORK, 1)
      show[#show + 1] = ('%s %02X->%02X'):format(name(a), ref:byte(o + 1), snap:byte(o + 1))
    end
    say(('FIRST_ADDR %06X TICK %d'):format(diffs[1], nt))
    first = ('tick %d (control frame %d, this frame %d, mode %s): %d byte(s): %s'):format(nt, rf, cur, mode, #diffs, table.concat(show, ', '))
  end
end
local th = {}
for _, a in ipairs(TICKS) do th[#th + 1] = nb.dbg.on_exec(a, on_tick) end
-- COVERAGE of the 17 port sites (build-port's STOCK PATH list): exec hits at each, on whichever build is running. On a
-- port build these addresses hold the jsr/jmp into the mirror, so a hit here is a frame where the detour ran.
local SITES = { 0x01AFB0, 0x01B7FA, 0x01BA80, 0x01BB26, 0x01B2C6, 0x05E542, 0x080A98, 0x054470, 0x022A0E, 0x027910,
                0x02D384, 0x020B9C, 0x05F334, 0x05FC3C, 0x05FCE6, 0x05FD98, 0x05FFB2 }
local site_h = {}
for _, a in ipairs(SITES) do site_h[a] = nb.dbg.on_exec(a, function() end) end
-- PROBE_SHOTS=f1,f2,..: write the drawn frame as <PROBE_OUT>-<set>-<f>.ppm after those frames (to SEE a difference)
local shots = {}
for n in (os.getenv('PROBE_SHOTS') or ''):gmatch('%d+') do shots[tonumber(n)] = true end
local function shot(t)
  local addr, w, hh, pitch = nb.video.pixels(); if not addr then return end
  local px = ffi.cast('const uint8_t*', addr)
  local fo = io.open(('%s-%s-%d.ppm'):format(OUT, tostring(nb.macro.state().set), t), 'wb')
  fo:write(('P6\n%d %d\n255\n'):format(w, hh))
  local row = {}
  for y = 0, hh - 1 do
    for x = 0, w - 1 do local o = pitch * y + x * 4; row[x + 1] = string.char(px[o + 2], px[o + 1], px[o]) end
    fo:write(table.concat(row))
  end
  fo:close()
end
-- PROBE_WATCH=lo-hi[,t0-t1]: log every WRITE to that work-RAM range (hex, inclusive) with the writer's PC, during
-- ticks t0..t1 -- names the routine behind a reported difference
local wlog, wh = {}, nil
do
  local spec = os.getenv('PROBE_WATCH')
  if spec then
    local lo, hi, t0, t1 = spec:match('(%x+)-(%x+),?(%d*)-?(%d*)')
    lo, hi = tonumber(lo, 16), tonumber(hi, 16); t0, t1 = tonumber(t0) or 0, tonumber(t1) or 1e9
    wh = nb.dbg.on_watch(lo, hi, 'write', function(addr, size, value)
      if nt < t0 or nt > t1 or #wlog >= 400 then return end
      local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER)
      wlog[#wlog + 1] = ('tick %d %06X/%d <- %X by pc %06X'):format(nt, addr % 0x1000000, size, value, r and (r.ppc % 0x1000000) or 0)
    end)
  end
end
local vids = {}   -- the drawn picture's CRC per frame: PRESENTATION, reported separately from the gameplay verdict
local held = {}
for t = 1, FRAMES do
  cur = t
  local want = Rollout.keys_of(plan_row(t), { p1 = 1, p2 = 2 })
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit(); nb.step(1)
  local vh = nb.video.hash(); vids[t] = vh and vh.crc or -1
  if shots[t] then shot(t) end
  if SAB == 'poke' and MODE == 'compare' and t == 60 then setu16(0xFF8410, (u16(0xFF8410) + 1) % 65536) end
end
if wh then nb.dbg.off_watch(wh); for _, l in ipairs(wlog) do say('  watch: ' .. l) end end
local hits = 0
for _, hh in ipairs(th) do hits = hits + nb.dbg.hits(hh); nb.dbg.off_exec(hh) end
local sl = {}
for _, a in ipairs(SITES) do sl[#sl + 1] = ('%06X:%d'):format(a, nb.dbg.hits(site_h[a])); nb.dbg.off_exec(site_h[a]) end
say('port-site exec hits: ' .. table.concat(sl, ' '))
for k in pairs(held) do nb.unhold(k) end
nb.input.commit()
local ml = {}; for m, n in pairs(modes) do ml[#ml + 1] = m .. 'x' .. n end; table.sort(ml)
say(('set %s, mode %s, fixture %s, plan %s seed %d, %d frames, %d ticks (hook hits %d), speed %s; game modes 8004/8008: %s'):format(
  tostring(nb.macro.state().set), MODE, FIX, PLAN, SEED, FRAMES, nt, hits, SPEED, table.concat(ml, ' ')))
say(('game speed: menu byte 0xFF80A3 = %d, pattern byte 0xFF8116 = %d (0 = one tick per frame)'):format(u8(0xFF80A3), u8(0xFF8116)))
say(('coverage: round clock down to %d, P1 life down to %X, P2 life down to %X, %d life refill(s) (new rounds)'):format(cov.clock_min, cov.l1, cov.l2, cov.refills))
if SPEED == 'normal' and (badspeed > 0 or nt ~= FRAMES) then
  say(('FAIL NOT NORMAL SPEED: %d ticks over %d frames, %d ticks saw 0xFF8116 ~= 0'):format(nt, FRAMES, badspeed))
  nb.emu.quit(1); return
end
if nt == 0 then say('FAIL no game tick was seen: the tick hooks never fired, so nothing was compared'); nb.emu.quit(1); return end
if MODE == 'record' then
  local fv = assert(io.open(OUT .. '.vid', 'w')); for t = 1, FRAMES do fv:write(vids[t], '\n') end; fv:close()
  fo:close(); fx:close(); say(('recorded %d ticks to %s.bin'):format(nt, OUT)); nb.emu.quit(0); return end
local extra = fb:read(1); fb:close(); fi:close()
do   -- the picture, frame by frame (not part of the gameplay verdict: a presentation difference is reported, not failed)
  local fv = io.open(OUT .. '.vid', 'r'); local nvd, fvd = 0, nil
  if fv then
    local t = 0
    for l in fv:lines() do t = t + 1; if tonumber(l) ~= vids[t] then nvd = nvd + 1; fvd = fvd or t end end
    fv:close()
    say(fvd and ('PICTURE differs on %d of %d frames, first at frame %d'):format(nvd, t, fvd) or ('picture identical on all %d frames'):format(t))
  end
end
say(('SSP at tick top: %06X..%06X%s'):format(spmin, spmax, spdiff and (' -- DIFFERS first at tick %d (%06X vs %06X)'):format(spdiff[1], spdiff[2], spdiff[3]) or ', equal on both builds every tick'))
if first then say('FIRST DIFFERENCE at ' .. first) end
local addrs = {}; for a in pairs(union) do addrs[#addrs + 1] = a end; table.sort(addrs)
local runs, lo, prev = {}, nil, nil
for _, a in ipairs(addrs) do
  if lo and a == prev + 1 then prev = a else if lo then runs[#runs + 1] = { lo, prev } end; lo, prev = a, a end
end
if lo then runs[#runs + 1] = { lo, prev } end
for k = 1, math.min(#runs, 60) do
  local rr = runs[k]; say(('  differs: %s..%s (%d bytes, in %d of the first %d differing ticks)'):format(name(rr[1]), name(rr[2]), rr[2] - rr[1] + 1, union[rr[1]], detailed))
end
if #runs > 60 then say(('  ... %d more runs'):format(#runs - 60)) end
if first_shift then say(('FIRST_SHIFT TICK %d'):format(first_shift[1])) end
say(first_shift and ('TICK/FRAME SHIFT: tick %d began in frame %d on control, %d here'):format(first_shift[1], first_shift[2], first_shift[3])
    or ('tick/frame alignment identical over %d ticks'):format(nt))
say(('ticks whose only differences are dead stack below the SSP: %d'):format(deadstack))
local count_bad = ref_eof or extra ~= nil
if count_bad then say('tick count differs from the control (' .. (ref_eof and 'control ran out' or 'control has more ticks') .. ')') end
if first or first_shift or spdiff or count_bad then
  say(('GAMEPLAY DIFFERS: %d of %d ticks differ%s'):format(ndiff_ticks, nt, RAW and ' (RAW: no exclusions)' or ''))
  nb.emu.quit(1)
else
  say(('GAMEPLAY IDENTICAL: %d ticks, all of work RAM except the dead stack below the SSP%s'):format(nt, RAW and ' (RAW)' or ''))
  nb.emu.quit(0)
end

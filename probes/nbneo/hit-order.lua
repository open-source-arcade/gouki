-- hit-order.lua -- WHAT HAPPENS, IN ORDER, WHEN AN ATTACK CONNECTS: every write to the fields that carry a hit or a
-- guard, and every known routine on the path, in the order the 68000 ran them, from the attacker's button read to
-- both players free again. One ground HIT, one ground BLOCK (standing), one AIR BLOCK (air to air).
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && timeout 300 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/hit-order.lua 2>&1 | grep '^ho|'
--
-- Morrigan vs Morrigan (fixtures/vsavj/vsavj_p1_morrigan.nbs), normal speed forced and refereed (ticks == frames,
-- 0xFF8116 == 0), input by nb.hold + nb.input.commit + nb.step. Port of phobos's July FBNeo probes
-- (probes/blockstun/investigate_blockstun_full_trace.lua: write hooks + exec hooks, a timeline relative to impact)
-- with two differences that matter: the TICK is counted by an exec hook on MainGameLoop's top (0x008E0C), never by a
-- per-frame stream (the July `run.frame` counter fired ~1.94x per tick -- phobos move-record-notes Phase 23); and a
-- write's PC is the 68000's PPC inside the watch (the instruction doing the write), not the PC after it.
--
-- OUTPUT, one line per event:  ho| <leg> t=<tick rel. to contact> #<seq> <EXEC|WRITE> <who> <what> pc=<..> [val]
-- `who` is P1 / P2 (a6 or a1 = that player's base, or the written address's owner) or `-`. Consecutive identical
-- EXEC lines are folded with xN. The tick is the number of 0x008E0C hits so far, minus the contact tick (the first
-- tick the defender's +0x05 is 2), so t=0 is the tick whose snapshot first shows contact.
local vsav   = require 'lua.game.vsav'
local Driver = require 'lua.run.phase-driver'
local E = io.stderr
local function say(s) E:write('ho| ' .. s .. '\n'); E:flush() end
local W = vsav.view()
local B1, B2 = vsav.player_base(1), vsav.player_base(2)
local function key(n, p) return assert(Driver.slug(n, p)) end
local held = {}
local function hold(keys)
  local want = {}
  for _, k in ipairs(keys) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end

-- EXEC: routine entries and branch points on the path, each named by the tiddler it comes from
local EXECS = {
  { 0x001528, 'Get_CPS2_Inputs (vblank ISR pad read)', 'none' },
  { 0x008E0C, 'MainGameLoop top (tick)', 'none' },
  { 0x02207E, 'players update (0xFF8137 gate)', 'none' },
  { 0x022114, 'INPUT_LATCH', 'a6' },
  { 0x0221B4, 'press edge -> +0x126', 'a6' },
  { 0x02244E, 'STATUS_1 dispatch', 'a6' },
  { 0x027F70, 'Animate_Frame', 'a6' },
  { 0x017F0C, 'collision (step 12)', 'none' },
  { 0x019172, 'AABB overlap primitive', 'a1' },
  { 0x0182D8, 'hit/block registration (+0x04 = 0x02020000)', 'a1' },
  { 0x0183FC, 'guarded branch (+0x54 = 0xFF)', 'a1' },
  { 0x01841C, 'not-guarded branch (+0x144 += 1)', 'a1' },
  { 0x0237C6, 'HURT_DISPATCH', 'a6' },
  { 0x02383C, 'reaction pick: cmpi.b #$FF,+0x54', 'a6' },
  { 0x02393A, 'guard init', 'a6' },
  { 0x02395A, 'ground guard', 'a6' },
  { 0x0243E4, 'hitstop test (+0x5C)', 'a6' },
  { 0x027DE4, 'pushback step', 'a6' },
  { 0x024F0A, 'free-1 signature write', 'a6' },
  { 0x026D54, 'free write 0x02000000', 'a6' },
  { 0x026D72, 'free write 0x02000004', 'a6' },
  { 0x026D8A, 'free write 0x02000002', 'a6' },
  { 0x008EB2, 'frame gate (loop end)', 'none' },
}
-- WRITE watches, per player: offset, width, name
local FIELDS = {
  { 0x004, 4, 'state +0x04..07' }, { 0x054, 1, '+0x54 hit type' }, { 0x059, 1, '+0x59 strength' },
  { 0x05C, 1, '+0x5C hitstop' }, { 0x126, 2, '+0x126 press' }, { 0x140, 1, '+0x140 reaction' },
  { 0x144, 1, '+0x144 hit count' }, { 0x158, 1, '+0x158 GC window' }, { 0x164, 2, '+0x164 pushback' },
  { 0x167, 1, '+0x167' }, { 0x168, 1, '+0x168' }, { 0x169, 1, '+0x169' }, { 0x1AB, 1, '+0x1AB push-block' },
}

local function who_of(addr)
  if addr == B1 then return 'P1' elseif addr == B2 then return 'P2' end
  return nil
end

local function leg(name, d, plan, limit)
  hold({})
  assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs'))
  nb.mem.set_u8(W, 0xFF80A3 - vsav.WORK_BASE, 0); nb.mem.set_u8(W, 0xFF8116 - vsav.WORK_BASE, 0)
  hold({}); nb.step(2)
  vsav.poke(W, B2, 'x_pos', vsav.field(W, B1, 'x_pos') + d)
  for _ = 1, 6 do hold({}); nb.step(1) end
  local tick, contact, ev, seq, speed_bad = 0, nil, {}, 0, 0
  local function add(kind, who, what, pc, val)
    seq = seq + 1
    ev[#ev + 1] = { t = tick, kind = kind, who = who, what = what, pc = pc, val = val }
  end
  local hs = {}
  for _, x in ipairs(EXECS) do
    hs[#hs + 1] = nb.dbg.on_exec(x[1], function(pc, frame)
      if x[1] == 0x008E0C then
        tick = tick + 1
        nb.mem.set_u8(W, 0xFF8116 - vsav.WORK_BASE, 0)
        if not contact and nb.mem.u8(W, B2 - vsav.WORK_BASE + 0x05) == 2 then contact = tick end
      end
      local who = '-'
      if x[3] ~= 'none' then
        local r = nb.dbg.regs(frame)
        if r then who = who_of(x[3] == 'a6' and r.a[6] or r.a[1]) or '-' end
      end
      add('EXEC', who, x[2], x[1])
    end)
  end
  local ws = {}
  for p, base in ipairs({ B1, B2 }) do
    for _, f in ipairs(FIELDS) do
      ws[#ws + 1] = nb.dbg.on_watch(base + f[1], base + f[1] + f[2] - 1, 'write', function(addr, size, value)
        local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER)
        add('WRITE', 'P' .. p, f[3] .. (addr ~= base + f[1] and ('@+%X'):format(addr - base) or ''), r and r.ppc or 0,
            ('%0' .. (size * 2) .. 'X'):format(value))
      end)
    end
  end
  for fr = 1, limit do
    local p1, p2 = plan(fr)
    local ks = {}
    for _, n in ipairs(p1 or {}) do ks[#ks + 1] = key(n, 1) end
    for _, n in ipairs(p2 or {}) do ks[#ks + 1] = key(n, 2) end
    hold(ks); nb.step(1)
    if nb.mem.u8(W, 0xFF8116 - vsav.WORK_BASE) ~= 0 then speed_bad = speed_bad + 1 end
  end
  for _, h in ipairs(hs) do nb.dbg.off_exec(h) end
  for _, h in ipairs(ws) do nb.dbg.off_watch(h) end
  hold({})
  if tick ~= limit or speed_bad ~= 0 then error(('%s: NOT NORMAL SPEED (%d ticks / %d frames, %d bad)'):format(name, tick, limit, speed_bad)) end
  if not contact then say(name .. ' NO CONTACT'); return end
  -- window: from the attacker's press write to the tick after both are free (state written 0x0200xxxx after contact)
  local from, to = nil, nil
  local freed = {}
  for _, e in ipairs(ev) do
    if not from and e.kind == 'WRITE' and e.who == 'P1' and e.what == '+0x126 press' and e.val ~= '0000' then from = e.t - 1 end
    if e.t >= contact and e.kind == 'WRITE' and e.what == 'state +0x04..07' and e.val:sub(1, 4) == '0200' then freed[e.who] = freed[e.who] or e.t end
  end
  to = math.max(freed.P1 or 0, freed.P2 or 0) + 2
  say(('leg %s contact_tick=%d press_from=%s P1_free_write=%s P2_free_write=%s ticks=%d'):format(name, contact,
      tostring(from and (from - contact)), tostring(freed.P1 and (freed.P1 - contact)), tostring(freed.P2 and (freed.P2 - contact)), tick))
  local last, n, k = nil, 0, 0
  local function flush()
    if last then say(last .. (n > 1 and (' x' .. n) or '')) end
  end
  for _, e in ipairs(ev) do
    if e.t >= (from or 1) and e.t <= to then
      k = k + 1
      local line = ('%s t=%+d %s %s %s pc=%06X%s'):format(name, e.t - contact, e.kind, e.who, e.what, e.pc, e.val and (' ' .. e.val) or '')
      if line == last then n = n + 1 else flush(); last, n = line, 1 end
    end
  end
  flush()
end

local function btn(fr, at, names) if fr == at or fr == at + 1 then return names end return nil end
nb.task(function()
  local ok, err = pcall(function()
    leg('hit', 32, function(fr) return btn(fr, 3, { 'lp' }) or {}, {} end, 60)
    leg('block', 32, function(fr) return btn(fr, 3, { 'lp' }) or {}, fr >= 3 and { 'right' } or {} end, 60)
    leg('airblock', 50, function(fr)
      local p1 = (fr <= 4) and { 'up' } or (btn(fr, 12, { 'lp' }) or {})
      return p1, (fr <= 4) and { 'up' } or { 'right' }
    end, 60)
    say('done')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe hit order')

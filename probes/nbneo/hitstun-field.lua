-- hitstun-field.lua -- WHICH PLAYER-STRUCT BYTE TELLS HIT STUN FROM BLOCK STUN?
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && timeout 300 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/hitstun-field.lua 2>&1 | grep '^hs|'
--   HS_SABOTAGE=1 ... labels every stun interval "hit": the scan must then find NO separating byte (exit message).
--
-- STATUS_1 (+0x05) == 2 in hit stun AND in block stun (phobos BLOCKING_OR_HIT_FLAG), so a consumer that wants "is the
-- defender in HIT stun" needs another byte. This probe asks the machine instead of the notes:
--   * GROUND TRUTH, independent of every candidate byte: the guard initialiser 0x02393A (upstream G1) is hooked;
--     a stun interval (a run of STATUS_1 == 2 ticks; a new contact inside it starts a new interval) whose contact
--     tick ran 0x02393A with a6 = the defender is BLOCK stun, any other is HIT stun.
--   * SCENARIOS, all Morrigan vs Morrigan (fixtures/vsavj/vsavj_p1_morrigan.nbs), normal speed, one snapshot per
--     tick at MainGameLoop's top (0x008E0C), P2 = the defender:
--       ground_hit   CL.5LP on P2 standing idle          air_hit     5HP on P2 jumping (neutral)
--       block_stand  5LP, P2 holding back                block_crouch 2LP, P2 holding down-back
--       chip_block   Soul Fist (QCF+LP), P2 holding back (a special: chip damage on guard)
--       string_mixed 5LP then 2LK chained, P2 holding back (standing): the LP is guarded, the low LK hits
--       throw        6+HP at point blank (STATUS_1 = 6, not 2 -- tabled, not part of the scan)
--   * THE SCAN: every byte offset 0x000..0x3FF of the defender's struct whose value is NON-ZERO on every hit-stun
--     tick and ZERO on every block-stun tick, over all scenarios. Then the candidates the notes name are tabled
--     per tick: +0x05, +0x140, +0x54, +0x59, +0x164, +0x158, +0x1AB, and whatever the scan finds.
local vsav   = require 'lua.game.vsav'
local Driver = require 'lua.run.phase-driver'
local E = io.stderr
local function say(s) E:write('hs| ' .. s .. '\n'); E:flush() end
local W = vsav.view()
local B1, B2 = vsav.player_base(1), vsav.player_base(2)
local TICK, GUARD_INIT = 0x008E0C, 0x02393A
local SABOTAGE = os.getenv('HS_SABOTAGE') == '1'
local WATCH = { 0x144, 0x10B }   -- the scan's two survivors (first run): who writes them, when, with what
local function key(n, p) return assert(Driver.slug(n, p)) end
local held = {}
local function hold(keys)
  local want = {}
  for _, k in ipairs(keys) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end
local function b2(o) return nb.mem.u8(W, B2 - vsav.WORK_BASE + o) end

-- plan(fr) -> {p1 keys names}, {p2 key names}
local function leg(name, d, plan, limit)
  hold({})
  assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs'))
  nb.mem.set_u8(W, 0xFF80A3 - vsav.WORK_BASE, 0); nb.mem.set_u8(W, 0xFF8116 - vsav.WORK_BASE, 0)
  hold({}); nb.step(2)
  vsav.poke(W, B2, 'x_pos', vsav.field(W, B1, 'x_pos') + d)
  for _ = 1, 6 do hold({}); nb.step(1) end
  local ticks, guard = {}, {}
  local h1 = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W, 0xFF8116 - vsav.WORK_BASE, 0)
    local t = {}
    for o = 0, 0x3FF do t[o] = b2(o) end
    ticks[#ticks + 1] = t
  end)
  local h2 = nb.dbg.on_exec(GUARD_INIT, function(_, frame)
    local r = nb.dbg.regs(frame)
    if r and r.a[6] == B2 then guard[#ticks + 1] = true end      -- runs during tick #ticks+1 (snapshot #ticks+1 shows it)
  end)
  local writes = {}
  local wh = {}
  for _, off in ipairs(WATCH) do
    wh[#wh + 1] = nb.dbg.on_watch(B2 + off, B2 + off, 'write', function(addr, size, value)
      local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER)
      writes[#writes + 1] = ('%d:%03X:%06X:%02X'):format(#ticks + 1, off, r and r.ppc or 0, value)
    end)
  end
  for fr = 1, limit do
    local p1, p2 = plan(fr)
    local ks = {}
    for _, n in ipairs(p1 or {}) do ks[#ks + 1] = key(n, 1) end
    for _, n in ipairs(p2 or {}) do ks[#ks + 1] = key(n, 2) end
    hold(ks); nb.step(1)
  end
  nb.dbg.off_exec(h1); nb.dbg.off_exec(h2); hold({})
  for _, h in ipairs(wh) do nb.dbg.off_watch(h) end
  say(('writes %s %s'):format(name, table.concat(writes, ' ')))
  if #ticks ~= limit then error(('%s: NOT NORMAL SPEED, %d ticks over %d frames'):format(name, #ticks, limit)) end
  if nb.dbg.hits(h2) == 0 and name:find('block') then say(name .. ': guard init never ran') end
  return ticks, guard
end

local function btn(fr, at, names) if fr == at or fr == at + 1 then return names end return nil end
local function cat(...) local out = {} for _, t in ipairs({ ... }) do if t then for _, x in ipairs(t) do out[#out + 1] = x end end end return out end

local SCEN = {
  { 'ground_hit', 32, function(fr) return btn(fr, 3, { 'lp' }), {} end, 60 },
  { 'air_hit', 60, function(fr) return btn(fr, 8, { 'hp' }), (fr <= 4) and { 'up' } or {} end, 120 },
  { 'air_hit_b', 50, function(fr) return btn(fr, 12, { 'hp' }), (fr <= 4) and { 'up' } or {} end, 120 },
  { 'air_hit_c', 40, function(fr) return cat({ 'down' }, btn(fr, 10, { 'hp' })), (fr <= 4) and { 'up' } or {} end, 120 },
  { 'air_hit_d', 70, function(fr) return btn(fr, 16, { 'hk' }), (fr <= 4) and { 'up' } or {} end, 120 },
  { 'air_block', 70, function(fr) return btn(fr, 16, { 'hk' }), (fr <= 4) and { 'up' } or ((fr > 4) and { 'right' } or {}) end, 120 },
  { 'air_block_b', 70, function(fr) return btn(fr, 14, { 'mp' }), (fr <= 4) and { 'up', 'right' } or ((fr > 4) and { 'right' } or {}) end, 120 },
  { 'air_block_c', 60, function(fr) return btn(fr, 12, { 'lp' }), (fr <= 4) and { 'up' } or ((fr > 4) and { 'right' } or {}) end, 120 },
  { 'air_block_d', 50, function(fr)            -- air to air: both jump, P1 LP on the way up, P2 holding back
      local p1 = (fr <= 4) and { 'up' } or (btn(fr, 12, { 'lp' }) or {})
      return p1, (fr <= 4) and { 'up' } or { 'right' }
    end, 120 },
  { 'block_stand', 56, function(fr) return btn(fr, 3, { 'lp' }), fr >= 3 and { 'right' } or {} end, 60 },
  { 'block_crouch', 32, function(fr) return cat({ 'down' }, btn(fr, 6, { 'lp' })), fr >= 1 and { 'down', 'right' } or {} end, 60 },
  { 'chip_block', 60, function(fr)
      if fr <= 3 then return { 'down' }, {} end
      if fr <= 6 then return { 'down', 'right' }, {} end
      if fr <= 8 then return { 'right', 'lp' }, {} end
      return {}, (fr >= 4) and { 'right' } or {}
    end, 90 },
  { 'multi_block', 32, function(fr)     -- CL.5HK, four hits, all guarded standing
      return btn(fr, 3, { 'hk' }) or {}, fr >= 3 and { 'right' } or {}
    end, 120 },
  { 'string_mixed', 32, function(fr)     -- CL.5LP hits P2 idle; P2 holds back from frame 10; P1's 5HP pressed on
      local p1 = btn(fr, 3, { 'lp' }) or btn(fr, 28, { 'hp' }) or {}   -- read on its F+1: the HP is guarded
      return p1, fr >= 10 and { 'right' } or {}
    end, 120 },
  { 'throw', 30, function(fr) if fr >= 3 and fr <= 5 then return { 'right', 'hp' }, {} end return {}, {} end, 120 },
}

nb.task(function()
  local ok, err = pcall(function()
    local all = {}
    for _, sc in ipairs(SCEN) do
      local name = sc[1]
      local ticks, guard = leg(name, sc[2], sc[3], sc[4])
      -- intervals: runs of STATUS_1 == 2; a new contact (+0x5C rising from 0... or the guard init) splits them
      -- an interval starts on a contact: STATUS_1 becoming 2, or +0x5C (hitstop) rising inside a stun. The guard
      -- initialiser runs on the tick AFTER the contact (the contact tick still holds the old +0x140, upstream G8), so
      -- an interval is BLOCK when 0x02393A ran on its first or second tick.
      local label, starts = {}, {}
      for k, t in ipairs(ticks) do
        local prev = ticks[k - 1]
        if t[0x05] == 2 and (not prev or prev[0x05] ~= 2 or (t[0x5C] > 0 and prev[0x5C] == 0)) then starts[#starts + 1] = k end
      end
      for i, a in ipairs(starts) do
        local kind = (guard[a] or guard[a + 1]) and 'block' or 'hit'
        if SABOTAGE then kind = 'hit' end
        local stop = (starts[i + 1] or (#ticks + 1)) - 1
        for k = a, stop do if ticks[k][0x05] == 2 then label[k] = kind else break end end
      end
      all[#all + 1] = { name = name, ticks = ticks, label = label, guard = guard }
      local nh, nbk = 0, 0
      for _, l in pairs(label) do if l == 'hit' then nh = nh + 1 elseif l == 'block' then nbk = nbk + 1 end end
      say(('scenario %s hit_ticks=%d block_ticks=%d guard_init_ticks=%s'):format(name, nh, nbk,
          (function() local g = {} for k in pairs(guard) do g[#g + 1] = k end table.sort(g) return table.concat(g, ',') end)()))
    end
    -- THE SCAN (throw excluded: it is not STATUS_1 2)
    local found = {}
    local nh, nb_ = 0, 0
    for o = 0, 0x3FF do
      local good = true
      for _, sc in ipairs(all) do
        if sc.name ~= 'throw' then
          for k, t in ipairs(sc.ticks) do
            local l = sc.label[k]
            if (l == 'hit' and t[o] == 0) or (l == 'block' and t[o] ~= 0) then good = false; break end
          end
        end
        if not good then break end
      end
      if good then found[#found + 1] = o end
    end
    for _, sc in ipairs(all) do for _, l in pairs(sc.label) do if l == 'hit' then nh = nh + 1 elseif l == 'block' then nb_ = nb_ + 1 end end end
    local fs = {}
    for _, o in ipairs(found) do fs[#fs + 1] = ('0x%03X'):format(o) end
    say(('scan hit_ticks=%d block_ticks=%d separating=%d %s'):format(nh, nb_, #found, table.concat(fs, ',')))
    if nb_ == 0 then say('scan: NO block-stun ticks were labelled -- the scan cannot discriminate (sabotage or a broken leg)') end
    -- THE NAMED CANDIDATES, each held to the same rule (non-zero on every hit-stun tick, zero on every block-stun
    -- tick): how many ticks break it. A candidate that cannot separate the two must show a non-zero count here.
    for _, o in ipairs({ 0x05, 0x140, 0x54, 0x59, 0x158, 0x164, 0x165, 0x1AB, 0x10B, 0x144 }) do
      local hz, bnz = 0, 0
      for _, sc in ipairs(all) do
        if sc.name ~= 'throw' then
          for k, t in ipairs(sc.ticks) do
            if sc.label[k] == 'hit' and t[o] == 0 then hz = hz + 1 end
            if sc.label[k] == 'block' and t[o] ~= 0 then bnz = bnz + 1 end
          end
        end
      end
      say(('candidate 0x%03X hit_ticks_zero=%d block_ticks_nonzero=%d %s'):format(o, hz, bnz, (hz == 0 and bnz == 0) and 'SEPARATES' or 'fails'))
    end
    -- THE PHOBOS RULE (phase-feed.lua / memory-map.lua): block stun <=> +0x05 == 2 and +0x140 in {0x02, 0x12};
    -- every other +0x05 == 2 tick is hit stun. Tested per tick against the guard-init ground truth.
    local agree, ex = 0, {}
    for _, sc in ipairs(all) do
      if sc.name ~= 'throw' then
        for k, t in ipairs(sc.ticks) do
          if sc.label[k] then
            local says = (t[0x140] == 0x02 or t[0x140] == 0x12) and 'block' or 'hit'
            if says == sc.label[k] then agree = agree + 1
            else ex[#ex + 1] = ('%s:%d:%s:140=%02X:54=%02X:5C=%02X'):format(sc.name, k, sc.label[k], t[0x140], t[0x54], t[0x5C]) end
          end
        end
      end
    end
    say(('rule140 agree=%d exceptions=%d %s'):format(agree, #ex, table.concat(ex, ' ')))
    -- the same rule with the contact tick decided by +0x54 == 0xFF (the value 0x02383C tests) instead
    local agree2, ex2 = 0, {}
    for _, sc in ipairs(all) do
      if sc.name ~= 'throw' then
        for k, t in ipairs(sc.ticks) do
          if sc.label[k] then
            local prev = sc.ticks[k - 1]
            local contact = prev and (prev[0x05] ~= 2 or (t[0x5C] > 0 and prev[0x5C] == 0))
            local says
            if contact then says = (t[0x54] == 0xFF) and 'block' or 'hit'
            else says = (t[0x140] == 0x02 or t[0x140] == 0x12) and 'block' or 'hit' end
            if says == sc.label[k] then agree2 = agree2 + 1
            else ex2[#ex2 + 1] = ('%s:%d:%s'):format(sc.name, k, sc.label[k]) end
          end
        end
      end
    end
    say(('rule140+54 agree=%d exceptions=%d %s'):format(agree2, #ex2, table.concat(ex2, ' ')))
    -- per-tick tables of the named candidates + the found ones
    local cols = { 0x05, 0x06, 0x07, 0x140, 0x54, 0x59, 0x5C, 0x164, 0x165, 0x158, 0x1AB }
    for _, o in ipairs(found) do cols[#cols + 1] = o end
    local hdr = {}
    for _, o in ipairs(cols) do hdr[#hdr + 1] = ('%03X'):format(o) end
    say('cols ' .. table.concat(hdr, ' '))
    for _, sc in ipairs(all) do
      for k, t in ipairs(sc.ticks) do
        local prev = sc.ticks[k - 1]
        local interesting = t[0x05] ~= 0 or (prev and prev[0x05] ~= 0)
        if interesting then
          local vals = {}
          for _, o in ipairs(cols) do vals[#vals + 1] = ('%02X'):format(t[o]) end
          say(('tick %s %3d %-5s %s%s'):format(sc.name, k, sc.label[k] or '-', table.concat(vals, ' '), sc.guard[k] and ' G' or ''))
        end
      end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe hitstun field')

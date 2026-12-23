-- frame-data.lua -- STARTUP, ACTIVE, RECOVERY, HIT/BLOCK ADVANTAGE, HITSTUN AND BLOCKSTUN OF EVERY NORMAL, AT NORMAL
-- SPEED, ON THE TICK CLOCK, WITH EVERY BOUNDARY READ FROM THE GAME'S OWN BYTES.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && timeout 3600 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/frame-data.lua 2>&1 | grep '^fd|'
--   (<scratch>/nbneo.conf: a copy of a config. Every leg is driven by nb.step, which is not wall-clock paced, so the
--    config's `speed` does not matter; the GAME's speed is forced NORMAL below and refereed on every leg.)
--   PROBE_ONLY=morrigan ... one character.  PROBE_LEGS=ground|air ... one family.
--
-- The output is the source of games/vsav/sources/frame-data-census.txt; tools/vsav_frame_data.py turns it into
-- games/vsav/frame-data-measured.json (tracked) and the fact database reads that, beside the wiki seeds.
--
-- FIXTURES: fixtures/vsavj/vsavj_p1_<slug>.nbs -- P1 is that character and P2 is the SAME character (the mirror match
-- the wiki seeds are keyed to, defender_id = attacker id), both standing, P1 left at x 552 (Demitri 554), P2 at 728.
-- CHAR_ID is read through vsav.field (nb.mem.u8, xor-aware): a raw byte read reports 0 (Bulleta) for everyone.
--
-- CLOCK. One SNAPSHOT per game tick, taken by an exec hook on MainGameLoop's top (0x008E0C): snapshot k is the state
-- tick k-1 left behind (a tick straddles the drawn-frame boundary -- tick-frame-straddle.lua -- so nothing here is
-- counted in frames). Only differences of snapshot indices are meaningful. Game speed: 0xFF80A3 (test-menu GAME
-- SPEED) and 0xFF8116 (the live pattern byte) are written 0 after every load and 0xFF8116 is re-pinned inside the
-- tick hook; every leg is REFEREED: ticks counted == frames stepped, and 0xFF8116 == 0 at every snapshot, or the leg
-- raises (NORMAL SPEED = one logic tick per drawn frame; normal-speed.lua).
--
-- INPUT. nb.hold / nb.unhold + nb.input.commit + nb.step(1), one frame at a time -- never nb.wait / nb.press, which
-- are wall-clock paced. A button is held for two frames (an edge, then released).
--
-- THE BOUNDARIES, each a byte the game itself writes (the wiki tiddler "VSAV Frame Data -- Measured at Normal Speed,
-- Every Boundary a Game Byte" says why each one and not another):
--   R    read: the first snapshot whose PRESS word (+0x126, the edge written at 0x0221B4) has a button bit. On the
--        ground the normal's state (+0x06 = 0x0A) is in the SAME snapshot.
--   S    the move's state: ground +0x06 == 0x0A; air: IS_ATTACKING (+0x105) non-zero.
--   act  every snapshot whose current animation frame carries a non-zero ATTACK BOX ID: the byte at anim+0x0A
--        (anim = +0x1C, a ROM pointer; read through the DATA view, prog_data, because the collision routine reads it
--        through an address register: phobos 06-collision.c attack_vs_hurt, `if (attack_box_id == 0) return`).
--   F    free: the first snapshot after S with +0x05 == 0 and +0x06 == 0 -- the state word the end of an action
--        writes (0x02000000, upstream K11: 0x026D54 / 0x026D72 / 0x026D8A are the only writers of +0x05 = 0) and the
--        one the ground machine's input handler runs from. The probe also hooks those three instructions (freepc).
--   C    contact: the first snapshot with the DEFENDER's +0x05 == 2 (hurt-or-block). Guard vs hit: +0x54 == 0xFF.
--   hs   hitstop: +0x5C, written for both players from table 0x0195A2 (upstream M11) -- the value at each new write.
--   F2   the defender's free, as F. The tick before it is the "free-1 signature" 0x02020400 (upstream K6/G3).
--   pb   the defender's pushback cursor +0x164 (0x027DE4 steps it through 0x0285DE[+0x59]); blockstun ends when it runs
--        out (upstream G3).
--   kind the defender's +0x140 (recovery kind) over C..F2: 0x00 hitstun, 0x02 ground guard, 0x04 air hit,
--        0x0A knockdown, 0x12 air guard.
--   js   VALIDATION: with UP held from just after S (attacker) or C (defender), the first snapshot with +0x06 == 6
--        (the jump state the neutral handler writes when it reads UP held, 0x027314). Expect js == free + 1 -- the
--        free tick is the first tick the neutral handler runs.
--
-- LEGS per (character, button, stance):
--   probe   ground only: press at distance d, report the animation the move started (+0x1C at S). Used to find the
--           near / far boundary: far at d 176, near at point blank; when they differ the button has two variants and
--           the scan walks d down from 176 until the animation changes (the closest distance that still plays far).
--   whiff   P2 at the leg's distance, TELEPORTED to P1.x + 176 inside the tick hook on S and invulnerable from then on (nine
--           normals reach 176 pixels; a whiff line with a C= is refused by the tool) (the variant is chosen on
--           the read tick, so the animation is the one the hit leg plays) -- startup, active, recovery, F.
--   whiffj  as whiff, UP held from the frame after S: js (attacker actionability check).
--   hit     P2 idle at the leg's distance: C, hs, F, F2, kind.        hitj   + P2 holds UP from the frame after C.
--   blocks  P2 holds BACK from the press frame (standing guard).     blockc P2 holds DOWN-BACK from the press frame.
--   blockj  the guarding leg again, P2 switching to UP the frame after C.
--   air     jump (neutral '8' or back '7'), button 5 frames after AIR_STATE is seen (Anakaris 8): R, act, attack end
--           (IS_ATTACKING clears), landing. Anakaris's neutral up is his float, not a jump: not measured.
local vsav   = require 'lua.game.vsav'
local Driver = require 'lua.run.phase-driver'

local SLUGS = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon',
  'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
local BUTTONS = { 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }
local FAR, PB, STEP = 176, 20, 4
local TICK, SPEED_MENU, SPEED_BYTE = 0x008E0C, 0xFF80A3, 0xFF8116
local FREE_PCS = { 0x026D54, 0x026D72, 0x026D8A }
local ONLY, LEGS = os.getenv('PROBE_ONLY'), os.getenv('PROBE_LEGS')
local E = io.stderr
local function say(s) E:write('fd| ' .. s .. '\n'); E:flush() end

local W = vsav.view()
local ROM = nb.mem.view('prog_data', 'uint8_t*')
local Rom = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-rom.lua')  -- data reads, donor mirror included
local B1, B2 = vsav.player_base(1), vsav.player_base(2)
local function u8(b, o) return nb.mem.u8(W, b - vsav.WORK_BASE + o) end
local function u16(b, o) return nb.mem.u16(W, b - vsav.WORK_BASE + o) end
local function u32(b, o) return nb.mem.u32(W, b - vsav.WORK_BASE + o) end
local function key(name, p) return assert(Driver.slug(name, p)) end

local held = {}
local function hold(keys)                       -- exactly `keys` held for the next frame, everything else released
  local want = {}
  for _, k in ipairs(keys) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end

local function snap()
  local a1 = u32(B1, 0x1C)
  return { s1 = u32(B1, 0x04), p = u16(B1, 0x126), a1 = a1, box = Rom.is_data_ptr(a1) and Rom.u8(a1 + 0x0A) or nil,
           f1 = u8(B1, 0x5C), air1 = u8(B1, 0x38), att = u8(B1, 0x105), x1 = vsav.field(W, B1, 'x_pos'),
           s2 = u32(B2, 0x04), f2 = u8(B2, 0x5C), t54 = u8(B2, 0x54), s59 = u8(B2, 0x59), c164 = u16(B2, 0x164),
           r140 = u8(B2, 0x140), x2 = vsav.field(W, B2, 'x_pos'), sp = nb.mem.u8(W, SPEED_BYTE - vsav.WORK_BASE) }
end
local function st1(s) return bit.band(bit.rshift(s, 16), 0xFF) end      -- +0x05
local function sub(s) return bit.band(bit.rshift(s, 8), 0xFF) end       -- +0x06
local function free(s) return st1(s) == 0 and sub(s) == 0 end

-- one leg. spec: slug, d (P2.x - P1.x before settling; nil = the fixture's), crouch (P1 holds DOWN throughout until
-- `up1`), press (frame), btn, p2 (function(fr, ev) -> P2 keys), up1 (attacker holds UP from the frame after S),
-- teleport, air (jump digit), limit, done(ev) (stop early once true)
local function leg(spec)
  hold({})
  local ok, err = nb.state.load(('fixtures/vsavj/vsavj_p1_%s.nbs'):format(spec.slug))
  if not ok then error('load ' .. spec.slug .. ': ' .. tostring(err)) end
  nb.mem.set_u8(W, SPEED_MENU - vsav.WORK_BASE, 0); nb.mem.set_u8(W, SPEED_BYTE - vsav.WORK_BASE, 0)
  hold({}); nb.step(2)
  local x1 = vsav.field(W, B1, 'x_pos')
  if spec.d then vsav.poke(W, B2, 'x_pos', x1 + spec.d) end
  local pre = spec.crouch and { key('down', 1) } or {}
  for _ = 1, 6 do hold(pre); nb.step(1) end                      -- settle: push boxes, facing, crouch
  local dist = vsav.field(W, B2, 'x_pos') - vsav.field(W, B1, 'x_pos')
  local rows, ev = {}, { tele = nil, S = nil }
  local fp = {}
  local hooks = {}
  hooks[#hooks + 1] = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W, SPEED_BYTE - vsav.WORK_BASE, 0)
    local s = snap(); rows[#rows + 1] = s
    local k = #rows
    if not ev.R and bit.band(s.p, 0x7700) ~= 0 then ev.R = k end
    if not ev.S then
      if (not spec.air and sub(s.s1) == 0x0A) or (spec.air and ev.R and s.att ~= 0) then ev.S = k end
    end
    if spec.teleport and ev.S and not ev.tele then
      vsav.poke(W, B2, 'x_pos', s.x1 + FAR); ev.tele = k
    end
    -- 176 pixels is not out of reach for every normal: from S on P2 cannot be hit either (INVULN_TIMER +0x147, tested at 0x018064)
    if spec.teleport and ev.S then nb.mem.set_u8(W, B2 - vsav.WORK_BASE + 0x147, 0x7F) end
    if not ev.C and st1(s.s2) == 2 then ev.C = k end
    if s.air1 ~= 0 and not ev.airborne then ev.airborne = k end
  end)
  for i, pc in ipairs(FREE_PCS) do
    hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, frame)
      local r = nb.dbg.regs(frame)
      local who = r and ((r.a[6] == B1) and 1 or ((r.a[6] == B2) and 2 or 0)) or -1
      fp[#fp + 1] = ('%d:%d:%X'):format(#rows, who, pc)
    end)
  end
  local frames, airframe = 0, nil
  for fr = 1, spec.limit do
    local p1, p2 = {}, {}
    if spec.crouch and not (spec.up1 and ev.S and #rows > ev.S) then p1[#p1 + 1] = key('down', 1) end
    if spec.air then
      if not ev.airborne and fr >= 3 then
        for _, k in ipairs(spec.air == '8' and { 'up' } or { 'up', 'left' }) do p1[#p1 + 1] = key(k, 1) end
      end
      if ev.airborne and not airframe then airframe = fr end
      if airframe and (fr == airframe + spec.after or fr == airframe + spec.after + 1) then p1[#p1 + 1] = key(spec.btn, 1) end
    elseif fr == spec.press or fr == spec.press + 1 then p1[#p1 + 1] = key(spec.btn, 1)
    elseif spec.press2 and (fr == spec.press2 or fr == spec.press2 + 1) then p1[#p1 + 1] = key(spec.btn, 1) end
    if spec.up1 and ev.S and #rows > ev.S then p1[#p1 + 1] = key('up', 1) end
    if spec.p2 then p2 = spec.p2(fr, ev) end
    for _, k in ipairs(p2) do p1[#p1 + 1] = k end
    hold(p1); nb.step(1); frames = fr
    if spec.done and spec.done(rows, ev) then
      ev.stop = ev.stop or fr + 3
    end
    if ev.stop and fr >= ev.stop then break end
  end
  for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
  hold({})
  -- REFEREE: one tick per drawn frame, the speed byte 0 at every snapshot
  if #rows ~= frames then error(('NOT NORMAL SPEED %s: %d ticks over %d frames'):format(spec.slug, #rows, frames)) end
  for k, s in ipairs(rows) do
    if s.sp ~= 0 then error(('NOT NORMAL SPEED %s: 0xFF8116 = 0x%02X at snapshot %d'):format(spec.slug, s.sp, k)) end
  end
  ev.dist, ev.fp = dist, fp
  return rows, ev
end

-- derived event ticks from one leg's rows (the TOOL computes every difference; this only finds the ticks)
local function events(rows, ev, spec)
  local o = { R = ev.R, S = ev.S, C = ev.C, tele = ev.tele, dist = ev.dist }
  if o.R then o.press = ('%04X'):format(rows[o.R].p) end
  local runs, last = {}, nil
  local from = o.R or 1
  for k = from, #rows do
    local b = rows[k].box
    if b and b ~= 0 then
      if last and last == k - 1 and runs[#runs][3] == b then runs[#runs][2] = k else runs[#runs + 1] = { k, k, b } end
      last = k
    end
    if spec.air and o.land and k > o.land then break end
    if spec.air and ev.airborne and k > ev.airborne and rows[k].air1 == 0 and not o.land then o.land = k end
  end
  local rs = {}
  for _, r in ipairs(runs) do rs[#rs + 1] = ('%d-%d:%02X'):format(r[1], r[2], r[3]) end
  o.act = #rs > 0 and table.concat(rs, ',') or nil
  if o.S then
    o.anim = ('%06X'):format(rows[o.S].a1)
    for k = o.S + 1, #rows do if free(rows[k].s1) then o.F = k; break end end
    for k = o.S + 1, #rows do if sub(rows[k].s1) == 6 and not spec.air then o.js = k; break end end
    for k = o.S + 1, #rows do if rows[k].att == 0 then o.attend = k; break end end
  end
  if o.C then
    o.t54 = ('%02X'):format(rows[o.C].t54)
    local hs, prev = {}, 0
    for k = o.C, #rows do
      local f = rows[k].f1
      if f > prev then hs[#hs + 1] = ('%d:%d/%d'):format(k, f, rows[k].f2) end
      prev = f
    end
    o.hs = table.concat(hs, ',')
    local kinds, pb = {}, 0
    for k = o.C + 1, #rows do
      local s = rows[k]
      if free(s.s2) then o.F2 = k; o.F2m1 = ('%08X'):format(rows[k - 1].s2); break end
      kinds[s.r140] = true
      if s.c164 > pb then pb = s.c164 end
    end
    local ks = {}
    for kk in pairs(kinds) do ks[#ks + 1] = ('%02X'):format(kk) end
    table.sort(ks); o.kind = table.concat(ks, '/'); o.pb = pb
    o.s59 = rows[math.min(#rows, o.C + 1)].s59
    for k = o.C + 1, #rows do if sub(rows[k].s2) == 6 then o.js2 = k; break end end
  end
  return o
end

local function v(x) return x == nil and '-' or tostring(x) end
local ORDER = { 'dist', 'press', 'R', 'S', 'anim', 'act', 'tele', 'F', 'js', 'attend', 'land', 'C', 't54', 'hs', 'kind',
                's59', 'pb', 'F2', 'F2m1', 'js2' }
local function line(tag, o, fp)
  local parts = {}
  for _, k in ipairs(ORDER) do if o[k] ~= nil then parts[#parts + 1] = k .. '=' .. v(o[k]) end end
  if fp and #fp > 0 then parts[#parts + 1] = 'freepc=' .. table.concat(fp, ',') end
  say(tag .. ' ' .. table.concat(parts, ' '))
end
-- run-length walk of the attacker's state word and box id, and the defender's state word, for the census
local function walk(rows, field)
  local out, last, from = {}, nil, 1
  for k = 1, #rows + 1 do
    local s = rows[k]
    local val = s and field(s)
    if val ~= last then
      if last then out[#out + 1] = ('%s@%d-%d'):format(last, from, k - 1) end
      last, from = val, k
    end
  end
  return table.concat(out, ' ')
end
local function w1(s) return ('%08X:%02X'):format(s.s1, s.box or 0xEE) end
local function w2(s) return ('%08X'):format(s.s2) end

local function anim_at(slug, btn, d, crouch)
  local rows, ev = leg({ slug = slug, btn = btn, d = d, crouch = crouch, press = crouch and 6 or 3, limit = 14,
                         done = function(_, e) return e.S ~= nil end })
  return ev.S and rows[ev.S].a1 or nil, ev.dist
end

local function stop_after(field) return function(rows, ev) return ev[field] ~= nil end end

local function ground(slug, btn, stance, variant, d)
  local crouch = stance == 'crouching'
  local press = crouch and 6 or 3
  local tag = ('%s %s %s %s'):format(slug, btn, stance, variant)
  local base = { slug = slug, btn = btn, d = d, crouch = crouch, press = press }
  local function with(t) local s = {}; for k, x in pairs(base) do s[k] = x end; for k, x in pairs(t) do s[k] = x end; return s end
  -- WHIFF (P2 teleported away on S)
  local spec = with({ teleport = true, limit = 160 })
  spec.done = function(rows, ev)
    if not ev.S then return false end
    for k = ev.S + 1, #rows do if free(rows[k].s1) then return true end end
    return false
  end
  local rows, ev = leg(spec)
  local o = events(rows, ev, spec)
  line('whiff ' .. tag, o, ev.fp)
  say('walk ' .. tag .. ' whiff p1 ' .. walk(rows, w1))
  -- WHIFF + UP: attacker actionability
  local sj = with({ teleport = true, up1 = true, limit = 160 })
  sj.done = function(rows, e) if not e.S then return false end for k = e.S + 1, #rows do if sub(rows[k].s1) == 6 then return true end end return false end
  local rj, ej = leg(sj)
  line('whiffj ' .. tag, events(rj, ej, sj))
  say('walk ' .. tag .. ' whiffj p1 ' .. walk(rj, w1))
  -- AGAIN: the same button pressed so that its edge is READ on tick F-1, then on tick F (the press frame -> read
  -- snapshot offset is taken from this leg's own R). accepted = that read snapshot already holds a new +0x06 = 0x0A
  -- start of the same animation (a normal starts on its read tick).
  if o.F and o.R then
    for _, dt in ipairs({ -1, 0, 1 }) do
      local sa = with({ teleport = true, limit = o.F + 30, press2 = o.F + dt - (o.R - press) })
      local ra, ea = leg(sa)
      local r2, s2
      for k = o.R + 2, #ra do if bit.band(ra[k].p, 0x7700) ~= 0 then r2 = k; break end end
      if r2 then
        for k = r2, math.min(#ra, r2 + 3) do
          local pa = ra[k - 1]
          if sub(ra[k].s1) == 0x0A and (sub(pa.s1) ~= 0x0A or ra[k].a1 < pa.a1 or ra[k].a1 > pa.a1 + 0x18) then s2 = k; break end
        end
      end
      say(('again %s target=F%+d F=%d R2=%s R2-F=%s S2=%s S2-F=%s states=%s'):format(tag, dt, o.F, v(r2),
          r2 and (r2 - o.F) or '-', v(s2), s2 and (s2 - o.F) or '-',
          r2 and ('%08X,%08X,%08X'):format(ra[r2].s1, ra[math.min(#ra, r2 + 1)].s1, ra[math.min(#ra, r2 + 2)].s1) or '-'))
    end
  end
  -- HIT (P2 idle) -- runs until the defender is free (a knockdown takes longer)
  local function both_free(rows, e)
    if not e.C then return false end
    local f1, f2 = false, false
    for k = (e.S or 1) + 1, #rows do if free(rows[k].s1) then f1 = true; break end end
    for k = e.C + 1, #rows do if free(rows[k].s2) then f2 = true; break end end
    return f1 and f2
  end
  local function attack_over(rows, e)       -- a leg with no contact: stop once the attacker is free
    if e.C then return both_free(rows, e) end
    if not e.S then return false end
    for k = e.S + 1, #rows do if free(rows[k].s1) then return true end end
    return false
  end
  local sh = with({ limit = 400, done = attack_over })
  local rh, eh = leg(sh)
  local oh = events(rh, eh, sh)
  line('hit ' .. tag, oh, eh.fp)
  if oh.C then say('walk ' .. tag .. ' hit p1 ' .. walk(rh, w1)); say('walk ' .. tag .. ' hit p2 ' .. walk(rh, w2)) end
  if oh.C and oh.t54 ~= 'FF' then
    local shj = with({ limit = 400, done = function(rows, e) if not e.C then return false end
                                                          for k = e.C + 1, #rows do if sub(rows[k].s2) == 6 then return true end end
                                                          return false end })
    shj.p2 = function(fr, e) if e.C then return { key('up', 2) } end return {} end
    local rhj, ehj = leg(shj)
    line('hitj ' .. tag, events(rhj, ehj, shj))
  end
  -- BLOCK: standing (back) and crouching (down-back), from the press frame; P2 is on the right, so back = right
  local guarded = nil
  for _, g in ipairs({ { 'blocks', { 'right' } }, { 'blockc', { 'down', 'right' } } }) do
    local sb = with({ limit = 400, done = attack_over })
    sb.p2 = function(fr) if fr >= press then local ks = {}; for _, n in ipairs(g[2]) do ks[#ks + 1] = key(n, 2) end; return ks end return {} end
    local rb, eb = leg(sb)
    local ob = events(rb, eb, sb)
    line(g[1] .. ' ' .. tag, ob)
    if ob.C and ob.t54 == 'FF' and not guarded then
      guarded = g
      say('walk ' .. tag .. ' ' .. g[1] .. ' p2 ' .. walk(rb, w2))
    end
  end
  if guarded then
    local sbj = with({ limit = 400, done = function(rows, e) if not e.C then return false end
                                                         for k = e.C + 1, #rows do if sub(rows[k].s2) == 6 then return true end end
                                                         return false end })
    sbj.p2 = function(fr, e)
      if e.C then return { key('up', 2) } end
      if fr >= press then local ks = {}; for _, n in ipairs(guarded[2]) do ks[#ks + 1] = key(n, 2) end; return ks end
      return {}
    end
    local rbj, ebj = leg(sbj)
    line('blockj ' .. tag .. ' guard=' .. guarded[1], events(rbj, ebj, sbj))
  end
end

local function air(slug, btn, digit)
  local after = slug == 'anakaris' and 20 or 5
  local tag = ('%s %s jumping %s'):format(slug, btn, digit == '8' and 'neutral' or 'back')
  local spec = { slug = slug, btn = btn, air = digit, after = after, limit = 160 }
  spec.done = function(rows, ev) return ev.airborne ~= nil and rows[#rows].air1 == 0 and #rows > ev.airborne + 2 end
  local rows, ev = leg(spec)
  local o = events(rows, ev, spec)
  o.airborne = ev.airborne
  line('air ' .. tag .. ' airborne=' .. v(ev.airborne), o)
  say('walk ' .. tag .. ' air p1 ' .. walk(rows, function(s) return ('%08X:%02X:%d:%06X'):format(s.s1, s.box or 0xEE, s.att ~= 0 and 1 or 0, s.a1) end))
end

nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs(SLUGS) do
      if not ONLY or ONLY == slug then
        leg({ slug = slug, btn = 'lp', press = 999, limit = 2 })
        local cid = vsav.field(W, B1, 'char')
        say(('char %s p1=0x%02X p2=0x%02X x1=%d x2=%d'):format(slug, cid, vsav.field(W, B2, 'char'),
            vsav.field(W, B1, 'x_pos'), vsav.field(W, B2, 'x_pos')))
        if LEGS ~= 'air' then
          for _, btn in ipairs(BUTTONS) do
            -- NEAR / FAR: the animation the move starts with at d 176 and at point blank
            local afar = anim_at(slug, btn, FAR, false)
            local apb, dpb = anim_at(slug, btn, PB, false)
            say(('nearfar %s %s far=%s pb=%s pb_dist=%s'):format(slug, btn, afar and ('%06X'):format(afar) or '-',
                apb and ('%06X'):format(apb) or '-', v(dpb)))
            if afar and apb and afar ~= apb then
              -- the closest distance that still plays the far animation
              local dfar = FAR
              for d = FAR - STEP, PB, -STEP do
                local a = anim_at(slug, btn, d, false)
                if a ~= afar then break end
                dfar = d
              end
              say(('farmin %s %s d=%d'):format(slug, btn, dfar))
              ground(slug, btn, 'standing', 'near', PB)
              ground(slug, btn, 'standing', 'far', dfar)
            else
              ground(slug, btn, 'standing', 'one', PB)
            end
            ground(slug, btn, 'crouching', 'one', PB)
          end
        end
        if LEGS ~= 'ground' then
          for _, btn in ipairs(BUTTONS) do
            if slug ~= 'anakaris' then air(slug, btn, '8') end
            air(slug, btn, '7')
          end
        end
      end
    end
    say('done')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe frame data')

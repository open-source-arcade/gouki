-- throw-range.lua -- HOW FAR EACH CHARACTER'S NORMAL THROWS REACH, and which throw-box id each one uses.
--
--   cd ~/dev/anita/nbneo-rr && timeout 3000 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/throw-range.lua 2>&1 | grep '^probe|'
--   PROBE_ONLY=<slug>; PROBE_BTN=hp|hk (default both); PROBE_DX=n runs one distance and prints the leg;
--   PROBE_CMD=1 sweeps the command throws instead (CMD below); PROBE_AIR=1 the air throws (air_leg).
--
-- [ROM] ROUTINE.THROW_TEST (0x029406) takes the throw's box id in d0, looks it up in the thrower's
-- PLAYER.MOVE_DATA_TABLE (entry = id * 32) and tests it against the opponent's push box (PLAYER.PUSH_BOX_TABLE,
-- id PLAYER.PUSH_BOX_ID) with ROUTINE.BOX_OVERLAP: the gap between the box centres must be <= the sum of the radii,
-- in x and in y. So the reach is a property of the PAIR, and of the throw.
-- Method: each character's knockdown fixture (P1 = that character, P2 = Morrigan), stood idle 60 frames, then the
-- two placed dx apart (P2.x = P1.x + dx, written every frame of the approach, nothing else touched) and
-- forward + HP (punch throw) or forward + HK (kick throw) pressed, forward held 2 frames first. Hooks: THROW_TEST's
-- entry (P1 only: the box id in d0) and its success exit THROW_TEST_ACCEPT. THREW = the success exit ran for P1.
-- The largest dx that throws is found by bisection between PROBE_LO and PROBE_HI, then checked: dx throws and dx+1
-- does not. The reported reach is the gap read INSIDE THROW_TEST (x positions at the test), not the written dx:
-- the thrower can walk forward on the held direction in between. NORMAL SPEED, frame-exact input.
local vsav = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local SLUGS = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon',
  'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
local ONLY, BTN, ONE_DX = os.getenv('PROBE_ONLY'), os.getenv('PROBE_BTN'), tonumber(os.getenv('PROBE_DX') or '')
local LO, HI = tonumber(os.getenv('PROBE_LO') or '20'), tonumber(os.getenv('PROBE_HI') or '260')
local IDLE = 60

local B1, B2, tr, tr2
local function W() return vsav.view() end
local function set16(b, o, v) nb.mem.set_u8(W(), b - vsav.WORK_BASE + o, math.floor(v / 256) % 256); nb.mem.set_u8(W(), b - vsav.WORK_BASE + o + 1, v % 256) end
local function u16(b, o) return nb.mem.u8(W(), b - vsav.WORK_BASE + o) * 256 + nb.mem.u8(W(), b - vsav.WORK_BASE + o + 1) end

local Fcache = {}
local function load(slug)
  assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(slug))); nb.wait(1); NS.apply()
  B1, B2 = vsav.player_base(1), vsav.player_base(2); tr = tr or Tour.new(1); tr2 = tr2 or Tour.new(2)
end
local function find_F(slug)
  if Fcache[slug] then return Fcache[slug] end
  load(slug); NS.mark()
  for f = 1, 300 do
    NS.step({})
    local ok, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); if ok and r ~= 'downed' then Fcache[slug] = f; return f end
  end
  error(slug .. ' never stood up')
end

-- COMMAND THROWS (PROBE_CMD=1): the special-move handlers that call THROW_TEST themselves, with the box id each
-- passes (read from the handler: tools/throw_reach.py COMMAND). The motion is entered as the meter-move probe
-- does -- digits PROBE_STEP frames each, the last with the button -- except a 360, whose ring (7 8 9 6 3 2 1 4,
-- one frame a step) is entered while still getting up so its up-directions cannot start a jump: press at F + at.
-- [ROM] each handler tests (+0x126|+0x128) & 6 (MP or HP) or & 0x60 (MK or HK) before the throw test, so the
-- light buttons never reach it: the cases press HP / HK.
local CMD = {
  { slug = 'bulleta',   motion = '6324', btn = 'hp', id = 49, name = 'Sentimental Typhoon' },
  { slug = 'demitri',   motion = '360',  btn = 'hp', id = 62, name = 'Negative Stolen', at = 1 },
  { slug = 'gallon',    motion = '6324', btn = 'hk', id = 51, name = 'Wild Circular' },
  { slug = 'zabel',     motion = '6324', btn = 'hp', id = 73, name = 'Skull Punish' },
  { slug = 'morrigan',  motion = '6324', btn = 'hp', id = 91, name = 'Vector Drain' },
  { slug = 'felicia',   motion = '6324', btn = 'hk', id = 44, name = 'Hell Cat' },
  { slug = 'bishamon',  motion = '360',  btn = 'hp', id = 43, name = 'Command Throw', at = 1 },
  { slug = 'aulbath',   motion = '6324', btn = 'hp', id = 44, name = 'Crystal Lancer' },
  { slug = 'aulbath',   motion = '6324', btn = 'hk', id = 41, name = "Gem's Anger" },
  { slug = 'qbee',      motion = '6324', btn = 'hp', id = 37, name = 'OM' },
  { slug = 'leilei',    motion = '6324', btn = 'hp', id = 50, name = 'Houtengeki' },
  { slug = 'jedah',     motion = '6324', btn = 'hk', id = 35, name = 'San Bassale' },
  -- the 720s test LATER in the move (0x02947E from 0x03554A / 0x047526, measured by tracing every throw entry),
  -- after the meter check has already spent the stock: two kicks + one stock, the ring entered while getting up
  { slug = 'victor',    motion = '720',  btn = 'lk', btn2 = 'mk', stocks = 1, id = 118, name = 'Gerdenheim 3', at = 1 },
  { slug = 'sasquatch', motion = '720',  btn = 'lk', btn2 = 'mk', stocks = 1, id = 40,  name = 'Big Sledge',   at = 1 },
}

local function schedule(spec, P)
  local s = {}
  if not spec.motion then                                        -- normal throw: forward 2 frames, forward + button
    s[P - 2] = tr:sticks('6'); s[P - 1] = tr:sticks('6')
    s[P] = tr:sticks('6'); s[P][#s[P] + 1] = tr.S[spec.btn]
  elseif spec.motion == '360' or spec.motion == '720' then
    local ring, seq = { '7', '8', '9', '6', '3', '2', '1', '4' }, {}
    for _ = 1, (spec.motion == '720' and 2 or 1) do for _, d in ipairs(ring) do seq[#seq + 1] = d end end
    for i, d in ipairs(seq) do s[P - (#seq - i + 1)] = tr:sticks(d) end
    s[P] = { tr.S[spec.btn], spec.btn2 and tr.S[spec.btn2] or nil }
  else
    local W = tonumber(os.getenv('PROBE_STEP') or '2')
    local m = spec.motion
    for i = 1, #m - 1 do local f0 = P - W * (#m - i); for j = 0, W - 1 do s[f0 + j] = tr:sticks(m:sub(i, i)) end end
    s[P] = tr:sticks(m:sub(#m, #m)); s[P][#s[P] + 1] = tr.S[spec.btn]
  end
  return s
end

-- one leg: returns threw(bool), ids (list of box ids THROW_TEST saw for P1), x1, x2 at the press, gap at the test.
-- With spec.id set, only a test of THAT box counts (a command-throw move may run other tests too).
local function leg(slug, dx, spec)
  local F = find_F(slug)
  load(slug)
  if spec.stocks then nb.mem.set_u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, spec.stocks) end
  local ids, acc, gap, last = {}, 0, nil, nil
  local function mine(fr) local r = nb.dbg.regs(fr); return r and r.a[6] % 0x1000000 == B1, r end
  -- the gap the TEST saw: both x positions read inside THROW_TEST's entry (the thrower may walk on the held
  -- forward between the write and the test, so the written dx is only nominal)
  local h1 = nb.dbg.on_exec(ROUTINE.THROW_TEST, function(pc, fr) local m, r = mine(fr)
    if m then
      last = r.d[0] % 256; ids[#ids + 1] = last
      if not spec.id or last == spec.id then gap = gap or (u16(B2, PLAYER.X_POS) - u16(B1, PLAYER.X_POS)) end
    end end)
  local h2 = nb.dbg.on_exec(ROUTINE.THROW_TEST_ACCEPT, function(pc, fr)
    if mine(fr) and (not spec.id or last == spec.id) then acc = acc + 1 end end)
  local P = F + (spec.at or IDLE)
  local s = schedule(spec, P)
  NS.mark()
  local x1, x2
  for f = 1, P + 20 do
    -- hold the gap from P-4 until the test has run (a 720 tests some frames into the move, after moving)
    if f >= P - 4 and (f <= P or (spec.id and not gap and f <= P + 30)) then x1 = u16(B1, PLAYER.X_POS); x2 = x1 + dx; set16(B2, PLAYER.X_POS, x2) end
    NS.step(s[f] or {})
  end
  NS.check(P + 20, slug .. ' dx ' .. dx)
  nb.dbg.off_exec(h1); nb.dbg.off_exec(h2)
  return acc > 0, ids, x1, x2, gap
end

local function idstr(ids) local s = {} local seen = {} for _, i in ipairs(ids) do if not seen[i] then seen[i] = true; s[#s + 1] = tostring(i) end end return table.concat(s, ',') end

-- AIR THROWS (PROBE_AIR=1): ROUTINE.AIR_THROW_TEST (0x0294D8) wants the DEFENDER airborne (+0x38) in state
-- 0x0200 and not protected, then runs the same box test as a ground throw (0x02943E -> BOX_OVERLAP) and the same
-- grab. Both players jump straight up together (8 held two frames, P2 driven too); in the air P2 is held at P1's
-- height and dx away, every frame until the test has run; P1 presses forward + the button AIR_AT frames after
-- take-off, forward held 2 frames first. Only P1's calls of AIR_THROW_TEST count.
local AIR_AT = tonumber(os.getenv('PROBE_AIR_AT') or '12')
local function air_leg(slug, dx, spec)
  local F = find_F(slug)
  load(slug)
  local ids, acc, gap, inside = {}, 0, nil, false
  local function mine(fr) local r = nb.dbg.regs(fr); return r and r.a[6] % 0x1000000 == B1, r end
  local h1 = nb.dbg.on_exec(ROUTINE.AIR_THROW_TEST, function(pc, fr) local m, r = mine(fr)
    if m then ids[#ids + 1] = r.d[0] % 256; inside = true
      gap = gap or { x = u16(B2, PLAYER.X_POS) - u16(B1, PLAYER.X_POS), y = u16(B2, PLAYER.Y_POS) - u16(B1, PLAYER.Y_POS),
                     air = nb.mem.u8(W(), B2 - vsav.WORK_BASE + PLAYER.AIR_STATE),
                     pid = nb.mem.u8(W(), B2 - vsav.WORK_BASE + PLAYER.PUSH_BOX_ID) } end end)
  local h2 = nb.dbg.on_exec(ROUTINE.THROW_TEST_ACCEPT, function(pc, fr) if inside and mine(fr) then acc = acc + 1 end end)
  local J = F + IDLE
  local P = J + AIR_AT
  NS.mark()
  for f = 1, P + 20 do
    if f > J + 2 and f <= P + 10 and not gap then
      local x1, y1 = u16(B1, PLAYER.X_POS), u16(B1, PLAYER.Y_POS)
      set16(B2, PLAYER.X_POS, x1 + dx); set16(B2, PLAYER.Y_POS, y1)
    end
    local keys = {}
    if f == J or f == J + 1 then keys = { tr.S.up, tr2.S.up } end
    if f == P - 2 or f == P - 1 then keys = tr:sticks('6') end
    if f == P then keys = tr:sticks('6'); keys[#keys + 1] = tr.S[spec.btn] end
    NS.step(keys)
    if os.getenv('PROBE_SHOW') and f >= J and f <= P + 2 then
      local function st(b) local o = b - vsav.WORK_BASE; local m = W()
        return ('%02X%02X%02X%02X air %d y %d'):format(nb.mem.u8(m, o + 4), nb.mem.u8(m, o + 5), nb.mem.u8(m, o + 6), nb.mem.u8(m, o + 7),
          nb.mem.u8(m, o + PLAYER.AIR_STATE), u16(b, PLAYER.Y_POS)) end
      say(('  f%+d  P1 %s | P2 %s'):format(f - P, st(B1), st(B2)))
    end
  end
  NS.check(P + 20, slug .. ' air dx ' .. dx)
  nb.dbg.off_exec(h1); nb.dbg.off_exec(h2)
  return acc > 0, ids, nil, nil, gap and gap.x, gap
end

local function sweep(slug, label, spec)
  local leg = spec.air and air_leg or leg
  if ONE_DX then
    local t, ids, x1, x2, g, g2 = leg(slug, ONE_DX, spec)
    say(('%-9s %s dx %d (x1 %s x2 %s; gap at the test %s%s): %s  ids %s'):format(slug, label, ONE_DX, tostring(x1), tostring(x2), tostring(g),
          g2 and (' y %d, defender airborne %d, defender push box %d'):format(g2.y, g2.air, g2.pid) or '', t and 'THREW' or 'no throw', idstr(ids)))
    return
  end
  local tl, idl = leg(slug, LO, spec)
  local th = leg(slug, HI, spec)
  if not tl then
    say(('%-9s %s no throw at dx %d (ids %s) -- no verdict: no such throw, OR dx %d is below its MINIMUM range (raise PROBE_LO)'):format(slug, label, LO, idstr(idl), LO))
  elseif th then
    say(('%-9s %s still throws at dx %d -- raise PROBE_HI'):format(slug, label, HI))
  else
    local lo, hi = LO, HI            -- lo throws, hi does not
    while hi - lo > 1 do
      local mid = math.floor((lo + hi) / 2)
      if leg(slug, mid, spec) then lo = mid else hi = mid end
    end
    local t1, ids1, _, _, g1 = leg(slug, lo, spec)
    local t2, ids2, _, _, g2 = leg(slug, lo + 1, spec)
    local _, _, _, _, _, G = leg(slug, lo, spec)
    say(('%-9s %s max gap AT THE TEST %s (next leg: gap %s, %s)  written dx %d  box ids %s / %s%s')
          :format(slug, label, tostring(g1), tostring(g2), t2 and 'THROWS' or 'no throw', lo, idstr(ids1), idstr(ids2),
                  G and ('  y gap %d, defender push box %d'):format(G.y, G.pid) or ''))
    if not t1 then say('          re-check FAILED: written dx ' .. lo .. ' did not throw the second time') end
  end
end

nb.task(function()
  local ok, err = pcall(function()
    if os.getenv('PROBE_CMD') == '1' then
      for _, c in ipairs(CMD) do
        if not ONLY or ONLY == c.slug then sweep(c.slug, ('%s %s+%s box %d'):format(c.name, c.motion, c.btn, c.id), c) end
      end
    else
      for _, slug in ipairs(SLUGS) do
        if not ONLY or ONLY == slug then
          for _, btn in ipairs(BTN and { BTN } or { 'hp', 'hk' }) do
            sweep(slug, (os.getenv('PROBE_AIR') == '1' and 'air ' or '') .. btn, { btn = btn, air = os.getenv('PROBE_AIR') == '1' })
          end
        end
      end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'throw range')

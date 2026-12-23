-- pursuit-latch.lua -- IS "THIS PLAYER MAY STILL PURSUE" THE ATTACKER'S +0x18A BEING ZERO?
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && timeout 900 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch>/nbneo.conf \
--     --script ~/dev/gouki/probes/nbneo/pursuit-latch.lua 2>&1 | grep '^pl|'
--
-- [ROM] the pursuit check `0x027ACC` (a6 = attacker, a4 = downed defender) begins `tst.b $18A(a6) / bne refuse`;
-- `0x027AD4` is the instruction after that test (reached only when +0x18A == 0); `0x027B32` writes +0x18A := 0xFF on
-- an accepted pursuit; `0x02253C` counts it down (wiki "Knockdown -- What Each Player Can Do", pursuit section).
-- This counts, per game tick, for each player: did the check run (ACC), did it pass the +0x18A test (AD4), was the
-- pursuit accepted (B32), and the player's +0x18A at the tick top. The claim under test: the check is refused at the
-- +0x18A test on exactly the ticks the attacker's +0x18A is non-zero.
--
-- Fixture fixtures/vsavj/vsavj_kd_<slug>_air.nbs (PROBE_SLUG, default morrigan): the knockdown still in the air.
-- Normal speed forced (gouki rule; normal-speed.lua). Input by nb.hold + nb.step(1), frame-exact.
-- Legs: none (no input); early (the attacker holds UP and taps LP every other tick from tick PROBE_FROM, default 1);
-- the attacker is the player whose check gets furthest on the `none` leg (both players run it every tick).
local vsav   = require 'lua.game.vsav'
local Driver = require 'lua.run.phase-driver'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local SLUG = os.getenv('PROBE_SLUG') or 'morrigan'
local TICKS = tonumber(os.getenv('PROBE_TICKS') or '240')
local FROM = tonumber(os.getenv('PROBE_FROM') or '1')
local SABOTAGE = os.getenv('PROBE_SABOTAGE') == 'field'   -- read +0x18B instead: the agreement must break
local FIELD = SABOTAGE and 0x18B or 0x18A
local TICK = 0x008E0C
-- the check's conditions, in order: each PC is reached only if every earlier condition passed [ROM 0x027ACC..]
local STEPS = { 0x027ACC, 0x027AD4, 0x027AEA, 0x027AF4, 0x027AFE, 0x027B06, 0x027B0E, 0x027B14, 0x027B1C, 0x027B2A,
  0x027B32 }
local E = io.stderr
local function say(s) E:write('pl| ' .. s .. '\n'); E:flush() end

local B = { vsav.player_base(1), vsav.player_base(2) }
local function W() return vsav.view() end
local function u8(p, o) return nb.mem.u8(W(), B[p] - vsav.WORK_BASE + o) end
local function who(frame)
  local r = nb.dbg.regs(frame); if not r then return 0 end
  return (r.a[6] == B[1]) and 1 or ((r.a[6] == B[2]) and 2 or 0)
end

local held = {}
local function hold(keys)
  local want = {}
  for _, k in ipairs(keys) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end

local function leg(name, attacker)
  assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_air.nbs'):format(SLUG)))
  hold({}); NS.apply()
  local rows, cur = {}, nil
  local hooks = {}
  hooks[#hooks + 1] = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W(), 0xFF8116 - vsav.WORK_BASE, 0)
    cur = { f = { u8(1, FIELD), u8(2, FIELD) }, acc = { 0, 0 }, ad4 = { 0, 0 }, b32 = { 0, 0 }, far = { 0, 0 },
            in123 = { u8(1, 0x123), u8(2, 0x123) }, kd1a7 = { u8(1, 0x1A7), u8(2, 0x1A7) } }
    rows[#rows + 1] = cur
  end)
  -- 0x0260A6 `move.b d0,$18A(a4)` (d0 = 0): the reset block that clears the OPPONENT's +0x18A [ROM]
  local clears = {}
  hooks[#hooks + 1] = nb.dbg.on_exec(0x0260A6, function(_, frame)
    clears[#clears + 1] = ('%d:a6=P%d'):format(#rows, who(frame))
  end)
  for pc, k in pairs({ [0x027ACC] = 'acc', [0x027AD4] = 'ad4', [0x027B32] = 'b32' }) do
    hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, frame)
      local p = who(frame); if cur and p > 0 then cur[k][p] = cur[k][p] + 1 end
    end)
  end
  -- how far into the check each player got this tick (the conditions in ROM order; wiki pursuit section)
  for i, pc in ipairs(STEPS) do
    hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, frame)
      local p = who(frame); if cur and p > 0 and i > cur.far[p] then cur.far[p] = i end
    end)
  end
  for t = 1, TICKS do
    local keys = {}
    if attacker and name == 'early' and t >= FROM then
      keys[#keys + 1] = assert(Driver.slug('up', attacker))
      if (t - FROM) % 2 == 0 then keys[#keys + 1] = assert(Driver.slug('lp', attacker)) end
    end
    hold(keys); nb.step(1)
  end
  hold({})
  for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
  say(('clears leg=%s 0x0260A6 at tick:%s'):format(name, #clears > 0 and table.concat(clears, ' ') or ' none'))
  -- verdict per player: on every tick the check ran, refused-at-the-test <=> field non-zero
  local runs, agree, accepts, nonzero = { 0, 0 }, { 0, 0 }, { 0, 0 }, { 0, 0 }
  local first_acc = {}
  for i, r in ipairs(rows) do
    for p = 1, 2 do
      if r.f[p] ~= 0 then nonzero[p] = nonzero[p] + 1 end
      if r.b32[p] > 0 then accepts[p] = accepts[p] + 1; first_acc[p] = first_acc[p] or i end
      if r.acc[p] > 0 then
        runs[p] = runs[p] + 1
        local refused_at_test = r.ad4[p] == 0
        if refused_at_test == (r.f[p] ~= 0) then agree[p] = agree[p] + 1 end
      end
    end
  end
  for p = 1, 2 do
    say(('leg=%s player=%d field=0x%03X ticks=%d check_ran=%d agree=%d/%d accepts=%d first_accept_tick=%s field_nonzero_ticks=%d')
      :format(name, p, FIELD, #rows, runs[p], agree[p], runs[p], accepts[p], tostring(first_acc[p]), nonzero[p]))
  end
  for p = 1, 2 do
    local h = {}
    for _, r in ipairs(rows) do h[r.far[p]] = (h[r.far[p]] or 0) + 1 end
    local s = {}
    for i = 0, #STEPS do if h[i] then s[#s + 1] = ('%s=%d'):format(i == 0 and 'none' or ('%06X'):format(STEPS[i]), h[i]) end end
    say(('furthest leg=%s player=%d %s'):format(name, p, table.concat(s, ' ')))
  end
  if os.getenv('PROBE_DUMP') then
    for i, r in ipairs(rows) do
      if i % 4 == 1 then say(('dump leg=%s t=%d far=%d/%d in123=%02X/%02X 1a7=%02X/%02X'):format(name, i, r.far[1], r.far[2],
        r.in123[1], r.in123[2], r.kd1a7[1], r.kd1a7[2])) end
    end
  end
  -- the field's trajectory around the first accept, for the record
  for p = 1, 2 do
    if first_acc[p] then
      local s = {}
      for i = first_acc[p] - 2, math.min(#rows, first_acc[p] + 6) do
        if rows[i] then s[#s + 1] = ('%d:%02X%s'):format(i, rows[i].f[p], rows[i].acc[p] > 0 and (rows[i].ad4[p] > 0 and '+' or 'x') or '') end
      end
      say(('trace leg=%s player=%d %s'):format(name, p, table.concat(s, ' ')))
      local last
      for i = first_acc[p] + 1, #rows do if rows[i].f[p] ~= 0 then last = i end end
      local e = {}
      for i = (last or first_acc[p]) - 2, math.min(#rows, (last or first_acc[p]) + 3) do
        if rows[i] then e[#e + 1] = ('%d:%02X%s'):format(i, rows[i].f[p], rows[i].acc[p] > 0 and (rows[i].ad4[p] > 0 and '+' or 'x') or '.') end
      end
      say(('trace-end leg=%s player=%d last_nonzero=%s %s'):format(name, p, tostring(last), table.concat(e, ' ')))
    end
  end
  local best = { 0, 0 }
  for _, r in ipairs(rows) do for p = 1, 2 do if r.far[p] > best[p] then best[p] = r.far[p] end end end
  return runs, best
end

nb.task(function()
  local ok, err = pcall(function()
    local runs, best = leg('none', nil)
    -- the attacker is the player whose check gets furthest with no input: the defender's own check fails at the
    -- downed-opponent conditions (its opponent is standing). [MEASURED: the run count does NOT tell them apart --
    -- the check runs every tick for both players.]
    local attacker = (best[1] >= best[2]) and 1 or 2
    if best[attacker] == 0 then error('the pursuit check never ran on the none leg') end
    say(('attacker=%d (furthest into the check: %d vs %d)'):format(attacker, best[1], best[2]))
    leg('early', attacker)
  end)
  if not ok then say('ERROR ' .. tostring(err)) end
  say('done'); nb.emu.quit(0)   -- nb.quit() does not exit nbneo (found by probes/nbneo/getup-length.lua)
end)

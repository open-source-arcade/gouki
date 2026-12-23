-- meter-costs-live.lua -- DOES EACH MOVE SPEND WHAT gouki's DECODE SAYS? (games/vsav/meter-costs.json, tools/meter_costs.py)
--
--   cd ~/dev/anita/nbneo-rr && timeout 3000 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/meter-costs-live.lua 2>&1 | grep '^probe|'
--   PROBE_ONLY=<slug>   PROBE_NAME=<substring of the move name>
--
-- [ROM] tools/meter_costs.py decodes, per attempt-block handler, the stocks its normal input spends (`cost`) and,
-- when it has one, its ES version's (`es`). Here a sample is driven from each character's knockdown fixture at
-- NORMAL SPEED (normal-speed.lua; NS.check fails the run otherwise), frame-exact, with METER_STOCKS (+0x109) set:
--   AT    normal input, stocks = cost        -- expected: the move comes out, `cost` spent
--   SHORT normal input, stocks = cost - 1    -- (cost > 0) expected: it does not come out, nothing spent
--   MANY  normal input, stocks = 3           -- expected: exactly `cost` spent (the cost is a number, not "all")
--   TWO   two buttons of the family, 3 stocks -- (single-button moves) expected: `es` spent and sub-state 0x10, or
--                                               nothing spent when the decode says the move has no ES version
-- "comes out" = the handler's entry ran AND the player then entered sub-state 0x0E / 0x10 / 0x12 with +0x106 equal
-- to the move id the handler writes (`mid`) -- a refusal that falls through to a lower row writes another id.
-- Stocks are read at the press frame P and at P + 60; the gauge word +0x10A is printed so an overflow into a new
-- stock (which would ADD one) would be visible.
local vsav  = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour  = require 'lua.run.tour'
local DIR = os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo'
local NS = dofile(DIR .. '/normal-speed.lua')
local N = dofile(DIR .. '/vsav-names.lua')
local PLAYER, SUB_STATE = N.PLAYER, N.SUB_STATE
local ONLY, NAME = os.getenv('PROBE_ONLY'), os.getenv('PROBE_NAME')
local AT = 6
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

-- cost / es / mid from games/vsav/meter-costs.json and the handler's `move.b #mid,(0x106,a6)` [ROM]
-- motion: digits (a 'split' 22 takes its button a tick after the last down), or a space-separated SEQUENCE of
-- tokens (digits, button names, START, LK+MK) one per 2 frames, the last at P.
local CASES = {
  { slug = 'morrigan', name = 'Soul Fist',          motion = '236',   btn = 'P',  handler = 0x039920, mid = 0x04, cost = 0, es = 1 },
  { slug = 'demitri',  name = 'Midnight Bliss',     motion = '263',   btn = 'PP', handler = 0x0300C4, mid = 0x10, cost = 1 },
  { slug = 'demitri',  name = 'Midnight Pleasure',  seq = 'LP MP 6 MK MK',        handler = 0x030106, mid = 0x14, cost = 2 },
  { slug = 'aulbath',  name = 'Direct Scissors',    motion = '22',    btn = 'PP', handler = 0x044DBE, mid = 0x0C, cost = 3, split = true },
  -- Decoration's sequence CONTAINS Salvation's (HK MP 2 MK HP, row 2, 2 stocks, id 0x14), and both complete on the
  -- last HP: one token per 2 frames, Salvation comes out [MEASURED 2026-10-05]. gap = 12 frames per token keeps every
  -- Decoration step inside the 14-19-tick window (0x02A55A) while Salvation's MP -> 2 (24 frames) times out.
  { slug = 'anakaris', name = 'Pharaoh Decoration', seq = 'HK MP LK 2 LP MK HP',  handler = 0x03BAD6, mid = 0x1C, cost = 3, gap = 12, at = 80 },
  { slug = 'anakaris', name = 'Decoration, fast',   seq = 'HK MP LK 2 LP MK HP',  handler = 0x03BA9A, mid = 0x14, cost = 2, shadow = true },
  { slug = 'qbee',     name = 'QJ',                 motion = '623',   btn = 'PP', handler = 0x049308, mid = 0x0A, cost = 1 },
  { slug = 'qbee',     name = '+B',                 motion = '4123',  btn = 'KK', handler = 0x049330, mid = 0x0C, cost = 1 },
  { slug = 'qbee',     name = 'SxP',                seq = 'LK LK LK LK LK', seq2 = 'LK+MK LK+MK LK+MK LK+MK LK+MK',
                                                                                  handler = 0x049280, mid = 0x02, cost = 0 },
  { slug = 'qbee',     name = 'Taunt',              seq = 'START',                handler = 0x049360, mid = 0x0E, cost = 0 },
  { slug = 'zabel',    name = 'Hell Gate',          motion = '4123',  btn = 'K',  handler = 0x036A50, mid = 0x0C, cost = 0 },
  { slug = 'victor',   name = 'Mega Shock',         motion = '236',   btn = 'K',  handler = 0x034538, mid = 0x0A, cost = 0 },
  { slug = 'jedah',    name = 'San Bassale',        motion = '6324',  btn = 'K',  handler = 0x050D46, mid = 0x10, cost = 0 },
  { slug = 'morrigan', name = 'Valkyrie Turn',      motion = '63214', btn = 'K',  handler = 0x0399D2, mid = 0x0C, cost = 1 },
  { slug = 'sasquatch',name = 'Big Banana',         seq = '4 1 2 3 6 START',      handler = 0x046D64, mid = 0x02, cost = 1 },
}

local B1, tr
local function u8(o) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + o) end
local function u16(o) return nb.mem.u16(vsav.view(), B1 - vsav.WORK_BASE + o) end
local function load(fx, stocks)
  assert(nb.state.load(fx)); nb.wait(1); NS.apply()
  B1 = vsav.player_base(1); tr = tr or Tour.new(1)
  if stocks then nb.mem.set_u8(vsav.view(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, stocks) end
end
local function find_F(fx)
  load(fx)
  for f = 1, 300 do NS.step({}); local ok, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); if ok and r ~= 'downed' then return f end end
end
local function with(a, b) local t = {} for _, v in ipairs(a) do t[#t + 1] = v end for _, v in ipairs(b) do t[#t + 1] = v end return t end
local function keys(tok)
  local t = {}
  for k in tok:gmatch('[^+]+') do
    if k:match('^%d$') then t = with(t, tr:sticks(k)) elseif k == 'START' then t[#t + 1] = 'p1 start' else t[#t + 1] = tr.S[k:lower()] end
  end
  return t
end
local function buttons(fam, n)
  local P, K = { tr.S.lp, tr.S.mp }, { tr.S.lk, tr.S.mk }
  local b = fam == 'P' and P or K
  return n == 2 and b or { b[1] }
end

local function schedule(C, P, two)
  local s = {}
  local seq = C.seq and ((two and C.seq2) or C.seq)
  if seq then
    local toks = {}
    for t in seq:gmatch('%S+') do toks[#toks + 1] = t end
    local G = C.gap or 2                                                    -- one token per G frames (a free frame after each)
    for i, t in ipairs(toks) do s[P - G * (#toks - i)] = keys(t) end
    return s
  end
  local fam, n = C.btn:sub(1, 1), #C.btn
  local b = buttons(fam, two and 2 or n)
  local ds, W = {}, 2
  for i = 1, #C.motion do local d = C.motion:sub(i, i); if ds[#ds] == d then ds[#ds + 1] = '5' end; ds[#ds + 1] = d end
  local Ef = C.split and P - W or P
  for i = 1, #ds - 1 do local f0 = Ef - W * (#ds - i); local k = ds[i] == '5' and {} or tr:sticks(ds[i]); for j = 0, W - 1 do s[f0 + j] = k end end
  if C.split then for j = 0, W - 1 do s[Ef + j] = tr:sticks(ds[#ds]) end; s[P] = b
  else s[P] = with(tr:sticks(ds[#ds]), b) end
  return s
end

-- -> table: ran (handler entries), out (came out as this move), sub, spent, gauge before/after
local function leg(C, fx, F, stocks, two)
  load(fx, stocks)
  local hh = nb.dbg.on_exec(C.handler, function() end); local h0 = nb.dbg.hits(hh)
  local P = F + (C.at or AT)
  local s = schedule(C, P, two)
  NS.mark()
  local LAST = P + 60
  local g0, sub, mid, at0
  for f = 1, LAST do
    if f == P then at0 = u8(PLAYER.METER_STOCKS); g0 = u16(0x10A) end
    NS.step(s[f] or {})
    local v = u8(PLAYER.SUB_STATE)
    if f >= P - 12 and not sub and (v == SUB_STATE.SPECIAL or v == SUB_STATE.ES_SPECIAL or v == SUB_STATE.METER_MOVE) then
      sub, mid = v, u8(PLAYER.MOVE_ID)
    end
  end
  NS.check(LAST, C.slug .. ' ' .. C.name)
  local r = { ran = nb.dbg.hits(hh) - h0, sub = sub, mid = mid, spent = stocks - u8(PLAYER.METER_STOCKS),
              at0 = at0, g0 = g0, g1 = u16(0x10A) }
  r.out = r.ran > 0 and sub ~= nil and mid == C.mid
  nb.dbg.off_exec(hh)
  return r
end

local function fmt(tag, S, r)
  return ('%s[S=%d ran=%d %s sub=%s id=%s spent=%d gauge %04X->%04X]'):format(tag, S, r.ran, r.out and 'OUT' or 'no',
    r.sub and ('%02X'):format(r.sub) or '--', r.mid and ('%02X'):format(r.mid) or '--', r.spent, r.g0 or 0, r.g1)
end

nb.task(function()
  local ok, err = pcall(function()
    local Fs, pass, n, nov = {}, 0, 0, 0
    for _, C in ipairs(CASES) do
      if (not ONLY or ONLY == C.slug) and (not NAME or C.name:find(NAME, 1, true)) then
        local fx = ('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(C.slug)
        Fs[C.slug] = Fs[C.slug] or find_F(fx)
        local F = Fs[C.slug]
        local out, good, noin = {}, true, false
        local a = leg(C, fx, F, C.cost, false)
        out[#out + 1] = fmt('AT', C.cost, a)
        if a.ran == 0 then noin = true end
        -- the handler ran but refused at every stock count for a reason of its own (range, state): no verdict on cost
        if a.ran > 0 and not a.out and a.spent == 0 and C.cost == 0 then noin = true end
        good = good and a.out and a.spent == C.cost
        if C.cost > 0 then
          local b = leg(C, fx, F, C.cost - 1, false)
          out[#out + 1] = fmt('SHORT', C.cost - 1, b)
          if b.ran == 0 then noin = true end
          good = good and not b.out and b.spent == 0
        end
        local m = leg(C, fx, F, 3, false)
        out[#out + 1] = fmt('MANY', 3, m)
        good = good and m.out and m.spent == C.cost
        if (C.btn and #C.btn == 1) or C.seq2 then
          local t = leg(C, fx, F, 3, true)
          out[#out + 1] = fmt('TWO', 3, t)
          if C.es then good = good and t.out and t.spent == C.es and t.sub == SUB_STATE.ES_SPECIAL
          else good = good and t.out and t.spent == C.cost end             -- no ES version: two buttons cost the same
        end
        n = n + 1
        if good then pass = pass + 1 elseif noin then nov = nov + 1 end
        say(('%-9s %-18s cost %d es %s  %s  %s'):format(C.slug, C.name, C.cost, C.es or '-', table.concat(out, ' '),
          good and (C.shadow and 'as decoded -- the input came out as Pharaoh Salvation (row 2)' or 'as decoded')
          or (noin and 'NO VERDICT (handler never ran, or refused for a non-meter reason at every stock count)' or 'DIFFERS')))
      end
    end
    say(('SUMMARY %d of %d as decoded, %d no verdict'):format(pass, n, nov))
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'meter costs live')

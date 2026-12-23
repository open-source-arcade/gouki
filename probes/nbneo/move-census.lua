-- move-census.lua -- WHICH MOVES CALL WHICH THROW ROUTINES: perform every special/super, hook every throw entry.
--
--   cd ~/dev/anita/nbneo-rr && timeout 5400 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/move-census.lua 2>&1 | grep '^probe|'
--   PROBE_ONLY=<slug>; PROBE_GAP=n (default 40)
--
-- WHY. Thirteen throw entry points sit at 0x029406..0x029738; for six of them (the hitstun grabs and the
-- "another object" tests) the calling MOVES were not known, and guessing the owner from code-address ranges has
-- misattributed twice. So: measure. Each case (move-census-cases.lua, generated from the ROM-generated move lists)
-- is performed from the character's knockdown fixture at normal speed, 3 meter stocks poked, P2 (Morrigan, idle)
-- placed PROBE_GAP px away at the press. Every throw entry is hooked; a call counts for the case if its a6 is P1, or
-- an object OWNED by P1 (word at the object's +0x30 == P1's base -- how the swallow code finds Anakaris). The move's
-- own handler is hooked too: `ran` says the input was recognised.
local vsav = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local CASES = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/move-census-cases.lua')
local PLAYER = N.PLAYER
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local ONLY, GAP = os.getenv('PROBE_ONLY'), tonumber(os.getenv('PROBE_GAP') or '40')
local OWNER = 0x30                                  -- an object's owner (word): 0x01AABA reads it to find Anakaris
local ENTRIES = {                                    -- wiki "Throw Range": the throw routine family
  [0x029406] = 'test', [0x02947E] = 'test+grab', [0x0294D8] = 'air', [0x02950A] = 'air(no-air-check)',
  [0x029510] = 'hitstun-grab-a', [0x029540] = 'hitstun-grab-b', [0x02957C] = 'hitstun-grab-c', [0x0295BE] = 'hitstun-grab-d',
  [0x0295F8] = 'object-test-a', [0x029664] = 'object-test-b',
  [0x02968C] = 'hit+release', [0x029738] = 'hit', [0x02971E] = 'release',
}

local B1, B2, tr
local function W() return vsav.view() end
local function u16(b, o) return nb.mem.u8(W(), b - vsav.WORK_BASE + o) * 256 + nb.mem.u8(W(), b - vsav.WORK_BASE + o + 1) end
local function set16(b, o, v) nb.mem.set_u8(W(), b - vsav.WORK_BASE + o, math.floor(v / 256) % 256); nb.mem.set_u8(W(), b - vsav.WORK_BASE + o + 1, v % 256) end
local function load(fx)
  assert(nb.state.load(fx)); nb.wait(1); NS.apply()
  B1, B2 = vsav.player_base(1), vsav.player_base(2); tr = tr or Tour.new(1)
  nb.mem.set_u8(W(), B1 - vsav.WORK_BASE + PLAYER.METER_STOCKS, 3)
end
local function cat(a, b) local t = {} for _, v in ipairs(a or {}) do t[#t + 1] = v end for _, v in ipairs(b or {}) do t[#t + 1] = v end return t end
local BTN = { P = { 'hp' }, K = { 'hk' }, PP = { 'lp', 'mp' }, KK = { 'lk', 'mk' }, KKK = { 'lk', 'mk', 'hk' } }
local function buttons(code) local t = {} for _, b in ipairs(BTN[code] or {}) do t[#t + 1] = tr.S[b] end return t end

-- returns schedule, press frame offset from F
local function schedule(C, F)
  local s = {}
  if C.kind == 'charge' then
    local P = F + 70
    for f = 1, P - 1 do s[f] = tr:sticks(C.hold) end
    s[P] = cat(tr:sticks(C.rel), buttons(C.btn)); return s, P
  elseif C.kind == 'ring' then
    local P = F + 1
    local ring, seq = { '7', '8', '9', '6', '3', '2', '1', '4' }, {}
    for _ = 1, C.laps do for _, d in ipairs(ring) do seq[#seq + 1] = d end end
    for i, d in ipairs(seq) do s[P - (#seq - i + 1)] = tr:sticks(d) end
    s[P] = buttons(C.btn); return s, P
  elseif C.kind == 'seq' then
    local P = F + 20
    local toks = {} for t in C.seq:gmatch('%S+') do toks[#toks + 1] = t end
    for i, t in ipairs(toks) do
      local f0 = P - 2 * (#toks - i)
      s[f0] = t:match('^%d$') and tr:sticks(t) or { tr.S[t:lower()] }
    end
    return s, P
  else                                               -- motion / split: each digit 2 frames
    local P = F + 20
    local seq = {}
    for i = 1, #C.motion do local d = C.motion:sub(i, i); if seq[#seq] == d then seq[#seq + 1] = '5' end; seq[#seq + 1] = d end
    local Ef = C.kind == 'split' and P - 2 or P
    for i = 1, #seq - 1 do local f0 = Ef - 2 * (#seq - i); local k = seq[i] == '5' and {} or tr:sticks(seq[i]); s[f0] = k; s[f0 + 1] = k end
    if C.kind == 'split' then s[Ef] = tr:sticks(seq[#seq]); s[Ef + 1] = tr:sticks(seq[#seq]); s[P] = buttons(C.btn)
    else s[P] = cat(seq[#seq] ~= '5' and tr:sticks(seq[#seq]) or {}, buttons(C.btn)) end
    return s, P
  end
end

local Fcache = {}
nb.task(function()
  local ok, err = pcall(function()
    local found = {}
    for _, C in ipairs(CASES) do
      if not ONLY or ONLY == C.slug then
        local fx = ('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(C.slug)
        if not Fcache[C.slug] then
          load(fx)
          for f = 1, 300 do NS.step({}); local o, r = pcall(Phase.role, vsav.observe(W(), B1)); if o and r ~= 'downed' then Fcache[C.slug] = f; break end end
        end
        local F = Fcache[C.slug]
        load(fx)
        local calls, hs = {}, {}
        local hh = nb.dbg.on_exec(C.handler, function() end); local h0 = nb.dbg.hits(hh)
        for a, nm in pairs(ENTRIES) do
          hs[#hs + 1] = nb.dbg.on_exec(a, function(pc, fr)
            local r = nb.dbg.regs(fr); if not r then return end
            local a6 = r.a[6] % 0x1000000
            local who
            if a6 == B1 then who = 'P1' elseif a6 >= 0xFF9400 and a6 < 0xFFB400 and u16(a6, OWNER) == B1 % 0x10000 then who = 'P1-object' end
            if who then local k = nm .. ':' .. who .. ':' .. (r.d[0] % 256); calls[k] = (calls[k] or 0) + 1 end
          end)
        end
        local s, P = schedule(C, F)
        NS.mark()
        local LAST = P + 120
        for f = 1, LAST do
          if f >= P - 4 and f <= P then set16(B2, PLAYER.X_POS, u16(B1, PLAYER.X_POS) + GAP) end
          NS.step(s[f] or {})
        end
        NS.check(LAST, C.slug .. ' ' .. C.name)
        local ran = nb.dbg.hits(hh) - h0
        nb.dbg.off_exec(hh); for _, h in ipairs(hs) do nb.dbg.off_exec(h) end
        local keys = {} for k in pairs(calls) do keys[#keys + 1] = k end; table.sort(keys)
        local list = {} for _, k in ipairs(keys) do list[#list + 1] = k .. 'x' .. calls[k] end
        say(('%-9s %-22s %-14s %s  %s'):format(C.slug, C.name:sub(1, 22), C.input, ran > 0 and 'ran' or 'NOT-RUN', #list > 0 and table.concat(list, ' ') or '-'))
      end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'move census')

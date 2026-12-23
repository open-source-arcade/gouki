-- spell-of-turning.lua -- ANAKARIS SWALLOWS A PROJECTILE AND SPITS IT BACK: what is stored, what comes out.
--
--   cd ~/dev/anita/nbneo-rr && timeout 900 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/spell-of-turning.lua 2>&1 | grep '^probe|'
--
-- [ROM] Spell of Turning IN swallows on collision (0x01AAA8): if the projectile's +0x9F is 0 it is destroyed
-- (0x06000000) and its own fields are copied into Anakaris -- +0xA6 = its object TYPE (+0x02), +0xA7 = its +0x9C
-- (the owner's char id), +0xA8/+0xA9 = its +0x0E/+0x0F, +0xAA = its +0x18 -- and +0xB7 = 1. Spell OUT (0x03B978)
-- refuses unless the stored type is in the table at 0x03E644 (0x03E626), then (0x03E7E0, table 0x03E7F8) creates a
-- NEW object of that same type (+0x02 = +0xA6) with Anakaris's strength. Here: Anakaris's knockdown fixture
-- (P1), P2 Morrigan driven too. Both stand idle; P2 does 236+LP (Soul Fist); P1 does 214+LK (Spell IN) D frames
-- after P2's button, for each D in PROBE_D_LO..PROBE_D_HI (default 4..30 step 2), until +0xA6 changes; then 236+LK
-- (Spell OUT), twice, 80 frames apart: does one swallow give one spit or many?
-- Logged: P1's +0xA6..+0xAB after the swallow, and every projectile slot (0xFF9400 + n*0x100, 32) whose type
-- (+0x02) or owner (+0x32) changes after Spell OUT. Normal speed, frame-exact input.
local vsav = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER = N.PLAYER
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local STORED, STORED_LEN = 0x0A6, 6                  -- PLAYER.INJECTED_MOVE_DATA_1 in phobos; the stored projectile
local PROJ_BASE, PROJ_N, PROJ_STRIDE = 0xFF9400, 32, 0x100
local OBJ_TYPE, OBJ_OWNER = 0x02, 0x30         -- owner: the swallow reaches Anakaris through the projectile's +0x30 (0x01AABA)

local tr1, tr2
local function W() return vsav.view() end
local function rb(a) return nb.mem.u8(W(), a - vsav.WORK_BASE) end
local function stored(B) local t = {} for i = 0, STORED_LEN - 1 do t[#t + 1] = ('%02X'):format(rb(B + STORED + i)) end return table.concat(t) end
local function slots()
  local s = {}
  for n = 0, PROJ_N - 1 do local a = PROJ_BASE + n * PROJ_STRIDE; s[n] = { live = rb(a), type = rb(a + OBJ_TYPE), owner = rb(a + OBJ_OWNER) * 256 + rb(a + OBJ_OWNER + 1) } end
  return s
end
local function motion(tr, digits, btn)                -- a schedule: each digit 2 frames, the last with the button
  local s = {}
  for i = 1, #digits do local k = tr:sticks(digits:sub(i, i)); s[#s + 1] = k; s[#s + 1] = k end
  local last = s[#s]; local k = {} for _, v in ipairs(last) do k[#k + 1] = v end; k[#k + 1] = tr.S[btn]; s[#s] = k
  return s
end

nb.task(function()
  local ok, err = pcall(function()
    local fx = 'fixtures/vsavj/vsavj_kd_anakaris_down.nbs'
    local F
    assert(nb.state.load(fx)); nb.wait(1); NS.apply()
    local B1, B2 = vsav.player_base(1), vsav.player_base(2); tr1 = Tour.new(1); tr2 = Tour.new(2)
    for f = 1, 300 do NS.step({}); local o, r = pcall(Phase.role, vsav.observe(W(), B1)); if o and r ~= 'downed' then F = f; break end end
    local lo, hi, st = tonumber(os.getenv('PROBE_D_LO') or '4'), tonumber(os.getenv('PROBE_D_HI') or '30'), 2
    for D = lo, hi, st do
      assert(nb.state.load(fx)); nb.wait(1); NS.apply()
      local before = stored(B1)
      local P2go = F + 60
      local s2 = motion(tr2, '236', 'lp'); local s1 = motion(tr1, '214', 'lk')
      local plan = {}
      for i, k in ipairs(s2) do plan[P2go - #s2 + i] = plan[P2go - #s2 + i] or {}; for _, v in ipairs(k) do table.insert(plan[P2go - #s2 + i], v) end end
      local P1go = P2go + D
      for i, k in ipairs(s1) do local f = P1go - #s1 + i; plan[f] = plan[f] or {}; for _, v in ipairs(k) do table.insert(plan[f], v) end end
      NS.mark()
      local LAST = P1go + 60
      for f = 1, LAST do NS.step(plan[f] or {}) end
      NS.check(LAST, 'swallow D ' .. D)
      local after = stored(B1)
      say(('D %+3d: stored %s -> %s%s'):format(D, before, after, after ~= before and '   SWALLOWED' or ''))
      if after ~= before then
        -- Spell OUT, then the projectile slots that changed
        local s0 = slots()
        local so = motion(tr1, '236', 'lk')
        NS.mark()
        for i = 1, #so + 40 do NS.step(so[i] or {}) end
        NS.check(#so + 40, 'spit')
        local s9 = slots()
        local seen = {}
        for n = 0, PROJ_N - 1 do
          if s9[n].type ~= s0[n].type or s9[n].owner ~= s0[n].owner or s9[n].live ~= s0[n].live then
            seen[#seen + 1] = ('slot %d: live %02X type 0x%02X owner %04X'):format(n, s9[n].live, s9[n].type, s9[n].owner)
          end
        end
        say(('        after Spell OUT: stored %s; P1 base %04X; changed slots: %s'):format(stored(B1), B1 % 0x10000,
            #seen > 0 and table.concat(seen, ' | ') or 'none'))
        -- a second Spell OUT, after the first projectile has had time to leave
        for _ = 1, 80 do NS.step({}) end
        local t0 = slots()
        for i = 1, #so + 40 do NS.step(so[i] or {}) end
        local t9 = slots(); local again = {}
        for n = 0, PROJ_N - 1 do
          if t9[n].type ~= t0[n].type or t9[n].owner ~= t0[n].owner or t9[n].live ~= t0[n].live then
            again[#again + 1] = ('slot %d: live %02X type 0x%02X owner %04X'):format(n, t9[n].live, t9[n].type, t9[n].owner)
          end
        end
        say(('        second Spell OUT: stored %s; changed slots: %s'):format(stored(B1), #again > 0 and table.concat(again, ' | ') or 'none'))
        break
      end
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'spell of turning')

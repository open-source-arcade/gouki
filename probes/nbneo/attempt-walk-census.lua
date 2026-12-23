-- attempt-walk-census.lua -- IS A CHARACTER'S SPECIAL-MOVE LIST CHECKED WHILE THEY CANNOT ACT?
--
-- Run from the nbneo-rr root (its modules resolve as lua.X from there):
--   cd ~/dev/anita/nbneo-rr && PROBE_FIXTURE=fixtures/vsavj/vsavj_kd_morrigan_down.nbs \
--     timeout 300 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/attempt-walk-census.lua 2>&1 | grep '^probe|'
--
-- WHY. The recognisers have no shared input history: each move's tracker advances only when the
-- move list (Special_Attempt_Handlers, dispatcher 0x027B6C, called from 0x0223B4) is walked
-- [ROM, gouki wiki "How the Game Chooses a Special Move"]. So whether a motion can be entered
-- during a knockdown or blockstun -- and a reversal come out on the first actionable frame --
-- depends on whether that walk runs on frames the character cannot act. This measures it.
--
-- WHAT. Hooks 0x027B6C and attributes each call to a player by a6 (the player base). Per frame,
-- logs both players' role (lua.model.phase-model: none / attacking / reacting / downed) and how
-- many times each player's list was walked. No input is pressed.
local vsav  = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')

local FIXTURE = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_kd_morrigan_down.nbs'
local FRAMES  = tonumber(os.getenv('PROBE_FRAMES') or '240')
local DISPATCH = N.ROUTINE.SPECIAL_ATTEMPT_DISPATCH
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

nb.task(function()
  local ok, err = nb.state.load(FIXTURE)
  if not ok then say('FAIL load ' .. FIXTURE .. ': ' .. tostring(err)); nb.emu.quit(1); return end
  nb.wait(1)
  local B = { vsav.player_base(1), vsav.player_base(2) }
  local calls = { 0, 0 }; local other = 0
  local hook = nb.dbg.on_exec(DISPATCH, function(pc, frame)
    local r = nb.dbg.regs(frame)
    if not r then return end
    local a6 = r.a[6] % 0x1000000
    if a6 == B[1] then calls[1] = calls[1] + 1 elseif a6 == B[2] then calls[2] = calls[2] + 1 else other = other + 1 end
  end)
  local W = vsav.view()
  say(('fixture %s  P1 char 0x%02X  P2 char 0x%02X'):format(FIXTURE, vsav.field(W, B[1], 'char'), vsav.field(W, B[2], 'char')))
  local runs = {}          -- compressed: consecutive frames with the same (role1, calls1, role2, calls2)
  local total = { [1] = {}, [2] = {} }
  for f = 1, FRAMES do
    calls[1], calls[2] = 0, 0
    nb.wait(1)
    W = vsav.view()
    local role = {}
    for p = 1, 2 do
      local okr, rr = pcall(Phase.role, vsav.observe(W, B[p]))
      role[p] = okr and rr or 'err'
      local t = total[p][role[p]] or { frames = 0, walked = 0, calls = 0 }
      t.frames = t.frames + 1; t.calls = t.calls + calls[p]; if calls[p] > 0 then t.walked = t.walked + 1 end
      total[p][role[p]] = t
    end
    local key = ('P1 %-9s %d | P2 %-9s %d'):format(role[1], calls[1], role[2], calls[2])
    if #runs > 0 and runs[#runs].key == key then runs[#runs].n = runs[#runs].n + 1
    else runs[#runs + 1] = { key = key, from = f, n = 1 } end
  end
  for _, r in ipairs(runs) do say(('frames %3d-%3d  %s'):format(r.from, r.from + r.n - 1, r.key)) end
  for p = 1, 2 do
    for role, t in pairs(total[p]) do
      say(('SUMMARY P%d %-9s frames %3d  list walked on %3d of them  (%d calls)'):format(p, role, t.frames, t.walked, t.calls))
    end
  end
  say(('hook hits %d (unattributed %d) -- 0 would mean the hook never fired, not that nothing walked')
        :format(nb.dbg.hits(hook), other))
  nb.emu.quit(0)
end, 'probe attempt-walk census')

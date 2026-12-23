-- vsavjx-gameplay-diff.lua -- does vsavjx's divergence from vsavj reach the GAME (positions, animation), or only
-- the machine hash? Replays nbneo-rr's vsavjx_room plan exactly (lua/checks/vsavjx-check.lua: the Morrigan fixture,
-- nb.step(2), then 120 scripted frames) and records, per frame, both players' x_pos / substate / anim / red_life.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   PROBE_MODE=record  PROBE_OUT=<scratch>/gp.txt timeout 300 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavj  --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-gameplay-diff.lua 2>&1 | grep '^gp|'
--   PROBE_MODE=compare PROBE_OUT=<scratch>/gp.txt timeout 300 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavjx --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-gameplay-diff.lua 2>&1 | grep '^gp|'
--
-- compare prints the first differing frames side by side and whether vsavjx's row matches vsavj's row ONE FRAME
-- LATER or EARLIER (the signature of a frame-pacing shift rather than a different game).
-- Wiki: "vsavjx Is Not Invisible to Stock Play".
local MODE = os.getenv('PROBE_MODE') or 'compare'
local OUT  = assert(os.getenv('PROBE_OUT'), 'PROBE_OUT is required')
local function say(s) io.stderr:write('gp| ' .. s .. '\n'); io.stderr:flush() end
local vsav     = require 'lua.game.vsav'
local Scenario = require 'lua.analysis.scenario'
local Rollout  = require 'lua.run.scenario-rollout'

local g, e = nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs')
if not g then say('FAIL load: ' .. tostring(e)); nb.emu.quit(1); return end
nb.step(2)
local view = vsav.view()
local P1, P2 = vsav.player_base(1), vsav.player_base(2)
local rows = {}
local ctx = Rollout.of{ view = view, max_steps = 400 }
ctx.after_frame = function()
  local r = {}
  for _, p in ipairs{ P1, P2 } do
    for _, f in ipairs{ 'x_pos', 'substate', 'anim', 'red_life' } do r[#r + 1] = ('%X'):format(vsav.field(view, p, f) or -1) end
  end
  rows[#rows + 1] = table.concat(r, ' ')
end
local toward = Scenario.toward(vsav.field(view, P2, 'x_pos'), vsav.field(view, P1, 'x_pos'))
local plan = {}
for f = 1, 120 do   -- the gate's plan, verbatim
  plan[f] = Scenario.row{ p1 = { dir = (f % 20 < 10) and 6 or 4, lp = (f % 15 == 0), hk = (f % 40 == 0) }, p2 = { dir = toward, mp = (f % 25 == 0) } }
end
ctx.rollout(plan)

if MODE == 'record' then
  local f = assert(io.open(OUT, 'w')); f:write(table.concat(rows, '\n'), '\n'); f:close()
  say(('%s: %d frames written to %s'):format(tostring(nb.macro.state().set), #rows, OUT)); nb.emu.quit(0); return
end
local ref = {}
local f = io.open(OUT, 'r')
if not f then say('FAIL no record at ' .. OUT); nb.emu.quit(1); return end
for l in f:lines() do ref[#ref + 1] = l end
f:close()
say('columns: P1 x_pos substate anim red_life | P2 x_pos substate anim red_life')
local nd, shown = 0, 0
for i = 1, math.max(#ref, #rows) do
  if ref[i] ~= rows[i] then
    nd = nd + 1
    if shown < 6 then
      shown = shown + 1
      local shift = (rows[i] == ref[i + 1]) and ' (= control one frame LATER: vsavjx is a tick ahead)'
                 or ((rows[i] == ref[i - 1]) and ' (= control one frame EARLIER: vsavjx is a tick behind)' or '')
      say(('frame %3d control %s'):format(i, tostring(ref[i])))
      say(('frame %3d this    %s%s'):format(i, tostring(rows[i]), shift))
    end
  end
end
say(nd == 0 and ('IDENTICAL: %d frames'):format(#rows) or ('DIFFERS: %d of %d frames'):format(nd, #rows))
nb.emu.quit(0)

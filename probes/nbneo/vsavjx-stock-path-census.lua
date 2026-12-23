-- vsavjx-stock-path-census.lua -- WHICH of vsavjx's patched vsavj code sites does STOCK play execute?
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   PROBE_SITES=01AFB0,01B2C6,... timeout 600 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavjx --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-stock-path-census.lua 2>&1 | grep '^census|'
--
-- PROBE_SITES: the addresses `hacks/vsavjx/tools/build-port.py` prints on its "STOCK PATH:" line (every target code
-- patch that turns vsavj instructions into jsr/jmp abs.l into the mirror). An exec hook on each counts how often
-- stock play reaches it. The run: every vsavj fixture whose P1 and P2 are both STOCK characters
-- (fixtures/vsavj/vsavj_kd_*_getup.nbs and vsavj_p1_*.nbs), PROBE_FRAMES (default 300) frames each, with a scripted
-- plan that walks, jumps (up, up-forward), and presses all four buttons for both players, so the per-frame paths
-- (draw, object pools, HUD) and the jump path are reached. Round starts, the CSS and the VS screen are NOT reached
-- by an in-match fixture; a site reported NOT EXECUTED here is unproven, not safe.
-- A site with zero hits cannot be told apart from a hook that failed to register, so the probe also counts the
-- control site PROBE_CONTROL (default vsavj's MainGameLoop top 0x008E0C, executed every tick -- jump-timing.lua)
-- and fails if that one reads zero. Sabotage: PROBE_CONTROL=000001 (an odd address no instruction starts at) must
-- make the probe print FAIL. Wiki: "vsavjx Is Not Invisible to Stock Play".
local SITES   = assert(os.getenv('PROBE_SITES'), 'PROBE_SITES is required (comma-separated hex addresses)')
local NF      = tonumber(os.getenv('PROBE_FRAMES') or '300')
local CONTROL = tonumber(os.getenv('PROBE_CONTROL') or '8E0C', 16)
local function say(s) io.stderr:write('census| ' .. s .. '\n'); io.stderr:flush() end

local vsav     = require 'lua.game.vsav'
local Scenario = require 'lua.analysis.scenario'
local Rollout  = require 'lua.run.scenario-rollout'

local sites, hits, cur = {}, {}, '?'
for a in SITES:gmatch('%x+') do sites[#sites + 1] = tonumber(a, 16) end
local all = { CONTROL }
for _, a in ipairs(sites) do all[#all + 1] = a end
for _, a in ipairs(all) do
  hits[a] = { n = 0 }
  nb.dbg.on_exec(a, function(pc) local h = hits[a]; h.n = h.n + 1; h.first = h.first or cur end)
end

local p = io.popen('ls fixtures/vsavj/vsavj_kd_*_getup.nbs fixtures/vsavj/vsavj_p1_*.nbs 2>/dev/null')
local list = {}
for l in p:lines() do list[#list + 1] = l end
p:close()
local loaded = 0
for _, path in ipairs(list) do
  cur = path:match('([^/]+)%.nbs$')
  if nb.state.load(path) then
    loaded = loaded + 1
    local ctx = Rollout.of{ view = vsav.view(), max_steps = NF + 50 }
    local plan = {}
    for f = 1, NF do
      local ph = f % 60
      plan[f] = Scenario.row{
        p1 = { dir = (ph < 10) and 8 or ((ph < 30) and 6 or ((ph < 40) and 9 or 4)),
               lp = (f % 13 == 0), hp = (f % 29 == 0), hk = (f % 31 == 0), mk = (f % 17 == 0) },
        p2 = { dir = (ph < 20) and 7 or 4, mp = (f % 23 == 0), lk = (f % 19 == 0) } }
    end
    ctx.rollout(plan)
  end
end
say(('set %s: %d of %d fixtures loaded, %d frames each'):format(tostring(nb.macro.state().set), loaded, #list, NF))
say(('control %06X (MainGameLoop top): %d hits'):format(CONTROL, hits[CONTROL].n))
local reached = 0
for _, a in ipairs(sites) do
  local h = hits[a]
  if h.n > 0 then reached = reached + 1 end
  say(('%06X %s'):format(a, h.n > 0 and ('%d hits (first in %s)'):format(h.n, h.first) or 'NOT EXECUTED in this run'))
end
if hits[CONTROL].n == 0 or loaded == 0 then say('FAIL the control site never ran -- the hooks or the run are broken'); nb.emu.quit(1); return end
say(('%d of %d stock-path sites executed by stock play'):format(reached, #sites))
nb.emu.quit(0)

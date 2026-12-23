-- observe-run.lua -- replay frame-data.lua's legs for a list of SCENARIOS through the observe recorder
-- (lib/observe.lua), one JSONL stream per scenario. The stream carries no derived number: cps2/observe/facts.py
-- derives every fact from it, and tools/observe_run.py drives this headless and collects the streams.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && \
--     OBSERVE_SCENARIOS=<file.lua> OBSERVE_OUT=<dir> timeout 900 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch copy of nbneo.conf> --script <gouki>/probes/nbneo/observe-run.lua
--
-- OBSERVE_SCENARIOS is a Lua file returning a list of scenario tables (tools/observe_run.py writes it):
--   { id = 'demitri-hp-standing-near', kind = 'ground', slug = 'demitri', btn = 'hp', stance = 'standing',
--     variant = 'near', d = 20 }                         -- legs whiff, hit, blocks, blockc (or sc.legs)
--   { id = 'demitri-hp-jumping-neutral', kind = 'air', slug = 'demitri', btn = 'hp', jump = 'neutral' }
-- OBSERVE_SABOTAGE = speed | hook makes every stream VOID (lib/observe.lua says how); the guards are proven by it.
-- The legs themselves are lib/legs.lua (frame-data.lua's, input for input), shared with the measurement tours.
local function here()
  local src = debug.getinfo(1, 'S').source
  return (src:sub(1, 1) == '@') and src:sub(2):match('^(.*)/[^/]*$') or '.'
end
local DIR = os.getenv('PROBE_DIR') or here()
local Obs = dofile(DIR .. '/lib/observe.lua')
local Legs = dofile(DIR .. '/lib/legs.lua')

local E = io.stderr
local function say(s) E:write('obs| ' .. s .. '\n'); E:flush() end

local PCS_ALL = { 'collision', 'hit_count', 'hitstop_attacker', 'hitstop_defender', 'reaction', 'guard_init',
                  'free_stand', 'free_crouch', 'free_other', 'getup_handoff', 'pursuit_accept' }

nb.task(function()
  local ok, err = pcall(function()
    local list = dofile(assert(os.getenv('OBSERVE_SCENARIOS'), 'OBSERVE_SCENARIOS is required'))
    local out = assert(os.getenv('OBSERVE_OUT'), 'OBSERVE_OUT is required')
    for _, sc in ipairs(list) do
      local rec = Obs.open({ path = out .. '/' .. sc.id .. '.jsonl', run = sc.id, expect_speed = 0, pcs = PCS_ALL,
                             fixture = ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(sc.slug),
                             expect = sc.kind == 'ground' and { 'free' } or {} })
      local scen = {}
      for k, v in pairs(sc) do scen[k] = v end
      rec:header({ scenario = scen, driver = 'probes/nbneo/observe-run.lua' })
      local legs = sc.kind == 'ground' and (sc.legs or { 'whiff', 'hit', 'blocks', 'blockc' }) or { 'air' }
      for _, lname in ipairs(legs) do
        local spec = (lname == 'air') and Legs.air_spec(sc) or Legs.ground_spec(sc, lname)
        local s, ev = Legs.run(rec, lname, spec)
        say(('%s %s ticks=%d R=%s S=%s C=%s airborne=%s void=%s'):format(sc.id, lname, s.ticks, tostring(ev.R),
            tostring(ev.S), tostring(ev.C), tostring(ev.airborne), tostring(s.void_so_far)))
      end
      local good, reasons = rec:close()
      say(('stream %s %s%s'):format(sc.id, good and 'ok' or 'VOID', good and '' or (' -- ' .. table.concat(reasons, '; '))))
    end
    say('done')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'observe run')

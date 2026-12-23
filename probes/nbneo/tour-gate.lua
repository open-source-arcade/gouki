-- tour-gate.lua -- run a generated measurement tour HEADLESS, as a gate: nobody watches, so nb.tour.wait_next returns
-- at once, and the walker (lib/tour-walk.lua) must reach every stop with every live value equal to the embedded one.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK && \
--     TOUR=<gouki>/probes/nbneo/tours/measure-demitri-close-5hp.lua timeout 300 xvfb-run -a ./build/nbneo-gui \
--     --set vsavj --rom-dir ~/ROMs --config <scratch copy of nbneo.conf> --script <gouki>/probes/nbneo/tour-gate.lua
--   -> stderr `tour| ...` per stop, then `tour| GATE PASS n/n` (exit 0) or `tour| GATE FAIL ...` (exit 1).
--
-- A --script cannot be a --capture (nbneo refuses both), so this is not the engine's own tour run: it loads the
-- fixture, calls the tour's `setup` and `run` inside an nb.task, outside a program tour -- the walker then steps with
-- nb.step and skips nb.tour.step / nb.tour.stop, which need the engine. TOUR_SABOTAGE=1 changes one embedded DB
-- value before the walk; the gate must then FAIL.
local path = assert(os.getenv('TOUR'), 'TOUR is required')
local tour = dofile(path)
local function say(s) io.stderr:write('tour| ' .. s .. '\n'); io.stderr:flush() end

nb.task(function()
  local rc = 1
  local ok, err = pcall(function()
    local okl, lerr = nb.state.load(tour.fixture)
    if not okl then error('load ' .. tour.fixture .. ': ' .. tostring(lerr)) end
    local t = {}
    if tour.setup then tour.setup(t) end
    if os.getenv('TOUR_SABOTAGE') == '1' then
      -- the walker reads STOPS through the tour's run closure; reach it the same way the tour does
      local i = 1
      while true do
        local name, v = debug.getupvalue(tour.run, i)
        if not name then break end
        if name == 'TOUR' then v.stops[3].fact.db = v.stops[3].fact.db + 1; say('SABOTAGE: stop 3 DB value +1') end
        i = i + 1
      end
    end
    local good, why = tour.run(t)
    local n = 0
    for _ in pairs(t.report or {}) do n = n + 1 end
    if good then rc = 0; say(('GATE PASS %d stop(s) reached'):format(t.reached or 0))
    else say('GATE FAIL ' .. tostring(why)) end
  end)
  if not ok then say('GATE FAIL (error) ' .. tostring(err)) end
  nb.emu.quit(rc)
end, 'tour gate')

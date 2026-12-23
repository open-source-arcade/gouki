-- live-loop.lua -- ONE long-lived nbneo that runs probe chunks on command, so a probe can be edited and re-run in
-- seconds instead of relaunching the emulator. A gouki-side prototype (no nbneo change): option (c) of the live-loop
-- proposal to nbneo-rr, 2026-10-04.
--
--   start:  probes/nbneo/live.sh start              (launches nbneo-gui offscreen with this script)
--   run:    probes/nbneo/live.sh run <chunk.lua>    (prints the run's output when it finishes)
--   stop:   probes/nbneo/live.sh stop
--
-- PROTOCOL (files in LIVE_DIR, default $CLAUDE_JOB_DIR/tmp/live or /tmp/gouki-live):
--   cmd          written by the caller: "run <id> <path>" or "quit". A new id = a new request.
--   status       written here: "idle <last id>", "running <id>", "quit".
--   out/<id>.txt the run's output, ending with a line "DONE <id> ok|error <seconds>".
-- A CHUNK is a Lua file returning function(ctx). ctx:
--   ctx.say(fmt, ...)      a line into out/<id>.txt
--   ctx.blob(fixture)      load a fixture -- the first time from disk (then forced to normal speed and saved as a
--                          blob), every later time from that in-memory blob, so each run starts from an identical,
--                          NAMED state and never from the previous run's leftovers
--   ctx.vsav, ctx.NS (normal-speed helper), ctx.N (vsav-names), ctx.Tour, ctx.Phase
-- CLEANUP IS ENFORCED, NOT ASKED FOR: while a chunk runs, nb.dbg.on_exec is wrapped so every hook it registers is
-- released afterwards; held keys are released (NS.release) and the render masks restored. An error is caught with a
-- traceback and written to the run's file; the loop carries on. Each run's output carries its id, so two runs can
-- never be mixed by a reader.
local vsav = require 'lua.game.vsav'
local Tour = require 'lua.run.tour'
local Phase = require 'lua.model.phase-model'
local DIR = os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo'
local NS = dofile(DIR .. '/normal-speed.lua')
local N = dofile(DIR .. '/vsav-names.lua')
local LIVE = os.getenv('LIVE_DIR') or ((os.getenv('CLAUDE_JOB_DIR') or '/tmp') .. '/tmp/live')
local POLL = tonumber(os.getenv('LIVE_POLL') or '4')     -- frames between looks at the cmd file

local function readall(p) local f = io.open(p, 'r'); if not f then return nil end; local s = f:read('*a'); f:close(); return s end
local function writeall(p, s) local f = assert(io.open(p, 'w')); f:write(s); f:close() end
os.execute('mkdir -p "' .. LIVE .. '/out"')

nb.task(function()
  local blobs, last = {}, nil
  local M = nb.dbg.FRAME_PLAYER
  local L0 = nb.video.layers(M)
  -- SHARED INFRASTRUCTURE is installed ONCE, before any run, so the cleanup below never releases it: the first
  -- prototype registered NS's tick hook inside run 1 and the enforced cleanup removed it -- run 2 then counted 0 ticks
  -- and NS.check failed loudly (which is how it was found).
  NS.install()
  writeall(LIVE .. '/status', 'idle -\n')
  while true do
    local cmd = readall(LIVE .. '/cmd') or ''
    local id, path = cmd:match('^run%s+(%S+)%s+(%S+)')
    if cmd:match('^quit') then writeall(LIVE .. '/status', 'quit\n'); nb.emu.quit(0); return end
    if id and id ~= last then
      last = id
      writeall(LIVE .. '/status', 'running ' .. id .. '\n')
      local out = assert(io.open(LIVE .. '/out/' .. id .. '.txt', 'w'))
      local t0 = os.clock()
      local ctx = { vsav = vsav, NS = NS, N = N, Tour = Tour, Phase = Phase }
      function ctx.say(fmt, ...) out:write((select('#', ...) > 0 and fmt:format(...) or fmt) .. '\n'); out:flush() end
      function ctx.blob(fixture)
        if not blobs[fixture] then
          assert(nb.state.load(fixture)); nb.wait(1); NS.apply()
          blobs[fixture] = nb.state.save_blob()
        end
        nb.state.load_blob(blobs[fixture]); NS.apply()
      end
      -- enforced cleanup: track every hook this run registers
      local hooks, real_on_exec = {}, nb.dbg.on_exec
      nb.dbg.on_exec = function(...) local h = real_on_exec(...); hooks[#hooks + 1] = h; return h end
      local ok, err = xpcall(function()
        local chunk = assert(loadfile(path))()
        assert(type(chunk) == 'function', 'a chunk must return function(ctx)')
        chunk(ctx)
      end, debug.traceback)
      nb.dbg.on_exec = real_on_exec
      -- LIVE_SABOTAGE=keep-hooks skips the release: the leak chunk must then count 2x, 3x (made to fail once)
      if os.getenv('LIVE_SABOTAGE') ~= 'keep-hooks' then for _, h in ipairs(hooks) do pcall(nb.dbg.off_exec, h) end end
      pcall(NS.release)
      pcall(nb.video.set_layers, M, { mask = L0.mask, sprite_mask = L0.sprite_mask })
      if not ok then out:write('ERROR ' .. tostring(err) .. '\n') end
      out:write(('DONE %s %s %.2f\n'):format(id, ok and 'ok' or 'error', os.clock() - t0))
      out:close()
      writeall(LIVE .. '/status', 'idle ' .. id .. '\n')
    end
    nb.wait(POLL)
  end
end, 'gouki live loop')

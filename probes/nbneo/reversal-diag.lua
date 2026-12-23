-- reversal-diag.lua -- WHY does the first accepted press move when the final direction is held longer?
-- Logs, per drawn frame around the button press, the game TICK (nb.dbg.tick_from), P1's state words,
-- ROLL_DIRECTION (+0x0A), the phase model's role AND `actionable`, +0x106 and the move handler's hits.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_P=-5 PROBE_LEAD=0 timeout 300 xvfb-run -a ./build/nbneo-gui --set vsavj \
--     --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/reversal-diag.lua 2>&1 | grep '^probe|'
-- PROBE_P = press frame relative to F (F = first no-input frame whose role is not `downed`), PROBE_LEAD as
-- reversal-sweep.lua. Fixture/move: Morrigan, Soul Fist 236+LP (handler 0x039920, id 0x04).
local vsav  = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Tour  = require 'lua.run.tour'
local Frameskip = require 'lua.model.frameskip'
local Rom = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-rom.lua')  -- data reads, donor mirror included
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER = N.PLAYER

local FIXTURE = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_kd_morrigan_down.nbs'
local HANDLER = tonumber(os.getenv('PROBE_HANDLER') or '0x039920')
local MOTION  = os.getenv('PROBE_MOTION') or '236'
local DP      = tonumber(os.getenv('PROBE_P') or '-5')
local LEAD    = os.getenv('PROBE_LEAD') == '1'
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local B1, tr
local rom
local function read_byte(a)
  if Rom.is_data_ptr(a) then return Rom.u8(a) end
  local W = vsav.view()
  if W and a >= vsav.WORK_BASE and a < vsav.WORK_BASE + 0x10000 then return nb.mem.u8(W, a - vsav.WORK_BASE) end
end
local function u8(off) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + off) end
local function load()
  local ok, err = nb.state.load(FIXTURE); if not ok then error('load: ' .. tostring(err)) end
  nb.wait(1); B1 = vsav.player_base(1); tr = tr or Tour.new(1)
  NS.apply()          -- NORMAL SPEED, set after every load and proven by NS.check below
end
local function model()
  local s = vsav.observe(vsav.view(), B1)
  local okr, role = pcall(Phase.role, s)
  local okl, m = pcall(Phase.lanes, s, read_byte)
  local act = okl and m and m.actionable
  return okr and role or 'err', act and (act.frames ~= nil and tostring(act.frames) or 'tbl') or '-'
end
local function with(list, x) local t = {} for _, v in ipairs(list) do t[#t + 1] = v end t[#t + 1] = x; return t end

nb.task(function()
  local ok, err = pcall(function()
    rom = nb.mem.view('prog_data', 'uint8_t*')
    local th = nb.dbg.tick_from(Frameskip.TICK_ADDR)
    load()
    local F
    for f = 1, 300 do NS.step({}); local r = model(); if r ~= 'downed' then F = f; break end end
    local P = F + DP
    load()
    local sched, n = {}, #MOTION
    local steps = n - 1 + (LEAD and 1 or 0)
    for i = 1, steps do
      local dg = MOTION:sub(math.min(i, n), math.min(i, n)); local f0 = P - 2 * (steps - i + 1)
      sched[f0] = tr:sticks(dg); sched[f0 + 1] = tr:sticks(dg)
    end
    sched[P] = with(tr:sticks(MOTION:sub(n, n)), tr.S.lp)
    local h = nb.dbg.on_exec(HANDLER, function() end)
    NS.mark()
    say(('F=%d  press at F%+d (frame %d)  lead=%s  motion %s+LP'):format(F, DP, P, tostring(LEAD), MOTION))
    say('frame  tick  in      +04      +06 +07 roll +106 role       actionable  handler')
    for f = 1, F + 6 do
      local b = sched[f]
      NS.step(b or {})
      if f >= P - 2 * steps - 2 and f <= P + 6 then
        local role, act = model()
        local roll = u8(PLAYER.ROLL_DIRECTION); if roll >= 0x80 then roll = roll - 256 end
        say(('%5d %5d  %-6s %02X%02X%02X%02X  %02X  %02X  %+3d  %02X  %-10s %-11s %d')
              :format(f, nb.emu.tick, b and (f == P and 'BTN' or 'dir') or '', u8(PLAYER.ACTION_STATE), u8(PLAYER.STATUS_1), u8(PLAYER.SUB_STATE), u8(PLAYER.LANDED_STATE),
                      u8(PLAYER.SUB_STATE), u8(PLAYER.LANDED_STATE), roll, u8(PLAYER.MOVE_ID), role, act, nb.dbg.hits(h)))
      end
    end
    NS.check(F + 6, 'diag leg')
    say(('normal speed held: %d ticks over %d frames'):format(NS.ticks(), F + 6))
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe reversal diag')

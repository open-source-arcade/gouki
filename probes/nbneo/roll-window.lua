-- roll-window.lua -- WHEN, DURING A KNOCKDOWN, DOES A PRESS DECIDE THE ROLL?
--
--   cd ~/dev/anita/nbneo-rr && PROBE_FIXTURE=fixtures/vsavj/vsavj_kd_morrigan_air.nbs timeout 1800 xvfb-run -a \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/roll-window.lua 2>&1 | grep '^probe|'
--
-- [ROM] Set_Player_Roll_Data (0x02986A) is called from 27 sites, all in the knockdown machine (0x024C20..
-- 0x025E92): a button press (+0x126) with left/right held (+0x122 & 3) while it runs sets ROLL_DIRECTION
-- (+0x0A, +1 toward / -1 away); the roll STARTS when the character's roll handler sets GROUND_ROLL_FLAG (+0x186).
-- Here: from a fixture that is still airborne, ONE press of toward+LP (or away, PROBE_ROLLDIR=away) on frame k, for
-- each k = 1..PROBE_K; normal speed, frame-exact input (normal-speed.lua), every leg tick-checked. Per k: P1's
-- state at the press (+0x04..+0x07), whether a roll was decided (+0x0A != 0 while still in the knockdown
-- machines, i.e. +0x04 = 0x02) and started (+0x186 = 1), and the frame P1 is standing (+0x04/05 = 0x0200).
local vsav = require 'lua.game.vsav'
local Tour = require 'lua.run.tour'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, ACTION_STATE, STATUS_1 = N.PLAYER, N.ACTION_STATE, N.STATUS_1

local FIXTURE = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_kd_morrigan_air.nbs'
local KMAX = tonumber(os.getenv('PROBE_K') or '60')
local DIRN = os.getenv('PROBE_ROLLDIR') == 'away' and '4' or '6'
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local B1, tr
local function u8(o) return nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + o) end
local function load()
  assert(nb.state.load(FIXTURE)); nb.wait(1); B1 = vsav.player_base(1); tr = tr or Tour.new(1); NS.apply()
end

local function leg(k)   -- k = nil: no input (baseline)
  load(); NS.mark()
  local at, decided, started, stood
  local LAST = 160
  for f = 1, LAST do
    local keys = {}
    if k and f == k then
      for _, x in ipairs(tr:sticks(DIRN)) do keys[#keys + 1] = x end
      keys[#keys + 1] = tr.S.lp
      at = ('%02X%02X%02X%02X'):format(u8(PLAYER.ACTION_STATE), u8(PLAYER.STATUS_1), u8(PLAYER.SUB_STATE), u8(PLAYER.LANDED_STATE))
    end
    NS.step(keys)
    local r = u8(PLAYER.ROLL_DIRECTION)
    local live = u8(PLAYER.ACTION_STATE) == ACTION_STATE.LIVE
    if not decided and r ~= 0 and live and u8(PLAYER.STATUS_1) == STATUS_1.HURT_OR_BLOCK then decided = f end
    if not started and u8(PLAYER.GROUND_ROLL_FLAG) == 1 then started = f end
    if not stood and f > 5 and live and u8(PLAYER.STATUS_1) == STATUS_1.NORMAL then stood = f end
  end
  NS.check(LAST, 'roll leg')
  return at, decided, started, stood
end

nb.task(function()
  local ok, err = pcall(function()
    local _, _, _, base_stood = leg(nil)
    say(('%s  press = %s+LP  baseline (no input): standing at frame %s'):format(FIXTURE, DIRN, tostring(base_stood)))
    local runs, prev = {}, nil
    for k = tonumber(os.getenv('PROBE_KLO') or '1'), KMAX do
      local at, decided, started, stood = leg(k)
      local key = ('%s %s'):format(decided and 'ROLL' or 'none', started and 'started' or '')
      say(('k=%2d  state@press %s  decided %-4s started %-4s standing %s%s'):format(k, at or '?',
            decided and tostring(decided) or '-', started and tostring(started) or '-', tostring(stood),
            (stood and base_stood and stood ~= base_stood) and (' (%+d vs no input)'):format(stood - base_stood) or ''))
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe roll window')

-- normal-speed.lua -- force VSAV's NORMAL game speed for a measurement, and prove it held.
--
-- Rule (the user, 2026-10-04): all timing tests run explicitly at normal speed. Fixtures can be saved at
-- a faster speed (vsavj_kd_* were: 1-2 logic ticks per drawn frame, and the mapping shifted between legs
-- of one run), so the speed is SET after every load, never inherited.
--
-- Normal speed = test-menu GAME_SPEED 0 (0xFF80A3) -> pattern byte 0x00 (0xFF8116, speed_table @0x00A7F0)
-- -> exactly ONE logic tick per drawn frame [lua/model/frameskip.lua; phobos frameskip-and-hitboxes].
-- The ROM re-derives 0xFF8116 from 0xFF80A3 each tick (0x009050), so both are written after a load and
-- 0xFF8116 is re-pinned every tick (Frameskip.pin). Ticks are counted at MainGameLoop's top
-- (Frameskip.TICK_ADDR = 0x008E0C); `check(frames)` FAILS LOUDLY unless ticks == frames since `mark()`.
local vsav = require 'lua.game.vsav'
local Frameskip = require 'lua.model.frameskip'
local M = {}
local tickh, pinned, t0

function M.install()
  if pinned then return end
  local W = vsav.view()
  Frameskip.pin({ on = nb.on, view = W, set_u8 = nb.mem.set_u8, get = function() return 0x00 end, tag = 'probe/normal-speed' })
  tickh = nb.dbg.on_exec(Frameskip.TICK_ADDR, function() end)
  pinned = true
end

-- call right after every nb.state.load (+ nb.wait(1))
function M.apply()
  local W = vsav.view()
  nb.mem.set_u8(W, Frameskip.MENU_ADDR - vsav.WORK_BASE, 0)
  nb.mem.set_u8(W, Frameskip.SPEED_ADDR - vsav.WORK_BASE, 0)
  M.install()
  nb.wait(2)   -- let the menu value flow through 0x009050 before measuring
end

function M.mark() t0 = nb.dbg.hits(tickh) end
function M.ticks() return nb.dbg.hits(tickh) - t0 end

-- error() if the run was not exactly one tick per drawn frame
function M.check(frames, where)
  local t = M.ticks()
  local b = nb.mem.u8(vsav.view(), Frameskip.SPEED_ADDR - vsav.WORK_BASE)
  if t ~= frames or b ~= 0 then
    error(('NOT NORMAL SPEED at %s: %d ticks over %d frames, 0xFF8116 = 0x%02X'):format(where or '?', t, frames, b))
  end
end
-- FRAME-EXACT INPUT. nb.press(_all)(keys, n) holds for n frames AND THEN spends a frame releasing, so a
-- schedule built from it drifts by a frame per press [MEASURED 2026-10-04: a 1-frame press advanced 2
-- frames]. step(keys) instead holds exactly `keys` (releasing anything else held) for ONE frame. Use it
-- for every frame of a timed leg, including empty frames (step({})), so frame N of the script is frame N
-- of the game; NS.check then proves one tick per frame.
local held = {}
function M.step(keys)
  local want = {}
  for _, k in ipairs(keys or {}) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.wait(1)
end
function M.release() M.step({}) end
return M

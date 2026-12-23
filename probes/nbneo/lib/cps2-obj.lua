-- lib/cps2-obj.lua -- walk the CPS2 sprite (object) list: one shared reader for every probe, tour and live chunk.
--
--   local Obj = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-obj.lua')
--   for e in Obj.entries() do ... e.tile, e.x, e.y, e.slot, e.flip_x, e.flip_y, e.w, e.h, e.priority, e.half, e.index
--
-- [SOURCE] nbneo-rr core/src/burn/drv/capcom/cps_obj.cpp Cps2ObjDraw: 8-byte entries [x][y][tile][attr] in CpsRam708
-- (nbneo's `obj` view). x = w0 & 0x3FF, priority = w0 >> 13; y = w1 & 0x3FF; tile = w2 | (w1 & 0x6000) << 3 |
-- (w1 & 0x1000) << 6; slot = attr & 0x1F; x-flip attr & 0x20, y-flip attr & 0x40; size ((attr >> 8) & 15) + 1 by
-- ((attr >> 12) & 15) + 1 tiles. The list ends at y bit 15 or attr >= 0xFF00. Double-buffered: the bank in use is
-- not published, so both halves are walked (`half` 0/1) -- the inactive half holds last frame's list.
-- A BLANK entry (w0 == 0 and attr == 0) is skipped, as CpsObjGet skips it ("sprite blank"): it is not drawn.
-- CPS2-general: nothing VSAV-specific here.
local M = {}

function M.block_tile(code, col, row) return bit.band(code, bit.bnot(0xF)) + bit.band(code + col, 0xF) + 0x10 * row end

-- iterator over every live entry of both halves, in list order
function M.entries(view)
  local obj = view or nb.mem.view('obj', 'uint8_t*')
  local half, e = 0, -1
  return function()
    while half <= 1 do
      e = e + 1
      local at = half * 0x8000 + e * 8
      local w0, w1, w2, a
      if e <= 0x0FFF then
        w0, w1, w2, a = nb.mem.u16(obj, at), nb.mem.u16(obj, at + 2), nb.mem.u16(obj, at + 4), nb.mem.u16(obj, at + 6)
      end
      if e > 0x0FFF or bit.band(w1, 0x8000) ~= 0 or a >= 0xFF00 then
        half, e = half + 1, -1                         -- end of this half's list: the other half
      elseif bit.bor(w0, a) ~= 0 then
        return {
          half = half, index = e,
          tile = bit.bor(w2, bit.lshift(bit.band(w1, 0x6000), 3), bit.lshift(bit.band(w1, 0x1000), 6)),
          x = bit.band(w0, 0x3FF), y = bit.band(w1, 0x3FF), priority = bit.rshift(w0, 13),
          slot = bit.band(a, 0x1F), flip_x = bit.band(a, 0x20) ~= 0, flip_y = bit.band(a, 0x40) ~= 0, flips = bit.band(a, 0x60),
          w = bit.band(bit.rshift(a, 8), 15) + 1, h = bit.band(bit.rshift(a, 12), 15) + 1, attr = a,
        }
      end                                              -- blank: skip, keep walking
    end
    return nil
  end
end

return M

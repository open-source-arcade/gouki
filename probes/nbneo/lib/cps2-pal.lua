-- lib/cps2-pal.lua -- read CPS2 hardware palette RAM: the colours a sprite slot is drawn with RIGHT NOW.
--
--   local Pal = dofile(DIR .. '/lib/cps2-pal.lua')
--   local hex = Pal.slot_hex(slot)         -- 64 hex digits: the slot's 16 RAM entries
--   Pal.BASE (default 0x90C000, VSAV games/vsav/game.toml stage.vram.palette); Pal.set_base(addr) for another game
--
-- [MEASURED 2026-10-04] Sprite slot s (attr & 0x1F) is drawn with RAM 0x90C000 + s * 0x20 (nbneo's `video` view =
-- CpsRam90 at 0x900000): Demitri's standing tiles carry slot 10 and RAM slot 10 holds his LP colours. RAM entry k =
-- ROM palette word k + 1 (the ROM line has a header word); entry 15 is transparent. The game's work-RAM copy at
-- 0xFF4000 is a staging buffer NOT indexed by slot -- never read slots from it.
local M = { BASE = 0x90C000, STRIDE = 0x20 }
function M.set_base(addr) M.BASE = addr end
function M.slot_words(slot, view)
  local v = view or nb.mem.view('video', 'uint8_t*')
  local o = M.BASE - 0x900000 + slot * M.STRIDE
  local w = {}
  for i = 0, 15 do w[#w + 1] = nb.mem.u8(v, o + i * 2) * 256 + nb.mem.u8(v, o + i * 2 + 1) end
  return w
end
function M.slot_hex(slot, view)
  local h = {}
  for _, x in ipairs(M.slot_words(slot, view)) do h[#h + 1] = ('%04X'):format(x) end
  return table.concat(h)
end
return M

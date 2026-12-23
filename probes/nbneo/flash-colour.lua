-- flash-colour.lua -- VSAV's RED CURTAIN AND FULL-SCREEN FLASH, recoloured or blacked out by patching program ROM in memory.
-- Four places carry it [MEASURED 2026-12-23]: the constant the whole palette is filled with (0x01C6CE, move.l
-- #$FF00FF00,d0); six shades in shared sprite colour line 3, which the curtain and the Dark Force demon are drawn with;
-- the flat colour under that demon as it rises (0x01EAB8, move.w #$F411,d0); and
-- the fade out of the fill (0x014302), which steps red DOWN and green and blue UP, so it is only right starting from red.
-- Each step is one addq/subq, flipped here to suit. That is why a colour's parts can only be full on or off.
-- No file on disk changes.
--
--   cd ~/dev/anita/nbneo-rr && FLASH=black ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/lts/open-source-arcade/gouki/master/probes/nbneo/flash-colour.lua
--
-- FLASH = red (the game's own) | black (no flash: a plain fade) | blue | green | cyan | magenta | yellow | white
-- PASS: it prints `flash| ... patched, N colour lines`, N at least 1, and the screen after a match closes and fades in that
-- colour. Red curtains with any other FLASH mean the colour lines were not the ones drawn. A savestate file cannot be
-- written while the ROM is patched (nb.rom.patch), so play from a plain start or a state made before.
local bit = require 'bit'
local NAMED = {red = 'F00', black = '000', blue = '00F', green = '0F0', cyan = '0FF', magenta = 'F0F', yellow = 'FF0', white = 'FFF'}
local FILL, STOCK = 0x1C6D0, 0xFF00
local UNDER = 0x1EABA
local STEPS = {0x14338, 0x14328, 0x14316}                           -- the fade's red, green, blue step
local ADD, SUB = 0x5242, 0x5342                                    -- addq.w #1,d2 / subq.w #1,d2
local SHADES = {0x411, 0x611, 0x900, 0xC00, 0xE00, 0xF00}          -- as stored, brightness nibble apart
local want = os.getenv('FLASH') or 'black'
local hex = assert(NAMED[want], 'FLASH must be one of the names in this header, got ' .. want)
local rgb = {tonumber(hex:sub(1, 1), 16), tonumber(hex:sub(2, 2), 16), tonumber(hex:sub(3, 3), 16)}
local function put(region, addr, value, width) assert(nb.rom.patch(region, addr, value, width)) end
nb.task(function()
  local op, data = nb.mem.view('prog_opcode', 'uint8_t*'), nb.mem.view('prog_data', 'uint8_t*')
  assert(nb.mem.u16(op, FILL) == STOCK and nb.mem.u16(op, FILL + 2) == STOCK, 'not the vsavj this was measured on')
  for i, a in ipairs(STEPS) do assert(nb.mem.u16(op, a) == (i == 1 and SUB or ADD), 'the fade is not the one measured') end
  assert(nb.mem.u16(op, UNDER) == 0xF411, 'the Dark Force constant is not the one measured')
  local lines = 0
  local function shade(red)
    return math.floor(rgb[1] * red / 15 + .5) * 256 + math.floor(rgb[2] * red / 15 + .5) * 16 + math.floor(rgb[3] * red / 15 + .5)
  end
  if want ~= 'red' then
    for a = 0x380000, 0x3FFFF0, 2 do
      local hit = true
      for i, s in ipairs(SHADES) do if bit.band(nb.mem.u16(data, a + 2 * i - 2), 0xFFF) ~= s then hit = false; break end end
      if hit then
        lines = lines + 1; io.stderr:write(('flash| colour line at %06X\n'):format(a))
        for i, s in ipairs(SHADES) do
          local red, v = bit.rshift(s, 8), bit.band(nb.mem.u16(data, a + 2 * i - 2), 0xF000)
          put('prog_data', a + 2 * i - 2, v + shade(red), 2)
        end
      end
    end
    local fill = 0xF000 + tonumber(hex, 16)
    put('prog_opcode', FILL, fill, 2); put('prog_opcode', FILL + 2, fill, 2)
    put('prog_opcode', UNDER, 0xF000 + shade(4), 2)
    for i, a in ipairs(STEPS) do put('prog_opcode', a, rgb[i] == 15 and SUB or ADD, 2) end
    assert(nb.rom.invalidate())
  end
  io.stderr:write(('flash| %s: patched, %d colour lines\n'):format(want, lines))
end, 'flash colour')

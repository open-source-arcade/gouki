-- palette-word-order.lua -- WHICH PALETTE WORDS DOES THE SCREEN ACTUALLY DRAW? Settles VSAV's on-screen colour order.
--
--   cd ~/dev/anita/nbneo-rr && timeout 300 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/palette-word-order.lua 2>&1 | grep '^probe|'
--
-- THE QUESTION. A decoded tile pixel has a 4-bit value; which of its palette's 16 words colours it? Three readings:
--   gouki/phobos convention   word (raw ^ 0xF)   -> word 0 never drawn (transparent), word 15 drawn most
--   SFA3's measured rule      word (raw + 1)     -> word 0 never drawn, word 15 drawn
--   hardware-direct           word raw           -> word 15 never drawn (raw 15 transparent), word 0 drawn
-- THE INSTRUMENT. nbneo cannot read pixels, but nb.video.hash() reports `uniform` (every pixel identical) and
-- nb.video.set_layers can hide everything but sprites. So: paint every word of every sprite palette slot black, one
-- word index white, render one frame, and ask whether the picture is still uniform. Non-uniform = that word index is
-- drawn somewhere. Painted in BOTH the game's work-RAM staging copy (0xFF4000 + slot*0x20, palette-census.lua) and
-- the CPS graphics-RAM page palettes are uploaded from (HW_PAL) -- the first try poked only the work-RAM copy, and
-- its all-black and all-white pictures were byte-identical: that copy is not what the hardware reads.
-- CONTROLS, which must hold or nothing is concluded: all words black -> uniform; all words white -> not uniform.
local vsav = require 'lua.game.vsav'
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local FIXTURE = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local PAL_BASE, SLOTS = 0xFF4000, 32
-- [ROM] the CPS-A palette-base register 0x80410A is written 0x90C0 (#-28480, 0x000A0C) and later from 0xFF8048 (0x00176A):
-- palette uploads come from CPS graphics RAM 0x90C000, whose first 0x400 bytes are the 32 sprite palettes.
local HW_PAL = 0x90C000
local BLACK, WHITE = 0xF000, 0xFFFF

nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    assert(nb.state.load(FIXTURE)); nb.step(4)
    local base = nb.state.save_blob()
    local L0 = nb.video.layers(M)
    local VID = nb.mem.view('video', 'uint8_t*')   -- CPS graphics RAM 0x900000 (nbneo publishes CpsRam90)
    local function paint(white_word)     -- white_word: nil = all black, 'all' = all white, else one index white
      local W = vsav.view()
      -- every OTHER palette page black too (scroll layers, backdrop): pages 1..5 follow the sprite page, 0x400 each
      for o = 0x400, 6 * 0x400 - 2, 2 do
        local g = HW_PAL - 0x900000 + o
        nb.mem.set_u8(VID, g, math.floor(BLACK / 256)); nb.mem.set_u8(VID, g + 1, BLACK % 256)
      end
      for s = 0, SLOTS - 1 do
        for i = 0, 15 do
          local v = (white_word == 'all' or white_word == i) and WHITE or BLACK
          local o = PAL_BASE - vsav.WORK_BASE + s * 0x20 + i * 2           -- the game's work-RAM staging copy
          nb.mem.set_u8(W, o, math.floor(v / 256)); nb.mem.set_u8(W, o + 1, v % 256)
          local g = HW_PAL - 0x900000 + s * 0x20 + i * 2                    -- the sprite palette page itself
          nb.mem.set_u8(VID, g, math.floor(v / 256)); nb.mem.set_u8(VID, g + 1, v % 256)
        end
      end
    end
    local function picture(white_word)
      nb.state.load_blob(base)
      nb.video.set_layers(M, { mask = 0x01, sprite_mask = 0xFF })   -- sprites only
      paint(white_word); nb.step(1); paint(white_word); nb.step(1)
      local v = nb.video.hash()
      return v.uniform, v.crc
    end
    local u_black, c_black = picture(nil)
    local u_white, c_white = picture('all')
    nb.state.load_blob(base); nb.video.set_layers(M, { mask = 0x00, sprite_mask = 0x00 }); nb.step(1)
    local vn = nb.video.hash()
    say(('diagnostic: crc all-black %08X, all-white %08X (%s); every layer hidden -> uniform %s')
          :format(c_black, c_white, c_black == c_white and 'SAME: the pokes never reached the picture' or 'differ: the pokes reach it', tostring(vn.uniform)))
    -- DIFFERENTIAL, not uniformity: the all-black sprites-only picture is not blank (something non-black stays --
    -- not established what), so each test is compared with it. A word that is drawn changes the picture.
    local _, c_black2 = picture(nil)
    say(('controls: all-black twice %s; all-white %s')
          :format(c_black2 == c_black and 'identical (deterministic)' or 'DIFFER (not deterministic -- nothing concluded)',
                  c_white ~= c_black and 'differs from all-black (the pokes reach the picture)' or 'SAME (nothing concluded)'))
    if c_black2 == c_black and c_white ~= c_black then
      local drawn = {}
      for i = 0, 15 do
        local _, c = picture(i)
        drawn[#drawn + 1] = ('%d:%s'):format(i, c == c_black and '-' or 'DRAWN')
      end
      say('one word white at a time (DRAWN = the picture changed): ' .. table.concat(drawn, ' '))
    end
    nb.video.set_layers(M, { mask = L0.mask, sprite_mask = L0.sprite_mask })
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'palette word order')

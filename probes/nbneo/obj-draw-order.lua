-- obj-draw-order.lua -- WHICH SPRITE ENTRY IS ON TOP WHERE TWO OVERLAP: measured against the emulator's own picture.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_AT=20646,7218 env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 900 \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/obj-draw-order.lua 2>&1 \
--     | grep '^probe|' > order.txt && python3 tools/obj_draw_order.py order.txt
-- For each frame n of PROBE_AT (frames from power-on, attract mode -- the census's worst disputed frames), with every
-- scroll layer switched off so only sprites are drawn: the sprite list (both halves) and palette page 0 BEFORE and
-- AFTER one step, then the picture after it (nb.video.pixel, r,g,b). The pixel test is in tools/obj_draw_order.py:
-- it composes each (half, palette moment) under both overlap rules and counts agreement where the rules disagree.
-- [SOURCE nbneo-rr 443fcfb] nb.video.pixel; a load does not redraw -- nothing here loads a state.
local Obj = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-obj.lua')
local Pal = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-pal.lua')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local SLOTS = 32
local SPRITES_ONLY = 0x01   -- layer mask: bit 0 = sprites, 0x02/0x04/0x08 = scroll1/2/3 (mask 0 drew a black screen)

local function dump(tag)
  local obj, VID = nb.mem.view('obj', 'uint8_t*'), nb.mem.view('video', 'uint8_t*')
  for e in Obj.entries(obj) do
    say(('O %s %d %d %d %d %X %d %d %d %d'):format(tag, e.half, e.index, e.x, e.y, e.tile, e.w, e.h, e.flips, e.slot))
  end
  for s = 0, SLOTS - 1 do say(('Q %s %d %s'):format(tag, s, Pal.slot_hex(s, VID))) end
end

nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    local L0 = nb.video.layers(M)
    local at = {}
    for v in (os.getenv('PROBE_AT') or '20646'):gmatch('%d+') do at[#at + 1] = tonumber(v) end
    table.sort(at)
    local f = 0
    for _, n in ipairs(at) do
      while f < n - 1 do nb.step(1); f = f + 1 end
      nb.video.set_layers(M, {mask = SPRITES_ONLY, sprite_mask = L0.sprite_mask})
      say('N ' .. n)
      dump('before')
      nb.step(1); f = f + 1
      dump('after')
      for y = 0, 223 do
        local t = {}
        for x = 0, 383 do local r, g, b = nb.video.pixel(x, y); t[#t + 1] = ('%02X%02X%02X'):format(r, g, b) end
        say(('X %d %s'):format(y, table.concat(t)))
      end
      nb.video.set_layers(M, {mask = L0.mask, sprite_mask = L0.sprite_mask})
    end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'obj draw order')

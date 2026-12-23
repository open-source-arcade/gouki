-- scroll-scenes.lua -- ONE CAPTURE PER SCENE of the scroll layers, from power-on (attract mode), for stage palettes.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_BOOT=60000 env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 1800 \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/scroll-scenes.lua 2>&1 \
--     | grep '^probe|' > scenes.txt
--   python3 tools/vsav_stage_snapshots.py --in scenes.txt --write
-- A scene is (stage id 0xFF8101, CPS-B layer control 0x66). The first time a scene has held for PROBE_STEADY frames
-- (default 300), the palette RAM is dumped (Q), the game steps once, and the frame's registers, tile maps and
-- row-scroll table are dumped (G, V) -- cps2/scroll.py redraws it from exactly these (the picture uses the palette
-- of the frame before; [MEASURED] tests/test_scroll.py). Attract mode reaches stages 0x02 0x04 0x06 0x08 0x0A 0x0C
-- 0x10 in 60,000 frames, plus the title / select / story screens (stage 0x00 under several layer settings).
-- Output: C <tag> <frame> <stage> <layer control>, then that capture's Q / G / V lines; DONE.
local Scroll = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-scroll.lua')
local vsav = require 'lua.game.vsav'
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local N, STEADY = tonumber(os.getenv('PROBE_BOOT') or '60000'), tonumber(os.getenv('PROBE_STEADY') or '300')
local STAGE_ID, LAYER_CONTROL = 0xFF8101, 0x66
nb.task(function()
  local ok, err = pcall(function()
    local G = nb.mem.view('cpsb', 'uint8_t*')
    local done, cur, since = {}, nil, 0
    local f = 0
    while f < N do
      nb.step(1); f = f + 1
      local W = vsav.view()
      local key = ('%02X %02X%02X'):format(nb.mem.u8(W, STAGE_ID - vsav.WORK_BASE), nb.mem.u8(G, LAYER_CONTROL),
        nb.mem.u8(G, LAYER_CONTROL + 1))
      if key ~= cur then cur, since = key, 0 else since = since + 1 end
      if since == STEADY and not done[key] then
        done[key] = true
        local tag = ('%d'):format(f + 1)
        say(('C %s %d %s'):format(tag, f + 1, key))
        Scroll.dump_palette(say, tag)
        nb.step(1); f = f + 1
        Scroll.dump_scene(say, tag)
      end
    end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'scroll scenes')

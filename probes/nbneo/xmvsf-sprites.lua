-- xmvsf-sprites.lua: 1,200 frames of a real X-Men vs. Street Fighter match, both players mashing: work RAM and sprite RAM after every frame.
--
--   (cd <nbneo-rr checkout> && PROBE_TMP=<new dir> SDL_AUDIODRIVER=dummy SDL_VIDEODRIVER=offscreen timeout 110 ./build/nbneo-gui \
--     --set xmvsf --rom-dir <roms> --config <new dir>/nbneo.conf --state-dir <new dir> --exit-on-script-error \
--     --script <gouki>/probes/nbneo/xmvsf-sprites.lua 2>&1 | grep '^xmvsf| ')
--   python3 tools/xmvsf_sprite_check.py <new dir>/frames.bin
-- About 5 seconds and 157 MB in PROBE_TMP. PASS: "xmvsf| frames|1200"; then the tool's own line.
local ffi, vsav = require 'ffi', require 'lua.game.vsav'
local W, B = vsav.view(), 0xFF0000
local function say(s) io.stderr:write('xmvsf| ' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end
nb.task(function() local ok, err = pcall(function()
  local out = io.open(assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory') .. '/frames.bin', 'wb')
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60)
  local f, calm = 0, 0
  while f < 4000 and calm < 200 do
    local on = u8(0xFF4211) == 0x90 and u8(0xFF4611) == 0x90
    if not on and f % 60 == 0 then tap('p1 fire 1'); tap('p2 fire 1') end
    nb.step(1); f = f + 1; calm = on and u8(0xFF4060) == 0 and u8(0xFF4460) == 0 and calm + 1 or 0
  end
  local work, n = nb.mem.view('work', 'uint8_t*'); local obj, m = nb.mem.view('obj', 'uint8_t*')
  local keys, held = {'up', 'down', 'left', 'right', 'fire 1', 'fire 2', 'fire 3', 'fire 4', 'fire 5', 'fire 6'}, {}
  math.randomseed(7)
  for i = 1, 1200 do
    if i % 9 == 1 then
      for _, k in ipairs(held) do nb.unhold(k) end; held = {}
      for p = 1, 2 do for _ = 1, 2 do local k = ('p%d %s'):format(p, keys[math.random(#keys)]); held[#held + 1] = k; nb.hold(k) end end
      nb.input.commit()
    end
    nb.step(1); out:write(ffi.string(work, n), ffi.string(obj, m))
  end
  out:close(); say('frames|1200')
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmvsf-sprites')

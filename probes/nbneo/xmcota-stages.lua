-- xmcota-stages.lua: X-Men: Children of the Atom, every stage as it stands when a round begins: CPS-B registers, video RAM and work RAM.
--
--   (cd <nbneo-rr checkout> && PROBE_TMP=<new dir> PROBE_PART=0/4 NBNEO_RECORD_ON_ARRIVAL=1 SDL_AUDIODRIVER=dummy SDL_VIDEODRIVER=offscreen env -u DISPLAY \
--     timeout 110 ./build/nbneo-gui --set xmcota --rom-dir <roms> --config <new dir>/nbneo.conf --state-dir <new dir> --exit-on-script-error \
--     --script <gouki>/probes/nbneo/xmcota-stages.lua 2>&1 | grep '^xmcota| ')
--   python3 tools/xmvsf_stage_check.py --game xmcota <the dirs> [--write]
-- PASS: "xmcota| stage|<n>|frame ...|true" for each of the 12 (four parts, side by side), and stage-<n>.bin (256 + 196608 + 65536 bytes, big-endian words).
local ffi, vsav = require 'ffi', require 'lua.game.vsav'
ffi.cdef 'int usleep(unsigned int);'
local W, B, STAGE = vsav.view(), 0xFF0000, 0xFF488F
local function say(s) io.stderr:write('xmcota| ' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end
local function dump(name)                                  -- the views hold each word low byte first
  local v, n = nb.mem.view(name, 'uint8_t*'); local out = ffi.new('uint8_t[?]', n)
  for i = 0, n - 1 do out[i] = v[i % 2 == 0 and i + 1 or i - 1] end
  return ffi.string(out, n)
end
nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for stage = 0, 11 do if stage % parts == part % parts then
    assert(nb.state.load(dir .. '/select.nbs')); local f, calm = 0, 0
    while f < 4000 and calm < 60 do
      local on = u8(0xFF4800) == 4
      if not on then nb.mem.set_u8(W, STAGE - B, stage); if f % 60 == 0 then tap('p1 fire 1'); tap('p2 fire 1') end end
      nb.step(1); f = f + 1; calm = on and calm + 1 or 0
    end
    local h = io.open(('%s/stage-%d.bin'):format(dir, stage), 'wb'); h:write(dump('cpsb'), dump('video'), dump('work')); h:close()
    say(('stage|%d|frame %d|%s'):format(stage, f, tostring(calm >= 60 and u8(STAGE) == stage)))
  end end
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'xmcota-stages')

-- vsavjx-state-diff.lua -- WHICH BYTES OF THE MACHINE differ between vsavj and vsavjx, frame by frame, from one
-- loaded vsavj state. nbneo-rr's `vsavjx_room` gate hashes the whole savestate blob (`nb.state.hash()` is a CRC over
-- `nb.state.save_blob()`, shell/state/savestate.cpp `state_hash`) and says only THAT it differs; this names WHERE.
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   PROBE_MODE=record  PROBE_OUT=<scratch>/sd timeout 300 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavj  --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-state-diff.lua 2>&1 | grep '^sd|'
--   PROBE_MODE=compare PROBE_OUT=<scratch>/sd timeout 300 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf \
--     --set vsavjx --rom-dir <dir> --script ~/dev/gouki/probes/nbneo/vsavjx-state-diff.lua 2>&1 | grep '^sd|'
--   (<dir> holds vsav, vsavj, vsav2, vsavjx zips; PROBE_FRAMES=3 by default)
--
-- Record writes <out>.f<k>.blob for k = 0 (just loaded) .. FRAMES; compare reads them and prints, per region of
-- `nb.state.regions()` (the driver's own scan names), how many bytes differ and the first few, as WORK-RAM ADDRESSES
-- for CpsRamFF (the region holds 68000 words in host order, so byte address A sits at offset (A - 0xFF0000) ^ 1).
-- No input is given: the machine runs on from the fixture, which is enough to name the first divergence.
-- Wiki: "vsavjx Is Not Invisible to Stock Play".
local MODE   = os.getenv('PROBE_MODE') or 'compare'
local OUT    = assert(os.getenv('PROBE_OUT'), 'PROBE_OUT is required (a path prefix in a scratch directory)')
local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '3')
local FIX    = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local function say(s) io.stderr:write('sd| ' .. s .. '\n'); io.stderr:flush() end

local g, e = nb.state.load(FIX)
if not g then say('FAIL load ' .. FIX .. ': ' .. tostring(e)); nb.emu.quit(1); return end
local regions = nb.state.regions()
say(('set %s, mode %s, %d regions, %d frames'):format(tostring(nb.macro.state().set), MODE, #regions, FRAMES))

local function each_frame(fn)
  for k = 0, FRAMES do
    if k > 0 then nb.step(1) end
    fn(k, nb.state.save_blob(), nb.state.hash())
  end
end

if MODE == 'record' then
  each_frame(function(k, blob, h)
    local f = assert(io.open(('%s.f%d.blob'):format(OUT, k), 'wb')); f:write(blob); f:close()
    say(('f%d hash %08X'):format(k, h))
  end)
  nb.emu.quit(0); return
end

local total = 0
each_frame(function(k, blob, h)
  local f = io.open(('%s.f%d.blob'):format(OUT, k), 'rb')
  if not f then say('FAIL no recorded blob for frame ' .. k .. ' -- run PROBE_MODE=record on vsavj first'); nb.emu.quit(1) end
  local ref = f:read('*a'); f:close()
  if #ref ~= #blob then say(('FAIL f%d blob sizes differ: %d vs %d (different layouts)'):format(k, #ref, #blob)); nb.emu.quit(1) end
  local nd = 0
  for _, r in ipairs(regions) do
    local diffs = {}
    for i = r.offset + 1, r.offset + r.bytes do
      if ref:byte(i) ~= blob:byte(i) then diffs[#diffs + 1] = i - 1 - r.offset end
    end
    if #diffs > 0 then
      nd = nd + #diffs
      local show = {}
      for j = 1, math.min(#diffs, 8) do
        local o = diffs[j]
        local where = (r.name == 'CpsRamFF') and ('%06X'):format(0xFF0000 + bit.bxor(o, 1)) or ('+%X'):format(o)
        show[#show + 1] = ('%s %02X->%02X'):format(where, ref:byte(r.offset + o + 1), blob:byte(r.offset + o + 1))
      end
      say(('f%d %-20s %4d byte(s) differ: %s'):format(k, r.name, #diffs, table.concat(show, ', ')))
    end
  end
  total = total + nd
  say(('f%d hash %08X, %d byte(s) differ from the recorded set'):format(k, h, nd))
end)
say(total == 0 and 'IDENTICAL over every frame' or ('DIFFERS: %d byte-frames'):format(total))
nb.emu.quit(0)

-- name-plates.lua: what the machine draws with sprites in the top of the screen during a fight: the names beside the life bars.
--   PROBE_STATE=<fight.nbs> (or, for sfa3, PROBE_ID=<character number>) ./nbneo-gui --set <game> --rom-dir <roms> --script probes/nbneo/name-plates.lua 2>&1 | grep -a '^plate|' > <number>.txt
--   (NBNEO_RECORD_ON_ARRIVAL=1 so that it does not start paused.) A few seconds from a saved fight, about 25 from power on.
--   PASS: no ERR line, a "plate|done" line, and python3 tools/name_plates.py --check exits 0 on what they wrote.
-- plate|O|x|y|tile|width|height|flips|palette slot|half of the list   an entry of the sprite list with its top above line 72
-- plate|X|y|384 pixels, rrggbb                       the picture, lines 0 to 71
local dir = os.getenv('PROBE_DIR') or debug.getinfo(1, 'S').source:match('^@(.*)/')
local Obj = dofile(dir .. '/lib/cps2-obj.lua')
local function say(s) io.stderr:write('plate|' .. s .. '\n'); io.stderr:flush() end
local STATE, WANT = os.getenv('PROBE_STATE'), tonumber(os.getenv('PROBE_ID') or 0)
local held = {}
local function hold(l) for _, k in ipairs(held) do nb.unhold(k) end; held = l; for _, k in ipairs(l) do nb.hold(k) end; nb.input.commit() end
local function boot()                                   -- as sfa3-throws.lua does it
  local W, B, P = require('lua.game.vsav').view(), 0xFF0000, {0xFF8400, 0xFF8800}
  local function u16(a) return nb.mem.u16(W, a - B) end
  local keys, n = {'p1 coin', 'p1 start', 'p2 coin', 'p2 start', 'p1 fire 1', 'p2 fire 1'}, 0
  while not (u16(0xFF8004) == 4 and u16(0xFF8008) == 6 and u16(P[1] + 4) == 0x200 and u16(P[2] + 4) == 0x200) do
    n = n + 1; assert(n < 2600, 'no fight')
    if u16(0xFF8004) == 2 or n < 700 then if n > 300 and n % 30 == 0 then hold({keys[(n / 30) % 6 + 1]}) elseif n % 30 == 4 then hold({}) end end
    if u16(P[1] + 4) == 0x404 or u16(0xFF8004) == 4 and u16(0xFF8008) == 4 then nb.mem.set_u8(W, P[1] + 0x102 - B, WANT) end
    nb.step(1)
  end
  hold({}); nb.step(90)
end
nb.task(function()
  local ok, e = pcall(function()
    if STATE then nb.step(1); assert(nb.state.load(STATE)); nb.step(3) else boot() end
    for o in Obj.entries(nb.mem.view('obj', 'uint8_t*')) do if o.y < 72 then say(('O|%d|%d|%X|%d|%d|%d|%d|%d'):format(o.x, o.y, o.tile, o.w, o.h, o.flips, o.slot, o.half)) end end
    for y = 0, 71 do local t = {}; for x = 0, 383 do t[#t + 1] = ('%02X%02X%02X'):format(nb.video.pixel(x, y)) end; say(('X|%d|%s'):format(y, table.concat(t))) end
    say('done')
  end)
  if not ok then say('ERR|' .. tostring(e)) end
  nb.emu.quit(0)
end, 'name plates')

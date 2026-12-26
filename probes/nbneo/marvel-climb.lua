-- The two Marvel games (PROBE_GAME=xmcota or xmvsf): how far each layer of each stage moves while the screen follows a super jump upwards.
--   PROBE_LAYERS="<the three addresses of [stage.work] in game.toml>" PROBE_WAIT=<150 xmcota, 700 xmvsf> PROBE_PART=0/4 PROBE_TMP=<new dir> NBNEO_RECORD_ON_ARRIVAL=1 ./nbneo-gui --set <game> --rom-dir <roms> --script probes/nbneo/marvel-climb.lua 2>&1 | grep -a '^climb|\|^limits|'
--   grep -ah '^climb|' <all of them> | sort -t'|' -k2,2n > games/<game>/sources/climb.txt ; python3 tools/marvel_climb.py
-- limits|stage|which object is the camera (address)|four words at its +0x70: how far left, right, up and down it goes
-- climb|stage|x,y of the 8 px layer|16 px|32 px|the camera       one line for every place they were seen in, in order; the first is before the jump
-- PROBE_DUMP=<how high above the ground, 368>: instead, player one is held up there and stage-<n>.bin written, for python3 tools/marvel_climb.py --top <game> <the dirs>. top|stage|as climb
-- PASS: every stage has lines, and tools/marvel_climb.py exits 0. Player one jumps straight up from down.
local vsav = require 'lua.game.vsav'
local W, B, GAME = vsav.view(), 0xFF0000, os.getenv('PROBE_GAME')
local G = ({xmcota = {stage = 0xFF488F, last = 11, on = function(u8) return u8(0xFF4800) == 4 end}, xmvsf = {stage = 0xFF5113, last = 10, on = function(u8) return u8(0xFF4211) == 0x90 and u8(0xFF4611) == 0x90 end}})[GAME]
local function say(s) io.stderr:write(s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function tap(k, n) nb.hold(k); nb.input.commit(); nb.step(n or 3); nb.unhold(k); nb.input.commit(); nb.step(4) end
local function bytes(name)                                 -- the views hold each word low byte first
  local ffi = require 'ffi'; local v, n = nb.mem.view(name, 'uint8_t*'); local out = ffi.new('uint8_t[?]', n)
  for i = 0, n - 1 do out[i] = v[i % 2 == 0 and i + 1 or i - 1] end
  return ffi.string(out, n)
end
nb.task(function() local ok, err = pcall(function()
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local dir = assert(os.getenv('PROBE_TMP'), 'PROBE_TMP: a new directory')
  local at = {}; for a in assert(os.getenv('PROBE_LAYERS'), 'PROBE_LAYERS: the three addresses of [stage.work]'):gmatch('%S+') do at[#at + 1] = tonumber(a) end
  local camera = at[1]
  local function places() local t = {}; for _, a in ipairs({at[1], at[2], at[3], camera}) do t[#t + 1] = nb.mem.u16(W, a + 12 - B) + 64 .. ',' .. nb.mem.u16(W, a + 16 - B) + 16 end; return table.concat(t, '|') end
  nb.step(700); for _ = 1, 2 do tap('p1 coin', 5); nb.step(20); tap('p2 coin', 5); nb.step(20) end
  tap('p1 start'); nb.step(10); tap('p2 start'); nb.step(60); nb.state.save(dir .. '/select.nbs')
  for stage = 0, G.last do if stage % parts == part % parts then
    assert(nb.state.load(dir .. '/select.nbs')); local f, calm = 0, 0
    while f < 4000 and calm < 60 do
      local on = G.on(u8)
      if not on then nb.mem.set_u8(W, G.stage - B, stage); if f % 60 == 0 then tap('p1 fire 1'); tap('p2 fire 1') end end
      nb.step(1); f = f + 1; calm = on and calm + 1 or 0
    end
    if calm >= 60 then
      nb.step(tonumber(os.getenv('PROBE_WAIT') or 150)); local seen = {}                      -- the round is announced first, and nobody moves
      for _, a in ipairs(at) do if nb.mem.u16(W, a + 0x72 - B) > 0 then camera = a end end
      say(('limits|%d|%X|%d,%d,%d,%d'):format(stage, camera, nb.mem.u16(W, camera + 0x70 - B), nb.mem.u16(W, camera + 0x72 - B), nb.mem.u16(W, camera + 0x74 - B), nb.mem.u16(W, camera + 0x76 - B)))
      say(('climb|%d|%s'):format(stage, places())); seen[places()] = true
      if os.getenv('PROBE_DUMP') then                                                             -- held up there until the screen has arrived
        local ground = nb.mem.u16(W, 0xFF4010 - B); nb.hold('p1 up'); nb.input.commit(); nb.step(12); nb.unhold('p1 up'); nb.input.commit()
        for _ = 1, 90 do nb.mem.set_u16(W, 0xFF4010 - B, bit.band(ground - tonumber(os.getenv('PROBE_DUMP')), 0xFFFF)); nb.step(1) end
        local h = io.open(('%s/stage-%d.bin'):format(dir, stage), 'wb'); h:write(bytes('cpsb'), bytes('video'), bytes('work')); h:close()
        say(('top|%d|%s'):format(stage, places())); nb.act.fire('shell.screenshot'); nb.step(80); goto next
      end
      nb.hold('p1 down'); nb.input.commit(); nb.step(4); nb.unhold('p1 down'); nb.hold('p1 up'); nb.input.commit(); nb.step(6); nb.unhold('p1 up'); nb.input.commit()
      for _ = 1, 160 do nb.step(1); local p = places(); if not seen[p] then seen[p] = true; say(('climb|%d|%s'):format(stage, p)) end end
    end
    ::next::
  end end
end); if not ok then say('ERR ' .. tostring(err)) end; nb.emu.quit(0) end, 'climb')

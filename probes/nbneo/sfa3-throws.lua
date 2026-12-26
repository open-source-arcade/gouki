-- sfa3-throws.lua: Street Fighter Alpha 3: which box a normal throw tests, and from how far it takes a standing opponent.
--   PROBE_ID=<character number> ./nbneo-gui --set sfa3 --rom-dir <roms> --script probes/nbneo/sfa3-throws.lua 2>&1 | grep -a '^throw|' > <number>.txt      # about 25 seconds
--   (NBNEO_RECORD_ON_ARRIVAL=1 so that it does not start paused.) It boots, lets both sides pick, writes the character number while the fight loads.
--   PASS: no ERR line, a "throw|...|done" line, and python3 tools/sfa3_throws.py exits 0 on what all of them wrote.
-- throw|character|against|punches or kicks|row of the attack table|x of the opponent from the thrower, y the same|yes or no|turned (+0x0B)|the opponent's push box id (+0xCB), turned
-- One line for each time the game runs the test at 0x02E3FE: what it was given, read as it starts, and whether it threw.
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM
local W, B = vsav.view(), 0xFF0000
local P, WANT = {0xFF8400, 0xFF8800}, tonumber(os.getenv('PROBE_ID') or 0)
local function say(s) io.stderr:write('throw|' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local held = {}
local function hold(l) for _, k in ipairs(held) do nb.unhold(k) end; held = l; for _, k in ipairs(l) do nb.hold(k) end; nb.input.commit() end
nb.task(function()
  local ok, e = pcall(function()
    local keys, n = {'p1 coin', 'p1 start', 'p2 coin', 'p2 start', 'p1 fire 1', 'p2 fire 1'}, 0
    while not (u16(0xFF8004) == 4 and u16(0xFF8008) == 6 and u16(P[1] + 4) == 0x200 and u16(P[2] + 4) == 0x200) do
      n = n + 1; assert(n < 2600, 'no fight')
      if u16(0xFF8004) == 2 or n < 700 then if n > 300 and n % 30 == 0 then hold({keys[(n / 30) % 6 + 1]}) elseif n % 30 == 4 then hold({}) end end
      if u16(P[1] + 4) == 0x404 or u16(0xFF8004) == 4 and u16(0xFF8008) == 4 then nb.mem.set_u8(W, P[1] + 0x102 - B, WANT) end
      nb.step(1)
    end
    hold({}); nb.step(30)                                 -- the announcer still talks: not before a held direction moves the character
    for t = 1, 400 do local x = u16(P[1] + 0x10); hold({'p1 left'}); nb.step(6); hold({}); if u16(P[1] + 0x10) ~= x then break end; assert(t < 400, 'nobody can move') end
    nb.step(20)
    local tests = {}
    nb.dbg.on_exec(0x02E3FE, function(_, f)
      local r = nb.dbg.regs(f); if r.a[6] % 0x1000000 ~= P[1] then return end
      tests[#tests + 1] = ('%d|%d,%d|%%s|%d|%d,%d'):format(r.d[0] % 256, u16(P[2] + 0x10) - u16(P[1] + 0x10), u16(P[2] + 0x14) - u16(P[1] + 0x14), u8(P[1] + 0x0B), u8(P[2] + 0xCB), u8(P[2] + 0x0B))
    end)
    nb.state.save('a3-throws.nbs')
    say(('%d|char'):format(u8(P[1] + 0x102)))
    for d = 16, 110 do for i, b in ipairs({{'p1 fire 1', 'p1 fire 2'}, {'p1 fire 4', 'p1 fire 5'}}) do
      assert(nb.state.load('a3-throws.nbs')); local x = 640; nb.mem.set_u16(W, P[1] + 0x10 - B, x - math.floor(d / 2)); nb.mem.set_u16(W, P[2] + 0x10 - B, x + math.ceil(d / 2)); hold({}); nb.step(6)
      tests = {}; hold({'p1 right'}); nb.step(1); hold({'p1 right', b[1], b[2]}); nb.step(3); hold({}); nb.step(3)
      for _ = 1, 24 do if #tests > 0 then break end; nb.step(1) end      -- characters 21 and 25 reach out first and test later
      nb.step(1); local yes = u8(P[2] + 0x67) > 0
      for k, t in ipairs(tests) do say(('%d|%d|%s|%s'):format(WANT, u8(P[2] + 0x102), i == 1 and 'punches' or 'kicks', t:format(yes and k == #tests and 'yes' or 'no'))) end
    end end
    say(WANT .. '|done')
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'throws')

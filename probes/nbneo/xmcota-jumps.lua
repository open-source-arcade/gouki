-- X-Men: Children of the Atom: the plain jumps of a character, straight up, forward and back, and how early and how late in each an attack can be pressed.
--   Run probes/nbneo/xmcota-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against another who stands). Once per character,
--   PROBE_TMP=<that directory> NBNEO_RECORD_ON_ARRIVAL=1 ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-jumps.lua 2>&1 | grep -a '^jump\|^ERR'
--   all of it, sorted by character: the jump| lines are games/xmcota/sources/jumps.txt, the jumptiming| lines jump-timing.txt; then python3 tools/xmcota_jumps.py --list
--   PASS: 21 lines per character and no ERR, the same text a second time; python3 tools/xmcota_jumps.py exits 0 once the attacks are recorded too.
-- Tick 1 is the first one the jump is not standing any more; up is held for 5 ticks. Everything is read as the hit pass starts [ROM 0x014F4A].
-- jump|character|direction as on the numeric pad, facing right|dx,height of every tick from the one up goes down on
-- jumptiming|character|jump|button|land=first tick on the ground when nothing is pressed|early=first press that gives an attack in the air|late=last press that does|
--   last=for that press and the 15 before it: ticks from the press to the landing:frame record on the last tick in the air|came=what the attack is, group-number, pressed early, late
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')      -- memory and inputs; none of its addresses
local W, B, P, say, u8, u16, s16, u32 = X.W, X.B, X.P, X.say, X.u8, X.u16, X.s16, X.u32
local FLOOR, now = 468, nil
local KEY = {['8'] = {'p1 up'}, ['9'] = {'p1 up', 'p1 right'}, ['7'] = {'p1 up', 'p1 left'}}
local NAME = {['8'] = 'up', ['9'] = 'forward', ['7'] = 'back'}
local IN_AIR = {[17] = true, [18] = true, [19] = true}
local function look() local p = P[1]; now = {x = s16(p + 0x0C), y = FLOOR - s16(p + 0x10), g = u8(p + 0x56) / 2, n = u8(p + 0x57) / 2, r = u32(p + 0x34), c = u16(p + 0x06) * 256 + u8(p + 0xA0)} end
local function step() nb.mem.set_u8(W, 0xFF4824 - B, 0); nb.mem.set_u16(W, P[1] + 0x10A - B, 2); nb.mem.set_u16(W, P[2] + 0x10A - B, 2)
  nb.mem.set_u16(W, P[2] + 0x0C - B, s16(P[1] + 0x0C) + 200); nb.step(1) end
local moment
-- one jump; the button goes down on tick `at` for 2 ticks. -> path, landing tick, first tick with an attack, what it is, record on the last tick in the air
local function run(way, button, at)
  assert(nb.state.load(moment)); X.hold(); local x0, path, flew, shows, came, record, land = s16(P[1] + 0x0C), {}, false, nil, nil, nil, nil
  for t = 1, 100 do
    local keys = {}; if t <= 5 then for _, k in ipairs(KEY[way]) do keys[#keys + 1] = k end end
    if at and t >= at and t < at + 2 then keys[#keys + 1] = 'p1 fire ' .. button end
    X.hold(keys); step(); path[t] = ('%d,%d'):format(now.x - x0, now.y)
    if now.y > 0 then flew = true; record = now.r; if not shows and now.c >= 0x20 then shows, came = t, now.g .. '-' .. now.n end
    elseif flew then land = land or t; if at then break elseif t > land + 3 then break end end
  end
  return path, land, shows, came, record
end
nb.task(function() local ok, e = pcall(function()
  nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.dbg.on_exec(0x014F4A, look); X.hold()
  nb.mem.set_u16(W, P[1] + 0x0C - B, 284); for _ = 1, 40 do step() end
  moment = os.getenv('PROBE_TMP') .. '/jumps.nbs'; assert(nb.state.save(moment)); local id = u16(P[1] + 0x50) / 2
  for _, way in ipairs({'8', '9', '7'}) do
    local path, land = run(way); say(('jump|%d|%s|%s'):format(id, way, table.concat(path, ' ')))
    for button, name in ipairs({'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}) do
      local early, late, first, final, last = nil, nil, nil, nil, {}
      for at = 1, 20 do local _, _, shows, came = run(way, button, at); if shows and shows <= at + 3 then early, first = at, came; break end end
      for at = land + 1, 1, -1 do
        local _, down, shows, came, record = run(way, button, at)
        if late or shows then late, final = late or at, final or came; last[#last + 1] = ('%d:%06X'):format(down - at, record); if #last == 16 then break end end
      end
      say(('jumptiming|%d|%s|%s|land=%d|early=%s|late=%s|last=%s|came=%s,%s'):format(id, NAME[way], name, land, early or '-', late or '-', table.concat(last, ' '), first or '-', final or '-'))
    end
  end
end); if not ok then say('ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'jumps')

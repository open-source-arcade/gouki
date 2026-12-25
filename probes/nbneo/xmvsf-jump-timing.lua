-- X-Men vs. Street Fighter: how early and how late in a jump can an attack be pressed? Read by cps2/viewer/xmvsf.py (presses), checked by tests/test_xmvsf_air.py
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu). Once per character,
--   PROBE_TMP=<that directory> ./nbneo-gui --set xmvsf --rom-dir <roms> --script probes/nbneo/xmvsf-jump-timing.lua 2>&1 | grep -a '^jumptiming|'   # under a minute
--   all of it, sorted by character, is games/xmvsf/sources/jump-timing.txt
--   PASS: 18 lines per character and no ERR, the same text a second time, and Ryu's "up" lands on tick 49 with nothing pressed.
-- Tick 1 is the first one with up held (for 5 ticks). The button goes down on the tick tried and stays down for 2.
-- jumptiming|character|jump|button|land=first tick on the ground when nothing is pressed|early=first press that gives an attack in the air|late=last press that does|
--   last=for that press and the 15 before it: ticks from the press to the landing:frame record on the last tick in the air
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local W, P, B = X.W, X.P, X.B
local KEY = {up = {'p1 up'}, forward = {'p1 up', 'p1 right'}, back = {'p1 up', 'p1 left'}}
local function run(jump, button, at)                                       -- -> first tick with an attack in the air, landing tick, record on the last tick in the air
  assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); X.hold()
  nb.mem.set_u16(W, P[1] + 0x0C - B, 384); nb.mem.set_u16(W, P[2] + 0x0C - B, 584); for _ = 1, 40 do X.step() end
  local shows, record, flew
  for t = 1, 90 do
    local keys = {}; if t <= 5 then for _, k in ipairs(KEY[jump]) do keys[#keys + 1] = k end end
    if at and t >= at and t < at + 2 then keys[#keys + 1] = 'p1 fire ' .. button end
    X.hold(keys); X.step(); nb.mem.set_u16(W, P[2] + 0x0C - B, X.s16(P[1] + 0x0C) + 200)
    local up = X.u8(P[1] + 0xA4) == 4
    if up then flew = true; record = X.u32(P[1] + 0x34); if not shows and X.u8(P[1] + 0xA0) == 0x28 then shows = t end
    elseif flew then return shows, t, record end
  end
end
nb.task(function() local ok, e = pcall(function()
  nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.step(2)
  local id = X.u16(P[1] + 0x52) / 2
  for _, jump in ipairs({'up', 'forward', 'back'}) do
    local _, land = run(jump)
    for button = 1, 6 do
      local early, late, rest = nil, nil, {}
      for t = 1, 14 do if (run(jump, button, t)) then early = t; break end end
      for t = land + 1, land - 30, -1 do
        local shows, down, record = run(jump, button, t)
        if shows then late = late or t; rest[#rest + 1] = ('%d:%06X'):format(down - t, record); if #rest == 16 then break end end
      end
      X.say(('jumptiming|%d|%s|%s|land=%d|early=%s|late=%s|last=%s'):format(id, jump, ({'LP', 'MP', 'HP', 'LK', 'MK', 'HK'})[button], land, early or '-', late or '-', table.concat(rest, ' ')))
    end
  end
end); if not ok then X.say('jumptiming|ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'jump-timing')

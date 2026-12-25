-- X-Men vs. Street Fighter: the plain jump of a character, straight up, forward and back.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu). Then, once per character,
--   PROBE_TMP=<that directory> ./nbneo-gui --set xmvsf --rom-dir <roms> --script probes/nbneo/xmvsf-jumps.lua 2>&1 | grep -a '^jump|'   # 3 s
--   all of it, sorted by character and direction, is games/xmvsf/sources/jumps.txt; then python3 tools/xmvsf_jumps.py --names
--   PASS: three lines and no ERR; Ryu straight up is 103 pixels high and lands on tick 49.
-- jump|character|direction as on the numeric pad, facing right|dx,height of every tick, the first is the one up is pressed on
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local P, W = X.P, X.W
nb.task(function() local ok, e = pcall(function()
  nb.step(60)
  for _, dir in ipairs({'7', '8', '9'}) do
    assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); X.hold()
    nb.mem.set_u16(W, 0x400C, 420); nb.mem.set_u16(W, 0x440C, 620); for _ = 1, 40 do X.step() end           -- 200 apart, as in the recording of the moves
    local x0, out = X.s16(P[1] + 0x0C), {}
    for t = 1, 70 do
      X.hold(t <= 5 and ({['7'] = {'p1 up', 'p1 left'}, ['8'] = {'p1 up'}, ['9'] = {'p1 up', 'p1 right'}})[dir] or {}); X.step()
      nb.mem.set_u16(W, 0x440C, X.s16(P[1] + 0x0C) + 200)
      out[#out + 1] = ('%d,%d'):format(X.s16(P[1] + 0x0C) - x0, X.FLOOR - X.s16(P[1] + 0x10))
    end
    X.say(('jump|%d|%s|%s'):format(X.u16(P[1] + 0x52) / 2, dir, table.concat(out, ' ')))
  end
end); if not ok then X.say('ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'jumps')

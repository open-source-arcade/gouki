-- X-Men vs. Street Fighter: what else a character can do with a jump: the super jump, a second jump, dashes in the air.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu). Then, once per character,
--   PROBE_TMP=<that directory> ./nbneo-gui --set xmvsf --rom-dir <roms> --script probes/nbneo/xmvsf-air.lua 2>&1 | grep -a '^air|'   # 5 s
--   all of it, sorted, is games/xmvsf/sources/air-moves.txt; then python3 tools/xmvsf_air.py
--   PROBE_STEER=1: the super jumps with a direction held from the end of the input on instead; that is games/xmvsf/sources/super-jump-steering.txt
--   PASS: one line for each of WAYS and no ERR; Ryu's "up" is 103 pixels high and lands on tick 49, his "super" goes higher, his "twice" is the same as "up".
-- air|character|what|input tick of the second part|dx,height:record*ticks of every tick, the first is the one the first input is on
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local P, W = X.P, X.W
local KEY = { ['8'] = {'p1 up'}, ['9'] = {'p1 up', 'p1 right'}, ['7'] = {'p1 up', 'p1 left'}, ['6'] = {'p1 right'}, ['4'] = {'p1 left'}, ['2'] = {'p1 down'}, ['3'] = {'p1 down', 'p1 right'}, ['1'] = {'p1 down', 'p1 left'}, ['5'] = {} }
-- name, the first part, the second part (begun on each of three ticks): { direction, ticks }. Two punches in the air were tried with every direction too: a plain attack for all 18
local TAP = function(d) return { { d, 2 }, { '5', 2 }, { d, 3 } } end
local WAYS = {
  { 'up', { { '8', 5 } } }, { 'forward', { { '9', 5 } } }, { 'back', { { '7', 5 } } },
  { 'super', { { '2', 2 }, { '8', 5 } } }, { 'super-forward', { { '2', 2 }, { '9', 5 } } }, { 'super-back', { { '2', 2 }, { '7', 5 } } },
  { 'twice', { { '8', 5 } }, { { '8', 5 } } }, { 'twice-forward', { { '9', 5 } }, { { '9', 5 } } }, { 'thrice', { { '8', 5 } }, { { '8', 4 }, { '5', 12 }, { '8', 5 } } },
  { 'dash-forward', { { '8', 5 } }, TAP('6') }, { 'dash-back', { { '8', 5 } }, TAP('4') }, { 'dash-up', { { '8', 5 } }, TAP('8') }, { 'dash-down', { { '8', 5 } }, TAP('2') } }
if os.getenv('PROBE_STEER') then WAYS = {}; for _, w in ipairs({ { 'super', '8' }, { 'super-forward', '9' }, { 'super-back', '7' } }) do for _, d in ipairs({ { 'away', '4' }, { 'toward', '6' } }) do
  WAYS[#WAYS + 1] = { w[1] .. '+' .. d[1], { { '2', 2 }, { w[2], 5 }, { d[2], 80 } } } end end
else WAYS[#WAYS + 1] = { 'ground-dash-forward', TAP('6') }; WAYS[#WAYS + 1] = { 'ground-dash-back', TAP('4') } end
nb.task(function() local ok, e = pcall(function()
  nb.step(60)
  for _, way in ipairs(WAYS) do for _, from in ipairs(way[3] and { 14, 24, 34 } or { 0 }) do
    assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); X.hold()
    nb.mem.set_u16(W, 0x400C, 420); nb.mem.set_u16(W, 0x440C, 620); for _ = 1, 40 do X.step() end
    local list = {}
    for _, p in ipairs(way[2]) do for _ = 1, p[2] do list[#list + 1] = KEY[p[1]] end end
    if way[3] then while #list < from do list[#list + 1] = {} end; for _, p in ipairs(way[3]) do for _ = 1, p[2] do list[#list + 1] = KEY[p[1]] end end end
    local x0, out, down = X.s16(P[1] + 0x0C), {}, 0
    for t = 1, 220 do
      X.hold(list[t] or {}); X.step()
      nb.mem.set_u16(W, 0x440C, X.s16(P[1] + 0x0C) + 200)
      local h = X.FLOOR - X.s16(P[1] + 0x10)
      out[#out + 1] = ('%d,%d:%06X'):format(X.s16(P[1] + 0x0C) - x0, h, X.u32(P[1] + 0x34))
      down = h <= 0 and down + 1 or 0; if t > #list + 20 and down > 24 then break end
    end
    X.say(('air|%d|%s|%d|%s'):format(X.u16(P[1] + 0x52) / 2, way[1], from, X.runs(out)))
  end end
end); if not ok then X.say('air|ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'air')

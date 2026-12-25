-- X-Men vs. Street Fighter: two moves against each other, at random distances and times, for tests/test_xmvsf_compare.py.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu).
--   PROBE_TMP=<that directory> PROBE_COUNT=60 PROBE_SEED=1 PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt ./nbneo-gui --set xmvsf
--     --rom-dir <roms> --script probes/nbneo/xmvsf-matchups.lua 2>&1 | grep -a '^clash|'   # about 10 s; once per character
--   grep -ah '^clash|' part?.txt | sort -t'|' -k2,2n -s > games/xmvsf/sources/matchups.txt
--   PASS: PROBE_COUNT lines and no ERR; over a third of them name a tick in hit=. All "-" would mean that nothing was pressed.
-- clash|character|move|ground or air|button|Ryu's move|ground or air|button|S=first tick of each move|x=where each stood on the tick before, or for who only stands until a normal, before the first move|
--   y=height on that first tick|cam=left edge of the screen on that first tick|hit=first tick each lost health or was caught, - = never|
--   before=where each stood on the tick before that, and the left edge of the screen
-- PROBE_ON=1: it goes on until both can act again, and two more fields say what each did from the contact on, as in xmvsf-contacts.lua.
--   A last one, then=, has the later hits (six at most): tick:who lost health, 1 or 2:where each stood on the tick before.
-- PROBE_WALLS=1: one of the two at the end of the stage, or 30 pixels from it, instead of both around its middle.
-- The first field is 5/6 when player two is not Ryu but character 6 (xmvsf-specials.lua with PROBE_OTHER=6).
--   games/xmvsf/sources/armour-matchups.txt is everybody against 6 and 13 with PROBE_ON=1 PROBE_COUNT=30 PROBE_SEED=733.
--   PASS: in over 50 lines the one hit goes on without 36, 2E or 22. Zangief's own grabs count as being caught here: their armour is in xmvsf-armour.lua.
--   games/xmvsf/sources/goes-on-matchups.txt is everybody against 6 alone, PROBE_COUNT=110 PROBE_SEED=904. PASS: in over 30 lines then= names player 1 (hit back).
-- "Standing still" is a move that is never made. One tick a frame (0xFF5118 = 0). Player one is on the left. Stops at the first contact.
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local W, B, P, FLOOR, say, u8, u16, s16, objects, moves, script, hold, step, busy = X.W, X.B, X.P, X.FLOOR, X.say, X.u8, X.u16, X.s16, X.objects, X.moves, X.script, X.hold, X.step, X.busy
local seed = tonumber(os.getenv('PROBE_SEED') or 1)
local function rnd(n) seed = (seed * 1103515245 % 2147483648 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end

local function clash(id, a, b, apart, late)
  assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); hold()
  local wall = os.getenv('PROBE_WALLS') and (rnd(2) == 1 and 1 or 2); local gone = wall and rnd(3) == 1 and 30 or 0
  local x1 = wall == 1 and 21 + gone or wall == 2 and 747 - gone - apart or 384 - math.floor(apart / 2)
  for _ = 1, wall and 130 or 1 do nb.mem.set_u16(W, P[1] + 0x0C - B, x1); nb.mem.set_u16(W, P[2] + 0x0C - B, x1 + apart); if wall then step() end end
  for _ = 1, 40 do step() end
  local s = {script(1, a, math.max(0, -late)), script(2, b, math.max(0, late))}; local mv, S, x, y, hit, was, cam = {a, b}, {}, {}, {}, {}, {}, nil
  local last, before, after; local later = {}
  local idle, health = 0, {u8(P[1] + 0x211), u8(P[2] + 0x211)}
  for i = 1, 2 do was[i] = {s16(P[i] + 0x0C), s16(P[i] + 0x10)} end
  for t = 1, 520 do
    hold(s[1][t] or {}, s[2][t] or {}); step(); local from = {was[1][1], was[2][1]}
    for i, p in ipairs(P) do
      local g = u8(p + 0x60) / 2
      if u8(p + 0x211) < health[i] or g >= 14 and g <= 18 then hit[i] = hit[i] or t
      elseif mv[i] and not S[i] and t > math.max(0, i == 1 and -late or late) + (mv[i][2] == 'air' and X.wait(mv[i]) or 0) and (g >= 19 or g >= 8 and (#mv[i][3] == 1 or mv[i][3]:match('^%d/%d+$')) and g <= 13) then
        S[i], x[i], y[i] = t, x[i] or was[i][1], FLOOR - s16(p + 0x10); cam = cam or s16(0xFFFA96) + 64
        local o = 3 - i; if not x[o] and (not mv[o] or #mv[o][3] == 1 and mv[o][2] == 'ground') then x[o] = from[o] end   -- who only stands: before the first pushes them
      end
      was[i] = {s16(p + 0x0C), s16(p + 0x10)}
    end
    if hit[1] or hit[2] then before = last; after = {{X.word(P[1])}, {X.word(P[2])}}; break end
    last = ('%d,%d,%d'):format(was[1][1], was[2][1], s16(0xFFFA96) + 64)
    idle = u8(P[1] + 0x60) == 0 and u8(P[2] + 0x60) == 0 and t > math.max(#s[1], #s[2]) + 5 and not busy() and idle + 1 or 0
    if idle > 20 then break end
  end
  if after and os.getenv('PROBE_ON') then                  -- on until both can act again
    local quiet, t = 0, math.max(hit[1] or 0, hit[2] or 0); for i, p in ipairs(P) do health[i] = u8(p + 0x211) end
    for k = 1, 400 do hold(s[1][t + k] or {}, s[2][t + k] or {}); step()
      for i, p in ipairs(P) do after[i][k + 1] = X.word(p); local h = u8(p + 0x211)
        if h < health[i] and t + k > math.max(hit[1] or 0, hit[2] or 0) and #later < 6 then later[#later + 1] = ('%d:%d:%d:%d'):format(t + k, i, was[1][1], was[2][1]) end; health[i] = h end
      for i, p in ipairs(P) do was[i] = {s16(p + 0x0C), s16(p + 0x10)} end
      quiet = u8(P[1] + 0xA0) == 0 and u8(P[2] + 0xA0) == 0 and k + t > math.max(#s[1], #s[2]) and not busy() and quiet + 1 or 0; if quiet > 6 then break end
    end
  end
  for i = 1, 2 do x[i] = x[i] or was[i][1]; y[i] = y[i] or 0 end
  local still = {'Standing still', 'ground', '', '-'}; a, b = a or still, b or still
  say(('clash|%s|%s|%s|%s|%s|%s|%s|S=%s,%s|x=%d,%d|y=%d,%d|cam=%s|hit=%s,%s|before=%s'):format(id, a[1], a[2], a[4], b[1], b[2], b[4], S[1] or '-', S[2] or '-', x[1], x[2], y[1], y[2], cam or '-', hit[1] or '-', hit[2] or '-', before or '-') .. (after and os.getenv('PROBE_ON') and '|' .. X.runs(after[1]) .. '|' .. X.runs(after[2]) .. '|then=' .. (#later > 0 and table.concat(later, ' ') or '-') or ''))
end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.step(2)
    local id = u16(P[1] + 0x52) / 2; seed = seed * 7919 + id * 104729
    local other = u16(P[2] + 0x52) / 2; local mine, ryus = moves(id), moves(other); if other ~= 9 then id = ('%d/%d'):format(id, other) end
    local only = os.getenv('PROBE_ONLY')                     -- names of moves, |A|B|: both sides make one of these
    if only then for _, l in ipairs({mine, ryus}) do for i = #l, 1, -1 do if not only:find('|' .. l[i][1] .. '|', 1, true) then table.remove(l, i) end end end end
    if #mine > 0 then for _ = 1, tonumber(os.getenv('PROBE_COUNT') or 60) do
      local a, b = mine[rnd(#mine)], (only or rnd(4) > 1) and ryus[rnd(#ryus)] or nil
      clash(id, a, b, (only and 150 or 50) + rnd(only and 180 or 250), rnd(61) - 31)
    end end
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'matchups')

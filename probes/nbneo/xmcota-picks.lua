-- X-Men: Children of the Atom: random buttons, and what every field of the fighter held each time the game chose a normal attack, for tools/xmcota_decisions.py.
--   PROBE_TMP=<the directory of one character that xmcota-specials.lua left its fight.nbs in> PROBE_FIELDS="$(python3 tools/xmcota_decisions.py --fields)" PROBE_SEED=1 NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-picks.lua 2>&1 | grep -a '^pick|\|^ERR'      # once per character, about 20 s
--   all of them, sort -u, are games/xmcota/sources/picks.txt
--   PASS: no ERR, the same twice, over 50 lines per character for player one; then python3 tools/xmcota_decisions.py exits 0.
-- pick|character|field=value ...|animation group-number, or none|ticks it happened. Read as the routine that chooses begins [ROM 0x00BE8A]; what it chose is what it asks
-- [ROM 0x009ED8] for before it returns to 0x00BDF2. Both players press, player two is the one of fight.nbs. A field is its offset and size in bytes: B6.2
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local W, B, P, u8, u16 = X.W, X.B, X.P, X.u8, X.u16
local seed = tonumber(os.getenv('PROBE_SEED') or 1)
local function rnd(n) seed = (seed * 1103515245 % 2147483648 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
local fields, open, seen, order = {}, nil, {}, {}
for at, size in os.getenv('PROBE_FIELDS'):gmatch('(%x+)%.(%d)') do fields[#fields + 1] = {tonumber(at, 16), tonumber(size), at .. '.' .. size} end
local function a6() return nb.dbg.regs(nb.dbg.FRAME_PLAYER).a[6] % 0x1000000 end
local function close(what) if not open then return end
  local k = ('%d|%s|%s'):format(open.who, open.held, what); if not seen[k] then order[#order + 1] = k end; seen[k] = (seen[k] or 0) + 1; open = nil end
nb.task(function() local ok, e = pcall(function()
  local fight = os.getenv('PROBE_TMP') .. '/fight.nbs'; nb.step(60); assert(nb.state.load(fight)); seed = seed * 7919 + u16(P[1] + 0x50) * 104729
  nb.dbg.on_exec(0x00BE8A, function() local p = a6(); if p ~= P[1] and p ~= P[2] then return end
    local l = {}; for i, f in ipairs(fields) do l[i] = f[3] .. '=' .. (f[2] == 1 and u8 or u16)(p + f[1]) end; open = {p = p, who = u16(p + 0x50) / 2, held = table.concat(l, ' ')} end)
  nb.dbg.on_exec(0x009ED8, function() if not open then return end; local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER); if r.a[6] % 0x1000000 == open.p then close(('%d-%d'):format(r.d[0] % 256 / 2, r.d[1] % 256 / 2)) end end)
  nb.dbg.on_exec(0x00BDF2, function() if open and a6() == open.p then close('none') end end)
  local WAYS = {{}, {}, {'down'}, {'down'}, {'up'}, {'up', 'left'}, {'up', 'right'}, {'left'}, {'right'}, {'down', 'left'}, {'down', 'right'}}
  for _ = 1, 130 do
    assert(nb.state.load(fight)); open = nil; X.hold(); local d = 40 + rnd(160)
    nb.mem.set_u16(W, P[1] + 0x0C - B, 384 - math.floor(d / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, 384 + math.ceil(d / 2)); nb.step(3)
    local held = {{}, {}}
    for _ = 1, 16 do                                       -- a new direction, a few ticks, then a button
      for p = 1, 2 do if rnd(2) == 1 then held[p] = {}; for _, w in ipairs(WAYS[rnd(#WAYS)]) do held[p][#held[p] + 1] = ('p%d %s'):format(p, w) end end end
      X.hold(held[1], held[2]); nb.step(rnd(9))
      X.hold(held[1], held[2], {'p1 fire ' .. rnd(6)}, {'p2 fire ' .. rnd(6)}); nb.step(2)
    end
  end
  table.sort(order); for _, k in ipairs(order) do X.say(('pick|%s|%d'):format(k, seen[k])) end
end); if not ok then X.say('ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'picks')

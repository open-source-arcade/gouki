-- X-Men: Children of the Atom: one side attacks and the other guards, both on every tick, for the Guarding page (cps2/viewer/xmcota_guard.py).
--   python3 tools/xmcota_travel.py --list <list>       # the moves and how each begins
--   PROBE_TMP=<the directory of one character that xmcota-specials.lua left its fight.nbs in> PROBE_TRAVEL=<list> PROBE_PART=0/3 NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-guard.lua 2>&1 | grep -a '^guard|\|^ERR'      # and 1/3, 2/3; once per character
--   PASS: no ERR, "guard-done" once per part, the same twice, and python3 -m unittest tests.test_xmcota_guard on what all of them wrote.
-- guard|attacker|the other one|stance|move|button|act|again|corner|apart|go=first tick of the attack|at=tick of the first contact|words|words|x|x|y|y|frames|frames|things
--   A contact is who:how, a = the attacker was touched, d = the other one: block, hit, grab, or armour = lost health and did nothing else (+0x1EA, Juggernaut).
--   The attacker is on the left, mirrored when it was player two. stance: stand, crouch, jump (forward, pressed as late as still touches), special, airspecial.
--   act: crouch, stand (guards that way), strike (guards, then a crouching light kick as soon as it comes out), air (jumps straight up and holds back). again: the attacker presses as soon as it comes out again.
--   A word is one tick as in xmcota-contacts.lua. frames: the record on screen, ~ = turned round. things: first tick:x:y:frames of sparks and shots, joined with /.
-- guard-art|record:graphics bank of every spark and shot that was there
--   Everything is read as the hit pass starts [ROM 0x014F4A]: what a contact does shows in the words of the tick after it, but being held at once.
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')      -- memory and inputs; none of its addresses
local W, B, P, say, u8, u16, s16, u32 = X.W, X.B, X.P, X.say, X.u8, X.u16, X.s16, X.u32
local FLOOR, MID, FULL = 468, 384, 0x8F
local GROUND = {[0] = true, [2] = true, [6] = true, [8] = true, [0x0A] = true, [0x1C] = true}      -- done on the ground: some hover there, a pixel or more up
local function aloft(s) return s.y > 0 and not GROUND[s.c] end
local function code(p) return u16(p + 0x06) * 256 + u8(p + 0xA0) end
local function word(p)
  local out = u8(p + 0x83) > 0 and (u16(p + 0x70) > 0 or s16(p + 0x72) > 0)
  return ('%X%s%s%s%s'):format(code(p), u8(p + 0x82) > 0 and 'f' or '', out and 'a' or '', s16(p + 0x10) < FLOOR and '^' or '', u8(p + 0x19A) > 0 and 'g' or '')
end
local bank = {}                                            -- record of a spark or shot -> the graphics bank it is drawn from
local function things()
  local out, busy = {}, false
  for _, l in ipairs({{0xFFD204, 0xFFD20C}, {0xFFD20E, 0xFFD216}}) do
    local a = u32(l[1]); for _ = 1, math.min(u16(l[2]), 112) do if a < 0xFF5004 or a >= 0xFFD204 then break end
      local r = u32(a + 0x34); if r > 0 then bank[('%X'):format(r)] = ('%X'):format(u16(a + 0x48)); out[a] = {x = s16(a + 0x0C), y = FLOOR - s16(a + 0x10), r = r, f = u8(a + 0x4D)}
        if u8(a + 0x83) > 0 and (u16(a + 0x70) > 0 or s16(a + 0x72) > 0) then busy = true end end
      a = u32(a + 0x2C) end
  end
  return out, busy
end
local now, face, hurt, took = nil, {}, {}, {}      -- took: lost health on the last tick, looked at before it is filled up again
local function look()
  now = {}; now.things, now.busy = things()
  for i, p in ipairs(P) do now[i] = {w = word(p), c = code(p), x = s16(p + 0x0C), y = FLOOR - s16(p + 0x10), r = u32(p + 0x34), f = u8(p + 0x4D), fr = u8(p + 0x82), g = u8(p + 0x56) / 2, n = u8(p + 0x57) / 2, block = u8(p + 0x19A) > 0, armour = u8(p + 0x1EA) > 0, lost = took[i]} end
end
local function step(n) for _ = 1, n or 1 do nb.mem.set_u8(W, 0xFF4824 - B, 0)
  for i, p in ipairs(P) do nb.mem.set_u8(W, p + 0x195 - B, 0x8E); nb.mem.set_u8(W, p + 0x191 - B, hurt[i] and 0x40 or FULL) end; nb.step(1); for i, p in ipairs(P) do took[i] = u8(p + 0x191) < (hurt[i] and 0x40 or FULL) end end end

local function list(id)
  local out = {}
  for line in io.lines(os.getenv('PROBE_TRAVEL')) do
    local n, name, stance, motion, button, anims = line:match('^(%d+)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)$')
    local before, rest = (motion or ''):match('^(%a+) (%d+)$')
    if tonumber(n) == id and before ~= 'after' then
      local m = {name = name, stance = ({Standing = 'stand', Crouching = 'crouch', Jumping = 'jump'})[name] or stance == 'air' and 'airspecial' or 'special', ground = stance, motion = rest or motion, button = button, anims = {}, hurt = before == 'hurt'}
      for k in anims:gmatch('%S+') do m.anims[k] = true end; out[#out + 1] = m
    end
  end
  for _, b in ipairs({'HP'}) do out[#out + 1] = {name = 'Throw', stance = 'special', ground = 'ground', motion = '6', button = b, throw = true, anims = {}} end
  return out
end
local BUTTON = {LP = 1, MP = 2, HP = 3, LK = 4, MK = 5, HK = 6}
local function keys(who, b) local out = {}; for n in ((({PP = 'LPMP', KK = 'LKMK', PPP = 'LPMPHP', KKK = 'LKMKHK'})[b]) or b):gmatch('%u%u') do if BUTTON[n] then out[#out + 1] = 'p' .. who .. ' fire ' .. BUTTON[n] end end; return out end

-- one exchange from a saved moment. a = who attacks. o: on = ticks of the jump before the attack; from = tick the other one starts to hold back; act; kick = tick of the kick;
-- again = tick the attack is pressed again; wait = ticks before the attack, when the other one jumps first
local function play(moment, m, a, o)
  assert(nb.state.load(moment)); X.hold(); hurt = {}; hurt[a] = m.hurt
  local d, air, wait = 3 - a, m.ground == 'air', o.wait or 0
  local input = X.script(a, {m.name, m.ground, air and '9/' .. o.on .. (m.motion ~= '5' and '/' .. m.motion or '') or m.motion, m.button}, wait)
  local back, r, quiet, old = a == 1 and 'right' or 'left', {}, 0, things()
  for i = 1, 2 do face[i] = u8(P[i] + 0x4D) end
  for t = 1, 420 do
    local one, two = {}, {}
    for _, k in ipairs(input[t] or {}) do one[#one + 1] = k end
    if o.again and t >= o.again and t < o.again + 2 then for _, k in ipairs(keys(a, o.again_button or m.button)) do one[#one + 1] = k end end
    if (o.again and t >= o.again - 8 and t < o.again + 2) and (m.stance == 'crouch' or o.again_button) then one[#one + 1] = 'p' .. a .. ' down' end
    if o.act == 'air' then if t <= 5 then two = {'p' .. d .. ' up'} elseif t > 7 and not o.open then two = {'p' .. d .. ' ' .. back} end
    elseif o.from and t >= o.from and not (o.kick and t >= o.kick - 1) then two = {'p' .. d .. ' ' .. back, (o.act ~= 'stand' and not (o.low and t < o.low)) and 'p' .. d .. ' down' or nil} end
    if o.act == 'stand' and o.low and t >= o.low then two[2] = 'p' .. d .. ' down' end
    if o.kick and t >= o.kick - 1 then two = {'p' .. d .. ' down'}; if t >= o.kick and t < o.kick + 2 then two[2] = 'p' .. d .. ' fire 4' end end
    X.hold(one, two); step(); r[t] = now
    local p, q, was = now[a], now[d], r[t - 1]
    if not r.jumped and p.c ~= 0 and t > wait then r.jumped = t end
    if not r.start and t > wait + (air and 6 or 0) and (m.throw and p.c >= 0x400 or m.stance == 'jump' and p.c >= 0x20 and p.c < 0x800 and p.y > 0 or (m.stance == 'stand' or m.stance == 'crouch') and p.c >= 0x20 and p.c < 0x800 or not m.throw and (m.anims[p.g .. '-' .. p.n] or m.anims[('%06X'):format(p.r)])) then r.start = t end
    -- a contact of the last tick shows: the freeze or the stun begins, or begins over
    for i, one_ in ipairs({p, q}) do local w = was and was[i == 1 and a or d]
      if w and ((one_.c >= 0x800 and w.c < 0x800 or one_.block and not w.block) or (one_.block or one_.c >= 0xC00) and one_.fr > w.fr or one_.armour and one_.c < 0x800 and one_.lost) then
        local how = one_.c >= 0xC00 and 'hit' or one_.c >= 0x800 and 'grab' or one_.block and 'block' or 'armour'; local on = how == 'grab' and t or t - 1      -- being held shows at once
        r.met = r.met or {}; r.met[#r.met + 1] = {on, i == 1 and 'a' or 'd', how}; if i == 2 and not r.at then r.at = on; r.how = how end
      end
    end
    local function still(s) return s.c < 0x20 and s.c ~= 0x1A and not s.block and s.fr == 0 and not aloft(s) end
    quiet = t > #input and still(p) and still(q) and not now.busy and t > (o.kick or 0) + 4 and t > (o.again or 0) + 4 and quiet + 1 or 0
    r.last = t; if quiet > 8 then r.done = true; break end
  end
  r.old = old; return r
end

local function runs(l) local out = {}; for i = 1, #l do if out[#out] and out[#out][1] == l[i] then out[#out][2] = out[#out][2] + 1 else out[#out + 1] = {l[i], 1} end end
  for i, v in ipairs(out) do out[i] = v[2] > 1 and v[1] .. '*' .. v[2] or tostring(v[1]) end; return table.concat(out, ',') end

local function write(id, m, a, o, r, corner)
  local d, first = 3 - a, (m.ground == 'air' and r.jumped or r.start); if o.act == 'air' then first = 1 end
  if not (r.at and r.start and r.done) or r.at < first then return false end
  local side, met = {w = {}, x = {}, y = {}, r = {}}, {}
  local X_ = function(x) return a == 1 and x or 2 * MID - x end
  local cols = {}
  for _, i in ipairs({a, d}) do local s = {w = {}, x = {}, y = {}, r = {}}
    for t = first, r.last do local p = r[t][i]; s.w[#s.w + 1] = p.w; s.x[#s.x + 1] = X_(p.x); s.y[#s.y + 1] = p.y; s.r[#s.r + 1] = (p.f ~= face[i] and '~' or '') .. ('%X'):format(p.r) end
    cols[#cols + 1] = s end
  for _, v in ipairs(r.met) do if v[1] >= first then met[#met + 1] = ('%d:%s:%s'):format(v[1] - first + 1, v[2], v[3]) end end
  local fx, open = {}, {}
  for t = first, r.last do
    for at, q in pairs(r[t].things) do if not (r.old[at] and r.old[at].r == q.r) then
      local e = open[at]; if not e or e.last ~= t - 1 then e = {t - first + 1, {}, {}, {}, at = at}; fx[#fx + 1] = e; open[at] = e end
      e.last = t; e[2][#e[2] + 1] = X_(q.x); e[3][#e[3] + 1] = q.y; e[4][#e[4] + 1] = (q.f ~= face[a] and '~' or '') .. ('%X'):format(q.r)
    end end
  end
  table.sort(fx, function(p, q) return p[1] < q[1] or p[1] == q[1] and p.at < q.at end)
  for i, e in ipairs(fx) do fx[i] = ('%d:%s:%s:%s'):format(e[1], runs(e[2]), runs(e[3]), runs(e[4])) end
  local who = {id, 1}; if a == 2 then who = {1, id} end
  say(('guard|%d|%d|%s|%s|%s|%s|%d|%d|%d|%d|%d|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s'):format(who[1], who[2], m.stance, m.name, m.button, o.act, (o.again and 1 or 0), corner, math.abs(r[math.max(first - 1, 1)][1].x - r[math.max(first - 1, 1)][2].x), r.start - first + 1, r.at - first + 1,
    table.concat(met, ','), runs(cols[1].w), runs(cols[2].w), runs(cols[1].x), runs(cols[2].x), runs(cols[1].y), runs(cols[2].y), runs(cols[1].r), runs(cols[2].r), table.concat(fx, '/')))
  return true
end

-- the first tick on which a press makes a new attack show: tried from `from` on
local function soonest(moment, m, a, o, field, side, from, shows)
  for t = from, from + 9 do local q = {}; for k, v in pairs(o) do q[k] = v end; q[field] = t
    local r = play(moment, m, a, q)
    for k = t, math.min(t + 3, r.last) do local p, before = r[k][side], r[k - 1][side]; if shows(p, before) then return r, q end end
  end
end
local function lastBusy(r, i) local out = r.at; for t = r.at, r.last do local p = r[t][i]; if p.block or p.c >= 0x20 or p.fr > 0 or aloft(p) then out = t end end; return out end

nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); nb.dbg.on_exec(0x014F4A, look); step(2)
    local id, moments = u16(P[1] + 0x50) / 2, {}
    local function moment(a, corner, d)
      local key = ('%d-%d-%d'):format(a, corner, d); if moments[key] then return moments[key] end
      assert(nb.state.load(os.getenv('PROBE_TMP') .. '/fight.nbs')); X.hold()
      local x1 = corner == 0 and MID - math.floor(d / 2) or a == 1 and 811 - d or 85
      for _ = 1, corner == 1 and 130 or 1 do nb.mem.set_u16(W, P[1] + 0x0C - B, x1); nb.mem.set_u16(W, P[2] + 0x0C - B, x1 + d); step() end; step(40)
      moments[key] = ('%s/guard%s-%s.nbs'):format(os.getenv('PROBE_TMP'), (os.getenv('PROBE_PART') or '0'):match('^%d+'), key); assert(nb.state.save(moments[key])); return moments[key]
    end
    local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local n = 0
    for a = 1, id == 1 and 1 or 2 do for _, m in ipairs(list(a == 1 and id or 1)) do for corner = 0, 1 do
      n = n + 1; local air = m.ground == 'air'
      if n % parts == tonumber(part) and not (m.stance == 'airspecial' and corner == 1) then
        local at, o, base
        for _, d in ipairs(m.throw and {50, 44, 40, 36} or m.stance:find('special') and {50, 70, 90, 115, 145, 175} or air and {150, 120, 180, 90} or {50}) do
          if air then for on = 44, 12, m.stance == 'jump' and -2 or -8 do local r = play(moment(a, corner, d), m, a, {on = on, act = 'none'}); if r.start and r.at and r.at >= r.start and r.done and r[r.at][a].x ~= r[r.at][3 - a].x and (r[r.at][a].x < r[r.at][3 - a].x) == (a == 1) then base, at, o = r, d, {on = on}; break end end
          else local r = play(moment(a, corner, d), m, a, {act = 'none'}); if r.start and r.at and r.done then base, at, o = r, d, {} end end
          if base then break end
        end
        if base then
          local here, from, plain = moment(a, corner, at), base.at - 2, nil
          for _, act in ipairs({'crouch', 'stand'}) do
            local q = {on = o.on, from = from, act = act}; local r = play(here, m, a, q); if write(id, m, a, q, r, corner) and r.how == 'block' and not (plain and act == 'stand' and not air) then plain = {q, r} end
          end
          if plain then local q, r = plain[1], plain[2]
            local k, kq = soonest(here, m, a, {on = q.on, from = q.from, act = 'strike', low = q.act == 'stand' and lastBusy(r, 3 - a) or nil}, 'kick', 3 - a, lastBusy(r, 3 - a) - 2, function(p, was) return p.c >= 0x20 and p.c < 0x800 and p.c ~= 0x28 and p.c ~= 0x1A and was.c < 0x20 end)
            if k then write(id, m, a, kq, k, corner) end
            if not m.stance:find('special') then
              local s = {on = q.on, from = q.from, act = q.act, low = air and r.at + 6 or nil, again_button = air and 'LK' or nil}
              local g, gq = soonest(here, m, a, s, 'again', a, lastBusy(r, a) - 3, function(p, was) return p.c >= 0x20 and p.c < 0x800 and (was.c < 0x20 or p.r ~= was.r and m.anims[p.g .. '-' .. p.n] and p.r == r[r.start][a].r) end)
              local hits = 0; if g then for _, v in ipairs(g.met or {}) do if v[2] == 'd' and v[1] > gq.again then hits = hits + 1 end end end
              if hits > 0 then write(id, m, a, gq, g, corner) end
            end
          end
        end
        if (m.stance == 'stand' or m.stance == 'crouch') and corner == 0 then                -- the other one is in the air when it touches
          for _, wait in ipairs({10, 16, 22, 28, 34}) do local q = {act = 'air', wait = wait, open = true}; local r = play(moment(a, 0, 50), m, a, q)
            if r.at and r.start and aloft(r[r.at][3 - a]) and r.how ~= 'grab' then q.open = nil; write(id, m, a, q, play(moment(a, 0, 50), m, a, q), 0); break end end
        end
      end
    end end end
    local l = {}; for r, b in pairs(bank) do l[#l + 1] = r .. ':' .. b end; table.sort(l); say('guard-art|' .. table.concat(l, ' '))
    say('guard-done|' .. id .. '|' .. part)
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'guard')

-- special-travel.lua -- PERFORM EVERY SPECIAL AND RECORD IT, TICK BY TICK: where the character goes, which animation
-- record is on screen, when the attack box is out, when the character is free again, and the projectiles it creates.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_DIR=<gouki>/probes/nbneo PROBE_ONLY=demitri \
--     NBNEO_RECORD_ON_ARRIVAL=1 env -u DISPLAY SDL_VIDEODRIVER=offscreen \
--     timeout 600 ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --config <scratch copy of a config> \
--     --script <gouki>/probes/nbneo/special-travel.lua 2>&1 | grep '^st|'
--   (NBNEO_RECORD_ON_ARRIVAL=1: without it the game stands still at launch and no script ever runs a frame.)
--   PROBE_ONLY=<slug>[,<slug>]   PROBE_INPUT='623+P' (one input)
--   PROBE_NORMALS=1  every normal instead: `leg <slug> <far|near|crouch|toward|jump-up|jump-forward|jump-back|super-up|super-forward|super-back> <button> ...`, the same fields.
--     S is the tick with +0x06 == 0x0A on the ground and +0x105 set in the air, as in frame-data.lua, whose startup, active and
--     recovery every line must repeat (tests/test_viewer.py). near = P2 point blank until S, then away; toward = 6 held (Zabel only
--     has versions for it: normal-variants.json). DOWN stays held through a crouching normal. A jumping one is pressed when the
--     character is 60 pixels up, or on the way down from a lower jump.
--   PROBE_MOVES=1  dashes and plain jumps instead: `leg <slug> <dash-forward|dash-back|..-held|air-dash-..|leap-up|leap-forward|leap-back|super-up|super-forward|super-back> - ...`.
--     A dash starts on the tick with +0x115 (IS_DASHING) set, a jump on the one with +0x06 == 6 (its crouch before leaving the ground
--     is in it). `-held` = the second press of the direction stays down, for at most 90 ticks. move= holds +0x06/+0x07 instead. `none` = no such move.
--     Airborne ticks must repeat games/vsav/jump-timing.json (tests/test_viewer.py).
--
-- PASS: one `leg` line per input, strength and stance; `st| done` last; no `SCRIPT ERROR`. Demitri 623+P light from
-- the ground must read move=2/0-family with its attack box out on tick 5 (the community wiki's startup for Demon Cradle).
--
-- WHAT CAME OUT IS READ, NEVER ASSUMED: move id +0x106 and strength +0x102 are the game's own bytes, written by the
-- move's handler. A leg whose move id does not appear says `none`.
-- SPEED: normal, one tick per frame, refereed on every leg (see frame-data.lua, whose clock and free rule these are:
-- a snapshot at 0x008E0C per tick; free = +0x05 == 0 and +0x06 == 0).
-- P2 IS OUT OF THE WAY: its INVULN_TIMER (+0x147) is held at 0x7F and its x at P1 + GAP, every tick. So these are
-- WHIFFS: no hitstop, no victim, and a move that only goes on after a hit stops where it whiffs. `c=1` = P2 was touched
-- all the same. `gap` = the smallest and largest distance seen: a wall shows as a gap that is not GAP.
-- A PROJECTILE TAKES PART ONLY WHILE THE GAME'S COLLISION LIST HOLDS IT (words from the pointer at 0xFFF982, count 0xFFF9C5), read as the
-- projectile pass starts (0x01A728). Letter n after its box = it is drawn, but not on that
-- list, or its byte +0x00 is not 1, which the pass wants too (0x01A738): it touches nothing.
-- LEG LINE  leg <slug> <input> <button> <ground|air|guard|down (P2 knocked down first), -close = P2 in throw range and not protected> move=<id> str=<n> R=<press tick> S=<start> F=<free|-> land=<tick|-> h=<height it began at>
--   then a fifth field on ticks the character cannot be hit, one letter per reason the collision pass refuses the defender
--   [ROM 0x01805C..0x01809E]: i +0x147, h +0x134, e +0x11E, p +0x145, f the frame's own byte +0x0B (0x80..0xFE)
--     and two that say nothing about hits: k = the camera stands still (+0x136), c = it moves at most 1 pixel a tick across, not 5 (+0x137) [ROM 0x01DA5E]
--   then  p=<runs of dx:dy:record:box*ticks from S, dx positive = forward, dy positive = up, relative to S-1>
--   ~ before the record: it faces the other way than P1 did at S-1 (+0x0B, the byte the drawing and the boxes are mirrored by)
--   g=<tick>:<kind><box id>[@[~]<dx>/<dy>][*<ticks in a row>],...  only when the move asks whether it can grab. kind: t = the ground test alone,
--     g = the ground test that grabs, o = the same with the box at another object, @ says where, as in p, q = that, and the opponent
--     may be in the air, a = the opponent must be, b = either, s = only an opponent already hit. Tick 0 = the press itself. While P2 is protected every test fails, so a move that keeps
--     asking shows every tick on which it does.
--   and   o=<type>.<subtype>@<first tick from S>[<+|-n>]/<runs as p, relative to P1 at S-1>   +n: its age (+0x98) starts n ticks after its first one
local vsav = require 'lua.game.vsav'
local Tour = require 'lua.run.tour'
local DIR = os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo'
local Rom, CASES = dofile(DIR .. '/lib/cps2-rom.lua'), dofile(DIR .. '/move-census-cases.lua')
local STANCES = dofile(DIR .. '/special-travel-stances.lua')     -- ground / air, read from the handlers' own airborne tests
local PLAYER = dofile(DIR .. '/vsav-names.lua').PLAYER
CASES[#CASES + 1] = { slug = 'sasquatch', input = '41236+Start', kind = 'motion', motion = '41236', btn = 'START' }
CASES[#CASES + 1] = { slug = 'qbee', input = '623+PP', kind = 'motion', motion = '623', btn = 'PP' }
CASES[#CASES + 1] = { slug = 'qbee', input = '4123+KK', kind = 'motion', motion = '4123', btn = 'KK' }
for _, slug in ipairs({ 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon', 'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }) do
  CASES[#CASES + 1] = { slug = slug, input = '8+P', kind = 'motion', motion = '8', btn = 'P', down = true }       -- the pursuit
  CASES[#CASES + 1] = { slug = slug, input = 'Taunt', kind = 'start', btn = '' }
end
for _, C in ipairs(CASES) do if C.input:sub(1, 3) == '22+' and (C.slug == 'felicia' and C.btn == 'P' or C.slug == 'bishamon') then C.down = true end end   -- both test +0x18A and the opponent's +0x11F
local TICK, SPEED_MENU, SPEED_BYTE = 0x008E0C, 0xFF80A3, 0xFF8116
local POOL, SLOTS, GAP, LIMIT = 0xFF9400, 32, 176, 420
local NEAR, NEAR_GUARD, HIGH = 44, 60, 60               -- HIGH: Demitri's air Chaos Flare refuses below 56 pixels (0x030068)
local INVULN, TAUNTS, DASHING = 0x147, 0x179, 0x115
local HELD = 90                                          -- a direction that is held is let go after this many ticks
local ONLY, INPUT = os.getenv('PROBE_ONLY'), os.getenv('PROBE_INPUT')
local E = io.stderr
local function say(s) E:write('st| ' .. s .. '\n'); E:flush() end
local W = vsav.view()
local BASE, B1, B2 = vsav.WORK_BASE, vsav.player_base(1), vsav.player_base(2)
-- What a player is doing on this tick, in nbneo-rr's own words: its phase model [nbneo-rr lua/model/phase-model.lua], asked, never copied. Returns the
-- name of the lane that is running now ("free" = its role "none", "busy" = that too, but between two parts of a move, "falling" = that too, in the air, "?reason" = it cannot say; "+" in front = the hit freeze holds the player), and the
-- ticks it says are left until they are free, or nil
local Phase, MEMO, SEEN = require('lua.model.phase-model'), {}, {}
local function rom(a) if a >= 0x100000 and a < 0x400000 then return Rom.u8(a) end end
local function doing(b, both)
  local s = vsav.observe(W, b, SEEN[b] or {}); SEEN[b] = s
  local r = Phase.lanes(s, rom, nil, MEMO)
  local role, name = Phase.role(s), nil
  -- A MOVE CAN HAVE SEVERAL PARTS, each an animation of its own, and the model sees only the one that plays: between two parts its role can be "none"
  -- while +0x06 still names the move. That is "busy". [MEASURED by nbneo-rr's session 2026-12-23, holding jump and mashing LP after 8 specials] +0x06 = 8, the
  -- stand-up after some specials, can be interrupted: it is free, 1 or 2 ticks early at worst. 6 in the air is a fall, like the end of a jump: "falling".
  local sub = s.status2
  if role == 'none' then name = (b == B1 or both) and s.st2 == 0 and ((sub == 0x0A or sub == 0x0E or sub == 0x10 or sub == 0x12) and 'busy' or sub == 6 and s.air ~= 0 and 'falling') or 'free' end
  for _, l in ipairs(r.lanes or {}) do if not name and (l.start or 0) == 0 then name = l.kind end end
  name = name or (role == 'attacking' or role == 'reacting') and s.freeze ~= 0 and role or role == 'thrown' and role or '?' .. tostring(type(r.reason) == 'table' and r.reason.code or r.reason or role)
  local left = r.actionable and r.actionable.frames
  return (s.freeze ~= 0 and role ~= 'none' and '+' or '') .. name, role ~= 'none' and left or nil, s.hit_type, s.freeze
end
local function u8(b, o) return nb.mem.u8(W, b - BASE + o) end
local function u16(b, o) return nb.mem.u16(W, b - BASE + o) end
local function u32(b, o) return nb.mem.u32(W, b - BASE + o) end
local function s16(b, o) local v = u16(b, o); return v >= 0x8000 and v - 0x10000 or v end
local TR, TR2 = Tour.new(1), Tour.new(2)
local tr = TR
local START = 'p1 start'
local P2_HP = assert(require('lua.run.phase-driver').slug('hp', 2))
for _, C in ipairs(CASES) do if C.input == 'KKK' then C.motion = '2' end end   -- `btst #2,+0x123`: these need DOWN held (0x02E0C0, 0x031EC2, 0x0345C8)

local held = {}
local function step(keys)
  local want = {}
  for _, k in ipairs(keys or {}) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit(); nb.step(1)
end
local function cat(a, b) local t = {} for _, v in ipairs(a or {}) do t[#t + 1] = v end for _, v in ipairs(b or {}) do t[#t + 1] = v end return t end
local PRESS = { P = { { 'lp' }, { 'mp' }, { 'hp' }, { 'lp', 'mp' } }, K = { { 'lk' }, { 'mk' }, { 'hk' }, { 'lk', 'mk' } },
  PP = { { 'lp', 'mp' } }, KK = { { 'lk', 'mk' } }, KKK = { { 'lk', 'mk', 'hk' } }, START = { { 'start' } }, [''] = { {} } }

-- the input as a list of frames; its last entry is the press
local function frames(C, btn, tr, start)
  tr = tr or TR; local START = start or START
  local out, b = {}, {}
  for _, n in ipairs(btn) do b[#b + 1] = n == 'start' and START or tr.S[n] end
  local function put(keys, n) for _ = 1, n or 1 do out[#out + 1] = keys end end
  local function dir(d) return d == '5' and {} or tr:sticks(d) end
  if C.kind == 'start' then put({ START })
  elseif C.kind == 'charge' then put(dir(C.hold), 72); put(cat(dir(C.rel), b))
  elseif C.kind == 'ring' then
    for _ = 1, C.laps do for _, d in ipairs({ '6', '3', '2', '1', '4', '7', '8', '9' }) do put(dir(d)) end end
    put(b)
  elseif C.kind == 'seq' then
    for t in C.seq:gmatch('%S+') do put(t:match('^%d$') and dir(t) or { tr.S[t:lower()] }); put({}) end
    out[#out] = nil
  else
    local seq = {}
    for i = 1, #C.motion do local d = C.motion:sub(i, i); if seq[#seq] == d then seq[#seq + 1] = '5' end; seq[#seq + 1] = d end
    local last = seq[#seq]
    for i = 1, #seq - 1 do put(dir(seq[i]), 2) end
    if C.kind == 'split' then put(dir(last), 2); put(b) else put(cat(dir(last), b)) end
  end
  return out
end

local function runs(list)
  local out, prev, n = {}, nil, 0
  local function flush() if prev then out[#out + 1] = n > 1 and prev .. '*' .. n or prev end end
  for _, v in ipairs(list) do if v == prev then n = n + 1 else flush(); prev, n = v, 1 end end
  flush(); return table.concat(out, ',')
end
local function record(b)
  local a = u32(b, 0x1C)
  if not Rom.is_data_ptr(a) then return 0, 0 end
  return a, Rom.u8(a + 0x0A)
end

local KNOCK = { { '2', 'hk' }, { '6', 'hp' }, { '6', 'hk' } }      -- the sweep, else a throw
local GROUND_F = {}
-- the throw tests [ROM 0x029406..0x0295F8, wiki "Throw Range"]: d0 = the box, a6 = who asks, a4 = the object the box is put at for kind o
local ASKS = { [0x029406] = 't', [0x02947E] = 'g', [0x0294D8] = 'a', [0x02950A] = 'b', [0x029510] = 's', [0x029540] = 's', [0x02957C] = 's', [0x0295BE] = 's', [0x0295F8] = 'o', [0x029664] = 'q' }
local function shield(b, a)
  local s = ''
  for _, r in ipairs({ { 0x147, 'i' }, { 0x134, 'h' }, { 0x11E, 'e' }, { 0x145, 'p' } }) do if u8(b, r[1]) ~= 0 then s = s .. r[2] end end
  local f = Rom.is_data_ptr(a) and Rom.u8(a + 0x0B) or 0
  return f >= 0x80 and f ~= 0xFF and s .. 'f' or s
end
local LIST_PASS, LIST, LISTED = 0x01A728, 0xFFF982, 0xFFF9C5
-- an attack out of the super jump: +0x105 is set by the jump itself, which is a special move, so it starts where the animation goes on somewhere else than at the next record
local function cut(was, now) return now ~= was and now ~= was + 0x18 end
local function leg(C, btn, mode, close)
  local go_by = C.move                                    -- 'dash' or 'jump': a movement, not an attack
  local air, guard, ring = mode == 'air', mode == 'guard', C.kind == 'ring'
  local down, normal = mode == 'down', C.normal
  close = close or ring or guard or down
  for k in pairs(held) do nb.unhold(k); held[k] = nil end
  nb.input.commit()
  local ok, err = nb.state.load((ring and 'fixtures/vsavj/vsavj_kd_%s_down.nbs' or 'fixtures/vsavj/vsavj_p1_%s.nbs'):format(C.slug))
  if not ok then error('load ' .. C.slug .. ': ' .. tostring(err)) end
  nb.mem.set_u8(W, SPEED_MENU - BASE, 0); nb.mem.set_u8(W, SPEED_BYTE - BASE, 0)
  nb.mem.set_u8(W, B1 - BASE + PLAYER.METER_STOCKS, 3)
  if C.kind == 'start' then nb.mem.set_u8(W, B1 - BASE + TAUNTS, 1) end
  if normal == 'near' then step({}); step({}); vsav.poke(W, B2, 'x_pos', u16(B1, 0x10) + 20) end      -- the push boxes settle it, as in frame-data.lua
  for _ = 1, ring and 2 or 8 do step(normal == 'crouch' and tr:sticks('2') or {}) end
  if ring then                                            -- a full circle passes through up: enter it while getting up
    if not GROUND_F[C.slug] then
      local n = 0
      while n < 300 and not (u8(B1, 5) == 0 and u8(B1, 6) == 0) do step({}); n = n + 1 end
      GROUND_F[C.slug] = n; return leg(C, btn, mode, close)
    end
    for _ = 1, GROUND_F[C.slug] + 1 - 8 * C.laps do step({}) end
  end
  local rows, old, pressed, S, F, land = {}, {}, nil, nil, nil, nil
  local function showing(b) return u8(b, 0) ~= 0 and (u8(b, 2) ~= 9 or u8(b, 1) ~= 0 and u8(b, 0x94) ~= 0) end
  -- type 9 is always there and only erases projectiles [ROM 0x01AB20], on the ticks when +0x12 of its owner's record is 80..FE [ROM 0x055EB4]: +1 says so
  for i = 0, SLOTS - 1 do old[i] = showing(POOL + i * 0x100) end
  local on = {}
  local pass = nb.dbg.on_exec(LIST_PASS, function()
    on = {}; local at = 0xFF0000 + u32(LIST, 0) % 0x10000
    for i = 0, u8(LISTED, 0) - 1 do on[u16(at, 2 * i)] = true end
  end)
  local hook = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W, SPEED_BYTE - BASE, 0)
    local a, box = record(B1)
    local x = u16(B1, 0x10)
    local s = { ph = doing(B1), v = shield(B1, a) .. (u8(B1, 0x136) ~= 0 and 'k' or '') .. (u8(B1, 0x137) ~= 0 and 'c' or ''), st = u8(B1, 5), sub = u8(B1, 6), st7 = u8(B1, 7), id = u8(B1, 0x106), str = u8(B1, 0x102), x = x, y = s16(B1, 0x14), a = a, box = box,
      att = u8(B1, 0x105), air = u8(B1, 0x38), face = u8(B1, 0x0B), gap = u16(B2, 0x10) - x, hurt = u8(B2, 5) == 2, o = {} }
    for i = 0, SLOTS - 1 do
      local b = POOL + i * 0x100
      if not showing(b) then old[i] = false
      elseif not old[i] then
        local oa, ob = record(b)
        s.o[i] = { on = on[b % 0x10000] and u8(b, 0) == 1, age = u16(b, 0x98), face = u8(b, 0x0B), ty = u8(b, 2), sb = u8(b, 3), x = u16(b, 0x10), y = s16(b, 0x14), a = oa, box = ob, own = u16(b, 0x30) == B1 % 0x10000 }
      end
    end
    rows[#rows + 1] = s
    local k = #rows
    if go_by then if pressed and not S and s.st == 0 and (go_by == 'dash' and u8(B1, DASHING) ~= 0 or go_by == 'jump' and s.sub == 6 or go_by == 'super' and s.sub == 0x0E) then S = k end
    elseif normal then if pressed and not S and s.st == 0 and (C.super and C.normal and cut(rows[k - 1].a, a) or air and not C.super and s.att ~= 0 or not air and s.sub == 0x0A) then S = k end
    elseif pressed and not S and s.st == 0 and (s.sub == 0x0E or s.sub == 0x10 or s.sub == 0x12) then S = k end
    if S and not F and k > S and s.st == 0 and (s.sub == 0 or go_by and s.sub <= 4) then F = k end      -- 2 and 4: a held dash that ends in a walk
    if S and not land and k > S and s.air == 0 and rows[k - 1].air ~= 0 then land = k end
    if normal == 'near' and not S then nb.mem.set_u8(W, B2 - BASE + INVULN, 0x7F)
    elseif not close then nb.mem.set_u8(W, B2 - BASE + INVULN, 0x7F); vsav.poke(W, B2, 'x_pos', x + GAP)
    elseif not pressed and not (down and u8(B2, 5) ~= 0) then vsav.poke(W, B2, 'x_pos', x + (guard and NEAR_GUARD or NEAR)) end
  end)
  local asked, asks = {}, {}
  for at, kind in pairs(ASKS) do
    asks[#asks + 1] = nb.dbg.on_exec(at, function(_, fr)
      local r = nb.dbg.regs(fr); if not r then return end
      local function slot(v) return (v % 0x10000 - POOL % 0x10000) / 0x100 end
      local who, by = r.a[6] % 0x10000, slot(r.a[6])
      local own = who == B1 % 0x10000
      if not own and not (by >= 0 and by < SLOTS and by % 1 == 0 and u16(POOL + by * 0x100, 0x30) == B1 % 0x10000) then return end
      local at = not own and r.a[6] or (kind == 'o' or kind == 'q') and r.a[4]
      if at then at = 0xFF0000 + at % 0x10000 end
      asked[#asked + 1] = { #rows + 1, kind .. r.d[0] % 256, at and { u16(at, 0x10), s16(at, 0x14), u8(at, 0x0B) } }
    end)
  end
  local n = 0
  local function go(k) step(k); n = n + 1 end
  if air then
    if C.super then for _ = 1, 2 do go(tr:sticks('2')) end end
    local up = tr:sticks(C.jump or C.slug == 'anakaris' and '9' or '8')                  -- his straight up is a float
    for _ = 1, 40 do go(up); if rows[#rows].air ~= 0 then break end end
    if C.super then local came; for _, r in ipairs(rows) do came = came or r.sub == 0x0E end; if not came then error('no super jump: ' .. C.slug) end end
    for _ = 1, 40 do go({}); local a, b = rows[#rows], rows[#rows - 1]; if a.y - rows[1].y >= HIGH or a.y < b.y then break end end
  elseif guard then                                                            -- P2 attacks, P1 holds back until it is blocking
    local back = tr:sticks('4')
    for f = 1, 60 do
      local k = cat(back, {}); if f == 8 or f == 9 then k[#k + 1] = P2_HP end
      go(k); if u8(B1, 0x158) ~= 0 then break end
    end
    if u8(B1, 0x158) == 0 then error('no block: ' .. C.slug) end
  elseif down then                                                             -- a real knockdown, then wait until the game allows it
    local ok = false
    for _, how in ipairs(KNOCK) do
      for f = 1, 140 do
        go(f >= 6 and f <= 9 and cat(tr:sticks(how[1]), f >= 8 and { tr.S[how[2]] } or {}) or {})
        local a = u32(B2, 0x1C)
        if f > 12 and u8(B1, 5) == 0 and u8(B1, 6) == 0 and u8(B2, 5) == 2 and Rom.is_data_ptr(a) and Rom.u8(a + 0x0B) >= 0x80 then ok = true; break end
      end
      if ok then break end
    end
    if not ok then nb.dbg.off_exec(hook); nb.dbg.off_exec(pass); for _, h in ipairs(asks) do nb.dbg.off_exec(h) end; return say(('leg %s %s %s down none no-knockdown'):format(C.slug, C.input, table.concat(btn, '+'))) end
  end
  local list = frames(C, btn)
  for i, k in ipairs(list) do
    if i == #list then pressed = #rows + 1 end
    go(k)
  end
  if #btn > 0 or go_by then go(list[#list]) end
  local rest = (normal == 'crouch' and tr:sticks('2')) or (C.hold_on and list[#list]) or {}
  if go_by == 'jump' then for _ = 1, 20 do if u8(B1, 0x38) ~= 0 then break end; go(list[#list]) end end
  local stop
  for f = 1, LIMIT do
    go((F or C.hold_on and f > HELD) and {} or rest)
    if not S and f > 14 then break end
    if F and not stop then stop = f + 2 end
    if stop and f >= stop then                            -- free: stay while something it made is still there
      local alive = false
      for _ in pairs(rows[#rows].o) do alive = true end
      if not alive or f > stop + 90 then break end
    end
  end
  nb.dbg.off_exec(hook); nb.dbg.off_exec(pass); for _, h in ipairs(asks) do nb.dbg.off_exec(h) end
  if #rows ~= n then error(('NOT NORMAL SPEED %s: %d ticks over %d frames'):format(C.slug, #rows, n)) end
  local head = ('leg %s %s %s %s'):format(C.slug, C.input:gsub(' ', '_'), #btn > 0 and table.concat(btn, '+') or '-', mode .. (C.super and not normal and '+' .. C.super or '') .. (close and not guard and not down and '-close' or ''))
  if not S then return say(head .. ' none') end
  local s0 = rows[S - 1] or rows[S]
  local sign = s0.face == 1 and 1 or -1
  local p, lo, hi, touched, last = {}, 9999, -9999, 0, F or #rows
  local ids, ph = {}, {}
  for k = S, last do
    local s = rows[k]
    ph[#ph + 1] = s.ph
    p[#p + 1] = ('%d:%d:%s%X:%X'):format((s.x - s0.x) * sign, s.y - s0.y, s.face ~= s0.face and '~' or '', s.a, s.box) .. (s.v ~= '' and ':' .. s.v or '')
    lo, hi = math.min(lo, s.gap), math.max(hi, s.gap); if s.hurt then touched = 1 end
    if k < last then ids[#ids + 1] = go_by and ('%X/%X'):format(s.sub, s.st7) or ('%d/%d'):format(s.id, s.str) end
  end
  local obj, seq = {}, {}
  for k = S, #rows do
    for i, o in pairs(rows[k].o) do
      local was = obj[i]
      if not was or was.ty ~= o.ty or was.sb ~= o.sb or was.last ~= k - 1 then
        was = { ty = o.ty, sb = o.sb, first = k - S + 1, slot = i, p = {} }; obj[i] = was; seq[#seq + 1] = was
      end
      was.last = k; was.own = was.own or o.own
      was.p[#was.p + 1] = ('%d:%d:%s%X:%X'):format((o.x - s0.x) * sign, o.y - s0.y, o.face ~= s0.face and '~' or '', o.a, o.box) .. (o.on and '' or ':n')
      if o.age > 0 and not was.clock then was.clock = #was.p - 1 - o.age end                    -- the index its age is 0 at
    end
  end
  local t = { head, 'move=' .. runs(ids), 'R=' .. (S - pressed), 'len=' .. (F and F - S + 1 or '-'), 'land=' .. (land and (not F or land <= F) and land - S + 1 or '-'),
    'h=' .. (s0.y - rows[1].y), ('gap=%d..%d'):format(lo, hi), 'c=' .. touched, 'p=' .. runs(p), 'ph=' .. runs(ph) }
  local g = {}                                            -- equal tests on ticks in a row together
  for _, q in ipairs(asked) do
    local at, last, from = q[1] - S + 1, g[#g], q[3]
    if from then q[2] = ('%s@%s%d/%d'):format(q[2], from[3] ~= s0.face and '~' or '', (from[1] - s0.x) * sign, from[2] - s0.y) end
    if at >= 0 and last and last.at + last.n == at + 1 and last.what:sub(1, 1) == 'g' and q[2] == 't' .. last.what:sub(2) then at = -1 end     -- g asks t itself
    if at >= 0 and not (last and last.what == q[2] and last.at + last.n > at) then
      if last and last.what == q[2] and last.at + last.n == at then last.n = last.n + 1 else g[#g + 1] = { at = at, what = q[2], n = 1 } end
    end
  end
  for k, q in ipairs(g) do g[k] = q.at .. ':' .. q.what .. (q.n > 1 and '*' .. q.n or '') end
  if #g > 0 then t[#t + 1] = 'g=' .. table.concat(g, ',') end
  for _, o in ipairs(seq) do t[#t + 1] = ('o=%X.%X%s@%d%s/%s'):format(o.ty, o.sb, o.own and '' or '?', o.first, (o.clock or 0) ~= 0 and ('%+d'):format(o.clock) or '', runs(o.p)) end
  say(table.concat(t, ' '))
  if air then                                             -- the jump up to the tick before S, from the first tick that is not standing: `lead <the start of the leg line> p=`, as there
    local from, l = 1, {}; for k = 1, S - 1 do if rows[k].air == 0 and rows[k].sub ~= 6 and rows[k].sub ~= 0x0E then from = k + 1 end end
    for k = from, S - 1 do local s = rows[k]; l[#l + 1] = ('%d:%d:%s%X:%X'):format((s.x - s0.x) * sign, s.y - s0.y, s.face ~= s0.face and '~' or '', s.a, s.box) end
    say('lead' .. head:sub(4) .. ' p=' .. runs(l))
  end
end

-- MATCHUPS (PROBE_CLASH=1): P1 performs a move and P2, who is Morrigan in every vsavj_p1_* fixture, performs one of hers or stands still. One line each:
--   clash <slug> <input A> <button A> <input B|-> <button B|-> d=<P2's x on the tick before its move starts less P1's on the tick before A starts: where the leg lines measure from> S=<tick A starts>,<tick B starts|->
--     hit=<first tick P1 is hit or blocks|->,<the same for P2>      ticks as in the leg lines: tick 1 = the first tick of A's move
--     grab=<first tick P1 is held>,<the same for P2>   only when there is one; `hit` is then the end of the hold
--     h=<how high A was when it started> cam=<the left side of the screen less P1's x>,<how far up the screen is>, on that same tick
--     a=<animation record A started with> b=<B's|->   (they tell a near normal from a far one)
--   PROBE_SEED=<n>  with PROBE_CLASH=1: 80 other random pairs per character instead, to check a prediction on matchups it was not made with.
--   PROBE_CLASH=moves: her attacks against P1's tapped dashes and plain jumps.
--   PROBE_CLASH=normals: the normals, `stand` = whichever version the distance gives; the jumping ones only against a standing P2.
--   PROBE_CLASH=super: Lilith's super jump and the attacks out of it, against a Morrigan who stands or attacks. PROBE_SEED=<n>: other ones
--   PROBE_CLASH=contacts: WHAT COMES AFTER THE FIRST CONTACT, against a Morrigan who stands still or who guards. One line each:
--     contact <slug> <input> <button> <hit|block: what P2 was told> d=<distance> a=<record A started with> h=<how high A was> at=<tick of the contact> how=<hit|block|grab: what it was>
--       said=<"free in N" of nbneo-rr's model that came true>/<all that no new hit upset> A=<what P1 does on every tick from the contact on> D=<P2>     | none
--     A pass: `done clashes` for every run, and said= nearly all true (all but about one in a hundred on 2026-12-23; the rest are long special stuns)
--     PROBE_PART=<k>/<n> shares the work between n runs
--   PROBE_CLASH=guard: WHAT GUARDING IS LIKE, both sides on every tick, from the attack's first tick until both are free. P1 attacks and Morrigan guards, then the
--     other way round, 50 pixels apart (closer when it does not reach), with the 12 grounded normals. One line each:
--     guard <attacker> <defender> <stand|crouch> <button> d=<distance> do=<what the defender does> again=<1: the attacker keeps pressing the same button> at=<tick of the contact> how=<block|hit>
--       press=<the presses it took>/<tick the push came> cancel=<tick the guard cancel came> met=<every contact: tick:who is touched, a or d:block or hit>   then a: the attacker, d: the defender, all runs from tick 1 on:
--       ax= dx= position, forward for the attacker, ay= dy= height, ar= dr= animation record (~ = turned round), aw= dw= doing()'s words, w= ticks the push block and guard cancel stay possible
--     do= crouch, stand: hold back, low or high. push-l/m/h: and press lights, mediums or heavies, one a tick, until the push comes. cancel: the guard cancel, begun right after the contact.
--       strike: crouching light kick on the first free tick
--     PROBE_ART=1: also prints what every loose object looks like (object-art.lua beside this file; read by tools/vsav_object_art.py).
--     PROBE_GUARD=specials: the specials and supers done from the ground instead, stance `special`, button <input>/<lp|mp|hp|lk|mk|hk|es|->, and `Throw/hp`; move=<+0x106>/<+0x102> is the
--       move that came out. how= and met= can also be grab. Only crouch and stand are played when neither guard blocks it. A place where it only touches a low guard, and hits, is taken when there is no better one. Tried from 50 pixels, then nearer, then further, up to 175; those made of button presses from 80 on, and only where the presses themselves do not touch.
--       The one who guards holds away from where the attacker is, also after they crossed over.
--     fx= the loose objects that came up since the attack began, | between them: <first tick>:<type>.<kind>:<x runs>;<height runs>;<animation record runs>, ~ = turned the other way than the attacker began
--     stance jump: a forward jump, go=<the first tick of the attack>. The one who guards does it standing, except with do=crouch; with again=1 the attacker lands into a crouching light kick
--       and the other one guards low by then. With PROBE_WALL=1 the back of the one who guards is to the wall, and wall=1 is added. PROBE_INPUT='jump' or 'stand hp' does only these.
--     A pass: 14-tick windows (w= starts at 13 or 14 on the contact), and push-* with press= 3 to 6
--   PROBE_WALL=1 with any other PROBE_CLASH: start at a wall of the stage, and add wall=<the left end of the stage less P1's x>,<the right end less it>
--   PROBE_AFTER=1 with any other PROBE_CLASH: go on until both are free, and add free=<the first tick P1 can act after the last thing that held them>,<the same for P2>
--   ph= in the leg lines and A= and D= here are nbneo-rr's words for each tick, see doing().
-- The prediction made from the leg lines (docs/viewer/compare.js) is scored against these: tests/test_compare.py.
local CLASH, CAM = os.getenv('PROBE_CLASH'), 0xFF8280                       -- CAM: the camera the players are drawn by [ROM 0x0155AA]
local NORMALS = { { 'far', '5' }, { 'near', '5' }, { 'crouch', '2' }, { 'toward', '6' }, { 'jump-up', '5', '8' }, { 'jump-forward', '5', '9' }, { 'jump-back', '5', '7' },
  { 'super-up', '5', '8', 'lilith' }, { 'super-forward', '5', '9', 'lilith' }, { 'super-back', '5', '7', 'lilith' } }   -- the last: only this character has it
local function normals()
  local n, seen = 0, {}
  for _, C in ipairs(CASES) do
    if not seen[C.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. C.slug .. ',', 1, true)) then
      seen[C.slug] = true
      for _, v in ipairs(NORMALS) do
        if (not v[4] or v[4] == C.slug) and not (v[1] == 'toward' and C.slug ~= 'zabel') and not (v[1] == 'jump-up' and C.slug == 'anakaris') then       -- his straight up is a float
          for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }) do
            leg({ slug = C.slug, input = v[1], kind = 'motion', motion = v[2], normal = v[1], jump = v[3], super = v[4] }, { b }, v[3] and 'air' or 'ground', false); n = n + 1
          end
        end
      end
    end
  end
  say('done ' .. n .. ' normals')
end
local MOVEMENTS = { { 'dash-forward', '66', 'dash' }, { 'dash-forward-held', '66', 'dash', held = true }, { 'dash-back', '44', 'dash' }, { 'dash-back-held', '44', 'dash', held = true },
  { 'air-dash-forward', '66', 'dash', air = true }, { 'air-dash-back', '44', 'dash', air = true }, { 'leap-up', '8', 'jump' }, { 'leap-forward', '9', 'jump' }, { 'leap-back', '7', 'jump' },
  { 'super-up', '28', 'super', only = 'lilith' }, { 'super-forward', '29', 'super', only = 'lilith' }, { 'super-back', '27', 'super', only = 'lilith' } }     -- hers alone [ROM 0x04DE62]
local function movements()
  local n, seen = 0, {}
  for _, C in ipairs(CASES) do
    if not seen[C.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. C.slug .. ',', 1, true)) then
      seen[C.slug] = true
      for _, v in ipairs(MOVEMENTS) do if not v.only or v.only == C.slug then
        leg({ slug = C.slug, input = v[1], kind = 'motion', motion = v[2], move = v[3], hold_on = v.held }, {}, v.air and 'air' or 'ground', false); n = n + 1
      end end
    end
  end
  say('done ' .. n .. ' movements')
end
-- WHEN IN A JUMP AN ATTACK COMES OUT (PROBE_PRESS=1): every button on every tick of each jump, nobody near. One line each:
--   press <slug> <jump-up|jump-forward|jump-back|super-..> <button> land=<tick the empty jump lands on> <press>:<tick the attack starts|->/<first tick its box is out before it lands|->/<tick it lands>,...
--   all ticks counted from the first of the jump (+0x06 == 6, or 0x0E for the super jump) = 1; <press> = the tick the button is first read on
--   A pass: `done presses`, and early presses all `-`
--   PROBE_PRESS=touch: does the latest one really hit? The other side is moved right in front of it once the attack began. One line each:
--   touch <slug> <jump> <button> land=<as above> <press>:<tick the attack starts>/<tick it hits|->/<tick it lands>,...     only the last three presses with the box out in the air
local function press(C, v, b, at, near)
  for k in pairs(held) do nb.unhold(k); held[k] = nil end
  nb.input.commit()
  assert(nb.state.load(('fixtures/vsavj/vsavj_p1_%s.nbs'):format(C.slug)))
  nb.mem.set_u8(W, SPEED_MENU - BASE, 0); nb.mem.set_u8(W, SPEED_BYTE - BASE, 0)
  for _ = 1, 8 do step({}) end
  local n, first, came, box, land, was, frames_, done, shown, sub, hit = 0, nil, nil, nil, nil, 0, 0, false, 0
  local hook = nb.dbg.on_exec(TICK, function()
    n = n + 1; nb.mem.set_u8(W, SPEED_BYTE - BASE, 0); local close = near and came
    nb.mem.set_u8(W, B2 - BASE + INVULN, close and 0 or 0x7F); vsav.poke(W, B2, 'x_pos', u16(B1, 0x10) + (close and (u8(B1, 0x0B) == 1 and near or -near) or GAP))
    if near and not hit and u8(B2, 5) == 2 then hit = n - first + 1 end
    if not first and u8(B1, 5) == 0 and u8(B1, 6) == (v[4] and 0x0E or 6) then first = n end
    if first then
      local t, air = n - first + 1, u8(B1, 0x38)
      local a, x = record(B1)
      if not came and at and t > at and air ~= 0 and (v[4] and t <= at + 2 and sub == 6 and u8(B1, 6) == 6 and cut(shown, a) or not v[4] and u8(B1, 0x105) ~= 0) then came = t end
      shown, sub = a, u8(B1, 6)
      if came and not box and air ~= 0 then if x ~= 0 then box = t end end
      if not land and air == 0 and was ~= 0 then land = t; done = true end
      was = air
    end
  end)
  local function go(k) step(k); frames_ = frames_ + 1 end
  if v[4] then for _ = 1, 2 do go(TR:sticks('2')) end end
  for _ = 1, 120 do
    local t = first and n - first + 2 or 1                                     -- the tick the next step makes
    go(cat(t <= 4 and TR:sticks(v[3]) or {}, at and first and (t == at or t == at + 1) and { TR.S[b] } or {}))
    if done then break end
  end
  nb.dbg.off_exec(hook)
  if n ~= frames_ then error('NOT NORMAL SPEED ' .. C.slug) end
  return land, came, box, hit
end
local function super_specials()                            -- PROBE_SUPER=1: the specials out of Lilith's super jump, `leg` lines with air+up, air+forward or air+back
  local n = 0
  for _, C in ipairs(CASES) do if C.slug == 'lilith' and (STANCES[C.slug .. ' ' .. C.input] or ''):find('air', 1, true) then
    for _, v in ipairs({ { 'up', '8' }, { 'forward', '9' }, { 'back', '7' } }) do for _, b in ipairs(C.kind == 'seq' and { {} } or PRESS[C.btn or ''] or { {} }) do
      local D = {}; for k, w in pairs(C) do D[k] = w end; D.super, D.jump = v[1], v[2]
      leg(D, b, 'air', false); n = n + 1
    end end
  end end
  say('done ' .. n .. ' legs')
end
local function presses()
  local seen = {}
  for _, C in ipairs(CASES) do
    if not seen[C.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. C.slug .. ',', 1, true)) then
      seen[C.slug] = true
      for _, v in ipairs(NORMALS) do
        if v[3] and (not v[4] or v[4] == C.slug) and not (v[1] == 'jump-up' and C.slug == 'anakaris') then
          local land = press(C, v)
          for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }) do
            local t = {}
            if os.getenv('PROBE_PRESS') == 'touch' then
              for at = land, 2, -1 do local _, came, box = press(C, v, b, at)
                if came and box then local l, hit; for _, near in ipairs({ 30, 50, 15, 70 }) do local h, _, x; l, _, x, h = press(C, v, b, at, near); hit = hit or h; if hit then break end end
                  t[#t + 1] = ('%d:%d/%s/%s'):format(at, came, hit or '-', l or '-'); if #t == 3 then break end end end
              say(('touch %s %s %s land=%d %s'):format(C.slug, v[1], b, land, #t > 0 and table.concat(t, ',') or '-'))
            else
            for at = 2, land do local l, came, box = press(C, v, b, at); t[#t + 1] = ('%d:%s/%s/%s'):format(at, came or '-', box or '-', l or '-') end
            say(('press %s %s %s land=%d %s'):format(C.slug, v[1], b, land, table.concat(t, ',')))
            end
          end
        end
      end
    end
  end
  say('done presses')
end
local walled = 0
local function clash(A, ab, B, bb, dist, delay, after)
  after = after or os.getenv('PROBE_AFTER') and 'free'
  for k in pairs(held) do nb.unhold(k); held[k] = nil end
  nb.input.commit()
  assert(nb.state.load(('fixtures/vsavj/vsavj_p1_%s.nbs'):format(A.slug)))
  nb.mem.set_u8(W, SPEED_MENU - BASE, 0); nb.mem.set_u8(W, SPEED_BYTE - BASE, 0)
  for _, b in ipairs({ B1, B2 }) do nb.mem.set_u8(W, b - BASE + PLAYER.METER_STOCKS, 3) end
  step({}); vsav.poke(W, B2, 'x_pos', u16(B1, 0x10) + dist)
  local L, R = u16(CAM, 0x44) + 24, u16(CAM, 0x46) + 384 - 24                  -- [ROM 0x01F20C] how far the left side of the screen may go; a player stays 24 inside
  if os.getenv('PROBE_WALL') then                                             -- four starts in turn: her back to the right wall, his to the left, and both again 30 away from it
    local off = walled % 4 > 1 and 30 or 0; local x = walled % 2 == 0 and R - off - dist or L + off; walled = walled + 1
    for _ = 1, 70 do vsav.poke(W, B1, 'x_pos', x); vsav.poke(W, B2, 'x_pos', x + dist); step({}) end
  end
  for _ = 1, 7 do step({}) end
  local rows, sa, sb, ha, hb, xa, xb, up, ra, rb, cam, ga, gb = 0
  local did, idle = {}, 0
  local floor, was = s16(B1, 0x14), {}
  local pic, armed, went                                          -- for an attack out of the super jump: the picture before, and whether the button went down
  local hook = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W, SPEED_BYTE - BASE, 0); rows = rows + 1
    local function started(b, C)
      local s = u8(b, 6)
      if C and C.move then return u8(b, 5) == 0 and (C.move == 'dash' and u8(b, DASHING) ~= 0 or C.move == 'jump' and s == 6 or C.move == 'super' and s == 0x0E) end
      if C and C.super and C.normal then local a, r = pic, u32(b, 0x1C); pic = r; return u8(b, 5) == 0 and s == 6 and a and cut(a, r) and armed end
      if C and C.jump and not C.normal and not went then return false end                       -- the super jump itself is a special move too
      if C and C.normal then return u8(b, 5) == 0 and (C.jump and u8(b, 0x105) ~= 0 or not C.jump and s == 0x0A) end
      return u8(b, 5) == 0 and (s == 0x0E or s == 0x10 or s == 0x12)
    end
    if not sa and started(B1, A) then sa, xa, up, ra = rows, was[1] or u16(B1, 0x10), (was[2] or s16(B1, 0x14)) - floor, u32(B1, 0x1C); cam = was[4] or { s16(CAM, 0x20), s16(CAM, 0x24) }; if not B then xb = u16(B2, 0x10) end end
    if not sb and started(B2, B) then sb, xb, rb = rows, was[3] or u16(B2, 0x10), u32(B2, 0x1C) end
    was = { u16(B1, 0x10), s16(B1, 0x14), u16(B2, 0x10), { s16(CAM, 0x20), s16(CAM, 0x24) } }
    if not ga and u8(B1, 5) == 6 and u8(B1, 4) == 2 then ga = rows end
    if not gb and u8(B2, 5) == 6 and u8(B2, 4) == 2 then gb = rows end
    if not ha and u8(B1, 5) == 2 then ha = rows end
    if not hb and u8(B2, 5) == 2 then hb = rows end
    if after then
      local pa, la = doing(B1); local pb, lb, how = doing(B2)
      did[rows] = { pa, la, pb, lb, how }; idle = pa == 'free' and pb == 'free' and idle + 1 or 0
    end
  end)
  local la, lb = frames(A, ab, TR), B and frames(B, bb, TR2) or {}
  local press = math.max(#la, #lb - delay) + ((A.super or A.jump and not A.normal) and 0 or 1)               -- the frame A presses on; for a special in the air and out of the super jump the very tick leg() does
  local n, last, up_once = 0, press + (after and 600 or 200), false
  if A.jump then                                                              -- the same jump and height as in leg()
    local y = floor
    if A.super then for _ = 1, 2 do step(TR:sticks('2')); n = n + 1 end end
    for _ = 1, 40 do step(TR:sticks(A.jump)); n = n + 1; if u8(B1, 0x38) ~= 0 then break end end
    for _ = 1, 40 do step({}); n = n + 1; local now = s16(B1, 0x14); if now - floor >= HIGH or now < y then break end; y = now end
  end
  for f = 1, last do
    local ka, kb = la[f - press + #la], lb[f - press - delay + #lb]
    if after == 'block' and f >= press then kb = TR2:sticks(A.jump and '4' or '1') end
    if f == press + 1 or f > press and (A.move == 'jump' or A.move == 'super') and u8(B1, 0x38) == 0 and not up_once then ka = la[#la] end
    if u8(B1, 0x38) ~= 0 then up_once = true end
    if B and f == press + delay + 1 then kb = lb[#lb] end
    armed = f == press or f == press + 1; went = went or armed
    step(cat(ka, kb)); n = n + 1
    if after then local met = hb or gb or after == 'free' and (ha or ga); if met and idle >= 3 or not met and f > press + 200 then break end elseif (ha or hb) and n > math.max(ha or 0, hb or 0) + 3 then break end
  end
  nb.dbg.off_exec(hook)
  if rows ~= n then error('NOT NORMAL SPEED ' .. A.slug) end
  local function rel(k) return k and sa and tostring(k - sa + 1) or '-' end
  if after and after ~= 'free' then
    local at, a, b, good, bad = math.min(hb or 1e9, gb or 1e9), {}, {}, 0, 0
    if not sa or at == 1e9 then return say(('contact %s %s %s %s d=%d none'):format(A.slug, A.input:gsub(' ', '_'), table.concat(ab, '+'), after, dist)) end
    for k = at, rows do
      a[#a + 1], b[#b + 1] = did[k][1], did[k][3]
      for i = 1, 3, 2 do                                  -- "free in N" on tick k: its role must first be "none" on k + N
        local left = did[k][i + 1]
        if left then local f, again = k, false              -- a new hit in between is nothing it could know: left out, as in nbneo-rr's lua/checks/phase-strip-truth-check.lua
          while did[f] and did[f][i] ~= 'free' and did[f][i] ~= 'busy' and did[f][i] ~= 'falling' do f = f + 1; again = again or did[f] and did[f][i]:sub(1, 1) == '+' and did[f - 1][i]:sub(1, 1) ~= '+' end
          if did[f] and not again then if f == k + left then good = good + 1 else bad = bad + 1 end end end
      end
    end
    return say(('contact %s %s %s %s d=%d a=%X h=%d at=%s how=%s said=%d/%d A=%s D=%s'):format(A.slug, A.input:gsub(' ', '_'), table.concat(ab, '+'), after, xb - xa, ra, up, rel(at),
      gb and gb == at and 'grab' or did[at][5] == 0xFF and 'block' or 'hit', good, good + bad, runs(a), runs(b)))
  end
  local tail = ''
  if after then                                          -- the first tick each can act after the contact; standing up from a crouch comes later and does not count
    local f = {}
    for i = 1, 3, 2 do local k = rows; while k > 0 and did[k][i] == 'free' do k = k - 1 end; f[#f + 1] = k < rows and (ha or hb or ga or gb) and rel(k + 1) or '-' end
    tail = (' free=%s,%s'):format(f[1], f[2])
  end
  say(('clash %s %s %s %s %s d=%s S=%s,%s hit=%s,%s%s h=%s cam=%s a=%s b=%s'):format(A.slug, A.input:gsub(' ', '_'), #ab > 0 and table.concat(ab, '+') or '-', B and B.input:gsub(' ', '_') or '-',
    B and #bb > 0 and table.concat(bb, '+') or '-', xa and xb and tostring(xb - xa) or '-', rel(sa), rel(sb), rel(ha), rel(hb), (ga or gb) and (' grab=%s,%s'):format(rel(ga), rel(gb)) or '', up or '-', cam and ('%d,%d'):format(cam[1] - xa, cam[2]) or '-', ra and ('%X'):format(ra) or '-', rb and ('%X'):format(rb) or '-') .. (os.getenv('PROBE_WALL') and (' wall=%s,%s'):format(sa and xa and L - 24 - xa or '-', sa and xa and R + 24 - xa or '-') or '') .. tail)
end
-- guarding: see PROBE_CLASH=guard above
local FREE_AT, NEXT_AT = {}, {}                             -- first free tick of the defender, and of the attacker, in the exchange that is only guarded
local WALL = os.getenv('PROBE_WALL')
-- The loose objects: projectiles in the pool of 32 above, and sparks, flashes and dust in the one behind it [MEASURED: 40 slots of 0x80 from 0xFFB400]. +0 in use, +1 shown,
-- +2 type (2 = the spark of a touch, made at 0x018F38), +3 kind. Types 1, 3 and 0x20 are left out: writing on the screen, shadows, and small bats Morrigan has standing by.
local LOOSE, ASIDE = {}, { [1] = true, [3] = true, [0x20] = true }
for i = 0, SLOTS - 1 do LOOSE[#LOOSE + 1] = POOL + i * 0x100 end
for i = 0, 39 do LOOSE[#LOOSE + 1] = 0xFFB400 + i * 0x80 end
-- press: for stance 'jump', the input of the jump on which the button goes down; quiet: only try whether it touches
-- sp: for stance 'special', { C = the case, b = its buttons, high = it has to be guarded standing }
-- way, for the jumps: { up = direction of the attacker's jump, route = { [input] = keys } on the way to the attack, list = the frames of a special done in the air
-- (press_at = its last), air = direction the one who guards jumps in, air_at = input their jump begins with, ready = input to try a ground normal on (returns the tick
-- it came out on, read at the top of a tick like everything here), known = the tick found that way,
-- turn = for a jump over the one who guards: the input from which they hold the other direction }
local AFTER = {}                                           -- ticks from landing to that, per attack
local function guarding(slug, attacks, stance, btn, dist, act, again, press_at, quiet, sp, way)
  way = way or {}
  local jump = stance:sub(1, 4) == 'jump'; local high = jump or sp and sp.high or way.air; local plain = high and 'stand' or 'crouch'
  for k in pairs(held) do nb.unhold(k); held[k] = nil end
  nb.input.commit()
  assert(nb.state.load(('fixtures/vsavj/vsavj_p1_%s.nbs'):format(slug)))
  nb.mem.set_u8(W, SPEED_MENU - BASE, 0); nb.mem.set_u8(W, SPEED_BYTE - BASE, 0)
  for _, b in ipairs({ B1, B2 }) do nb.mem.set_u8(W, b - BASE + PLAYER.METER_STOCKS, 3) end
  local BA, BD, TA, TD = B1, B2, TR, TR2; if not attacks then BA, BD, TA, TD = B2, B1, TR2, TR end
  local down = stance == 'crouch' and TA:sticks('2') or {}
  step({}); vsav.poke(W, B2, 'x_pos', u16(B1, 0x10) + dist)
  if WALL then                                              -- the back of the one who guards to the wall
    local L, R = u16(CAM, 0x44) + 24, u16(CAM, 0x46) + 384 - 24; local x = attacks and R - dist or L
    for _ = 1, 70 do vsav.poke(W, B1, 'x_pos', x); vsav.poke(W, B2, 'x_pos', x + dist); step({}) end
  end
  for _ = 1, 7 do step(down) end
  local go_at, landed
  local rows, S, at, how, n = {}, nil, nil, nil, 0
  local floor, pushed, count, cancelled = s16(B1, 0x14)
  local met = {}
  local loose, now = {}, {}                                 -- loose: what came up since the attack began; now: slot -> its entry, or false for what was there before
  local hook = nb.dbg.on_exec(TICK, function()
    nb.mem.set_u8(W, SPEED_BYTE - BASE, 0)
    local r, k = { w = u8(BD, 0x1AB), s = u8(BD, 0x158) }, #rows + 1
    for i, b in ipairs({ BA, BD }) do
      local ph, _, kind, still = doing(b, true)
      r[i] = { x = u16(b, 0x10), y = s16(b, 0x14) - floor, a = u32(b, 0x1C), f = u8(b, 0x0B), sub = u8(b, 6), air = u8(b, 0x38) ~= 0, ph = ph, kind = kind, still = still }
      if S and u8(b, 5) == 2 and still > rows[k - 1][i].still then met[#met + 1] = (k - S + 1) .. (i == 1 and ':a:' or ':d:') .. (kind == 0xFF and 'block' or 'hit') end
    end
    rows[k] = r
    if not S and sp then
      local s = u8(BA, 6)
      if sp.armed and (sp.throw and r[1].ph ~= 'free' or u8(BA, 5) == 0 and (s == 0x0E or s == 0x10 or s == 0x12)) then S = k; sp.id = ('%02X/%d'):format(u8(BA, 0x106), u8(BA, 0x102)) end
    elseif not S and u8(BA, 5) == 0 and u8(BA, 6) == (way.super and 0x0E or jump and 6 or 0x0A) then S = k end
    if way.sub and S and not way.came and r[1].sub == way.sub[1] and (not way.sub[2] or u8(BA, 7) == way.sub[2]) then way.came = k end
    if jump and S and not go_at then local s = r[1].sub; if way.list and (not way.super or press_at and k > press_at) and (s == 0x0E or s == 0x10 or s == 0x12) then go_at = k; way.id = ('%02X/%d'):format(u8(BA, 0x106), u8(BA, 0x102)) elseif way.super and press_at and k > press_at + 2 and r[1].sub == 6 and rows[k - 1][1].sub == 6 and cut(rows[k - 1][1].a, r[1].a) then go_at = k elseif not way.list and not way.super and u8(BA, 0x105) ~= 0 and (not way.route or k >= (press_at or 0)) then go_at = k end end
    if jump and S and not landed and k > S + 8 and r[1].y == 0 then landed = k end
    if sp and S and u8(BD, 5) == 6 and not r.held then r[2].held = true; if not rows[k - 1][2].held then met[#met + 1] = (k - S + 1) .. ':d:grab'; if not at then at = k; how = 'grab' end end end
    if S and not at and u8(BD, 5) == 2 then at = k; how = r[2].kind == 0xFF and 'block' or 'hit' end
    if not quiet then for _, b in ipairs(LOOSE) do
      local ty = u8(b, 2)
      if u8(b, 0) == 0 or ASIDE[ty] then now[b] = nil
      elseif not S or k == S and now[b] == false then now[b] = false
      elseif now[b] ~= false then
        local o, a = now[b], u32(b, 0x1C)
        if o and o.ty ~= ty then o = nil end
        if u8(b, 1) == 0 or not Rom.is_data_ptr(a) then if o then now[b] = nil end
        else
          if not o then o = { from = k, ty = ty, kind = u8(b, 3), x = {}, y = {}, r = {} }; now[b] = o; loose[#loose + 1] = o end
          local n = #o.r + 1; o.x[n], o.y[n], o.r[n] = u16(b, 0x10), s16(b, 0x14) - floor, { a, u8(b, 0x0B) }
        end
      end
    end end
    if at and not pushed and u8(BD, 0x184) ~= 0 then pushed = k; count = u8(BD, 0x170) end
    if at and not cancelled and u8(BD, 0x3B5) == 6 and u8(BD, 5) == 0 then cancelled = k end
  end)
  local function go(a, d) step(cat(a, d)); n = n + 1 end
  local press = not sp and not way.list and cat(down, { TA.S[btn] }) or way.list and way.list(TA)
  if way.list then press = press[#press] end
  local back, low = TD:sticks((act == 'stand' or high and act ~= 'crouch') and '4' or '1'), TD:sticks('1')
  if jump then                                              -- the one who guards holds back from the press on: before it, that would be walking away
    local up, their, list = TA:sticks(way.up or '9'), way.air and TD:sticks(way.air), way.list and way.list(TA)
    local function theirs(f) f = f - way.air_at; return f < 0 and {} or way.deep and f < 2 and TD:sticks('2') or f < (way.deep and 6 or 4) and their or TD:sticks('4') end
    for f = way.air_at or 1, 0 do go({}, theirs(f)) end      -- her jump begins first
    if way.super then for _ = 1, 2 do go(TA:sticks('2'), {}) end end
    for f = 1, (press_at or 200) - 1 do
      local a = f <= 4 and up or way.route and way.route[f] and way.route[f](TA) or {}
      if list and press_at - f < #list then a = list[#list - (press_at - f)] end
      go(a, their and theirs(f) or {}); if not press_at and landed then break end
    end
    if not press_at then nb.dbg.off_exec(hook); return landed and landed - S, landed and math.abs(rows[landed][1].x - rows[S][1].x) end
  end
  if way.air and not jump then for f = 1, press_at - 1 do go({}, way.deep and f <= 2 and TD:sticks('2') or f <= (way.deep and 6 or 4) and TD:sticks(way.air) or TD:sticks('4')) end end
  if sp then                                                -- the one who guards stands still through the motion, and holds back from its last input on
    local list = frames(sp.C, sp.b, TA); sp.armed = false
    for i = 1, #list - 1 do go(list[i], {}) end
    local r = rows[#rows]; if r and r[2].ph ~= 'free' then nb.dbg.off_exec(hook); return end      -- the buttons of the motion were attacks themselves and touched
    sp.armed = true; go(list[#list], back); go(list[#list], back)
  else go(press, back); go(press, back) end
  local pressed = n
  local list, id = nil, table.concat({ slug, tostring(attacks), stance, btn, dist, again and 'again' or 'once' }, ' ')
  if act == 'cancel' then
    local who = attacks and 'morrigan' or slug
    for _, C in ipairs(CASES) do if C.slug == who and C.input:sub(1, 5) == '623+P' or C.slug == who and C.input:sub(1, 5) == '623+K' then
      if (STANCES[who .. ' ' .. C.input] or ''):find('guard', 1, true) and not list then list = frames(C, #C.input == 5 and { C.input:sub(5) == 'P' and 'lp' or 'lk' } or PRESS[C.btn][1], TD) end end end
    if not list then nb.dbg.off_exec(hook); return end
  end
  local pair, idle, second = act:match('^push%-(.)$'), 0, false
  for f = 1, 400 do
    if sp or (way.up or way.air) and not way.turn then back = TD:sticks((act == 'stand' or high and act ~= 'crouch') and '4' or '1') end
    if way.turn then back = { attacks == (#rows >= way.turn) and (attacks and 'p2 left' or 'p1 left') or (attacks and 'p2 right' or 'p1 right') } end      -- away from where the attacker is now: some cross over
    local a, d = down, back
    if at then
      local since = #rows - at + 1                         -- 1 = the input right after the contact
      if again and jump then back = low; d = low end          -- high for the jump, low for what follows
      if again and not second then a = since % 2 == 1 and press or down; if jump then a = NEXT_AT[id] and (#rows == NEXT_AT[id] - 1 or #rows == NEXT_AT[id]) and cat(TA:sticks('2'), { TA.S.lk }) or TA:sticks('2') end; for k = at + 2, #rows do if rows[k][2].ph:sub(1, 1) == '+' and rows[k - 1][2].ph:sub(1, 1) ~= '+' then second = true end end; if since > 70 then second = true end end
      if pair and not pushed and since <= 16 then d = cat(back, { TD.S[pair .. (since % 2 == 1 and 'p' or 'k')] }) end
      if list and list[since] then d = list[since] elseif list and since == #list + 1 then d = list[#list] end
      if act == 'strike' and FREE_AT[id] and (#rows == FREE_AT[id] - 1 or #rows == FREE_AT[id]) then d = cat(TD:sticks('1'), { TD.S.lk }) end
    end
    if way.ready then a = #rows == way.ready - 1 and cat(TA:sticks('2'), { TA.S.lk }) or {} end
    if #rows >= 1 and rows[#rows][1].ph == 'free' and rows[#rows][2].ph == 'free' then idle = idle + 1 else idle = 0 end
    if S and idle >= ((sp or way.list) and not at and 60 or 4) and (not again or second) or not at and #rows > (sp and pressed + (S and 200 or 20) or press_at and press_at + 70 or 90) then break end
    if quiet and jump and landed and not at and not way.list then break end
    go(a, d)
    if way.ready then local r = rows[#rows]; if #rows >= way.ready and not r[1].air and r[1].sub == 0x0A then nb.dbg.off_exec(hook); return #rows elseif #rows > way.ready + 3 then nb.dbg.off_exec(hook); return end end
  end
  nb.dbg.off_exec(hook)
  if #rows ~= n then error('NOT NORMAL SPEED ' .. slug) end
  local head = ('guard %s %s %s %s d=%d do=%s again=%d' .. (WALL and ' wall=1' or '')):format(attacks and slug or 'morrigan', attacks and 'morrigan' or slug, stance, btn, dist, act, again and 1 or 0)
  if quiet and sp then return S and at and (how == 'grab' or not sp.throw and rows[S][2].ph == 'free') and how end
  if quiet == 'land' then for k = way.list and go_at or at or 1e9, #rows do if at and go_at and k > go_at + 1 and not rows[k][1].air then return k end end; return end
  if quiet == 'way' then return way.came end
  if quiet == 'when' then                                   -- where in their own jump the one who guards was touched
    local from; for k = 1, at or 0 do if not from and (rows[k][2].sub == 6 or rows[k][2].sub == 0x0E) then from = k end end
    if at and from and rows[at][2].y > 0 and go_at and rows[at][1].y > 0 then return how, rows[at][2].y, at - from + 1, (rows[at][2].y >= rows[at - 1][2].y and 'up' or 'down') .. ((rows[at][1].x < rows[at][2].x) ~= (rows[S][1].x < rows[S][2].x) and 'crossed' or '') end; return end
  if quiet and way.list then return S and at and go_at and at > go_at and how end
  if quiet and way.air then return S and at and rows[at][2].y > 0 and (not jump or go_at and rows[at][1].y > 0) and how, at and rows[at][2].y end
  if quiet and way.over then return S and at and go_at and rows[at][1].y > 0 and (rows[at][1].x < rows[at][2].x) ~= (rows[S][1].x < rows[S][2].x) and how, at and rows[at][1].y end
  if quiet then return S and at and go_at and rows[at][1].y > 0 and how, at and rows[at][1].y end
  if not S or not at then return act ~= plain and say(head .. ' none') end
  if act == plain then                                      -- when each is free: the string has its own answer for the one who guards, after its last block
    for i, t in ipairs({ NEXT_AT, FREE_AT }) do
      local k = at; while rows[k] and rows[k][i].ph ~= 'free' do k = k + 1 end
      if i == 2 or not again then t[id] = k end
      if i == 1 and not again then t[id:gsub('once$', 'again')] = way.known or k end
    end
  end
  local ch, sign, x0, last = { {}, {}, {}, {}, {}, {}, {}, {}, {} }, rows[S][1].x < rows[S][2].x and 1 or -1, rows[S - 1][1].x, #rows
  while last > at and rows[last][1].ph == 'free' and rows[last][2].ph == 'free' do last = last - 1 end
  for k = S, math.min(#rows, last + 1) do
    for i = 1, 2 do
      local r, c = rows[k][i], (i - 1) * 4
      ch[c + 1][#ch[c + 1] + 1] = ('%d'):format((r.x - x0) * sign + 0); ch[c + 2][#ch[c + 2] + 1] = tostring(r.y)
      ch[c + 3][#ch[c + 3] + 1] = (r.f ~= rows[S][i].f and '~' or '') .. ('%X'):format(r.a); ch[c + 4][#ch[c + 4] + 1] = r.ph
    end
    ch[9][#ch[9] + 1] = rows[k].w == rows[k].s and tostring(rows[k].w) or rows[k].w .. '/' .. rows[k].s
  end
  if sp or way.list then head = head .. ' move=' .. (sp or way).id end
  if go_at then head = head .. ' go=' .. (go_at - S + 1) end
  if way.turn and way.turn < 999 then head = head .. ' turn=' .. (way.turn - S + 1) end
  if way.known then head = head .. ' ready=' .. (way.known - S + 1) end
  local t = { head, 'at=' .. (at - S + 1), 'how=' .. how, 'press=' .. (pushed and count .. '/' .. (pushed - S + 1) or '-'), 'cancel=' .. (cancelled and cancelled - S + 1 or '-'), 'met=' .. table.concat(met, ',') }
  for i, name in ipairs({ 'ax', 'ay', 'ar', 'aw', 'dx', 'dy', 'dr', 'dw', 'w' }) do t[#t + 1] = name .. '=' .. runs(ch[i]) end
  local fx = {}
  for _, o in ipairs(loose) do
    local x, y, a = {}, {}, {}
    for n = 1, math.min(#o.r, math.min(#rows, last + 1) - o.from + 1) do x[n] = ('%d'):format((o.x[n] - x0) * sign); y[n] = tostring(o.y[n]); a[n] = (o.r[n][2] ~= rows[S][1].f and '~' or '') .. ('%X'):format(o.r[n][1]) end
    if #x > 0 then fx[#fx + 1] = ('%d:%02X.%02X:%s;%s;%s'):format(o.from - S + 1, o.ty, o.kind, runs(x), runs(y), runs(a)) end
  end
  t[#t + 1] = 'fx=' .. (#fx > 0 and table.concat(fx, '|') or '-')
  say(table.concat(t, ' ')); return true
end
local WANT = os.getenv('PROBE_GUARD') or 'normals'                              -- normals or specials
-- a row of a jumping attack, with the first tick a ground normal comes out on after it: the game asks for one on the landing tick itself [ROM 0x022C4C]
local function jumping(slug, attacks, stance, btn, d, act, again, p, way)
  local w = {}; for k, v in pairs(way or {}) do w[k] = v end
  local land = guarding(slug, attacks, stance, btn, d, act, false, p, 'land', nil, w)
  local id = table.concat({ slug, tostring(attacks), stance, btn, p }, ' ')
  if land and not AFTER[id] then for t = land - 2, land + 40 do w.ready = t; local k = guarding(slug, attacks, stance, btn, d, act, false, p, true, nil, w); if k then AFTER[id] = k - land; break end end end
  if land and AFTER[id] then w.known = land + AFTER[id] end
  w.ready = nil
  return guarding(slug, attacks, stance, btn, d, act, again, p, false, nil, w)
end
local function special_guards()
  local list = {}
  for _, C in ipairs(CASES) do
    local from = STANCES[C.slug .. ' ' .. C.input] or 'ground'
    if (C.kind == 'motion' and #C.motion > 0 and C.btn ~= '' or C.kind == 'charge' or C.kind == 'split' or C.kind == 'seq') and not C.down and C.btn ~= 'START' and from:find('ground', 1, true) then
      local T = list[C.slug] or { n = 0 }; list[C.slug] = T
      if not T[C.input] then                                -- one input can start several moves; which came out is read
        T[C.input] = true
        local D = {}; for k, v in pairs(C) do D[k] = v end
        if D.kind == 'charge' and D.hold == '4' then D.hold = '1' end      -- down-back charges back too, without walking away
        if D.btn == 'P/K' then D.btn = 'P' end
        local presses = D.kind == 'seq' and { {} } or PRESS[D.btn] or {}
        for i, b in ipairs(presses) do T.n = T.n + 1; T[T.n] = { C = D, b = b, key = C.input:gsub(' ', '_') .. '/' .. (#presses == 1 and '-' or #b == 2 and 'es' or b[1]) } end
      end
    end
  end
  for slug, T in pairs(list) do T.n = T.n + 1; T[T.n] = { C = { slug = slug, input = 'Throw', kind = 'motion', motion = '6' }, b = { 'hp' }, key = 'Throw/hp', throw = true } end
  local seen = {}
  for _, X in ipairs(CASES) do if not seen[X.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. X.slug .. ',', 1, true)) then
    seen[X.slug] = true
    for _, attacks in ipairs(X.slug == 'morrigan' and { true } or { true, false }) do for _, m in ipairs(list[attacks and X.slug or 'morrigan']) do if not INPUT or INPUT == m.C.input then
      local function play(d, act, quiet, high) return guarding(X.slug, attacks, 'special', m.key, d, act, false, nil, quiet, { C = m.C, b = m.b, throw = m.throw, high = high }) end
      local found
      local tries, last = m.throw and { 30, 20 } or m.C.kind == 'seq' and { 80, 95, 110, 125, 150, 190 } or { 50, 35, 20, 65, 80, 95, 110, 130, 150, 175 }, nil
      for i = 1, #tries + 1 do
        local d = tries[i] or last; if not d then break end
        local low = play(d, 'crouch', true)
        local up = low ~= 'block' and play(d, 'stand', true, true)
        if low == 'hit' and not up and tries[i] then last = last or d; low = nil end      -- a high guard was not touched from there: look for a place where it is, or take this one
        if low or up then
          found = true
          if low == 'block' or up == 'block' then
            for _, act in ipairs(low == 'block' and { 'crouch', 'stand' } or { 'stand', 'crouch' }) do play(d, act, false, low ~= 'block') end
            for _, act in ipairs({ 'push-l', 'push-m', 'push-h', 'cancel', 'strike' }) do play(d, act, false, low ~= 'block') end
          else for _, act in ipairs({ 'crouch', 'stand' }) do play(d, act, false) end end
          break
        end
      end
      if not found then say(('guard %s special %s none'):format(attacks and X.slug .. ' morrigan' or 'morrigan ' .. X.slug, m.key)) end
    end end end
  end end
end
-- PROBE_GUARD=jumps: everything about jumping that a plain forward jump does not show. PROBE_INPUT: only jump-early, jump-up, jump-over,
-- jump-dash, jump-twice, jump-float, jump-super, jump-superspecial, jump-special, airguard (PROBE_BUTTON: one of the six), air-super or air; PROBE_MOVE: of jump-special only this input. games/vsav/sources/guard-jump-census.txt is all of it, a file
-- per part and character, in 10 minutes with 9 at a time. PASS: each ends `done clashes`, and a second time gives the same text.
local function jump_guards()
  local BTN = { 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }
  local function dash(from) return function(TA) return { [from] = TA:sticks('6'), [from + 2] = TA:sticks('6') } end end
  -- how a character moves again in the air: { its name, sub-state and phase that tell it began, keys by input }
  local AGAIN = { zabel = { 'dash', { 0x14 }, dash }, leilei = { 'dash', { 0x14 }, dash }, qbee = { 'dash', { 0x14 }, dash }, jedah = { 'dash', { 0x14 }, dash },
    bulleta = { 'twice', { 6, 0x12 }, function(from) return function(TA) return { [from] = TA:sticks('9'), [from + 1] = TA:sticks('9') } end end } }
  local FLOAT = { 'float', { 6, 0x10 }, function() return function(TA) local t = {}; for f = 5, 90 do t[f] = TA:sticks('9') end return t end end }
  local function route(make, from) local t = {}; for f = 1, 95 do t[f] = function(TA) return make(from)(TA)[f] or {} end end return t end
  local seen = {}
  for _, X in ipairs(CASES) do if not seen[X.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. X.slug .. ',', 1, true)) then
    seen[X.slug] = true
    for _, attacks in ipairs(X.slug == 'morrigan' and { true } or { true, false }) do
      local who = attacks and X.slug or 'morrigan'
      local function want(part) return not INPUT or INPUT == part end
      local function none(stance, b, act) say(('guard %s %s %s%s none'):format(attacks and X.slug .. ' morrigan' or 'morrigan ' .. X.slug, stance, b, act and ' do=' .. act or '')) end
      local function arc(way) return guarding(X.slug, attacks, 'jump', 'lp', 250, 'stand', false, nil, false, nil, way) end
      -- the latest press that touches a standing guard from the first of the distances that has one
      local function latest(stance, b, dists, last, first, way)
        for _, d in ipairs(dists) do for t = last, first, -1 do if guarding(X.slug, attacks, stance, b, d, 'stand', false, t, true, nil, way) then return d, t end end end
      end
      local function rows(stance, b, d, p, acts, way) for _, act in ipairs(acts) do jumping(X.slug, attacks, stance, b, d, act, false, p, way) end end
      local land, far = arc({ up = '9' })
      if want('jump-early') and land then for _, b in ipairs(BTN) do
        local d, p
        for _, short in ipairs({ 40, 10, 70 }) do for t = 8, land do if guarding(X.slug, attacks, 'jump-early', b, far + short, 'stand', false, t, true) then d, p = far + short, t; break end end; if d then break end end
        if d then rows('jump-early', b, d, p, { 'stand', 'strike' }) else none('jump-early', b) end
      end end
      if want('jump-up') and not (who == 'anakaris') then
        local up = { up = '8' }; local l = arc(up)
        for _, b in ipairs(BTN) do
          local d, p = latest('jump-up', b, { 55, 40, 30 }, l + 2, 8, up)
          if d then rows('jump-up', b, d, p, { 'stand', 'crouch', 'strike' }, up) else none('jump-up', b) end
        end
      end
      if want('jump-over') and land then for _, b in ipairs(BTN) do
        local d, p                                         -- a cross-up: who keeps holding the direction from before is hit
        for _, less in ipairs({ 15, 30, 45, 60, 75, 5 }) do for t = land + 2, 8, -1 do
          if guarding(X.slug, attacks, 'jump-over', b, far - less, 'stand', false, t, true, nil, { up = '9', over = true, turn = 999 }) == 'hit' then d, p = far - less, t; break end
        end if d then break end end
        if d then
          -- the latest input on which changing the direction still blocks; and the same without changing
          local function with(turn) return { up = '9', over = true, turn = turn } end
          local turn, how; for t = land + 8, 20, -1 do if guarding(X.slug, attacks, 'jump-over', b, d, 'stand', false, p, true, nil, with(t)) == 'block' then turn = t; break end end
          rows('jump-over', b, d, p, { 'stay' }, with(999))
          if turn then rows('jump-over', b, d, p, { 'stand', 'strike' }, with(turn)) end
        else none('jump-over', b) end
      end end
      local kinds = { AGAIN[who] }; if who == 'qbee' then kinds[#kinds + 1] = FLOAT end
      for _, K in ipairs(kinds) do local stance = 'jump-' .. K[1]; if want(stance) then
        local way
        for from = 6, 30 do local w = { up = '9', sub = K[2], route = route(K[3], from) }; guarding(X.slug, attacks, 'jump', 'lp', 300, 'stand', false, nil, false, nil, w); if w.came then w.came = nil; way = w; break end end
        if not way then none(stance, '-') else
          local l, a = arc(way); l, a = l or 90, a or 250
          for _, b in ipairs(BTN) do
            local d, p = latest(stance, b, { a + 40, a + 20, a, a - 40, a - 80 }, math.min(l, 92), 12, way)
            if d then rows(stance, b, d, p, { 'stand', 'crouch', 'strike' }, way) else none(stance, b) end
          end
        end
      end end
      if want('jump-super') and who == 'lilith' then             -- down, then the jump: only this character has it
        local way, stance = { up = '9', super = true }, 'jump-super'; local l, a = arc(way)
        for _, b in ipairs(BTN) do
          local d, p = latest(stance, b, { a + 40, a + 20, a, a - 40, a - 80 }, l, 12, way)
          if d then rows(stance, b, d, p, { 'stand', 'crouch', 'strike' }, way) else none(stance, b) end
        end
      end
      if want('jump-special') and land then
        local done = {}
        for _, C in ipairs(CASES) do if C.slug == who and not done[C.input] and (C.kind == 'motion' and #C.motion > 0 and C.btn ~= '' or C.kind == 'split' or C.kind == 'seq') and C.btn ~= 'START' and (STANCES[C.slug .. ' ' .. C.input] or ''):find('air', 1, true) and (not os.getenv('PROBE_MOVE') or os.getenv('PROBE_MOVE') == C.input) then
          done[C.input] = true
          local D = {}; for k, v in pairs(C) do D[k] = v end; if D.btn == 'P/K' then D.btn = 'P' end
          local presses = D.kind == 'seq' and { {} } or PRESS[D.btn] or {}
          for _, b in ipairs(presses) do
            local key = C.input:gsub(' ', '_') .. '/' .. (#presses == 1 and '-' or #b == 2 and 'es' or b[1])
            local way = { up = '9', list = function(TA) return frames(D, b, TA) end }
            local n, d, p = #way.list(TR), nil, nil
            for _, dd in ipairs({ far + 40, far + 90, far - 20, far - 70, far + 150 }) do for t = land, n + 5, -2 do
              if guarding(X.slug, attacks, 'jump-special', key, dd, 'stand', false, t, true, nil, way) then d, p = dd, t; break end end; if d then break end end
            if d then rows('jump-special', key, d, p, { 'stand', 'crouch', 'cancel', 'strike' }, way) else none('jump-special', key) end
          end
        end end
      end
      if want('jump-superspecial') and who == 'lilith' then      -- the specials out of that jump
        local jump = { up = '9', super = true }; local l, a = arc(jump)
        for _, C in ipairs(CASES) do if C.slug == who and (C.kind == 'seq' or C.kind == 'motion' and C.input == '236+P') and (STANCES[C.slug .. ' ' .. C.input] or ''):find('air', 1, true) then
          for _, b in ipairs(C.kind == 'seq' and { {} } or PRESS[C.btn]) do
            local key = C.input:gsub(' ', '_') .. '/' .. (C.kind == 'seq' and '-' or #b == 2 and 'es' or b[1])
            local way = { up = C.kind == 'seq' and '8' or '9', super = true, list = function(TA) return frames(C, b, TA) end }       -- forward, the first punch of the long input touches before the super does
            local n, d, p = #way.list(TR), nil, nil
            for _, dd in ipairs(C.kind == 'seq' and { 150, 130, 110, 170 } or { a + 40, a + 90, a - 20, a - 70 }) do for t = l, n + 12, -2 do
              if guarding(X.slug, attacks, 'jump-superspecial', key, dd, 'stand', false, t, true, nil, way) then d, p = dd, t; break end end; if d then break end end
            if d then rows('jump-superspecial', key, d, p, { 'stand', 'crouch', 'cancel', 'strike' }, way) else none('jump-superspecial', key) end
          end
        end end
      end
      -- when in a jump a guard works: Morrigan's jumping attacks against Lilith's plain jump and her super jump, in as many places as they touch. PROBE_FIRST=1: she jumps before the attacker does, for the way down. One line each:
      --   airguard <attacker> <defender> <plain|super> <button> <how>@<tick of the jump>/<height><up|down>[crossed: the attacker was past them],...
      if want('airguard') and X.slug == 'lilith' and not attacks then
        for _, deep in ipairs({ false, true }) do for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }) do if not os.getenv('PROBE_BUTTON') or os.getenv('PROBE_BUTTON') == b then
          local got = {}
          for _, late in ipairs(os.getenv('PROBE_FIRST') and { -28, -20, -12, -4 } or { 1, 9, 17, 25 }) do for _, dd in ipairs({ far - 20, far - 50, far - 80 }) do for t = 6, 40, 2 do
            local how, y, tick, going = guarding(X.slug, attacks, 'jump', b, dd, 'air', false, t, 'when', nil, { air = '8', air_at = late, deep = deep })
            if how then got[#got + 1] = ('%s@%d/%d%s'):format(how, tick, y, going) end
          end end end
          say(('airguard morrigan lilith %s %s %s'):format(deep and 'super' or 'plain', b, #got > 0 and table.concat(got, ',') or '-'))
        end end end
      end
      if want('air-super') and X.slug == 'lilith' and not attacks then       -- her guard in the super jump, as `air` below
        local way = { air = '8', air_at = 1, deep = true }
        for _, b in ipairs(BTN) do
          local d, p
          for _, dd in ipairs({ 45, 30, 65 }) do for t = 40, 10, -2 do if guarding(X.slug, attacks, 'stand', b, dd, 'air-super', false, t, true, nil, way) then d, p = dd, t; break end end; if d then break end end
          if d then guarding(X.slug, attacks, 'stand', b, d, 'air-super', false, p, false, nil, way) else none('stand', b, 'air-super') end
          d = nil
          for _, dd in ipairs({ far - 20, far - 60, far + 20, far - 90 }) do for t = land or 40, 8, -2 do if guarding(X.slug, attacks, 'jump', b, dd, 'air-super', false, t, true, nil, way) then d, p = dd, t; break end end; if d then break end end
          if d then jumping(X.slug, attacks, 'jump', b, d, 'air-super', false, p, way) else none('jump', b, 'air-super') end
        end
      end
      -- the one who guards is in the air: against a ground normal, and against a jumping one
      if want('air') and not (attacks == false and X.slug == 'anakaris') then
        local way = { air = '8', air_at = 1 }
        for _, b in ipairs(BTN) do
          local d, p
          for _, dd in ipairs({ 45, 30, 65 }) do for t = 40, 8, -2 do if guarding(X.slug, attacks, 'stand', b, dd, 'air', false, t, true, nil, way) then d, p = dd, t; break end end; if d then break end end
          if d then guarding(X.slug, attacks, 'stand', b, d, 'air', false, p, false, nil, way) else none('stand', b, 'air') end
          d = nil
          for _, dd in ipairs({ far - 20, far - 60, far + 20, far - 90 }) do for t = land or 40, 8, -2 do if guarding(X.slug, attacks, 'jump', b, dd, 'air', false, t, true, nil, way) then d, p = dd, t; break end end; if d then break end end
          if d then jumping(X.slug, attacks, 'jump', b, d, 'air', false, p, way); if b == 'lp' then jumping(X.slug, attacks, 'jump', b, d, 'push-l', false, p, way) end else none('jump', b, 'air') end
        end
      end
    end
  end end
end
local function guards()
  if WANT == 'specials' then return special_guards() end
  if WANT == 'jumps' then return jump_guards() end
  local seen, dists, arc = {}, { 50, 40, 30, 20 }, {}
  for _, X in ipairs(CASES) do if not seen[X.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. X.slug .. ',', 1, true)) then
    seen[X.slug], arc = true, {}
    for _, attacks in ipairs(X.slug == 'morrigan' and { true } or { true, false }) do for _, stance in ipairs({ 'stand', 'crouch', 'jump' }) do for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }) do
      if stance == 'jump' and (not INPUT or INPUT == stance or INPUT == stance .. ' ' .. b) then
        -- a forward jump that comes down 40 pixels short of the one who guards, or nearer, and the latest press that still touches in the air, both a standing and a crouching guard; if there is none, a standing one
        local a = arc[attacks]; if not a then a = { guarding(X.slug, attacks, stance, b, 250, 'stand', false) }; arc[attacks] = a end
        local d, p, high, hd
        if a[1] then for _, short in ipairs({ 40, 25, 10 }) do for t = a[1] + 2, 8, -1 do
          if guarding(X.slug, attacks, stance, b, a[2] + short, 'stand', false, t, true) then
            if not high then high, hd = t, a[2] + short end
            if guarding(X.slug, attacks, stance, b, a[2] + short, 'crouch', false, t, true) then d, p = a[2] + short, t; break end
          end end
          if d then break end end end
        if not d then d, p = hd, high end
        if d then
          for _, act in ipairs({ 'stand', 'crouch', 'push-l', 'push-m', 'push-h', 'cancel', 'strike' }) do jumping(X.slug, attacks, stance, b, d, act, false, p) end
          for _, act in ipairs({ 'stand', 'strike' }) do jumping(X.slug, attacks, stance, b, d, act, true, p) end
        else say(('guard %s %s none'):format(attacks and X.slug .. ' morrigan' or 'morrigan ' .. X.slug, stance .. ' ' .. b)) end
      elseif stance ~= 'jump' and (not INPUT or INPUT == stance or INPUT == stance .. ' ' .. b) then for _, d in ipairs(dists) do
        local ok = guarding(X.slug, attacks, stance, b, d, 'crouch', false)      -- does it reach at all?
        if ok then
          for _, act in ipairs({ 'stand', 'push-l', 'push-m', 'push-h', 'cancel', 'strike' }) do guarding(X.slug, attacks, stance, b, d, act, false) end
          for _, act in ipairs({ 'crouch', 'strike' }) do guarding(X.slug, attacks, stance, b, d, act, true) end
          break
        end
        if d == dists[#dists] then say(('guard %s %s none'):format(attacks and X.slug .. ' morrigan' or 'morrigan ' .. X.slug, stance .. ' ' .. b)) end
      end end
    end end end
  end end
end
local function normal_clashes()
  local function pick(kinds) local t = {}
    for _, k in ipairs(kinds) do for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }) do t[#t + 1] = { { input = k[1], kind = 'motion', motion = k[2], normal = k[1], jump = k[3] }, { b } } end end
    return t end
  local ground, jumps, seen, seed = pick({ { 'stand', '5' }, { 'crouch', '2' } }), pick({ { 'jump-up', '5', '8' }, { 'jump-forward', '5', '9' } }), {}, 7
  local function rnd(n) seed = (seed * 1103515245 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
  local function with(m, slug) local C = {}; for k, v in pairs(m[1]) do C[k] = v end; C.slug = slug; return C end
  for _, X in ipairs(CASES) do
    if not seen[X.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. X.slug .. ',', 1, true)) then
      seen[X.slug] = true; seed = 7
      for _, m in ipairs(ground) do for _, d in ipairs({ 45, 75, 110 }) do clash(with(m, X.slug), m[2], nil, nil, d, 0) end end
      for _, m in ipairs(jumps) do if not (m[1].jump == '8' and X.slug == 'anakaris') then
        for _, d in ipairs(m[1].jump == '8' and { 50 } or { 110, 150 }) do clash(with(m, X.slug), m[2], nil, nil, d, 0) end end end
      for _ = 1, 40 do local a, b = ground[rnd(#ground)], ground[rnd(#ground)]; clash(with(a, X.slug), a[2], b[1], b[2], 40 + 5 * rnd(14), rnd(13) - 7) end
    end
  end
end
local function super_clashes()                             -- PROBE_CLASH=super: the super jump and the attacks out of it
  local b6, seed, hers = { 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }, tonumber(os.getenv('PROBE_SEED') or 7), {}
  local function rnd(n) seed = (seed * 1103515245 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
  local function normal(slug, k, m, j) return { slug = slug, input = k, kind = 'motion', motion = m, normal = k, jump = j, super = j and true } end
  for _, k in ipairs({ { 'stand', '5' }, { 'crouch', '2' } }) do for _, b in ipairs(b6) do hers[#hers + 1] = { normal('morrigan', k[1], k[2]), { b } } end end
  for _, v in ipairs({ { 'super-up', '8' }, { 'super-forward', '9' }, { 'super-back', '7' } }) do
    for _, b in ipairs(b6) do
      for _, d in ipairs(v[1] == 'super-up' and { 30, 50, 70 } or v[1] == 'super-back' and { 30, 45 } or { 60, 90, 120, 150, 180 }) do clash(normal('lilith', v[1], '5', v[2]), { b }, nil, nil, d, 0) end
      for _ = 1, 12 do local h = hers[rnd(#hers)]; clash(normal('lilith', v[1], '5', v[2]), { b }, h[1], h[2], (v[1] == 'super-forward' and 50 or 30) + 10 * rnd(v[1] == 'super-forward' and 14 or 6), rnd(35) - 1) end
    end
    for _ = 1, 40 do local h = hers[rnd(#hers)]; clash({ slug = 'lilith', input = v[1], kind = 'motion', motion = '2' .. v[2], move = 'super' }, {}, h[1], h[2], 30 + 10 * rnd(14), rnd(50) - 6) end
  end
end
local function air_clashes()                               -- PROBE_CLASH=air: Lilith's specials out of a jump and out of the super jump. PROBE_JUMP=air, air+up, air+forward or air+back: only those
  local b6, seed = { 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }, tonumber(os.getenv('PROBE_SEED') or 7)
  local function rnd(n) seed = (seed * 1103515245 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
  for _, v in ipairs({ { 'air', '8' }, { 'air+up', '8' }, { 'air+forward', '9' }, { 'air+back', '7' } }) do if not os.getenv('PROBE_JUMP') or os.getenv('PROBE_JUMP') == v[1] then
    for _, C in ipairs(CASES) do if C.slug == 'lilith' and (STANCES[C.slug .. ' ' .. C.input] or ''):find('air', 1, true) then
      for _, b in ipairs(C.kind == 'seq' and { {} } or PRESS[C.btn or ''] or { {} }) do
        local D = {}; for k, w in pairs(C) do D[k] = w end; D.jump, D.super, D.input = v[2], v[1] ~= 'air' and v[1]:sub(5) or nil, v[1] .. '/' .. C.input
        local far = v[1] == 'air+forward' and 110 or 0                          -- so that she does not land behind her
        for _, d in ipairs({ 40, 70, 100, 130, 160 }) do clash(D, b, nil, nil, far + d, 0) end
        for _ = 1, 12 do local k = rnd(2) == 1 and { 'stand', '5' } or { 'crouch', '2' }
          clash(D, b, { slug = 'morrigan', input = k[1], kind = 'motion', motion = k[2], normal = k[1] }, { b6[rnd(6)] }, far + 30 + 10 * rnd(14), rnd(45) - 1) end
      end
    end end
  end end
end
local function movement_clashes()                          -- dashes and jumps against Morrigan's normals and specials
  local seen, seed, hers = {}, 7, {}
  local function rnd(n) seed = (seed * 1103515245 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
  for _, k in ipairs({ { 'stand', '5' }, { 'crouch', '2' } }) do for _, b in ipairs({ 'mp', 'hp', 'mk', 'hk' }) do hers[#hers + 1] = { { slug = 'morrigan', input = k[1], kind = 'motion', motion = k[2], normal = k[1] }, { b } } end end
  for _, C in ipairs(CASES) do if C.slug == 'morrigan' and C.input == '236+P' then for i, b in ipairs(PRESS.P) do if i ~= 2 then hers[#hers + 1] = { C, b } end end end end
  for _, X in ipairs(CASES) do
    if not seen[X.slug] and (not ONLY or (',' .. ONLY .. ','):find(',' .. X.slug .. ',', 1, true)) then
      seen[X.slug] = true; seed = 7
      for _, v in ipairs(MOVEMENTS) do if not v.held and not v.air then for _ = 1, 9 do
        local b = hers[rnd(#hers)]
        clash({ slug = X.slug, input = v[1], kind = 'motion', motion = v[2], move = v[3] }, {}, b[1], b[2], 50 + 10 * rnd(12), rnd(31) - 6)
      end end end
    end
  end
end
local function contacts()                                  -- what comes after the first contact, against a standing Morrigan who is hit or who blocks
  local list, seen = {}, {}
  for _, C in ipairs(CASES) do
    if not ONLY or (',' .. ONLY .. ','):find(',' .. C.slug .. ',', 1, true) then
      if not seen[C.slug] then
        seen[C.slug] = {}
        for _, k in ipairs({ { 'stand', '5' }, { 'crouch', '2' }, { 'jump-up', '5', '8' }, { 'jump-forward', '5', '9' } }) do
          if not (k[3] == '8' and C.slug == 'anakaris') then for _, b in ipairs({ 'lp', 'mp', 'hp', 'lk', 'mk', 'hk' }) do
            list[#list + 1] = { { slug = C.slug, input = k[1], kind = 'motion', motion = k[2], normal = k[1], jump = k[3] }, { b }, k[3] == '8' and { 40, 55, 70 } or k[3] and { 60, 85, 110, 135, 160 } or { 45, 60, 75, 90, 110, 130 } }
          end end
        end
      end
      local from = STANCES[C.slug .. ' ' .. C.input] or 'ground'
      if (C.kind == 'motion' or C.kind == 'charge') and not C.down and from:find('ground', 1, true) and PRESS[C.btn] and C.btn ~= 'START' and not seen[C.slug][C.input] then
        seen[C.slug][C.input] = true
        for _, b in ipairs(PRESS[C.btn]) do list[#list + 1] = { C, b, { 45, 60, 75, 90, 110, 130, 150, 180, 210 } } end
      end
    end
  end
  local part, parts = (os.getenv('PROBE_PART') or '1/1'):match('(%d+)/(%d+)')      -- PROBE_PART=2/4: the second of four runs that share the work
  for i, m in ipairs(list) do if (not INPUT or INPUT == m[1].input) and i % parts == part % parts then
    for _, d in ipairs(m[3]) do for _, after in ipairs({ 'hit', 'block' }) do clash(m[1], m[2], nil, nil, d, 0, after) end end
  end end
end
local function clashes()
  local by, order, seed = {}, {}, 7
  local function rnd(n) seed = (seed * 1103515245 + 12345) % 2147483648; return math.floor(seed / 65536) % n + 1 end
  for _, C in ipairs(CASES) do
    local from = STANCES[C.slug .. ' ' .. C.input] or 'ground'
    if (C.kind == 'motion' or C.kind == 'charge') and not C.down and from:find('ground', 1, true) and not from:find('close', 1, true) and PRESS[C.btn] and C.btn ~= 'START' then
      if not by[C.slug] then by[C.slug] = {}; order[#order + 1] = C.slug end; local t = by[C.slug]
      for i, b in ipairs(PRESS[C.btn]) do if i ~= 2 then t[#t + 1] = { C, b } end end
    end
  end
  for _, slug in ipairs(order) do local list = by[slug]; seed = 7
    if not ONLY or (',' .. ONLY .. ','):find(',' .. slug .. ',', 1, true) then
      local other = tonumber(os.getenv('PROBE_SEED') or ''); seed = other or 7
      if not other then for _, m in ipairs(list) do for _, d in ipairs({ 60, 110, 170 }) do clash(m[1], m[2], nil, nil, d, 0) end end end
      for _ = 1, other and 80 or 40 do local a, b = list[rnd(#list)], by.morrigan[rnd(#by.morrigan)]; clash(a[1], a[2], b[1], b[2], 50 + 10 * rnd(14), rnd(31) - 16) end
    end
  end
end

nb.task(function()
  local ok, err = pcall(function()
    local art = os.getenv('PROBE_ART') == '1' and dofile(DIR .. '/object-art.lua')      -- what the loose objects of the same run look like
    if os.getenv('PROBE_NORMALS') then normals(); return end
    if os.getenv('PROBE_MOVES') then movements(); return end
    if os.getenv('PROBE_SUPER') then super_specials(); return end
    if os.getenv('PROBE_PRESS') then presses(); return end
    if CLASH then (({ normals = normal_clashes, moves = movement_clashes, super = super_clashes, air = air_clashes, contacts = contacts, guard = guards })[CLASH] or clashes)(); if art then art(say) end; say('done clashes'); return end
    local seen, legs = {}, 0
    for _, C in ipairs(CASES) do
      local k = C.slug .. C.input
      local want = not ONLY or (',' .. ONLY .. ','):find(',' .. C.slug .. ',', 1, true)
      if want and (not INPUT or INPUT == C.input) and not seen[k] then
        seen[k] = true
        for _, btn in ipairs(PRESS[C.btn or ''] or { {} }) do
          if C.down then leg(C, btn, 'down'); legs = legs + 1 end
          local from = STANCES[C.slug .. ' ' .. C.input] or 'ground'
          for _, w in ipairs({ 'ground', 'air', 'guard' }) do
            if not C.down and from:find(w, 1, true) and not (w ~= 'ground' and (C.kind == 'charge' or C.kind == 'ring')) then
              leg(C, C.kind == 'seq' and {} or btn, w, false); legs = legs + 1
              if from:find('close', 1, true) and C.kind ~= 'ring' and w ~= 'guard' then leg(C, btn, w, true); legs = legs + 1 end
            end
          end
        end
      end
    end
    say('done ' .. legs .. ' legs')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'special travel')

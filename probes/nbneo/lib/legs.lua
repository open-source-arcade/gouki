-- lib/legs.lua -- frame-data.lua's measuring LEGS as a library, so the observe run (observe-run.lua) and a measurement
-- tour (tour-walk.lua) replay the SAME inputs on the same frames. One owner of the leg, or the tour would show a
-- different experiment from the one the numbers came from.
--
--   local Legs = dofile(DIR .. '/lib/legs.lua')
--   local spec = Legs.ground_spec(scenario, 'hit')     -- or Legs.air_spec(scenario)
--   local summary, ev = Legs.run(rec, 'hit', spec, { advance = function() nb.step(1) end, after_frame = fn })
--
-- `rec` is an observe recorder (lib/observe.lua). `advance` defaults to nb.step(1) (headless; not wall-clock paced);
-- a watched tour passes nb.wait(1) so the shell draws every frame. `after_frame(fr, ev, rec)` runs after each frame
-- and may yield (a tour stops there for a reader).
--
-- THE LEGS (frame-data.lua's header says why each one): fixture fixtures/vsavj/vsavj_p1_<slug>.nbs, P2 poked to
-- P1.x + d, six settle frames, then one frame per advance, the button held two frames (press frame 3 standing, 6
-- crouching, P1 holding DOWN throughout):
--   whiff   P2 teleported to P1.x + 176 inside the tick hook on S (the move's state) and unhittable from then on, until the attacker is free.
--   hit     P2 idle, until both players are free (or the attacker, if nothing connected).
--   blocks  P2 holds BACK from the press frame.      blockc  P2 holds DOWN-BACK from the press frame.
--   air     jump (neutral 8 / back 7) from frame 3, the button 5 frames after AIR_STATE (Anakaris 20), until landed.
local vsav   = require 'lua.game.vsav'
local Driver = require 'lua.run.phase-driver'

local function here()
  local src = debug.getinfo(1, 'S').source
  return (src:sub(1, 1) == '@') and src:sub(2):match('^(.*)/[^/]*$') or '.'
end
local Obs = dofile(here() .. '/observe.lua')

local M = {}
M.FAR = 176
local W = vsav.view()
local B1, B2 = vsav.player_base(1), vsav.player_base(2)
local function key(name, p) return assert(Driver.slug(name, p)) end
M.key = key

local held = {}
function M.hold(keys)
  local want = {}
  for _, k in ipairs(keys) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end
  for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit()
end
local hold = M.hold

local function st1(s) return bit.band(bit.rshift(s, 16), 0xFF) end      -- +0x05
local function sub(s) return bit.band(bit.rshift(s, 8), 0xFF) end       -- +0x06
local function free(s) return st1(s) == 0 and sub(s) == 0 end
M.st1, M.sub, M.free = st1, sub, free

local function attacker_free_after_S(rows, ev)
  if not ev.S then return false end
  for k = ev.S + 1, #rows do if free(rows[k].p1.state) then return true end end
  return false
end
local function both_free(rows, e)
  if not e.C then return false end
  local f1, f2 = false, false
  for k = (e.S or 1) + 1, #rows do if free(rows[k].p1.state) then f1 = true; break end end
  for k = e.C + 1, #rows do if free(rows[k].p2.state) then f2 = true; break end end
  return f1 and f2
end
local function attack_over(rows, e)
  if e.C then return both_free(rows, e) end
  return attacker_free_after_S(rows, e)
end

local GUARD = { blocks = { 'right' }, blockc = { 'down', 'right' } }

-- the spec of one ground leg of a scenario { slug, btn, stance, d }
function M.ground_spec(sc, lname)
  local crouch = sc.stance == 'crouching'
  local press = crouch and 6 or 3
  local s = { slug = sc.slug, btn = sc.btn, d = sc.d, crouch = crouch, press = press }
  if lname == 'whiff' then
    s.teleport, s.limit, s.done = true, 160, attacker_free_after_S
  elseif lname == 'hit' then
    s.limit, s.done = 400, attack_over
  elseif GUARD[lname] then
    local g = GUARD[lname]
    s.limit, s.done, s.guard = 400, attack_over, lname
    s.p2 = function(fr)
      if fr >= press then local ks = {}; for _, n in ipairs(g) do ks[#ks + 1] = key(n, 2) end; return ks end
      return {}
    end
  else error('legs: unknown leg ' .. tostring(lname)) end
  return s
end

function M.air_spec(sc)
  local s = { slug = sc.slug, btn = sc.btn, air = sc.jump == 'neutral' and '8' or '7',
              after = sc.slug == 'anakaris' and 20 or 5, limit = 160 }
  s.done = function(rows, ev) return ev.airborne ~= nil and rows[#rows].p1.air == 0 and #rows > ev.airborne + 2 end
  return s
end

-- load, settle, and run one leg into `rec`. Returns rec:leg_end()'s summary and the steering events.
function M.run(rec, name, spec, opts)
  opts = opts or {}
  local advance = opts.advance or function() nb.step(1) end
  hold({})
  local fixture = ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(spec.slug)
  local ok, err = nb.state.load(fixture)
  if not ok then error('load ' .. spec.slug .. ': ' .. tostring(err)) end
  Obs.force_speed(rec)
  hold({}); advance(); advance()
  local x1 = vsav.field(W, B1, 'x_pos')
  if spec.d then vsav.poke(W, B2, 'x_pos', x1 + spec.d) end
  local pre = spec.crouch and { key('down', 1) } or {}
  for _ = 1, 6 do hold(pre); advance() end
  local ev = {}
  ev.dist = vsav.field(W, B2, 'x_pos') - vsav.field(W, B1, 'x_pos')
  local s = {}
  for k, v in pairs(spec) do if type(v) ~= 'function' then s[k] = v end end
  s.dist, s.fixture = ev.dist, fixture
  s.char_p1, s.char_p2 = vsav.field(W, B1, 'char'), vsav.field(W, B2, 'char')
  rec:leg_begin(name, s)
  local rows = rec.rows
  rec.on_tick = function(k, r)
    local p1, p2 = r.p1, r.p2
    if not ev.R and bit.band(p1.press, 0x7700) ~= 0 then ev.R = k end
    if not ev.S then
      if (not spec.air and sub(p1.state) == 0x0A) or (spec.air and ev.R and p1.attacking ~= 0) then ev.S = k end
    end
    if spec.teleport and ev.S and not ev.tele then vsav.poke(W, B2, 'x_pos', p1.x + M.FAR); ev.tele = k end
    if spec.teleport and ev.S then nb.mem.set_u8(W, B2 - vsav.WORK_BASE + 0x147, 0x7F) end      -- some normals reach 176 pixels
    if not ev.C and st1(p2.state) == 2 then ev.C = k end
    if p1.air ~= 0 and not ev.airborne then ev.airborne = k end
  end
  local airframe
  for fr = 1, spec.limit do
    local p1 = {}
    if spec.crouch then p1[#p1 + 1] = key('down', 1) end
    if spec.air then
      if not ev.airborne and fr >= 3 then
        for _, k in ipairs(spec.air == '8' and { 'up' } or { 'up', 'left' }) do p1[#p1 + 1] = key(k, 1) end
      end
      if ev.airborne and not airframe then airframe = fr end
      if airframe and (fr == airframe + spec.after or fr == airframe + spec.after + 1) then p1[#p1 + 1] = key(spec.btn, 1) end
    elseif fr == spec.press or fr == spec.press + 1 then p1[#p1 + 1] = key(spec.btn, 1) end
    if spec.p2 then for _, k in ipairs(spec.p2(fr, ev)) do p1[#p1 + 1] = k end end
    hold(p1); advance(); rec:stepped(1)
    if opts.after_frame then opts.after_frame(fr, ev, rec) end
    if spec.done and spec.done(rows, ev) then ev.stop = ev.stop or fr + 3 end
    if ev.stop and fr >= ev.stop then break end
  end
  rec.on_tick = nil
  hold({})
  return rec:leg_end(), ev
end

return M

-- lib/observe.lua -- ONE RECORDER for a live VSAV run: a JSONL stream of one record per game tick (both players'
-- NAMED fields) plus one record per execution of a registered PC (lib/pcs.lua), written incrementally.
--
--   local DIR = <this repo's probes/nbneo>
--   local Obs = dofile(DIR .. '/lib/observe.lua')
--   local rec = Obs.open({ path = '/tmp/x.jsonl', run = 'demitri-hp-near', fixture = 'fixtures/vsavj/...nbs',
--                          expect_speed = 0, pcs = { 'collision', ... }, expect = { 'free' } })
--   rec:header({ scenario = {...} })
--   ... nb.state.load(fixture); Obs.force_speed(rec) ...
--   rec:leg_begin('whiff', spec)          -- arms the tick hook and every PC hook
--   for fr = 1, N do <hold keys>; nb.step(1); rec:stepped() end
--   local summary = rec:leg_end()         -- disarms, checks liveness + the referee, writes leg_end
--   rec:close()                           -- writes the end record: void = true|false, reasons
--
-- Python reads the stream (cps2/observe/stream.py) and REFUSES a VOID one. Nothing here derives a fact: the
-- recorder only says what the game's bytes were on each tick and which registered instruction ran when.
--
-- THE CLOCK. A record per execution of MainGameLoop's top (0x008E0C, pcs.tick): record k is the state tick k-1 left
-- behind, exactly the snapshot frame-data.lua takes, so only differences of k are meaningful. An EXEC event carries
-- the k of the tick it ran in (the number of tick records written so far in its leg), so "the free writer ran in tick
-- F-1" reads as event.k == F - 1.
--
-- FIELDS are read through nbneo's names (gouki <-> nbneo-rr agreement, 2026-10-06): `vsav.field(W, B, name)` for
-- every field nbneo's vsav.FIELDS names, and the generated offset table `lua.data.vsav-offsets` (by its phobos name)
-- for the four that have no vsav field yet: the state word (Player.ACTION_STATE, +0x04..07, as one long), the press
-- edge word (Player.INPUT_PRESSED, +0x126), the hit count (HudPlayer.COMBO_HITS_RECEIVED, +0x144) and the pursuit
-- latch (Player.OTG_RESTRICTION, +0x18A). A disagreement with nbneo is then about a derivation, never about a byte.
-- The attack id (anim record +0x0A) and hurt set (+0x08) are DATA reads through lib/cps2-rom.lua (rule 2: the
-- collision reads them through an address register), so a ported character's mirror record reads correctly, and a
-- pointer no region covers reads ABSENT (JSON null), never 0.
--
-- THE GUARDS, each of which turns the whole stream VOID (and each was made to fail once -- see the wiki tiddler
-- "Live Observation and Measurement Tours"):
--   speed    the game's own pattern byte 0xFF8116, read at the tick top BEFORE any pin, must equal expect_speed on every
--            tick. (Reading it after the pin would make the assertion unable to fail.) At expect_speed 0 the leg is
--            also refereed: ticks == frames stepped.
--   liveness the tick hook's nb.dbg.hits must be NON-ZERO and equal the tick records written; every group in
--            `expect` must have a non-zero hit count over the leg. A config can disarm hooks (nbneo-rr's open item),
--            and a zero from a dead hook reads exactly like a zero from a game that never did the thing.
--   frame    a hook callback on a borrowed (card) frame is ignored and counted; a non-zero count is VOID.
--
-- SABOTAGE (OBSERVE_SABOTAGE env or opts.sabotage): 'speed' leaves the menu at 5 / byte 6 after a load (the fixture
-- speed) and does not pin, 'hook' disarms every PC hook right after arming it. Both must produce a VOID stream.
local vsav = require 'lua.game.vsav'
local OFF = require 'lua.data.vsav-offsets'
local Frameskip = require 'lua.model.frameskip'

local function here()
  local src = debug.getinfo(1, 'S').source
  return (src:sub(1, 1) == '@') and src:sub(2):match('^(.*)/[^/]*$') or '.'
end
local LIB = here()
local J = dofile(LIB .. '/json-write.lua')
local Rom = dofile(LIB .. '/cps2-rom.lua')
local PCS = dofile(LIB .. '/pcs.lua')

local M = {}
M.SCHEMA = 'gouki.observe/1'
M.PCS = PCS

-- the named vsav fields each tick record carries per player, and the JSON key each is written under
M.FIELDS = {
  { 'st2', 'status1' },        -- +0x05 BLOCKING_OR_HIT_FLAG (nbneo calls Status ONE `st2`; see vsav.lua)
  { 'status2', 'status2' },    -- +0x06 ACTION_SUB_STATE
  { 'anim', 'anim' },          -- +0x1C ANIM_FRAME_PTR
  { 'freeze', 'hitstop' },     -- +0x5C HITFREEZE_TIMER
  { 'hit_type', 'hit_type' },  -- +0x54 GET_HIT_TYPE (0xFF = guarded)
  { 'substate', 'r140' },      -- +0x140 MOVE_SUBSTATE / RECOVERY_SUBSTATE (aliased)
  { 'strength', 's59' },       -- +0x59 MOVE_STRENGTH_RECEIVED
  { 'pushback', 'pushback' },  -- +0x164 PUSHBACK_TIMER (an ascending cursor)
  { 'attacking', 'attacking' },-- +0x105 IS_ATTACKING
  { 'air', 'air' },            -- +0x38 AIR_STATE
  { 'crouch', 'crouch' },      -- +0x121 IS_CROUCHING
  { 'x_pos', 'x' },
  { 'facing', 'facing' },
  { 'input_held', 'held' },    -- +0x122 INPUT_HELD (word)
}
-- named offsets that have no vsav field yet: { json key, offset, width }
M.OFFSETS = {
  { 'state', OFF.Player.ACTION_STATE, 32 },             -- +0x04..+0x07 as one long
  { 'press', OFF.Player.INPUT_PRESSED, 16 },            -- +0x126, the edge word written at 0x0221B4
  { 'combo', OFF.HudPlayer.COMBO_HITS_RECEIVED, 8 },    -- +0x144
  { 'otg', OFF.Player.OTG_RESTRICTION, 8 },             -- +0x18A, the pursuit latch
}

local W = vsav.view()
local BASE = { vsav.player_base(1), vsav.player_base(2) }
local READ = { [8] = nb.mem.u8, [16] = nb.mem.u16, [32] = nb.mem.u32 }
local function wu8(addr) return nb.mem.u8(W, addr - vsav.WORK_BASE) end
local function wset8(addr, v) nb.mem.set_u8(W, addr - vsav.WORK_BASE, v) end

-- one player's named fields at this instant (a fresh table)
function M.player(p)
  local b = BASE[p]
  local s = {}
  for _, f in ipairs(M.FIELDS) do s[f[2]] = vsav.field(W, b, f[1]) end
  for _, o in ipairs(M.OFFSETS) do s[o[1]] = READ[o[3]](W, b - vsav.WORK_BASE + o[2]) end
  s.y = math.floor(vsav.field(W, b, 'y_full') / 65536)
  local a = s.anim
  if Rom.is_data_ptr(a) then
    s.aid = Rom.u8(a + 0x0A)          -- the attack-box id: the collision's own gate (0 = no attack box)
    s.hurt = Rom.u8(a + 0x08)         -- the hurt-box set id
  else
    s.aid, s.hurt = J.NULL, J.NULL    -- ABSENT: no data region covers the pointer
  end
  return s
end

-- which player struct an address register points at: 1, 2, or 0 (neither)
local function who(v) return (v == BASE[1]) and 1 or ((v == BASE[2]) and 2 or 0) end

local Rec = {}
Rec.__index = Rec

function M.open(opts)
  local f = assert(io.open(opts.path, 'w'))
  local r = setmetatable({ f = f, opts = opts, reasons = {}, legs = 0, seq = 0,
                           sabotage = opts.sabotage or os.getenv('OBSERVE_SABOTAGE') or '' }, Rec)
  r.expect_speed = opts.expect_speed or 0
  r.pcs = {}
  for _, name in ipairs(opts.pcs or {}) do r.pcs[#r.pcs + 1] = assert(PCS.by_name[name], 'observe: no pc ' .. name) end
  if not opts.pcs then r.pcs = PCS.events() end
  return r
end

function Rec:write(t) self.f:write(J.encode(t), '\n') end
function Rec:void(why) self.reasons[#self.reasons + 1] = why end

function Rec:header(extra)
  local files = {}
  local okf, list = pcall(nb.rom.files)
  if okf and type(list) == 'table' then
    for _, x in ipairs(list) do files[#files + 1] = { name = x.name, got = x.got or J.NULL, state = x.state } end
  end
  local okv, verified, why = pcall(nb.rom.verified)
  local game = (nb.emu and nb.emu.game) and nb.emu.game() or {}
  local pcs = {}
  for _, p in ipairs(self.pcs) do pcs[#pcs + 1] = { name = p.name, pc = p.pc, group = p.group } end
  local h = {
    t = 'header', schema = M.SCHEMA, run = self.opts.run, set = game.set or J.NULL,
    fixture = self.opts.fixture or J.NULL, nb_version = nb.version or J.NULL,
    rom = { verified = okv and verified or false, why = why or J.NULL,
            files = (#files > 0) and files or J.EMPTY_ARRAY,
            zip_sha256 = os.getenv('OBSERVE_ROM_SHA256') or J.NULL },
    speed_expected = self.expect_speed, speed_addr = Frameskip.SPEED_ADDR, menu_addr = Frameskip.MENU_ADDR,
    tick_pc = Frameskip.TICK_ADDR, pcs = pcs, expect = self.opts.expect or J.EMPTY_ARRAY,
    sabotage = (self.sabotage ~= '') and self.sabotage or J.NULL,
    fields = { 'status1', 'status2', 'anim', 'hitstop', 'hit_type', 'r140', 's59', 'pushback', 'attacking', 'air',
               'crouch', 'x', 'facing', 'held', 'state', 'press', 'combo', 'otg', 'y', 'aid', 'hurt' },
  }
  for k, v in pairs(extra or {}) do h[k] = v end
  self:write(h)
end

-- after every nb.state.load: the test-menu GAME SPEED (0xFF80A3) and the live pattern byte (0xFF8116), and the
-- speed byte the speed table gives for the menu value (normal: 0 / 0). Sabotage 'speed' leaves the fixture's 5 / 6.
function M.force_speed(rec)
  if rec and rec.sabotage == 'speed' then
    wset8(Frameskip.MENU_ADDR, 5); wset8(Frameskip.SPEED_ADDR, 6)
    return
  end
  wset8(Frameskip.MENU_ADDR, 0); wset8(Frameskip.SPEED_ADDR, 0)
end

function Rec:leg_begin(name, spec)
  self.legs = self.legs + 1
  self.leg = name
  self.k, self.frames, self.borrowed, self.tick_borrowed, self.rows, self.spec = 0, 0, 0, 0, {}, spec or {}
  self.pc_hooks = {}
  local leg = name
  local pin = (self.sabotage ~= 'speed') and self.expect_speed == 0
  self:write({ t = 'leg', leg = leg, spec = self.spec })
  self.tick_hook = nb.dbg.on_exec(Frameskip.TICK_ADDR, function(_, frame)
    if frame ~= nb.dbg.FRAME_PLAYER then self.borrowed = self.borrowed + 1; self.tick_borrowed = self.tick_borrowed + 1; return end
    local sp, menu = wu8(Frameskip.SPEED_ADDR), wu8(Frameskip.MENU_ADDR)      -- BEFORE the pin: the game's own byte
    if pin then wset8(Frameskip.SPEED_ADDR, 0) end
    self.k = self.k + 1
    self.tick_insn = nb.dbg.probe_calls()
    local rec = { t = 'tick', leg = leg, k = self.k, sp = sp, menu = menu, p1 = M.player(1), p2 = M.player(2) }
    self.rows[self.k] = rec
    self:write(rec)
    if sp ~= self.expect_speed and not self.speed_bad then
      self.speed_bad = true
      self:void(('speed: 0xFF8116 = 0x%02X at %s tick %d, expected 0x%02X'):format(sp, leg, self.k, self.expect_speed))
    end
    if self.on_tick then self.on_tick(self.k, rec) end
  end)
  for _, p in ipairs(self.pcs) do
    local h = nb.dbg.on_exec(p.pc, function(pc, frame)
      if frame ~= nb.dbg.FRAME_PLAYER then self.borrowed = self.borrowed + 1; return end
      local r = nb.dbg.regs(frame)
      self.seq = self.seq + 1
      local ev = { t = 'exec', leg = leg, k = self.k, pc = p.name, addr = pc, seq = self.seq,
                   insn = self.tick_insn and (nb.dbg.probe_calls() - self.tick_insn) or J.NULL }
      if r then
        ev.a6, ev.a1 = who(r.a[6]), who(r.a[1])
        ev.d0, ev.d1 = r.d[0], r.d[1]
      end
      self:write(ev)
      if self.on_exec then self.on_exec(p.name, ev, r) end
    end)
    self.pc_hooks[#self.pc_hooks + 1] = { row = p, h = h }
  end
  if self.sabotage == 'hook' then
    for _, x in ipairs(self.pc_hooks) do x.hits_at_disarm = nb.dbg.hits(x.h); nb.dbg.off_exec(x.h); x.dead = true end
  end
end

-- the driver calls this after every nb.step(1) of the leg (the referee's frame count)
function Rec:stepped(n) self.frames = self.frames + (n or 1) end

function Rec:leg_end()
  local hits = {}
  local tick_hits = nb.dbg.hits(self.tick_hook)
  nb.dbg.off_exec(self.tick_hook)
  local groups = {}
  for _, x in ipairs(self.pc_hooks) do
    local n = x.dead and x.hits_at_disarm or nb.dbg.hits(x.h)
    if not x.dead then nb.dbg.off_exec(x.h) end
    hits[x.row.name] = n
    groups[x.row.group] = (groups[x.row.group] or 0) + n
  end
  local leg = self.leg
  if tick_hits == 0 then self:void(('liveness: the tick hook had 0 hits on leg %s'):format(leg)) end
  if tick_hits ~= self.k + self.tick_borrowed then
    self:void(('liveness: tick hook hits %d ~= tick records %d on leg %s'):format(tick_hits, self.k, leg))
  end
  for _, g in ipairs(self.opts.expect or {}) do
    if (groups[g] or 0) == 0 then
      self:void(('liveness: no %s hook fired on leg %s (hits 0) -- dead hooks or the event never happened'):format(g, leg))
    end
  end
  if self.borrowed > 0 then self:void(('frame: %d hook calls on a borrowed frame on leg %s'):format(self.borrowed, leg)) end
  if self.expect_speed == 0 and self.k ~= self.frames then
    self:void(('referee: %d ticks over %d frames on leg %s (normal speed is one tick per frame)'):format(self.k, self.frames, leg))
  end
  local s = { t = 'leg_end', leg = leg, ticks = self.k, frames = self.frames, tick_hits = tick_hits,
              hits = next(hits) and hits or J.EMPTY_OBJECT, void_so_far = #self.reasons > 0 }
  self:write(s)
  self.f:flush()
  return s
end

function Rec:close()
  self:write({ t = 'end', legs = self.legs, void = #self.reasons > 0,
               reasons = (#self.reasons > 0) and self.reasons or J.EMPTY_ARRAY })
  self.f:close()
  return #self.reasons == 0, self.reasons
end

return M

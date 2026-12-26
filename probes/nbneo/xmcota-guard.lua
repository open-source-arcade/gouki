-- X-Men: Children of the Atom: one side attacks and the other guards, both on every tick, for the Guarding page (cps2/viewer/xmcota_guard.py).
--   python3 tools/xmcota_travel.py --list <list>       # the moves and how each begins
--   PROBE_TMP=<the directory of one character that xmcota-specials.lua left its fight.nbs in> PROBE_TRAVEL=<list> PROBE_PART=0/3 NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-guard.lua 2>&1 | grep -a '^guard|\|^ERR'      # and 1/3, 2/3; once per character
--   PASS: no ERR, "guard-done" once per part, the same twice, and python3 -m unittest tests.test_xmcota_guard on what all of them wrote.
-- The lines are explained in lib/marvel-guard.lua. Everything is read as the hit pass starts [ROM 0x014F4A]: what a contact does shows in the words of the tick after it, but being held at once.
local LIB = debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/'
local X = dofile(LIB .. 'xmvsf-play.lua')                  -- memory and inputs; none of its addresses
local W, B, P, u8, u16, s16, u32 = X.W, X.B, X.P, X.u8, X.u16, X.s16, X.u32
local FULL, took = 0x8F, {}                                -- took: lost health on the last tick, looked at before it is filled up again
local function boxes(a) return u8(a + 0x83) > 0 and (u16(a + 0x70) > 0 or s16(a + 0x72) > 0) end
-- super moves come out of a block, and nothing else does [MEASURED: 63 combinations of buttons after nine motions]
local SUPER = {[0] = {'Berserker Barrage X', '236', 'PP'}, {'Psi Thrust', '236', 'PP'}, {'Russian Bomber', '236', 'PP'}, {'Mega Optic Blast', '236', 'PP'}, {'Lightning Storm', '236', 'PP'},
  {'Arctic Attack', '236', 'PP'}, {'Metamorphosis', '236', 'PP'}, {'Rai Mei Ken', '236', 'PP'}, {'Omega Destroyer', '236', 'PP'}, {'Plasma Storm', '236', 'PP'},
  {'Juggernaut Headcrush', '41236', 'HP'}, {'Magnetic Shockwave', '236', 'LK'}, {'Messatsu Gou Hadou', '236236', 'HP'}}
local function acting(s) return s.c >= 0x20 and s.c < 0x800 end
dofile(LIB .. 'marvel-guard.lua')({
  FLOOR = 468, FACE = 0x4D, WHO = 0x50, LEFT = 85, RIGHT = 811, WITH = 1, LATE = 1, PASS = 0x014F4A,
  GROUND = {[0] = true, [2] = true, [6] = true, [8] = true, [0x0A] = true, [0x1C] = true},      -- done on the ground: some hover there, a pixel or more up
  before = function(hurt) nb.mem.set_u8(W, 0xFF4824 - B, 0); for i, p in ipairs(P) do nb.mem.set_u8(W, p + 0x195 - B, 0x8E); nb.mem.set_u8(W, p + 0x191 - B, hurt[i] and 0x40 or FULL) end end,
  after = function(hurt) for i, p in ipairs(P) do took[i] = u8(p + 0x191) < (hurt[i] and 0x40 or FULL) end end,
  look = function(p, i) local c = u16(p + 0x06) * 256 + u8(p + 0xA0); return {c = c, fr = u8(p + 0x82), st = 0, g = u8(p + 0x56) / 2, n = u8(p + 0x57) / 2, block = (c == 0x1C or c == 0x1E) and u8(p + 0x19A) > 0, armour = u8(p + 0x1EA) > 0 and took[i]} end,
  word = function(p, s) return ('%X%s%s%s%s'):format(s.c, s.fr > 0 and 'f' or '', boxes(p) and 'a' or '', s16(p + 0x10) < 468 and '^' or '', s.block and 'g' or '') end,
  objects = function()
    local out = {}
    for _, l in ipairs({{0xFFD204, 0xFFD20C}, {0xFFD20E, 0xFFD216}}) do local a = u32(l[1])
      for _ = 1, math.min(u16(l[2]), 112) do if a < 0xFF5004 or a >= 0xFFD204 then break end; out[#out + 1] = a; a = u32(a + 0x2C) end end
    return out
  end,
  bank = function(a) return u16(a + 0x48) end, strikes = boxes,
  idle = function(s) return s.c < 0x20 and s.c ~= 0x1A end, normal = function(s) return acting(s) and s.c ~= 0x28 end,
  hit = function(s) return s.c >= 0xC00 end, held = function(s) return s.c >= 0x800 and s.c < 0xC00 end, stuck = function(s) return s.c >= 0x800 end,
  starts = function(m, p)
    if m.throw then return p.c >= 0x400 end
    return m.stance == 'jump' and acting(p) and p.y > 0 or (m.stance == 'stand' or m.stance == 'crouch') and acting(p) or m.anims[p.g .. '-' .. p.n] or m.anims[('%06X'):format(p.r)]
  end,
  cancel = function(id) local s = SUPER[id]; return s and {s[1], 'ground', s[2], s[3]} end, cancelling = function(s) return s.c == 0x22 end, name = function(o) return o.name end,
})

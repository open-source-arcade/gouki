-- X-Men vs. Street Fighter: one side attacks and the other guards, both on every tick, for the Guarding page (cps2/viewer/xmvsf_guard.py).
--   Run probes/nbneo/xmvsf-specials.lua with PROBE_OTHER=9 first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu).
--   PROBE_TMP=<that directory> PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt PROBE_PART=0/3 NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmvsf --rom-dir <roms> --script probes/nbneo/xmvsf-guard.lua 2>&1 | grep -a '^guard|\|^ERR'      # and 1/3, 2/3; once per character
--   PASS: no ERR, "guard-done" once per part, the same twice, and python3 -m unittest tests.test_xmvsf_guard on what all of them wrote.
-- The lines are explained in lib/marvel-guard.lua. Read at the end of the tick, one tick a frame, as in xmvsf-contacts.lua: a contact shows at once.
local LIB = debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/'
local X = dofile(LIB .. 'xmvsf-play.lua')
local W, B, P, u8, u16, s16, u32 = X.W, X.B, X.P, X.u8, X.u16, X.s16, X.u32
local function boxes(a) return u8(a + 0x82) > 0 and (u16(a + 0x70) > 0 or s16(a + 0x72) > 0) end
local IDLE = {[0] = true, [2] = true, [4] = true, [6] = true, [8] = true, [0x0A] = true, [0x0C] = true, [0x0E] = true, [0x10] = true, [0x12] = true, [0x14] = true, [0x1C] = true, [0x1E] = true, [0x24] = true, [0x26] = true}
-- sparks, the flash of a block and the ring of a push block are in a third list, in slots of 0x70 bytes, between moving parts of the stage
local function spark(r) return r >= 0x0F9E00 and r < 0x0FC000 end
local other = {}
local function objects()
  local out, a = X.objects(), u32(0xFFDF0A)
  for _ = 1, math.min(u16(0xFFDF12), 60) do if a < 0xFF5480 or a > 0xFF7010 then break end
    local r = u32(a + 0x34); if spark(r) then out[#out + 1] = a elseif r > 0 then other[r] = true end; a = u32(a + 0x2C) end
  return out
end
local sum = {}                                             -- what hits have done to an armour so far (+0x15A)
dofile(LIB .. 'marvel-guard.lua')({
  FLOOR = 472, FACE = 0x4B, WHO = 0x52, LEFT = 21, RIGHT = 747, WITH = 9, LATE = 0,
  GROUND = {[0] = true, [2] = true, [8] = true, [0x0C] = true, [0x0E] = true, [0x10] = true, [0x12] = true, [0x14] = true, [0x24] = true},
  before = function() nb.mem.set_u8(W, 0xFF5118 - B, 0); for _, p in ipairs(P) do nb.mem.set_u8(W, p + 0x214 - B, 3); nb.mem.set_u8(W, p + 0x211 - B, 0x90); nb.mem.set_u8(W, p + 0x213 - B, 0) end end,
  look = function(p, i) local c, was = u8(p + 0xA0), sum[i] or 0; sum[i] = u8(p + 0x15A)
    local block = (c == 0x24 or c == 0x26) and u8(p + 0x11C) > 0       -- it can stay set afterwards
    return {c = c, fr = u8(p + 0x85), st = block and u8(p + 0xF1) or 0, g = u8(p + 0x60) / 2, n = u8(p + 0x61) / 2, block = block, armour = sum[i] > was} end,
  word = function(p, s) return ('%X%s%s%s%s'):format(s.c, s.fr > 0 and 'f' or '', boxes(p) and 'a' or '', 472 - s16(p + 0x10) > 0 and '^' or '', s.block and 'g' or '') end,
  objects = objects, other = other, shows = function(a) return a <= 0xFF7010 or u16(a + 2) ~= 0 end     -- in the third list the word is 0 for half of what is seen
 , bank = function(a) return u8(a + 0x47) end,
  strikes = function(a, r) return not spark(r) and u8(a + 0x82) > 0 end,
  idle = function(s) return IDLE[s.c] end, normal = function(s) return s.c == 0x28 end,
  hit = function(s) return s.c == 0x36 end, held = function(s) return s.c == 0x34 end, stuck = function(s) return s.c == 0x36 or s.c == 0x34 end,
  starts = function(m, p)
    if m.throw then return p.c == 0x30 or p.c == 0x32 end
    if m.stance:find('special') then return p.g >= 19 and (p.c == 0x2A or p.c == 0x32) end
    return p.c == 0x28 and p.g >= 8 and p.g <= 13 and (m.stance ~= 'jump' or p.y > 0)
  end,
  list = function(id)
    local out = {}
    for _, m in ipairs(X.moves(id)) do
      local plain = ({Standing = 'stand', Crouching = 'crouch', Jumping = 'jump'})[m[1]]
      out[#out + 1] = {name = m[1], stance = plain or m[2] == 'air' and 'airspecial' or 'special', ground = m[2], motion = m[3], button = m[4]}
    end
    out[#out + 1] = {name = 'Throw', stance = 'special', ground = 'ground', motion = '6', button = 'HP', throw = true}
    return out
  end,
  -- all three punches in the block push the attacker away; back, down-back, down and both heavy buttons bring the partner in for one level [MEASURED on all 17]
  pushing = function(s) return s.g == 7 and s.block end,
  cancel = function() return {'', 'ground', '412', 'HP+HK'} end, cancelling = function(s, first) return s.who ~= first.who end, name = function(_, s) return ('%d'):format(s.who) end,
})

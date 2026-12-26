-- marvel-throws.lua: X-Men: Children of the Atom and X-Men vs. Street Fighter: who throws, with what, and from how far, pixel by pixel.
--   PROBE_GAME=xmcota or xmvsf, PROBE_TMP=<the directory of one character that xmcota-specials.lua or xmvsf-specials.lua left its fight.nbs in>
--     ./nbneo-gui --set <that game> --rom-dir <roms> --script probes/nbneo/marvel-throws.lua 2>&1 | grep -a '^throw|' > <number>.txt      # once per character, about 20 seconds
--   PASS: no ERR line, one "throw|...|done" line a character, and python3 tools/marvel_throws.py exits 0 on what all of them wrote.
-- throw|character|against|ground or air|direction and button|x of the opponent from the thrower on the tick before, y the same|yes or no|thrower's frame then, turned (+0x4D or +0x4B)|the
--   opponent's, turned|the animation the thrower starts
-- Everything is read as the hit pass starts, inside the tick. The opponent stands still, or jumps straight up on the same tick.
local vsav = require 'lua.game.vsav'                       -- only for its view of work RAM
local W, B = vsav.view(), 0xFF0000
local G = ({xmcota = {pass = 0x014F4A, speed = 0xFF4824, anim = 0x56, flip = 0x4D, id = 0x50, held = function(p) return nb.mem.u16(W, p + 6 - B) == 8 end},
  xmvsf = {pass = 0x07C600, speed = 0xFF5118, anim = 0x60, flip = 0x4B, id = 0x52, held = function(p) local a = nb.mem.u8(W, p + 0xA0 - B); return a >= 0x30 and a <= 0x34 end}})[os.getenv('PROBE_GAME')]
local P, DIR = {0xFF4000, 0xFF4400}, os.getenv('PROBE_TMP')
local function say(s) io.stderr:write('throw|' .. s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function s16(a) local v = u16(a); return v < 32768 and v or v - 65536 end
local held = {}
local function hold(l) for _, k in ipairs(held) do nb.unhold(k) end; held = l; for _, k in ipairs(l) do nb.hold(k) end; nb.input.commit() end
local now, before
local function look()
  before = now; now = {x = s16(P[2] + 0x0C) - s16(P[1] + 0x0C), y = s16(P[2] + 0x10) - s16(P[1] + 0x10), held = G.held(P[2])}
  for i, p in ipairs(P) do now[i] = ('%06X,%d'):format(nb.mem.u32(W, p + 0x34 - B), u8(p + G.flip) % 2); now['a' .. i] = ('%d-%d'):format(u8(p + G.anim) / 2, u8(p + G.anim + 1) / 2) end
end
local function step(n) for _ = 1, n do nb.mem.set_u8(W, G.speed - B, 0); nb.step(1) end end
nb.task(function()
  local ok, e = pcall(function()
    nb.step(60); assert(nb.state.load(DIR .. '/fight.nbs')); nb.dbg.on_exec(G.pass, look); step(2)
    local id, other = u16(P[1] + G.id) / 2, u16(P[2] + G.id) / 2
    local from, to = tonumber(os.getenv('PROBE_FROM') or 30), tonumber(os.getenv('PROBE_TO') or 130)
    local mid = (s16(P[1] + 0x0C) + s16(P[2] + 0x0C)) / 2 - 0; mid = math.floor(mid)
    for d = from, to do
      assert(nb.state.load(DIR .. '/fight.nbs')); hold({})
      nb.mem.set_u16(W, P[1] + 0x0C - B, mid - math.floor(d / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, mid + math.ceil(d / 2)); step(40)
      if now.x == d or d == from then                       -- else they pushed each other apart: that distance is another round's
        nb.state.save(DIR .. '/close.nbs')
        for _, stance in ipairs({'ground', 'air'}) do
          local moment = 'close'
          if stance == 'air' then assert(nb.state.load(DIR .. '/close.nbs')); hold({'p1 up', 'p2 up'}); step(5); hold({}); step(14); nb.state.save(DIR .. '/close-air.nbs'); moment = 'close-air' end
          for _, dir in ipairs({'left', 'right'}) do for b = 1, 6 do
            assert(nb.state.load(DIR .. '/' .. moment .. '.nbs')); hold({}); before, now = nil, nil; hold({'p1 ' .. dir}); step(2); hold({'p1 ' .. dir, 'p1 fire ' .. b})
            local tried, yes                               -- the tick before the thrower starts something: what the test saw, throw or not
            for t = 1, 6 do
              step(1); if t == 4 then hold({}) end
              if now.a1:match('^%d+') ~= before.a1:match('^%d+') then tried, yes = before, now.held; break end
            end
            if tried then say(('%d|%d|%s|%s %d|%d,%d|%s|%s|%s|%s'):format(id, other, stance, dir == 'right' and 'forward' or 'back', b, tried.x, tried.y, yes and 'yes' or 'no', tried[1], tried[2], now.a1)) end
          end end
        end
      end
    end
    say(id .. '|done')
  end)
  if not ok then say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'throws')

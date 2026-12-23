-- scroll-bases.lua -- WHICH VIDEO RAM EACH SCROLL PLANE IS DRAWN FROM, as the game programs it (any CPS2 game).
--
--   cd ~/dev/anita/nbneo-rr && PROBE_BOOT=20000 env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 900 \
--     ./build/nbneo-gui --set sfa3 --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/scroll-bases.lua 2>&1 | grep '^probe|'
-- From power-on (attract mode: title, demo fights), every PROBE_EVERY frames (default 30), reads the CPS-A base
-- registers in the `cpsb` view -- 0x02 scroll1, 0x04 scroll2, 0x06 scroll3 (value = base >> 8) -- and tallies the
-- distinct triples. Output: B <scroll1 base> <scroll2 base> <scroll3 base> <samples> <first frame> <last frame>.
-- The CPS2 boot map is 0x900000 / 0x904000 / 0x908000; [MEASURED 2026-10-04] VSAV in a match programs
-- 0x900000 / 0x908000 / 0x904000 (scroll2 and scroll3 swapped against the boot map -- 146/146 fixtures).
-- [SOURCE] register offsets: FBNeo cps.h / the scroll-layer report; nb.mem.u8 reads cpsb big-endian.
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local N, EVERY = tonumber(os.getenv('PROBE_BOOT') or '20000'), tonumber(os.getenv('PROBE_EVERY') or '30')
local SCROLL1_BASE, SCROLL2_BASE, SCROLL3_BASE = 0x02, 0x04, 0x06
nb.task(function()
  local ok, err = pcall(function()
    local G = nb.mem.view('cpsb', 'uint8_t*')
    local function reg(o) return (nb.mem.u8(G, o) * 256 + nb.mem.u8(G, o + 1)) * 256 end
    local seen, order = {}, {}
    for f = 1, N do
      nb.step(1)
      if f % EVERY == 0 then
        local k = ('%06X %06X %06X'):format(reg(SCROLL1_BASE), reg(SCROLL2_BASE), reg(SCROLL3_BASE))
        if not seen[k] then seen[k] = { n = 0, first = f }; order[#order + 1] = k end
        seen[k].n = seen[k].n + 1; seen[k].last = f
      end
    end
    for _, k in ipairs(order) do say(('B %s %d %d %d'):format(k, seen[k].n, seen[k].first, seen[k].last)) end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'scroll bases')

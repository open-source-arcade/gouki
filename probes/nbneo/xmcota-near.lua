-- X-Men: Children of the Atom: up to how many pixels apart a standing attack is the one for up close, against the opponent of a saved fight.
--   PROBE_ONLY=<fighter> PROBE_OTHER=<opponent> PROBE_TMP=<new directory> ... probes/nbneo/xmcota-specials.lua       # leaves fight.nbs there
--   PROBE_TMP=<that directory> NBNEO_RECORD_ON_ARRIVAL=1 ./nbneo-gui --set xmcota --rom-dir <roms> --script probes/nbneo/xmcota-near.lua 2>&1 | grep -a '^near|\|^ERR'
-- near|character|opponent|button|animation from .. to pixels, ...        Only the opponent is moved, on the tick before the button and on the button's.
-- PASS: 6 lines, no ERR, the same twice. For Akuma (12) two animations for all but LK, the first up to LP 66, MP 78, HP 94, MK 78, HK 85; for the others one.
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')      -- memory and inputs; none of its addresses
local W, B, P, u8, u16 = X.W, X.B, X.P, X.u8, X.u16
local FROM, TO = tonumber(os.getenv('PROBE_FROM') or 50), tonumber(os.getenv('PROBE_TO') or 110)
nb.task(function()
  local ok, e = pcall(function()
    local fight = os.getenv('PROBE_TMP') .. '/fight.nbs'; nb.step(60)
    for b, name in ipairs({'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}) do
      local spans = {}
      for d = FROM, TO do
        assert(nb.state.load(fight)); X.hold(); nb.step(2)
        local shown
        for t = 1, 12 do
          nb.mem.set_u8(W, 0xFF4824 - B, 0); nb.mem.set_u16(W, P[2] + 0x0C - B, u16(P[1] + 0x0C) + d)
          X.hold(t >= 3 and t <= 5 and {'p1 fire ' .. b} or {}); nb.step(1)
          local g = u8(P[1] + 0x56) / 2; if g == 7 or g == 8 then shown = ('%d-%d'):format(g, u8(P[1] + 0x57) / 2); break end
        end
        local l = spans[#spans]; shown = shown or 'none'
        if l and l[1] == shown then l[3] = d else spans[#spans + 1] = {shown, d, d} end
      end
      for i, l in ipairs(spans) do spans[i] = ('%s from %d to %d'):format(l[1], l[2], l[3]) end
      X.say(('near|%d|%d|%s|%s'):format(u16(P[1] + 0x50) / 2, u16(P[2] + 0x50) / 2, name, table.concat(spans, ', ')))
    end
  end)
  if not ok then X.say('ERR ' .. tostring(e)) end
  nb.emu.quit(0)
end, 'near')

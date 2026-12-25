-- X-Men vs. Street Fighter: whose moves have armour? Player one makes a special move, Ryu hits them in it with every attack.
--   Run probes/nbneo/xmvsf-specials.lua first: this starts from the fight.nbs it leaves in PROBE_TMP (one character against Ryu).
--   PROBE_TMP=<that directory> PROBE_PART=0/6 PROBE_TRAVEL=<gouki>/games/xmvsf/sources/move-names.txt ./nbneo-gui --set xmvsf --rom-dir <roms>
--     --script probes/nbneo/xmvsf-armour.lua 2>&1 | grep -a '^armour|'      # about 20 s; parts 0/6 to 5/6, each with its own copy of the directory
--   the lines of all parts for character 13, sorted, are games/xmvsf/sources/armour.txt
--   PASS: hundreds of lines and no ERR. For 13, only Siberian Bear Crusher and Final Atomic Buster ever say "holds".
-- armour|character|move|ground or air|button|Ryu's move|ground or air|button|tick of the first hit|tick of the move then, from its first animation|state +0xA0 and
--   move +0xD6 on the tick before|height|Ryu's attack number|"holds" or "stuns"|sum +0x15A after it
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua')
local P, W, B, u8, u16, s16, say = X.P, X.W, X.B, X.u8, X.u16, X.s16, X.say
nb.task(function() local ok, e = pcall(function() nb.step(60)
  local fight = os.getenv('PROBE_TMP') .. '/fight.nbs'; assert(nb.state.load(fight)); nb.step(2)
  local part, parts = (os.getenv('PROBE_PART') or '0/1'):match('(%d+)/(%d+)'); local id, k = u16(P[1] + 0x52) / 2, 0
  for _, a in ipairs(X.moves(id)) do if #a[3] > 1 and not a[3]:match('^%d/%d+$') then
    for _, b in ipairs(X.moves(9)) do for _, late in ipairs({-12, 0, 8}) do k = k + 1
      if k % tonumber(parts) == tonumber(part) then
        local apart = 60 + k * 37 % 90
        assert(nb.state.load(fight)); X.hold(); nb.mem.set_u16(W, P[1] + 0x0C - B, 384 - math.floor(apart / 2)); nb.mem.set_u16(W, P[2] + 0x0C - B, 384 + math.floor(apart / 2))
        for _ = 1, 40 do X.step() end
        local s, hp, was, begun = {X.script(1, a, math.max(0, -late)), X.script(2, b, math.max(0, late))}, u8(P[1] + 0x211), nil, nil
        for t = 1, 110 do X.hold(s[1][t] or {}, s[2][t] or {}); X.step(); local p = P[1]
          if u8(p + 0x211) < hp then
            if begun and was[1] == 0x2A then X.step(); say(('armour|%d|%s|%s|%s|%s|%s|%s|%d|%d|%X:%d|%d|%d|%s|%d'):format(id, a[1], a[2], a[4], b[1], b[2], b[4], t, t - begun, was[1], was[2], was[3],
              u8(P[2] + 0x80) % 128, u8(p + 0xA0) == 0x2A and 'holds' or 'stuns', u8(p + 0x15A))) end
            break
          end
          if u8(p + 0xA0) == 0x2A then begun = begun or t end
          if u8(P[2] + 0xA0) >= 0x30 and u8(P[2] + 0xA0) <= 0x34 then break end      -- Ryu is grabbed
          was = {u8(p + 0xA0), u8(p + 0xD6), X.FLOOR - s16(p + 0x10)}
        end
      end
    end end end end
end); if not ok then say('ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'armour')

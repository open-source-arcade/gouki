-- X-Men: Children of the Atom and X-Men vs. Street Fighter: which normal attack can be cancelled into which, on contact and without, for tools/marvel_chains.py.
--   PROBE_TMP=<the directory of one character that xmcota-specials.lua or xmvsf-specials.lua left its fight.nbs in (PROBE_OTHER)> NBNEO_RECORD_ON_ARRIVAL=1
--     ./nbneo-gui --set xmcota|xmvsf --rom-dir <roms> --script probes/nbneo/marvel-chains.lua 2>&1 | grep -a '^chain|\|^ERR'      # PROBE_GAME=xmcota|xmvsf; once per character
--   PASS: no ERR, the same twice, 432 lines per character; then python3 tools/marvel_chains.py exits 0.
-- chain|character|how|first button|second|touch or miss|what became of it
--   how: stand, crouch, stand>crouch (down is held with the second button), crouch>stand, jump, super (a super jump).
--   what: tick:rank before>rank after:flag, - = the second did not come out before the first was over, none = the first did not come out, nothing = it never touched.
--   The second button is tapped every 4th tick, from the 4th on for a miss and from the first contact on for a touch, so that any window is met. tick = ticks since the first attack began. touch@ = the tick of the first contact.
--   A new attack is the game reaching the routine that chooses one [ROM xmcota 0x00BE8A, xmvsf 0x013128] while this side is still attacking.
--   The opponent is put DISTANCE pixels ahead at the same height on every tick, or 400 away for a miss: whether a chain is allowed is asked here, not whether it reaches.
local X = dofile(debug.getinfo(1, 'S').source:match('^@(.*/)') .. 'lib/xmvsf-play.lua'); local W, B, P, u8, u16, s16 = X.W, X.B, X.P, X.u8, X.u16, X.s16
local G = ({xmcota = {choose = 0x00BE8A, attacking = 0x20, id = 0x50, frame = 0x40, touched = 0x82, skip = 0xFF4824}, xmvsf = {choose = 0x013128, attacking = 0x28, id = 0x52, frame = 0x64, touched = 0x84}})[os.getenv('PROBE_GAME')]
local NAMES, RANK, AIR = {'LP', 'MP', 'HP', 'LK', 'MK', 'HK'}, 0xA7, 0xAA
local far, events, now = false, {}, 0
local function hold(...) X.hold(...) end
local function step(n) for _ = 1, n or 1 do
  if G.skip then nb.mem.set_u8(W, G.skip - B, 0) end
  local d = far and 300 or tonumber(os.getenv('PROBE_NEAR') or 60); nb.mem.set_u16(W, P[2] + 0x0C - B, (u16(P[1] + 0x0C) + d) % 65536)
  if not far then nb.mem.set_u16(W, P[2] + 0x10 - B, u16(P[1] + 0x10)) end; nb.step(1); now = now + 1 end end
nb.task(function() local ok, e = pcall(function()
  local fight = os.getenv('PROBE_TMP') .. '/fight.nbs'; nb.step(60); assert(nb.state.load(fight)); nb.step(2); local id = u16(P[1] + G.id) / 2
  nb.dbg.on_exec(G.choose, function() if nb.dbg.regs(nb.dbg.FRAME_PLAYER).a[6] % 0x1000000 == P[1] then
    events[#events + 1] = {t = now, chained = u8(P[1] + 0xA0) == G.attacking, rank = u8(P[1] + RANK), flag = u8(P[1] + G.frame), air = u8(P[1] + AIR)} end end)
  local WAYS = {{'stand', {}, {}}, {'crouch', {'p1 down'}, {'p1 down'}}, {'stand>crouch', {}, {'p1 down'}}, {'crouch>stand', {'p1 down'}, {}}, {'jump', {}, {}, 1}, {'super', {}, {}, 2}}
  for _, w in ipairs(WAYS) do local start = os.getenv('PROBE_TMP') .. '/chain.nbs'
    assert(nb.state.load(fight)); far = true; hold(); nb.mem.set_u16(W, P[1] + 0x0C - B, 300); step(10)
    if w[4] == 2 then hold({'p1 down'}); step(3) end
    if w[4] then hold({'p1 up'}); step(12); hold({}); step(w[4] == 2 and 8 or 2) else hold(w[2]); step(8) end; nb.state.save(start)
    for _, touch in ipairs({'touch', 'miss'}) do for a = 1, 6 do for b = 1, 6 do
      assert(nb.state.load(start)); far = touch == 'miss'; events, now = {}, 0
      hold(w[2], {'p1 fire ' .. a}); step(3); hold(w[2]); local contact, over
      for t = 4, 90 do local first = events[1]; if not first or events[2] then break end
        if not contact and u8(P[1] + G.touched) > 0 then contact = now - first.t end
        if t > 6 and u8(P[1] + 0xA0) ~= G.attacking then over = true; break end
        hold(w[3], (far or contact) and t % 4 < 2 and {'p1 fire ' .. b} or {}); step() end
      local x, y = events[1], events[2]; local what
      if not x or x.chained then what = 'none' elseif y and y.chained then step(1); what = ('%d:%d>%d:%02X'):format(y.t - x.t, y.rank, u8(P[1] + RANK), y.flag) elseif touch == 'touch' and not contact then what = 'nothing' else what = '-' end
      if contact and touch == 'touch' then what = what .. '|touch@' .. contact end
      if touch == 'miss' and contact then what = 'touched' end
      X.say(('chain|%d|%s|%s|%s|%s|%s'):format(id, w[1], NAMES[a], NAMES[b], touch, what)) end end end
  end
end); if not ok then X.say('ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'chains')

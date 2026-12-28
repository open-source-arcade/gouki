-- Vampire Savior: which normal attack can be cancelled into which, on contact and without, for tools/vsav_chains.py.
--   PROBE_ONLY=<slug> ./nbneo-gui --set vsavj --rom-dir <roms> --script probes/nbneo/vsav-chains.lua 2>&1 | grep -a '^chain|\|^ERR'      # from the nbneo-rr checkout; once per character
--   PASS: no ERR, the same twice, 504 lines per character; then python3 tools/vsav_chains.py exits 0.
-- chain|character|how|first button|second|touch or miss|what became of it[|touch@tick]
--   how: stand, crouch, stand>crouch, crouch>stand, jump, dash (66 on the ground), airdash (66 in a jump; for who has none it is a jump).
--   what: tick:kind:strength,kick:lock, kind = chain [ROM 0x028ED0] or renda [ROM 0x028FF0], strength 0, 2, 4 and kick 0, 2 = the new attack. - = none before the first was over; none = the first did not come out;
--     nothing = it never touched. lock = +0x1B2, the byte that forbids chains, on the tick the first attack touched or, for a miss, began.
--   The second button is tapped every 4th tick, from the 4th on for a miss and from the first contact on for a touch. Normal speed, one tick a frame. P2 is put PROBE_NEAR (45) pixels ahead at the same height, or 250 away.
local here = debug.getinfo(1, 'S').source:match('^@(.*/)')
local vsav, Driver = require 'lua.game.vsav', require 'lua.run.phase-driver'
local NS = dofile(here .. 'normal-speed.lua'); local N = dofile(here .. 'vsav-names.lua').PLAYER
local W, B = vsav.view(), 0xFF0000; local P1, P2 = vsav.player_base(1), vsav.player_base(2)
local function say(s) io.stderr:write(s .. '\n'); io.stderr:flush() end
local function u8(a) return nb.mem.u8(W, a - B) end
local function u16(a) return nb.mem.u16(W, a - B) end
local function set16(a, v) nb.mem.set_u16(W, a - B, v % 65536) end
local function key(n) return assert(Driver.slug(n, 1)) end
local NAMES, CONNECTED, LOCK = {'lp', 'mp', 'hp', 'lk', 'mk', 'hk'}, 0x39, 0x1B2
local far, events, now, first, held = false, {}, 0, nil, {}
local function step(keys) local l = {}; for _, k in ipairs(keys or {}) do l[#l + 1] = key(k) end
  set16(P2 + N.X_POS, u16(P1 + N.X_POS) + (far and 250 or tonumber(os.getenv('PROBE_NEAR') or 45))); if not far then set16(P2 + N.Y_POS, u16(P1 + N.Y_POS)) end
  local want = {}; for _, k in ipairs(l) do want[k] = true end
  for k in pairs(held) do if not want[k] then nb.unhold(k); held[k] = nil end end; for k in pairs(want) do if not held[k] then nb.hold(k); held[k] = true end end
  nb.input.commit(); nb.step(1); now = now + 1 end
local function mine() local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER); return r and r.a[6] % 0x1000000 == P1 and r end
nb.task(function() local ok, e = pcall(function()
  local slug = os.getenv('PROBE_ONLY'); local fight = ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(slug); local start = os.getenv('PROBE_TMP') .. '/chain.nbs'
  nb.step(60); assert(nb.state.load(fight)); NS.apply()
  nb.dbg.on_exec(0x027EB8, function() if mine() and not first then first = now end end)
  for at, kind in pairs({[0x028ED0] = 'chain', [0x028FF0] = 'renda'}) do nb.dbg.on_exec(at, function() if mine() then events[#events + 1] = {t = now, kind = kind} end end) end
  for _, w in ipairs({{'stand', {}, {}}, {'crouch', {'down'}, {'down'}}, {'stand>crouch', {}, {'down'}}, {'crouch>stand', {'down'}, {}}, {'jump', {}, {}, {{'up', 5}, {'', 11}}},
      {'dash', {}, {}, {{'right', 2}, {'', 2}, {'right', 2}, {'', 5}}}, {'airdash', {}, {}, {{'up', 5}, {'', 7}, {'right', 2}, {'', 2}, {'right', 2}, {'', 6}}}}) do
    step(); step(); assert(nb.state.load(fight)); NS.apply(); far = true; for _ = 1, 20 do step() end; set16(P1 + N.X_POS, u16(P1 + N.X_POS) - 60)
    for _, s in ipairs(w[4] or {}) do for _ = 1, s[2] do step(s[1] ~= '' and {s[1]} or {}) end end
    if not w[4] then for _ = 1, 6 do step(w[2]) end end; nb.state.save(start)
    for _, touch in ipairs({'touch', 'miss'}) do for a = 1, 6 do for b = 1, 6 do
      step(w[2]); step(w[2]); assert(nb.state.load(start)); far = touch == 'miss'; events, now, first = {}, 0, nil; local began, contact, state, lock
      NS.mark()
      for t = 0, 110 do local keys = {}; for _, k in ipairs(t < 3 and w[2] or w[3]) do keys[#keys + 1] = k end
        if t < 2 then keys[#keys + 1] = NAMES[a] elseif t >= 4 and (far or contact) and t % 4 < 2 then keys[#keys + 1] = NAMES[b] end
        step(keys)
        if first and not began then began, state, lock = first, u16(P1 + N.STATUS_1), u8(P1 + LOCK) end
        if began and not contact and u8(P1 + CONNECTED) > 0 then contact = now - began; lock = u8(P1 + LOCK) end
        if #events > 0 or not began and t > 8 or began and u16(P1 + N.STATUS_1) ~= state then break end end
      NS.check(now, w[1]); local v, what = events[1], nil
      if not began or began > 6 then what = 'none' elseif v then what = ('%d:%s:%d,%d:%d'):format(v.t - began, v.kind, u8(P1 + N.STRENGTH), u8(P1 + 0x101), lock)
      elseif touch == 'touch' and not contact then what = 'nothing' else what = '-:' .. lock end
      say(('chain|%s|%s|%s|%s|%s|%s%s'):format(slug, w[1], NAMES[a]:upper(), NAMES[b]:upper(), touch, what, contact and '|touch@' .. contact or '')) end end end
  end
end); if not ok then say('ERR ' .. tostring(e)) end; nb.emu.quit(0) end, 'chains')

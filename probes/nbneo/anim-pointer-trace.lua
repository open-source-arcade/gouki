-- anim-pointer-trace.lua -- WHICH FRAME RECORDS THE GAME SHOWS, tick by tick: is the record that carries the jump flag
-- (0x80) displayed, or only read? Follows P1's +0x1C (record), +0x20 (ticks left), +0x21 (flags) on every pass of the
-- sprite-advance caller, i.e. every logic tick, not every video frame.
--
--   cd ~/dev/anita/nbneo-rr && NBNEO_RECORD_ON_ARRIVAL=1 PROBE_FRAMES=90 [PROBE_JUMP='p1 fire 3'] xvfb-run -a \
--     ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --load-state fixtures/vsavj/vsavj_p1_demitri.nbs \
--     --exit-on-script-error --script <gouki>/probes/nbneo/anim-pointer-trace.lua 2>&1 | grep '^probe|'
--
-- PASS (Demitri standing): `R 12C46A flags 80 dur 7 shown 7 -> 12C362`: the jump record is held for its 7 ticks, then
-- the animation goes to its target. `shown 0`, or no line for 12C46A, would mean the record is not a frame.
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local vsav = require 'lua.game.vsav'
local bit = require 'bit'
nb.task(function()
  local ok, err = pcall(function()
    local W, ROM = nb.mem.view('work', 'uint8_t*'), nb.mem.view('prog_data', 'uint8_t*')
    local function u8(a) return nb.mem.u8(W, a - vsav.WORK_BASE) end
    local function ptr(a) return u8(a + 1) * 65536 + u8(a + 2) * 256 + u8(a + 3) end
    local cur, n = nil, 0
    -- 0x027F70 = the player advance (subq.b #1,0x20(a6)): one hit per object per logic tick, BEFORE it counts down
    local hooks, where = {}, {}
    for _, pc in ipairs{0x27F70} do
    hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, fr)
      if fr ~= nb.dbg.FRAME_PLAYER or bit.band(tonumber(nb.dbg.regs(fr).a[6]), 0xFFFFFF) ~= 0xFF8400 then return end
      local p = ptr(0xFF841C)
      if p ~= cur then
        if cur then say(('R %06X flags %02X dur %d shown %d -> %06X'):format(cur, ROM[bit.bxor(cur + 1, 1)], ROM[bit.bxor(cur, 1)], n, p)) end
        cur, n = p, 0
      end
      n = n + 1; where[pc] = (where[pc] or 0) + 1
    end)
    end
    local btn = os.getenv('PROBE_JUMP')
    for f = 1, tonumber(os.getenv('PROBE_FRAMES') or '90') do
      if btn then
        if f <= 4 then nb.hold('p1 up') else nb.unhold('p1 up') end
        if f >= 10 and f <= 13 then nb.hold(btn) else nb.unhold(btn) end
        nb.input.commit()
      end
      nb.step(1)
    end
    for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
    for pc, k in pairs(where) do say(('PC %06X x%d'):format(pc, k)) end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'anim pointer trace')

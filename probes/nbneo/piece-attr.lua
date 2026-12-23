-- piece-attr.lua -- WHAT THE FOURTH BYTE OF A SPRITE PIECE DOES: every header-0x0002 write the game makes, checked
-- against the rule read out of the draw handler at 0x01B234 [ROM].
--
--   cd ~/dev/anita/nbneo-rr && NBNEO_RECORD_ON_ARRIVAL=1 PROBE_FRAMES=600 PROBE_SEED=1 xvfb-run -a ./build/nbneo-gui --set vsavj \
--     --rom-dir ~/ROMs --load-state fixtures/vsavj/vsavj_p1_jedah.nbs --exit-on-script-error \
--     --script <gouki>/probes/nbneo/piece-attr.lua 2>&1 | grep '^probe|'
--   (NBNEO_RECORD_ON_ARRIVAL=1: the shell stands at launch by default, and nb.step then never returns)
--   (tools/piece_attr_check.py runs all 15 fixtures and judges the output)
--
-- THE RULE. piece = [tile w][size b][ctrl b]; obj = the drawing object (a6). ctrl & 0x60 = flips, ctrl & 0x1F = line.
--   attr = size << 8 | (ctrl & 0x60) ^ facing | line
--   facing = 0x20 when obj+0x0B bit 0, 0x40 when bit 1
--   line   = ctrl & 0x1F                       when obj+0x0E == 0
--            obj+0x0F & 0x1F                   when obj+0x0E is positive
--            (obj+0x0F + ctrl) & 0x1F          when obj+0x0E is negative
-- The hook is on the 12 `movem.w d0-d3,(a2)` sites of the handler, so d2/d3 are the very words about to be written.
-- PASS = `SUM bad 0` with writes > 0, ctrl != 0 seen, and more than one mode seen. PROBE_SABOTAGE=ctrl judges with
-- ctrl taken as 0 (the "unused byte" claim) and MUST report bad > 0.
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local vsav = require 'lua.game.vsav'
local bit = require 'bit'
local band, bor, bxor, lshift = bit.band, bit.bor, bit.bxor, bit.lshift
local dir = debug.getinfo(1, 'S').source:match('^@(.*)/[^/]*$')
local Pal = dofile(dir .. '/lib/cps2-pal.lua')
local SITES = {0x1B290, 0x1B2BE, 0x1B2FC, 0x1B360, 0x1B3A2, 0x1B3F4, 0x1B454, 0x1B496, 0x1B4E8, 0x1B558, 0x1B5AA, 0x1B60C}
local SAB = os.getenv('PROBE_SABOTAGE') == 'ctrl'
local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '600')
math.randomseed(tonumber(os.getenv('PROBE_SEED') or '1'))

nb.task(function()
  local ok, err = pcall(function()
    local W = nb.mem.view('work', 'uint8_t*')
    local ROM = nb.mem.view('prog_data', 'uint8_t*')
    local function wu8(a) return nb.mem.u8(W, a - vsav.WORK_BASE) end
    local function ru8(a) return ROM[bxor(a, 1)] end
    local n, bad, nz, off = 0, 0, 0, 0
    local modes, lines, shown, hooks, other = {}, {}, 0, {}, 0
    for _, pc in ipairs(SITES) do
      hooks[#hooks + 1] = nb.dbg.on_exec(pc, function(_, fr)
        if fr ~= nb.dbg.FRAME_PLAYER then other = other + 1; return end   -- another machine's registers, our RAM view
        local r = nb.dbg.regs(fr)
        local o = band(tonumber(r.a[6]), 0xFFFFFF)
        local p = band(tonumber(r.a[0]), 0xFFFFFF) - 4
        if p < 0 or p >= 0x400000 then off = off + 1; return end
        local size, ctrl = ru8(p + 2), ru8(p + 3)
        local tile = ru8(p) * 256 + ru8(p + 1)
        if SAB then ctrl = 0 end
        local m, pl, fl = wu8(o + 0x0E), wu8(o + 0x0F), wu8(o + 0x0B)
        local line = m == 0 and band(ctrl, 31) or m < 128 and band(pl, 31) or band(pl + ctrl, 31)
        local face = bor(band(fl, 1) ~= 0 and 0x20 or 0, band(fl, 2) ~= 0 and 0x40 or 0)
        local want = bor(lshift(size, 8), bxor(band(ctrl, 0x60), face), line)
        local got, gt = band(tonumber(r.d[3]), 0xFFFF), band(tonumber(r.d[2]), 0xFFFF)
        n = n + 1
        if ctrl ~= 0 then nz = nz + 1 end
        local k = m == 0 and 'zero' or m < 128 and 'pos' or 'neg'
        modes[k] = (modes[k] or 0) + 1
        local who = o == 0xFF8400 and 'P1' or o == 0xFF8800 and 'P2' or 'obj'
        local lk = ('%s %s base %d ctrl %d -> %d'):format(who, k, pl, band(ctrl, 31), band(got, 31))
        lines[lk] = (lines[lk] or 0) + 1
        if got ~= want or gt ~= tile then
          bad = bad + 1
          if shown < 5 then shown = shown + 1
            say(('BAD pc %06X obj %06X piece %06X want %04X got %04X tile %04X/%04X mode %02X'):format(pc, o, p, want, got, tile, gt, m)) end
        end
      end)
    end
    local B = {'p1 fire 1','p1 fire 2','p1 fire 3','p1 fire 4','p1 fire 5','p1 fire 6','p2 fire 1','p2 fire 3','p2 fire 6',
               'p1 left','p1 right','p1 up','p1 down','p2 left','p2 right','p2 up','p2 down'}
    local f = 0
    while f < FRAMES do
      local held = {}
      for _, b in ipairs(B) do if math.random() < 0.18 then held[b] = true end end
      for _ = 1, 4 do
        for b in pairs(held) do nb.hold(b) end
        nb.input.commit()
        nb.step(1); f = f + 1
      end
    end
    for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end   -- the machine runs on after nb.emu.quit: judge nothing then
    local t = {}
    for k, v in pairs(modes) do t[#t + 1] = k .. '=' .. v end
    table.sort(t)
    for k, v in pairs(lines) do say('LINE ' .. k .. ' x' .. v) end
    local VID = nb.mem.view('video', 'uint8_t*')
    for s = 0, 31 do say(('Q %d %s'):format(s, Pal.slot_hex(s, VID))) end
    say(('CHARS %02X %02X'):format(wu8(0xFF8782), wu8(0xFF8B82)))
    say(('SUM writes %d ctrl_nonzero %d offrom %d bad %d modes %s other %d'):format(n, nz, off, bad, table.concat(t, ','), other))
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'piece attr')

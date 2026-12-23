-- throw-box-tables.lua -- WHERE EACH CHARACTER'S THROW BOXES AND PUSH BOX LIVE, read while standing idle.
--
--   cd ~/dev/anita/nbneo-rr && timeout 900 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/throw-box-tables.lua 2>&1 | grep '^probe|'
--
-- [ROM] The throw test 0x029406 takes a throw-box id in d0 and looks it up in the THROWER's box table
-- (long at +0x8C; entry = id * 32), against the OPPONENT's push box (table long at +0x90, id byte +0x97, entry =
-- id * 8); the overlap test is 0x019172 (box = x offset, y offset, x radius, y radius, words; x offset negated
-- when facing +0x0B is set). The tables are pointers held in RAM, so they are read here, per character, from the
-- character's knockdown fixture (P1 = that character) after it has stood idle for a while. Normal speed.
local vsav = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER = N.PLAYER
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local SLUGS = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'anakaris', 'felicia', 'bishamon',
  'aulbath', 'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
-- offsets this probe reads that vsav-names.lua does not name yet (sources: the [ROM] note above; the training
-- script's cps2-hitboxes VSAV entry agrees on all three)
local THROW_BOX_TABLE, PUSH_BOX_TABLE, PUSH_BOX_ID, FACING = 0x08C, 0x090, 0x097, 0x00B

nb.task(function()
  local ok, err = pcall(function()
    for _, slug in ipairs(SLUGS) do
      assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(slug))); nb.wait(1); NS.apply()
      local B1, B2 = vsav.player_base(1), vsav.player_base(2)
      NS.mark()
      local F
      for f = 1, 300 do
        NS.step({})
        local okr, r = pcall(Phase.role, vsav.observe(vsav.view(), B1)); if okr and r ~= 'downed' then F = f; break end
      end
      for _ = 1, 60 do NS.step({}) end
      NS.check(F + 60, slug)
      local W = vsav.view()
      local function u8(b, o) return nb.mem.u8(W, b - vsav.WORK_BASE + o) end
      local function u16(b, o) return u8(b, o) * 256 + u8(b, o + 1) end
      local function u32(b, o) return u16(b, o) * 65536 + u16(b, o + 2) end
      local function line(tag, b)
        return ('%s char 0x%02X state %02X%02X%02X%02X x %d facing %d throw-table 0x%06X push-table 0x%06X push-id %d')
          :format(tag, u8(b, PLAYER.CHAR_ID), u8(b, PLAYER.ACTION_STATE), u8(b, PLAYER.STATUS_1), u8(b, PLAYER.SUB_STATE),
                  u8(b, PLAYER.LANDED_STATE), u16(b, PLAYER.X_POS), u8(b, FACING), u32(b, THROW_BOX_TABLE) % 0x1000000,
                  u32(b, PUSH_BOX_TABLE) % 0x1000000, u8(b, PUSH_BOX_ID))
      end
      say(('%-9s %s'):format(slug, line('P1', B1)))
      say(('%-9s %s'):format('', line('P2', B2)))
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'throw box tables')

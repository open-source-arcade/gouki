-- actionable-vs-measured.lua -- DOES nbneo-rr's `actionable` FIGURE PREDICT THE FRAME A REVERSAL IS FIRST ACCEPTED?
--
--   cd ~/dev/anita/nbneo-rr && timeout 1800 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/actionable-vs-measured.lua 2>&1 | grep '^probe|'
--
-- `lua.model.phase-model`'s lanes() publishes `actionable = { frames = n, ... }` for a downed player -- the
-- figure nbneo's wakeup coach reads. reversal-sweep.lua MEASURED, per character, the first frame a reversal
-- is accepted, as an offset from F (the first frame the phase model's role stops being `downed`): F or F-1
-- (gouki wiki "Knockdown -- What Each Player Can Do"). This replays each knockdown with NO input at normal
-- speed, reads `actionable.frames` every downed frame, turns it into a predicted first-actionable frame
-- (f + frames), and compares that with the measured one. MEASURED_OFFSET is copied from that sweep's output.
local vsav  = require 'lua.game.vsav'
local Phase = require 'lua.model.phase-model'
local Rom = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-rom.lua')  -- data reads, donor mirror included
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')

-- first accepted press - F, from probes/nbneo/reversal-sweep.lua (gouki ed7dfdf); Anakaris/Aulbath never accepted
local MEASURED_OFFSET = { bulleta = 0, demitri = -1, gallon = 0, victor = -1, zabel = 0, morrigan = 0,
  felicia = -1, bishamon = 0, sasquatch = -1, qbee = 0, leilei = -1, lilith = -1, jedah = -1 }
local ORDER = { 'bulleta', 'demitri', 'gallon', 'victor', 'zabel', 'morrigan', 'felicia', 'bishamon',
  'sasquatch', 'qbee', 'leilei', 'lilith', 'jedah' }
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end

local rom
local function read_byte(a)
  if Rom.is_data_ptr(a) then return Rom.u8(a) end
  local W = vsav.view()
  if W and a >= vsav.WORK_BASE and a < vsav.WORK_BASE + 0x10000 then return nb.mem.u8(W, a - vsav.WORK_BASE) end
end

nb.task(function()
  local ok, err = pcall(function()
    rom = nb.mem.view('prog_data', 'uint8_t*')
    for _, slug in ipairs(ORDER) do
      assert(nb.state.load(('fixtures/vsavj/vsavj_kd_%s_down.nbs'):format(slug))); nb.wait(1)
      local B1 = vsav.player_base(1)
      NS.apply(); NS.mark()
      local preds, F = {}, nil
      for f = 1, 300 do
        NS.step({})
        local s = vsav.observe(vsav.view(), B1)
        local okr, role = pcall(Phase.role, s)
        if okr and role ~= 'downed' then F = f; break end
        local okl, m = pcall(Phase.lanes, s, read_byte)
        local a = okl and m and m.actionable
        if a and a.frames then preds[#preds + 1] = { f = f, n = a.frames, exact = a.exact, pred = f + a.frames } end
      end
      NS.check(F, slug)
      local A = F + MEASURED_OFFSET[slug]
      -- the prediction from the last few downed frames, where a coach would act on it
      local tail = {}
      for i = math.max(1, #preds - 5), #preds do
        local p = preds[i]; tail[#tail + 1] = ('f%d:%d->%d%s'):format(p.f, p.n, p.pred, p.exact and '' or '~')
      end
      local last = preds[#preds]
      say(('%-9s F=%d  measured first accepted A=%d (F%+d)  last prediction %s  => %s')
            :format(slug, F, A, A - F, last and ('f%d says %d'):format(last.f, last.pred) or 'none',
                    not last and 'NO actionable published' or (last.pred == A and 'MATCH' or ('off by %+d'):format(last.pred - A))))
      say('          ' .. table.concat(tail, ' ') .. '   (f:frames->predicted frame; ~ = not exact)')
    end
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'probe actionable vs measured')

-- scroll-frame.lua -- ONE FRAME of a stage, captured so cps2/scroll.py can be checked against the emulator's picture.
--
--   cd ~/dev/anita/nbneo-rr && PROBE_FIXTURE=fixtures/vsavj/vsavj_p1_morrigan.nbs env -u DISPLAY \
--     SDL_VIDEODRIVER=offscreen timeout 300 ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/scroll-frame.lua 2>&1 | grep '^probe|' > frame.txt
--   python3 tools/scroll_fixture.py --in frame.txt --out tests/data/vsav-scroll-frame.json
-- From a fixture (stepped twice so it is mid-match): the palette RAM before the drawing step ('prev' -- the picture
-- uses it), then for each layer mask -- scroll1 0x02, scroll2 0x04, scroll3 0x08, all three 0x0E, sprites off --
-- reload, step once, and dump registers, video RAM (once) and the picture.
local Scroll = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-scroll.lua')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local FIX = os.getenv('PROBE_FIXTURE') or 'fixtures/vsavj/vsavj_p1_morrigan.nbs'
local MASKS = { 0x02, 0x04, 0x08, 0x0E }
nb.task(function()
  local ok, err = pcall(function()
    local M = nb.dbg.FRAME_PLAYER
    assert(nb.state.load(FIX)); nb.step(2)
    local base = nb.state.save_blob()
    local L0 = nb.video.layers(M)
    say('R ' .. FIX)
    Scroll.dump_palette(say, 'prev')
    for i, mask in ipairs(MASKS) do
      nb.state.load_blob(base)
      nb.video.set_layers(M, { mask = mask, sprite_mask = 0 })
      nb.step(1)
      Scroll.dump_regs(say, tostring(mask))
      if i == 1 then Scroll.dump_video(say, 'after') end
      Scroll.dump_frame(say, tostring(mask))
    end
    nb.video.set_layers(M, { mask = L0.mask, sprite_mask = L0.sprite_mask })
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'scroll frame')

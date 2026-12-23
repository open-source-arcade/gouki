-- stage-force.lua -- one capture of the scroll layers of a CHOSEN stage: the attract-mode demo fight, with the stage
-- id replaced by PROBE_STAGE at the instruction after each of the game's own writes of it (PROBE_AFTER), so the game
-- loads the chosen stage from the start. (Poking once a frame is too late: colours load in the frame of the write.)
-- Run by tools/stage_capture.py, for any game whose pack has [stage_capture].
--
-- PROBE_FROM  the first frame the id is replaced (just before the first demo fight sets it)
-- PROBE_AFTER comma-separated PCs
-- PROBE_AT    the captured frame, well into the fight
-- PROBE_ID    the id byte's offset in work RAM (0xFF0000 = 0)
-- Output: C <tag> <frame> <stage read back> <layer control>, the Q / G / V lines of lib/cps2-scroll.lua (all of video
-- RAM), DONE. The stage read back must equal PROBE_STAGE, or the tool refuses the capture.
local Scroll = dofile(os.getenv('PROBE_DIR') .. '/lib/cps2-scroll.lua')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local STAGE, FROM, AT = tonumber(os.getenv('PROBE_STAGE')), tonumber(os.getenv('PROBE_FROM')), tonumber(os.getenv('PROBE_AT'))
local ID, LAYER_CONTROL = tonumber(os.getenv('PROBE_ID')), 0x66
nb.task(function()
  local ok, err = pcall(function()
    local G, W = nb.mem.view('cpsb', 'uint8_t*'), nb.mem.view('work', 'uint8_t*')
    local now, hooks, forced = 0, {}, 0
    for pc in os.getenv('PROBE_AFTER'):gmatch('[^,]+') do
      hooks[#hooks + 1] = nb.dbg.on_exec(tonumber(pc), function()
        if now >= FROM then nb.mem.set_u8(W, ID, STAGE); forced = forced + 1 end
      end)
    end
    for f = 1, AT do now = f; nb.step(1) end
    for _, h in ipairs(hooks) do nb.dbg.off_exec(h) end
    local tag = tostring(AT)
    say(('C %s %d %02X %02X%02X'):format(tag, AT, nb.mem.u8(W, ID), nb.mem.u8(G, LAYER_CONTROL), nb.mem.u8(G, LAYER_CONTROL + 1)))
    -- colours, registers and tile maps all from BEFORE the step that draws the picture
    if os.getenv('PROBE_REGS_AFTER') ~= '1' then Scroll.dump_regs(say, tag); Scroll.dump_video(say, tag) end
    Scroll.dump_palette(say, tag)
    nb.step(1)
    if os.getenv('PROBE_REGS_AFTER') == '1' then Scroll.dump_regs(say, tag); Scroll.dump_video(say, tag) end
    Scroll.dump_frame(say, tag)
    say('DONE forced ' .. forced)
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'stage force')

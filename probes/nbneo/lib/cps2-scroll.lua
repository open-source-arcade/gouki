-- lib/cps2-scroll.lua -- dump what cps2/scroll.py needs to redraw the scroll layers of one frame, off the emulator.
--
--   local Scroll = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-scroll.lua')
--   Scroll.dump_regs(say, 'tag')            -- G <tag> <off> <64 hex>: CPS-A/B registers, `cpsb` view 0x00..0xFF
--   Scroll.dump_video(say, 'tag')           -- V <tag> <off> <256 hex>: all of video RAM 0x900000..0x92FFFF (`video`)
--   Scroll.dump_palette(say, 'tag')         -- Q <tag> <off> <256 hex>: palette RAM 0x90C000..0x90D7FF (6 pages)
--   Scroll.dump_scene(say, 'tag')           -- G + V lines for just the three tile maps and the row-scroll table
--   Scroll.dump_frame(say, 'tag')           -- X <tag> <y> <384 x rrggbb>: the picture (nb.video.pixel; step first --
--                                              a state load does not redraw)
-- [MEASURED 2026-10-04] the picture uses the palette RAM of the frame BEFORE: dump_palette before the step that draws.
-- nb.mem.u8 reads `cpsb` and `video` big-endian. CPS2-general.
local M = {}
local VIDEO_BYTES, PALETTE_FROM, PALETTE_TO, LINE = 0x30000, 0xC000, 0xD7FF, 128

local function hexrun(view, from, to, step, say, kind, tag)
  for o = from, to, step do
    local t = {}
    for i = 0, step - 1 do t[#t + 1] = ('%02X'):format(nb.mem.u8(view, o + i)) end
    say(('%s %s %05X %s'):format(kind, tag, o, table.concat(t)))
  end
end

function M.dump_regs(say, tag) hexrun(nb.mem.view('cpsb', 'uint8_t*'), 0, 0xFF, 32, say, 'G', tag) end
function M.dump_video(say, tag) hexrun(nb.mem.view('video', 'uint8_t*'), 0, VIDEO_BYTES - 1, LINE, say, 'V', tag) end
function M.dump_palette(say, tag) hexrun(nb.mem.view('video', 'uint8_t*'), PALETTE_FROM, PALETTE_TO, LINE, say, 'Q', tag) end
-- what cps2/scroll.py needs and nothing more (~53 KB): the three 16 KB tile maps at their base registers, the 2 KB
-- row-scroll table, and the registers. Pair it with dump_palette taken BEFORE the step that drew the frame.
local MAP_BYTES, ROWSCROLL_BYTES, VIDEO_BASE = 0x4000, 0x800, 0x900000
local MAP_REGS, ROWSCROLL_REG = { 0x02, 0x04, 0x06 }, 0x08
function M.dump_scene(say, tag)
  local G, V = nb.mem.view('cpsb', 'uint8_t*'), nb.mem.view('video', 'uint8_t*')
  local function reg(o) return nb.mem.u8(G, o) * 256 + nb.mem.u8(G, o + 1) end
  M.dump_regs(say, tag)
  for _, r in ipairs(MAP_REGS) do
    local from = bit.band(reg(r) * 256, 0xFFC000) - VIDEO_BASE
    if from >= 0 and from + MAP_BYTES <= VIDEO_BYTES then hexrun(V, from, from + MAP_BYTES - 1, LINE, say, 'V', tag) end
  end
  local rs = bit.band(reg(ROWSCROLL_REG) * 256, 0xFFF800) - VIDEO_BASE
  if rs >= 0 and rs + ROWSCROLL_BYTES <= VIDEO_BYTES then hexrun(V, rs, rs + ROWSCROLL_BYTES - 1, LINE, say, 'V', tag) end
end

function M.dump_frame(say, tag)
  for y = 0, 223 do
    local t = {}
    for x = 0, 383 do local r, g, b = nb.video.pixel(x, y); t[#t + 1] = ('%02X%02X%02X'):format(r, g, b) end
    say(('X %s %d %s'):format(tag, y, table.concat(t)))
  end
end

return M

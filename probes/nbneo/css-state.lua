-- probes/nbneo/css-state.lua -- TIER-0 CSS-STATE PARSER (read-only, no engine change).
-- Reads the LIVE character-select state -- each player's cursor cell (+0x03) and CHAR_ID
-- (+0x382) -- and the ROM cursor GRAPH (the neighbour table 0x0211E4), and PAINTS an
-- explanation on the overlay so you can watch how the CSS actually resolves a character.
-- Companion to the CSS learner's tutorial (scratchpad/vsav-css-tutorial.md).
--
-- VERIFIED END TO END 2026-09-26 (peer nbneo0909, live vsavjx CSS): loads and arms, the painter
-- actually executes (533 paints over 180 drawn frames, witnessed), and -- the strong form -- the
-- graph PREDICTS the real cursor: 12/12 direction presses landed where 0x0211E4 said, from three
-- different starting cells, each direction save_blob-isolated. +0x03 tracked the cursor through
-- all twelve and +0x382 read the CHAR_ID. So this also confirms 0x0211E4 IS the cursor graph -- by
-- press, not by "the numbers look right".
--
-- Run inside nbneo-rr (from the repo root, so `lua.lib.vsav` resolves):
--   ./build/nbneo-gui --set vsavj  --rom-dir ~/ROMs --config <scratch conf> --script probes/nbneo/css-state.lua
--   ./build/nbneo-gui --set vsavjx --rom-dir ~/ROMs --config <scratch conf> --script probes/nbneo/css-state.lua
-- Then navigate to the character select; the panel annotates it every frame.
--
-- WHY u16 for the graph: read the 8-byte rows as four u16 words to be SWAP-SAFE. CpsRom on the
-- DATA view (`prog_data`) can be byte-swapped per 16-bit word, and `nb.mem.u16` handles that
-- (lua/lib/palette-colors.lua notes a raw u8 reader must swap). NOTE: for THIS table the swap
-- does no work -- a raw u8 of cell 0 reads the same `0C 06 08 07` as the u16-split
-- [peer-checked 2026-09-26], so either `prog_data` isn't presented swapped here or `nb.mem.u8`
-- already accounts for it. The u16 read is defensive, NOT verified as necessary for this table.
local vsav  = require 'lua.lib.vsav'
local band, rshift = bit.band, bit.rshift
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER, GLOBAL = N.PLAYER, N.GLOBAL

local W  = vsav.view()                 -- the work RAM view (0xFF0000-based)
local PD = nb.mem.view('prog_data')    -- program ROM, data-bus view (the neighbour table is here)
local NEIGH = N.TABLE.CSS_NEIGHBOURS    -- 0x0211E4, 8 bytes/cell: right, left, down, up, dr, dl, ur, ul
local DIRS = { 'R', 'L', 'D', 'U' }

-- A cell/CHAR_ID -> a name a human can read. CHAR_NAMES covers 0x00..0x0F (0x0B, the "?"
-- cell, is absent). 0x18 is the hidden port slot (Oboro in stock, Huitzil on vsavjx).
local function name_of(id)
  return vsav.CHAR_NAMES[id]
      or (id == 0x0B and '?/Random')
      or (id == 0x18 and 'hidden slot 0x18 (Oboro / Huitzil)')
      or (('slot %02X'):format(id))
end

local function pbase(p)  return vsav.player_base(p) - vsav.WORK_BASE end
local function cell_of(p) return nb.mem.u8(W, pbase(p) + PLAYER.CHAR_SEL_CURSOR) end
local function char_of(p) return nb.mem.u8(W, pbase(p) + PLAYER.CHAR_ID) end

-- the four orthogonal neighbours of a cell, read from the ROM graph (swap-safe via u16)
local function links(cell)
  local w0 = nb.mem.u16(PD, NEIGH + 8 * cell + 0)   -- right, left
  local w1 = nb.mem.u16(PD, NEIGH + 8 * cell + 2)   -- down, up
  return { rshift(w0, 8), band(w0, 0xFF), rshift(w1, 8), band(w1, 0xFF) }
end

nb.overlay.paint(function(pane)
  local scene = nb.mem.u16(W, N.SYSTEM_BASE - vsav.WORK_BASE + GLOBAL.STAGE_OR_OBJECT_STATE_1)   -- scene/phase word; tells you when you're on the CSS
  pane:rect_fill(2, 2, 268, 82, 0x000000C8)
  pane:text(6, 3, 0xFFE080FF, ('CSS state parser        scene 0x%04X'):format(scene))

  for p = 1, 2 do
    local c, id = cell_of(p), char_of(p)
    pane:text(6, 3 + p * 13, 0xFFFFFFFF,
      ('P%d  cursor cell %02X   CHAR_ID %02X   %s'):format(p, c, id, name_of(id)))
  end

  -- the P1 cell's four neighbours, straight from the ROM graph, named
  local c = cell_of(1)
  local n = links(c)
  local parts = {}
  for i, d in ipairs(DIRS) do parts[#parts + 1] = ('%s->%02X'):format(d, n[i]) end
  pane:rect_fill(2, 44, 268, 82, 0x00183099)
  pane:text(6, 45, 0xC0E0FFFF, ('cell %02X graph: %s'):format(c, table.concat(parts, '  ')))
  pane:text(6, 58, 0x90C0FFFF, ('  R=%s  L=%s'):format(name_of(n[1]), name_of(n[2])))
  pane:text(6, 70, 0x90C0FFFF, ('  D=%s  U=%s'):format(name_of(n[3]), name_of(n[4])))

  -- a hidden slot is a cell 0x10..0x1F whose row byte-mirrors its lower twin in stock
  if c >= 0x10 then
    pane:rect_fill(2, 84, 268, 98, 0x30100099)
    pane:text(6, 85, 0xFFC0C0FF, ('cell %02X is an upper slot (stock mirrors %02X)'):format(c, c - 0x10))
  end
end, 'css-state')

nb.log('css-state: armed. reads cursor cell +0x03, CHAR_ID +0x382, and the 0x0211E4 neighbour graph.')

-- palette-census.lua -- WHICH PALETTE EVERY DRAWN TILE AND EVERY SPRITE PIECE IS DRAWN WITH, read from the hardware.
--
--   cd ~/dev/anita/nbneo-rr && env -u DISPLAY SDL_VIDEODRIVER=offscreen timeout 3000 ./build/nbneo-gui --set vsavj \
--     --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/palette-census.lua 2>&1 | grep '^probe|' > census.txt
--   then:  python3 tools/vsav_palette_census.py --in census.txt [--in boot.txt] --write
--   PROBE_FIXTURES=a,b (default: every vsavj_kd_*, vsavj_def_*, vsavj_p1_* fixture); PROBE_FRAMES=n (default 240)
--   PROBE_BOOT=n: no fixture -- n frames from power-on (attract mode: title, intro, story, demo fights).
--
-- [SOURCE] nbneo-rr core/src/burn/drv/capcom/cps_obj.cpp Cps2ObjDraw: 8-byte sprite entries [x][y][tile][attr];
-- tile = w2 | (w1 & 0x6000) << 3 | (w1 & 0x1000) << 6; slot = attr & 0x1F; x-flip 0x20, y-flip 0x40; size
-- ((attr>>8)&15)+1 x ((attr>>12)&15)+1; the list ends at y bit 15 or attr >= 0xFF00; both buffer halves walked.
-- THE SLOT'S COLOURS COME FROM THE HARDWARE PALETTE RAM, 0x90C000 + slot * 0x20 (nbneo's `video` view, offset 0xC000).
-- [MEASURED 2026-10-04] Demitri's standing tiles carry slot 10, and RAM slot 10 holds his LP colours (from entry 0); the
-- game's work-RAM staging buffer 0xFF4000 holds them in slot 2 -- it is NOT indexed by sprite slot. The previous
-- census read the staging buffer, so its tile -> palette credits were wrong (the Homelab STL viewer agent saw Demitri's
-- body come back as "Morrigan Bats"). RAM entry k = ROM palette word k + 1 (the ROM line has a header word first).
-- PER PIECE: for each player, the current animation frame (+0x1C long -> 24-byte record; +0x04 long -> ROM sprite
-- list), the list's pieces (u8(+5)+1 of them, tile word at +0x0A + 4i) and the graphics page ((+0x18 & 0x6000) << 3)
-- give each piece's first tile; the sprite entry drawing that tile gives the piece's slot and flips.
-- Stepped with nb.step: memory and the picture are live under it; nothing here is timed.
-- Output: R <run> | P <n> <64 hex: the slot's 16 RAM words> | T <tile> <content n> <frames>
--         S <64 hex RAM words> <tile area> <fixture|boot> <frame> <half> <mode words> <obj offset x:y> <entries: x,y,tile,w,h,flips,priority,index;...>
--           -- per palette content, the frame + buffer half where it covered the most tiles: every sprite entry drawn
--           with it there (snapshots for tools/vsav_palette_snapshots.py)
--         L <sprite list> <char id> <frames> <content n per piece, comma> <flip bits per piece, comma> (- = not found)
local vsav = require 'lua.game.vsav'
local NS = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/normal-speed.lua')
local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
local PLAYER = N.PLAYER
local Obj = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-obj.lua')
local Rom = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-rom.lua')  -- data reads, donor mirror included
local Pal = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/lib/cps2-pal.lua')
local E = io.stderr
local function say(s) E:write('probe| ' .. s .. '\n'); E:flush() end
local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '240')

local function fixtures()
  if os.getenv('PROBE_FIXTURES') then local t = {} for f in os.getenv('PROBE_FIXTURES'):gmatch('[^,]+') do t[#t + 1] = f end return t end
  local t = {}
  local p = io.popen('ls fixtures/vsavj/ | grep -E "^vsavj_(kd|def|p1)_.*\\.nbs$"')
  for l in p:lines() do t[#t + 1] = 'fixtures/vsavj/' .. l end
  p:close()
  return t
end

nb.task(function()
  local ok, err = pcall(function()
    local obj = nb.mem.view('obj', 'uint8_t*')
    local VID = nb.mem.view('video', 'uint8_t*')
    local ROM = nb.mem.view('prog_data', 'uint8_t*')
    local contents, cidx, seen, lists = {}, {}, {}, {}
    -- SNAPSHOTS: per palette content, the frame (and buffer half) with the largest tile area drawn in it -- every entry
    -- of that frame using it, with position, size, flips, priority and list index, plus where it came from.
    local best, where, frame_no = {}, 'boot', 0
    local function scene()
      local W = vsav.view()
      local function w32(a) local o = a - vsav.WORK_BASE; local v = 0; for i = 0, 3 do v = v * 256 + nb.mem.u8(W, o + i) end; return v end
      local function w16(a) local o = a - vsav.WORK_BASE; return nb.mem.u8(W, o) * 256 + nb.mem.u8(W, o + 1) end
      -- the game-mode words (phobos GLOBAL; meaning OPEN), then the sprite offset the game writes to the CPS2 object
      -- registers [ROM 0x0012D4: move.w $3C(a5),$400008; 0x0012DC: move.w $3E(a5),$40000A]
      return ('%08X:%08X %04X:%04X'):format(w32(0xFF8004), w32(0xFF8008), w16(0xFF803C), w16(0xFF803E))
    end
    local function rom16(a) return Rom.u16(a) end
    local function rom32(a) return Rom.u32(a) end
    local function slot_content(s)
      local str = Pal.slot_hex(s, VID)
      local c = cidx[str]
      if not c then contents[#contents + 1] = str; c = #contents; cidx[str] = c; say(('P %d %s'):format(c, str)) end
      return c
    end
    local function one_frame()
      local W = vsav.view()
      frame_no = frame_no + 1
      local slot_cache, frame_seen, first = {}, {}, {}
      local per = {}      -- [half][content] = { area, entries }
      for e in Obj.entries(obj) do
        local c = slot_cache[e.slot] or slot_content(e.slot); slot_cache[e.slot] = c
        per[e.half] = per[e.half] or {}
        local g = per[e.half][c] or { area = 0, list = {} }; per[e.half][c] = g
        g.area = g.area + e.w * e.h
        g.list[#g.list + 1] = ('%d,%d,%X,%d,%d,%d,%d,%d'):format(e.x, e.y, e.tile, e.w, e.h, e.flips, e.priority, e.index)
        if not first[e.tile] then first[e.tile] = { c = c, flip = e.flips } end
        for r = 0, e.h - 1 do for col = 0, e.w - 1 do
          local key = ('%X:%d'):format(Obj.block_tile(e.tile, col, r), c)
          if not frame_seen[key] then frame_seen[key] = true; seen[key] = (seen[key] or 0) + 1 end
        end end
      end
      local sc
      for half, byc in pairs(per) do
        for c, g in pairs(byc) do
          if not best[c] or g.area > best[c].area then
            sc = sc or scene()
            best[c] = { area = g.area, half = half, src = where, frame = frame_no, scene = sc, list = table.concat(g.list, ';') }
          end
        end
      end
      for p = 1, 2 do
        local B = vsav.player_base(p)
        local function u8(o) return nb.mem.u8(W, B - vsav.WORK_BASE + o) end
        local function u16(o) return u8(o) * 256 + u8(o + 1) end
        local rec = (u16(PLAYER.ANIM_FRAME_PTR) * 65536 + u16(PLAYER.ANIM_FRAME_PTR + 2)) % 0x1000000
        if Rom.is_data_ptr(rec) then
          local sl = rom32(rec + 4) % 0x1000000
          if Rom.is_data_ptr(sl) then
            local page = bit.lshift(bit.band(u16(PLAYER.GFX_BANK), 0x6000), 3)
            local n = Rom.u8(sl + 5) + 1
            local cs, fs = {}, {}
            for i = 0, n - 1 do
              local f = first[page + rom16(sl + 0x0A + i * 4)]
              cs[#cs + 1] = f and tostring(f.c) or '-'; fs[#fs + 1] = f and tostring(f.flip) or '-'
            end
            local key = ('%06X %d %s %s'):format(sl, u8(PLAYER.CHAR_ID), table.concat(cs, ','), table.concat(fs, ','))
            lists[key] = (lists[key] or 0) + 1
          end
        end
      end
    end
    if os.getenv('PROBE_BOOT') then
      say('R boot-' .. os.getenv('PROBE_BOOT'))
      for _ = 1, tonumber(os.getenv('PROBE_BOOT')) do nb.step(1); one_frame() end
      say('F boot')
    else
      say('R fixtures')
      local Tour = require 'lua.run.tour'
      local tr, tr2
      for _, fx in ipairs(fixtures()) do
        assert(nb.state.load(fx)); nb.step(1)
        where, frame_no = fx:match('([^/]+)%.nbs$'), 0
        tr = tr or Tour.new(1); tr2 = tr2 or Tour.new(2)
        for f = 1, FRAMES do
          -- some movement and attacks from both sides so effects, dust and sparks are drawn (held for one step)
          local k = {}
          if f % 30 < 12 then for _, s in ipairs(tr:sticks('6')) do k[#k + 1] = s end end
          if f % 17 == 0 then k[#k + 1] = tr.S.hp end
          if f % 23 == 0 then k[#k + 1] = tr.S.lk end
          if f % 29 == 0 then k[#k + 1] = tr2.S.mp end
          for _, s in ipairs(k) do nb.hold(s) end
          nb.step(1)
          for _, s in ipairs(k) do nb.unhold(s) end
          one_frame()
        end
        say('F ' .. fx)
      end
    end
    for key, n in pairs(seen) do local t, c = key:match('^(%x+):(%d+)$'); say(('T %s %s %d'):format(t, c, n)) end
    for c, b in pairs(best) do
      say(('S %s %d %s %d %d %s %s'):format(contents[c], b.area, b.src, b.frame, b.half, b.scene, b.list))
    end
    for key, n in pairs(lists) do
      local sl, cid, cs, fs = key:match('^(%x+) (%d+) (%S+) (%S+)$')
      say(('L %s %s %d %s %s'):format(sl, cid, n, cs, fs))
    end
    say('DONE')
  end)
  if not ok then say('SCRIPT ERROR ' .. tostring(err)) end
  nb.emu.quit(0)
end, 'palette census')

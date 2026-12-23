-- huitzil-donor-first-probe.lua -- point P1's struct at Huitzil's mirrored
-- data on vsavjx, one field group at a time, and watch whether the match
-- survives 120 frames. Run inside nbneo-rr (needs vsavjx.zip, commit 2d79f34):
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   for m in control boxes bank cursor cursor-demitri-mirror all; do
--     MODE=$m timeout 120 xvfb-run -a ./build/nbneo-gui --set vsavjx --rom-dir ~/ROMs \
--       --script ~/dev/gouki/probes/nbneo/huitzil-donor-first-probe.lua 2>&1 | grep '^h|' | tail -1
--   done
--
-- [MEASURED 2026-09-19] see the tiddler "Donor-First on vsavjx: the Box Rows
-- Take, the Animation Cursor Stalls on +0x15 = 0A, and the Match Drops at
-- Frame 88". The `reset handler` line is a dead leg: the vector was read
-- through the byte-swapped data view (2CE87A67), so its hook watched nothing.
local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs')); nb.step(2)
local W=vsav.view(); local off=vsav.player_base(1)-vsav.WORK_BASE; local M=0xA00000
local function w32(a,v) nb.mem.set_u16(W,a,bit.rshift(v,16)); nb.mem.set_u16(W,a+2,bit.band(v,0xFFFF)) end
local function r32(a) return nb.mem.u32(W,a) end
local md=nb.mem.view('prog_data_mirror','uint8_t*'); local base=0x0C4370
local function so(k) return base + nb.mem.u16(md, base+2*k) end
local mode = os.getenv('MODE') or 'all'
if mode ~= 'control' then
  if mode=='all' or mode=='boxes' then for k,v in pairs({ [0x60]=M+base, [0x80]=M+so(0), [0x84]=M+so(1), [0x88]=M+so(2), [0x90]=M+so(3), [0x8C]=M+so(4), [0x64]=M+0x0C4250 }) do w32(off+k,v) end end
  if mode=='all' or mode=='anim' or mode=='bank' then nb.mem.set_u16(W,off+0x18,0x7000) end
  if mode=='all' or mode=='anim' or mode=='cursor' then local tbl=0x245872; w32(off+0x1C, M+tbl+nb.mem.u16(md,tbl)) end
  if mode=='cursor-demitri-mirror' then local tbl=0x11DED8; w32(off+0x1C, M+tbl+nb.mem.u16(md,tbl)) end
end
-- watch the reset vector / entry: a hook on the ROM's reset handler and on 0xFF8000 mode words
local hits_reset=0; local h=nb.dbg.on_exec(0x000400, function() hits_reset=hits_reset+1 end)   -- placeholder; replaced below
nb.dbg.off_exec(h)
local entry = nb.mem.u32(nb.mem.view('prog_data','uint8_t*'), 4)   -- reset vector PC
say(('mode %s; reset PC from vector: %06X'):format(mode, entry))
local hr = nb.dbg.on_exec(entry, function(pc, frame) if frame == nb.dbg.FRAME_PLAYER then hits_reset = hits_reset + 1 end end)
local ex=nb.dbg.on_exec(0x0000FA, function() end)  -- unused
local first_bad
for f=1,120 do
  nb.step(1)
  local a=r32(off+0x1C)
  if not first_bad and (a==0 or nb.mem.u16(W,0x8004)~=4) then first_bad=f end
  if f>=84 and f<=89 then say(('f%d anim %06X x %d st2 %02X mode %04X sub %02X'):format(f,a,vsav.field(W,vsav.player_base(1),'x_pos') or -1, vsav.field(W,vsav.player_base(1),'st2') or -1, nb.mem.u16(W,0x8004), vsav.field(W,vsav.player_base(1),'substate') or -1)) end
end
say(('reset handler %06X hits over 120 frames: %d; first frame with anim=0 or mode word != 4: %s; mode words now %04X %04X'):format(entry, hits_reset, tostring(first_bad), nb.mem.u16(W,0x8004), nb.mem.u16(W,0x8008)))
nb.emu.quit(0)

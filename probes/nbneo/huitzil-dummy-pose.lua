local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs')); nb.step(2)
local W=vsav.view(); local P1=vsav.player_base(1); local off=P1-vsav.WORK_BASE; local M=0xA00000
local Driver=require'lua.lib.phase-driver'; local lp1,lp2=Driver.slug('lp',1),Driver.slug('lp',2)
local md=nb.mem.view('prog_data_mirror','uint8_t*')
local function w32(a,v) nb.mem.set_u16(W,a,bit.rshift(v,16)); nb.mem.set_u16(W,a+2,bit.band(v,0xFFFF)) end
nb.mem.set_u8(W, 0x8005, 0x0C)
local seen_css, poked, init_at, swapped = false,false,nil,false
for f=1,1500 do
  if seen_css and not init_at and f%40==0 then nb.hold(lp1); nb.hold(lp2); nb.input.commit() elseif f%40==3 then nb.unhold(lp1); nb.unhold(lp2); nb.input.commit() end
  nb.step(1)
  local mode=nb.mem.u16(W,0x8004)
  if mode~=4 then seen_css=true end
  if seen_css and not poked and nb.mem.u8(W,off+0x382)~=0 and nb.mem.u32(W,off+0x60)==0 then nb.mem.set_u8(W, off+0x382, 0x18); poked=true end
  if poked and not init_at and nb.mem.u32(W,off+0x60)~=0 then init_at=f; say(('f%d init: char %02X +60 %06X +64 %06X +8C %06X anim %06X'):format(f, nb.mem.u8(W,off+0x382), nb.mem.u32(W,off+0x60), nb.mem.u32(W,off+0x64), nb.mem.u32(W,off+0x8C), nb.mem.u32(W,off+0x1C))) end
  -- once the fight is running (mode 4/4 after init), swap the ANIMATION side in the struct: bank + cursor into Huitzil's idle
  if init_at and not swapped and f-init_at>=30 and nb.mem.u16(W,0x8008)==4 then
    nb.mem.set_u16(W,off+0x18,0x7000); local tbl=0x245872; w32(off+0x1C, M+tbl+nb.mem.u16(md,tbl)); swapped=true; say(('f%d swapped bank+cursor to Huitzil'):format(f))
  end
  if swapped and (f-init_at)%30==0 and f-init_at<=330 then say(('f%d +%d anim %06X bank %04X x %d hp %d mode %04X %04X'):format(f, f-init_at, nb.mem.u32(W,off+0x1C), nb.mem.u16(W,off+0x18), vsav.field(W,P1,'x_pos') or -1, nb.mem.u16(W,off+0x50), mode, nb.mem.u16(W,0x8008))) end
  if init_at and f-init_at>330 then break end
end
if swapped then nb.state.save('/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/huitzil-dummy.nbs'); say('saved huitzil-dummy.nbs') end
say(('done init_at=%s swapped=%s'):format(tostring(init_at), tostring(swapped)))
nb.emu.quit(0)

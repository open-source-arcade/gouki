local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs')); nb.step(2)
local W=vsav.view(); local P1=vsav.player_base(1); local off=P1-vsav.WORK_BASE
local Driver=require'lua.lib.phase-driver'; local lp1,lp2=Driver.slug('lp',1),Driver.slug('lp',2)
local ids={}
ids.row=nb.dbg.wp_add(0x0BCEDA, 0x0BCEDD, 'read', false, 'master-row-18')
ids.tbl=nb.dbg.wp_add(0xA245872, 0xA245872+0x8B, 'read', false, 'huitzil-table')
ids.rec=nb.dbg.wp_add(0xA2458FE, 0xA2458FE+0x47, 'read', false, 'huitzil-records')
nb.mem.set_u8(W, 0x8005, 0x0C)
local seen_css, poked=false,false; local last_hit=0; local log={}
for f=1,600 do
  if seen_css and f%40==0 then nb.hold(lp1); nb.hold(lp2); nb.input.commit() elseif f%40==3 then nb.unhold(lp1); nb.unhold(lp2); nb.input.commit() end
  nb.step(1)
  if nb.mem.u16(W,0x8004)~=4 then seen_css=true end
  if seen_css and not poked and nb.mem.u8(W,off+0x382)~=0 and nb.mem.u32(W,off+0x60)==0 then nb.mem.set_u8(W, off+0x382, 0x18); poked=true end
  local l=nb.dbg.wp_last()
  if l and l.hit_no~=last_hit then last_hit=l.hit_no; log[#log+1]=('f%d hit#%d %s addr %06X size %d pc %06X'):format(f, l.hit_no, tostring(l.label or l.id), l.addr, l.size, l.pc) end
end
for _,s in ipairs(log) do say(s) end
say(('hits: row %d table %d records %d; mode %04X %04X'):format(nb.dbg.wp_hits(ids.row), nb.dbg.wp_hits(ids.tbl), nb.dbg.wp_hits(ids.rec), nb.mem.u16(W,0x8004), nb.mem.u16(W,0x8008)))
nb.emu.quit(0)

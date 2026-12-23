local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
assert(nb.state.load('/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/postpoke-vsavj.nbs'))
-- this fixture is post-poke (CHAR_ID 0x18 = Oboro) on stock vsavj, at the VS screen; run to the fight
local W=vsav.view(); local P1=vsav.player_base(1); local off=P1-vsav.WORK_BASE
local Driver=require'lua.lib.phase-driver'; local lp1,lp2=Driver.slug('lp',1),Driver.slug('lp',2)
for f=1,500 do if f%40==0 then nb.hold(lp1); nb.hold(lp2); nb.input.commit() elseif f%40==3 then nb.unhold(lp1); nb.unhold(lp2); nb.input.commit() end; nb.step(1); if nb.mem.u32(W,off+0x60)~=0 and nb.mem.u16(W,0x8008)==4 then break end end
nb.unhold(lp1); nb.unhold(lp2); nb.input.commit(); nb.step(30)
say(('fight: char %02X +60 %06X'):format(nb.mem.u8(W,off+0x382), nb.mem.u32(W,off+0x60)))
nb.dbg.halt_mode('frame_end')
local pd=nb.mem.view('prog_data','uint8_t*'); local rows={}
for k=5,19 do local t=0x0BCE7A+0x80*k; local a=nb.mem.u32(pd,t+4*0x18); rows[#rows+1]={k=k,a=a}; nb.dbg.bp_add(a,false,('t%d'):format(k)) end
local before={} for _,r in ipairs(rows) do before[r.k]=nb.dbg.bp_hits(r.a) end
nb.hold(lp1); nb.input.commit(); nb.step(4); nb.unhold(lp1); nb.input.commit(); for f=1,40 do nb.step(1) end
for _,r in ipairs(rows) do say(('table %2d Oboro row %06X hits during 5LP+40f: %d'):format(r.k, r.a, nb.dbg.bp_hits(r.a)-before[r.k])) end
nb.emu.quit(0)

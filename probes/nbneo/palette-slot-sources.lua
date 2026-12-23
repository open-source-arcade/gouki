-- palette-slot-sources.lua -- for every CPS palette-RAM slot written across round start, the ROM source the copier
-- read it from (or the PC of another writer), vsav2 (boot path, id 0x10) or vsavjx (CSS fixture path, slot 0x18): the
-- diff of the two maps is the list of palettes the port still lacks and WHERE each comes from. Run inside nbneo-rr:
--   timeout 900 xvfb-run -a ./build/nbneo-gui --set vsav2 --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/palette-slot-sources.lua 2>&1 | grep "^h|"
local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
local set=nb.macro.state().set
local W=vsav.view(); local WB=vsav.WORK_BASE; local P1,P2=vsav.player_base(1),vsav.player_base(2); local off=P1-WB
local CLO,CHI=(set=='vsav2') and 0x01AE1A or 0x01C3AA, (set=='vsav2') and 0x01AE50 or 0x01C3D8
local map={}; local frame=0; local rec=false
local WATCH={[0x90C360]=true,[0x90C380]=true,[0x90C0A0]=true,[0x90C180]=true}   -- slots 1B,1C,05,0C
nb.dbg.on_watch(0x900000,0x91FFFF,'write',function(addr,size,value)
  if not rec or bit.band(addr,0x1F)~=0 or not WATCH[addr] then return end
  local r=nb.dbg.regs(nb.dbg.FRAME_PLAYER)
  if r.pc>=CLO and r.pc<CHI then
    local o=bit.band(r.a[6],0xFFFFFF); local ret=nb.mem.u32(W,r.a[7]-WB); local ret2=nb.mem.u32(W,r.a[7]-WB+4)
    say(('%s f%d slot %02X <- ROM %06X  copier a6=%06X (obj type %02X/%02X +0A=%02X) d0=%08X d1=%08X ret %06X %06X'):format(set,frame,math.floor((addr-0x90C000)/0x20),bit.band(r.a[0],0xFFFFFF)-16,o,nb.mem.u8(W,o-WB+2),nb.mem.u8(W,o-WB+3),nb.mem.u8(W,o-WB+0xA),r.d[0],r.d[1],ret,ret2)) end
end)
local function tap(key,n) nb.hold(key); nb.input.commit(); nb.step(n or 3); nb.unhold(key); nb.input.commit() end
local ID=(set=='vsav2') and 0x10 or 0x18
local poked,init_at=false,nil
if set=='vsav2' then nb.step(600); tap('p1 coin',5); nb.step(30); tap('p1 coin',5); nb.step(30) else assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs')); nb.step(2); nb.mem.set_u8(W,0x8005,0x0C) end
local seen_css=(set=='vsav2')
for i=1,3000 do
  if set=='vsav2' and not poked and i%60==0 then tap('p1 start',3) end
  if seen_css and i%40==0 then tap('p1 fire 1',3); tap('p2 fire 1',3) end
  nb.step(1); frame=frame+1
  if nb.mem.u16(W,0x8004)~=4 then seen_css=true end
  if seen_css and not poked and nb.mem.u8(W,off+0x382)~=0 and nb.mem.u32(W,off+0x60)==0 and i>60 then nb.mem.set_u8(W,off+0x382,ID); poked=true; rec=true; say(('%s f%d poked'):format(set,frame)) end
  if poked and not init_at and nb.mem.u32(W,off+0x60)~=0 then init_at=frame; say(('%s f%d init'):format(set,frame)) end
  if init_at and frame-init_at>=500 then break end
end
local slots={} for s in pairs(map) do slots[#slots+1]=s end; table.sort(slots)
say(('%s: %d slots written from poke to init+500; P1 char %02X pal slot +0x0F=%02X'):format(set,#slots,nb.mem.u8(W,off+0x382),nb.mem.u8(W,off+0xF)))
for _,s in ipairs(slots) do local srcs={} for k,v in pairs(map[s]) do srcs[#srcs+1]=k..'x'..v end; table.sort(srcs); say(('  %s <- %s'):format(s,table.concat(srcs,' '))) end
nb.emu.quit(0)

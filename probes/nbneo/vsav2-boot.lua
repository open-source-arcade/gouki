-- vsav2-boot.lua -- vsav2 from power-on to a fight as Huitzil: 600 frames of boot, two coins, start, then ONE poke of
-- CHAR_ID (0x10 by default, CHARID=) into P1 (and P2ID= into P2) once the CSS has written its own value and before
-- round-start init reads it. Saves the fixture named by OUT= (default vsav2-huitzil.nbs) in the scratchpad and
-- takes a screenshot. TWOP=1 credits P2 as well (a human, idle dummy; without it P2 is the CPU and fights back,
-- which made a launcher juggle look like a 'float state' on 2026-09-21). The oracle for the vsavjx differential (see the tiddler "The Differential Oracle").
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   timeout 600 xvfb-run -a ./build/nbneo-gui --set vsav2 --rom-dir ~/ROMs --state-dir /tmp/x --script ~/dev/gouki/probes/nbneo/vsav2-boot.lua 2>&1 | grep "^h|"
local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
local SPD='/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/'
local W=vsav.view(); local WB=vsav.WORK_BASE; local P1,P2=vsav.player_base(1),vsav.player_base(2); local off=P1-WB
local ID=tonumber(os.getenv('CHARID') or '0x10')
local function tap(key,n) nb.hold(key); nb.input.commit(); nb.step(n or 3); nb.unhold(key); nb.input.commit() end
local f=0; local function step(n) nb.step(n); f=f+n end
step(600)
tap('p1 coin',5); step(30); tap('p1 coin',5); step(30)
if os.getenv('TWOP') then tap('p2 coin',5); step(30); tap('p2 coin',5); step(30) end   -- TWOP=1: P2 credited too, so P2 is a human (idle) dummy, not the CPU
say(('f%d after coins: mode %04X %04X char %02X'):format(f,nb.mem.u16(W,0x8004),nb.mem.u16(W,0x8008),nb.mem.u8(W,off+0x382)))
local poked,init_at=false,nil
for i=1,3000 do
  if not poked and i%60==0 then tap('p1 start',3); if os.getenv('TWOP') then step(2); tap('p2 start',3) end end
  if i%40==0 then tap('p1 fire 1',3); tap('p2 fire 1',3) end
  step(1)
  if not poked and nb.mem.u8(W,off+0x382)~=0 and nb.mem.u32(W,off+0x60)==0 and i>60 then nb.mem.set_u8(W,off+0x382,ID); nb.mem.set_u8(W,P2-WB+0x382,tonumber(os.getenv('P2ID') or '0x05')); poked=true; say(('f%d poked CHAR_ID=%02X (mode %04X)'):format(f,ID,nb.mem.u16(W,0x8004))) end
  if poked and not init_at and nb.mem.u32(W,off+0x60)~=0 then init_at=f; say(('f%d init: char %02X bank %04X anim %06X +60 %06X pal %08X'):format(f,nb.mem.u8(W,off+0x382),nb.mem.u16(W,off+0x18),nb.mem.u32(W,off+0x1C),nb.mem.u32(W,off+0x60),nb.mem.u32(W,off+0x3A4))) end
  if init_at and f-init_at>=420 then break end
  if i%500==0 then say(('f%d mode %04X %04X char %02X +60 %08X'):format(f,nb.mem.u16(W,0x8004),nb.mem.u16(W,0x8008),nb.mem.u8(W,off+0x382),nb.mem.u32(W,off+0x60))) end
end
say(('done f%d: char %02X st %02X %02X %02X %02X clock %02X'):format(f,nb.mem.u8(W,off+0x382),nb.mem.u8(W,off+4),nb.mem.u8(W,off+5),nb.mem.u8(W,off+6),nb.mem.u8(W,off+7),nb.mem.u8(W,0x8109)))
if init_at then nb.state.save(SPD..(os.getenv('OUT') or 'vsav2-huitzil.nbs')); say('saved') end
nb.act.fire('shell.screenshot'); nb.step(2)
nb.emu.quit(0)

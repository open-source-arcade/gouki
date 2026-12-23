-- Smoke test for a ported character on nbneo: load a fixture at the first fight frame, run a fixed
-- special sequence + a random soak, and report (a) whether the object loop ever stalls (the tell of an
-- unrelocated pointer: bp hits on the player object main stop growing) and (b) the census of object
-- types per pool (effects 0x3800 / projectiles 0x1400 / pool 0x5400) so a claimed type that never
-- spawns, or a type that spawns on the oracle but not here, is a line in the diff.
--   FIXTURE=huitzil-select.nbs SOAK=771 ./build/nbneo-gui --set vsavjx --rom-dir ~/ROMs --script probes/nbneo/huitzil-smoke.lua
-- (2026-09-20: the same script on --set vsav2 with the vsav2-huitzil fixture is the oracle side.)
local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
local SPD=os.getenv('FIXTURE_DIR') or '/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/'
assert(nb.state.load(SPD..(os.getenv('FIXTURE') or 'huitzil-select.nbs'))); nb.step(2)
local W=vsav.view()
local Driver=require'lua.lib.phase-driver'
local S={} for _,b in ipairs{'lp','mp','hp','lk','mk','hk','left','right','down','up'} do S[b]=Driver.slug(b,1) end
local OBJMAIN=tonumber(os.getenv('OBJMAIN') or '0x0222AC')   -- vsavj player object main
nb.dbg.bp_add(OBJMAIN,false,'objmain')
local frame, prevh, seen, total = 0, 0, {}, {}
local function census(pool,stride,n,tag) for k=0,n-1 do local o=pool+k*stride
  if nb.mem.u8(W,o)~=0 then local key=('%s %02X'):format(tag,nb.mem.u8(W,o+2)); seen[key]=(seen[key] or 0)+1; total[key]=(total[key] or 0)+1 end end end
local P1=vsav.player_base(1)-vsav.WORK_BASE   -- the work view is a raw pointer: offsets from 0xFF0000
local anims={}
local function step(n) for i=1,n do if STALLED then return end
  nb.step(1); frame=frame+1
  do local a=nb.mem.u32(W,P1+0x1C); if a>=0xA00000 then a=a-0xA00000 end; anims[a]=(anims[a] or 0)+1 end
  census(0xB800,0x80,32,'effect'); census(0x9400,0x100,32,'proj'); census(0xD400,0x80,32,'pool5400')
  local h=nb.dbg.bp_hits(OBJMAIN)
  if h==prevh and frame>5 then local r=nb.dbg.regs(nb.dbg.FRAME_PLAYER)
    -- a stall is the CPU spinning in one small loop across frames -- the sprite walker on a bad pointer --
    -- in the mirror (0xA00000+) or in the target's draw code (the walkers sit within 0x1000 of the draw
    -- dispatchers, vsavj 0x01AF9E..0x01BA6A). The object loop merely not running (round over, KO,
    -- transition: the main loop idles in a vblank wait, which is ALSO a small loop) is reported once.
    local DRAW_LO,DRAW_HI=tonumber(os.getenv('DRAW_LO') or '0x01A000'),tonumber(os.getenv('DRAW_HI') or '0x01C000')
    IDLE_RUN=(IDLE_PC and math.abs(r.pc-IDLE_PC)<0x100) and (IDLE_RUN or 0)+1 or 0; IDLE_PC=r.pc
    local in_walker = r.pc>=0xA00000 or (r.pc>=DRAW_LO and r.pc<DRAW_HI)
    if IDLE_RUN<3 or not in_walker then
      if not IDLE_SAID then IDLE_SAID=true; say(('object main idle at frame %d (pc=%06X): round over?'):format(frame,r.pc)) end
    else
    say(('STALL at frame %d: pc=%06X sp=%06X'):format(frame,r.pc,r.a[7]))
    say(('  a0=%06X a1=%06X a2=%06X a3=%06X a4=%06X a5=%06X a6=%06X'):format(r.a[0],r.a[1],r.a[2],r.a[3],r.a[4],r.a[5],r.a[6]))
    say(('  d0=%08X d1=%08X d2=%08X d3=%08X d4=%08X d5=%08X d6=%08X d7=%08X'):format(r.d[0],r.d[1],r.d[2],r.d[3],r.d[4],r.d[5],r.d[6],r.d[7]))
    local st={} for j=0,9 do st[#st+1]=('%08X'):format(nb.mem.u32(W,r.a[7]-vsav.WORK_BASE+4*j)) end; say('  stack: '..table.concat(st,' '))
    local o=bit.band(r.a[6],0xFFFFFF)-0xFF0000
    if o>=0x8000 and o<0x10000 then say(('  a6 object %06X: type %02X/%02X +08=%02X anim %08X blk %08X bank %04X owner %04X/%04X'):format(bit.band(r.a[6],0xFFFFFF),nb.mem.u8(W,o+2),nb.mem.u8(W,o+3),nb.mem.u8(W,o+8),nb.mem.u32(W,o+0x1C),nb.mem.u32(W,o+0x20),nb.mem.u16(W,o+0x18),nb.mem.u16(W,o+0x30),nb.mem.u16(W,o+0x32)))
      say('  object bytes: '..(function() local t={} for j=0,0x7E,2 do t[#t+1]=('%04X'):format(nb.mem.u16(W,o+j)) end return table.concat(t,' ') end)()) end
    STALLED=true; error('stall') end end
  if h~=prevh then IDLE_PC=nil; IDLE_RUN=0 end; prevh=h end end
local function report(name) local keys={} for k in pairs(seen) do keys[#keys+1]=k end; table.sort(keys)
  say(('%s (frame %d): %s'):format(name, frame, #keys>0 and table.concat((function() local t={} for _,k in ipairs(keys) do t[#t+1]=k..'x'..seen[k] end return t end)(),' ') or 'no objects')); seen={}
  local ak={} for a in pairs(anims) do ak[#ak+1]=a end; table.sort(ak)
  say(('   P1 anims: %s'):format(table.concat((function() local t={} for _,a in ipairs(ak) do t[#t+1]=('%06X'):format(a)..'x'..anims[a] end return t end)(),' '))); anims={} end
local function motion(seq,btn,name)
  for _,dirs in ipairs(seq) do for _,d in ipairs(dirs) do nb.hold(S[d]) end; nb.input.commit(); step(3); for _,d in ipairs(dirs) do nb.unhold(S[d]) end; nb.input.commit() end
  nb.hold(S[btn]); nb.input.commit(); step(2); nb.unhold(S[btn]); nb.input.commit(); step(120); report(name) end
local function body()
local QCF,QCB,DP={{'down'},{'down','right'},{'right'}},{{'down'},{'down','left'},{'left'}},{{'right'},{'down'},{'down','right'}}
motion(QCF,'lp','qcf-lp'); motion(QCF,'hp','qcf-hp'); motion(QCB,'lp','qcb-lp'); motion(QCB,'lk','qcb-lk'); motion(DP,'hp','dp-hp')
nb.hold(S.lp); nb.hold(S.hp); nb.input.commit(); step(2); nb.unhold(S.lp); nb.unhold(S.hp); nb.input.commit(); step(200); report('lp+hp (ES)')
math.randomseed(7); local B={'lp','mp','hp','lk','mk','hk','left','right','down','up'}
for i=1,tonumber(os.getenv('SOAK') or '771') do
  if i%4==1 then for _,b in ipairs(B) do nb.unhold(S[b]) end; for k=1,math.random(0,3) do nb.hold(S[B[math.random(#B)]]) end; nb.input.commit() end
  step(1) end
report('soak')
end
local ok,err=pcall(body); if not ok and not STALLED then say('ERROR '..tostring(err)); nb.emu.quit(2) end
local keys={} for k in pairs(total) do keys[#keys+1]=k end; table.sort(keys)
say('TOTAL '..table.concat((function() local t={} for _,k in ipairs(keys) do t[#t+1]=k..'x'..total[k] end return t end)(),' '))
if STALLED then nb.emu.quit(1) else say('no stall in '..frame..' frames'); nb.emu.quit(0) end

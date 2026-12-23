-- vsav-engine-census.lua -- stock vsavj: the engine mechanisms found through the Huitzil port, measured on VSAV
-- itself (see the tiddler "VSAV Engine Mechanisms Found Through the Huitzil Port"). Needs the oboro-live.nbs
-- fixture (a live Oboro-vs-Morrigan round; probes/nbneo/huitzil-select-slot.lua on vsavj with CHARID=0x18 makes one).
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   timeout 300 xvfb-run -a ./build/nbneo-gui --set vsavj --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/vsav-engine-census.lua 2>&1 | grep "^h|"
local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
local SPD='/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/'
assert(nb.state.load(SPD..'oboro-live.nbs')); nb.step(2)
local W=vsav.view(); local WB=vsav.WORK_BASE; local P1,P2=vsav.player_base(1),vsav.player_base(2)
local Driver=require'lua.lib.phase-driver'
local S={} for _,b in ipairs{'lp','mp','hp','lk','mk','hk','left','right','down','up'} do S[b]=Driver.slug(b,1) end
local pts={{0x0222AC,'player object main'},{0x054458,'projectile pool dispatcher'},{0x05E52A,'effect pool dispatcher'},{0x015030,'stepper 8-byte'},{0x01505A,'stepper 24-byte'},{0x01509C,'stepper 16-byte'},{0x015084,'loader'},{0x027F70,'player stepper'},{0x027EC8,'player loader'},{0x01BEC0,'round-start palette'},{0x01C3A4,'palette copier'},{0x01AF9E,'draw: player-object block dispatch'},{0x01B7E8,'draw: effect block dispatch'},{0x01BA6A,'draw: pool-6800 block dispatch'},{0x01ADD4,'draw-kind dispatch'},{0x0034F0,'voice stub #1'},{0x0000C0,'bus error handler'},{0x022FC0,'Status2=0A attack arm'},{0x026244,'Status1=0E intro arm'},{0x029F4A,'recogniser common'},{0x016F8E,'allocator pool 0'},{0x016FBA,'allocator pool 2'}}
for _,p in ipairs(pts) do nb.dbg.bp_add(p[1],false,p[2]) end
-- effect/projectile type census on stock
local types={},{}
local function census(pool,stride,n,dst) for k=0,n-1 do local o=pool+k*stride; if nb.mem.u8(W,o)~=0 then local t=nb.mem.u8(W,o+2); dst[t]=(dst[t] or 0)+1 end end end
local seen_types={e={},p={}}
local function step(n) for i=1,n do nb.step(1); census(0xB800,0x80,32,seen_types.e); census(0x9400,0x100,32,seen_types.p) end end
step(30)
local QCF={{'down'},{'down','right'},{'right'}}
for _,dirs in ipairs(QCF) do for _,d in ipairs(dirs) do nb.hold(S[d]) end; nb.input.commit(); step(3); for _,d in ipairs(dirs) do nb.unhold(S[d]) end; nb.input.commit() end
nb.hold(S.hp); nb.input.commit(); step(2); nb.unhold(S.hp); nb.input.commit(); step(90)
nb.hold(S.lp); nb.input.commit(); step(2); nb.unhold(S.lp); nb.input.commit(); step(30)
say('stock vsavj (Oboro vs Morrigan), 30 idle + QCF+HP + 90 + LP + 30 = 161 frames:')
for _,p in ipairs(pts) do say(('  %-38s %06X  hits %d'):format(p[2],p[1],nb.dbg.bp_hits(p[1]))) end
local function keys(t) local o={} for k,v in pairs(t) do o[#o+1]=('%02X'):format(k) end table.sort(o) return table.concat(o,' ') end
say('  effect pool types seen: '..keys(seen_types.e)); say('  projectile pool types seen: '..keys(seen_types.p))
say(('  P1 +0x18 bank %04X (table 0x0282D4[0x18]); P1 +0x3A4 palette src %08X +0x3A8 dst %08X'):format(nb.mem.u16(W,P1-WB+0x18),nb.mem.u32(W,P1-WB+0x3A4),nb.mem.u32(W,P1-WB+0x3A8)))
say(('  exception word 0xFF0000 = %04X, saved sp 0xFF0054 = %08X (untouched in a clean run)'):format(nb.mem.u16(W,0),nb.mem.u32(W,0x54)))
nb.emu.quit(0)

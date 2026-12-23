-- huitzil-css-select.lua -- the real, credited character select on vsavjx: power-on, two coins, start, then a BFS of the
-- CSS cursor graph (player+0x03 moves through a neighbour table, not a grid; one saved state per node), jump to
-- Bishamon (TARGET=8), hold Start and confirm -> slot 0x18 = Huitzil, via the CSS hook in the port config. Saves
-- huitzil-css.nbs in the scratchpad when it worked. Run inside nbneo-rr under xvfb-run -a with --set vsavjx.
local vsav=require'lua.lib.vsav'
local SPD='/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/'
local W=vsav.view(); local WB=vsav.WORK_BASE; local P1=vsav.player_base(1); local off=P1-WB
local function tap(key,n) nb.hold(key); nb.input.commit(); nb.step(n or 3); nb.unhold(key); nb.input.commit() end
local frame=0; local function step(n) nb.step(n); frame=frame+n end
step(600); tap('p1 coin',5); step(30); tap('p1 coin',5); step(30); tap('p1 start',3); step(120)
local function cur() return nb.mem.u8(W,off+3) end
say(('f%d CSS: cursor char %02X'):format(frame,cur()))
local INPUTS={'p1 right','p1 left','p1 down','p1 up'}
local blobs={[cur()]=nb.state.save_blob()}; local graph={}; local queue={cur()}
local TARGET=tonumber(os.getenv('TARGET') or '8')
while #queue>0 and not blobs[TARGET] do
  local n=table.remove(queue,1); if not graph[n] then graph[n]={}
    for _,d in ipairs(INPUTS) do nb.state.load_blob(blobs[n]); tap(d,3); nb.step(8); local m=cur(); graph[n][d]=m
      if not blobs[m] then blobs[m]=nb.state.save_blob(); queue[#queue+1]=m end end end
end
local ks={} for n,e in pairs(graph) do local parts={} for _,d in ipairs(INPUTS) do parts[#parts+1]=d:sub(4,4)..('%02X'):format(e[d]) end; ks[#ks+1]=('%02X:%s'):format(n,table.concat(parts,' ')) end; table.sort(ks); say('graph '..table.concat(ks,' | '))
if not blobs[TARGET] then say('target not reachable'); nb.emu.quit(0); return end
nb.state.load_blob(blobs[TARGET]); say(('at cursor %02X'):format(cur()))
nb.hold('p1 start'); nb.input.commit(); nb.step(3); tap('p1 fire 1',4); nb.step(10); nb.unhold('p1 start'); nb.input.commit()
say(('confirm with Start held: CHAR_ID %02X'):format(nb.mem.u8(W,off+0x382)))
for i=1,12 do tap('p1 fire 1',3); nb.step(40) end
nb.step(400)
say(('char %02X mode %04X %04X anim %08X bank %04X'):format(nb.mem.u8(W,off+0x382),nb.mem.u16(W,0x8004),nb.mem.u16(W,0x8008),nb.mem.u32(W,off+0x1C),nb.mem.u16(W,off+0x18)))
if nb.mem.u8(W,off+0x382)==0x18 then nb.state.save(SPD..'huitzil-css.nbs'); say('saved huitzil-css.nbs') end
nb.act.fire('shell.screenshot'); nb.step(2)
nb.emu.quit(0)

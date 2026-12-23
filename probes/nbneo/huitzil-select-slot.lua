-- huitzil-select-slot.lua -- select a character slot by ONE poke of CHAR_ID
-- between the CSS's write (frame ~34 after RETURN_TO_CSS) and round-start
-- init's read (frame ~419), driving the select with LP taps. On stock vsavj
-- 0x18 selects Oboro (his own rows, a fight); 0x12 is folded back to 0x02.
-- On vsavjx built by tools/build-port.py (rows, thunks, data
-- relocations, bank word, palette row) the fight runs as Huitzil, in his
-- own art and colours [MEASURED 2026-09-20]. The pre-fight stall that this
-- header used to describe was the sprite walker on unrelocated animation
-- pointers. PROBE_SAVE=<path> saves the state at fight start. Run inside nbneo-rr
-- (nbneo-rr's 2026-10-04 library reorganisation moved lua.lib.* to lua.game/lua.run; fixed 2026-10-05):
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   CHARID=0x18 timeout 300 xvfb-run -a ./build/nbneo-gui --set vsavjx --rom-dir ~/ROMs \
--     --script ~/dev/gouki/probes/nbneo/huitzil-select-slot.lua 2>&1 | grep '^h|'
--
-- The row patches were a file build-port.py once wrote (removed 2026-10-04,
-- nothing read it); they are applied to the vsavjx.zip program files at
-- (addr & 0x7FFFF) ^ 1 (on-disk word swap).
-- Select slot 0x18 by poking CHAR_ID once, after the CSS writes it and before round-start init reads it.
local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.game.vsav'
local ID = tonumber(os.getenv('CHARID') or '0x18')
assert(nb.state.load('fixtures/vsavj/vsavj_p1_morrigan.nbs')); nb.step(2)
local W=vsav.view(); local P1=vsav.player_base(1); local off=P1-vsav.WORK_BASE
local Driver=require'lua.run.phase-driver'; local lp1,lp2=Driver.slug('lp',1),Driver.slug('lp',2)
nb.mem.set_u8(W, 0x8005, 0x0C)
local seen_css, poked, init_at = false, false, nil
for f=1,1400 do
  if seen_css and f%40==0 then nb.hold(lp1); nb.hold(lp2); nb.input.commit() elseif f%40==3 then nb.unhold(lp1); nb.unhold(lp2); nb.input.commit() end
  nb.step(1)
  local mode=nb.mem.u16(W,0x8004)
  if mode~=4 then seen_css=true end
  -- once the CSS has written the cursor's id (it becomes non-zero after the reset to CSS), poke ours ONCE
  if seen_css and not poked and nb.mem.u8(W,off+0x382)~=0 and nb.mem.u32(W,off+0x60)==0 then nb.mem.set_u8(W, off+0x382, ID); poked=true; say(('f%d poked CHAR_ID=%02X'):format(f,ID)) end
  if poked and not init_at and nb.mem.u32(W,off+0x60)~=0 then init_at=f; say(('f%d init: char %02X bank %04X anim %06X +60 %06X +64 %06X +8C %06X'):format(f, nb.mem.u8(W,off+0x382), nb.mem.u16(W,off+0x18), nb.mem.u32(W,off+0x1C), nb.mem.u32(W,off+0x60), nb.mem.u32(W,off+0x64), nb.mem.u32(W,off+0x8C))) end
  if init_at and (f-init_at)%60==0 and f-init_at<=360 then say(('f%d +%d char %02X anim %06X x %d hp %d mode %04X'):format(f, f-init_at, nb.mem.u8(W,off+0x382), nb.mem.u32(W,off+0x1C), vsav.field(W,P1,'x_pos') or -1, nb.mem.u16(W,off+0x50), mode)) end
  if init_at and f-init_at>360 then break end
end
if init_at and os.getenv('PROBE_SAVE') then nb.state.save(os.getenv('PROBE_SAVE')); say('saved '..os.getenv('PROBE_SAVE')) end
say(('done: poked=%s init_at=%s mode %04X %04X'):format(tostring(poked), tostring(init_at), nb.mem.u16(W,0x8004), nb.mem.u16(W,0x8008)))
nb.emu.quit(0)

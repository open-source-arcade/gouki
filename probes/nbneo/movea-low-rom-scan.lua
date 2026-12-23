-- movea-low-rom-scan.lua -- every `movea.l #<$80..$FFF>, An` in a game's
-- opcode view: the idiom MvC's boot uses to reach its debug block at $C0
-- through an address register, which no absolute-EA search can see. Run for
-- any set nbneo carries:
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   for s in mvsc vsavj; do timeout 120 xvfb-run -a ./build/nbneo-gui --set $s \
--       --rom-dir ~/ROMs --script ~/dev/gouki/probes/nbneo/movea-low-rom-scan.lua 2>&1 | grep '^s|'; done
local E=io.stderr; local function say(s) E:write('s| '..s..'\n'); E:flush() end
local set=nb.macro.state().set
local op = nb.mem.view('prog_opcode','uint8_t*')
local function w(a) return nb.mem.u16(op, a) end
-- movea.l #imm32, An  = 0x2?7C : 0010 rrr 001 111 100 -> 0x207C | (r<<9), imm < 0x1000 (low ROM)
local hits={}
for a=0,0x100000-6,2 do
  local v=w(a)
  if bit.band(v,0xF1FF)==0x207C then
    local hi,lo=w(a+2),w(a+4)
    if hi==0 and lo<0x1000 and lo>=0x80 then
      local r=bit.band(bit.rshift(v,9),7)
      local nxt=w(a+6)
      hits[#hits+1]=('%06X movea.l #$%04X,A%d ; next %04X %04X'):format(a,lo,r,nxt,w(a+8))
    end
  end
end
say(('%s: movea.l #<$80..$FFF>,An sites in the opcode view: %d'):format(set,#hits))
for _,h in ipairs(hits) do say('  '..h) end
say('DONE'); nb.emu.quit(0)

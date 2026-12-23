-- debug-block-mvsc.lua -- MvC's debug master block at ROM $C0: the data, the
-- blog's absolute-form search (which finds nothing), and the boot copy loop
-- that reads it through A0. Run inside nbneo-rr:
--
--   cd ~/dev/anita/nbneo-rr && unset DISPLAY I3SOCK SWAYSOCK
--   timeout 120 xvfb-run -a ./build/nbneo-gui --set mvsc --rom-dir ~/ROMs \
--       --script ~/dev/gouki/probes/nbneo/debug-block-mvsc.lua 2>&1 | grep '^m|'
--
-- [attribution-external] the claim under test is morphus56k.com/blog
-- "cps2-secret-test-menu" (mirror: ~/dev/anita/reference/morphus56k): master
-- flag at $C0 bit 15, per-feature flags $C4..$CF, read by a cluster at
-- $000EB2-$000F2E, static search for absolute forms finds nothing.
local E = io.stderr; local function say(s) E:write('m| ' .. s .. '\n'); E:flush() end
local set = nb.macro.state().set
local data = nb.mem.view('prog_data', 'uint8_t*')
local op   = nb.mem.view('prog_opcode', 'uint8_t*')
local function d16(a) return nb.mem.u16(data, a) end
local function o16(a) return nb.mem.u16(op, a) end
say(('set %s; data view %d bytes; opcode view 1 MB'):format(set, select(2, nb.mem.view('prog_data', 'uint8_t*'))))
local t = {} for a = 0xC0, 0xCE, 2 do t[#t + 1] = ('%04X'):format(d16(a)) end
say('ROM $C0..$CF (data view): ' .. table.concat(t, ' '))
-- the blog's search: absolute-short / absolute-long references to $C0..$CF
local forms = { [0x4A78] = 'tst.w', [0x3038] = 'move.w', [0x1038] = 'move.b', [0x0838] = 'btst', [0x4A79] = 'tst.w.l' }
local hits = {}
for a = 0, 0x100000 - 6, 2 do
  local v = o16(a)
  if forms[v] then
    local x = o16(a + 2)
    if v == 0x4A79 then if x == 0 and o16(a + 4) >= 0xC0 and o16(a + 4) <= 0xCF then hits[#hits + 1] = ('%06X'):format(a) end
    elseif x >= 0xC0 and x <= 0xCF then hits[#hits + 1] = ('%06X'):format(a) end
  end
end
say(('absolute-EA references to $C0..$CF in the opcode view: %d %s'):format(#hits, table.concat(hits, ' ')))
-- the boot copy loop, walked from an instruction boundary
local a = 0x000EA4
while a < 0x000F40 do local txt, len = nb.dbg.disasm(a); say(('%06X  %s'):format(a, tostring(txt))); a = a + (len or 2) end
say('DONE'); nb.emu.quit(0)

local E=io.stderr; local function say(s) E:write('h| '..s..'\n'); E:flush() end
local vsav=require'lua.lib.vsav'
assert(nb.state.load('/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/huitzil-code.nbs'))
local W=vsav.view(); local P1=vsav.player_base(1); local off=P1-vsav.WORK_BASE
local Driver=require'lua.lib.phase-driver'
local function press(name,frames) local k=Driver.slug(name,1); nb.hold(k); nb.input.commit(); for i=1,frames do nb.step(1) end; nb.unhold(k); nb.input.commit() end
local function where(a) if a>=0xA00000 then return 'MIRROR' elseif a>=0x100000 then return 'vsavj' else return '?' end end
local function rep(tag) local a=nb.mem.u32(W,off+0x1C); say(('%-12s anim %06X (%s) st2 %02X sub %02X mv %02X x %d hp %d'):format(tag,a,where(a),vsav.field(W,P1,'st2') or -1, vsav.field(W,P1,'substate') or -1, nb.mem.u8(W,off+0x106), vsav.field(W,P1,'x_pos') or -1, nb.mem.u16(W,off+0x50))) end
rep('idle')
press('lp',4); for i=1,6 do nb.step(1) end; rep('after LP')
for i=1,40 do nb.step(1) end; rep('settle')
press('hp',4); for i=1,10 do nb.step(1) end; rep('after HP')
for i=1,60 do nb.step(1) end; rep('settle')
-- a special attempt: QCF+P (down, down-right, right + LP) -- Huitzil's recognisers are his own via the mirror block
local k=function(n) return Driver.slug(n,1) end
nb.hold(k('down')); nb.input.commit(); nb.step(3); nb.hold(k('right')); nb.input.commit(); nb.step(3); nb.unhold(k('down')); nb.input.commit(); nb.step(3); nb.hold(k('lp')); nb.input.commit(); nb.step(4); nb.unhold(k('right')); nb.unhold(k('lp')); nb.input.commit()
for i=1,12 do nb.step(1) end; rep('after QCF+LP')
for i=1,90 do nb.step(1) end; rep('settle')
say(('mode %04X %04X'):format(nb.mem.u16(W,0x8004), nb.mem.u16(W,0x8008)))
nb.state.save('/tmp/claude-1000/-home-nbee-dev-anita-fbneo-rr/0bd3d217-a67c-4998-b789-574a864ce200/scratchpad/huitzil-code2.nbs')
nb.emu.quit(0)

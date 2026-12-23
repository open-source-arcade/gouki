-- spell-swallow-window.lua -- a LIVE-LOOP CHUNK (probes/nbneo/live.sh run <this>): Anakaris's Spell of Turning IN
-- swallow window against Morrigan's LP Soul Fist. Both standing (Anakaris's knockdown fixture, stood up + 50 frames,
-- normal speed), gap 170; Morrigan 236+LP, Anakaris 214+LK D frames after her button; swallowed = +0xA6 != 0xFF.
-- Every delay branches from ONE blob taken 10 frames before her input.
-- the edges, one frame each side (iteration 3; iteration 1 swept 16..40 step 1, iteration 2 40..120 step 4)
local DS = {26, 27, 28, 29, 43, 44, 45, 46, 47, 48}
return function(ctx)
  local vsav, NS = ctx.vsav, ctx.NS
  ctx.blob('fixtures/vsavj/vsavj_kd_anakaris_down.nbs')
  local B1 = vsav.player_base(1)
  for _ = 1, 300 do NS.step({}); local o, r = pcall(ctx.Phase.role, vsav.observe(vsav.view(), B1)); if o and r ~= 'downed' then break end end
  for _ = 1, 50 do NS.step({}) end
  local start = nb.state.save_blob()                       -- branch point: both standing, 10 frames before her input
  local tr1, tr2 = ctx.Tour.new(1), ctx.Tour.new(2)
  local function motion(tr, d, b) local s = {} for i = 1, #d do local k = tr:sticks(d:sub(i, i)); s[#s+1] = k; s[#s+1] = k end
    local k = {} for _, v in ipairs(s[#s]) do k[#k+1] = v end; k[#k+1] = tr.S[b]; s[#s] = k; return s end
  local row = {}
  for _, D in ipairs(DS) do
    nb.state.load_blob(start)
    local P2go, P1go = 10, 10 + D
    local plan = {}
    local function add(s, last) for i, k in ipairs(s) do local f = last - #s + i; plan[f] = plan[f] or {}; for _, v in ipairs(k) do table.insert(plan[f], v) end end end
    add(motion(tr2, '236', 'lp'), P2go); add(motion(tr1, '214', 'lk'), P1go)
    for f = 1, P1go + 40 do NS.step(plan[f] or {}) end
    row[#row + 1] = ('%d:%s'):format(D, nb.mem.u8(vsav.view(), B1 - vsav.WORK_BASE + 0xA6) ~= 0xFF and 'Y' or '.')
  end
  ctx.say('swallowed by delay D: %s', table.concat(row, ' '))
end

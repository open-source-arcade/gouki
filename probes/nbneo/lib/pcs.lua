-- lib/pcs.lua -- the NAMED PC registry: every instruction address the observe layer hooks, by name, with what it
-- does and where gouki established it. One owner, so a probe, a stream and a tour cannot drift apart on an address.
--
--   local PCS = dofile(DIR .. '/lib/pcs.lua')
--   PCS.by_name.collision.pc        -- 0x0182D8
--   PCS.group('free')               -- { free_stand, free_crouch, free_other }
--
-- Every row was checked against the wiki tiddler it cites (2026-10-06). `ev` is that tiddler's own evidence level for
-- the address -- SOURCE means gouki holds the address from an upstream note and has not hooked it itself.
-- The registers named in `who` are the ones the instruction addresses the player through; observe.lua records which
-- player struct each of a6 and a1 points at, so a stream says WHOSE write it was without trusting this column.
local M = {}

M.LIST = {
  { name = 'tick', pc = 0x008E0C, group = 'clock', ev = 'MEASURED',
    what = 'MainGameLoop top: one game tick (the observe clock)',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (clock)' },
  { name = 'collision', pc = 0x0182D8, group = 'contact', ev = 'MEASURED', who = 'a1 defender',
    what = 'the collision registers a hit or guard: writes the defender +0x04 = 0x02020000',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (timeline, tick -1)' },
  { name = 'hit_count', pc = 0x01841C, group = 'contact', ev = 'ROM', who = 'a1 defender',
    what = 'addq.b #1,$144(a1): the NOT-guarded branch counts the hit (+0x144)',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (+0x144 writers)' },
  { name = 'hitstop_attacker', pc = 0x0188FE, group = 'hitstop', ev = 'ROM',
    what = 'writes the attacker +0x5C from the hitstop table 0x0195A2',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (hitstop row)' },
  { name = 'hitstop_defender', pc = 0x018902, group = 'hitstop', ev = 'ROM',
    what = 'writes the defender +0x5C from the hitstop table 0x0195A2',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (hitstop row)' },
  { name = 'reaction', pc = 0x02383C, group = 'reaction', ev = 'MEASURED', who = 'a6 defender',
    what = 'the defender reaction, cmpi.b #$FF,+0x54, the tick after the collision. MEASURED 2026-10-06 (observe run, '
        .. '407 rows): it ran on all 286 hit legs and on 0 of 362 guarded legs -- the guard path reaches 0x02393A '
        .. 'some other way',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (in order, when an attack connects)' },
  { name = 'guard_init', pc = 0x02393A, group = 'reaction', ev = 'MEASURED', who = 'a6 defender',
    what = 'the guard branch: writes +0x140 = 0x12 (then 0x02395A writes 0x02 on the ground)',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (+0x54 / +0x140)' },
  { name = 'free_stand', pc = 0x026D54, group = 'free', ev = 'MEASURED', who = 'a6 player',
    what = 'returns a player to +0x05 = 0 (standing; the tick before the free tick on 143 standing legs)',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (free row); upstream K11' },
  { name = 'free_crouch', pc = 0x026D72, group = 'free', ev = 'MEASURED', who = 'a6 player',
    what = 'returns a player to +0x05 = 0 (crouching; 90 crouching legs)',
    tid = 'VSAV Frame Data -- Measured at Normal Speed (free row); upstream K11' },
  { name = 'free_other', pc = 0x026D8A, group = 'free', ev = 'SOURCE', who = 'a6 player',
    what = 'the third of the three instructions upstream K11 names as returning +0x05 to 0 (never seen on a normal)',
    tid = 'Upstream VSAV training RE notes, cross-referenced against gouki (K11)' },
  { name = 'getup_handoff', pc = 0x027D52, group = 'knockdown', ev = 'SOURCE', who = 'a6 player',
    what = 'Enter_Downed_State: sets MOVE_SUBSTATE (+0x140) = 10',
    tid = 'phobos docs: handoff wakeup visualizer' },
  { name = 'pursuit_accept', pc = 0x027B32, group = 'knockdown', ev = 'ROM', who = 'a6 attacker',
    what = 'move.b #$FF,$18A(a6): a pursuit is accepted, after all nine conditions pass',
    tid = 'Knockdown: what each player can do' },
}

M.by_name, M.by_pc = {}, {}
for _, r in ipairs(M.LIST) do
  assert(not M.by_name[r.name], 'pcs: duplicate name ' .. r.name)
  assert(not M.by_pc[r.pc], ('pcs: duplicate pc 0x%06X'):format(r.pc))
  assert(r.pc % 2 == 0, ('pcs: odd pc 0x%06X'):format(r.pc))
  M.by_name[r.name], M.by_pc[r.pc] = r, r
end

-- the rows of one group, in registry order
function M.group(g)
  local out = {}
  for _, r in ipairs(M.LIST) do if r.group == g then out[#out + 1] = r end end
  return out
end

-- every hookable row (not the clock), in registry order
function M.events()
  local out = {}
  for _, r in ipairs(M.LIST) do if r.group ~= 'clock' then out[#out + 1] = r end end
  return out
end

return M

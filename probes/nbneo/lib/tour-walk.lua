-- lib/tour-walk.lua -- the WALKER for a generated measurement tour (tools/gen_tour.py writes the tour; this plays it).
--
--   local Walk = dofile(DIR .. '/lib/tour-walk.lua')
--   run = function(t) return Walk.walk(t, TOUR) end       -- TOUR = { scenario =, legs =, stops = }
--
-- WHAT IT DOES. It replays the scenario's legs with lib/legs.lua -- the same inputs on the same frames as the observe
-- run the tour was generated from -- recording them with lib/observe.lua into a scratch stream, and after every frame
-- it asks whether the next STOP has been reached. A stop is reached when its MARK (below) is known live; the walker
-- then ASSERTS the live tick equals the tick embedded at generation, says the claim, puts the stop's named fields on
-- the Tours panel (live value beside the embedded DB value), for an instruction stop the registers captured AT the
-- instruction (inside the exec hook, so exact) and its disassembly (nb.dbg.disasm reads the opcode view), and the
-- stop's FACT recomputed from live ticks beside the DB value. Then it waits for Next.
--
-- HEADLESS IT IS A GATE. `nb.tour.wait_next` returns at once when nobody watches, so the same walk run from
-- probes/nbneo/tour-gate.lua reaches every stop and fails on the first live value that differs from the embedded one.
--
-- MARKS (per leg; each is the game byte the frame-data definitions use -- cps2/observe/facts.py):
--   press         first tick whose press word +0x126 has a button bit (0x7700)        = R
--   anim          first tick with +0x06 == 0x0A (the normal's state; anim +0x1C set)  = S
--   first_active  first tick at or after R with a non-zero attack id (anim +0x0A)    = A1
--   last_active   the last tick of that contiguous non-zero span
--   free_p1       first tick after S with P1 +0x05 == +0x06 == 0                       = F
--   contact       first tick with P2 +0x05 == 2                                        = C
--   hitstop       first tick at or after C where P1's +0x5C rises (the final contact here: one hit)
--   free_p2       first tick after C with P2 free                                      = F2
--   exec          the tick a registered PC ran in (stop.pc), for the player stop.reg (a6 | a1) points at
--
-- STOP FIELDS (designed for the Demitri close 5HP tour, not for generality -- nbneo-rr asked for that shape first):
--   name, leg, mark, tick, says, why, show = { 'p1.press', ... }, pc / reg / player (exec stops),
--   fact = { name =, db =, unit = 'tick', terms = { {coef, 'leg.mark' | number | {mark =, path =}}, ... } }
--          (an exec mark is named 'leg.<pc>.<player>', e.g. 'hit.free_stand.2')
--        | { name =, db =, unit = 'tick', read = { mark = 'leg.mark', path = 'p2.hitstop' } }
--   db = { [path] = value } -- the DB's value for a shown field, when the DB holds one
local function here()
  local src = debug.getinfo(1, 'S').source
  return (src:sub(1, 1) == '@') and src:sub(2):match('^(.*)/[^/]*$') or '.'
end
local LIB = here()
local Obs = dofile(LIB .. '/observe.lua')
local Legs = dofile(LIB .. '/legs.lua')

local M = {}

local function in_program() return nb.tour and nb.tour._program ~= nil end
local function try(f, ...) if f then local ok, a, b = pcall(f, ...); if ok then return a, b end end end

local function path_get(row, path)
  local v = row
  for part in path:gmatch('[^.]+') do
    if type(v) ~= 'table' then return nil end
    v = v[part]
  end
  return v
end

local HEX = { state = '0x%08X', press = '0x%04X', held = '0x%04X', anim = '0x%06X', aid = '0x%02X', hurt = '0x%02X',
              hit_type = '0x%02X', r140 = '0x%02X', status2 = '0x%02X' }
local function fmt(v, path)
  if type(v) == 'number' then
    local f = path and HEX[path:match('([%w_]+)$')]
    if f and v >= 0 then return f:format(v) end
    if v >= 0x10000 then return ('0x%06X'):format(v) end
    return tostring(v)
  end
  return tostring(v)
end

-- the live value of every mark this leg can know so far
local function marks(rows, execs)
  local m = {}
  for k, r in ipairs(rows) do
    local p1, p2 = r.p1, r.p2
    if not m.press and bit.band(p1.press, 0x7700) ~= 0 then m.press = k end
    if not m.anim and Legs.sub(p1.state) == 0x0A then m.anim = k end
    local aid = (type(p1.aid) == 'number') and p1.aid or 0
    if m.press and k >= m.press and not m.first_active and aid ~= 0 then m.first_active = k end
    if m.first_active and not m.last_active and k > m.first_active and aid == 0 then m.last_active = k - 1 end
    if m.anim and k > m.anim and not m.free_p1 and Legs.free(p1.state) then m.free_p1 = k end
    if not m.contact and Legs.st1(p2.state) == 2 then m.contact = k end
    if m.contact and k >= m.contact and not m.hitstop then
      local prev = (k > 1) and rows[k - 1].p1.hitstop or 0
      if p1.hitstop > prev then m.hitstop = k end
    end
    if m.contact and k > m.contact and not m.free_p2 and Legs.free(p2.state) then m.free_p2 = k end
  end
  m.exec = function(pc, reg, player)
    for _, e in ipairs(execs) do
      if e.ev.pc == pc and (player == nil or e.ev[reg or 'a6'] == player) then return e.ev.k, e end
    end
  end
  return m
end

local function stop_tick(stop, m)
  if stop.mark == 'exec' then return m.exec(stop.pc, stop.reg, stop.player) end
  return m[stop.mark]
end

local function fact_value(f, live)
  if f.terms then
    local v = 0
    for _, term in ipairs(f.terms) do
      local x = term[2]
      if type(x) == 'string' then x = live[x]
      elseif type(x) == 'table' then        -- { mark = 'leg.mark', path = 'p2.hitstop' }: a field AT a mark's tick
        local k = live[x.mark]
        x = k and path_get(live.rows[x.mark:match('^([^.]+)')][k], x.path) or nil
      end
      if x == nil then return nil, 'term ' .. tostring(term[2]) .. ' not reached' end
      v = v + term[1] * x
    end
    return v
  end
  local k = live[f.read.mark]
  if not k then return nil, 'mark ' .. f.read.mark .. ' not reached' end
  return path_get(live.rows[f.read.mark:match('^([^.]+)')][k], f.read.path)
end

function M.walk(t, tour)
  -- WATCHED: frame-exact. nb.wait(1) yields to a shell that advances the machine against WALL-CLOCK time, so one wait can
  -- span more than one emulated frame when the shell catches up -- measured 2026-10-06 in the user's GUI pass: 46 ticks
  -- over 40 waits at normal speed (0xFF8116 read 0 on every tick), so inputs and the referee's frame count drifted.
  -- nb.shell.advance(1) runs exactly one drawn frame with the shell paused and says how many ran; anything but 1 fails.
  -- HEADLESS: nb.step(1), not wall-clock paced.
  local advance
  if in_program() then
    advance = function()
      -- a fixture load (nb.state.load) or the tour engine can set the shell running again; pause before every frame
      if not nb.shell.paused() then
        t.unpaused = (t.unpaused or 0) + 1      -- something set the shell running since the last frame (a load?)
        if not nb.shell.pause() then error('nb.shell.pause() did not pause the emulator') end
      end
      local frames = nb.shell.advance(1)
      if frames ~= 1 then error(('nb.shell.advance(1) ran %s frame(s), not 1'):format(tostring(frames))) end
    end
  else
    advance = function() nb.step(1) end
  end
  t.report, t.failed, t.reached = {}, nil, 0
  local live = { rows = {} }           -- 'leg.mark' -> tick; rows[leg] = that leg's tick records
  local function log(s)
    t.report[#t.report + 1] = s
    io.stderr:write('tour| ' .. s .. '\n'); io.stderr:flush()
  end
  if in_program() and tour.run_line and nb.tour.source_line then
    local got = nb.tour.source_line()
    if got ~= 0 and got ~= tour.run_line then
      return false, ('the Tours panel highlights line %d; this tour\'s run begins at line %d'):format(got, tour.run_line)
    end
    log(('source line: panel %d, run %d'):format(got, tour.run_line))
  end
  local sc = tour.scenario
  local pcs = { 'free_stand', 'free_crouch', 'free_other' }
  local seen = { free_stand = true, free_crouch = true, free_other = true }
  for _, s in ipairs(tour.stops) do if s.pc and not seen[s.pc] then seen[s.pc] = true; pcs[#pcs + 1] = s.pc end end
  local path = os.getenv('TOUR_STREAM') or os.tmpname()
  local rec = Obs.open({ path = path, run = tour.name, expect_speed = 0, pcs = pcs, expect = { 'free' },
                         fixture = ('fixtures/vsavj/vsavj_p1_%s.nbs'):format(sc.slug) })
  rec:header({ scenario = sc, driver = 'probes/nbneo/lib/tour-walk.lua' })
  for _, leg in ipairs(tour.legs) do
    local stops = {}
    for _, s in ipairs(tour.stops) do if s.leg == leg then stops[#stops + 1] = s end end
    local execs = {}
    rec.on_exec = function(name, ev, r)
      local regs
      if r then regs = { a6 = r.a[6], a1 = r.a[1], d0 = r.d[0], d1 = r.d[1], pc = r.pc } end
      execs[#execs + 1] = { ev = ev, regs = regs }
    end
    local nexti = 1
    local function present(stop, tick, ex)
      local rows = rec.rows
      -- a snapshot stop shows its own tick's record; an instruction stop shows the machine NOW, at the end of the
      -- frame the instruction ran in -- what the next snapshot (tick + 1) will read, i.e. the instruction's effect
      local row = ex and { p1 = Obs.player(1), p2 = Obs.player(2) } or rows[tick]
      local when = ex and ('after tick %d (= snapshot %d)'):format(tick, tick + 1) or ('snapshot %d'):format(tick)
      -- {paused = true}: the stop really holds a still machine (and raises if it did not). Without it nb.tour.step
      -- resumes the shell, by design: tasks pump only on EMULATED frames, so the verbs cannot keep a pause through Next
      -- (nbneo-rr d9b3b37). The advance above re-pauses before every frame either way.
      if in_program() then try(nb.tour.step, stop.name, stop.says, { paused = true }) end
      try(nb.tour.say, stop.name, stop.says)
      log(('STOP %s [%s tick %d] %s'):format(stop.name, leg, tick, stop.says))
      -- nbneo-rr's stale-picture detector (2026-10-06): does the hitbox painter's picture belong to the machine's state?
      -- 'same' | 'other' | 'unknown', or 'painter-never-ran'; refused = draws it declined as stale. Asked by the user's
      -- pass ("on loadstates hitboxes may have drawn on the last frame").
      do
        -- counters live on the painter's own table (nbneo-rr 0f62dec): paints, seen_other, refused_stale, last_picture
        local st = nb.tour and (((nb.tour._overlays or {}).hitboxes or {}).stats)
        local pic = st and st.last_picture or 'painter-never-ran'
        try(nb.tour.track, 'picture', pic)
        try(nb.tour.track, 'refused', st and st.refused_stale or -1)
        log(('  overlay: picture=%s paints=%s seen_other=%s refused_stale=%s unpaused_before_advance=%d'):format(
          tostring(pic), tostring(st and st.paints), tostring(st and st.seen_other), tostring(st and st.refused_stale),
          t.unpaused or 0))
        -- the falsifiable claim: every picture/state mismatch the painter saw, it refused (never "refused > 0": the
        -- mismatch lasts one frame after a load, and a gate that demands the bug exist must be deleted by its fixer)
        if st and st.seen_other ~= st.refused_stale then
          t.failed = t.failed or ('hitbox painter drew on a picture of another state: seen_other %s, refused %s at %s')
            :format(tostring(st.seen_other), tostring(st.refused_stale), stop.name)
        end
        if in_program() and tour.overlay == 'hitboxes' and not st then
          t.failed = t.failed or ('the hitbox overlay never loaded (no painter stats) at ' .. stop.name)
        end
      end
      for _, p in ipairs(stop.show or {}) do
        local v = row and path_get(row, p)
        local db = stop.db and stop.db[p]
        local line = ('live %s%s  [%s]'):format(fmt(v, p), db ~= nil and ('  |  DB %s'):format(fmt(db, p)) or '', when)
        try(nb.tour.track, p, line)
        log(('  %s = %s'):format(p, line))
        if db ~= nil and v ~= db then
          t.failed = t.failed or ('%s: %s live %s, DB %s'):format(stop.name, p, fmt(v, p), fmt(db, p))
        end
      end
      if ex then
        local who = { [0] = 'neither', 'P1', 'P2' }
        local dis = try(nb.dbg.disasm, ex.ev.addr) or '(no disassembler)'
        local line = ('0x%06X  %s   a6=%s a1=%s d0=%s d1=%s insn+%s'):format(ex.ev.addr, dis, who[ex.ev.a6 or 0],
          who[ex.ev.a1 or 0], fmt(ex.ev.d0), fmt(ex.ev.d1), fmt(ex.ev.insn))
        try(nb.tour.track, 'instruction', line)
        log('  ' .. line)
      end
      if stop.fact then
        local v, why = fact_value(stop.fact, live)
        local line = ('%s = live %s  |  DB %s  (%s)'):format(stop.fact.name, fmt(v), fmt(stop.fact.db), stop.fact.unit)
        try(nb.tour.track, stop.fact.name, line)
        log('  ' .. line .. (why and (' -- ' .. why) or ''))
        if v ~= stop.fact.db then t.failed = t.failed or ('%s: %s live %s, DB %s'):format(stop.name, stop.fact.name, fmt(v), fmt(stop.fact.db)) end
      end
      if stop.why then log('  why: ' .. stop.why) end
      t.reached = t.reached + 1
      if in_program() then try(nb.tour.stop, stop.says) else
        local waited = nb.tour and nb.tour.wait_next and nb.tour.wait_next(stop.name) or false
        if waited then t.failed = t.failed or 'wait_next waited in a headless gate' end
      end
    end
    local function after_frame()
      local m = marks(rec.rows, execs)
      while stops[nexti] do
        local stop = stops[nexti]
        local tick, ex = stop_tick(stop, m)
        if not tick then return end
        live[leg .. '.' .. (stop.mark == 'exec' and (stop.pc .. '.' .. (stop.player or '')) or stop.mark)] = tick
        for k, v in pairs(m) do if type(v) == 'number' then live[leg .. '.' .. k] = v end end
        live.rows[leg] = rec.rows
        if tick ~= stop.tick then
          t.failed = t.failed or ('%s: reached at %s tick %d, the recorded run had tick %d'):format(stop.name, leg, tick, stop.tick)
        end
        present(stop, tick, ex)
        nexti = nexti + 1
      end
    end
    local spec = (leg == 'air') and Legs.air_spec(sc) or Legs.ground_spec(sc, leg)
    Legs.run(rec, leg, spec, { advance = advance, after_frame = after_frame })
    if stops[nexti] then
      t.failed = t.failed or ('%s: never reached on leg %s'):format(stops[nexti].name, leg)
    end
  end
  local good, reasons = rec:close()
  if not good then t.failed = t.failed or ('the walk\'s own stream is VOID: ' .. table.concat(reasons, '; ')) end
  log(('walk: %d of %d stop(s) reached; %s'):format(t.reached, #tour.stops, t.failed and ('FAIL -- ' .. t.failed) or 'every live value equals the embedded DB value'))
  if t.failed then return false, t.failed end
  return true
end

return M

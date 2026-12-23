-- merged-play-check.lua -- PLAY CHECKS for a VSAV hack build: ported characters, AE's select routes, AE's screens,
-- TOREMO. One check per run (PROBE_CHECK); tools/merged_play_check.py runs them, converts the screenshots and
-- prints the verdicts. Every result line is `mpc| CHECK <check> <item> PASS|FAIL <evidence>`.
--
--   cd ~/dev/anita/nbneo-rr && env -u DISPLAY PROBE_CHECK=play PROBE_IDS=0x13,0x15,0x18 PROBE_OUT=<scratch> \
--     timeout 900 xvfb-run -a ./build/nbneo-gui --config <scratch>/nbneo.conf --set vsavjx --rom-dir <dir> \
--     --script ~/dev/gouki/probes/nbneo/merged-play-check.lua 2>&1 | grep '^mpc|'
--
-- PROBE_CHECK
--   play        for each id in PROBE_IDS: from a select screen with both players joined (one cold boot, saved as a
--               blob), PROBE_ROUTE=poke (default) pokes P1's CHAR_ID (+0x382) once, css walks P1's cursor to cell
--               `id` on the loaded set's neighbour table; both confirm (LP), then play PROBE_FRAMES frames at NORMAL speed --
--               P1 cycles motions and normals (lib/play-check.lua M.plan); P2 stands for the first half, then
--               presses seeded random buttons toward P1. PASS = CHAR_ID is the id at match init and at the end, P1 lost health (took a hit), P2 lost
--               health (dealt one), P1 entered sub-state 0x0E/0x10/0x12 (a special, +0x06), and no fault stub ran
--               and a loop head ran at least every PROBE_HANG frames. PROBE_SAVE=1 saves <OUT>/roundstart-<id>.nbs
--               (one frame after match init) for crash-capture.lua. Sabotage: PROBE_SABOTAGE=idle (P1 presses nothing: dealt
--               and special must FAIL) or fault (an ILLEGAL at 0x017C52 is jumped to 120 frames into play).
--   ae-select   AE 1.5's two select routes, P1 alone, from a cold boot. PROBE_COIN=oboro (default) first sets the
--               service menu's COIN MODE to value 0 (AE's "OBORO MODE"), saves and reboots; keep leaves it. Oboro:
--               walk to Bishamon (8), tap Down, confirm LP: +0x382 must read 0x18. Dark Gallon: walk to Gallon (2),
--               tap Up, confirm: +0x382 must read 0x12. Start is never pressed. <route>-match: the 1P path then
--               reaches round-start init with that id within PROBE_WAIT (2400) frames, with no fault or hang.
--   ae-screens  the version screen (frame PROBE_AT, default 150): its scroll1 text must contain PROBE_VERSION_TEXT
--               (default 'VSAVAE v1.5') and its dominant colour must be PROBE_TITLE_COLOUR (default FF6622).
--   toremo      0xFF80A4 must read 0x01 at boot (off); PROBE_ROUTE=menu (default) sets LIVES to value 0 (AE's
--               "TOREMO") through the service menu, saves and reboots, and 0xFF80A4 must then read 0x00; skip
--               leaves it off (the check must then FAIL). Then a versus match at normal speed: 400 frames of P1
--               attacks, 400 idle. PASS = the round clock 0xFF8109 never fell, P2 lost health and was back at
--               its starting value by the end, and P1's meter stocks (+0x109) read 99.
--   gallery     PROBE_IDS each into a match (poke), P1 runs the motion plan with full meter against a standing P2;
--               screenshots 4 frames after effect-type-4 palette picks (0x05F136 / 0x05F1B6): up to 4 before the
--               fight (select-screen portrait onward) and up to PROBE_SHOTS in it, plus fight frames 300 and the
--               last, for an EYE check of colours. Result = loaded with no fault.
--   dogs        P1 PROBE_IDS (default Bishamon) on stage PROBE_STAGE (default 0x0A Abaraya, poked into 0xFF8101
--               until match init); PROBE_DOG = addr:len blocks (default vsavj's normal-dog 0x3A04A0:22; AE 1.5's
--               own is 0x3A03AC:22; the boss-dog blocks 0x3A1FC0:18 / 0x3A1ECC:18 are never read in a versus
--               match [MEASURED], so they are not in the default) are read from the loaded ROM's data view and must turn up in
--               palette RAM during the fight (a read watch on each block also says whether the game read it).
--               The bytes are printed, so two sets can be compared. PROBE_DOG_ABSENT = hex strings that must
--               never reach palette RAM (the other build's dog colours). P1 plays the plan; P2 attacks in the 2nd half.
-- Common: PROBE_OUT (directory for .ppm screenshots and states; required), PROBE_HANG (default 300).
local DIR = os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo'
local PC = dofile(DIR .. '/lib/play-check.lua')
local vsav = require 'lua.game.vsav'
local say = PC.say
local CHECK = os.getenv('PROBE_CHECK') or 'play'
local OUT = assert(os.getenv('PROBE_OUT'), 'PROBE_OUT is required')
local HANG = tonumber(os.getenv('PROBE_HANG') or '300')
local SET = nb.emu.game().set or '?'
local OFF, SYS = PC.OFF, PC.SYS
local verdicts = {}
local function result(item, ok, evidence)
  verdicts[#verdicts + 1] = ok
  say(('CHECK %s %s %s %s'):format(CHECK, item, ok and 'PASS' or 'FAIL', evidence))
end
local function shot(name)
  local p = PC.shot(('%s/%s-%s.ppm'):format(OUT, CHECK, name))
  if p then say('SHOT ' .. p) end
end
local function name_of(id) return vsav.CHAR_NAMES and vsav.CHAR_NAMES[id] or ('id 0x%02X'):format(id) end
say(('START check=%s set=%s'):format(CHECK, SET))

PC.install_watchdog(0)          -- fault stubs always; the hang test is armed only in play (see arm_hang)
local hang_armed = false
local function arm_hang(on) hang_armed = on end
-- the hang window: armed only while a match is live (boot screens and the service menu run neither loop head)
local loop_hits = {}
for _, a in ipairs(PC.LOOPS) do loop_hits[#loop_hits + 1] = nb.dbg.on_exec(a, function() end) end
local function loops() local n = 0; for _, h in ipairs(loop_hits) do n = n + nb.dbg.hits(h) end; return n end
local hang_seen, last_loops, last_change = nil, -1, 0
PC.on_frame(function(f)
  local n = loops()
  if n ~= last_loops then last_loops = n; last_change = f end
  if hang_armed and not hang_seen and HANG > 0 and f - last_change >= HANG then
    hang_seen = ('no loop head ran from frame %d to %d'):format(last_change, f)
  end
end)
local function fault_text()
  if PC.fault then return PC.fault_text() end
  return hang_seen or 'none'
end

-- ---- getting to the select screen ---------------------------------------------------------------------------------
local function boot(frames) PC.step(frames or 700) end
-- coins and starts; `both` joins P2 too (a versus select). Returns true once P1's select countdown is running.
local function to_select(both)
  PC.tap('p1 coin', 5, 20); PC.tap('p1 coin', 5, 20)
  if both then PC.tap('p2 coin', 5, 20); PC.tap('p2 coin', 5, 20) end
  PC.tap('p1 start', 4, 30)
  if both then PC.tap('p2 start', 4, 30) end
  for _ = 1, 600 do
    if PC.on_css(1) and (not both or PC.pu8(2, OFF.css_timer) ~= 0) then break end
    PC.step(1)
  end
  for _ = 1, 120 do         -- the 30-frame button lockout +0x39 (both players)
    if PC.pu8(1, OFF.css_lock) == 0 and (not both or PC.pu8(2, OFF.css_lock) == 0) then break end
    PC.step(1)
  end
  PC.step(5)
  return PC.on_css(1)
end

-- ---- the service menu route: one value on one configuration page, saved, rebooted -----------------------------------
local function menu_route(page, item, addr, value)
  local MN = PC.MENU
  PC.tap('diag', 5, 120)
  local ok1 = PC.menu_enter(MN.main, MN.CONFIGURATION)
  local ok2 = PC.menu_enter(MN.config, MN[page])
  local ok3 = PC.menu_goto(MN.page, MN[item])
  local before = PC.u8(addr)
  local ok4 = ok1 and ok2 and ok3 and PC.menu_set(function() return PC.u8(addr) end, value, 40)
  PC.step(10)
  local row = PC.menu_cursor() or '(no ASCII text on this set: see the screenshot)'
  shot(('menu-%s'):format(item))
  local ok5 = PC.menu_page_exit()
  local ok6 = PC.menu_enter(MN.config, MN.SAVE_EXIT)    -- [MEASURED vsavae15] SAVE & EXIT returns to the TEST MENU ...
  local ok7 = PC.menu_enter(MN.main, MN.EXIT_MAIN)      -- ... whose EXIT row reboots into the game
  boot(900)
  local after = PC.u8(addr)
  local path = table.concat({ ok1 and 'main' or 'MAIN?', ok2 and page or page .. '?', ok3 and item or item .. '?',
                              ok4 and 'set' or 'SET?', ok5 and 'page-exit' or 'PAGE-EXIT?', ok6 and 'save' or 'SAVE?',
                              ok7 and 'exit' or 'EXIT?' }, '>')
  say(('MENU %s: 0x%06X %02X -> %02X in the menu, row "%s"; after save+reboot 0x%06X = %02X')
      :format(path, addr, before, value, row, addr, after))
  return ok4 and ok5 and ok6 and ok7 and after == value, row, before, after
end

-- =====================================================================================================================
if CHECK == 'play' then
  local IDS = {}
  for x in (os.getenv('PROBE_IDS') or ''):gmatch('[^,%s]+') do IDS[#IDS + 1] = tonumber(x) end
  assert(#IDS > 0, 'PROBE_IDS is required (comma list, e.g. 0x1A,0x1B,0x1D)')
  local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '1800')
  local SAB = os.getenv('PROBE_SABOTAGE') or ''
  local SAVE = os.getenv('PROBE_SAVE') == '1'
  local SEED = tonumber(os.getenv('PROBE_SEED') or '7')
  local ROUTE = os.getenv('PROBE_ROUTE') or 'poke'
  boot()
  assert(to_select(true), 'never reached a versus select screen')
  local css = assert(nb.state.save_blob())
  local tab = PC.css_table()
  say(('SELECT at frame %d: P1 cursor %02X, P2 cursor %02X'):format(PC.frame, PC.pu8(1, OFF.cursor), PC.pu8(2, OFF.cursor)))
  for _, id in ipairs(IDS) do
    assert(nb.state.load_blob(css)); PC.fault = nil; hang_seen = nil
    PC.step(1)
    local how, unreached
    if ROUTE == 'css' then
      -- the select screen's own route: walk P1's cursor to cell `id` (cell id = character id) on the loaded set's table
      local ok, log = PC.css_walk(1, id, tab)
      how = ('walked %s%s'):format(#log > 0 and table.concat(log, ' ') or '(already there)', ok and '' or ' -- NOT REACHED')
      unreached = not ok
    else
      PC.set_u8(PC.P[1] + OFF.char, id)          -- the one poke: CHAR_ID, before round-start init reads it
      how = 'poked +0x382'
    end
    local poked_at = PC.frame
    local init_at
    for k = 1, unreached and 0 or 900 do
      if k % 40 == 1 then PC.keys({ 'p1 fire 1', 'p2 fire 1' }) elseif k % 40 == 4 then PC.keys({}) end
      PC.step(1)
      if PC.pu32(1, OFF.init) ~= 0 then init_at = PC.frame; break end
    end
    PC.keys({})
    local tag = ('%02X'):format(id)
    if not init_at then
      result(tag .. ' loaded', false, ('no match init within 900 frames (%s, frame %d); P1 +0x382 %02X'):format(how, poked_at, PC.pu8(1, OFF.char)))
    else
      local char_init = PC.pu8(1, OFF.char)
      PC.normal_speed()
      arm_hang(true)
      local armed, hp1_0, hp2_0, prev1, prev2, min1, min2 = nil, 0, 0, 0, 0, 0, 0
      local drops1, drops2 = 0, 0
      local specials, last_sub, kinds = 0, 0, {}
      local mism, rounds_ko = 0, 0
      local pad2 = PC.random_pad(2, SEED + id)
      local seg, segk, segi, segname = nil, 0, 0, ''
      local injected = false
      local tried = {}
      for f = 1, FRAMES do
        -- P1: the motion plan (or nothing, under sabotage=idle); P2: random pad
        local k1 = {}
        if SAB ~= 'idle' and f > 60 then
          if not seg or segi > #seg then segk = segk + 1; seg, segname = PC.plan(1, segk); segi = 1; tried[segname] = true end
          k1 = seg[segi]; segi = segi + 1
        end
        local keys = {}
        for _, k in ipairs(k1) do keys[#keys + 1] = k end
        if f > FRAMES / 2 then for _, k in ipairs(pad2(f)) do keys[#keys + 1] = k end end   -- P2 idle, then attacking
        PC.keys(keys)
        if SAB == 'fault' and f == 120 and not injected then
          local op = nb.mem.view('prog_opcode', 'uint8_t*')
          local w = nb.mem.u8(op, 0x017C52) * 256 + nb.mem.u8(op, 0x017C53)
          assert(w == 0x4AFC, ('sabotage=fault: 0x017C52 holds %04X, not ILLEGAL 4AFC'):format(w))
          assert(nb.dbg.reg_write(nb.dbg.FRAME_PLAYER, 'pc', 0x017C52)); injected = true
        end
        PC.step(1)
        if f == 1 and SAVE then
          local p = ('%s/roundstart-%s.nbs'):format(OUT, tag)
          if nb.state.save(p) then say('SAVED ' .. p) end
        end
        if f == 240 then shot(tag .. '-fight') end
        local h1, h2 = PC.pu16(1, OFF.hp), PC.pu16(2, OFF.hp)
        -- health counts only once both bars are filled (at init they read 0 until the round-start refill)
        if not armed and h1 > 0 and h1 < 0x8000 and h2 > 0 and h2 < 0x8000 then
          armed = f; hp1_0, hp2_0, min1, min2, prev1, prev2 = h1, h2, h1, h2, h1, h2
        end
        if armed then
          if h1 < prev1 and prev1 < 0x8000 then drops1 = drops1 + 1 end
          if h2 < prev2 and prev2 < 0x8000 then drops2 = drops2 + 1 end
          if (h1 >= 0x8000 or h2 >= 0x8000) and prev1 < 0x8000 and prev2 < 0x8000 then rounds_ko = rounds_ko + 1 end
          if h1 < 0x8000 and h1 < min1 then min1 = h1 end
          if h2 < 0x8000 and h2 < min2 then min2 = h2 end
          prev1, prev2 = h1, h2
        end
        local sub = PC.pu8(1, OFF.substate)
        if PC.SPECIAL_SUBSTATES[sub] and sub ~= last_sub then specials = specials + 1; kinds[sub] = (kinds[sub] or 0) + 1 end
        last_sub = sub
        if PC.pu8(1, OFF.char) ~= id then mism = mism + 1 end
        if PC.fault or hang_seen then break end
      end
      arm_hang(false)
      PC.keys({})
      shot(tag .. '-end')
      local char_end = PC.pu8(1, OFF.char)
      local ks = {}
      for s, n in pairs(kinds) do ks[#ks + 1] = ('%02X(%s)x%d'):format(s, PC.SPECIAL_SUBSTATES[s], n) end
      table.sort(ks)
      local nm = name_of(id)
      result(tag .. ' loaded', char_init == id and char_end == id and mism == 0,
        ('%s, %s: +0x382 at init (frame %d) %02X, at end %02X, %d play frames off-id'):format(nm, how, init_at, char_init, char_end, mism))
      result(tag .. ' took-hit', drops1 > 0, ('P1 health fell %d times, %d -> min %d (bars full from play frame %s)'):format(drops1, hp1_0, min1, tostring(armed)))
      result(tag .. ' dealt-hit', drops2 > 0, ('P2 health fell %d times, %d -> min %d; KO frames %d'):format(drops2, hp2_0, min2, rounds_ko))
      result(tag .. ' special', specials > 0, ('P1 entered a special sub-state %d times: %s'):format(specials, #ks > 0 and table.concat(ks, ' ') or 'none'))
      result(tag .. ' no-fault', not PC.fault and not hang_seen, ('%s over %d play frames at normal speed%s')
        :format(fault_text(), FRAMES, SAB ~= '' and (' (SABOTAGE ' .. SAB .. ')') or ''))
    end
  end

-- =====================================================================================================================
elseif CHECK == 'ae-select' then
  local COIN = os.getenv('PROBE_COIN') or 'oboro'
  local ROUTES = os.getenv('PROBE_ROUTES') or 'oboro,gallon'
  local WAIT = tonumber(os.getenv('PROBE_WAIT') or '2400')
  boot()
  if COIN == 'oboro' then
    local ok, row = menu_route('SYSTEM', 'COIN_MODE', SYS.coin, 0)
    say(('COIN MODE route %s, row "%s"'):format(ok and 'ok' or 'FAILED', row))
  else
    say(('COIN MODE left at 0x%02X (PROBE_COIN=%s)'):format(PC.u8(SYS.coin), COIN))
  end
  assert(to_select(false), 'never reached the select screen')
  local css = assert(nb.state.save_blob())
  local tab = PC.css_table()
  local coin = PC.u8(SYS.coin)
  local function route(name, cell, dir, want)
    assert(nb.state.load_blob(css)); PC.step(1)
    local ok, log = PC.css_walk(1, cell, tab)
    local before = PC.pu8(1, OFF.char)
    PC.tap('p1 ' .. dir, 3, 12)
    local cur, hover = PC.pu8(1, OFF.cursor), PC.pu8(1, OFF.char)
    shot(name .. '-hover')
    for _ = 1, 60 do if PC.pu8(1, OFF.css_lock) == 0 then break end; PC.step(1) end
    PC.tap('p1 fire 1', 3, 5)
    local after = PC.pu8(1, OFF.char)
    -- then the 1P (vs CPU) path into the match: it must reach round-start init with the same id and no fault
    PC.fault = nil; hang_seen = nil
    local init_char, init_after, last_mode = nil, nil, nil
    local modes = {}
    for k = 1, WAIT do
      PC.step(1)
      local m = ('%04X/%04X'):format(PC.u16(SYS.mode), PC.u16(SYS.mode2))
      if m ~= last_mode then modes[#modes + 1] = ('%s@%d'):format(m, k); last_mode = m end
      if k == 600 then shot(name .. '-after600') end
      if PC.pu32(1, OFF.init) ~= 0 then init_char = PC.pu8(1, OFF.char); init_after = k; break end
      if PC.fault then break end
    end
    if init_after then arm_hang(true); PC.step(240); arm_hang(false) end
    shot(name .. '-match')
    result(name, ok and after == want,
      ('walk %s; on %02X (+0x382 %02X) tap %s -> cursor %02X, +0x382 %02X; LP confirm -> +0x382 %02X (want %02X); '
       .. 'coin mode 0x%02X; table[%02X].%s = %02X')
      :format(#log > 0 and table.concat(log, ' ') or '(already there)', cell, before, dir, cur, hover, after, want,
              coin, cell, dir, tab[cell][dir == 'down' and 2 or 3]))
    result(name .. '-match', init_char == want and not PC.fault and not hang_seen,
      ('1P path after the confirm: match init %s (+0x382 %s), then 240 frames; fault %s; mode words 0xFF8004/8008 %s')
      :format(init_after and ('after %d frames'):format(init_after) or ('NOT within %d frames'):format(WAIT),
              init_char and ('%02X'):format(init_char) or '-', fault_text(), table.concat(modes, ' ')))
  end
  for r in ROUTES:gmatch('[^,]+') do
    if r == 'oboro' then route('oboro', 0x08, 'down', 0x18)
    elseif r == 'gallon' then route('gallon', 0x02, 'up', 0x12) end
  end

-- =====================================================================================================================
elseif CHECK == 'ae-screens' then
  local AT = tonumber(os.getenv('PROBE_AT') or '150')
  local TEXT = os.getenv('PROBE_VERSION_TEXT') or 'VSAVAE v1.5'
  local COLOUR = (os.getenv('PROBE_TITLE_COLOUR') or 'FF6622'):upper()
  PC.step(AT)
  shot('version')
  local lines = PC.text_lines()
  local hit = PC.has_text(TEXT)
  result('version-text', hit ~= nil, ('frame %d, scroll1 text: %s (want "%s")'):format(AT, table.concat(lines, ' / '), TEXT))
  local col, n, total = PC.dominant_colour()
  result('title-colour', col == COLOUR and n * 2 > total,
    ('frame %d, dominant non-black colour %s on %d of %d lit pixels (want %s)'):format(AT, tostring(col), n, total, COLOUR))

-- =====================================================================================================================
elseif CHECK == 'toremo' then
  local ROUTE = os.getenv('PROBE_ROUTE') or 'menu'
  local FIGHT = tonumber(os.getenv('PROBE_FIGHT') or '600')
  local IDLE = tonumber(os.getenv('PROBE_IDLE') or '400')
  boot()
  local at_boot = PC.u8(SYS.toremo)
  result('off-at-boot', at_boot == 0x01, ('0xFF80A4 = %02X at frame %d of a cold boot (no saved settings)'):format(at_boot, PC.frame))
  if ROUTE == 'menu' then
    local ok, row, before, after = menu_route('GAME', 'LIVES', SYS.toremo, 0)
    result('menu-route', ok, ('service menu GAME/LIVES set to value 0: row "%s"; 0xFF80A4 %02X -> %02X after save+reboot'):format(row, before, after))
  else
    say(('TOREMO route skipped (PROBE_ROUTE=%s): 0xFF80A4 = %02X'):format(ROUTE, PC.u8(SYS.toremo)))
  end
  assert(to_select(true), 'never reached a versus select screen')
  local init_at
  for k = 1, 1200 do
    if k % 40 == 1 then PC.keys({ 'p1 fire 1', 'p2 fire 1' }) elseif k % 40 == 4 then PC.keys({}) end
    PC.step(1)
    if PC.pu32(1, OFF.init) ~= 0 then init_at = PC.frame; break end
  end
  PC.keys({})
  assert(init_at, 'no match init')
  PC.normal_speed()
  PC.step(300)                                          -- the round-start intro: clock and control start after it
  local clock0, hp2_0, stocks0 = PC.u8(SYS.clock), PC.pu16(2, OFF.hp), PC.pu8(1, OFF.stocks)
  local clock_min, clock_fell, drops, hp2_min, ko = clock0, 0, 0, hp2_0, 0
  local prev = hp2_0
  local seg, segk, segi = nil, 0, 0
  for f = 1, FIGHT + IDLE do
    local keys = {}
    if f <= FIGHT then
      if not seg or segi > #seg then segk = segk + 1; seg = PC.plan(1, segk); segi = 1 end
      keys = seg[segi]; segi = segi + 1
    end
    PC.keys(keys)
    PC.step(1)
    if f == FIGHT then shot('after-attacks') end
    local c, h = PC.u8(SYS.clock), PC.pu16(2, OFF.hp)
    if c < clock_min then clock_min = c; clock_fell = clock_fell + 1 end
    if h < prev and prev < 0x8000 then drops = drops + 1 end
    if h >= 0x8000 and prev < 0x8000 then ko = ko + 1 end
    if h < 0x8000 and h < hp2_min then hp2_min = h end
    prev = h
  end
  PC.keys({})
  shot('after-idle')
  local hp2_end, stocks_end = PC.pu16(2, OFF.hp), PC.pu8(1, OFF.stocks)
  result('timer', clock_fell == 0, ('round clock 0xFF8109: %d at start, min %d, fell %d times over %d frames')
    :format(clock0, clock_min, clock_fell, FIGHT + IDLE))
  result('health', drops > 0 and hp2_end == hp2_0 and ko == 0,
    ('P2 health %d -> min %d (%d hits, %d KOs) -> %d after %d idle frames (want back to %d)')
    :format(hp2_0, hp2_min, drops, ko, hp2_end, IDLE, hp2_0))
  result('meter', stocks_end == 0x63, ('P1 meter stocks +0x109: %d at start, %d at end (want 99)'):format(stocks0, stocks_end))
  result('no-fault', not PC.fault, fault_text())
-- =====================================================================================================================
-- gallery: screenshots for an eye check of colours. Effect-type-4 palettes are picked by two formulas [ROM vsavj]:
-- set A at 0x05F136 (also the VS-portrait palette) and set B at 0x05F1B6; on vsavjxae15 each site carries the
-- palette hook. An on_exec on both counts the picks; the picture 4 frames after a pick (at most PROBE_SHOTS per id,
-- 60 frames apart) is saved. P2 stands still, so every pick in the fight is P1's or the stage's.
elseif CHECK == 'gallery' or CHECK == 'dogs' then
  local IDS = {}
  for x in (os.getenv('PROBE_IDS') or (CHECK == 'dogs' and '0x08' or '')):gmatch('[^,%s]+') do IDS[#IDS + 1] = tonumber(x) end
  assert(#IDS > 0, 'PROBE_IDS is required')
  local FRAMES = tonumber(os.getenv('PROBE_FRAMES') or '1500')
  local SHOTS = tonumber(os.getenv('PROBE_SHOTS') or '4')
  -- 0x0A = Abaraya for dogs; gallery pins 0x06 (Red Thirst) so two builds' fight pictures are comparable
  local STAGE = tonumber(os.getenv('PROBE_STAGE') or (CHECK == 'dogs' and '0x0A' or '0x06'))
  local picks = 0
  local pick_hooks = {}
  for _, a in ipairs({ 0x05F136, 0x05F1B6 }) do pick_hooks[#pick_hooks + 1] = nb.dbg.on_exec(a, function() end) end
  local function npicks() local n = 0; for _, h in ipairs(pick_hooks) do n = n + nb.dbg.hits(h) end; return n end
  -- the dog palette blocks: the loaded set's own ROM bytes (data view) and whether palette RAM holds them
  local DOGS = {}
  for spec in (os.getenv('PROBE_DOG') or '0x3A04A0:22'):gmatch('[^,]+') do
    local a, n = spec:match('^(%w+):(%d+)$'); DOGS[#DOGS + 1] = { addr = tonumber(a), n = tonumber(n) }
  end
  local function rom_hex(a, n)
    local V = nb.mem.view('prog_data', 'uint8_t*'); local t = {}
    for i = 0, n - 1 do t[#t + 1] = ('%02X'):format(nb.mem.u8(V, a + i)) end
    return table.concat(t)
  end
  -- [MEASURED vsavj] the stage copier at 0x01C3AA..0x01C3B6 (movem.l (a0)+ ; or.l #0xF000F000 ; movem.l to
  -- 0x90CC00..) forces every colour word's brightness nibble to F, so palette RAM holds ROM | 0xF000 per word
  local function as_copied(hex)
    return (hex:gsub('(%x)(%x)(%x%x)', function(_, b, rest) return 'F' .. b .. rest end))
  end
  local function palette_has(hex)
    hex = as_copied(hex)
    local V = nb.mem.view('video', 'uint8_t*'); local t = {}
    for o = 0xC000, 0xD7FF do t[#t + 1] = ('%02X'):format(nb.mem.u8(V, o)) end
    local pal = table.concat(t)
    local at = 1
    while true do
      local i = pal:find(hex, at, true)
      if not i then return nil end
      if i % 2 == 1 then return 0x90C000 + (i - 1) / 2 end      -- byte-aligned match only
      at = i + 1
    end
  end
  -- byte strings that must NOT reach palette RAM (e.g. AE 1.5's dog colours on a build that held them out)
  local ABSENT = {}
  for hex in (os.getenv('PROBE_DOG_ABSENT') or ''):gmatch('[^,%s]+') do ABSENT[#ABSENT + 1] = { hex = hex:upper() } end
  -- a read watch on each block: did the game read the dog palette at all in this run? (watch_hits, API.md)
  for _, d in ipairs(DOGS) do
    d.watch = nb.dbg.on_watch(d.addr, d.addr + d.n - 1, 'read', function()
      if not d.pc then local r = nb.dbg.regs(nb.dbg.FRAME_PLAYER); d.pc = r and r.pc end
    end)
  end
  local pad2 = PC.random_pad(2, 7)
  boot()
  assert(to_select(true), 'never reached a versus select screen')
  local css = assert(nb.state.save_blob())
  for _, id in ipairs(IDS) do
    assert(nb.state.load_blob(css)); PC.fault = nil; hang_seen = nil
    PC.step(1)
    PC.set_u8(PC.P[1] + OFF.char, id)
    local tag = ('%02X'):format(id)
    for _, d in ipairs(DOGS) do d.reads0 = nb.dbg.watch_hits(d.watch) end
    local p0, init_at, vs_shot = npicks(), nil, false
    local pre_shots, last_pre, pending = 0, -1000, {}
    for k = 1, 1500 do
      if k % 40 == 1 then PC.keys({ 'p1 fire 1', 'p2 fire 1' }) elseif k % 40 == 4 then PC.keys({}) end
      if STAGE then PC.set_u8(0xFF8101, STAGE) end
      local before = npicks()
      PC.step(1)
      -- every palette pick before the fight (select-screen portrait, VS screen, intro), 30 frames apart, at most 4
      if npicks() > before and pre_shots < 4 and k - last_pre >= 30 then
        pre_shots = pre_shots + 1; last_pre = k
        pending[k + 4] = ('%s-pre-%d-a'):format(tag, pre_shots)        -- the moment of the pick ...
        pending[k + 90] = ('%s-pre-%d-b'):format(tag, pre_shots)       -- ... and once the screen has drawn in
      end
      if pending[k] then shot(pending[k]); pending[k] = nil; vs_shot = true end
      if PC.pu32(1, OFF.init) ~= 0 then init_at = PC.frame; break end
    end
    PC.keys({})
    if not init_at then
      result(tag .. ' loaded', false, ('no match init within 1500 frames; +0x382 %02X'):format(PC.pu8(1, OFF.char)))
    else
      PC.normal_speed(); arm_hang(true)
      local char_init = PC.pu8(1, OFF.char)
      local fight0, shots, last_shot = npicks(), 0, -1000
      local seg, segk, segi = nil, 0, 0
      local dog_seen = {}
      for f = 1, FRAMES do
        local keys = {}
        if f > 60 then
          if not seg or segi > #seg then segk = segk + 1; seg = PC.plan(1, segk); segi = 1 end
          keys = seg[segi]; segi = segi + 1
        end
        if CHECK == 'dogs' and f > FRAMES / 2 then for _, k in ipairs(pad2(f)) do keys[#keys + 1] = k end end
        if CHECK == 'gallery' then PC.set_u8(PC.P[1] + OFF.stocks, 9) end     -- full meter: ES and meter moves too
        PC.keys(keys)
        local before = npicks()
        PC.step(1)
        if CHECK == 'gallery' and npicks() > before and shots < SHOTS and f - last_shot >= 60 then
          PC.keys({}); PC.step(4); shots = shots + 1; last_shot = f; shot(('%s-type4-%d'):format(tag, shots))
        end
        if CHECK == 'dogs' then
          for i, d in ipairs(DOGS) do
            local r = nb.dbg.watch_hits(d.watch)
            if r > 0 and not d.first_read then d.first_read = f; d.read_pc = d.pc end
            if not dog_seen[i] and (f % 30 == 0 or (d.first_read and f - d.first_read <= 60)) then
              local at = palette_has(rom_hex(d.addr, d.n))
              if at then dog_seen[i] = { f = f, at = at }; shot(('%s-dogs-%d'):format(tag, i)) end
            end
          end
        end
        if CHECK == 'dogs' and f % 30 == 0 then
          for _, a in ipairs(ABSENT) do
            if not a.seen then local at = palette_has(a.hex); if at then a.seen = { f = f, at = at } end end
          end
        end
        if f == 300 or f == FRAMES then shot(('%s-%s-%d'):format(tag, CHECK, f)) end
        if PC.fault or hang_seen then break end
      end
      arm_hang(false); PC.keys({})
      local nm = name_of(id)
      result(tag .. ' loaded', char_init == id and PC.pu8(1, OFF.char) == id and not PC.fault and not hang_seen,
        ('%s: +0x382 %02X at init, %02X at end; fault %s'):format(nm, char_init, PC.pu8(1, OFF.char), fault_text()))
      if CHECK == 'gallery' then
        say(('INFO %s type-4 palette picks: %d before the fight (%d shots), %d in %d fight frames (%d shots)')
          :format(tag, fight0 - p0, pre_shots, npicks() - fight0, FRAMES, shots))
      else
        local stage = PC.u8(0xFF8101)
        result(tag .. ' stage', stage == STAGE, ('0xFF8101 = %02X in the fight (want %02X)'):format(stage, STAGE))
        for i, d in ipairs(DOGS) do
          local hex = rom_hex(d.addr, d.n)
          result(('%s dog-palette-%d'):format(tag, i), dog_seen[i] ~= nil,
            ('ROM data view 0x%06X..+%d = %s; read %d times (first at fight frame %s, pc %s); %s'):format(d.addr, d.n,
              hex, nb.dbg.watch_hits(d.watch) - d.reads0, tostring(d.first_read),
              d.read_pc and ('0x%06X'):format(d.read_pc) or '-', dog_seen[i]
              and ('in palette RAM at 0x%06X from fight frame %d'):format(dog_seen[i].at, dog_seen[i].f)
              or ('never in palette RAM over %d fight frames'):format(FRAMES)))
        end
        for i, a in ipairs(ABSENT) do
          result(('%s dog-absent-%d'):format(tag, i), a.seen == nil, ('%s (| 0xF000 per word) %s'):format(a.hex,
            a.seen and ('IS in palette RAM at 0x%06X, fight frame %d'):format(a.seen.at, a.seen.f)
            or ('never in palette RAM over %d fight frames (sampled every 30)'):format(FRAMES)))
        end
      end
    end
  end

else
  error('unknown PROBE_CHECK ' .. CHECK)
end

local bad = 0
for _, ok in ipairs(verdicts) do if not ok then bad = bad + 1 end end
say(('DONE check=%s set=%s %d results, %d FAIL'):format(CHECK, SET, #verdicts, bad))
nb.emu.quit(0)

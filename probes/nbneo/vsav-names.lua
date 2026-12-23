-- vsav-names.lua -- VSAV (vsavj) addresses and values by name, for the probes in this directory.
--
--   local N = dofile((os.getenv('PROBE_DIR') or '/home/nbee/dev/gouki/probes/nbneo') .. '/vsav-names.lua')
--   local PLAYER, ROUTINE = N.PLAYER, N.ROUTINE
--   if u8(PLAYER.METER_STOCKS) == 0 then ... end
--   nb.dbg.on_exec(ROUTINE.METER_CHECK_REFUSE, ...)
--
-- RULES FOR THIS FILE.
--   * Every name has a source on its line: a phobos memory-map name (reference/phobos
--     scripts/state/memory-map.lua -- nbneo-rr's lua/data/vsav-offsets.lua is generated from it), or a gouki wiki
--     tiddler. Where our name differs from phobos's, the phobos name is given so it stays greppable.
--   * The hex stays visible: the wiki cites addresses, so `grep 0x174` must still land here.
--   * A value whose meaning is not established is NOT named here. The probe keeps the literal, with a comment.
--   * tools/vsav_names.py holds the same tables for Python; tests/test_vsav_names.py fails if the two disagree.
local N = {}

-- Offsets from a player-struct base (P1 0xFF8400, P2 0xFF8800 -- phobos P1_BASE/P2_BASE; nbneo vsav.player_base).
N.PLAYER = {
  CHAR_SEL_CURSOR  = 0x003, -- phobos CHAR_SEL_CURSOR: the character-select cursor cell
  ACTION_STATE     = 0x004, -- phobos ACTION_STATE (the dword +0x04..+0x07); its first byte is the object-main switch (wiki "VSAV Engine Mechanisms Found Through the Huitzil Port")
  STATUS_1         = 0x005, -- phobos BLOCKING_OR_HIT_FLAG, "Status 1" (the 11-state machine at 0x02244C); nbneo field `st2`
  SUB_STATE        = 0x006, -- phobos ACTION_SUB_STATE, "Status 2"; nbneo field `status2`
  LANDED_STATE     = 0x007, -- phobos LANDED_STATE
  ROLL_DIRECTION   = 0x00A, -- phobos ROLL_DIRECTION (also the jump type outside a knockdown -- wiki "Knockdown -- What Each Player Can Do")
  FACING           = 0x00B, -- phobos FACING: 1 facing right; a box's x offset is negated when set (overlap test 0x019172)
  X_POS            = 0x010, -- phobos X_POS (word)
  Y_POS            = 0x014, -- phobos Y_POS (word)
  GFX_BANK         = 0x018, -- phobos GFX_BANK (word)
  ANIM_FRAME_PTR   = 0x01C, -- phobos ANIM_FRAME_PTR (long)
  AIR_STATE        = 0x038, -- phobos AIR_STATE: 0 grounded
  WHITE_LIFE       = 0x050, -- phobos WHITE_LIFE (word): the health bar that drops
  MOVE_DATA_TABLE  = 0x08C, -- phobos MOVE_DATA_TABLE (long, into ROM); also the THROW-box table: entry = id * 32 (throw test 0x029450)
  PUSH_BOX_TABLE   = 0x090, -- long: push-box table, 8-byte entries (throw test 0x029464; the training script's cps2-hitboxes VSAV entry)
  PUSH_BOX_ID      = 0x097, -- byte: current push-box id; the throw test's target box (0x02945C)
  INJECTED_MOVE_DATA_1 = 0x0A6, -- phobos INJECTED_MOVE_DATA_1 (word)
  MOVE_ID          = 0x106, -- phobos INCOMING_MOVE_VALUE; the id a special's handler writes, `move.b #n,(0x106,a6)` (wiki "How the Game Chooses a Special Move")
  STRENGTH         = 0x102, -- byte: the special's button strength 0 L / 2 M / 4 H / 6 ES (written by ROUTINE.BUTTON_STRENGTH)
  MOVE_STRENGTH    = 0x107, -- wiki "Knockdown -- What Each Player Can Do": "+0x107 (the move's strength)"
  METER_STOCKS     = 0x109, -- phobos METER_STOCKS: banked meter stocks
  IN_DARK_FORCE    = 0x110, -- phobos IN_DARK_FORCE
  IS_DASHING       = 0x115, -- phobos IS_DASHING
  CHAIN_FLAG       = 0x119, -- phobos CHAIN_FLAG
  INPUT_HELD       = 0x122, -- phobos INPUT_HELD (word)
  INPUT_PRESSED    = 0x126, -- phobos INPUT_PRESSED (word, rising edge) -- "the press byte"
  INPUT_RELEASED   = 0x128, -- phobos INPUT_RELEASED (word, falling edge)
  THROW_PROTECTION = 0x143, -- phobos THROW_INVULN_TIMER; wiki "Throw Invulnerability and the Reversal Window"
  INVULN_TIMER     = 0x147, -- phobos INVULN_TIMER
  IS_TECH_HIT      = 0x171, -- phobos IS_TECH_HIT
  REVERSAL_WINDOW  = 0x174, -- phobos REVERSAL; wiki "Throw Invulnerability and the Reversal Window"
  DASH_ATTACK      = 0x175, -- phobos DASH_ATTACK
  GROUND_ROLL_FLAG = 0x186, -- phobos GROUND_ROLL_FLAG
  CHAR_ID          = 0x382, -- phobos CHAR_ID
  PALETTE_SOURCE   = 0x3A4, -- wiki "VSAV Engine Mechanisms ...": the round-start palette copier's ROM source (long)
  PALETTE_DEST     = 0x3A8, -- same tiddler: its palette-RAM destination (long)
}

-- Values of PLAYER.ACTION_STATE's first byte (+0x04). wiki "VSAV Engine Mechanisms ...": object main 0x0222AC
-- switches on it -- 0 init, 2 live, 4/6.
N.ACTION_STATE = {
  LIVE = 0x02,
}

-- Values of PLAYER.STATUS_1 (+0x05). phobos memory-map.lua's Status 1 table.
N.STATUS_1 = {
  NORMAL        = 0x00, -- phobos "0x00 Status1_0 Normal"
  HURT_OR_BLOCK = 0x02, -- phobos "0x02 Status1_2 Hurt or Block" (a knockdown is in here)
}

-- Values of PLAYER.SUB_STATE (+0x06).
N.SUB_STATE = {
  SPECIAL    = 0x0E, -- phobos ACTION_SUB_STATE "0x0E -> special move"
  ES_SPECIAL = 0x10, -- phobos "0x10 -> ES move"; ROM: START_SPECIAL 0x02985C writes 0x02001000 when PLAYER.STRENGTH == 6. NOT exclusive (12 writers; wiki "How the Game Chooses a Special Move"): read it as ES only right after a special attempt
  METER_MOVE = 0x12, -- phobos "0x12 -> EX move"; MEASURED 2026-10-04: all 27 accepted meter moves read +0x06 = 0x12
}

-- Offsets from SYSTEM_BASE (0xFF8000, the a5 base -- phobos MemoryMap.SYSTEM_BASE).
N.SYSTEM_BASE = 0xFF8000
N.GLOBAL = {
  STAGE_OR_OBJECT_STATE_1 = 0x004, -- phobos STAGE_OR_OBJECT_STATE_1 (0xFF8004); the second-level game-mode switch (phobos docs/game-loop/03-mode-dispatch.c)
  RETURN_TO_CSS_TRIGGER   = 0x005, -- phobos Match.RETURN_TO_CSS_TRIGGER: write RETURN_TO_CSS (0x0C) to go back to character select
  STAGE_OR_OBJECT_STATE_2 = 0x008, -- phobos STAGE_OR_OBJECT_STATE_2 (0xFF8008); the third-level game-mode switch (same file)
  TIME_OVER_WIN           = 0x08A, -- phobos Match.TIME_OVER_WIN
  ROUND_TIMER             = 0x109, -- phobos Match.ROUND_TIMER (also Hud.ROUND_CLOCK 0xFF8109)
  TIME_OVER_LOSE          = 0x10D, -- phobos Match.TIME_OVER_LOSE
  DISARMAMENT             = 0x10E, -- phobos Match.DISARMAMENT
  DISARMAMENT_INTRO       = 0x15D, -- phobos Match.DISARMAMENT_INTRO
}
N.RETURN_TO_CSS = 0x0C -- phobos Match.RETURN_TO_CSS_TRIGGER: "0x0C forces a return to character select"

-- ROM code addresses (68000 PC values).
N.ROUTINE = {
  MAIN_LOOP_TICK           = 0x008E0C, -- MainGameLoop's top: one hit per game tick (phobos game-loop; nbneo Frameskip.TICK_ADDR)
  PLAYER_OBJECT_MAIN       = 0x0222AC, -- wiki "VSAV Engine Mechanisms ...": "object main"
  RECOVER_FROM_HITSTUN_THROW_PROTECTION_WRITE = 0x025FC4, -- the +0x143 = 5 write inside RecoverFromHitstun (entry 0x025FBA); wiki "Throw Invulnerability ..."
  SPECIAL_ATTEMPT_DISPATCH = 0x027B6C, -- HandleSpecialAttempt (wiki phobos-docs-game-loop; "How the Game Chooses a Special Move")
  METER_CHECK              = 0x02923A, -- the meter-and-two-buttons check (wiki move-priority pages; tools/attempt_block_wiki.py)
  METER_CHECK_AIR          = 0x029244, -- its air entry (tools/attempt_block_wiki.py meter_check)
  METER_CHECK_ANY          = 0x02924C, -- its entry with no airborne test (Q-Bee's QJ / +B, Zabel's air Death Voltage; tools/meter_costs.py)
  SEQUENCE_SUPER_CHECK     = 0x02918A, -- the button-sequence supers' state check: NO stock test, the handler requires and spends (tools/meter_costs.py)
  METER_CHECK_REFUSE       = 0x029316, -- METER_CHECK's refusal exit (wiki "Knockdown -- What Each Player Can Do")
  THROW_CHECK_REFUSE       = 0x02947A, -- the throw checks' refusal exit (wiki "Throw Invulnerability ...")
  BUTTON_STRENGTH          = 0x02904A, -- punches -> PLAYER.STRENGTH (6 = ES, two or more pressed with a stock; else downgraded)
  BUTTON_STRENGTH_KICK     = 0x029062, -- the same for kicks
  START_SPECIAL            = 0x02984C, -- sub-state 0x0E, or 0x10 + one stock spent when PLAYER.STRENGTH == 6
  THROW_TEST               = 0x029406, -- throw test: d0 = throw-box id; 1 if it overlaps the opponent's push box and they are throwable
  THROW_TEST_ACCEPT        = 0x029476, -- THROW_TEST's success exit (moveq #1,d0)
  THROW_TEST_AND_GRAB      = 0x02947E, -- THROW_TEST, then puts the opponent in the thrown state 0x02060000
  AIR_THROW_TEST           = 0x0294D8, -- the defender airborne (+0x38) in state 0x0200 and unprotected, then THROW_TEST's box test (0x02943E) and grab
  THROW_HIT                = 0x029738, -- a hit WHILE holding (hold throws repeat it); MEASURED: Zabel every 39 f, Demitri every 20 f
  THROW_HIT_AND_RELEASE    = 0x02968C, -- the final hit: defender to hitstun 0x02020000 from the box record, lock (+0x134) cleared
  THROW_RELEASE            = 0x02971E, -- defender straight back to standing 0x02000002, lock cleared, no hit
  SPELL_SWALLOW            = 0x01AAA8, -- Anakaris swallows on collision: projectile +0x9F == 0 -> destroyed, its fields copied to his +0xA6..+0xAB
  SPELL_OUT_CHECK          = 0x03E626, -- Spell OUT refuses unless the stored type is in TABLE.SPITTABLE
  SPELL_OUT_SPAWN          = 0x03E7E0, -- creates a NEW object of the stored type (+0x02 = +0xA6), owned by Anakaris
  BOX_OVERLAP              = 0x019172, -- a3/a6 box vs a2/a1 box; boxes are x off, y off, x radius, y radius (words)
  MORRIGAN_GETUP_REVERSAL_WRITE = 0x039180, -- Morrigan's get-up sets +0x174 = 5 (wiki "Knockdown -- What Each Player Can Do")
  QBEE_GETUP_THROW_PROTECTION_WRITE = 0x04A776, -- Q-Bee's get-up sets +0x143 = 5 itself (wiki "Throw Invulnerability ...")
}

-- ROM data tables.
N.TABLE = {
  SPITTABLE   = 0x03E644, -- byte per object type, PC-relative (opcode view): non-0xFF = Spell OUT can spit it (10 types)
  BOX_HEADERS = 0x0BD97A, -- long per char id: the character's box header (0x028DF0 reads it); header+6 / +8 = signed offsets to the push / attack-and-throw tables
  CSS_NEIGHBOURS = 0x0211E4, -- phobos character_select_neighbors (scripts/state/css-grid.lua): 8 bytes per cell
  METER_BUTTONS  = 0x029382, -- METER_CHECK's button-combination table (wiki "Knockdown -- What Each Player Can Do")
  SPEED          = 0x00A7F0, -- phobos speed_table / GAME_SPEED_TABLE, indexed by GAME_SPEED
}

return N

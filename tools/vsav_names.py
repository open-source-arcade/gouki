"""VSAV (vsavj) addresses and values by name -- the Python twin of probes/nbneo/vsav-names.lua.

    from tools.vsav_names import PLAYER, ROUTINE
    if u16(cc, k + 4) == PLAYER.MOVE_ID: ...

The Lua file is the annotated copy: every name there carries its source (a phobos memory-map name or a gouki wiki
tiddler) on its line, and the reasons for the names that differ from phobos's. This file holds the same tables
with the same hex so a tool can say PLAYER.METER_STOCKS instead of 0x109. tests/test_vsav_names.py fails if the
two copies disagree, so neither can drift alone.

A value whose meaning is not established is NOT named here; the caller keeps the literal and says why.
Stdlib only.
"""


class PLAYER:
    """Offsets from a player-struct base (P1 0xFF8400, P2 0xFF8800)."""
    CHAR_SEL_CURSOR = 0x003
    ACTION_STATE = 0x004          # phobos ACTION_STATE (dword +0x04..+0x07)
    STATUS_1 = 0x005              # phobos BLOCKING_OR_HIT_FLAG ("Status 1")
    SUB_STATE = 0x006             # phobos ACTION_SUB_STATE ("Status 2")
    LANDED_STATE = 0x007
    ROLL_DIRECTION = 0x00A
    FACING = 0x00B                # phobos FACING; negates a box's x offset (0x019172)
    X_POS = 0x010
    Y_POS = 0x014
    GFX_BANK = 0x018
    ANIM_FRAME_PTR = 0x01C
    AIR_STATE = 0x038
    WHITE_LIFE = 0x050
    MOVE_DATA_TABLE = 0x08C
    PUSH_BOX_TABLE = 0x090        # 8-byte push boxes (0x029464)
    PUSH_BOX_ID = 0x097           # throw test's target box (0x02945C)
    INJECTED_MOVE_DATA_1 = 0x0A6
    MOVE_ID = 0x106               # phobos INCOMING_MOVE_VALUE
    STRENGTH = 0x102              # 0/2/4 L/M/H, 6 ES (0x02904A)
    MOVE_STRENGTH = 0x107
    METER_STOCKS = 0x109
    IN_DARK_FORCE = 0x110
    IS_DASHING = 0x115
    CHAIN_FLAG = 0x119
    INPUT_HELD = 0x122
    INPUT_PRESSED = 0x126
    INPUT_RELEASED = 0x128
    THROW_PROTECTION = 0x143      # phobos THROW_INVULN_TIMER
    INVULN_TIMER = 0x147
    IS_TECH_HIT = 0x171
    REVERSAL_WINDOW = 0x174       # phobos REVERSAL
    DASH_ATTACK = 0x175
    GROUND_ROLL_FLAG = 0x186
    CHAR_ID = 0x382
    PALETTE_SOURCE = 0x3A4
    PALETTE_DEST = 0x3A8


class ACTION_STATE:
    """Values of PLAYER.ACTION_STATE's first byte."""
    LIVE = 0x02


class STATUS_1:
    """Values of PLAYER.STATUS_1."""
    NORMAL = 0x00
    HURT_OR_BLOCK = 0x02


class SUB_STATE:
    """Values of PLAYER.SUB_STATE."""
    SPECIAL = 0x0E
    ES_SPECIAL = 0x10
    METER_MOVE = 0x12


SYSTEM_BASE = 0xFF8000            # the a5 base (phobos MemoryMap.SYSTEM_BASE)


class GLOBAL:
    """Offsets from SYSTEM_BASE."""
    STAGE_OR_OBJECT_STATE_1 = 0x004
    RETURN_TO_CSS_TRIGGER = 0x005
    STAGE_OR_OBJECT_STATE_2 = 0x008
    TIME_OVER_WIN = 0x08A
    ROUND_TIMER = 0x109
    TIME_OVER_LOSE = 0x10D
    DISARMAMENT = 0x10E
    DISARMAMENT_INTRO = 0x15D


RETURN_TO_CSS = 0x0C              # the value written to GLOBAL.RETURN_TO_CSS_TRIGGER


class ROUTINE:
    """ROM code addresses."""
    MAIN_LOOP_TICK = 0x008E0C
    PLAYER_OBJECT_MAIN = 0x0222AC
    RECOVER_FROM_HITSTUN_THROW_PROTECTION_WRITE = 0x025FC4
    SPECIAL_ATTEMPT_DISPATCH = 0x027B6C
    METER_CHECK = 0x02923A
    METER_CHECK_AIR = 0x029244
    METER_CHECK_ANY = 0x02924C
    SEQUENCE_SUPER_CHECK = 0x02918A
    METER_CHECK_REFUSE = 0x029316
    THROW_CHECK_REFUSE = 0x02947A
    BUTTON_STRENGTH = 0x02904A
    BUTTON_STRENGTH_KICK = 0x029062
    START_SPECIAL = 0x02984C
    THROW_TEST = 0x029406
    THROW_TEST_ACCEPT = 0x029476
    THROW_TEST_AND_GRAB = 0x02947E
    AIR_THROW_TEST = 0x0294D8
    THROW_HIT = 0x029738
    THROW_HIT_AND_RELEASE = 0x02968C
    THROW_RELEASE = 0x02971E
    SPELL_SWALLOW = 0x01AAA8
    SPELL_OUT_CHECK = 0x03E626
    SPELL_OUT_SPAWN = 0x03E7E0
    BOX_OVERLAP = 0x019172
    MORRIGAN_GETUP_REVERSAL_WRITE = 0x039180
    QBEE_GETUP_THROW_PROTECTION_WRITE = 0x04A776


class TABLE:
    """ROM data tables."""
    BOX_HEADERS = 0x0BD97A        # per-char box header pointers (0x028DF0)
    SPITTABLE = 0x03E644
    CSS_NEIGHBOURS = 0x0211E4
    METER_BUTTONS = 0x029382
    SPEED = 0x00A7F0


def fields(table) -> dict:
    """{NAME: value} for one of the classes above, in definition order."""
    return {k: v for k, v in vars(table).items() if k.isupper()}


# For cps2.dasm.substitute_displacements: a d16(a6) displacement -> "PLAYER.NAME".
PLAYER_DISPLACEMENTS = {v: "PLAYER." + k for k, v in fields(PLAYER).items()}

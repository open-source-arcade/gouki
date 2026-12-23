"""CPS2 collision boxes from the ROM: a frame record's hurt-set index and attack-box id, the box directory they are
resolved through, and the 32-byte attack record they land on.

CPS2-general in shape; every address and offset comes from the game pack's [move_box] section (`layout_from_pack`),
so a game with another layout supplies its own numbers or does not use this. Readers take a bytes-like image of the
DATA view: every read the game makes of these tables is through an address register (cited per field in the pack and
in the wiki tiddler "Move Boxes -- Hurt Boxes, Attack Boxes and Damage from the ROM"), never PC-relative.

THE CHAIN (VSAV, [ROM]; PCs are vsavj's)
  directory   = long at <dir> + 4 * index        (player: index = char id +0x382, 0x028DF6; projectile: +0x9C, 0x0546F2)
  hurt table k= directory + s16 at directory + dir_hurt[k]   (k = 0, 1, 2 -> player +0x80 / +0x84 / +0x88)
  push table  = directory + s16 at directory + dir_push      (-> +0x90)
  attack table= directory + s16 at directory + dir_attack    (-> +0x8C)
  scheme table= long at <schemes> + 4 * index    (-> +0x64; 0x028DF0 / 0x0546EC)
  frame record: s16 hurt_set at +rec_hurt_set -> scheme entry = scheme table + 4 * hurt_set: four bytes, the three
                hurt-box ids and the push-box id (copied to +0x94..+0x97, 0x027F02); u8 attack id at +rec_attack_id.
  box         = 8 bytes: s16 x offset, s16 y offset, u16 x radius, u16 y radius (centre + radii; the x offset is
                negated when the owner's facing byte +0x0B is set -- 0x019172).
  hurt box    = hurt table k + 8 * id; push box = push table + 8 * id; attack record = attack table + 32 * id.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BoxLayout:
    player_dir: int
    player_schemes: int
    projectile_dir: int
    projectile_schemes: int
    dir_hurt: tuple[int, int, int]
    dir_push: int
    dir_attack: int
    rec_hurt_set: int
    rec_attack_id: int
    scheme_stride: int
    hurt_stride: int
    attack_stride: int
    damage_table: int
    damage_row: int
    damage_level_mask: int


KEYS = ("player_dir", "player_schemes", "projectile_dir", "projectile_schemes", "dir_hurt", "dir_push", "dir_attack",
        "rec_hurt_set", "rec_attack_id", "scheme_stride", "hurt_stride", "attack_stride", "damage_table", "damage_row",
        "damage_level_mask")


def layout_from_pack(pack) -> BoxLayout:
    """the [move_box] section of games/<id>/game.toml; a missing key raises (never defaulted)."""
    v = {k: pack.get("move_box." + k) for k in KEYS}
    v["dir_hurt"] = tuple(v["dir_hurt"])
    return BoxLayout(**v)


def u16(rom, a):
    return int.from_bytes(rom[a:a + 2], "big")


def s16(rom, a):
    return int.from_bytes(rom[a:a + 2], "big", signed=True)


def u32(rom, a):
    return int.from_bytes(rom[a:a + 4], "big")


@dataclass(frozen=True)
class Tables:
    directory: int
    schemes: int
    hurt: tuple[int, int, int]
    push: int
    attack: int


def tables(rom, lay: BoxLayout, index: int, resolver: str) -> Tables:
    """the box tables an object with this index uses; resolver 'player' (char id) or 'projectile' (+0x9C)."""
    d_base, s_base = {"player": (lay.player_dir, lay.player_schemes),
                      "projectile": (lay.projectile_dir, lay.projectile_schemes)}[resolver]
    d = u32(rom, d_base + 4 * index)
    return Tables(d, u32(rom, s_base + 4 * index), tuple(d + s16(rom, d + o) for o in lay.dir_hurt),
                  d + s16(rom, d + lay.dir_push), d + s16(rom, d + lay.dir_attack))


def frame_ids(rom, lay: BoxLayout, record: int) -> tuple[int, int]:
    """(hurt_set, attack_id) of one frame record."""
    return s16(rom, record + lay.rec_hurt_set), rom[record + lay.rec_attack_id]


def scheme(rom, lay: BoxLayout, t: Tables, hurt_set: int) -> tuple[int, int, int, int]:
    """(hurt id 0, hurt id 1, hurt id 2, push id) -- the four bytes 0x027F02 copies to +0x94..+0x97."""
    a = t.schemes + lay.scheme_stride * hurt_set
    return rom[a], rom[a + 1], rom[a + 2], rom[a + 3]


def box(rom, a) -> tuple[int, int, int, int]:
    """(x offset, y offset, x radius, y radius) at a."""
    return s16(rom, a), s16(rom, a + 2), u16(rom, a + 4), u16(rom, a + 6)


def damage_rows(rom, lay: BoxLayout) -> list[list[int]]:
    """the damage table: row = damage byte & level mask, column = the attacker's scaling column (0x018BA4)."""
    n = lay.damage_level_mask + 1
    return [list(rom[lay.damage_table + r * lay.damage_row:lay.damage_table + (r + 1) * lay.damage_row])
            for r in range(n)]

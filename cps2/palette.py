"""CPS2 palette words: colour decode, which word a sprite pixel is drawn in, and the ROM <-> palette-RAM offset.

CPS2-general rules, measured on VSAV (the control) -- a game whose palettes differ must not inherit these silently:
per-game numbers (where the palettes live) come from the game pack's [palette] section, read with `pack.get`
(absent raises).

THE RULES [MEASURED, 2026-10-04 -- wiki "VSAV Palettes -- Every Palette in the ROM, Named"]
  * A palette WORD is 0xBRGB: brightness nibble B (0 in ROM, F in palette RAM), then 4-bit R, G, B. Shown here as
    each nibble x 17 (brightness ignored), the convention every gouki page uses.
  * A ROM palette LINE is 16 words: word 0 is a header (a counter-like word) and is never drawn; words 1..15 are the
    colours.
  * Hardware palette RAM holds the line WITHOUT the header: RAM entry k = ROM word k + 1, and RAM entry 15 is the
    transparent one. [MEASURED: of 523 distinct RAM slot contents, 403 equal a ROM line at that offset, none at
    offset 0 -- probes/nbneo/palette-census.lua + tools/vsav_palette_census.py.]
  * A tile pixel of decoded index v (cps2/gfx.py tile_pixels; v = raw nibble ^ 0xF, 0 = empty) is drawn in ROM word
    (16 - v) % 16 -- i.e. pen p = raw = v ^ 0xF reads RAM entry p. The one assumption: the decoder's raw nibble is
    the hardware pen (empty tiles decode to raw 15, the transparent pen, which fits).
"""
from __future__ import annotations

TRANSPARENT_INDEX = 0          # decoded index of an empty pixel (cps2/gfx.py)
TRANSPARENT_RAM_ENTRY = 15     # the palette-RAM entry the hardware never draws
LINE_WORDS = 16                # words per palette line (ROM and RAM alike)


def rom_word_for_index(v: int) -> int:
    """the ROM palette word a pixel of decoded index v is drawn in; 0 (the header) for an empty pixel."""
    return (16 - v) % 16


def rom_word_for_ram_entry(k: int) -> int:
    """palette RAM entry k holds ROM word k + 1 (the ROM line carries a header word first)."""
    return k + 1


def words(hex_words: str) -> list[int]:
    """'0123ABCD...' (4 hex digits per word, as stored in gouki's JSON) -> list of ints."""
    return [int(hex_words[i:i + 4], 16) for i in range(0, len(hex_words), 4)]


def rgb(word: int) -> tuple[int, int, int]:
    """0xBRGB -> (r, g, b), each nibble x 17; the brightness nibble is ignored."""
    return (((word >> 8) & 0xF) * 17, ((word >> 4) & 0xF) * 17, (word & 0xF) * 17)


def ram_entry_for_index(v: int) -> int:
    """the palette-RAM entry a pixel of decoded index v reads: 15 - v (= raw nibble = v ^ 0xF). [MEASURED for sprites
    (tools/obj_draw_order.py) and scroll tiles (cps2/scroll.py) against the emulator's picture.]"""
    return TRANSPARENT_RAM_ENTRY - v


def rgb_hw(word: int) -> tuple[int, int, int]:
    """0xBRGB as the hardware shows it, brightness applied: c * 0x11 * (0x0F + 2B) // 0x2D [SOURCE FBNeo cps_pal.cpp
    CpsPalUpdate]. Equals `rgb` when B = F, as palette RAM normally holds it."""
    bright = 0x0F + ((word >> 12) << 1)
    return tuple(((word >> s) & 0xF) * 0x11 * bright // 0x2D for s in (8, 4, 0))


def colour_for_index(line: list[int], v: int) -> tuple[int, int, int] | None:
    """the colour a pixel of decoded index v takes from ROM line `line` (16 words); None if the pixel is empty."""
    if v == TRANSPARENT_INDEX:
        return None
    return rgb(line[rom_word_for_index(v)])


def colours_key(rom_line: list[int]) -> tuple[int, ...]:
    """the 15 drawn colours of a ROM line (words 1..15), low 12 bits -- the key a palette-RAM content is matched on."""
    return tuple(w & 0xFFF for w in rom_line[1:16])


def ram_key(ram_slot: list[int]) -> tuple[int, ...]:
    """the same key from a palette-RAM slot (entries 0..14 = ROM words 1..15; brightness F stripped)."""
    return tuple(w & 0xFFF for w in ram_slot[0:15])

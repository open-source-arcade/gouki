"""capcomcolors.neocities.org -- an external, human-made palette reference,
matched back against the ROM so it can be used as evidence rather than as a
picture.

WHAT THE SOURCE IS. One person's documentation site. Each CPS2 fighter gets
a page laying out every character's selectable colours as a grid of sprite
GIFs. For SFA3 that grid is 33 characters x {X,A,V}-ism x {Any Punch, Any
Kick} = 198 cells -- exactly the shape PalMod's own per-character collection
groups take (`X-Ism Punch`, `X-Ism Kick`, ...), which is the first reason to
take it seriously.

WHY IT IS MACHINE-USABLE. The GIFs were produced from real palettes, and
they kept the quantisation: in 160 of the 197 SFA3 images every colour-table
channel is `n << 4` for some 4-bit `n` -- i.e. CPS2 RGB444 recovered exactly,
not resampled. Those 160 can be compared to ROM bytes directly. The other 37
(Fei Long and Dee Jay worst) have been re-saved at some point and carry
off-grid channels; they are reported, never silently matched.

WHAT IT IS NOT. It is a second source, not an oracle. Nothing here decides
an identification on its own; where the site and the ROM disagree that is
recorded as a disagreement. Two properties of the SITE data are relied on
and both are checked rather than assumed:

  - a GIF's colour table is OPTIMISED -- colours the sprite does not use are
    dropped. So the site set is a SUBSET of the ROM line, never equal to it,
    and matching tests subset containment in that direction only.
  - table ORDER is the encoder's, not the palette's. Only the colour SET
    carries information here; no index mapping is read off these files.

    GOUKI_CAPCOMCOLORS=/path/to/mirror   overrides the search.

Stdlib only. Reads the mirror read-only; never writes into it.
"""
from __future__ import annotations

import collections
import os
import re
import struct
from pathlib import Path

from cps2.gamepack import repo_root

# The mirror root is the directory holding the per-game pages. Two markers,
# so a stray directory with one unrelated file cannot match (cps2.roms takes
# the same precaution for ROM directories, for the same reason).
_BANNER = "capcomcolorsbanner.png"   # identifies the mirror itself

# The encoder adds these to the table as page chrome; they are not evidence
# of a palette colour and are dropped before matching. 0xFFF is genuinely a
# palette colour in many lines too -- which is exactly why it is only ever
# ALLOWED to be missing from a ROM window, never REQUIRED to be present.
CHROME = frozenset({0x000, 0xFFF})

# The palette-table layout used to be declared here as module constants.
# It is not CPS2-general: a palette LINE is 16 words in any CPS2 game, but
# how many lines make a group and how many groups make a character is a
# property of one game's palette table -- SFA3 has 3 ISMs x 2 buttons
# because SFA3 has ISMs. It now lives in games/<id>/game.toml's
# [capcomcolors], so VSAV cannot silently inherit SFA3's shape.


def layout(pack) -> dict:
    """This game's palette-table geometry, from its pack.

    Raises MissingField for a game that has not declared one -- which is the
    correct answer, not a reason to fall back on SFA3's."""
    return {
        "page": pack.get("capcomcolors.page"),
        "line_stride": pack.get("capcomcolors.line_stride"),
        "group_stride": pack.get("capcomcolors.group_stride"),
        "block_stride": pack.get("capcomcolors.block_stride"),
        "group_order": [tuple(pair) for pair in pack.get("capcomcolors.group_order")],
    }


def group_label(ism: str, button: str) -> str:
    """("X", "Any Punch") -> "X-Ism Punch" -- the name PalMod's own collection
    groups use, so the two sources' labels can be compared directly."""
    return "%s-Ism %s" % (ism, button.split()[-1])


def find_mirror(page: str) -> Path:
    """The mirror root, identified by its banner AND the requested game's
    page -- two markers, so a stray directory holding one unrelated file
    cannot match (cps2.roms takes the same precaution, for the same
    reason). `page` comes from the pack, not from a hardcoded SFA3 name."""
    override = os.environ.get("GOUKI_CAPCOMCOLORS")
    if override:
        path = Path(override)
        if not path.is_dir():
            raise FileNotFoundError(f"GOUKI_CAPCOMCOLORS={override} is not a directory")
        return path
    bases = [repo_root().parent, Path.home() / "dev", Path.home() / "dev" / "anita"]
    seen = set()
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            for cand in (child, child / "capcomcolors.neocities.org"):
                if cand in seen or not cand.is_dir():
                    continue
                seen.add(cand)
                if (cand / _BANNER).exists() and (cand / page).exists():
                    return cand
    raise FileNotFoundError(
        f"could not locate a capcomcolors mirror containing {_BANNER} and {page}. "
        "Set GOUKI_CAPCOMCOLORS to point at one."
    )


# ---------------------------------------------------------------------------
# GIF global colour table
# ---------------------------------------------------------------------------
# Only the header and the global colour table are read -- never the LZW pixel
# stream. Everything this module claims rests on colour SETS, so the pixels
# carry nothing it uses, and a decoder it does not need is a decoder that
# cannot be wrong.

def gif_colour_table(path: Path) -> list[tuple[int, int, int]]:
    blob = path.read_bytes()
    if blob[:3] != b"GIF":
        raise ValueError(f"{path.name}: not a GIF")
    packed = blob[10]
    if not packed & 0x80:
        raise ValueError(f"{path.name}: no global colour table")
    n = 2 << (packed & 7)
    table = blob[13:13 + 3 * n]
    return [tuple(table[i * 3:i * 3 + 3]) for i in range(n)]


def is_nibble_exact(entry: tuple[int, int, int]) -> bool:
    """True when every channel is `n << 4` -- i.e. this colour survived from
    RGB444 without resampling. 255 is accepted for 0xF: the encoder writes
    pure white as 0xFF, not 0xF0, when white is page chrome."""
    return all(c % 16 == 0 or c == 255 for c in entry)


def to_rgb444(entry: tuple[int, int, int]) -> int:
    value = 0
    for channel in entry:
        value = (value << 4) | (15 if channel == 255 else channel >> 4)
    return value


# ---------------------------------------------------------------------------
# the SFA3 page
# ---------------------------------------------------------------------------

_SECTION = re.compile(
    r'<tr id="([^"]+)">\s*<td[^>]*colspan="3"[^>]*>.*?<font[^>]*>([^<]+)</font>', re.S)
_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
_CELL = re.compile(r'<img src="(alpha[^"]+)"\s*>\s*<p>([^<]*)</p>')


def parse_page(html: str) -> list[dict]:
    """One record per grid cell: character, ism, button, gif filename.

    The page nests a per-character table inside each section, and the three
    columns are X / A / V in that order (the header row's own cells say so,
    and are read here rather than assumed)."""
    marks = [(m.start(), m.group(1), m.group(2).strip()) for m in _SECTION.finditer(html)]
    out = []
    for i, (pos, anchor, name) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(html)
        block = html[pos:end]
        isms = re.findall(r'<font[^>]*>([XAV])-ism</font>', block, re.I)
        isms = isms if len(isms) == 3 else ["X", "A", "V"]
        for row in _ROW.findall(block):
            cells = _CELL.findall(row)
            if len(cells) != 3:
                continue
            for ism, (gif, button) in zip(isms, cells):
                out.append({"anchor": anchor, "character": name, "ism": ism,
                            "button": button.strip(), "gif": gif})
    return out


# ---------------------------------------------------------------------------
# matching site colour sets back to ROM palette lines
# ---------------------------------------------------------------------------

def rom_words(image: bytes) -> list[int]:
    """The maincpu image as 12-bit colour words. Big-endian: the palette
    region is 68000-order in the decrypted image. (PalMod keys its own
    offsets to the raw sz3.09c file, which is that region byte-swapped per
    word -- reading THAT order here yields garbage, and this is the single
    easiest way to get a plausible-looking wrong answer out of this file.)"""
    return [w & 0xFFF for w in struct.unpack(">%dH" % (len(image) // 2), image)]


def build_index(words: list[int]) -> dict[int, list[int]]:
    index = collections.defaultdict(list)
    for i, w in enumerate(words):
        index[w].append(i)
    return index


def match_line(colours: frozenset[int], words: list[int], index: dict,
               tolerance: int = 2) -> tuple[list[int], int | None]:
    """Byte offsets of every palette LINE whose 15 colour words contain the
    site's colour set, allowing `tolerance` site colours to be absent.

    The tolerance is not slack for a weak match -- it absorbs the handful of
    site colours that drifted by one nibble step when an image was re-saved
    (`08E` where the ROM holds `09F`). Matches are returned grouped by how
    many colours were missing, best first, so a caller can tell an exact hit
    from a tolerated one.

    Candidate positions come from the three RAREST colours in the set; a
    window is only considered if the line it implies is word-aligned to the
    palette lattice (`offset % 8 == 2`, the invariant that holds across both
    games' whole palette regions)."""
    probes = sorted(colours, key=lambda c: len(index.get(c, ())))[:3]
    starts = set()
    for probe in probes:
        for pos in index.get(probe, ()):
            for j in range(0, 15):
                start = pos - j
                if start >= 1 and ((start - 1) * 2) % 8 == 2:
                    starts.add(start)
    scored = []
    for start in starts:
        missing = len(colours - set(words[start:start + 15]))
        if missing <= tolerance:
            scored.append((missing, (start - 1) * 2))
    if not scored:
        return [], None
    scored.sort()
    best = scored[0][0]
    return sorted(o for m, o in scored if m == best), best


# ---------------------------------------------------------------------------
# Select-screen portraits
# ---------------------------------------------------------------------------
# The mirror carries one select-screen portrait per character
# (`sfa3-<slug>.gif`, 302x160). These are the SITE's images, not ROM-derived
# art: nothing in this repo decodes SFA3's portrait tiles yet. They are used
# purely as recognisable furniture for choosing a character, never as
# evidence, and any page embedding them should say where they came from.

def portrait_slug(character: str) -> str:
    """A character name as this mirror files it.

    The rule is "lowercase, drop everything that is not a letter" -- Chun-Li
    -> chunli, E. Honda -> ehonda. Where a name carries BOTH the game's word
    and PalMod's, as this repo's answers do (`Gouki (Akuma)`,
    `Balrog (Boxer)`), only the leading word is used, because that is the one
    the site files under -- EXCEPT that the site is inconsistent about which
    of the two it picks, so `portrait_slug` returns the leading word and
    `portrait_path` also tries the parenthesised one. `Gouki (Akuma)` files
    as gouki, the leading word; `Balrog (Boxer)` files as boxer, the
    parenthesised one. Trying both is the only rule that fits both."""
    head = character.split("(")[0]
    return "".join(c for c in head.lower() if c.isalpha())


def portrait_slug_alt(character: str) -> str | None:
    """The parenthesised alias as a slug, or None when there is not one."""
    if "(" not in character:
        return None
    inner = character.split("(", 1)[1].split(")")[0]
    slug = "".join(c for c in inner.lower() if c.isalpha())
    return slug or None


def portrait_path(mirror: Path, game_prefix: str, character: str) -> Path | None:
    """The portrait file for `character`, or None if the mirror has none.

    Matched against the files that EXIST, through `cps2.names.resolve` -- the
    one place this repo reconciles the four naming systems. An earlier version
    built one slug and tried it: when the viewer began naming characters from
    the ROM ("Ken Masters", "Edmond Honda") instead of from the human answers
    ("Ken", "E. Honda"), 9 of 22 portraits silently vanished, because a
    missing portrait renders as a plain name rather than an error.

    None is a real answer -- never a fallback onto somebody else's face."""
    from cps2 import names

    available = {}
    for path in mirror.glob(f"{game_prefix}-*.gif"):
        slug = path.stem[len(game_prefix) + 1:]
        if slug.isalpha():
            available[slug] = path
    hit = names.resolve(character, available)
    return available.get(hit) if hit else None

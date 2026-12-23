"""Character names, and the one place they are reconciled.

FOUR SOURCES NAME THE SAME 28 PEOPLE DIFFERENTLY, and none of them is wrong:

    the human answers      Ryu   Ken            Gouki (Akuma)  E. Honda
    PalMod / capcomcolors  Ryu   Ken Masters    Akuma          Edmond Honda
    the capcomcolors site  ryu   ken            gouki          ehonda
    the game itself        Ryu   Ken            Gouki          E.Honda

Every consumer that crossed two of those grew its own matcher, and each one
failed differently and QUIETLY:

  - a JS prefix match bound palettes to characters and found nothing for 9 of
    20, falling back to "keep the previous palette" -- a page that looked
    correct while showing the wrong character's colours;
  - a portrait lookup built one slug and tried it, so when the viewer started
    naming characters from the ROM instead of from the human answers, 9 of 22
    portraits vanished and rendered as plain names;
  - `_NAME_ALIASES`, `_PORTRAIT_ALIASES`, `SFA3_DISPLAY_TO_PALMOD_CHARACTER`
    and `PALETTE_HINT` each held a fragment of the same table.

That is the same defect this repo has now hit five times: one fact, several
homes, updated in one. This module is the single home. It matches by NAME
SHAPE, and callers that need to match against a set of real strings pass
that set in, so a match is always against something that exists rather than
against a slug someone hoped existed.

Stdlib only, and deliberately game-agnostic: nothing here knows SFA3's
roster. The alias table below is the only SFA3-specific content, and it is
small on purpose -- everything that merely abbreviates is handled by the
prefix rule instead of being listed.
"""
from __future__ import annotations


def normalise(name: str) -> str:
    """Lowercase letters and digits only. `E. Honda` -> `ehonda`."""
    return "".join(c for c in name.lower() if c.isalnum())


def variants(name: str) -> list[str]:
    """Every normalised form a name might be filed under, most specific first.

    `Gouki (Akuma)` yields `gouki`, `akuma`, `goukiakuma` -- the leading word,
    the parenthesised alternative, and the whole string. A two-name answer is
    the common case here precisely because the sources disagree, and which
    half a given source filed under is not predictable: the capcomcolors site
    files `Gouki (Akuma)` under its LEADING word but `Balrog (Boxer)` under
    the PARENTHESISED one."""
    out = [normalise(name.split("(")[0])]
    if "(" in name:
        inner = name.split("(", 1)[1].split(")")[0]
        if normalise(inner):
            out.append(normalise(inner))
    whole = normalise(name)
    if whole not in out:
        out.append(whole)
    return [v for v in out if v]


# Only where a name genuinely DIFFERS rather than abbreviating. "Ken Masters"
# is not here: `kenmasters` starts with `ken`, so the prefix rule matches it.
# Keeping this table minimal is the point -- every entry is a fact somebody
# had to look up, and a long table is a table that goes stale.
ALIASES: dict[str, str] = {
    "akuma": "gouki",        # PalMod says Akuma; the game and the site say Gouki
    "gouki": "akuma",
    "balrog": "boxer",       # the game's name for Balrog is Boxer
    "boxer": "balrog",
    "vega": "claw",
    "claw": "vega",
    "mbison": "bison",
    "ehonda": "edmondhonda",
    "edmondhonda": "ehonda",
}

MIN_PREFIX = 3   # below this, a prefix match is a coincidence, not a name


def resolve(name: str, available) -> str | None:
    """The member of `available` that names the same character, or None.

    `available` is any iterable of real strings -- block names, filename
    slugs, roster entries. Matching against what EXISTS is the whole design:
    the failures this module replaces all came from constructing a name and
    assuming it was there.

    Order: exact normalised match, then alias, then the LONGEST candidate
    where one normalised form is a prefix of the other. Longest-first so a
    short entry cannot shadow a better one, and `MIN_PREFIX` so `Gen` cannot
    swallow `Gen...` by accident.

    None is a real answer and callers must handle it. It is never a licence
    to fall back on a different character."""
    by_norm = {}
    for item in available:
        by_norm.setdefault(normalise(item), item)

    cands = variants(name)
    for cand in cands:
        if cand in by_norm:
            return by_norm[cand]
    for cand in cands:
        alias = ALIASES.get(cand)
        if alias and alias in by_norm:
            return by_norm[alias]
    for cand in cands:
        hits = [n for n in by_norm
                if len(n) >= MIN_PREFIX and len(cand) >= MIN_PREFIX
                and (n.startswith(cand) or cand.startswith(n))]
        if hits:
            return by_norm[max(hits, key=len)]
    return None

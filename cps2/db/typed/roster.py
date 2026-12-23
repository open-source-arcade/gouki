"""character: one row per char_id, keyed by the id the game's own tables use.

THE CHAR_ID TRAP. A raw byte read of the live char_id (nbneo's work-RAM view is byte-swapped) reports Bulleta (0)
for every character, so ids must come from the exported ROM tables (games/<id>/anims.json), never from a raw RAM
read. The roster's non-character ids (VSAV 0x0B Random Select) come from the pack's [roster] section and are rows
with is_character = 0, so "every character" is a WHERE clause, not a guess.
"""
import re

from . import builder, hexint, insert

SCHEMA = """
CREATE TABLE character (
    game         TEXT NOT NULL,
    char_id      INTEGER NOT NULL,
    name         TEXT NOT NULL,
    prefix       TEXT,
    slug         TEXT,               -- name lower-cased, non-alphanumerics to '-' (the frames/ and wiki file names)
    page         INTEGER,            -- the character's graphics page (anims.json), NULL when not exported
    is_character INTEGER NOT NULL,
    evidence     TEXT NOT NULL,
    source_path  TEXT NOT NULL,
    PRIMARY KEY (game, char_id)
);
"""


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@builder("roster", SCHEMA, ("character",), order=10)
def build(conn, pack, ctx):
    src = "games/%s/anims.json" % pack.id
    anims = ctx.doc(src)
    rows = []
    if anims:
        for name, c in anims["characters"].items():
            rows.append({"game": pack.id, "char_id": c["char_id"], "name": name, "prefix": c.get("prefix"),
                         "slug": slug(name), "page": hexint(c.get("page")), "is_character": 1,
                         "evidence": "ROM", "source_path": src})
    ids = pack.opt("roster.non_character_ids") or []
    names = pack.opt("roster.non_character_names") or []
    for cid, nm in zip(ids, names):
        rows.append({"game": pack.id, "char_id": cid, "name": nm, "prefix": None, "slug": slug(nm), "page": None,
                     "is_character": 0, "evidence": "WIKI",
                     "source_path": pack.get("roster.non_character_source")})
    insert(conn, "character", rows)

"""gouki's fact database: every tracked file, parsed and typed, in one SQLite file -- a READ-ONLY BUILD ARTIFACT.

The JSON / TOML / Lua / .tid / Python-table files stay the source of truth. This package reads them into
.cache/gouki.sqlite (git-ignored, never committed, never edited and synced back) so that consumers stop
re-implementing the same joins. Rebuild it; never patch it.

    layer 0  file            the exact bytes of every `git ls-files` path (nothing interpreted, nothing lost)
    layer 1  doc, tiddler,   every structured file parsed generically (JSON functions answer path queries);
             claim, code_table, census_line, file_importer
    layer 2  character, palette, animation, frame, piece, move, interaction, ...   typed tables per game, each a
             convenience view of layer 1, each row carrying `evidence` and `source_path`

Composable pieces: `core` (schema + layer 0 + build driver), `importers/` (one module per source KIND, registered
by decorator, each CLAIMING the tracked files it reads -- an unclaimed tracked file fails the check), `typed/`
(one module per DOMAIN, each a pure f(conn, pack, ctx), game specifics only through the game pack), `roundtrip`
(the lossless verifier). The CLI is tools/db_build.py.
"""
from .core import DEFAULT_PATH, build  # noqa: F401

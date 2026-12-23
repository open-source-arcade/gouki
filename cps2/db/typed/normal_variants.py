"""Close normals and command normals, as the ROM decides them -- typed from games/<id>/normal-variants.json
(tools/vsav_normal_variants.py).

  normal_variant   one row per character, discriminator site and button: the mechanism (distance: a per-strength
                   threshold against +0x130; forward: +0x103 == 2), the threshold, the two animation slots and
                   addresses, and `versions` (same_anim / same_frames / timing / different). A button has a close or
                   command normal when versions is 'different' or 'timing'.
  normal_variant_wiki  per character the decode's close-normal buttons beside the community-wiki seed's

  -- every close normal the ROM defines, with its distance threshold
  SELECT c.name, v.button, v.threshold FROM normal_variant v JOIN character c USING (game, char_id)
   WHERE v.kind = 'distance' AND v.versions IN ('different', 'timing') ORDER BY c.name, v.button;
"""
from . import builder, hexint, insert

SRC = "games/%s/normal-variants.json"
SCHEMA = """
CREATE TABLE normal_variant (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, kind TEXT NOT NULL,    -- distance | forward
    site INTEGER NOT NULL,              -- the discriminator instruction (cmp.w $130(a6),d1 / cmpi.b #2,$103(a6))
    button TEXT NOT NULL,
    threshold INTEGER,                  -- distance only: +0x130 at or below it plays the close version
    slot INTEGER, anim INTEGER,         -- the variant: close (distance) or command (forward)
    other_slot INTEGER, other_anim INTEGER,   -- the far (distance) or neutral (forward) version
    versions TEXT NOT NULL,             -- same_anim | same_frames | timing | different
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id, site, button));
CREATE TABLE normal_variant_wiki (
    game TEXT NOT NULL, char_id INTEGER NOT NULL, rom_close TEXT NOT NULL, rom_command TEXT NOT NULL,
    wiki_close TEXT,                    -- NULL: the seed has no row set for the character
    agrees INTEGER,                     -- rom_close == wiki_close; NULL when the seed is absent
    evidence TEXT NOT NULL, source_path TEXT NOT NULL, PRIMARY KEY (game, char_id));
"""
TABLES = ("normal_variant", "normal_variant_wiki")


@builder("normal-variants", SCHEMA, TABLES, order=62)
def build(conn, pack, ctx):
    src = SRC % pack.id
    doc = ctx.doc(src)
    if doc is None:
        return
    rows, cmp_ = [], []
    for c in doc["characters"].values():
        cid = c["char_id"]
        for s in c["sites"]:
            for b in s.get("buttons", []):
                far = s["kind"] == "distance"
                rows.append({"game": pack.id, "char_id": cid, "kind": s["kind"], "site": hexint(s["at"]),
                             "button": b["button"], "threshold": b.get("threshold"),
                             "slot": b["close_slot"] if far else b["slot"],
                             "anim": hexint(b["close_anim"] if far else b["anim"]),
                             "other_slot": b["far_slot"] if far else b["slot"] - 1,
                             "other_anim": hexint(b["far_anim"] if far else b["neutral_anim"]),
                             "versions": b["versions"], "evidence": "ROM", "source_path": src})
        wiki = c.get("wiki_close_normals")
        cmp_.append({"game": pack.id, "char_id": cid, "rom_close": ",".join(c["close_normals"]),
                     "rom_command": ",".join(c["command_normals"]),
                     "wiki_close": None if wiki is None else ",".join(wiki),
                     "agrees": None if c["agrees_with_wiki"] is None else int(c["agrees_with_wiki"]),
                     "evidence": "ROM", "source_path": src})
    insert(conn, "normal_variant", rows)
    insert(conn, "normal_variant_wiki", cmp_)

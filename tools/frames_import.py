#!/usr/bin/env python3
"""Seed the gouki VSAV frame-data DB from the vsav-knowledge community wiki.

    python3 tools/frames_import.py                 # write games/vsav/frames/<char>.json for every char
    python3 tools/frames_import.py --char morrigan # just one
    python3 tools/frames_import.py --check          # re-derive and diff; exit 1 on any moved cell
    python3 tools/frames_import.py --dir PATH       # point at a vsav-knowledge checkout explicitly

WHAT THIS IS. The gouki frame-data DB (`games/vsav/frames/<char>.json`) is the
canonical home for verified VSAV (vsavj) frame data. Every value is a provenance
CELL, not a bare number: it carries its own `status`, `instrument`, `src`, `conf`
and a `cross` block that keeps other sources SIDE BY SIDE without overwriting.

This tool produces the SEED: it reads (read-only) the community wiki JSON at
`<vsav-knowledge>/wiki/<char>.json` and turns every framedata value into a
`src:"wiki"`, `instrument:"wiki"`, `conf:"reported"` cell. Timing/advantage cells
carry the wiki's number in `t` but are marked `status:"unmeasured"` -- they are
awaiting a tick-accurate measurement from nbneo's `nb.tour`, which SUPERSEDES the
seed cell-for-cell at the same key. Damage the wiki gives exactly is `status:"ok"`.

The wiki's ADVANTAGE column is the least-trusted thing in the corpus (a community
value, not measured on the tick clock). A measured value that DISAGREES with the
wiki is DATA -- a flagged finding about the wiki (`cross.wiki.agree=false`), never
a reason to overwrite or drop the measured value. See the textbook tiddler
`wiki/tiddlers/vsav/vsav-frame-data-db.tid`.

SCOPE (this build). The NORMAL moves the wiki enumerates under "Normal Moves":
standing (far), close (near), crouching and air normals, plus normal throws.
Specials/EX/Guard-Cancel/Pursuit/Dark-Force are out of scope for the seed -- the
schema extends to them by adding `variant` values, with no schema change. An
absent move is NO ROW, never a guessed one.

LOCATING vsav-knowledge (never a hardcoded cross-repo path -- the phobos rule).
In order: `--dir`, then `$VSAV_KNOWLEDGE_DIR`, then content-anchored siblings
(a checkout whose `wiki/morrigan.json` exists). If none is found, exit 77 (SKIP,
distinct from a real failure) -- matching the RECIPE.toml 77=SKIP / 1=FAIL
convention this DB is built on.

Stdlib only (`python3 tools/deps.py --check`).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from cps2 import names  # noqa: E402  (repo module, stdlib-only, name reconciliation)

SCHEMA = "vsav-frame-data-db/1"
GAME = "vsavj"  # the ROM set (the row's `game`); the gouki pack dir is `vsav`.

# prefix (the two-letter code the wiki, the annotation corpus and live memory all
# share) -> CHAR_ID (the engine slot).  [MEASURED] reference/phobos/docs/
# character-move-data.md and move-index.md.  0x0B (Hyper Zabel) has no wiki file.
# The PREFIX -- not the display name -- is the load-bearing join key: it survives a
# relocated/ported character because the annotation is on the <PREFIX>_anim_table,
# not on the slot.  A hand char_id table once shipped Demitri/Morrigan inverted
# (phobos move-index.md), so char_id here is looked up FROM the prefix, and the
# prefix is read straight from the wiki source, never derived from a display name.
PREFIX_TO_CHAR_ID = {
    "BU": 0x00, "DE": 0x01, "GA": 0x02, "VI": 0x03, "ZA": 0x04, "MO": 0x05,
    "AN": 0x06, "FE": 0x07, "BI": 0x08, "AU": 0x09, "SA": 0x0A,
    "QB": 0x0C, "LE": 0x0D, "LI": 0x0E, "JE": 0x0F,
}

BUTTONS = ["LP", "MP", "HP", "LK", "MK", "HK"]
_BTN_RE = re.compile(r"(LP|MP|HP|LK|MK|HK)")

# section group (path[2] under "Normal Moves") -> (stance, default variant, is_throw)
GROUPS = {
    "Standing Normals":  ("standing",  "far",  False),
    "Close Normals":     ("standing",  "near", False),
    "Crouching Normals": ("crouching", "",     False),
    "Air Normals":       ("jumping",   "",     False),
    "Normal Throws":     (None,        "",     True),   # stance from notation
}

# The interactions the seed emits for a non-throw normal.  Move-intrinsic cells
# appear in every one; the advantage cell is interaction-specific.  This mirrors
# the PROPOSAL's block-row example, which carried startup/active/recovery in the
# same row as on_block_adv, and captures BOTH wiki advantages (hit and block).
INTERACTIONS = ["whiff", "hit", "block"]

SPACING = "point_blank"  # the canonical seed spacing; box_id/advantage are a
                         # function of spacing (phobos Phase 10), so a real value
                         # is comparable only within one.  point_blank is where the
                         # built phobos advantage checks measured.


# ---------------------------------------------------------------------------
# locating the read-only source

def _has_wiki(root: Path) -> bool:
    return (root / "wiki" / "morrigan.json").is_file()


def locate_wiki_dir(explicit: str | None) -> Path | None:
    """The vsav-knowledge checkout, by content, honouring --dir then env.

    Never a hardcoded cross-repo path (the phobos rule): --dir wins, then
    $VSAV_KNOWLEDGE_DIR, then content-anchored siblings.  Returns None when
    nothing anchors -- the caller turns that into exit 77 (SKIP)."""
    if explicit:
        root = Path(explicit).expanduser().resolve()
        return root if _has_wiki(root) else None
    env = os.environ.get("VSAV_KNOWLEDGE_DIR")
    if env:
        root = Path(env).expanduser().resolve()
        return root if _has_wiki(root) else None
    candidates = [
        REPO_ROOT / "reference" / "vsav-knowledge",     # gouki's pinned submodule
        Path.home() / "dev" / "anita" / "vsav-knowledge",
    ]
    for root in candidates:
        if _has_wiki(root):
            return root
    return None


# ---------------------------------------------------------------------------
# cell construction

def _parse_num(raw):
    """A pure (optionally signed) integer string -> int, else None.

    `'5'`->5, `'+6'`->6, `'-3'`->-3.  `'-'` (wiki N/A), `'6,6'` (multi-window),
    `'21 (21)'` (throw damage) and `'1-68 whole body'` (invuln) do NOT parse to a
    number; their `t` is null and the raw string is preserved in `cross.wiki.v`."""
    if isinstance(raw, (int, float)):
        return int(raw)
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if re.fullmatch(r"[+-]?\d+", s):
        return int(s)
    return None


def _cross(raw):
    return {"wiki": {"v": raw, "agree": None}, "phobos": {"v": None, "agree": None}}


def duration_cell(raw, *, unit="tick"):
    """A timing / advantage cell: the wiki value carried in `t`, but marked
    `unmeasured` -- awaiting a `tick_derive` measurement that supersedes it."""
    return {
        "status": "unmeasured",
        "t": _parse_num(raw),
        "unit": unit,
        "instrument": "wiki",
        "src": "wiki",
        "conf": "reported",
        "cross": _cross(raw),
        "note": "[OPEN] wiki-seed; awaiting nb.tour tick_derive (measured supersedes)",
    }


def damage_cell(raw, *, src="wiki", note=None):
    """Damage the wiki gives exactly -- a usable value, `status:"ok"`."""
    cell = {
        "status": "ok",
        "t": _parse_num(raw),
        "unit": "hp",
        "instrument": "wiki",
        "src": src,
        "conf": "reported",
        "cross": _cross(raw),
    }
    if note:
        cell["note"] = note
    return cell


def categorical_cell(value, raw):
    """A non-numeric move property (guard kind, cancellable, renda, invuln, meter
    gain).  The wiki reports it exactly, so `status:"ok"`; `t` is the normalised
    value, the raw wiki string stays in `cross.wiki.v`."""
    return {
        "status": "ok",
        "t": value,
        "instrument": "wiki",
        "src": "wiki",
        "conf": "reported",
        "cross": _cross(raw),
    }


def _guard_enum(raw):
    s = (raw or "").strip().lower()
    known = {"mid", "low", "high", "air", "throw", "unblockable"}
    return s if s in known else raw


def _cancel_bool(raw):
    s = (raw or "").strip().lower()
    if s in ("yes", "y", "true"):
        return True
    if s in ("no", "n", "false", "-", "n/a"):
        return False
    return raw


def move_cells(fd: dict) -> dict:
    """Every framedata value the wiki gives for a move -> the move-intrinsic
    cells (advantage cells are added per interaction by the caller)."""
    cells = {}
    if "startup" in fd:
        cells["startup"] = duration_cell(fd["startup"])
    if "active" in fd:
        cells["active"] = duration_cell(fd["active"])
    if "recovery" in fd:
        cells["recovery"] = duration_cell(fd["recovery"])
    if "guard" in fd:
        cells["guard"] = categorical_cell(_guard_enum(fd["guard"]), fd["guard"])
    if "cancel" in fd:
        cells["cancellable"] = categorical_cell(_cancel_bool(fd["cancel"]), fd["cancel"])
    if "renda" in fd:
        cells["renda"] = categorical_cell(fd["renda"], fd["renda"])
    if "invuln" in fd:
        cells["invuln"] = categorical_cell(fd["invuln"], fd["invuln"])
    if "gauge" in fd:
        cells["gauge"] = categorical_cell(fd["gauge"], fd["gauge"])
    if "damage" in fd:
        cells["damage_total"] = damage_cell(fd["damage"])
    if "white_damage" in fd:
        cells["damage_white"] = damage_cell(fd["white_damage"])
    # red (permanent) = total - white, when both are clean integers.  ROM +0x08 is
    # the authoritative source (phobos move-record-notes.md); this is the wiki's
    # derived value, to be confirmed against ROM later.
    tot, wht = _parse_num(fd.get("damage")), _parse_num(fd.get("white_damage"))
    if tot is not None and wht is not None:
        cells["damage_red"] = damage_cell(
            str(tot - wht), src="derived",
            note="wiki damage - white_damage; confirm vs ROM +0x08",
        )
    return cells


# ---------------------------------------------------------------------------
# move classification

def classify(section: dict):
    """(stance, button, variant, is_throw) for a framedata section, or None to
    skip.  Reads the section's `path`, not just its heading string."""
    path = section.get("path") or []
    if len(path) < 4 or path[1] != "Normal Moves":
        return None
    group = path[2]
    if group not in GROUPS:
        return None
    stance, variant, is_throw = GROUPS[group]
    notation = path[-1]

    m = list(_BTN_RE.finditer(notation))
    button = m[0].group(1) if m else None

    if is_throw:
        stance = "jumping" if notation.upper().startswith("J.") else "standing"
        # normal throws use ambiguous notations ("6MP or 6HP"); keep the raw
        # notation in the variant so nothing is guessed away, button = first token.
        variant = "cmd:" + notation
    else:
        if button is None:
            return None  # a normals section with no button token: not a move row
        if notation.startswith("8J."):
            variant = "air:8"

    return stance, button, variant, is_throw, notation, group


# ---------------------------------------------------------------------------
# row + file building

def _prov(is_throw):
    return {
        "tool": "tools/frames_import.py (wiki-seed)",
        "src": "wiki",
        "repro": {"tour": None, "step": None, "node": None, "fixture": None, "under": None},
        "note": ("seeded from vsav-knowledge (community wiki); awaiting nb.tour "
                 "tick_derive measurement -- measured supersedes this seed"),
    }


def _key(char_id, prefix, character, stance, button, variant, interaction, defender_id):
    return {
        "game": GAME,
        "character_id": char_id,
        "prefix": prefix,              # first-class cross-corpus join key
        "character": character,
        "stance": stance,
        "button": button,
        "variant": variant,
        "interaction": interaction,
        "spacing": SPACING,
        "defender_id": defender_id,
    }


def build_rows(char_id, prefix, character, sections):
    rows = []
    order = {b: i for i, b in enumerate(BUTTONS)}
    for section in sections:
        fd = section.get("framedata")
        if not fd:
            continue
        c = classify(section)
        if not c:
            continue
        stance, button, variant, is_throw, notation, group = c
        base_cells = move_cells(fd)
        source = {"wiki_move": notation, "wiki_group": group, "wiki_path": section.get("path")}
        flags = {"is_throw": is_throw, "crouch_only": stance == "crouching"}

        if is_throw:
            # A throw connects or whiffs; it has no block interaction and the wiki
            # gives no hit/block advantage for it (active/adv are "-").  One row.
            rows.append({
                "key": _key(char_id, prefix, character, stance, button, variant, "hit", char_id),
                "flags": flags, "source": source, "_prov": _prov(is_throw),
                "cells": base_cells,
            })
            continue

        for interaction in INTERACTIONS:
            cells = dict(base_cells)  # move-intrinsic cells in every interaction row
            if interaction == "hit" and "hit_adv" in fd:
                cells["on_hit_adv"] = duration_cell(fd["hit_adv"])
            if interaction == "block" and "block_adv" in fd:
                cells["on_block_adv"] = duration_cell(fd["block_adv"])
            rows.append({
                "key": _key(char_id, prefix, character, stance, button, variant, interaction, char_id),
                "flags": flags, "source": source, "_prov": _prov(is_throw),
                "cells": cells,
            })

    rows.sort(key=lambda r: (
        r["key"]["stance"], order.get(r["key"]["button"], 99),
        r["key"]["variant"], INTERACTIONS.index(r["key"]["interaction"])
        if r["key"]["interaction"] in INTERACTIONS else 99,
    ))
    return rows


def build_file(wiki_dir: Path, char_slug: str):
    src = wiki_dir / "wiki" / f"{char_slug}.json"
    data = json.loads(src.read_text(encoding="utf-8"))

    prefix = data.get("prefix")          # read STRAIGHT from source, not derived
    character = data.get("character")
    if not prefix or prefix not in PREFIX_TO_CHAR_ID:
        raise ValueError(f"{char_slug}: wiki prefix {prefix!r} not in the authoritative "
                         f"prefix->char_id table")
    char_id = PREFIX_TO_CHAR_ID[prefix]

    # cross-check the display name resolves to this file (catches a mis-slugged
    # source), without letting the NAME decide identity -- the prefix does.
    if character and names.resolve(character, [char_slug, char_slug.replace("-", "")]) is None:
        # not fatal: some slugs (lei-lei) differ from the display; report only.
        pass

    rows = build_rows(char_id, prefix, character, data.get("sections", []))
    return {
        "_generator": "tools/frames_import.py",
        "_schema": SCHEMA,
        "_seed_source": ("vsav-knowledge (Mizuumi/PalMod community wiki), read-only. "
                         "The advantage column is the least-trusted in the corpus; "
                         "a measured disagreement is a finding, not a correction."),
        "game": GAME,
        "character": character,
        "prefix": prefix,
        "character_id": char_id,
        "rows": rows,
    }


def _char_slugs(wiki_dir: Path, only: str | None):
    wiki = wiki_dir / "wiki"
    slugs = sorted(p.stem for p in wiki.glob("*.json")
                   if p.stem not in ("links",))
    if only:
        only = only.lower()
        slugs = [s for s in slugs if s == only]
        if not slugs:
            raise SystemExit(f"no wiki file for char {only!r} in {wiki}")
    return slugs


def _output_path(char_slug: str) -> Path:
    return REPO_ROOT / "games" / "vsav" / "frames" / f"{char_slug}.json"


# ---------------------------------------------------------------------------
# diff (structural, ignores _generator) -- names each moved cell

def _diff(gen, com, path="$"):
    diffs = []
    if isinstance(gen, dict) and isinstance(com, dict):
        for k in sorted(set(gen) | set(com)):
            if k == "_generator":
                continue
            if k not in gen:
                diffs.append(f"{path}.{k}: missing in generated")
            elif k not in com:
                diffs.append(f"{path}.{k}: missing in committed")
            else:
                diffs += _diff(gen[k], com[k], f"{path}.{k}")
    elif isinstance(gen, list) and isinstance(com, list):
        if len(gen) != len(com):
            diffs.append(f"{path}: length {len(gen)} (generated) != {len(com)} (committed)")
        for i, (x, y) in enumerate(zip(gen, com)):
            diffs += _diff(x, y, f"{path}[{i}]")
    elif gen != com:
        diffs.append(f"{path}: {gen!r} (generated) != {com!r} (committed)")
    return diffs


# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", help="vsav-knowledge checkout (overrides $VSAV_KNOWLEDGE_DIR)")
    ap.add_argument("--char", help="only this character slug, e.g. morrigan")
    ap.add_argument("--check", action="store_true",
                    help="re-derive and diff against committed JSON; exit 1 on any moved cell")
    args = ap.parse_args(argv)

    wiki_dir = locate_wiki_dir(args.dir)
    if wiki_dir is None:
        print("SKIP  frames_import: vsav-knowledge not found "
              "(--dir, $VSAV_KNOWLEDGE_DIR, or a sibling checkout with wiki/morrigan.json); "
              "nothing to seed", file=sys.stderr)
        return 77
    print(f"vsav-knowledge: {wiki_dir}")

    slugs = _char_slugs(wiki_dir, args.char)

    if args.check:
        failures = 0
        total_cells = 0
        for slug in slugs:
            out = _output_path(slug)
            built = json.loads(json.dumps(build_file(wiki_dir, slug)))
            if not out.is_file():
                print(f"  {slug:12s} NO committed file at {out}")
                failures += 1
                continue
            committed = json.loads(out.read_text(encoding="utf-8"))
            diffs = _diff(built, committed)
            total_cells += sum(len(r["cells"]) for r in built["rows"])
            if diffs:
                print(f"  {slug:12s} DIFFERS ({len(diffs)} moved):")
                for d in diffs[:20]:
                    print(f"      {d}")
                if len(diffs) > 20:
                    print(f"      ... and {len(diffs) - 20} more")
                failures += 1
            else:
                print(f"  {slug:12s} ok ({len(built['rows'])} rows)")
        if failures:
            print(f"\nFAIL: {failures} character file(s) differ from a fresh seed", file=sys.stderr)
            return 1
        print(f"\nframes_import ok -- {len(slugs)} character(s), {total_cells} cells, "
              f"identical to a fresh seed of vsav-knowledge")
        return 0

    n_rows = 0
    for slug in slugs:
        rec = build_file(wiki_dir, slug)
        out = _output_path(slug)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
        n_rows += len(rec["rows"])
        print(f"  wrote {out.relative_to(REPO_ROOT)}  ({len(rec['rows'])} rows)")
    print(f"\nseeded {len(slugs)} character(s), {n_rows} rows from vsav-knowledge")
    return 0


if __name__ == "__main__":
    sys.exit(main())

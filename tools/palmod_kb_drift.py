#!/usr/bin/env python3
"""Do gouki's copies of the VSAV PalMod KB tiddlers still match the TiddlyWiki?

    python3 tools/palmod_kb_drift.py --check            # exit 0 in sync, 1 on drift, 0 + SKIP if the source is absent
    python3 tools/palmod_kb_drift.py --check --sabotage # perturb one comparison in memory: MUST exit 1

WHY. On 2026-09-18 the 64 content tiddlers of the single-file VSAV PalMod
TiddlyWiki (`vsav-knowledge/vsavwiki_tiddlywiki.html`) were COPIED into
`wiki/tiddlers/vsav/` -- copy, not move; the source stays authoritative until
the direction is decided (see the tiddler "Tiddler Stores — Inventory and
Consolidation"). Two copies drift silently. This makes the drift a red gate
instead of a discovery: it re-reads every tiddler from the source through
vsav-rewiki's `twctl.py show` (never by parsing the HTML store here), strips
gouki's one-line "Imported ..." note, and compares title, tags-as-imported,
type, timestamps and body byte-for-byte.

WHAT IT DOES NOT DO. It never writes anywhere. When gouki becomes the source
the write-back is `twctl.py import`, a separate, deliberate step.

SOURCES ARE LOCATED BY CONTENT, NOT ASSUMED: the wiki must contain a
tiddler-store block and twctl.py must be a file; otherwise SKIP with the
reason, exit 0 -- a machine without the source is not a drift.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.wiki_build import parse_tid  # noqa: E402

VSAV_DIR = ROOT / "wiki" / "tiddlers" / "vsav"
NOTE_RE = re.compile(r"^> ''Imported \d{4}-\d{2}-\d{2} from VSAVwiki[^\n]*''\n\n?", re.M)
ADDED_TAGS = ["VSAV", "attribution-external", "palmod"]
# DELIBERATE local tag edits, pinned EXACTLY (title -> (source tags, our tags before ADDED_TAGS)). Any other
# change on either side still drifts. 8735c82 (2026-09-25) moved [[Start here]] off the PalMod overview pages
# onto gouki's real master index and retagged them palmod-overview; the source wiki keeps its own tag.
LOCAL_TAG_EDITS = {
    "Overview":           ("VSAVwiki [[Start here]] meta", "VSAVwiki palmod-overview meta"),
    "Expanding this wiki": ("VSAVwiki [[Start here]] meta", "VSAVwiki palmod-overview meta"),
}

CANDIDATE_WIKIS = [
    Path.home() / "dev/anita/vsav-knowledge/vsavwiki_tiddlywiki.html",
    ROOT / "reference/vsav-knowledge/vsavwiki_tiddlywiki.html",
]
CANDIDATE_TWCTL = [Path.home() / "dev/anita/vsav-rewiki/twctl.py"]


def locate():
    wiki = next((p for p in CANDIDATE_WIKIS if p.is_file() and b"tiddler-store" in p.read_bytes()), None)
    twctl = next((p for p in CANDIDATE_TWCTL if p.is_file()), None)
    return wiki, twctl


def source_tiddler(twctl: Path, wiki: Path, title: str) -> dict:
    r = subprocess.run([sys.executable, str(twctl), "--wiki", str(wiki), "show", title],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {"__error__": r.stderr.strip() or r.stdout.strip()}
    head, _, body = r.stdout.partition("\n\n")
    fields = {}
    for line in head.splitlines():
        k, _, v = line.partition(": ")
        fields[k] = v
    fields["text"] = body.rstrip("\n")
    return fields


def strip_added_tags(tags: str) -> str:
    parts = tags.split()
    for t in reversed(ADDED_TAGS):
        if parts and parts[-1] == t:
            parts.pop()
    return " ".join(parts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true", help="flip one body in memory; the check must then fail")
    args = ap.parse_args(argv)

    wiki, twctl = locate()
    if not wiki or not twctl:
        print(f"SKIP  palmod_kb_drift: source not found (wiki={wiki}, twctl={twctl}); nothing compared")
        return 0
    # Only the PalMod copies carry the "Imported ... from VSAVwiki" note;
    # wiki/tiddlers/vsav/ also holds the phobos docs/ copies since 2026-09-18
    # (tools/phobos_docs_import.py), which have no counterpart in the TiddlyWiki.
    files = [p for p in sorted(VSAV_DIR.glob("*.tid")) if NOTE_RE.search(p.read_text(encoding="utf-8"))]
    if not files:
        print(f"FAIL  palmod_kb_drift: no imported .tid files under {VSAV_DIR}")
        return 1

    drift, compared = [], 0
    for i, path in enumerate(files):
        ours = parse_tid(path)
        title = ours["title"]
        body = NOTE_RE.sub("", ours.get("text", ""), count=1).rstrip("\n")
        if args.sabotage and i == 0:
            body = body + "x"
        theirs = source_tiddler(twctl, wiki, title)
        if "__error__" in theirs:
            drift.append(f"{title}: not in source ({theirs['__error__']})")
            continue
        compared += 1
        for k in ("type", "created", "modified"):
            if ours.get(k, "") != theirs.get(k, ""):
                drift.append(f"{title}: {k} {ours.get(k)!r} != source {theirs.get(k)!r}")
        want = (theirs.get("tags", ""), strip_added_tags(ours.get("tags", "")))
        if title in LOCAL_TAG_EDITS:
            if want != LOCAL_TAG_EDITS[title]:
                drift.append(f"{title}: declared local tag edit no longer holds -- (source, ours) {want!r} != {LOCAL_TAG_EDITS[title]!r}")
        elif want[1] != want[0]:
            drift.append(f"{title}: tags {ours.get('tags')!r} != source {theirs.get('tags')!r} (+{ADDED_TAGS})")
        if body != theirs["text"].rstrip("\n"):
            drift.append(f"{title}: body differs ({len(body)} vs {len(theirs['text'])} chars)")

    if drift:
        print(f"FAIL  palmod_kb_drift: {len(drift)} difference(s) across {compared} compared (of {len(files)} files):")
        for d in drift[:20]:
            print("      " + d)
        return 1
    print(f"palmod_kb_drift ok -- {compared} tiddlers identical to {wiki.name} (note line and {ADDED_TAGS} excluded)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

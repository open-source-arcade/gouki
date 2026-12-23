#!/usr/bin/env python3
"""Copy the hand-written animation labels out of phobos's annotations -> games/vsav/sources/anim-labels.json.

    python3 tools/vsav_anim_labels.py --write [--annotations ~/dev/anita/fbneo-rr/annotations/vsavj-hw.json]
    python3 tools/vsav_anim_labels.py --check     # exit 0 same, 1 different, 77 annotations not on this machine

Only labels that sit exactly on the start of an exported animation (games/vsav/anims.json) are taken. They are a
person's reading of the art, not a measurement, and the viewer marks them LABEL. The file is committed because the
annotations are a git-ignored export of another repo.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "games/vsav/sources/anim-labels.json"
ANNOTATIONS = (ROOT / "reference/fbneo-rr/annotations/vsavj-hw.json",
               Path.home() / "dev/anita/fbneo-rr/annotations/vsavj-hw.json")
AUTO = re.compile(r"^(DAT|LAB|FUN|SUB|UNK|PTR|BYTE|WORD|DWORD|case|switch|caseD)_", re.I)


def build(path):
    notes = json.loads(path.read_text())
    chars = json.loads((ROOT / "games/vsav/anims.json").read_text())["characters"]
    starts = sorted({a["addr"][2:] for c in chars.values() for a in c["animations"]})
    labels = {}
    for s in starts:
        text = (notes.get(s) or {}).get("label", "")
        if text and not AUTO.match(text):
            labels[s] = re.sub(r"^[A-Z]{2}_", "", text).replace("_", " ")
    return json.dumps({"_generator": "tools/vsav_anim_labels.py", "_evidence": "LABEL: named by a person, not measured",
                       "labels": labels}, indent=1) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true"); g.add_argument("--check", action="store_true")
    ap.add_argument("--annotations", type=Path)
    a = ap.parse_args()
    path = a.annotations or next((p for p in ANNOTATIONS if p.exists()), None)
    if path is None:
        print("vsav_anim_labels SKIPPED: no annotations export here (%s)" % ANNOTATIONS[1]); return 77
    text = build(path)
    if a.write:
        OUT.write_text(text); print("wrote %s: %d labels" % (OUT.relative_to(ROOT), len(json.loads(text)["labels"]))); return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_anim_labels %s" % ("ok" if ok else "FAIL: the annotations changed (run --write)")); return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

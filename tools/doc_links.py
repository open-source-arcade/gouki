#!/usr/bin/env python3
"""Check that every repo path a doc names actually exists.

    python3 tools/doc_links.py            # check CLAUDE.md + wiki/tiddlers/**/*.tid
    python3 tools/doc_links.py --list     # show what was checked

WHY. Docs here are mostly POINTERS. A stale pointer reads as a fact, sends the
next reader somewhere empty, and no test would ever catch it.

DELIBERATELY NOT CHECKED: URLs, and paths inside fenced code blocks (a
placeholder in a usage example is not a claim). A check that cries wolf gets
ignored, which is the failure this exists to prevent.

WHERE IT LOOKS. The documentation corpus is `wiki/tiddlers/**/*.tid` (see
`wiki/tiddlers/process/tiddler-conventions.tid`); the `docs/**/*.md` corpus
this used to scan was converted into that tiddler set and removed. A `.tid`
file names repo paths in backtick-quoted prose exactly like the old `.md`
form did, so the regex and the fenced-code exclusion below are unchanged --
only the file-discovery glob moved.

FENCE STRIPPING IS LINE-ANCHORED, DELIBERATELY. A real fenced code block
opens and closes with ``` alone (or ```lang) on its OWN line -- an inline
mention of literal triple-backtick syntax inside a single-backtick code span
(e.g. a table cell showing `` ` ```fenced code``` ` `` as a worked example,
which this repo's own tiddler-conventions.tid does) is not a fence delimiter
and must not be treated as one. An earlier, non-line-anchored version of
this stripper matched ``` anywhere in the text; an odd number of such
inline mentions desynchronised its pairing and silently swallowed a large
stretch of real prose as "inside a fence" -- a blind spot, not a false
positive, so `doc links ok` printed while real content went unscanned. That
is worse than crying wolf: a check that is wrong by passing silently reads
exactly like a passing one, which is the one failure mode `CLAUDE.md`'s own
rules name explicitly. Fixed by scanning line-by-line and only toggling
fence state on a line that is JUST a fence marker, the same approach
`tools/docs_check.py` already uses for its own fenced blocks.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.gamepack import repo_root  # noqa: E402

_FENCE_LINE = re.compile(r"^\s*```")
CANDIDATE = re.compile(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,6}(?::\d+)?)`")


def _strip_fenced_blocks(text: str) -> str:
    """Drop lines between a ``` fence-open and fence-close line (each marker
    must be alone, at most indented, on its own line -- never an inline
    mention of ``` inside a code span elsewhere on a line)."""
    kept = []
    in_fence = False
    for line in text.split("\n"):
        if _FENCE_LINE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return "\n".join(kept)


def check(paths: list[Path], show_all: bool = False) -> list[str]:
    root, problems = repo_root(), []
    for doc in paths:
        text = _strip_fenced_blocks(doc.read_text(encoding="utf-8"))
        for match in CANDIDATE.findall(text):
            target = match.split(":")[0]
            if "/" not in target:
                continue                      # bare filenames are prose
            if (root / target).exists():
                if show_all:
                    print(f"  ok      {doc.name}: {target}")
                continue
            problems.append(f"{doc}: names {target!r} which does not exist")
    return problems


def _docs() -> list[Path]:
    root = repo_root()
    found = [root / "CLAUDE.md"] if (root / "CLAUDE.md").exists() else []
    return found + sorted((root / "wiki" / "tiddlers").rglob("*.tid"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    problems = check(_docs(), show_all=args.list)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"\nFAIL: {len(problems)} stale pointer(s)", file=sys.stderr)
        return 1
    print("doc links ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

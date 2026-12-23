#!/usr/bin/env python3
"""Audit and migrate the wiki's styling to the component vocabulary.

The rule set lives in the wiki itself:
  wiki/tiddlers/process/wiki-style-vocabulary-one-meaning-per-style.tid

What this tool does:

    python3 tools/wiki_style_lint.py                # report over every tiddler
    python3 tools/wiki_style_lint.py --check        # exit 1 if any tag-in-code found
    python3 tools/wiki_style_lint.py path/to.tid    # report one/several files
    python3 tools/wiki_style_lint.py --fix a.tid b.tid   # apply the safe transform

TWO findings, reported per file:

  1. EVIDENCE TAGS DRESSED AS CODE -- `[ROM]`, `[MEASURED]`, `[OPEN]`, ...
     wrapped in backticks. This is FULLY MECHANICAL to fix:
         `[ROM]`             -> <<ev ROM>>
         `[MEASURED 2026-..]` -> <<evd MEASURED 2026-..>>
     `--fix` applies exactly this, only to the files named on the command line
     (never a bulk sweep), and never inside a fenced ``` code block (where the
     backticks are literal example text, e.g. in the convention tiddlers).

  2. SUSPECTED ENGLISH-IN-CODE -- a `code` span that is an ordinary English
     word, not a literal you could grep or type. REPORTED ONLY. Deciding
     whether `unthrowable` is a prose word or a field label is a judgement,
     so this tool never rewrites it; it hands the human a list.

SKIPPED, always: phobos-docs (Stream B) and VSAVwiki (Stream C) tiddlers.
Their bodies are verbatim upstream copies that must not drift -- see
wiki/tiddlers/process/how-to-read-a-claim-in-this-wiki.tid. Editing their
markup would break the "content unchanged" contract and the regeneration
that keeps the copy honest.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TIDDLERS = Path(__file__).resolve().parent.parent / "wiki" / "tiddlers"

LEVELS = ("ROM", "MEASURED", "OBSERVED", "OPEN", "VERIFIED", "ANNOTATION", "SOURCE", "WIKI")
# `[LEVEL]` or `[LEVEL 2026-09-18]` inside a single pair of backticks
TAG_IN_CODE = re.compile(
    r"`\[(" + "|".join(LEVELS) + r")(\s+[0-9][0-9-]*)?\]`"
)
CODE = re.compile(r"`([^`\n]+)`")

# a `code` span that IS a legitimate literal -- conservative: if in doubt, keep
OPCODES = {
    "jsr", "jmp", "lea", "rts", "rte", "move", "moveq", "bra", "bsr", "cmp",
    "tst", "btst", "bset", "bclr", "add", "addq", "sub", "subq", "and", "or",
    "eor", "not", "neg", "clr", "dbf", "nop", "swap", "ext", "mulu", "muls",
    "divu", "divs", "asl", "asr", "lsl", "lsr", "rol", "ror", "link", "unlk",
    "pea", "movem",
}
KEYWORDS = {
    "nil", "true", "false", "require", "return", "local", "function", "then",
    "else", "end", "for", "while", "do", "pcall", "print",
}
COMMANDS = {"lemalta", "git", "python3", "python", "sudo", "cd", "grep", "cat",
            "make", "npm", "npx", "node", "luac"}


def is_literal(cs: str) -> bool:
    cs = cs.strip()
    if not cs:
        return True
    if "0x" in cs or cs.startswith("+0x") or cs.startswith("$:/"):
        return True
    if re.search(r"\.(py|lua|tid|md|html|cpp|c|h|json|js|css|txt|sh|toml|ini|fs|fr)\b", cs):
        return True
    if "/" in cs and " " not in cs:                       # a path
        return True
    if "(" in cs and ")" in cs:                            # a call / signature
        return True
    if re.search(r"[=<>!]{1,2}|->|::|\.\*|\*\.", cs):      # operators / globs
        return True
    if cs.startswith("--") or cs.startswith("-") and len(cs) <= 3:  # CLI flag
        return True
    if re.search(r"\d", cs) and not re.fullmatch(r"[A-Za-z ]+", cs):
        return True
    if re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)+", cs):        # snake_case
        return True
    if re.fullmatch(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)+", cs):   # ENUM_CONST
        return True
    if re.fullmatch(r"[A-Z][A-Z0-9]{2,}", cs):             # ALLCAPS token
        return True
    if re.search(r"[a-z][A-Z]", cs):                       # camelCase / PascalCase
        return True
    if "." in cs and " " not in cs:                        # dotted api / key
        return True
    if all(w.lower() in OPCODES for w in cs.split()):
        return True
    if cs.lower() in KEYWORDS:
        return True
    parts = cs.split()
    if parts and parts[0] in COMMANDS:
        return True
    return False


def split_body(raw: str) -> tuple[str, str, dict]:
    lines = raw.split("\n")
    bi = len(lines)
    for i, l in enumerate(lines):
        if l == "":
            bi = i + 1
            break
    header = "\n".join(lines[:bi])
    body = "\n".join(lines[bi:])
    fields = {}
    for l in lines[:bi]:
        m = re.match(r"^([A-Za-z0-9\-_]+):\s*(.*)$", l)
        if m:
            fields[m.group(1)] = m.group(2)
    return header, body, fields


def is_upstream_copy(fields: dict, body: str) -> bool:
    title = fields.get("title", "")
    tags = fields.get("tags", "")
    if title.startswith("phobos: "):
        return True
    if "phobos-docs" in tags or "VSAVwiki" in tags:
        return True
    head = "\n".join(body.strip().split("\n")[:3])
    if re.search(r"Copied \d{4}-\d\d-\d\d from phobos", head):
        return True
    if re.search(r"Imported \d{4}-\d\d-\d\d from VSAVwiki", head):
        return True
    return False


def iter_lines_outside_fences(body: str):
    """Yield (lineno, line, in_fence) so callers can skip fenced blocks."""
    in_fence = False
    for i, line in enumerate(body.split("\n"), 1):
        if line.startswith("```"):
            in_fence = not in_fence
            yield i, line, True
            continue
        yield i, line, in_fence


def analyse(path: Path):
    raw = path.read_text(encoding="utf-8")
    _, body, fields = split_body(raw)
    if is_upstream_copy(fields, body):
        return None
    tag_hits = 0
    english = []
    for _, line, in_fence in iter_lines_outside_fences(body):
        if in_fence:
            continue
        tag_hits += len(TAG_IN_CODE.findall(line))
        # strip the tag-in-code matches so they aren't double-counted as english
        rest = TAG_IN_CODE.sub("", line)
        for c in CODE.findall(rest):
            if not is_literal(c):
                english.append(c.strip())
    return {"tag_hits": tag_hits, "english": english}


def apply_fix(path: Path) -> int:
    raw = path.read_text(encoding="utf-8")
    header, body, fields = split_body(raw)
    if is_upstream_copy(fields, body):
        print(f"  SKIP (upstream copy): {path.name}", file=sys.stderr)
        return 0
    out_lines = []
    n = 0
    in_fence = False
    for line in body.split("\n"):
        if line.startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence:
            out_lines.append(line)
            continue

        def repl(m):
            nonlocal n
            n += 1
            level, date = m.group(1), (m.group(2) or "").strip()
            return f"<<evd {level} {date}>>" if date else f"<<ev {level}>>"

        out_lines.append(TAG_IN_CODE.sub(repl, line))
    if n:
        path.write_text(header + "\n" + "\n".join(out_lines), encoding="utf-8")
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("files", nargs="*", help="specific .tid files (default: all)")
    ap.add_argument("--check", action="store_true", help="exit 1 if any tag-in-code remains")
    ap.add_argument("--fix", action="store_true",
                    help="apply `[LEVEL]`->  <<ev LEVEL>>  to the NAMED files (never bulk)")
    args = ap.parse_args(argv)

    if args.files:
        paths = [Path(f).resolve() for f in args.files]
    else:
        paths = sorted(TIDDLERS.rglob("*.tid"))

    if args.fix:
        if not args.files:
            print("--fix refuses to run on the whole corpus; name the files to migrate.",
                  file=sys.stderr)
            return 2
        total = 0
        for p in paths:
            n = apply_fix(p)
            if n:
                print(f"  fixed {n:4d} tag(s): {p.name}")
                total += n
        print(f"total: {total} evidence tag(s) migrated to <<ev>>/<<evd>>")
        return 0

    grand_tag = 0
    grand_eng = 0
    per_file = []
    for p in paths:
        r = analyse(p)
        if r is None:
            continue
        grand_tag += r["tag_hits"]
        grand_eng += len(r["english"])
        if r["tag_hits"] or r["english"]:
            per_file.append((p, r))

    per_file.sort(key=lambda t: -(t[1]["tag_hits"] + len(t[1]["english"])))
    show = per_file if args.files else per_file[:25]
    for p, r in show:
        print(f"{p.relative_to(TIDDLERS.parent.parent) if False else p.name}")
        if r["tag_hits"]:
            print(f"    {r['tag_hits']:4d}  evidence tags dressed as code   (--fix rewrites these)")
        if r["english"]:
            from collections import Counter
            cc = Counter(r["english"])
            sample = ", ".join(f"`{t}`" for t, _ in cc.most_common(8))
            print(f"    {len(r['english']):4d}  suspected English-in-code       review: {sample}")
    if not args.files and len(per_file) > len(show):
        print(f"... and {len(per_file) - len(show)} more file(s)")
    print()
    print(f"TOTAL over {len(paths)} tiddler(s) (upstream copies skipped): "
          f"{grand_tag} tag-in-code, {grand_eng} suspected English-in-code")

    if args.check and grand_tag:
        print(f"\nFAIL (--check): {grand_tag} evidence tag(s) still dressed as code.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Copy phobos's docs/*.md notebook into wiki/tiddlers/vsav/ as .tid files.

    python3 tools/phobos_docs_import.py --write              # (re)write the 50 tiddlers, print the counts
    python3 tools/phobos_docs_import.py --check              # reconvert in memory, compare to the committed .tid files
    python3 tools/phobos_docs_import.py --check --sabotage   # perturb one converted body: MUST exit 1
    python3 tools/phobos_docs_import.py --stats              # the conversion counts only

WHY. phobos's docs/ is the VSAV reverse-engineering notebook. On 2026-09-18
every Markdown file in it was COPIED into this wiki so the VSAV wiki carries
the whole notebook -- copy, not move: nothing in phobos was edited, and the
phobos file stays authoritative until a deliberate decision says otherwise
(the tiddler "phobos docs copied into gouki" is the inventory). The source
read here is `reference/phobos/docs/`, the pinned submodule, so the copy is
reproducible from this checkout alone and `--check` turns drift (a bumped
submodule, a hand-edited copy) into a red gate instead of a discovery.

WHAT IS CONVERTED. Syntax only, per the Markdown->wikitext table in
"Gouki Wiki -- Tiddler Conventions": headings, bullets, numbered items, bold,
italics, pipe tables (header row `|h`, separator dropped, alignment kept via
TiddlyWiki's cell-space rule), Markdown links. Fenced code and blockquotes
are untouched. Everything this script does beyond the table is counted and
printed, so the inventory tiddler cites this output rather than a memory:

  * backticked repo-relative paths (the exact shape `tools/doc_links.py`
    checks) are rewritten to `reference/phobos/<path>` when that file exists
    in the submodule, and otherwise have their backticks removed so the
    checker does not read a phobos/fbneo-rr/vsav-knowledge path as a claim
    about this tree; the text is otherwise intact.
  * an indented code fence is moved to column 0 with its body (TiddlyWiki
    only closes a fence at column 0 -- see `tools/wiki_build.py`) and a
    `//(fence de-indented for TiddlyWiki)//` line follows the block.
  * list continuation lines (Markdown wraps an item across indented lines;
    wikitext items are one line) are joined onto their item with a space.
  * a blank line between two items of a loose list is dropped, and a blank
    line is inserted before a block that interrupts a paragraph, because
    wikitext lists and tables only start at a block boundary.
  * `<tag>`-shaped text outside code spans is entity-escaped so TiddlyWiki
    does not open an HTML element; `\\|` inside a table cell becomes `&#124;`.

WHAT IS NOT FAITHFUL, AND IS COUNTED: a numbered list that Markdown continues
across an in-item paragraph or a code block restarts at 1 in TiddlyWiki
(reported as "numbered lists that restart"); heading-anchor links have no
wikitext equivalent and keep only their text.

STDLIB ONLY (`tools/deps.py --check`). SKIP + exit 0 when the submodule is
not checked out: a clone without it is not a drift.
"""
from __future__ import annotations

import argparse
import collections
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.wiki_build import parse_tid  # noqa: E402

PHOBOS = ROOT / "reference" / "phobos"
SRC_DIR = PHOBOS / "docs"
DEST_DIR = ROOT / "wiki" / "tiddlers" / "vsav"
FILE_PREFIX = "phobos-docs-"
TITLE_PREFIX = "phobos: "
COPIED_ON = "2026-09-18"
BASE_TAGS = ["VSAV", "attribution-external", "phobos-docs"]

# The kind tag, by basename. Stated here so the inventory can cite it.
KIND_RULES = [
    ("finding", ("decoded", "measured")),
    ("spec", ("handoff", "-sdd", "-plan", "architecture")),
]

# Same shape as tools/doc_links.py's CANDIDATE: a code span that IS a path.
PATH_SPAN = re.compile(r"^([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,6})(:\d+)?$")
OTHER_TREES = ["fbneo-rr", "vsav-knowledge"]

BULLET_RE = re.compile(r"^(\s*)([-*])\s+(.*)$")
NUMBER_RE = re.compile(r"^(\s*)(\d+)\.\s+(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
HR_RE = re.compile(r"^-{3,}\s*$")
FENCE_RE = re.compile(r"^(\s*)```")
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
QUOTE_RE = re.compile(r"^>")
LINK_RE = re.compile(r"\[([^\]`]+)\]\(([^)\s]+)\)")
CODE_LINK_RE = re.compile(r"\[(`[^`]+`)\]\(([^)\s]+)\)")
ITALIC_RE = re.compile(r"(?<![*\w])\*(?!\*)(\S(?:[^*]*?\S)?)\*(?![*\w])")
HTML_TAG_RE = re.compile(r"<(/?[A-Za-z][^<>]*)>")


class Stats(collections.Counter):
    def note(self, key: str, detail: str) -> None:
        self[key] += 1
        self.setdefault_list(key).append(detail)

    def setdefault_list(self, key: str) -> list:
        if not hasattr(self, "_details"):
            self._details = {}
        return self._details.setdefault(key, [])

    def details(self, key: str) -> list:
        return getattr(self, "_details", {}).get(key, [])


# ---------------------------------------------------------------------------
# source discovery
# ---------------------------------------------------------------------------


def source_docs() -> list[Path]:
    return sorted(SRC_DIR.glob("*.md"))


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(PHOBOS), *args], capture_output=True, text=True, check=True).stdout.strip()


def doc_stamp(md: Path) -> str:
    return git("log", "-1", "--format=%cd", "--date=format:%Y%m%d%H%M%S000", "--", f"docs/{md.name}")


def kind_tag(md: Path) -> str:
    stem = md.stem
    for tag, needles in KIND_RULES:
        if any(n in stem for n in needles):
            return tag
    return "reference"


def h1_title(md: Path) -> str:
    first = md.read_text(encoding="utf-8").split("\n", 1)[0]
    m = HEADING_RE.match(first)
    if not m or m.group(1) != "#":
        raise SystemExit(f"{md}: first line is not an H1: {first!r}")
    return m.group(2)


def tid_name(md: Path) -> str:
    return FILE_PREFIX + re.sub(r"[^a-z0-9]+", "-", md.stem.lower()).strip("-") + ".tid"


# ---------------------------------------------------------------------------
# inline conversion
# ---------------------------------------------------------------------------


def _classify_missing(path: str) -> str:
    rel = path
    while rel.startswith("../"):
        rel = rel[3:]
    for tree in OTHER_TREES:
        if (ROOT / "reference" / tree / rel).exists() or rel.startswith(tree + "/"):
            return f"exists in {tree}"
    if "nbneo" in rel:
        return "nbneo path"
    return "not found in any pinned tree"


def convert_code_span(code: str, stats: Stats, doc: str) -> str:
    """A code span that is exactly a repo path: rewrite or un-backtick."""
    m = PATH_SPAN.match(code)
    if not m or "/" not in m.group(1):
        return f"`{code}`"
    path, line = m.group(1), m.group(2) or ""
    if path.startswith("reference/") and (ROOT / path).exists():
        return f"`{code}`"                      # already a gouki path (a link rewritten below)
    rel = path[len("phobos/"):] if path.startswith("phobos/") else path
    if (PHOBOS / rel).exists():
        stats.note("paths rewritten to reference/phobos", f"{doc}: {path}")
        return f"`reference/phobos/{rel}{line}`"
    reason = _classify_missing(path)
    stats.note("paths un-backticked", f"{doc}: {path}{line} ({reason})")
    stats[f"paths un-backticked: {reason}"] += 1
    return f"{path}{line}"


def _link(m: re.Match, stats: Stats, doc: str, titles: dict[str, str]) -> str:
    text, target = m.group(1), m.group(2)
    plain = text.strip("`")
    if target.startswith("#"):
        stats.note("anchor links flattened to text", f"{doc}: [{text}]({target})")
        return plain
    base = target.split("#")[0]
    if base in titles:
        stats.note("links to sibling docs made wikilinks", f"{doc}: {target}")
        return f"[[{plain}|{titles[base]}]]"
    if base.startswith("../") and (PHOBOS / base[3:]).exists():
        stats.note("links to phobos files made reference/phobos paths", f"{doc}: {target}")
        return f"`reference/phobos/{base[3:]}`"
    if re.match(r"https?://", target):
        stats.note("external links made wikilinks", f"{doc}: {target}")
        return f"[[{plain}|{target}]]"
    stats.note("links left as text", f"{doc}: [{text}]({target})")
    return plain


def convert_text(text: str, stats: Stats, doc: str, titles: dict[str, str]) -> str:
    """Inline Markdown -> wikitext on a run of prose (no code spans inside)."""
    if HTML_TAG_RE.search(text):
        text, n = HTML_TAG_RE.subn(lambda m: "&lt;" + m.group(1) + "&gt;", text)
        for _ in range(n):
            stats.note("html-shaped text escaped", f"{doc}: {text[:60]}")
    text = LINK_RE.sub(lambda m: _link(m, stats, doc, titles), text)
    text, n = ITALIC_RE.subn(r"//\1//", text)
    stats["italics converted"] += n
    stats["bold markers ** converted to '' (two per bold run)"] += text.count("**")
    text = text.replace("**", "''")
    return text


def rewrite_line(line: str, stats: Stats, doc: str, titles: dict[str, str], in_code: bool) -> tuple[str, bool]:
    """The inline conversion on one unit of prose (a paragraph, a list item,
    a table cell, a blockquote). Code spans are masked out first so the prose
    rules never see them, and so an italic or a link that wraps around a code
    span is still seen whole; a path-shaped span decides whether its own
    backticks survive. `in_code` is accepted for symmetry and always False:
    callers hand over whole paragraphs, so no span is left open."""
    # A link whose text is a code span straddles the backtick split below,
    # so it is resolved first; such a construct cannot occur inside a span.
    line = CODE_LINK_RE.sub(lambda m: _link(m, stats, doc, titles), line)
    parts = line.split("`")
    masked, spans = [], []
    for i, part in enumerate(parts):
        if i % 2 == 1 and i < len(parts) - 1:
            spans.append(convert_code_span(part, stats, doc))
            masked.append(f"\x00{len(spans) - 1}\x00")
        elif i % 2 == 1:
            masked.append("`" + part)          # unbalanced backtick: left as-is
        else:
            masked.append(part)
    text = convert_text("".join(masked), stats, doc, titles)
    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], text), False


# ---------------------------------------------------------------------------
# tables
# ---------------------------------------------------------------------------


def split_cells(row: str) -> list[str]:
    """Split a Markdown row on pipes that are neither escaped nor in code."""
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    cells, cur, in_code, i = [], "", False, 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and i + 1 < len(row) and row[i + 1] == "|":
            cur += "\\|"
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    cells.append(cur)
    return [c.strip() for c in cells]


def convert_cell(cell: str, stats: Stats, doc: str, titles: dict[str, str]) -> str:
    cell, _ = rewrite_line(cell, stats, doc, titles, False)
    if "\\|" in cell:
        # A pipe inside a cell has no wikitext escape: an entity works in prose
        # and in a <code> element, but not inside a backtick span.
        def fix_span(m):
            inner = m.group(1).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\\|", "&#124;")
            return f"<code>{inner}</code>"
        cell = re.sub(r"`([^`]*\\\|[^`]*)`", fix_span, cell)
        cell = cell.replace("\\|", "&#124;")
        stats.note("escaped pipes in table cells made &#124;", f"{doc}: {cell[:60]}")
    return cell


def convert_table(rows: list[str], stats: Stats, doc: str, titles: dict[str, str]) -> list[str]:
    aligns: list[str] = []
    header = None
    body = rows
    if len(rows) >= 2 and TABLE_SEP_RE.match(rows[1]):
        header, body = rows[0], rows[2:]
        for spec in split_cells(rows[1]):
            spec = spec.strip()
            if spec.startswith(":") and spec.endswith(":"):
                aligns.append("center")
            elif spec.endswith(":"):
                aligns.append("right")
            else:
                aligns.append("left")
        if any(a != "left" for a in aligns):
            stats["tables with column alignment kept"] += 1
    stats["tables converted"] += 1
    if rows[0] != rows[0].lstrip():
        stats.note("tables de-indented", f"{doc}: {rows[0].strip()[:50]}")

    def fmt(cells: list[str], suffix: str = "") -> str:
        out = "|"
        for i, c in enumerate(cells):
            c = convert_cell(c, stats, doc, titles)
            a = aligns[i] if i < len(aligns) else "left"
            if a == "right":
                out += " " + c + "|"
            elif a == "center":
                out += " " + c + " |"
            else:
                out += c + " |"
        return out + suffix

    out = []
    if header is not None:
        out.append(fmt(split_cells(header), "h"))
    for r in body:
        out.append(fmt(split_cells(r)))
    return out


# ---------------------------------------------------------------------------
# block conversion
# ---------------------------------------------------------------------------


def convert_body(lines: list[str], stats: Stats, doc: str, titles: dict[str, str]) -> list[str]:
    out: list[str] = []
    i = 0
    n = len(lines)
    in_code = False                 # an inline code span crossing a line boundary
    list_stack: list[tuple[int, str]] = []   # (indent, marker) of open items
    prev = "blank"                  # kind of the last line emitted
    last_item_idx = -1              # index in `out` of the current list item
    ol_count = 0                    # depth-1 numbered items in the current wikitext list

    def block_boundary():
        nonlocal prev
        if prev == "para":
            out.append("")
            stats["blank lines inserted before a block that interrupted a paragraph"] += 1
        prev = "blank"

    while i < n:
        line = lines[i]

        # -- fenced code: verbatim, de-indented if needed -----------------------
        fm = FENCE_RE.match(line)
        if fm:
            indent = fm.group(1)
            if prev == "list":
                prev = "blank"
            elif prev == "para":
                block_boundary()
            out.append(line[len(indent):])
            i += 1
            while i < n and not FENCE_RE.match(lines[i]):
                body_line = lines[i]
                strip = min(len(indent), len(body_line) - len(body_line.lstrip(" ")))
                out.append(body_line[strip:])
                i += 1
            if i < n:
                out.append(lines[i][len(FENCE_RE.match(lines[i]).group(1)):])
                i += 1
            if indent:
                out.append("//(fence de-indented for TiddlyWiki)//")
                stats.note("fences de-indented", f"{doc}: fence at {len(indent)} spaces")
            prev, in_code, list_stack = "fence", False, []
            continue

        # -- blank ------------------------------------------------------------
        if not line.strip():
            # a loose list: keep consecutive items in one list
            j = i
            while j < n and not lines[j].strip():
                j += 1
            nxt = lines[j] if j < n else ""
            nm = BULLET_RE.match(nxt) or NUMBER_RE.match(nxt)
            if prev == "list" and nm and len(nm.group(1)) <= (list_stack[-1][0] if list_stack else 0) + 3:
                stats["blank lines dropped between loose-list items"] += 1
                i = j
                continue
            out.append("")
            prev, in_code = "blank", False
            i += 1
            continue

        # -- table ------------------------------------------------------------
        if TABLE_ROW_RE.match(line):
            rows = []
            while i < n and TABLE_ROW_RE.match(lines[i]):
                rows.append(lines[i])
                i += 1
            if prev in ("para", "list"):
                block_boundary()
            out.extend(convert_table(rows, stats, doc, titles))
            prev, in_code, list_stack = "table", False, []
            continue

        # -- heading ----------------------------------------------------------
        hm = HEADING_RE.match(line)
        if hm and not line.startswith(" "):
            block_boundary()
            text, _ = rewrite_line(hm.group(2), stats, doc, titles, False)
            out.append("!" * len(hm.group(1)) + " " + text)
            stats["headings converted"] += 1
            prev, in_code, list_stack = "heading", False, []
            i += 1
            continue

        # -- horizontal rule --------------------------------------------------
        if HR_RE.match(line):
            block_boundary()
            out.append("---")
            prev, list_stack = "hr", []
            i += 1
            continue

        # -- blockquote: unchanged apart from inline syntax ------------------
        if QUOTE_RE.match(line):
            if prev in ("para", "list"):
                block_boundary()
            # consecutive quote lines are one paragraph: convert them together
            # so a code span or an italic that wraps across lines is seen whole
            markers, rests = [], []
            while i < n and QUOTE_RE.match(lines[i]):
                mk = re.match(r"^(>+)\s?", lines[i])
                markers.append(mk.group(1))
                rests.append(lines[i][mk.end():])
                i += 1
            text, _ = rewrite_line("\n".join(rests), stats, doc, titles, False)
            for mk, t in zip(markers, text.split("\n")):
                out.append(mk + " " + t)
            prev, list_stack, in_code = "quote", [], False
            continue

        # -- list item ----------------------------------------------------------
        bm = BULLET_RE.match(line)
        nm = NUMBER_RE.match(line)
        is_item = bool(bm) or (bool(nm) and (prev != "para" or nm.group(2) == "1"))
        if is_item:
            m = bm or nm
            indent, text = len(m.group(1)), m.group(3)
            marker = "*" if bm else "#"
            if prev == "para":
                block_boundary()
                stats["lists that interrupted a paragraph"] += 1
            if prev != "list":
                list_stack, ol_count = [], 0
            while list_stack and list_stack[-1][0] > indent:
                list_stack.pop()
            if list_stack and list_stack[-1][0] == indent:
                list_stack[-1] = (indent, marker)
            else:
                list_stack.append((indent, marker))
            if nm and len(list_stack) == 1:
                ol_count += 1
                if int(nm.group(2)) != ol_count:
                    stats.note("numbered items that will render with a different number",
                               f"{doc}: {line.strip()[:50]} -> renders as {ol_count}.")
            conv, in_code = rewrite_line(text, stats, doc, titles, False)
            out.append("".join(mk for _, mk in list_stack) + " " + conv)
            stats["list items converted"] += 1
            last_item_idx = len(out) - 1
            prev = "list"
            i += 1
            continue

        # -- continuation of a list item -------------------------------------
        if prev == "list":
            conv, in_code = rewrite_line(line.strip(), stats, doc, titles, in_code)
            out[last_item_idx] += " " + conv
            stats["list continuation lines joined"] += 1
            i += 1
            continue

        # -- paragraph: consecutive prose lines converted as one unit ----------
        buf = [line]
        i += 1
        while i < n and lines[i].strip() and not (
            FENCE_RE.match(lines[i]) or TABLE_ROW_RE.match(lines[i]) or HR_RE.match(lines[i])
            or QUOTE_RE.match(lines[i]) or BULLET_RE.match(lines[i])
            or (HEADING_RE.match(lines[i]) and not lines[i].startswith(" "))
            or (NUMBER_RE.match(lines[i]) and NUMBER_RE.match(lines[i]).group(2) == "1")
        ):
            buf.append(lines[i])
            i += 1
        conv, _ = rewrite_line("\n".join(buf), stats, doc, titles, False)
        out.extend(conv.split("\n"))
        prev, in_code = "para", False

    while out and not out[-1].strip():
        out.pop()
    return out


# ---------------------------------------------------------------------------
# whole-doc conversion
# ---------------------------------------------------------------------------


def convert_doc(md: Path, titles: dict[str, str], stats: Stats, sha: str) -> str:
    raw = md.read_text(encoding="utf-8").split("\n")
    title = titles[md.name]
    body = raw[1:]
    while body and not body[0].strip():
        body.pop(0)
    if any("[[" in l for l in body):
        for l in body:
            if "[[" in l:
                stats.note("double-bracket text seen (inside a code fence, not escaped)", f"{doc_name(md)}: {l.strip()[:60]}")
    converted = convert_body(body, stats, doc_name(md), titles)
    converted = doc_links_pass(converted, stats, doc_name(md))
    stamp = doc_stamp(md)
    tags = BASE_TAGS + [kind_tag(md)]
    note = (f"> ''Copied {COPIED_ON} from phobos docs/{md.name} at phobos commit {sha}; "
            f"syntax converted (Markdown → wikitext), content unchanged. "
            f"The phobos file remains authoritative.''")
    header = [
        f"title: {title}",
        f"tags: {' '.join(tags)}",
        "type: text/vnd.tiddlywiki",
        f"created: {stamp}",
        f"modified: {stamp}",
        "",
        note,
        "",
    ]
    return "\n".join(header + converted) + "\n"


DOC_LINKS_CANDIDATE = re.compile(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,6}(?::\d+)?)`")


def doc_links_pass(lines: list[str], stats: Stats, doc: str) -> list[str]:
    """tools/doc_links.py reads ANY backtick-delimited path, whatever the span
    parity around it (a source span that itself contains backticks defeats the
    parity walk above). Run its exact regex over the prose and give the
    stragglers the same treatment, counted separately."""
    out, in_fence = [], False
    for line in lines:
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence:
            def fix(m):
                before = stats["paths rewritten to reference/phobos"] + stats["paths un-backticked"]
                r = convert_code_span(m.group(1), stats, doc)
                if stats["paths rewritten to reference/phobos"] + stats["paths un-backticked"] > before:
                    stats.note("paths caught by the doc_links-shaped post-pass", f"{doc}: {m.group(1)}")
                return r
            line = DOC_LINKS_CANDIDATE.sub(fix, line)
        out.append(line)
    return out


def doc_name(md: Path) -> str:
    return md.name


def convert_all(stats: Stats) -> dict[str, str]:
    docs = source_docs()
    sha = git("rev-parse", "--short", "HEAD")
    titles = {md.name: TITLE_PREFIX + h1_title(md) for md in docs}
    seen = {}
    for name, title in titles.items():
        if title in seen:
            raise SystemExit(f"title collision: {name} and {seen[title]} both titled {title!r}")
        seen[title] = name
    return {tid_name(md): convert_doc(md, titles, stats, sha) for md in docs}


def print_stats(stats: Stats, verbose: bool) -> None:
    for key in sorted(stats):
        print(f"  {stats[key]:6d}  {key}")
        if verbose:
            for d in stats.details(key):
                print(f"            {d}")


def table_rows(stats: Stats) -> list[str]:
    """One line per doc for the inventory tiddler."""
    rows = []
    for md in source_docs():
        size = md.stat().st_size
        rows.append(f"|{md.name} |[[{TITLE_PREFIX + h1_title(md)}]] |{kind_tag(md)} |{size:,} |{doc_stamp(md)[:8]} |")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--stats", action="store_true", help="print the conversion counts")
    ap.add_argument("--verbose", action="store_true", help="with --stats: every counted instance")
    ap.add_argument("--table", action="store_true", help="print the inventory table rows")
    ap.add_argument("--sabotage", action="store_true", help="perturb one converted body in memory; --check must then fail")
    args = ap.parse_args(argv)

    if not SRC_DIR.is_dir() or not (PHOBOS / ".git").exists():
        print(f"SKIP  phobos_docs_import: {SRC_DIR} not checked out (git submodule update --init reference/phobos); nothing compared")
        return 0

    stats = Stats()
    converted = convert_all(stats)
    if args.sabotage:
        first = sorted(converted)[0]
        converted[first] = converted[first].rstrip("\n") + " x\n"

    if args.table:
        print("\n".join(table_rows(stats)))
    if args.stats:
        print(f"phobos_docs_import: {len(converted)} docs converted from {SRC_DIR.relative_to(ROOT)}")
        print_stats(stats, args.verbose)

    if args.write:
        DEST_DIR.mkdir(parents=True, exist_ok=True)
        for name, text in converted.items():
            (DEST_DIR / name).write_text(text, encoding="utf-8")
        print(f"phobos_docs_import: wrote {len(converted)} tiddlers to {DEST_DIR.relative_to(ROOT)}")
        if not args.stats:
            print_stats(stats, args.verbose)
        return 0

    if args.check:
        drift = []
        for name, text in converted.items():
            path = DEST_DIR / name
            if not path.exists():
                drift.append(f"{name}: missing (run --write)")
                continue
            ours = path.read_text(encoding="utf-8")
            if ours != text:
                a, b = parse_tid(path), parse_tid_text(text)
                what = [k for k in set(a) | set(b) if a.get(k) != b.get(k)]
                drift.append(f"{name}: differs in {sorted(what)} ({len(ours)} vs {len(text)} chars)")
        stray = sorted(p.name for p in DEST_DIR.glob(FILE_PREFIX + "*.tid"))
        stray = [s for s in stray if s not in converted]
        for s in stray:
            drift.append(f"{s}: no source doc in {SRC_DIR.relative_to(ROOT)}")
        if drift:
            print(f"FAIL  phobos_docs_import: {len(drift)} difference(s) across {len(converted)} docs:")
            for d in drift[:20]:
                print("      " + d)
            return 1
        print(f"phobos_docs_import ok -- {len(converted)} tiddlers identical to a fresh conversion of reference/phobos/docs")
        return 0

    if not (args.stats or args.table):
        ap.print_help()
    return 0


def parse_tid_text(text: str) -> dict:
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".tid", delete=False, encoding="utf-8") as fh:
        fh.write(text)
        p = Path(fh.name)
    try:
        return parse_tid(p)
    finally:
        p.unlink()


if __name__ == "__main__":
    sys.exit(main())

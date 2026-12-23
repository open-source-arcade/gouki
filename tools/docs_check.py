#!/usr/bin/env python3
"""Recompute every checkable numeric claim in the wiki from committed data.

    python3 tools/docs_check.py            # check every wiki/tiddlers/**/*.tid
    python3 tools/docs_check.py --list     # show every directive checked

WHY THIS EXISTS. `tools/control.py` recomputes VSAV's published numbers from
the ROM and fails on drift. Nothing recomputed a *prose* claim -- and every
error that survived to the final review of the SFA3 foundation cycle was in
a summarising sentence, not a measurement (150 of 151 disassembly listing
lines were correct; the prose above them carried errors under `[ROM]`/
`[MEASURED]` tags). This is the missing counterpart, per
`docs/superpowers/specs/2026-08-07-process-and-documentation-strategy.md` §4.

WHERE IT LOOKS. The documentation corpus is `wiki/tiddlers/**/*.tid` --
TiddlyWiki tiddlers, one file per tiddler (see
`wiki/tiddlers/process/tiddler-conventions.tid`; the old `docs/**/*.md`
corpus this scanner used to read was converted into that tiddler set and
removed). Directives are found by raw line-scanning, exactly as before -- a
`.tid` file's `key: value` header block never matches the fence/inline
patterns below, so no format-specific parsing was needed, only the
file-discovery glob changed. The directive syntax itself
(`<!-- docs-check: ... -->`, ` ```docs-check ` blocks) is unchanged.

THE MECHANISM. A doc declares a claim checkable with an inline directive:

    SFA3's CHAR_ID table holds 26 distinct non-zero values over 32 slots.
    <!-- docs-check: cps2.claims.char_id_distinct_nonzero(game="sfa3") == 26 -->

or a fenced block of several directives at once:

    ```docs-check
    cps2.claims.char_id_distinct_nonzero(game="sfa3") == 26
    cps2.claims.char_id_table_length(game="sfa3") == 32
    ```

Each directive has the shape `<dotted.callable>(<kwargs>) <op> <literal>`.
The callable is resolved against `cps2.claims.REGISTRY` -- a whitelist,
never `eval`'d as arbitrary Python. The whole directive is parsed with
`ast.parse(..., mode="eval")` (parsing, not execution) so nested parens,
strings and simple arithmetic (`- 2` etc.) work without a fragile regex;
keyword-argument VALUES are then pulled out with `ast.literal_eval`, per the
spec. Anything the walker does not explicitly allow (a bare name, a second
call, an attribute lookup outside `cps2.claims.*`, a positional argument)
is a malformed directive -- a HARD ERROR, never a silent skip.

An unregistered callable name is also a HARD ERROR, not a skip -- per the
absent-not-zero rule, a directive nobody implemented yet must be loud.

EXPECTATIONS. A pass prints `docs-check ok` and exits 0. A failure prints
`<file>:<line>: expected <expr>, got <actual>` (mismatches) or
`<file>:<line>: <problem>` (unregistered callables, malformed directives)
for each problem, and exits 1.
"""
from __future__ import annotations

import argparse
import ast
import operator
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.claims import REGISTRY  # noqa: E402
from cps2.gamepack import repo_root  # noqa: E402

_REGISTRY_PREFIX = "cps2.claims."

_FENCE_OPEN = re.compile(r"^```docs-check\s*$")
_FENCE_CLOSE = re.compile(r"^```\s*$")
_INLINE = re.compile(r"<!--\s*docs-check:\s*(.+?)\s*-->")
_TRAILING_COMMENT = re.compile(r"(?<!['\"])\s+#.*$")

_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
}
_ALLOWED_CMPOPS = {
    ast.Eq: ("==", operator.eq),
    ast.NotEq: ("!=", operator.ne),
    ast.Lt: ("<", operator.lt),
    ast.LtE: ("<=", operator.le),
    ast.Gt: (">", operator.gt),
    ast.GtE: (">=", operator.ge),
}


class DirectiveError(Exception):
    """A directive could not be resolved -- malformed syntax, an
    unregistered callable, or a disallowed construct. Always a hard error;
    `check()` never treats this as "nothing to check"."""


@dataclass
class Directive:
    path: Path
    line: int
    text: str


@dataclass
class Problem:
    path: Path
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


# ---------------------------------------------------------------------------
# scanning docs for directives
# ---------------------------------------------------------------------------


def find_directives(path: Path) -> list[Directive]:
    """Every `docs-check:` inline comment and `docs-check` fenced block in
    `path`, each as its own `Directive` with the 1-based line it came from."""
    directives: list[Directive] = []
    in_block = False
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw.strip()
        if in_block:
            if _FENCE_CLOSE.match(stripped):
                in_block = False
                continue
            text = _TRAILING_COMMENT.sub("", raw).strip()
            if text:
                directives.append(Directive(path, lineno, text))
            continue
        if _FENCE_OPEN.match(stripped):
            in_block = True
            continue
        m = _INLINE.search(raw)
        if m:
            directives.append(Directive(path, lineno, m.group(1).strip()))
    return directives


def _docs() -> list[Path]:
    root = repo_root()
    # `wiki/tiddlers/**/*.tid` is the documentation corpus now -- see the
    # module docstring. Directives inside a .tid body are plain
    # `<!-- docs-check: ... -->` comments or ```docs-check fences, so
    # find_directives() needs no change; only the file-discovery glob moved.
    return sorted((root / "wiki" / "tiddlers").rglob("*.tid"))


# ---------------------------------------------------------------------------
# resolving one directive -- parsed, never eval'd
# ---------------------------------------------------------------------------


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted_name(node.value)}.{node.attr}"
    raise DirectiveError(f"not a dotted callable name: {ast.dump(node)}")


def _call_registered(node: ast.Call):
    dotted = _dotted_name(node.func)
    if not dotted.startswith(_REGISTRY_PREFIX):
        raise DirectiveError(
            f"callable must be in the cps2.claims registry (start with "
            f"{_REGISTRY_PREFIX!r}), got {dotted!r}"
        )
    name = dotted[len(_REGISTRY_PREFIX):]
    func = REGISTRY.get(name)
    if func is None:
        raise DirectiveError(
            f"unregistered callable {dotted!r} -- not in cps2.claims.REGISTRY; "
            f"add it there or fix the directive. Known callables: "
            f"{', '.join(sorted(REGISTRY))}"
        )
    if node.args:
        raise DirectiveError(f"{dotted}: positional arguments are not allowed, use kwargs")
    kwargs = {}
    for kw in node.keywords:
        if kw.arg is None:
            raise DirectiveError(f"{dotted}: **kwargs expansion is not allowed")
        try:
            kwargs[kw.arg] = ast.literal_eval(kw.value)
        except (ValueError, SyntaxError) as exc:
            raise DirectiveError(
                f"{dotted}: keyword {kw.arg!r} is not a literal ({exc})"
            ) from None
    return func(**kwargs)


def _eval_value(node: ast.AST):
    """Evaluate the left-hand side of a directive: exactly one registered
    call, optionally wrapped in simple arithmetic (`- 2`, matching the
    spec's own `palmod_unit_count(...) - 2 == 28` example). No names, no
    second call, nothing else -- anything outside this small whitelist is a
    malformed directive, not silently skipped."""
    if isinstance(node, ast.Call):
        return _call_registered(node)
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left = _eval_value(node.left)
        right = _eval_value(node.right)
        return _ALLOWED_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval_value(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    raise DirectiveError(f"unsupported expression on the left-hand side: {ast.dump(node)}")


def resolve(directive: Directive):
    """Parse and evaluate one directive. Returns (actual, op_symbol, expected).
    Raises DirectiveError for anything malformed -- never returns a
    "skip" sentinel."""
    try:
        tree = ast.parse(directive.text, mode="eval")
    except SyntaxError as exc:
        raise DirectiveError(f"not valid syntax: {exc}") from None
    body = tree.body
    if not isinstance(body, ast.Compare) or len(body.ops) != 1 or len(body.comparators) != 1:
        raise DirectiveError(
            "directive must be a single comparison: <callable>(<kwargs>) <op> <literal>"
        )
    op_type = type(body.ops[0])
    if op_type not in _ALLOWED_CMPOPS:
        raise DirectiveError(f"unsupported comparison operator: {ast.dump(body.ops[0])}")
    op_symbol, op_fn = _ALLOWED_CMPOPS[op_type]
    actual = _eval_value(body.left)
    try:
        expected = ast.literal_eval(body.comparators[0])
    except (ValueError, SyntaxError) as exc:
        raise DirectiveError(f"right-hand side is not a literal: {exc}") from None
    return actual, op_symbol, op_fn, expected


# ---------------------------------------------------------------------------
# check() / main()
# ---------------------------------------------------------------------------


def check(paths: list[Path], show_all: bool = False) -> list[Problem]:
    problems: list[Problem] = []
    for path in paths:
        for directive in find_directives(path):
            try:
                actual, op_symbol, op_fn, expected = resolve(directive)
            except DirectiveError as exc:
                problems.append(Problem(path, directive.line, str(exc)))
                continue
            ok = op_fn(actual, expected)
            if show_all:
                status = "ok" if ok else "FAIL"
                print(f"  {status:4s} {path}:{directive.line}: {directive.text}")
            if not ok:
                problems.append(Problem(
                    path, directive.line,
                    f"expected {directive.text}, got {actual!r}",
                ))
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="show every directive checked")
    args = ap.parse_args(argv)

    problems = check(_docs(), show_all=args.list)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"\nFAIL: {len(problems)} docs-check mismatch(es)", file=sys.stderr)
        return 1
    print("\ndocs-check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Catch a generated page referencing a module-level constant that no longer
exists.

WHY THIS EXISTS. `node --check` validates syntax and nothing else -- it never
resolves a name. Swapping the sprite viewer's tile blob for the PNG atlas
deleted `TILE_INDEX` but left `TILE_INDEX.has(abs)` in the draw loop. Syntax
check, 154 tests and check_all were all green on a page that threw
`ReferenceError` on its first draw and rendered nothing.

WHY IT IS THIS NARROW. The first attempt tried to find every undefined
identifier: collect all bindings, all references, subtract. On the real page
that reported 100+ names, nearly all false -- English words leaking out of
strings that a regex could not reliably strip, because JavaScript cannot be
lexed by regex. A check with that much noise gets switched off, so it is
worth less than no check.

This checks one thing instead, and reliably: every `SCREAMING_SNAKE_CASE`
identifier the script REFERENCES must also be DECLARED in it. That shape is
exactly what module-level constants use, which is exactly what gets deleted
in a refactor and left behind at a call site. English prose does not collide
with it, so strings and comments cannot produce a false alarm.

What it does NOT catch, stated so nobody mistakes it for more: a missing
lowerCamelCase function, a name declared in one scope and used in another,
or anything at all about behaviour. It is one guard against one recurring
mistake.

Stdlib only.
"""
from __future__ import annotations

import re

_SCREAMING = re.compile(r"\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[A-Z]{2,})\b")
_DECLARED = re.compile(
    r"\b(?:const|let|var|function|class)\s+([A-Z][A-Z0-9_]*)\b")
# `const {A, B} = ...` and `import {A} from ...`
_DESTRUCTURED = re.compile(r"\b(?:const|let|var)\s*\{([^}]*)\}\s*=")

# Screaming-case names a browser provides. Short, because the shape is rare.
BROWSER_CONSTANTS = frozenset({"NaN", "Infinity", "URL", "JSON", "DOM"})


def strip_literals(js: str) -> str:
    """Comments and string/template literals blanked, by a character scan.

    NOT a regex: a regex cannot tell a quote inside a comment from one that
    opens a string, and the first version of this module produced 100+ false
    alarms exactly there. A small state machine can.

    REGEX LITERALS MUST BE HANDLED, and skipping them is not an option -- the
    first attempt tried, and `.replace(/"/g, "&quot;")` desynchronised the
    whole scan: the `"` inside the regex opened a phantom string, 76% of the
    file vanished, and the checker then reported the code it had eaten as
    clean. A checker that silently stops looking is worse than none.

    A `/` starts a regex when the previous meaningful character cannot end an
    expression -- after `(`, `,`, `=`, `:`, `[`, `!`, `&`, `|`, `?`, `{`, `}`,
    `;`, `return`, or at the start. Otherwise it is division. That rule is not
    the full grammar but covers every literal these generators emit."""
    out = []
    i, n = 0, len(js)
    prev = ""          # last non-space character emitted as code
    while i < n:
        c = js[i]
        nxt = js[i + 1] if i + 1 < n else ""
        if c == "/" and nxt not in "/*" and (prev == "" or prev in "(,=:[!&|?{};"):
            i += 1                                    # regex literal
            while i < n and js[i] != "/":
                i += 2 if js[i] == "\\" else 1
            i += 1
            out.append(" ")
            prev = ")"                                # a regex ends an expression
            continue
        if c == "/" and nxt == "/":
            while i < n and js[i] != "\n":
                i += 1
        elif c == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (js[i] == "*" and js[i + 1] == "/"):
                i += 1
            i += 2
        elif c in "'\"`":
            quote = c
            i += 1
            while i < n and js[i] != quote:
                i += 2 if js[i] == "\\" else 1
            i += 1
            out.append(" ")
            prev = ")"
        else:
            out.append(c)
            if not c.isspace():
                prev = c
            i += 1
    return "".join(out)


def declared_constants(js: str) -> set[str]:
    names = set(_DECLARED.findall(js))
    for match in _DESTRUCTURED.finditer(js):
        names.update(re.findall(r"[A-Z][A-Z0-9_]*", match.group(1)))
    return names


def referenced_constants(js: str) -> set[str]:
    """Screaming-case names used as values.

    Property accesses are dropped first: `DATA.ATLAS_INDEX` references `DATA`
    but not `ATLAS_INDEX`, which is a key on an object rather than a name in
    scope."""
    without_props = re.sub(r"\.\s*[A-Za-z_$][A-Za-z0-9_$]*", ".", js)
    return set(_SCREAMING.findall(without_props))


def undefined_constants(js: str, allow: frozenset[str] = frozenset()) -> list[str]:
    """Sorted screaming-case names referenced but never declared."""
    clean = strip_literals(js)
    missing = (referenced_constants(clean) - declared_constants(clean)
               - BROWSER_CONSTANTS - allow)
    return sorted(missing)

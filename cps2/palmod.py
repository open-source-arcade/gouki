"""CPS2-general reader for PalMod's per-game palette definition headers.

PalMod (github.com/PhilLiu/PalMod) ships a `*_A_DEF.h` header per title that
declares:

  - one `const sGame_PaletteDataset NAME[] = { ... };` array per palette
    group (a run of same-length palettes with a shared sprite pairing), and
  - a three-level `const sDescTreeNode NAME[] = { ... };` tree that gives
    those arrays their human names: unit (character) -> collection (an
    ISM/button axis, e.g. "X-Ism Punch") -> leaf array.

This module parses that header (and, for sprite-id resolution, the sibling
`ImgIdDef.h`) into a flat list of `PaletteEntry` records. It is pure text
parsing: stdlib only, no dependency on any other `cps2` module.

Six historical hazards this reader must not repeat (see task-6 brief):

  1. Offsets are frequently `BASE + DELTA` arithmetic, not bare hex
     literals -- these must be evaluated, never matched with a regex that
     only understands a single hex token.
  2. Some arrays live inside `#ifdef SYMBOL ... #endif` blocks for symbols
     PalMod never defines (e.g. `USE_OLD_STYLE_SFA3_STAGES`). Those arrays
     are dead code -- often duplicate-named copies of live arrays -- and
     must be excluded. TRUST BOUNDARY: only validated against SFA3 and
     VSAV (both confirmed flat/non-nested); see `strip_dead_ifdefs` for
     what it does and does not handle before pointing this at title #3.
  3. Trailing struct fields are frequently omitted. `indexImgToUse`
     omitted means "no sprite" (`INVALID_IMAGE_SET`, 0xFFFF), NOT sprite 0.
     `indexOffsetToUse` omitted means sub-sprite 0.
  4. One DEF header can serve several ROM revisions with different unit
     sets; callers may need to select a subset of the live tree.
  5. A symbol (e.g. `m_rgCRC32Data`) can be declared more than once in one
     header, once per class/ROM-revision. Structures must be scoped to the
     class body they were found in, not looked up by bare name.
  6. Each unit in the tree carries its own `nROMShift`, which must be
     carried through to every entry produced from that unit (0 for SFA3;
     non-zero for titles like SSF2/SFZ3U that need it).
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

INVALID_IMAGE_SET = 0xFFFF

# Marker file used to identify a PalMod checkout by content.
_PALMOD_MARKER = Path("palmod") / "Game" / "ImgIdDef.h"


@dataclass
class PaletteEntry:
    """One row of a PalMod `sGame_PaletteDataset` array, resolved against
    its position in the `sDescTreeNode` tree.

    Required fields (task-6 interface): name, file_offset, end_offset,
    byte_length, image_set, image_index, array, character, group.

    Additional fields carry the rest of what the tree walk and the struct
    literal expose; they are needed to reproduce PalMod's own bookkeeping
    (dead-sprite detection, ROM-revision shifts, stable per-unit ids).
    """

    name: Optional[str]
    file_offset: Optional[int]
    end_offset: Optional[int]
    byte_length: Optional[int]
    image_set: int
    image_index: Optional[int]
    array: str
    character: str
    group: str

    color_count: Optional[int] = None
    image_set_name: Optional[str] = None
    has_sprite: bool = False
    pairing: Optional[str] = None
    extra_processing: Optional[str] = None
    index_in_array: int = 0
    def_line: int = 0
    unit_index: int = 0
    collection_index: int = 0
    unit_rom_shift: int = 0
    sprite_name_canonical: Optional[str] = None
    palette_id_in_unit: int = 0


# --------------------------------------------------------------------------
# find_palmod
# --------------------------------------------------------------------------
def find_palmod() -> Path:
    """Locate a PalMod checkout by content, honouring `GOUKI_PALMOD`.

    A PalMod checkout is identified as a directory containing
    `palmod/Game/ImgIdDef.h`. `GOUKI_PALMOD`, if set, is checked first (and
    must satisfy the marker or this raises). Otherwise a short list of
    conventional sibling locations is probed. Never hardcode a path to a
    specific machine's checkout.
    """
    override = os.environ.get("GOUKI_PALMOD")
    if override:
        root = Path(override).expanduser()
        if (root / _PALMOD_MARKER).is_file():
            return root
        raise FileNotFoundError(
            f"GOUKI_PALMOD={override!r} does not contain {_PALMOD_MARKER}"
        )

    candidates = [
        Path.home() / "dev" / "PalMod",
        Path.home() / "PalMod",
        Path.cwd() / "PalMod",
        Path.cwd().parent / "PalMod",
    ]
    for root in candidates:
        if (root / _PALMOD_MARKER).is_file():
            return root

    raise FileNotFoundError(
        "could not locate a PalMod checkout (looked for "
        f"{_PALMOD_MARKER} under {', '.join(str(c) for c in candidates)}); "
        "set GOUKI_PALMOD to override"
    )


# --------------------------------------------------------------------------
# low-level text parsing (stdlib only)
# --------------------------------------------------------------------------
def _strip_comments(src: str) -> str:
    """Remove // and /* */ comments while preserving string/char literals."""
    out = []
    i = 0
    n = len(src)
    while i < n:
        c = src[i]
        if c == '"' or c == "'":
            quote = c
            j = i + 1
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == quote:
                    j += 1
                    break
                j += 1
            out.append(src[i:j])
            i = j
        elif c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            j = n if j == -1 else j
            out.append(" ")
            i = j
        elif c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append(" ")
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _match_brace(src: str, open_idx: int) -> int:
    """Return the index just past the '}' matching the '{' at open_idx."""
    depth = 0
    i = open_idx
    n = len(src)
    while i < n:
        c = src[i]
        if c == '"':
            i += 1
            while i < n:
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i] == '"':
                    break
                i += 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced braces")


_ARRAY_RE = re.compile(
    r"\bconst\s+(?P<type>[A-Za-z_][A-Za-z0-9_:]*)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"\s*\[\s*\]\s*=\s*\{",
    re.M,
)


def _find_arrays(src: str):
    """Yield (type, name, body_without_outer_braces, line_number).

    `line_number` is 1-based, counted in `src` as given (i.e. after
    whatever dead-code stripping the caller already applied) -- this keeps
    it self-consistent for diffing against a previously generated JSON.
    """
    for m in _ARRAY_RE.finditer(src):
        open_idx = m.end() - 1
        end = _match_brace(src, open_idx)
        body = src[open_idx + 1 : end - 1]
        line = src.count("\n", 0, m.start()) + 1
        yield m.group("type"), m.group("name"), body, line


def _split_groups(body: str):
    """Split an array body into its top-level `{...}` initializer groups."""
    groups = []
    i = 0
    n = len(body)
    while i < n:
        if body[i] == "{":
            end = _match_brace(body, i)
            groups.append(body[i + 1 : end - 1])
            i = end
        else:
            i += 1
    return groups


def _split_fields(group: str):
    """Split one initializer group on top-level commas."""
    fields = []
    depth = 0
    cur = []
    i = 0
    n = len(group)
    while i < n:
        c = group[i]
        if c == '"':
            j = i + 1
            while j < n:
                if group[j] == "\\":
                    j += 2
                    continue
                if group[j] == '"':
                    j += 1
                    break
                j += 1
            cur.append(group[i:j])
            i = j
            continue
        if c in "({[":
            depth += 1
        elif c in ")}]":
            depth -= 1
        if c == "," and depth == 0:
            fields.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        fields.append(tail)
    return fields


_STR_RE = re.compile(r'^L?"((?:[^"\\]|\\.)*)"$')


def _parse_string(field: Optional[str]) -> Optional[str]:
    if field is None:
        return None
    m = _STR_RE.match(field.strip())
    if not m:
        return None
    return m.group(1).replace('\\"', '"').replace("\\\\", "\\")


# ---- arithmetic-offset evaluation (hazard 1) ------------------------------
#
# Offset fields look like `0x32a12 + 0x00`, `0x1000 - 8`, `(0x10 << 2)`.
# ast.literal_eval() cannot evaluate a BinOp of two plain ints (it only
# special-cases the `real +/- imagj` complex-number shape), so it is not
# usable directly here. We parse with `ast.parse(..., mode="eval")` and walk
# the resulting tree ourselves, allowing only integer constants and a small,
# explicit whitelist of arithmetic operators. This is never `eval()`, and
# it is not a regex that matches a bare hex literal -- it evaluates the
# expression exactly like a C++ compiler's constant folder would.
_ALLOWED_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Div: lambda a, b: a // b,
    ast.LShift: lambda a, b: a << b,
    ast.RShift: lambda a, b: a >> b,
    ast.BitAnd: lambda a, b: a & b,
    ast.BitOr: lambda a, b: a | b,
    ast.BitXor: lambda a, b: a ^ b,
}


def _eval_int_node(node: ast.AST) -> int:
    if isinstance(node, ast.Expression):
        return _eval_int_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        val = _eval_int_node(node.operand)
        return val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        return _ALLOWED_BINOPS[type(node.op)](
            _eval_int_node(node.left), _eval_int_node(node.right)
        )
    raise ValueError(f"unsupported node in offset expression: {ast.dump(node)}")


def parse_int_expr(field: Optional[str]) -> Optional[int]:
    """Evaluate a C++ integer-literal expression field, or None.

    Handles hex (`0x...`), decimal, and the small arithmetic PalMod's DEF
    headers actually use (`+ - * / << >> & | ^`, with parens). Returns None
    for anything that isn't a pure numeric expression (e.g. an identifier
    like a sprite-enum name, which the caller resolves separately).
    """
    if field is None:
        return None
    f = field.strip()
    if not f:
        return None
    if not re.match(r"^[0-9a-fA-FxX\s\+\-\*/\(\)<>&|\^UuLl]*$", f):
        return None
    if not re.search(r"[0-9]", f):
        return None
    # Strip C/C++ integer suffixes (0x00u, 100L, ...) token by token.
    f = re.sub(r"(0[xX][0-9a-fA-F]+|\d+)[UuLl]*", r"\1", f)
    try:
        tree = ast.parse(f, mode="eval")
    except SyntaxError:
        return None
    try:
        return _eval_int_node(tree)
    except ValueError:
        return None


# ---- dead #ifdef stripping (hazard 2) -------------------------------------
#
# TRUST BOUNDARY -- read before pointing this at a title beyond SFA3/VSAV:
#
#   - Only `#ifdef SYMBOL`, `#else`, and `#endif` are recognised. `#ifndef`,
#     `#if defined(...)`, `#if SYMBOL`, and `#elif` all pass through
#     UNHANDLED -- any conditional written with one of those stays in the
#     output verbatim (both branches, directives included), regardless of
#     whether its symbol is live. This is the same "validated on 2 of 20
#     titles" gap as the nesting one below, just in a different shape.
#   - Nesting is resolved by iterating the two regexes below to a fixed
#     point (innermost complete block collapses first, then the next pass
#     sees a simpler string), not by a real stack-based scanner. This is
#     provably correct for `#ifdef`s that don't overlap arbitrarily, and it
#     is what SFA3_A_DEF.h and VSAV_A_DEF.h actually use (both confirmed
#     flat -- zero `#ifdef` in VSAV, one non-nested block in SFA3). It is
#     NOT proven correct for two DIFFERENT symbols' `#ifdef`/`#endif` pairs
#     genuinely nested inside each other (e.g. `#ifdef A ... #ifdef B ...
#     #endif ... #endif`): the non-greedy `.*?` in `_IFDEF_BLOCK` can pair
#     the outer `#ifdef` with the INNER `#endif`, leaving the true outer
#     `#endif` as stray unmatched text and the tail of the outer block
#     unstripped. Before trusting this on a new title, grep it for nested
#     `#ifdef` (a `#ifdef` line appearing before the next `#endif` of an
#     already-open block) and spot-check the result if found.
_IFDEF_BLOCK = re.compile(
    r"^[ \t]*#\s*ifdef[ \t]+([A-Za-z_][A-Za-z0-9_]*)[^\n]*\n"
    r"(.*?)"
    r"^[ \t]*#\s*endif[^\n]*$",
    re.M | re.S,
)
_IFDEF_ELSE_BLOCK = re.compile(
    r"^[ \t]*#\s*ifdef[ \t]+([A-Za-z_][A-Za-z0-9_]*)[^\n]*\n"
    r"(.*?)"
    r"^[ \t]*#\s*else[^\n]*\n"
    r"(.*?)"
    r"^[ \t]*#\s*endif[^\n]*$",
    re.M | re.S,
)


def strip_dead_ifdefs(src: str, live_symbols=()):
    """Drop `#ifdef SYMBOL ... [#else ...] #endif` bodies not in
    `live_symbols`.

    Nested blocks are resolved by iterating to a fixed point (innermost
    complete block first). `#ifdef/#else/#endif` is handled: when the
    symbol is not live, an `#else` body (if present) is kept in its place;
    when the symbol is live, the `#ifdef` body is kept and any `#else`
    body is dropped. Returns (stripped_src, removed_symbols).

    Only validated against SFA3 and VSAV (both confirmed flat/non-nested).
    `#ifndef`/`#if defined(...)`/`#elif` are not recognised and pass
    through untouched; two DIFFERENT symbols' blocks genuinely nested
    inside each other can be mis-paired by the fixed-point regex approach.
    See the module-level comment above `_IFDEF_BLOCK` for the full trust
    boundary before using this on a title other than SFA3/VSAV.
    """
    live = set(live_symbols)
    removed = []

    def repl_with_else(m):
        sym, if_body, else_body = m.group(1), m.group(2), m.group(3)
        if sym in live:
            return if_body
        removed.append(sym)
        return else_body

    def repl_plain(m):
        sym, body = m.group(1), m.group(2)
        if sym in live:
            return body
        removed.append(sym)
        return "\n"

    prev = None
    out = src
    while prev != out:
        prev = out
        out = _IFDEF_ELSE_BLOCK.sub(repl_with_else, out)
        out = _IFDEF_BLOCK.sub(repl_plain, out)
    return out, removed


def _load(path: Path) -> str:
    with open(path, "rb") as fh:
        raw = fh.read()
    return _strip_comments(raw.decode("utf-8", errors="replace"))


def _resolve_defines(src: str):
    """`#define NAME L"literal"` -> {NAME: literal}, used for tree-node
    descriptions that reference a macro instead of a bare string literal
    (e.g. `k_sfa3NameKey_ChunLi`, used because `Chun-Li` collides with a
    C++ identifier elsewhere)."""
    out = {}
    for m in re.finditer(
        r"#define\s+([A-Za-z_][A-Za-z0-9_]*)\s+L?\"((?:[^\"\\]|\\.)*)\"", src
    ):
        out[m.group(1)] = m.group(2)
    return out


# --------------------------------------------------------------------------
# ImgIdDef.h : CHARACTERS_CPS2 sprite-id enum
# --------------------------------------------------------------------------
def _parse_cps2_sprite_enum(imgiddef_src: str):
    """`enum CHARACTERS_CPS2 { indexCPS2Sprites_Ryu, ... }` -> name -> value.

    Flat, implicitly-numbered enum shared by every PalMod title whose
    sCoreGameData names IMGDAT_SECTION_CPS2 -- a sprite id means the same
    thing across every CPS2 title.
    """
    m = re.search(r"\benum\s+CHARACTERS_CPS2\s*\{", imgiddef_src)
    if not m:
        return {}
    end = _match_brace(imgiddef_src, m.end() - 1)
    body = imgiddef_src[m.end() : end - 1]
    names = {}
    value = 0
    for tok in body.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "=" in tok:
            lhs, rhs = tok.split("=", 1)
            explicit = parse_int_expr(rhs)
            if explicit is not None:
                value = explicit
            tok = lhs.strip()
        names[tok] = value
        value += 1
    return names


# --------------------------------------------------------------------------
# SFA3_A_DEF.h-shaped headers: palette arrays + desc tree
# --------------------------------------------------------------------------
def _parse_palette_arrays(src: str, sprite_enum: dict):
    """array name -> list of raw entry dicts, for every `sGame_PaletteDataset`
    array in `src` (other struct types found by `_find_arrays` are ignored).

    Scoped to `type == "sGame_PaletteDataset"` rather than keying by bare
    name alone (hazard 5): a *_A_DEF.h header only ever declares one
    `sGame_PaletteDataset` per name in practice, but filtering by type
    guards against accidental collision with an unrelated same-named array
    of a different struct type.
    """
    arrays: dict[str, list[dict]] = {}
    order = []
    for typ, name, body, line in _find_arrays(src):
        if typ != "sGame_PaletteDataset":
            continue
        entries = []
        for idx, g in enumerate(_split_groups(body)):
            f = _split_fields(g)
            pal_name = _parse_string(f[0]) if f else None
            start = parse_int_expr(f[1]) if len(f) > 1 else None
            endoff = parse_int_expr(f[2]) if len(f) > 2 else None
            if start is None or endoff is None:
                # A palette entry whose byte range can't be resolved isn't
                # usable and isn't counted -- this only triggers when the
                # offset evaluator itself is broken (real *_A_DEF.h rows
                # always resolve here); see the arithmetic-offset hazard.
                continue

            # field 3 = indexImgToUse   (sprite id;      omitted -> INVALID)
            # field 4 = indexOffsetToUse (sub-sprite idx; omitted -> 0)
            img_set_tok = f[3].strip() if len(f) > 3 and f[3].strip() else None
            img_idx_tok = f[4].strip() if len(f) > 4 and f[4].strip() else None
            pairing_tok = f[5].strip() if len(f) > 5 and f[5].strip() else None
            extraproc_tok = f[6].strip() if len(f) > 6 and f[6].strip() else None

            if img_set_tok is None:
                img_set_val = INVALID_IMAGE_SET
            elif img_set_tok in sprite_enum:
                img_set_val = sprite_enum[img_set_tok]
            else:
                parsed = parse_int_expr(img_set_tok)
                img_set_val = parsed if parsed is not None else INVALID_IMAGE_SET

            # Only a truly *omitted* field 4 defaults to 0. A field 4 that
            # is present but doesn't resolve to a number (e.g. an enum name
            # used as a marker, not a sub-sprite offset) is left as None --
            # collapsing it to 0 would misrepresent "unresolved" as "first
            # sub-sprite".
            img_idx_val = 0 if img_idx_tok is None else parse_int_expr(img_idx_tok)

            entries.append(
                {
                    "name": pal_name,
                    "file_offset": start,
                    "end_offset": endoff,
                    "byte_length": (
                        (endoff - start)
                        if (start is not None and endoff is not None)
                        else None
                    ),
                    "color_count": (
                        (endoff - start) // 2
                        if (start is not None and endoff is not None)
                        else None
                    ),
                    "image_set": img_set_val,
                    "image_set_name": img_set_tok,
                    "image_index": img_idx_val,
                    "has_sprite": img_set_tok is not None,
                    "pairing": pairing_tok,
                    "extra_processing": extraproc_tok,
                    "array": name,
                    "index_in_array": idx,
                    "def_line": line,
                }
            )
        arrays[name] = entries
        order.append(name)
    return arrays, order


def _parse_desc_trees(src: str):
    """(class="sDescTreeNode") name -> list of
    {desc, child_type, child_array, rom_shift}."""
    trees = {}
    for typ, name, body, line in _find_arrays(src):
        if typ != "sDescTreeNode":
            continue
        nodes = []
        for g in _split_groups(body):
            f = _split_fields(g)
            if not f:
                continue
            desc = _parse_string(f[0])
            if desc is None:
                desc = f[0].strip()  # e.g. a #define'd literal
            child_type = f[1].strip() if len(f) > 1 else None
            child = None
            if len(f) > 2:
                mm = re.search(
                    r"\(\s*void\s*\*\s*\)\s*([A-Za-z_][A-Za-z0-9_]*)", f[2]
                )
                child = mm.group(1) if mm else f[2].strip()
            rom_shift = parse_int_expr(f[4]) if len(f) > 4 else 0
            nodes.append(
                {
                    "desc": desc,
                    "child_type": child_type,
                    "child_array": child,
                    "rom_shift": rom_shift or 0,
                }
            )
        trees[name] = nodes
    return trees


def _find_units_tree_name(def_stem: str, trees: dict) -> str:
    """The root of the 3-level unit -> collection -> array tree.

    Convention: `<STEM>_UNITS` (e.g. `SFA3_A_DEF` -> `SFA3_A_UNITS`). Falls
    back to the one `sDescTreeNode` array that no other tree references as
    a child -- i.e. the root of the forest -- if the convention misses.
    """
    stem = def_stem
    if stem.upper().endswith("_DEF"):
        stem = stem[: -len("_DEF")]
    candidate = f"{stem}_UNITS"
    if candidate in trees:
        return candidate

    referenced = set()
    for nodes in trees.values():
        for node in nodes:
            if node["child_array"] in trees:
                referenced.add(node["child_array"])
    roots = [name for name in trees if name not in referenced]
    if len(roots) == 1:
        return roots[0]
    raise ValueError(
        f"could not identify the unit tree root for {def_stem!r}: "
        f"tried {candidate!r}, found {len(roots)} un-referenced trees {roots!r}"
    )


def _load_sprite_enum(game_dir: Path):
    """Read `<game_dir>/ImgIdDef.h` and return (enum_by_name, sprite_by_value)."""
    sprite_enum = {}
    img_path = game_dir / "ImgIdDef.h"
    if img_path.is_file():
        img_src = _load(img_path)
        img_src, _ = strip_dead_ifdefs(img_src, live_symbols=())
        sprite_enum = _parse_cps2_sprite_enum(img_src)
    sprite_by_value = {}
    for k, v in sprite_enum.items():
        sprite_by_value.setdefault(v, k)
    return sprite_enum, sprite_by_value


def _walk_units(def_src: str, def_stem: str, sprite_enum: dict, sprite_by_value: dict,
                 unit_filter: Optional[Callable[[str], bool]] = None):
    """Walk the 3-level unit(character) -> collection(group) -> leaf-array
    tree in an already dead-code-stripped `*_A_DEF.h` source.

    Returns (entries, unit_records, pal_arrays, pal_order, used_arrays,
    units_name).
    """
    defines = _resolve_defines(def_src)
    pal_arrays, pal_order = _parse_palette_arrays(def_src, sprite_enum)
    trees = _parse_desc_trees(def_src)

    units_name = _find_units_tree_name(def_stem, trees)
    units = trees[units_name]

    entries: list[PaletteEntry] = []
    unit_records = []
    used_arrays = set()
    per_unit_counter: dict[int, int] = {}
    for unit_index, unit in enumerate(units):
        character = defines.get(unit["desc"], unit["desc"])
        if unit_filter is not None and not unit_filter(character):
            continue
        coll_name = unit["child_array"]
        collection = trees.get(coll_name, [])
        collections_out = []
        for coll_index, node in enumerate(collection):
            group = defines.get(node["desc"], node["desc"])
            arr_name = node["child_array"]
            arr = pal_arrays.get(arr_name)
            if arr is None:
                collections_out.append(
                    {
                        "group": group,
                        "array": arr_name,
                        "entry_count": 0,
                        "unresolved": True,
                    }
                )
                continue
            used_arrays.add(arr_name)
            for raw in arr:
                count = per_unit_counter.get(unit_index, 0)
                entries.append(
                    PaletteEntry(
                        name=raw["name"],
                        file_offset=raw["file_offset"],
                        end_offset=raw["end_offset"],
                        byte_length=raw["byte_length"],
                        image_set=raw["image_set"],
                        image_index=raw["image_index"],
                        array=raw["array"],
                        character=character,
                        group=group,
                        color_count=raw["color_count"],
                        image_set_name=raw["image_set_name"],
                        has_sprite=raw["has_sprite"],
                        pairing=raw["pairing"],
                        extra_processing=raw["extra_processing"],
                        index_in_array=raw["index_in_array"],
                        def_line=raw["def_line"],
                        unit_index=unit_index,
                        collection_index=coll_index,
                        unit_rom_shift=unit["rom_shift"],
                        sprite_name_canonical=sprite_by_value.get(raw["image_set"]),
                        palette_id_in_unit=count,
                    )
                )
                per_unit_counter[unit_index] = count + 1
            collections_out.append(
                {"group": group, "array": arr_name, "entry_count": len(arr)}
            )
        unit_records.append(
            {
                "unit_index": unit_index,
                "character": character,
                "collection_symbol": coll_name,
                "rom_shift": unit["rom_shift"],
                "collections": collections_out,
            }
        )

    return entries, unit_records, pal_arrays, pal_order, used_arrays, units_name


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------
def parse_def(
    path: Path,
    unit_filter: Optional[Callable[[str], bool]] = None,
) -> list:
    """Parse a PalMod `*_A_DEF.h` header into a flat list of `PaletteEntry`.

    Walks the header's `sDescTreeNode` unit tree (unit=character ->
    collection=group -> leaf `sGame_PaletteDataset` array) and returns one
    `PaletteEntry` per live struct-literal row reachable from that walk.
    Arrays not referenced by the tree, and anything inside a dead `#ifdef`
    block, are excluded.

    `unit_filter`, if given, is called with each unit's character name and
    only units for which it returns True are walked (hazard 4: one header
    can serve several ROM revisions with different unit sets). Default is
    the full live tree.
    """
    path = Path(path)
    def_src = _load(path)
    def_src, _dead = strip_dead_ifdefs(def_src, live_symbols=())

    sprite_enum, sprite_by_value = _load_sprite_enum(path.parent)

    entries, _units, _arrays, _order, _used, _units_name = _walk_units(
        def_src, path.stem, sprite_enum, sprite_by_value, unit_filter
    )
    return entries


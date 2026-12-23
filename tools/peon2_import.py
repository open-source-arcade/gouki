#!/usr/bin/env python3
"""Turn peon2's independently-authored SFA3 training-mode Lua into a
disassembly-verified annotation seed.

peon2 (fbneo-training-mode's cps2-hitboxes.lua / games/sfa3/sfa3.lua)
asserts a pile of RAM addresses and player-struct offsets for Street
Fighter Alpha 3 with no citation beyond a handful of code-address comments.
SFA3 has no Ghidra project and almost no published reverse engineering, so
none of those claims get admitted into this repo on the Lua author's say-so
alone: every one is looked up in the *decrypted* CPS2 image, disassembled
with cps2.dasm, and only admitted -- as CONFIRMED, PARTIAL, or UNCONFIRMED
-- once the claimed constant(s) are seen where the claim says they should
be.

Usage:
    python3 tools/peon2_import.py             # (re)generate the seed JSON
    python3 tools/peon2_import.py --check      # re-verify the committed JSON
    python3 tools/peon2_import.py --report     # write the disassembly doc

How admission works
--------------------
A single claimed offset appearing *somewhere* in a 4MB ROM proves almost
nothing -- small displacements like +0x38 or +0xA0 are ubiquitous engine
idioms. So entries are grouped into CLUSTERS wherever the Lua source itself
groups two or more constants (a box_list sub-table, a pair of RAM addresses
read together in one Lua function, the running set of constants "in scope"
at each of the five code addresses peon2's sfa3 block cites in comments),
and admission is decided by cps2.dasm.verify_offsets's CONJUNCTION rule --
CONFIRMED only when every constant in the cluster is found together, at one
disassembled address, in the same instruction window. An entry with no
cluster partner is verified alone and is deliberately capped below
CONFIRMED (see _WEAK_VERDICT_CAP) -- a single hit standing alone is not
proof, and this tool records that honestly rather than promoting it.

Nothing here is invented if disassembly does not back it up: an offset this
tool cannot place is recorded UNCONFIRMED, with empty evidence, not
dropped.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack, repo_root  # noqa: E402

# ---------------------------------------------------------------------------
# Locating the peon2 sources by content (never a hardcoded cross-repo path)
# ---------------------------------------------------------------------------

_HITBOXES_REL = Path("fbneo-training-mode") / "hitboxes" / "cps2-hitboxes.lua"
_SFA3_LUA_REL = Path("fbneo-training-mode") / "games" / "sfa3" / "sfa3.lua"
_MARKER_TEXT = 'games = {"sfa3"}'

# The rest of games/sfa3/ that capability 1 missed: the original survey
# globbed for `*sfa3*` in FILENAMES, and these files are named for their
# CONTENT instead (memory_addresses.lua, constants.lua, gamestate.lua,
# guipages.lua, addon/addons.lua). Only memory_addresses.lua and
# constants.lua carry addresses/values gamestate.lua and sfa3.lua don't
# already state directly; guipages.lua and addon/addons.lua are pure UI/
# addon-loader with no memory claims at all (checked by hand, not just
# grepped -- see docs/sfa3/state-model.md). Both live alongside sfa3.lua,
# found the same content-addressed way as the other two sources rather than
# a second hardcoded path.
_MEMORY_ADDRESSES_NAME = "memory_addresses.lua"
_CONSTANTS_NAME = "constants.lua"


def _cite(path: Path) -> str:
    """A source citation, REPO-RELATIVE where possible.

    These strings travel into the committed JSON, from there into tiddlers,
    and from there into a distributed wiki. An absolute path publishes the
    build machine's home directory to every reader and means nothing on
    theirs. Anything outside the repo keeps its absolute form -- a citation
    that cannot be made relative must stay honest about where it pointed."""
    try:
        return str(path.relative_to(repo_root()))
    except ValueError:
        return str(path)


def find_peon2_sources() -> tuple[Path, Path]:
    """Find the fbneo-training-mode checkout holding both peon2 sources.

    Searched by CONTENT (a directory that actually contains both files, the
    hitboxes one actually mentioning the sfa3 block), not by a fixed path --
    these checkouts get renamed and moved.
    """
    # `reference/` is searched too: fbneo-rr became a submodule of this repo
    # after this finder was written, which moved the checkout from a sibling
    # of gouki to a child of it. The finder is content-addressed precisely so
    # that a move like that costs one line here and no hardcoded path
    # anywhere else -- but the committed JSON and the tiddlers generated from
    # it still carried the old absolute path until `tools/doc_links.py`
    # caught all 76 of them.
    # `reference/` is searched FIRST: fbneo-rr became a submodule of this repo
    # after this finder was written. A loose sibling checkout of the same name
    # also exists on this machine, so order is not cosmetic -- the submodule is
    # pinned by this repo's own commit and the sibling is free to drift, and a
    # source file that resolves differently depending on which sibling
    # directories happen to exist is the kind of thing this repo's rules exist
    # to prevent.
    bases = [repo_root() / "reference", Path.home() / "dev",
             Path.home() / "dev" / "anita", repo_root().parent]
    seen = set()
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if child in seen or not child.is_dir():
                continue
            seen.add(child)
            hitboxes = child / _HITBOXES_REL
            sfa3_lua = child / _SFA3_LUA_REL
            if hitboxes.is_file() and sfa3_lua.is_file():
                if _MARKER_TEXT in hitboxes.read_text(errors="replace"):
                    return hitboxes, sfa3_lua
    raise FileNotFoundError(
        f"could not find a checkout containing {_HITBOXES_REL} and "
        f"{_SFA3_LUA_REL} (with an sfa3 block) under {bases}"
    )


def find_peon2_extra_sources(sfa3_lua_path: Path) -> tuple[Path, Path]:
    """memory_addresses.lua and constants.lua live alongside sfa3.lua in the
    same games/sfa3/ directory -- located relative to the sfa3.lua path
    find_peon2_sources() already resolved by content, not by a second
    hardcoded cross-repo path."""
    memory_addresses = sfa3_lua_path.parent / _MEMORY_ADDRESSES_NAME
    constants = sfa3_lua_path.parent / _CONSTANTS_NAME
    for p in (memory_addresses, constants):
        if not p.is_file():
            raise FileNotFoundError(f"expected {p} alongside {sfa3_lua_path}")
    return memory_addresses, constants


# ---------------------------------------------------------------------------
# Entry model
# ---------------------------------------------------------------------------

@dataclass
class RawEntry:
    name: str
    kind: str
    value: int
    source_file: str
    source_line: int
    search_value: int          # the displacement/immediate to look for in code
    cluster: str = ""          # entries sharing a cluster id are verified together
    base: str = "absolute"     # for ram_address: which base register(s) this displacement is off
    note: str = ""


A5_BASE = 0xFF8000
PLAYER_BASES = (0xFF8400, 0xFF8800)   # P1, P2 struct bases (0x400 apart)


def _relative_search_value(absolute: int) -> tuple[int, str]:
    """Convert an absolute RAM address into the displacement code actually
    uses, per the established addressing facts for this ROM: player structs
    are addressed relative to a per-player base (0xFF8400/0xFF8800), the
    rest of low RAM relative to A5=0xFF8000.

    A base address ITSELF (0xFF8400, 0xFF8800) is not "offset 0 within the
    player struct" -- it is the A5-relative construction of that base
    (established fact: P1 = a5+0x400), so the player-struct bucket only
    claims addresses STRICTLY inside a player's range, never the base word.
    Getting this backwards turned player.base into a search for displacement
    0 -- moveq #0 is one of the most common idioms in the ROM -- and produced
    a confident, wrong match.
    """
    for base in PLAYER_BASES:
        if base < absolute < base + 0x400:
            return absolute - base, "player-relative"
    if A5_BASE <= absolute < A5_BASE + 0x10000:
        return absolute - A5_BASE, "a5-relative"
    return absolute, "absolute"


# ---------------------------------------------------------------------------
# Parsing cps2-hitboxes.lua's sfa3 block
# ---------------------------------------------------------------------------

_HEX = r"0x[0-9A-Fa-f]+"
_CODE_ADDR_RE = re.compile(r'--\s*(?:(\w[\w ]*?):\s*)?(0[0-9A-Fa-f]{5})\b')


def _isolate_sfa3_block(text: str) -> tuple[int, list[str]]:
    """Return (first_line_number, lines) for the `{ games = {"sfa3"}, ... }`
    table literal, found by brace-depth matching from its opening line."""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if _MARKER_TEXT in ln)
    # walk back to the line that opens this record (starts with '{')
    while not lines[start].lstrip().startswith("{"):
        start -= 1
    depth = 0
    block = []
    end = start
    for i in range(start, len(lines)):
        depth += lines[i].count("{") - lines[i].count("}")
        block.append(lines[i])
        if depth <= 0 and i > start:
            end = i
            break
    return start + 1, block   # 1-indexed line numbers


def parse_hitboxes_lua(path: Path) -> tuple[list[RawEntry], list[tuple[int, str, int]]]:
    """Returns (entries, code_citations). code_citations is
    [(addr, label, line)] for every `-- 0xNNNNNN`-shaped comment in the block,
    in source order."""
    first_line, block = _isolate_sfa3_block(path.read_text())
    src = _cite(path)
    entries: list[RawEntry] = []
    citations: list[tuple[int, str, int]] = []
    section = None
    box_idx = -1
    throw_idx = -1

    def add(name, kind, value, line, cluster="", note=""):
        if any(e.name == name for e in entries):
            return   # the same claim, re-encountered (e.g. a field re-read in
                      # a second branch) -- one entry per distinct claim
        entries.append(RawEntry(name, kind, int(value), src, line, int(value), cluster, note))

    for offset, raw in enumerate(block):
        line_no = first_line + offset
        line = raw.strip()

        for label, addr_hex in _CODE_ADDR_RE.findall(raw):
            citations.append((int(addr_hex, 16), label.strip() or f"line{line_no}", line_no))

        m = re.match(r'number\s*=\s*\{players\s*=\s*(\d+),\s*projectiles\s*=\s*(\d+)\}', line)
        if m:
            add("number.players", "count", m.group(1), line_no, cluster="number")
            add("number.projectiles", "count", m.group(2), line_no, cluster="number")
            continue

        if re.match(r'address\s*=\s*\{', line):
            section = "address"
            continue
        if re.match(r'offset\s*=\s*\{', line):
            section = "offset"
            continue
        if line.startswith("box_list"):
            section = "box_list"
            box_idx = 0
            continue
        if line.startswith("throw_box_list"):
            section = "throw_box_list"
            throw_idx = 0
            continue
        if line.startswith("process_throw"):
            section = "process_throw"
            continue
        if line.startswith("active"):
            section = "active"
            continue
        if line.startswith("invulnerable"):
            section = "invulnerable"
            continue
        if line.startswith("unpushable"):
            section = "unpushable"
            continue
        if line.startswith("unthrowable"):
            section = "unthrowable"
            continue
        if line == "},":
            if section in ("address", "offset"):
                section = None
            continue

        if section == "address":
            m = re.match(rf'(\w+)\s*=\s*({_HEX})\s*,?', line)
            if m:
                key, val = m.group(1), int(m.group(2), 16)
                name = "player.base" if key == "player" else f"address.{key}"
                add(name, "ram_address", val, line_no, cluster="address")

        elif section == "offset":
            m = re.match(rf'(\w+)\s*=\s*({_HEX}|nil)\s*,?', line)
            if m and m.group(2) != "nil":
                add(f"offset.{m.group(1)}", "struct_offset", int(m.group(2), 16), line_no,
                    cluster="offset")

        elif section == "box_list" or section == "throw_box_list":
            m = re.match(
                r'\{anim_ptr\s*=\s*(nil|' + _HEX + r'),\s*addr_table_ptr\s*=\s*(' + _HEX +
                r'),\s*id_ptr\s*=\s*(' + _HEX + r'),\s*id_shift\s*=\s*(' + _HEX +
                r'),\s*type\s*=\s*"(\w+)"', line)
            if m:
                anim_ptr, addr_table_ptr, id_ptr, id_shift, box_type = m.groups()
                if section == "box_list":
                    box_idx += 1
                    idx, tag = box_idx, "box_list"
                else:
                    throw_idx += 1
                    idx, tag = throw_idx, "throw_box_list"
                cluster = f"{tag}[{idx}]"
                if anim_ptr != "nil":
                    add(f"{tag}[{idx}] {box_type}: anim_ptr", "struct_offset",
                        int(anim_ptr, 16), line_no, cluster=cluster)
                add(f"{tag}[{idx}] {box_type}: addr_table_ptr", "struct_offset",
                    int(addr_table_ptr, 16), line_no, cluster=cluster)
                add(f"{tag}[{idx}] {box_type}: id_ptr", "struct_offset",
                    int(id_ptr, 16), line_no, cluster=cluster)
                add(f"{tag}[{idx}] {box_type}: id_shift", "shift",
                    int(id_shift, 16), line_no, cluster=cluster)

        elif section == "friends" or line.startswith("friends"):
            m = re.match(rf'friends\s*=\s*\{{([^}}]*)\}}', line)
            if m:
                vals = [v.strip() for v in m.group(1).split(",") if v.strip()]
                for i, v in enumerate(vals, 1):
                    add(f"friends[{i}]", "character_id", int(v, 16), line_no, cluster="friends")

        elif section == "process_throw":
            m = re.search(rf'obj\.base\s*\+\s*({_HEX})', line)
            if m:
                add("process_throw x-shift", "struct_offset", int(m.group(1), 16), line_no)

        elif section == "active":
            for addr_hex, val_hex in re.findall(rf'r[bwd]\(({_HEX})\)\s*==\s*({_HEX})', line):
                addr = int(addr_hex, 16)
                rel, _ = _relative_search_value(addr)
                cluster = f"active[{addr_hex}]"
                add(f"active: {addr_hex}", "ram_address", addr, line_no, cluster=cluster)
                add(f"active: value {val_hex} @{addr_hex}", "value", int(val_hex, 16), line_no,
                    cluster=cluster)
            for addr_hex in re.findall(rf'r[bwd]\(({_HEX})\)\s*>\s*0', line):
                addr = int(addr_hex, 16)
                name = f"active: {addr_hex}"
                if not any(e.name == name for e in entries):
                    add(name, "ram_address", addr, line_no, cluster=f"active[{addr_hex}]")

        elif section == "invulnerable":
            m = re.search(rf'obj\.base\s*\+\s*({_HEX})', line)
            if m:
                add(f"invulnerable {m.group(1)}", "struct_offset", int(m.group(1), 16), line_no,
                    cluster="invulnerable")

        elif section == "unpushable":
            m = re.search(rf'obj\.base\s*\+\s*({_HEX})', line)
            if m:
                add(f"unpushable {m.group(1)}", "struct_offset", int(m.group(1), 16), line_no)

        elif section == "unthrowable":
            _parse_unthrowable_line(line, line_no, add)

    return entries, citations


def _parse_unthrowable_line(line, line_no, add):
    # prefix guard-clause block (lines 217-221 of the source)
    for m in re.finditer(rf'obj\.base\s*\+\s*({_HEX})', line):
        val = int(m.group(1), 16)
        if "opp.base" in line:
            continue
        if re.search(r'^\s*local opp', line) or "rw(obj.base" in line and "0xFF0000" in line:
            add("unthrowable opp ptr " + m.group(1), "struct_offset", val, line_no,
                cluster="unthrowable-entry")
        elif re.match(r'.*local status', line):
            add("unthrowable status " + m.group(1), "struct_offset", val, line_no,
                cluster="unthrowable-entry")
        elif re.search(rf'rb\(obj\.base \+ {re.escape(m.group(1))}\)\s*>\s*0\s*,?\s*$', line) and \
                val in (0x25D, 0x23F, 0x2CE, 0x67):
            add(f"unthrowable prefix {m.group(1)}", "struct_offset", val, line_no,
                cluster="unthrowable-prefix")
        elif "bit.band" in line:
            add(f"unthrowable prefix {m.group(1)}", "struct_offset", val, line_no,
                cluster="unthrowable-prefix")
        elif val == 0x24E:
            add("unthrowable 0x24E", "struct_offset", val, line_no, cluster="unthrowable-ground")
        elif val == 0x54:
            add("unthrowable 0x54", "struct_offset", val, line_no, cluster="unthrowable-ground")
        elif val == 0x31 and "elseif" not in line and "0x204" not in line and "0x200" not in line:
            # rb(obj.base + 0x031) appears in both the ground and air branches
            cluster = "unthrowable-air" if line_no > 236 else "unthrowable-ground"
            name = "unthrowable air 0x031" if cluster == "unthrowable-air" else "unthrowable ground 0x031"
            add(name, "struct_offset", val, line_no, cluster=cluster)
        elif val == 0xD6:
            add("unthrowable air 0x0D6", "struct_offset", val, line_no, cluster="unthrowable-air")

    for m in re.finditer(rf'opp\.base\s*\+\s*({_HEX})', line):
        val = int(m.group(1), 16)
        label = "opp.air" if val == 0x31 else ("opp.VC" if val == 0xB9 else hex(val))
        add(f"unthrowable {label} {m.group(1)}", "struct_offset", val, line_no,
            cluster="unthrowable-entry")

    for m in re.finditer(rf'status\s*~=\s*({_HEX})', line):
        val = int(m.group(1), 16)
        name = f"unthrowable status value {m.group(1)}"
        cluster = "unthrowable-air" if line_no >= 241 else "unthrowable-ground"
        add(name, "value", val, line_no, cluster=cluster)

    m = re.search(rf'~=\s*({_HEX})\s*\)?\s*,?\s*$', line)
    if m and "0x54" in line:
        add(f"unthrowable value {m.group(1)} (vs 0x54)", "value", int(m.group(1), 16), line_no,
            cluster="unthrowable-ground")


# ---------------------------------------------------------------------------
# Parsing games/sfa3/sfa3.lua
# ---------------------------------------------------------------------------

_SFA3_LOCAL_HEX_RE = re.compile(r'^local\s+(\w+)\s*=\s*(0x[0-9A-Fa-f]+)\s*$', re.I)
_SFA3_MAXSTAT_RE = re.compile(r'^(p[12]max(?:health|meter))\s*=\s*(0x[0-9A-Fa-f]+|\d+)\s*$')
_SFA3_FUNC_RE = re.compile(
    r'^(?:local\s+)?function\s+(\w+)\s*\([^)]*\).*?\n(.*?)\n\s*end\b'
    r'|^local\s+(\w+)\s*=\s*function\s*\([^)]*\)\s*\n(.*?)\n\s*end\b',
    re.M | re.S,
)


def parse_sfa3_lua(path: Path) -> list[RawEntry]:
    """RAM addresses this file names as `local pX = 0xNNNN`, plus the plain
    numeric constants (p1maxhealth etc). Two addresses (or an address and a
    literal) end up in the same verify cluster when a function in this file
    reads or writes them together -- e.g. writePlayerOneHealth touches both
    p1health and p1redhealth in one call, so those two are checked jointly;
    a symbol used alone in every function that touches it stays standalone
    and is verified (and capped) accordingly."""
    text = path.read_text()
    lines = text.splitlines()
    src = _cite(path)
    entries: list[RawEntry] = []
    symbols: dict[str, RawEntry] = {}

    def add(name, kind, value, line, cluster=""):
        if any(e.name == name for e in entries):
            return None
        e = RawEntry(name, kind, int(value), src, line, int(value), cluster)
        entries.append(e)
        return e

    for i, raw in enumerate(lines, start=1):
        line = raw.strip()
        m = _SFA3_LOCAL_HEX_RE.match(line)
        if m:
            symname, hexval = m.groups()
            entry = add(symname, "ram_address", int(hexval, 16), i)
            if entry:
                symbols[symname] = entry
            continue
        m = _SFA3_MAXSTAT_RE.match(line)
        if m:
            name, valtext = m.groups()
            val = int(valtext, 16) if valtext.lower().startswith("0x") else int(valtext)
            add(name, "value", val, i)

    for fm in _SFA3_FUNC_RE.finditer(text):
        fname = fm.group(1) or fm.group(3)
        body = fm.group(2) if fm.group(1) else fm.group(4)
        if not fname or body is None:
            continue
        start_line = text[:fm.start()].count("\n") + 1
        used = [s for s in symbols if re.search(rf'\b{re.escape(s)}\b', body)]
        if len(used) >= 2:
            for s in used:
                if not symbols[s].cluster:
                    symbols[s].cluster = f"sfa3.{fname}"
        for lm in re.finditer(r'w[bw]\((0x[0-9A-Fa-f]+)\s*,\s*(\d+)\)', body):
            addr_hex, val = lm.groups()
            lineno = start_line + body[:lm.start()].count("\n")
            cluster = f"sfa3.{fname}"
            add(f"{fname}: addr {addr_hex}", "ram_address", int(addr_hex, 16), lineno,
                cluster=cluster)
            add(f"{fname}: value {val} @{addr_hex}", "value", int(val), lineno, cluster=cluster)

    return entries


# ---------------------------------------------------------------------------
# Parsing games/sfa3/memory_addresses.lua and games/sfa3/constants.lua --
# capability 1's gap. memory_addresses.lua is peon2's SECOND, independent
# naming pass over the player struct: one global (frame_number) and eight
# per-player byte/word offsets, none cited by any code address the way
# cps2-hitboxes.lua's unthrowable() is. Three of the eight (substate,
# state, air_state) sit at +0x05/+0x06/+0x07 -- offsets far too small and
# common for ordinary displacement search to say anything (thousands of
# unrelated hits each); those three, plus constants.lua's named enum values
# for them, are verified separately by _scan_packed_state_writes /
# _resolve_packed_byte instead of going through the generic pipeline below.
# The rest (frame_number, pos_x, flip_x, jump_animation, is_attacking,
# counter_hit_related) have no such problem and are just added to the
# ordinary entries list, standalone, like offset.flip_x already is.
# ---------------------------------------------------------------------------

_MEMADDR_GLOBAL_RE = re.compile(r'(\w+)\s*=\s*(0x[0-9A-Fa-f]+)\s*,')
_MEMADDR_PLAYER_OFFSET_RE = re.compile(
    r'addresses\.players\[i\]\.(\w+)\s*=\s*addresses\.players\[i\]\.base\s*\+\s*(0x[0-9A-Fa-f]+)'
)

# substate/state/air_state are handled by the packed-write resolver instead
# (see build_seed) -- excluded here so they are never double-counted.
_MEMADDR_PACKED_FIELDS = frozenset({"substate", "state", "air_state"})


def parse_memory_addresses_lua(path: Path) -> list[RawEntry]:
    text = path.read_text()
    src = _cite(path)
    entries: list[RawEntry] = []

    m = re.search(r'frame_number\s*=\s*(0x[0-9A-Fa-f]+)', text)
    if m:
        line = text[:m.start()].count("\n") + 1
        val = int(m.group(1), 16)
        entries.append(RawEntry("memaddr.global.frame_number", "ram_address", val, src, line, val))

    for m in _MEMADDR_PLAYER_OFFSET_RE.finditer(text):
        field, off_hex = m.groups()
        if field in _MEMADDR_PACKED_FIELDS:
            continue
        line = text[:m.start()].count("\n") + 1
        val = int(off_hex, 16)
        entries.append(RawEntry(f"memaddr.player.{field}", "struct_offset", val, src, line, val))

    return entries


def parse_constants_lua(path: Path) -> dict[str, tuple[str, int]]:
    """Returns {name: (field, value)}, `field` in {"state","substate",
    "air_state"} -- determined from the file's OWN section comments
    ("-- Player state" / "-- Player substate" / "-- Player air state"),
    not a hardcoded name list, so a section this file adds later is picked
    up rather than silently skipped."""
    section = None
    out: dict[str, tuple[str, int]] = {}
    for line in path.read_text().splitlines():
        s = line.strip()
        low = s.lower().lstrip("-").strip()
        if low == "player state":
            section = "state"
            continue
        if low == "player substate":
            section = "substate"
            continue
        if low == "player air state":
            section = "air_state"
            continue
        m = re.match(r'^(\w+)\s*=\s*(0x[0-9A-Fa-f]+)', s)
        if m and section:
            out[m.group(1)] = (section, int(m.group(2), 16))
    return out


_EXTRA_ENUM_RE = re.compile(r'\.(state|air_state)\s*==\s*(0x[0-9A-Fa-f]+)')


def extra_sfa3_enum_citations(sfa3_lua_text: str) -> list[tuple[str, int, int]]:
    """Literal hex comparisons against `.state` / `.air_state` inside
    sfa3.lua that constants.lua does NOT name (`gamestate.P1.state ==
    0x08`, `gamestate.P1.air_state == 0x04`/`0x00`) -- real values this
    training-mode script itself relies on, just never given a symbolic
    name the way `jumping`/`idle`/etc. are. Returns (field, value, line),
    de-duplicated by (field, value)."""
    seen = set()
    out = []
    for m in _EXTRA_ENUM_RE.finditer(sfa3_lua_text):
        field, hexval = m.groups()
        val = int(hexval, 16)
        key = (field, val)
        if key in seen:
            continue
        seen.add(key)
        line = sfa3_lua_text[:m.start()].count("\n") + 1
        out.append((field, val, line))
    return out


# ---------------------------------------------------------------------------
# Evidence resolution -- searching the whole decrypted image
# ---------------------------------------------------------------------------


# ram_address/struct_offset claims are, by construction, a register+displacement
# access (%aN@(N) / %fp@(N)) -- never a bare immediate. shift/value/count/
# character_id claims ARE legitimately compared or loaded as bare immediates
# (#N). dasm.Insn.displacements deliberately combines both forms (that's the
# right shape for verify_offsets's conjunction, and matches the brief), but
# using it undifferentiated here is exactly what produced the two "active"
# false positives below: 0xFF8004's search value (4) coincidentally matched
# `moveb #4,%fp@(685)` -- an unrelated field write using the small integer 4
# as a plain immediate, not a5@(4) -- and 0x40000's search value coincidentally
# matched an unrelated `movel #262144,%d2` a few instructions later, in a
# totally different velocity/state setup. Two coincidental immediate hits 30
# bytes apart looked, to a kind-blind search, exactly like a genuine
# co-located address+value pair.
_DISP_ONLY_RE = re.compile(r'%(\w+)@\(\s*(-?\d+)')
_IMM_ONLY_RE = re.compile(r'#(-?\d+)\b')
_DISP_KINDS = {"ram_address", "struct_offset"}
_IMM_KINDS = {"value", "count", "character_id", "shift"}

# A numeric displacement match is only real evidence for a ram_address claim
# if it is attached to the RIGHT base register -- %a5@(4) (system RAM,
# A5=0xFF8000) and %fp@(4)/%a1@(4) (a player struct, base 0xFF8400/0xFF8800)
# are DIFFERENT addresses that happen to share the number 4. Ungated on
# register, "active: 0xFF8004" (search value 4, a5-relative) matched
# `movel #0x2000602,%fp@(4)` -- a real @(4), just on the wrong base register,
# an unrelated field write nowhere near the game-mode check the Lua claims.
_REGISTERS_FOR_BASE = {
    "a5-relative": frozenset({"a5"}),
    # established fact: register roles are mirrored across routines, so a
    # player-struct field can legitimately show up on %fp OR %a1.
    "player-relative": frozenset({"fp", "a1"}),
    "absolute": None,   # no established base -- don't restrict
}


def _registers_for(entry: "RawEntry") -> frozenset | None:
    """The base register(s) a ram_address entry's displacement must be
    attached to for a match to count as real evidence; None (unrestricted)
    for every other kind, where the number itself (not a base register) is
    the whole claim."""
    if entry.kind == "ram_address":
        return _REGISTERS_FOR_BASE.get(entry.base)
    return None


class Index:
    """A full-image (addr -> Insn, value -> [addr...]) index built from ONE
    objdump pass, so evidence search doesn't spawn one subprocess per
    candidate. The final admitted verdict for any entry still comes from a
    fresh cps2.dasm.verify_offsets call -- this index only picks WHERE to
    make that call."""

    def __init__(self, pack):
        self.pack = pack
        self.value_to_addrs: dict[int, list[int]] = {}
        self.disp_value_to_addrs: dict[int, list[int]] = {}
        self.disp_reg_value_to_addrs: dict[tuple[str, int], list[int]] = {}
        self.imm_value_to_addrs: dict[int, list[int]] = {}
        self.addr_to_insn: dict[int, dasm.Insn] = {}
        for insn in dasm.iter_disassembly(pack, 0, None, view="code"):
            self.addr_to_insn[insn.addr] = insn
            for v in insn.displacements:
                self.value_to_addrs.setdefault(v, []).append(insn.addr)
            for reg, val in _DISP_ONLY_RE.findall(insn.operands):
                v = int(val)
                self.disp_value_to_addrs.setdefault(v, []).append(insn.addr)
                self.disp_reg_value_to_addrs.setdefault((reg, v), []).append(insn.addr)
            for m in _IMM_ONLY_RE.finditer(insn.operands):
                self.imm_value_to_addrs.setdefault(int(m.group(1)), []).append(insn.addr)
        self.all_addrs = sorted(self.addr_to_insn)

    def addrs_for(self, value: int, kind: str, registers: frozenset | None = None) -> list[int]:
        """Occurrences of `value`, restricted to the operand form that kind
        can actually appear in, and -- for ram_address/struct_offset with a
        known base -- to the specific base register(s) that claim is about.
        A kind outside both buckets (e.g. code_address, never itself a
        search value here) falls back to the combined index."""
        if kind in _DISP_KINDS:
            if registers:
                seen = set()
                out = []
                for reg in registers:
                    for a in self.disp_reg_value_to_addrs.get((reg, value), []):
                        if a not in seen:
                            seen.add(a)
                            out.append(a)
                return sorted(out)
            return self.disp_value_to_addrs.get(value, [])
        if kind in _IMM_KINDS:
            return self.imm_value_to_addrs.get(value, [])
        return self.value_to_addrs.get(value, [])

    def window_insn_count(self, start: int, width: int) -> int:
        lo = bisect.bisect_left(self.all_addrs, start)
        hi = bisect.bisect_left(self.all_addrs, start + width)
        return max(hi - lo, 1)

    def hits_in_window(self, members, start: int, width: int) -> dict:
        """`members`: iterable of (value, kind, registers). Returns {value: addr}."""
        found = {}
        for value, kind, registers in members:
            addrs = self.addrs_for(value, kind, registers)
            i = bisect.bisect_left(addrs, start)
            if i < len(addrs) and addrs[i] < start + width:
                found[value] = addrs[i]
        return found


# Kept deliberately small. m68k is variable-length, so any window wide
# enough to make coincidental co-location of 2-5 small, common offsets
# likely (thousands of instructions) stops being evidence -- across a 4MB
# ROM, something else always matches by accident eventually. A tight window
# means a cluster that does not genuinely CONFIRM is honestly reported as
# PARTIAL/UNCONFIRMED rather than pinned to a plausible-looking coincidence.
_TRIAL_WINDOWS = (0x10, 0x20, 0x40, 0x80)
_MAX_CANDIDATES = 4000
_BACK_SLACK = 0x8
# An entry verified alone (no cluster partner) is never promoted past
# PARTIAL: a single hit anywhere is not proof by itself (see module
# docstring). Clusters of >=2 constants are judged purely by
# verify_offsets's own CONFIRMED/PARTIAL/UNCONFIRMED conjunction.
_WEAK_VERDICT_CAP = "PARTIAL"


def _snap_to_insn_start(index: Index, addr: int) -> int:
    """The nearest real instruction-start address at or before `addr`, per
    this index's own linear disassembly. Never start a verification window
    mid-instruction -- m68k is variable-length, and a byte offset picked by
    arithmetic (not by decoding) has no reason to land on a boundary."""
    i = bisect.bisect_right(index.all_addrs, addr) - 1
    return index.all_addrs[max(i, 0)]


_BLOCK_ENDERS = {"rts", "rte", "rtr", "jmp", "bra", "braw", "bras", "reset", "trap"}


def _routine_start_before(index: Index, addr: int, max_back: int = 0x400) -> int:
    """Walk backward from `addr` to the instruction right after the nearest
    preceding rts/jmp/bra -- an unconditional block boundary. A fixed byte
    slack (arithmetic, not decoding) can silently walk into the TAIL of an
    unrelated preceding routine and pick up one of its instructions as if it
    were part of the one being verified; this is why 'unthrowable opp ptr
    0x38' first resolved to a `moveaw %fp@(56),%a4` in a completely
    different function two instructions before the real one -- +0x38 is a
    common enough field that the coincidence looked plausible."""
    i = bisect.bisect_left(index.all_addrs, addr) - 1
    limit = max(0, addr - max_back)
    while i > 0 and index.all_addrs[i] >= limit:
        if index.addr_to_insn[index.all_addrs[i]].mnemonic in _BLOCK_ENDERS:
            return index.all_addrs[i + 1]
        i -= 1
    return index.all_addrs[max(i, 0)]


def _best_window(index: Index, members: list[tuple[int, str, frozenset | None]],
                  region: tuple[int, int] | None = None) -> tuple[int, int | None, int]:
    """Search every occurrence of the cluster's rarest member (kind- and
    register-aware -- see Index.addrs_for) as a candidate window start and
    return the (score, start, width) that gets the most members co-located,
    preferring an exact match and, among ties, the smallest window. `start`
    is None if none of `members` occurs (in its own kind/register-appropriate
    operand form) anywhere in the image (within `region`, if given) at all.

    `region` restricts candidates to a known-relevant address range -- used
    for entries whose enclosing Lua function is one of the five peon2 cites
    by code address, so the search cannot wander off into an unrelated
    routine that happens to share a couple of small offsets.
    """
    present = [(v, k, r) for v, k, r in members if index.addrs_for(v, k, r)]
    if not present:
        return 0, None, _TRIAL_WINDOWS[0]
    seed_v, seed_k, seed_r = min(present, key=lambda vkr: len(index.addrs_for(*vkr)))
    candidates = index.addrs_for(seed_v, seed_k, seed_r)
    if region is not None:
        lo, hi = region
        candidates = [a for a in candidates if lo <= a < hi]
    best = (0, None, _TRIAL_WINDOWS[0])
    for a0 in candidates[:_MAX_CANDIDATES]:
        for width in _TRIAL_WINDOWS:
            # The seed's own occurrence can land anywhere in the true
            # cluster's span, not just at its front -- center the trial
            # window on it so siblings on either side are still covered
            # by a window this size.
            start = _routine_start_before(index, a0, max_back=width // 2)
            n = len(index.hits_in_window(members, start, width))
            if n > best[0] or (n == best[0] and best[1] is not None and width < best[2]):
                best = (n, start, width)
            if n == len(members):
                return best
    return best


def resolve_cluster(pack, index: Index, members: list[tuple[int, str, frozenset | None]], *,
                     anchor: int | None = None, anchor_count: int = 60,
                     region: tuple[int, int] | None = None) -> dasm.VerdictRecord:
    """Verify a set of (value, kind, registers) members together. If `anchor`
    is given (one of the five code addresses peon2's own comments cite),
    verify directly there -- those addresses are independently established,
    not found by search. Otherwise search the image (kind- and
    register-aware, optionally restricted to `region`) for the best-scoring
    window and verify there with a real disassembly call. If none of
    `members` occurs anywhere searched, there is nothing to disassemble --
    returns a plain UNCONFIRMED with no evidence."""
    values = [v for v, _, _ in members]
    if anchor is not None:
        return dasm.verify_offsets(pack, anchor, values, count=anchor_count, view="code")
    _, start, width = _best_window(index, members, region=region)
    if start is None:
        return dasm.VerdictRecord(addr=0, expected=list(values), found={}, missing=list(values),
                                   verdict="UNCONFIRMED")
    count = index.window_insn_count(start, width)
    return dasm.verify_offsets(pack, start, values, count=count, view="code")


def _evidence_for(index: Index, value: int, record: dasm.VerdictRecord) -> tuple[str, str]:
    insn = record.found.get(value)
    if insn is None:
        return "", ""
    return f"{insn.addr:#08X}", f"{insn.raw_bytes}  {insn.mnemonic} {insn.operands}".strip()


# ---------------------------------------------------------------------------
# The +0x04..+0x07 packed-write resolver
#
# +0x04 (peon2's "status", cps2-hitboxes.lua) and +0x05/+0x06/+0x07
# (memory_addresses.lua's substate/state/air_state) are FOUR CONSECUTIVE
# BYTES of one struct, and 683 places in the ROM set all four in a single
# `movel #NNNNNNNN,{fp,a1}@(4)` -- a far higher-yield evidence source than
# hunting single-byte accesses to offsets this small and common (disp 5/6/7
# alone rack up hundreds to thousands of unrelated hits each, per
# docs/sfa3/state-model.md's scan). This decomposes those 32-bit immediates
# and checks each claimed enum value against the corresponding byte.
# ---------------------------------------------------------------------------

_PACKED_LONG_RE = re.compile(r'^#(-?\d+),%(\w+)@\(\s*4\s*\)$')
_PACKED_LONG_REGISTERS = ("fp", "a1")   # the established player-struct base registers
_PACKED_FIELD_BYTE_INDEX = {"status": 0, "substate": 1, "state": 2, "air_state": 3}


def _scan_packed_state_writes(pack) -> list[tuple[int, "dasm.Insn", int]]:
    """Every `movel #imm,{fp,a1}@(4)` in the decrypted image, as
    (addr, insn, imm-as-u32)."""
    out = []
    for insn in dasm.iter_disassembly(pack, 0, None, view="code"):
        if insn.mnemonic != "movel" or not insn.operands.startswith("#"):
            continue
        m = _PACKED_LONG_RE.match(insn.operands)
        if not m or m.group(2) not in _PACKED_LONG_REGISTERS:
            continue
        out.append((insn.addr, insn, int(m.group(1)) & 0xFFFFFFFF))
    return out


def _resolve_packed_byte(scanned: list[tuple[int, "dasm.Insn", int]], field: str,
                          expected_value: int) -> tuple[str, str, str, str]:
    """Verdict for one claimed enum value at one of the four packed bytes.
    CONFIRMED the moment a real packed write puts exactly `expected_value`
    at that byte position -- evidence is the actual movel instruction, with
    the byte breakdown spelled out so a reader does not have to decode the
    32-bit immediate by hand. UNCONFIRMED (never dropped) if no scanned
    write ever produces it."""
    byte_index = _PACKED_FIELD_BYTE_INDEX[field]
    shift = (3 - byte_index) * 8
    offset = 0x04 + byte_index
    for addr, insn, val32 in scanned:
        byte = (val32 >> shift) & 0xFF
        if byte == expected_value:
            insn_text = f"{insn.raw_bytes}  {insn.mnemonic} {insn.operands}".strip()
            note = (f"byte +{offset:#04x} ({field}) of a packed 32-bit write to the "
                     f"+0x04..+0x07 status/substate/state/air_state cluster: "
                     f"0x{val32:08X} decodes to +04={val32 >> 24 & 0xFF:#04x} "
                     f"+05={val32 >> 16 & 0xFF:#04x} +06={val32 >> 8 & 0xFF:#04x} "
                     f"+07={val32 & 0xFF:#04x}")
            return "CONFIRMED", f"{addr:#08X}", insn_text, note
    return ("UNCONFIRMED", "", "",
            f"byte +{offset:#04x} ({field}) never takes value {expected_value:#04x} "
            f"across {len(scanned)} packed 32-bit writes to {{fp,a1}}@(4) scanned")


def _state_cluster_entries(pack, memaddr_source: str, constants_source: str,
                            sfa3_lua_source: str,
                            constants_map: dict[str, tuple[str, int]],
                            extra_citations: list[tuple[str, int, int]]) -> list["SeedEntry"]:
    """Builds every state/substate/air_state-related SeedEntry: the named
    enum values from constants.lua, the extra hex-literal values sfa3.lua
    cites but constants.lua does not name, and finally the three offsets
    themselves (memaddr.player.substate/state/air_state), each riding on
    whichever of its own values a packed write actually confirmed."""
    scanned = _scan_packed_state_writes(pack)
    out: list[SeedEntry] = []
    field_evidence: dict[str, tuple[str, str]] = {}

    def record_value(name, field, val, source_file, source_line):
        verdict, e_addr, e_insn, note = _resolve_packed_byte(scanned, field, val)
        if verdict == "CONFIRMED" and field not in field_evidence:
            field_evidence[field] = (e_addr, e_insn)
        out.append(SeedEntry(name=name, kind="value", value=val, source_file=source_file,
                              source_line=source_line, verdict=verdict, evidence_addr=e_addr,
                              evidence_insn=e_insn, note=note, method=f"packed4:{field}"))

    for name, (field, val) in constants_map.items():
        record_value(f"constants.{field}.{name}", field, val, constants_source, 0)

    for field, val, line in extra_citations:
        record_value(f"sfa3.lua {field} == {val:#04x} (undocumented in constants.lua)",
                      field, val, sfa3_lua_source, line)

    offset_value = {"substate": 0x05, "state": 0x06, "air_state": 0x07}
    for field in ("substate", "state", "air_state"):
        e_addr, e_insn = field_evidence.get(field, ("", ""))
        verdict = "CONFIRMED" if e_addr else "UNCONFIRMED"
        note = ("evidence is this byte's own claimed value appearing at its position in a "
                "packed 32-bit write alongside +0x04 (peon2's independently-CONFIRMED "
                "'status') -- see the constants.* / sfa3.lua entries above for which value "
                "and where" if e_addr else
                f"no packed write to {{fp,a1}}@(4) ever produced any of this field's "
                f"claimed values at byte +{offset_value[field]:#04x}")
        out.append(SeedEntry(name=f"memaddr.player.{field}", kind="struct_offset",
                              value=offset_value[field], source_file=memaddr_source,
                              source_line=0, verdict=verdict, evidence_addr=e_addr,
                              evidence_insn=e_insn, note=note, method=f"packed4:{field}"))
    return out


# ---------------------------------------------------------------------------
# User-supplied external RE: the air-recovery ("flip") predicate at
# 0x02B37E, from a combo/dizzy-script author working from jchensor's SFA3
# guide. The six-term OR is THEIRS, checked here byte-for-byte against the
# decrypted image; the fields beyond the `bne` (the input gate, the
# once-per-knockdown latch, the window-length selector) are GOUKI's own
# reading of the rest of the same routine -- see docs/sfa3/state-model.md
# for which is which and why that distinction matters (the "+0x270 is a
# joint guard, not a seventh OR term" correction lives there).
# ---------------------------------------------------------------------------

_FLIP_SOURCE = ("external: user-supplied RE (combo/dizzy-script author, jchensor's SFA3 "
                 "guide) -- verified by gouki disassembly")
_FLIP_BEYOND_SOURCE = "gouki disassembly (reading past the user-supplied predicate's own `bne`)"

_FLIP_PREDICATE_ANCHOR = 0x02B37E
_FLIP_PREDICATE_COUNT = 7
# (name, kind, value, note) -- value is an absolute RAM address for
# ram_address, a raw struct displacement for struct_offset.
_FLIP_PREDICATE_TERMS = [
    ("flip: a5-relative 0xFF810E", "ram_address", 0xFF810E, "one of the six OR terms (user-supplied)"),
    ("flip: a5-relative 0xFF810D", "ram_address", 0xFF810D, "one of the six OR terms (user-supplied)"),
    ("flip: a5-relative 0xFF808A", "ram_address", 0xFF808A, "one of the six OR terms (user-supplied)"),
    ("flip: player +0x2CE", "struct_offset", 0x2CE,
     "one of the six OR terms (user-supplied); also CONFIRMED independently in "
     "invulnerable() and unthrowable() -- triple-confirmation, see state-model.md"),
    ("flip: player +0x26A", "struct_offset", 0x26A,
     "one of the six OR terms (user-supplied); set/accumulated then CLEARED at "
     "specific events, not decremented -- not mechanically a countdown, see state-model.md"),
    ("flip: player +0x26B", "struct_offset", 0x26B,
     "one of the six OR terms (user-supplied); paired with +0x26A, cleared/set together"),
]

_FLIP_BEYOND_ANCHOR = 0x02B33C
_FLIP_BEYOND_COUNT = 48
_FLIP_BEYOND_TERMS = [
    ("flip: player +0x0F0", "struct_offset", 0xF0, "gate before everything else -- nonzero fails outright"),
    ("flip: player +0x27A", "struct_offset", 0x27A,
     "once-per-knockdown eligibility LATCH -- not an OR term, gates re-entry into the input check"),
    ("flip: player +0x378", "struct_offset", 0x378, "input-state byte, low half of the ORed pair"),
    ("flip: player +0x37A", "struct_offset", 0x37A, "input-state byte, high half of the ORed pair"),
    ("flip: player +0x270", "struct_offset", 0x270,
     "JOINT guard with +0x32D -- fails only when BOTH are nonzero, not a standalone required-zero term"),
    ("flip: player +0x32D", "struct_offset", 0x32D, "see +0x270 -- joint guard, not standalone"),
    ("flip: player +0x371", "struct_offset", 0x371, "selects the 48/32/16 window-length branch"),
    ("flip: player +0x014", "struct_offset", 0x14, "window-length comparison: current tick"),
    ("flip: player +0x064", "struct_offset", 0x64, "window-length comparison: reference tick"),
]


def _anchor_verified_entries(pack, anchor: int, count: int, terms, source: str) -> list["SeedEntry"]:
    """Verify every (name, kind, value, note) in `terms` together in ONE
    disassembly window at a fixed, already-established anchor address --
    the same shape as the unthrowable() code-address citations, just for an
    anchor that comes from outside peon2 rather than from peon2's own
    comments. Each term's own verdict is CONFIRMED iff verify_offsets's
    conjunction actually places it in that window; nothing is asserted
    CONFIRMED just because the anchor address itself was hand-verified."""
    rel_values = []
    for _, kind, value, _ in terms:
        if kind == "ram_address":
            rv, _ = _relative_search_value(value)
        else:
            rv = value
        rel_values.append(rv)
    record = dasm.verify_offsets(pack, anchor, rel_values, count=count, view="code")
    out = []
    for (name, kind, value, note), rv in zip(terms, rel_values):
        insn = record.found.get(rv)
        if insn is not None:
            verdict = "CONFIRMED"
            e_addr = f"{insn.addr:#08X}"
            e_insn = f"{insn.raw_bytes}  {insn.mnemonic} {insn.operands}".strip()
        else:
            verdict = "UNCONFIRMED"
            e_addr = e_insn = ""
        out.append(SeedEntry(name=name, kind=kind, value=value, source_file=source,
                              source_line=0, verdict=verdict, evidence_addr=e_addr,
                              evidence_insn=e_insn, note=note))
    return out


# ---------------------------------------------------------------------------
# The +0x54 reel/knockdown-class enumeration, also user-supplied (same
# source as the flip predicate): ground reel 0x0, block 0x2, air block 0x4,
# reset/non-CH anti-air 0x6, sweep/normal knockdown 0x8, forced roll 0xA,
# dizzy 0xC, extended liedown 0xE. +0x54 itself is already CONFIRMED in the
# committed seed ("unthrowable 0x54 vs 0xC") -- this adds the other seven.
#
# NOT run through the generic clustering pipeline. A first version paired
# {struct_offset 0x54, value N} as an ordinary 2-member cluster and let the
# blind conjunction search find them -- it CONFIRMED all eight, but half the
# "evidence" was coincidental proximity, not the claimed write: struct_offset
# has no register restriction (a5-relative 0xFF8054 matched right alongside
# the player-struct +0x54 the claim is actually about), and a couple of
# citations were a register-to-memory `movel %a0,%fp@(84)` (no immediate at
# all) sitting near an unrelated immediate a few instructions away. Exactly
# the "confirmed by proximity, not by the claimed value actually appearing
# where cited" failure CLAUDE.md #6 describes. Fixed the same way the
# +0x04..+0x07 cluster is: scan for the single instruction that makes the
# whole claim at once (`moveb #N,{fp,a1}@(84)`) instead of two independently
# -- see docs/sfa3/state-model.md for the specific bogus citations this
# caught.
# ---------------------------------------------------------------------------

_REEL054_SOURCE = ("external: user-supplied RE (combo/dizzy-script author, jchensor's SFA3 "
                    "guide) -- verified by gouki disassembly")
_REEL054_VALUES = {
    "ground_reel": 0x0, "block": 0x2, "air_block": 0x4, "reset_non_ch_antiair": 0x6,
    "sweep_normal_knockdown": 0x8, "forced_roll": 0xA, "dizzy": 0xC, "extended_liedown": 0xE,
}

_MOVEB_IMM_DISP_RE = re.compile(r'^#(-?\d+),%(\w+)@\(\s*(\d+)\s*\)$')


def _scan_byte_immediate_writes(pack, disp: int,
                                 registers=("fp", "a1")) -> list[tuple[int, "dasm.Insn", int]]:
    """Every `moveb #imm,{fp,a1}@(disp)` in the image -- the ONE instruction
    that asserts both the offset and the value together, so there is
    nothing left to coincide with."""
    out = []
    for insn in dasm.iter_disassembly(pack, 0, None, view="code"):
        if insn.mnemonic != "moveb" or not insn.operands.startswith("#"):
            continue
        m = _MOVEB_IMM_DISP_RE.match(insn.operands)
        if not m or int(m.group(3)) != disp or m.group(2) not in registers:
            continue
        out.append((insn.addr, insn, int(m.group(1))))
    return out


def _reel054_seed_entries(pack) -> list["SeedEntry"]:
    scanned = _scan_byte_immediate_writes(pack, 0x54)
    out = []
    for label, val in _REEL054_VALUES.items():
        hit = next((h for h in scanned if h[2] == val), None)
        if hit is None:
            out.append(SeedEntry(
                name=f"reel054.value[{label}]", kind="value", value=val,
                source_file=_REEL054_SOURCE, source_line=0, verdict="UNCONFIRMED",
                evidence_addr="", evidence_insn="",
                note=f"no `moveb #{val},{{fp,a1}}@(84)` found among "
                     f"{len(scanned)} single-instruction writes to +0x54 scanned",
                method="moveb54",
            ))
            continue
        addr, insn, _ = hit
        out.append(SeedEntry(
            name=f"reel054.value[{label}]", kind="value", value=val,
            source_file=_REEL054_SOURCE, source_line=0, verdict="CONFIRMED",
            evidence_addr=f"{addr:#08X}",
            evidence_insn=f"{insn.raw_bytes}  {insn.mnemonic} {insn.operands}".strip(),
            note="single instruction asserts both +0x54 and this value at once",
            method="moveb54",
        ))
    return out


# ---------------------------------------------------------------------------
# Assembling the seed
# ---------------------------------------------------------------------------

# The five code addresses peon2's own comments cite inside unthrowable() --
# established ground truth (see task brief), and also exactly what
# parse_hitboxes_lua's comment scan finds mechanically. Verifying AT these
# addresses (rather than searching for them) is legitimate: they are cited
# BY NAME in the source being imported, not discovered by this tool.
_UNTHROWABLE_CLUSTERS_BY_LINE_ORDER = (
    "unthrowable-prefix", "unthrowable-entry", "unthrowable-ground", "unthrowable-air",
)


def _cumulative_unthrowable_expected(entries: list[RawEntry], through_line: int) -> list[int]:
    values = []
    for e in entries:
        if e.cluster in _UNTHROWABLE_CLUSTERS_BY_LINE_ORDER and e.source_line <= through_line:
            if e.search_value not in values:
                values.append(e.search_value)
    return values


@dataclass
class SeedEntry:
    name: str
    kind: str
    value: int
    source_file: str
    source_line: int
    verdict: str
    evidence_addr: str
    evidence_insn: str
    note: str = ""
    # "" for every entry verified the ordinary way (a displacement or
    # immediate found directly in the window). "packed4:<field>" marks an
    # entry whose evidence is instead a byte DECODED out of a packed 32-bit
    # `movel #imm,{fp,a1}@(4)` -- --check re-verifies those by re-decoding
    # the same instruction rather than re-running the generic displacement/
    # immediate search, which cannot see inside a 32-bit immediate.
    method: str = ""


def build_seed(pack) -> dict:
    hitboxes_path, sfa3_lua_path = find_peon2_sources()
    memaddr_path, constants_path = find_peon2_extra_sources(sfa3_lua_path)
    hb_entries, citations = parse_hitboxes_lua(hitboxes_path)
    sfa3_entries = parse_sfa3_lua(sfa3_lua_path)
    memaddr_entries = parse_memory_addresses_lua(memaddr_path)
    constants_map = parse_constants_lua(constants_path)
    sfa3_lua_text = sfa3_lua_path.read_text()
    extra_enum_citations = extra_sfa3_enum_citations(sfa3_lua_text)
    entries = hb_entries + sfa3_entries + memaddr_entries

    # RAM addresses are asserted absolute; code addresses them relative to
    # A5 (system base) or a per-player base -- convert once, uniformly.
    for e in entries:
        if e.kind == "ram_address":
            e.search_value, e.base = _relative_search_value(e.value)

    print(f"parsed {len(entries)} raw entries "
          f"({len(hb_entries)} from {hitboxes_path.name}, {len(sfa3_entries)} from {sfa3_lua_path.name}, "
          f"{len(memaddr_entries)} from {memaddr_path.name}; {len(constants_map)} constants.lua "
          f"enum values + {len(extra_enum_citations)} extra sfa3.lua citations + reel054 "
          f"(user-supplied) handled by dedicated resolvers, not this list)",
          file=sys.stderr)
    print("building a full-image disassembly index (one objdump pass)...", file=sys.stderr)
    index = Index(pack)

    by_cluster: dict[str, list[RawEntry]] = {}
    for e in entries:
        if e.cluster:
            by_cluster.setdefault(e.cluster, []).append(e)

    seed: list[SeedEntry] = []
    cluster_records: dict[str, dasm.VerdictRecord] = {}

    # 1. unthrowable()'s own constants (prefix/entry/ground/air) are ALL
    #    claimed by ONE Lua function, so peon2's own comments are the
    #    ground truth for where they live: the five addresses those
    #    comments cite. Verify every distinct constant used anywhere in
    #    unthrowable() in a SINGLE sweep anchored just before the first
    #    citation and spanning past the last -- this is what "the routine
    #    genuinely contains everything peon2 claims for it" means, checked
    #    by real disassembly rather than assumed.
    unthrowable_clusters = [cid for cid in by_cluster if cid.startswith("unthrowable")]
    unthrowable_values = []
    for cid in unthrowable_clusters:
        for m in by_cluster[cid]:
            if m.search_value not in unthrowable_values:
                unthrowable_values.append(m.search_value)

    unthrowable_record = None
    if citations and unthrowable_values:
        addrs = [a for a, _, _ in citations]
        anchor = _routine_start_before(index, min(addrs))
        span = (max(addrs) + 0x200) - anchor
        count = index.window_insn_count(anchor, span)
        unthrowable_record = dasm.verify_offsets(pack, anchor, unthrowable_values, count=count, view="code")
        cluster_records["unthrowable"] = unthrowable_record
        for cid in unthrowable_clusters:
            cluster_records[cid] = unthrowable_record
            for m in by_cluster[cid]:
                e_addr, e_insn = _evidence_for(index, m.search_value, unthrowable_record)
                verdict = "CONFIRMED" if m.search_value in unthrowable_record.found else "UNCONFIRMED"
                seed.append(SeedEntry(
                    name=m.name, kind=m.kind, value=m.value, source_file=m.source_file,
                    source_line=m.source_line, verdict=verdict,
                    evidence_addr=e_addr, evidence_insn=e_insn,
                ))

    # 2. The five cited code addresses: each one's own verdict is the
    #    CONJUNCTION over the constants revealed in unthrowable() by that
    #    point in the Lua source, using what the sweep above actually found.
    for addr, label, line in citations:
        expected = _cumulative_unthrowable_expected(entries, line)
        found = unthrowable_record.found if unthrowable_record else {}
        n = sum(1 for v in expected if v in found)
        total = len(expected)
        verdict = ("CONFIRMED" if n == total else
                    "PARTIAL" if total and n * 2 >= total else "UNCONFIRMED")
        e_addr, e_insn = (f"{addr:#08X}", f"{n}/{total} "
                          f"claimed constants found as displacements/immediates")
        seed.append(SeedEntry(
            name=f"code address {addr:#08X} ({label})", kind="code_address", value=addr,
            source_file=_cite(hitboxes_path), source_line=line, verdict=verdict,
            evidence_addr=e_addr if verdict != "UNCONFIRMED" else "",
            evidence_insn=e_insn if verdict != "UNCONFIRMED" else "",
        ))

    # 3. Every other cluster: search the image for the best co-located window.
    # Without an established anchor, only an EXACT match (every value in the
    # cluster, together, in one small window) is trustworthy -- a partial
    # match found by blind full-image search is usually just two unrelated
    # small offsets that happen to sit near each other somewhere in 4MB, not
    # real evidence. A cluster that does not fully confirm falls through to
    # per-member standalone verification instead of reporting that coincidence
    # as PARTIAL.
    resolved_cluster_ids: set[str] = set(cluster_records)
    for cluster_id, members in by_cluster.items():
        if cluster_id in cluster_records:
            continue   # unthrowable-* already resolved above
        members_kv = list(dict.fromkeys((m.search_value, m.kind, _registers_for(m)) for m in members))
        if len(members_kv) < 2:
            continue   # a "cluster" of one is really standalone; see below
        record = resolve_cluster(pack, index, members_kv)
        if record.verdict != "CONFIRMED":
            continue   # not trustworthy without an anchor; verify members alone below
        cluster_records[cluster_id] = record
        resolved_cluster_ids.add(cluster_id)
        for m in members:
            e_addr, e_insn = _evidence_for(index, m.search_value, record)
            seed.append(SeedEntry(
                name=m.name, kind=m.kind, value=m.value, source_file=m.source_file,
                source_line=m.source_line, verdict=record.verdict,
                evidence_addr=e_addr, evidence_insn=e_insn,
            ))

    clustered_names = {s.name for s in seed}

    # 4. Standalone entries: verified alone, and deliberately capped below
    #    CONFIRMED -- a single hit anywhere is not proof (see docstring).
    #
    #    A "value" entry (a literal compared against some other address) has
    #    NO independent meaning -- unlike a struct_offset or ram_address,
    #    which at least names a real location, a bare compared constant off
    #    on its own proves nothing about the SPECIFIC comparison the source
    #    claims. If its cluster (the value together with the address it is
    #    supposed to be compared against) did not confirm, there is nothing
    #    weak-but-real to fall back to -- record UNCONFIRMED outright rather
    #    than dress up "this number appears somewhere in 4MB" as PARTIAL
    #    corroboration. (This is what active()'s 0x40000/0x60000 needed: both
    #    read PARTIAL from a coincidental immediate elsewhere in the ROM
    #    before this rule, when the prior verification pass had already
    #    root-caused them as UNCONFIRMED -- "no instruction stores or
    #    compares this literal against a5@(4)".)
    for e in entries:
        if e.name in clustered_names:
            continue
        if e.cluster and e.cluster in resolved_cluster_ids:
            continue   # already handled as part of a real cluster above
        if e.kind == "value":
            seed.append(SeedEntry(
                name=e.name, kind=e.kind, value=e.value, source_file=e.source_file,
                source_line=e.source_line, verdict="UNCONFIRMED",
                evidence_addr="", evidence_insn="",
                note="a compared literal has no meaning apart from the address it is claimed "
                     "to be compared against; that pairing did not confirm, so this is not "
                     "weakened to PARTIAL on the strength of the bare number appearing "
                     "somewhere unrelated in the image",
            ))
            continue
        occurrences = index.addrs_for(e.search_value, e.kind, _registers_for(e))
        if not occurrences:
            seed.append(SeedEntry(
                name=e.name, kind=e.kind, value=e.value, source_file=e.source_file,
                source_line=e.source_line, verdict="UNCONFIRMED",
                evidence_addr="", evidence_insn="",
                note="value not found anywhere in the decrypted code image",
            ))
            continue
        anchors = [a for r in cluster_records.values() for a in [r.addr] if r.verdict == "CONFIRMED"]
        anchors += [addr for addr, _, _ in citations]
        if anchors:
            occ = min(occurrences, key=lambda a: min(abs(a - anc) for anc in anchors))
        else:
            occ = occurrences[0]
        record = dasm.verify_offsets(pack, occ, [e.search_value], count=1, view="code")
        e_addr, e_insn = _evidence_for(index, e.search_value, record)
        insn = record.found.get(e.search_value)
        # A pointer-construction idiom off A5 (lea/movea a5@(N),aN) is not a
        # bare coincidental displacement match the way a random immediate or
        # a byte-test offset is -- it IS the base-address claim, directly, so
        # a base entry standing on one of these is not weak evidence the way
        # an isolated struct-offset hit is.
        is_base_idiom = (e.kind == "ram_address" and insn is not None and
                          insn.mnemonic in ("lea", "moveal", "movea") and "%a5@(" in insn.operands)
        if record.verdict == "CONFIRMED" and is_base_idiom:
            verdict = "CONFIRMED"
            note = "single A5-relative pointer-construction instruction -- this IS the base claim, not a coincidental offset hit"
        else:
            verdict = _WEAK_VERDICT_CAP if record.verdict == "CONFIRMED" else record.verdict
            note = ("verified alone (no cluster partner in the source) -- "
                    "one hit is corroborating, not conclusive, so this cannot read CONFIRMED")
        seed.append(SeedEntry(
            name=e.name, kind=e.kind, value=e.value, source_file=e.source_file,
            source_line=e.source_line, verdict=verdict,
            evidence_addr=e_addr, evidence_insn=e_insn, note=note,
        ))

    # 5. The +0x04..+0x07 status/substate/state/air_state cluster --
    #    memory_addresses.lua's substate/state/air_state offsets, plus
    #    constants.lua's and sfa3.lua's own enum values for them. Resolved
    #    via packed 32-bit writes (see _state_cluster_entries), not the
    #    generic displacement search above -- these three offsets are far
    #    too small and common for that to say anything.
    seed.extend(_state_cluster_entries(
        pack, memaddr_source=_cite(memaddr_path), constants_source=_cite(constants_path),
        sfa3_lua_source=_cite(sfa3_lua_path), constants_map=constants_map,
        extra_citations=extra_enum_citations,
    ))

    # 6. The user-supplied air-recovery ("flip") predicate at 0x02B37E --
    #    the six-term OR itself, checked byte-for-byte at its own anchor.
    seed.extend(_anchor_verified_entries(
        pack, _FLIP_PREDICATE_ANCHOR, _FLIP_PREDICATE_COUNT, _FLIP_PREDICATE_TERMS, _FLIP_SOURCE,
    ))

    # 7. The fields beyond the six-term OR's own `bne` -- gouki's own
    #    reading of the rest of the same routine (the input gate, the
    #    once-per-knockdown latch, the window-length selector).
    seed.extend(_anchor_verified_entries(
        pack, _FLIP_BEYOND_ANCHOR, _FLIP_BEYOND_COUNT, _FLIP_BEYOND_TERMS, _FLIP_BEYOND_SOURCE,
    ))

    # 8. The +0x54 reel/knockdown enumeration's other seven values (also
    #    user-supplied) -- via the dedicated single-instruction resolver,
    #    not the generic clustering pipeline (see _reel054_seed_entries).
    seed.extend(_reel054_seed_entries(pack))

    counts = {v: sum(1 for s in seed if s.verdict == v) for v in
              ("CONFIRMED", "PARTIAL", "UNCONFIRMED")}
    return {
        "target": "Street Fighter Alpha 3 (sfa3, CPS2)",
        "generator": "tools/peon2_import.py",
        "note": ("addresses are hardware addresses; image offset == address; "
                 "A5=0xFF8000 (system base), player structs at 0xFF8400 (P1) / 0xFF8800 (P2)"),
        "counts": counts,
        "entries": [
            {
                "name": s.name, "kind": s.kind, "value": s.value,
                "source_file": s.source_file, "source_line": s.source_line,
                "verdict": s.verdict, "evidence_addr": s.evidence_addr,
                "evidence_insn": s.evidence_insn, "note": s.note, "method": s.method,
            }
            for s in seed
        ],
    }


# ---------------------------------------------------------------------------
# --check / --report / CLI
# ---------------------------------------------------------------------------

SEED_PATH = repo_root() / "games" / "sfa3" / "sources" / "peon2-sfa3.json"
REPORT_PATH = repo_root() / "docs" / "sfa3" / "peon2-verification.md"


def cmd_generate(pack) -> int:
    seed = build_seed(pack)
    SEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEED_PATH.write_text(json.dumps(seed, indent=2) + "\n")
    print(f"wrote {SEED_PATH} -- {len(seed['entries'])} entries, {seed['counts']}")
    return 0


def _as_int(value) -> int | None:
    """The committed JSON's `value` field has held plain ints (this tool's
    own schema), hex strings like "0xFF8400" (the prior manual pass's
    schema), and the literal "nil" for a field the Lua itself sets to nil
    (offset.hitbox_ptr) -- --check and --report must handle whichever is
    actually on disk, since the committed file is not always this tool's
    own output. Returns None for a value with no numeric meaning."""
    if isinstance(value, int):
        return value
    try:
        return int(value, 0)
    except (TypeError, ValueError):
        return None


def cmd_check(pack) -> int:
    """Re-verify the COMMITTED JSON's own claims against fresh disassembly:
    for every entry, re-run verify_offsets at its recorded evidence_addr
    against its recorded value and confirm the verdict has not drifted."""
    data = json.loads(SEED_PATH.read_text())
    changed = []
    for entry in data["entries"]:
        old_verdict = entry["verdict"]
        if not entry["evidence_addr"]:
            # nothing to re-check; an UNCONFIRMED entry with no address is
            # consistent by construction
            continue
        addr = int(entry["evidence_addr"], 16)
        kind = entry["kind"]
        search_value = _as_int(entry["value"])
        if search_value is None:
            continue   # e.g. offset.hitbox_ptr = nil -- nothing numeric to re-check
        method = entry.get("method", "")
        if method == "moveb54":
            # Same discipline as packed4: re-decode the recorded
            # single-instruction write fresh instead of running the
            # generic search (which is exactly what produced the
            # coincidental-proximity false positives this method exists to
            # avoid -- see _reel054_seed_entries).
            insns = dasm.disassemble(pack, addr, count=1, view="code")
            insn = insns[0] if insns else None
            m = _MOVEB_IMM_DISP_RE.match(insn.operands) if insn else None
            if m and int(m.group(3)) == 0x54 and m.group(2) in ("fp", "a1"):
                new_verdict = "CONFIRMED" if int(m.group(1)) == search_value else "UNCONFIRMED"
            else:
                new_verdict = "UNCONFIRMED"
            drifted = (old_verdict == "CONFIRMED" and new_verdict != "CONFIRMED")
            if drifted:
                changed.append((entry["name"], old_verdict, new_verdict))
            continue
        if method.startswith("packed4:"):
            # This entry's evidence is a byte DECODED out of a packed
            # `movel #imm,{fp,a1}@(4)`, not a plain displacement/immediate
            # match -- re-decode the SAME instruction fresh rather than
            # running the generic search, which cannot see inside a 32-bit
            # immediate (see _resolve_packed_byte).
            field = method.split(":", 1)[1]
            insns = dasm.disassemble(pack, addr, count=1, view="code")
            insn = insns[0] if insns else None
            m = _PACKED_LONG_RE.match(insn.operands) if insn else None
            if m is None or m.group(2) not in _PACKED_LONG_REGISTERS:
                new_verdict = "UNCONFIRMED"
            elif kind == "struct_offset":
                # the field-existence entries (memaddr.player.substate/
                # state/air_state): the specific VALUE was already
                # re-checked by its own constants.*/sfa3.lua entry above --
                # here just confirm the packed write is still there.
                new_verdict = "CONFIRMED"
            else:
                val32 = int(m.group(1)) & 0xFFFFFFFF
                byte_index = _PACKED_FIELD_BYTE_INDEX[field]
                byte = (val32 >> ((3 - byte_index) * 8)) & 0xFF
                new_verdict = "CONFIRMED" if byte == search_value else "UNCONFIRMED"
            drifted = (old_verdict == "CONFIRMED" and new_verdict != "CONFIRMED")
            if drifted:
                changed.append((entry["name"], old_verdict, new_verdict))
            continue
        if kind == "ram_address":
            search_value, _ = _relative_search_value(search_value)
        elif kind == "code_address":
            continue   # its "verdict" summarizes a cluster verify, not a single value
        record = dasm.verify_offsets(pack, addr, [search_value], count=8, view="code")
        new_verdict = record.verdict
        # a lone re-check can only confirm presence at the recorded address;
        # entries admitted only as part of a multi-value cluster are allowed
        # to score CONFIRMED here even though the seed capped them lower.
        drifted = (old_verdict == "CONFIRMED" and new_verdict != "CONFIRMED")
        if drifted:
            changed.append((entry["name"], old_verdict, new_verdict))
    if changed:
        print(f"--check FAILED: {len(changed)} entr{'y' if len(changed)==1 else 'ies'} "
              f"no longer verify against the ROM:")
        for name, old, new in changed:
            print(f"  {name}: was {old}, now {new}")
        return 1
    print(f"--check OK: all {len(data['entries'])} entries still verify as recorded")
    return 0


def cmd_report(pack) -> int:
    data = json.loads(SEED_PATH.read_text())
    lines = [
        "# peon2 SFA3 annotation seed -- disassembly evidence",
        "",
        f"Generated by `tools/peon2_import.py --report` from "
        f"`games/sfa3/sources/peon2-sfa3.json`. Counts: {data['counts']}.",
        "",
        "Every CONFIRMED entry below is shown with the actual bytes and "
        "mnemonic disassembled from the decrypted (code view) SFA3 image at "
        "its evidence address.",
        "",
    ]
    for entry in data["entries"]:
        if entry["verdict"] != "CONFIRMED" or not entry["evidence_addr"]:
            continue
        addr = int(entry["evidence_addr"], 16)
        insns = dasm.disassemble(pack, addr, count=1, view="code")
        display_value = _as_int(entry["value"])
        display_value = f"{display_value:#x}" if display_value is not None else str(entry["value"])
        lines.append(f"## {entry['name']}")
        lines.append("")
        lines.append(f"- kind: `{entry['kind']}`  value: `{display_value}`")
        lines.append(f"- source: `{entry['source_file']}:{entry['source_line']}`")
        lines.append("")
        lines.append("```")
        for insn in insns:
            lines.append(f"{insn.addr:06x}:  {insn.raw_bytes:<16} {insn.mnemonic} {insn.operands}")
        lines.append("```")
        lines.append("")
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n")
    print(f"wrote {REPORT_PATH}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                         help="re-verify the committed JSON; exit 1 on any verdict regression")
    parser.add_argument("--report", action="store_true",
                         help="write docs/sfa3/peon2-verification.md from the committed JSON")
    args = parser.parse_args(argv)
    pack = load_pack("sfa3")
    if args.check:
        return cmd_check(pack)
    if args.report:
        return cmd_report(pack)
    return cmd_generate(pack)


if __name__ == "__main__":
    raise SystemExit(main())

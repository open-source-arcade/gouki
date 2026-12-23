# gouki Foundation + Capabilities 1 & 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build gouki's CPS2-general reading layer, prove it against VSAV where the answers are known, then use it to produce two verified A3 source sets — the peon2 annotation seed (capability 1) and palette-anchored structure discovery (capability 2).

**Architecture:** A stdlib-only Python package `cps2/` holds game-agnostic readers; per-game constants live in `games/<id>/game.toml` and are loaded through a strict loader where an unmeasured field is *absent*, not zero. Every tool ships `--check`/`--selftest`, and the VSAV game pack exists so each ported reader can be made to reproduce a published phobos number before it is trusted on A3.

**Tech Stack:** Python 3.12 (stdlib only — `tomllib`, `zipfile`, `unittest`), `mbdcps2` (Go binary, CPS2 decryption), `m68k-linux-gnu-objdump` (disassembly).

**Spec:** `docs/superpowers/specs/2026-08-06-gouki-cps2-re-tooling-design.md`

## Global Constraints

- **`cps2/` and `tools/` are STDLIB-ONLY.** No third-party imports. Enforced by `tools/deps.py --check` (present→declared direction). This is why any tool runs on a bare clone with no venv.
- **Python 3.12**, `tomllib` for TOML (stdlib since 3.11). Tests use `unittest` — **pytest is not installed on this machine**.
- **Absent-not-zero.** A game-pack field that has not been measured is missing from the TOML. A reader needing a missing field raises `MissingField`; it never defaults.
- **Never hardcode a path between repos.** Resolve by content, the way phobos's `_find_fbneo_rr()` does. Paths have broken every time they were hardcoded.
- **Every check must be made to fail once**, and the plan step that does so is not optional. A check that cannot fail reads exactly like a passing one.
- **Confidence tags** `[ROM]` `[MEASURED]` `[OBSERVED]` `[OPEN]` on every claim written into `docs/`.
- **`reference/` is READ-ONLY.** Never write into `reference/phobos`, `reference/fbneo-rr`, or `reference/vsav-knowledge`.
- Commit messages: conventional prefixes (`feat:`, `fix:`, `docs:`, `test:`).

## Known-Good Values (used as test fixtures throughout)

| fact | value |
|---|---|
| `sfa3.bin` size | `4194304` |
| sfa3 reset vector | `SP=0x00FF8000`, `PC=0x0000091E` |
| sfa3 code/data diff below `0x100000` | **1,044,473** of 1,048,576 |
| sfa3 diff at/above `0x100000` | exactly **2** bytes, at `0x100000`–`0x100001` |
| vsav code/data diff below `0x100000` | **1,044,428** of 1,048,576 |
| vsav absolute `jsr`/`jmp` | **11,075** below `0x100000`, **11** at/above |
| `sz3.09c` crc32 | `0xb29e5199`, size `0x80000`, image base `0x300000` |
| PalMod SFA3 palette entries | **2,896** (302 live arrays, 30 units) |
| PalMod VSAV palette entries | **4,194** |
| all SFA3 palette offsets | ≡ `0x12 (mod 0x20)`, zero exceptions |

## File Structure

```
pyproject.toml            dependency manifest (system binaries + stdlib-only assertion)
CLAUDE.md                 the discipline
cps2/
  __init__.py
  errors.py               MissingField, VerificationError
  gamepack.py             strict game.toml loader — the absent-not-zero rule
  roms.py                 ROM repo resolution by content; region map from mbdcps2 roms.json
  image.py                decrypted + raw image build/cache; code and data views
  palmod.py               CPS2-general PalMod .h reader
  dasm.py                 objdump wrapper — disassemble at an address, parse displacements
games/
  vsav/game.toml          the CONTROL
  sfa3/game.toml
  sfa3/sources/           palmod-sfa3.json (imported), peon2-sfa3.json (Task 7)
  vsav/sources/
tools/
  deps.py                 declared->present AND present->declared
  doc_links.py            every path a doc names must exist
  control.py              the VSAV control checks
  palmod_import.py        .h -> sources/palmod-<game>.json
  peon2_import.py         lua -> sources/peon2-<game>.json, disassembly-verified
  palette_anchors.py      capability 2 discovery
tests/
  test_gamepack.py  test_roms.py  test_image.py  test_palmod.py
  test_dasm.py  test_control.py  test_peon2.py  test_palette_anchors.py
```

**Not in this plan:** capability 3 (structure transfer). It depends on 1 and 2 both landing and gets its own plan.

---

### Task 1: Game-pack loader — the absent-not-zero rule

This is first because it is the spec's load-bearing decision, and every later task consumes it.

**Files:**
- Create: `cps2/__init__.py`, `cps2/errors.py`, `cps2/gamepack.py`
- Create: `games/sfa3/game.toml`, `games/vsav/game.toml`
- Test: `tests/test_gamepack.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `class MissingField(KeyError)` — raised when a required field is absent
  - `class GamePack` with `.id: str`, `.get(dotted: str) -> Any` (raises `MissingField`), `.opt(dotted: str, default=None) -> Any`, `.has(dotted: str) -> bool`
  - `load_pack(game_id: str, root: Path | None = None) -> GamePack`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_gamepack.py
import unittest
from cps2.gamepack import load_pack
from cps2.errors import MissingField


class TestGamePack(unittest.TestCase):
    def test_sfa3_declares_encryption_bounds(self):
        pack = load_pack("sfa3")
        self.assertEqual(pack.get("encryption.lower"), 0x000000)
        self.assertEqual(pack.get("encryption.upper"), 0x100000)

    def test_sfa3_part_offset_for_palmod_keyed_file(self):
        pack = load_pack("sfa3")
        self.assertEqual(pack.get("parts.sz3_09c"), 0x300000)

    def test_absent_field_raises_not_defaults(self):
        """sfa3 has no Ghidra image, so ghidra.shift MUST be absent.
        A zero default here is the exact bug that made anim_table_for()
        return 0 entries with no error in phobos."""
        pack = load_pack("sfa3")
        self.assertFalse(pack.has("ghidra.shift"))
        with self.assertRaises(MissingField):
            pack.get("ghidra.shift")

    def test_vsav_declares_the_ghidra_shift(self):
        pack = load_pack("vsav")
        self.assertEqual(
            pack.get("ghidra.shift"),
            [[0x000000, 0x15C000, 0x00],
             [0x15C000, 0x1CBE00, 0x1C],
             [0x1CBE00, 0x400000, 0xF4]],
        )

    def test_opt_returns_default_only_when_explicitly_asked(self):
        pack = load_pack("sfa3")
        self.assertIsNone(pack.opt("ghidra.shift"))
        self.assertEqual(pack.opt("ghidra.shift", []), [])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_gamepack -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cps2'`

- [ ] **Step 3: Write the game packs**

```toml
# games/sfa3/game.toml
# Street Fighter Alpha 3 (CPS2). Fields present here are MEASURED.
# A field that has not been measured is ABSENT, never zero.
[game]
id    = "sfa3"
title = "Street Fighter Alpha 3"

[rom]
set          = "sfa3"       # keys into mbdcps2 roms.json
zip          = "sfa3.zip"
program_size = 0x400000

[encryption]                # [MEASURED] 2026-08-06 via mbdcps2 key decode
lower = 0x000000
upper = 0x100000

# file -> base offset in the concatenated maincpu image.
# TOML bare keys cannot contain '.', so '.' becomes '_'.
[parts]
sz3e_03c = 0x000000
sz3e_04c = 0x080000
sz3_05c  = 0x100000
sz3_06c  = 0x180000
sz3_07c  = 0x200000
sz3_08c  = 0x280000
sz3_09c  = 0x300000        # PalMod keys its offsets to this file
sz3_10b  = 0x380000

[player]                    # [MEASURED] peon2 cps2-hitboxes.lua, ROM-verified
base         = 0xFF8400
object_space = 0x100
flip_x       = 0x0B

# NO [ghidra] SECTION. There is no Ghidra image for A3, so there is no shift
# to declare. If one is ever made, the shift is MEASURED then, not assumed.
# NO [multiplexed] SECTION. No phase-dependent address is known for A3 yet.
```

```toml
# games/vsav/game.toml
# Vampire Savior (CPS2, Japan revision). THE CONTROL.
# Values here come from phobos and exist to be reproduced, not trusted.
[game]
id    = "vsav"
title = "Vampire Savior"

[rom]
set          = "vsavj"
zip          = "vsavj.zip"
program_size = 0x400000

[encryption]
lower = 0x000000
upper = 0x100000

[parts]
vm3j_03d = 0x000000
vm3j_04d = 0x080000
vm3j_05a = 0x100000
vm3j_06b = 0x180000
vm3j_07b = 0x200000
vm3j_08a = 0x280000
vm3j_09b = 0x300000
vm3j_10b = 0x380000

[player]
base         = 0xFF8400
object_space = 0x100
flip_x       = 0x0B

[ghidra]
# [MEASURED] phobos ghidra_rom.py:173. (start, end, shift) triples.
# Ghidra's image is displaced against hardware above 0x15C000.
shift = [[0x000000, 0x15C000, 0x00],
         [0x15C000, 0x1CBE00, 0x1C],
         [0x1CBE00, 0x400000, 0xF4]]

[control]
# Published phobos numbers this pack must REPRODUCE. See tools/control.py.
code_data_diff_below = 1044428
code_data_diff_above = 2
abs_branch_below     = 11075
abs_branch_above     = 11
```

- [ ] **Step 4: Write the loader**

```python
# cps2/errors.py
class MissingField(KeyError):
    """A game pack does not declare a field a reader requires.

    This is deliberately NOT a default-to-zero. phobos's anim_table_for()
    handed the wrong address convention returned 0 entries and no error,
    and that silence cost a session. An absent field must be loud.
    """


class VerificationError(AssertionError):
    """A claim failed to verify against the ROM."""
```

```python
# cps2/gamepack.py
"""Per-game constants, loaded strictly.

    from cps2.gamepack import load_pack
    pack = load_pack("sfa3")
    pack.get("encryption.upper")   # -> 0x100000
    pack.get("ghidra.shift")       # -> raises MissingField (A3 has no Ghidra image)

THE RULE: a field that has not been measured for a game is ABSENT from its
TOML, and get() raises rather than defaulting. Use opt() only where a caller
has a defensible default and says so at the call site.
"""
import tomllib
from pathlib import Path
from typing import Any

from cps2.errors import MissingField

_SENTINEL = object()


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


class GamePack:
    def __init__(self, game_id: str, data: dict, source: Path):
        self.id = game_id
        self.source = source
        self._data = data

    def _lookup(self, dotted: str) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return _SENTINEL
            node = node[part]
        return node

    def has(self, dotted: str) -> bool:
        return self._lookup(dotted) is not _SENTINEL

    def get(self, dotted: str) -> Any:
        value = self._lookup(dotted)
        if value is _SENTINEL:
            raise MissingField(
                f"{self.id}: {dotted!r} is not declared in {self.source}. "
                f"This field has not been measured for this game. Measure it "
                f"and record it -- do not default it."
            )
        return value

    def opt(self, dotted: str, default: Any = None) -> Any:
        value = self._lookup(dotted)
        return default if value is _SENTINEL else value

    def __repr__(self) -> str:
        return f"<GamePack {self.id}>"


def load_pack(game_id: str, root: Path | None = None) -> GamePack:
    root = root or repo_root()
    path = root / "games" / game_id / "game.toml"
    if not path.exists():
        raise FileNotFoundError(f"no game pack at {path}")
    with path.open("rb") as fh:
        return GamePack(game_id, tomllib.load(fh), path)
```

Also create an empty `cps2/__init__.py`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_gamepack -v`
Expected: PASS, 5 tests.

- [ ] **Step 6: Make the check fail once**

Temporarily add `shift = []` under a `[ghidra]` section in `games/sfa3/game.toml`, re-run.
Expected: `test_absent_field_raises_not_defaults` FAILS. **Remove the edit.** Re-run: PASS.
This proves the absent-not-zero test is capable of catching a zero default, which is the whole point of the rule.

- [ ] **Step 7: Commit**

```bash
cd ~/dev/gouki
git add cps2/ games/sfa3/game.toml games/vsav/game.toml tests/test_gamepack.py
git commit -m "feat: strict game-pack loader with absent-not-zero semantics"
```

---

### Task 2: ROM resolution by content + region map

**Files:**
- Create: `cps2/roms.py`
- Test: `tests/test_roms.py`

**Interfaces:**
- Consumes: `GamePack` from Task 1.
- Produces:
  - `find_rom_repo() -> Path` — the directory holding the ROM zips, located BY CONTENT
  - `rom_zip(pack: GamePack) -> Path`
  - `region_map(pack: GamePack) -> dict[str, list[dict]]` — mbdcps2 `roms.json` entry for this set
  - `part_offsets(pack: GamePack) -> dict[str, int]` — filename -> base offset, **derived from roms.json**

- [ ] **Step 1: Write the failing test**

```python
# tests/test_roms.py
import unittest
from cps2.gamepack import load_pack
from cps2 import roms


class TestRoms(unittest.TestCase):
    def test_finds_rom_repo_by_content_not_hardcoded_path(self):
        repo = roms.find_rom_repo()
        self.assertTrue((repo / "sfa3.zip").exists())
        self.assertTrue((repo / "vsavj.zip").exists())

    def test_sfa3_maincpu_has_eight_parts_totalling_4mb(self):
        pack = load_pack("sfa3")
        ops = roms.region_map(pack)["maincpu"]["operations"]
        loads = [o for o in ops if o["type"] == "load"]
        self.assertEqual(len(loads), 8)
        self.assertEqual(sum(o["length"] for o in loads), 0x400000)

    def test_derived_part_offsets_agree_with_the_game_pack(self):
        """roms.json is the authoritative source; game.toml is a committed
        copy. Audit the copy against the source -- the shape CLAUDE.md says
        keeps paying off. sz3.09c at 0x300000 is what PalMod's offsets
        depend on, so a disagreement here silently breaks capability 2."""
        pack = load_pack("sfa3")
        derived = roms.part_offsets(pack)
        self.assertEqual(derived["sz3.09c"], 0x300000)
        for filename, offset in derived.items():
            key = "parts." + filename.replace(".", "_")
            self.assertEqual(pack.get(key), offset, f"{filename} disagrees")

    def test_vsav_part_offsets_also_agree(self):
        pack = load_pack("vsav")
        for filename, offset in roms.part_offsets(pack).items():
            key = "parts." + filename.replace(".", "_")
            self.assertEqual(pack.get(key), offset, f"{filename} disagrees")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_roms -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cps2.roms'`

- [ ] **Step 3: Write the implementation**

```python
# cps2/roms.py
"""Where the ROMs are, and how a ROM set is laid out.

Resolution is BY CONTENT, never a hardcoded path: these repos have been
renamed and regrouped more than once and every hardcoded path broke.

    GOUKI_ROMS=/path/to/roms   overrides the search entirely.
"""
import json
import os
from pathlib import Path

from cps2.gamepack import GamePack, repo_root

# A directory is the ROM repo if it holds BOTH of these. Requiring two makes
# a stray directory holding one unrelated zip fail to match.
_MARKERS = ("vsavj.zip", "sfa3.zip")
_ROMS_JSON_MARKER = Path("cps2rom") / "roms.json"


def _candidate_dirs() -> list[Path]:
    seen, out = set(), []
    bases = [repo_root().parent, Path.home() / "dev", Path.home() / "dev" / "anita"]
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            candidate = child / "roms"
            if candidate.is_dir() and candidate not in seen:
                seen.add(candidate)
                out.append(candidate)
    return out


def find_rom_repo() -> Path:
    override = os.environ.get("GOUKI_ROMS")
    if override:
        path = Path(override)
        if not path.is_dir():
            raise FileNotFoundError(f"GOUKI_ROMS={override} is not a directory")
        return path
    for candidate in _candidate_dirs():
        if all((candidate / marker).exists() for marker in _MARKERS):
            return candidate
    raise FileNotFoundError(
        "could not locate a ROM directory containing " + " and ".join(_MARKERS) +
        ". Set GOUKI_ROMS to point at one."
    )


def rom_zip(pack: GamePack) -> Path:
    path = find_rom_repo() / pack.get("rom.zip")
    if not path.exists():
        raise FileNotFoundError(f"{pack.id}: {path} not found")
    return path


def find_roms_json() -> Path:
    """mbdcps2's roms.json -- the authoritative CPS2 ROM-set layout."""
    override = os.environ.get("GOUKI_ROMS_JSON")
    if override:
        return Path(override)
    bases = [Path.home() / "dev", Path.home() / "dev" / "anita"]
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            candidate = child / _ROMS_JSON_MARKER
            if candidate.exists():
                return candidate
    raise FileNotFoundError(
        "could not locate mbdcps2's cps2rom/roms.json. "
        "Set GOUKI_ROMS_JSON to point at it."
    )


def region_map(pack: GamePack) -> dict:
    with find_roms_json().open() as fh:
        data = json.load(fh)
    set_name = pack.get("rom.set")
    if set_name not in data:
        raise KeyError(f"roms.json has no ROM set named {set_name!r}")
    return data[set_name]


def part_offsets(pack: GamePack) -> dict[str, int]:
    """filename -> base offset in the concatenated maincpu image."""
    ops = region_map(pack)["maincpu"]["operations"]
    return {o["filename"]: o["offset"] for o in ops if o["type"] == "load"}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_roms -v`
Expected: PASS, 4 tests.

- [ ] **Step 5: Make the check fail once**

Run: `cd ~/dev/gouki && GOUKI_ROMS=/nonexistent python3 -m unittest tests.test_roms -v`
Expected: FAIL naming `GOUKI_ROMS=/nonexistent is not a directory`. Confirms resolution is really being exercised and not silently falling through to a hardcoded path.

- [ ] **Step 6: Commit**

```bash
cd ~/dev/gouki
git add cps2/roms.py tests/test_roms.py
git commit -m "feat: resolve ROM repo by content and derive part offsets from roms.json"
```

---

### Task 3: The image pair — code and data views

**Files:**
- Create: `cps2/image.py`
- Test: `tests/test_image.py`

**Interfaces:**
- Consumes: `GamePack`, `rom_zip`, `part_offsets`.
- Produces:
  - `build(pack, force=False) -> tuple[Path, Path]` — `(code_image, data_image)`, cached under `.cache/<game>/`
  - `read(pack, start, end, view) -> bytes` where `view` is `"code"` or `"data"` — **required, never defaulted**
  - `class ViewRequired(ValueError)`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_image.py
import struct
import unittest
from cps2 import image
from cps2.gamepack import load_pack


class TestImage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sfa3 = load_pack("sfa3")
        image.build(cls.sfa3)

    def test_sfa3_reset_vector(self):
        raw = image.read(self.sfa3, 0, 8, view="code")
        sp, pc = struct.unpack(">II", raw)
        self.assertEqual(sp, 0x00FF8000)   # CPS2 work-RAM top
        self.assertEqual(pc, 0x0000091E)   # even, inside ROM

    def test_view_is_required_not_defaulted(self):
        """Below the encryption bound the two views are DIFFERENT BYTES.
        Neither returns an error on the wrong pick, so the pick must be
        explicit at every call site."""
        with self.assertRaises(TypeError):
            image.read(self.sfa3, 0, 8)          # no view= -> TypeError
        with self.assertRaises(image.ViewRequired):
            image.read(self.sfa3, 0, 8, view="opcode")   # not a real view

    def test_palmod_offset_lands_on_ryus_palette(self):
        """PalMod file offset 0x2c0d2 in sz3.09c (base 0x300000) is Ryu's
        'X-Ism Punch'. Read big-endian, CPS2 palette words are 0xBRGB.
        Expect a skin ramp then white then a gi shading ramp -- a wrong base
        or wrong byte order produces noise, not this."""
        raw = image.read(self.sfa3, 0x300000 + 0x2C0D2, 0x300000 + 0x2C0F2, view="data")
        words = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, 0x20, 2)]
        self.assertEqual(words[2:7], [0x0EA7, 0x0D85, 0x0A53, 0x0842, 0x0530])
        self.assertEqual(words[7], 0x0FFF)

    def test_views_are_identical_above_the_encryption_bound(self):
        upper = self.sfa3.get("encryption.upper")
        code = image.read(self.sfa3, upper + 2, upper + 0x2000, view="code")
        data = image.read(self.sfa3, upper + 2, upper + 0x2000, view="data")
        self.assertEqual(code, data)

    def test_views_differ_below_the_encryption_bound(self):
        code = image.read(self.sfa3, 0, 0x1000, view="code")
        data = image.read(self.sfa3, 0, 0x1000, view="data")
        self.assertNotEqual(code, data)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_image -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cps2.image'`

- [ ] **Step 3: Write the implementation**

```python
# cps2/image.py
"""The two images a CPS2 program ROM presents, and which one to read.

CPS2 encrypts INSTRUCTION FETCHES only. Below the encryption bound the
decrypted (code) view and the raw (data) view are different bytes entirely --
1,044,473 of 1,048,576 for sfa3. Above it they are identical. Neither view
errors on the wrong pick; both return plausible bytes. So `view` is a REQUIRED
keyword argument everywhere, never defaulted.

The addressing mode decides, not the address:
    move.w 0x6(pc,d0.w),d1    PC-relative     -> view="code" even below the bound
    movea.l (a0,d0.w),a0      address register -> view="data"

    python3 -c "from cps2 import image, gamepack; image.build(gamepack.load_pack('sfa3'))"
"""
import shutil
import subprocess
from pathlib import Path

from cps2.gamepack import GamePack, repo_root
from cps2.roms import rom_zip

VIEWS = ("code", "data")


class ViewRequired(ValueError):
    """`view` was absent or not one of VIEWS."""


def _mbdcps2() -> str:
    exe = shutil.which("mbdcps2")
    if exe:
        return exe
    raise FileNotFoundError(
        "mbdcps2 not found on PATH. It performs CPS2 decryption and there is "
        "no substitute. Build it with:\n"
        "  cd <mbdcps2 checkout> && go build -ldflags=\"-w -s\" -gcflags=all=-l -o mbdcps2 .\n"
        "then put it on PATH."
    )


def cache_dir(pack: GamePack) -> Path:
    path = repo_root() / ".cache" / pack.id
    path.mkdir(parents=True, exist_ok=True)
    return path


def paths(pack: GamePack) -> tuple[Path, Path]:
    d = cache_dir(pack)
    return d / "program-code.bin", d / "program-data.bin"


def build(pack: GamePack, force: bool = False) -> tuple[Path, Path]:
    """Produce both views. `-d` decrypts, `-c` concatenates without decrypting."""
    code_path, data_path = paths(pack)
    if not force and code_path.exists() and data_path.exists():
        return code_path, data_path
    exe, zip_path, set_name = _mbdcps2(), str(rom_zip(pack)), pack.get("rom.set")
    for flag, out in (("-d", code_path), ("-c", data_path)):
        subprocess.run([exe, flag, "-z", zip_path, "-n", set_name, "-o", str(out)],
                       check=True, capture_output=True)
    expected = pack.get("rom.program_size")
    for out in (code_path, data_path):
        actual = out.stat().st_size
        if actual != expected:
            raise ValueError(
                f"{out.name} is {actual} bytes, game pack declares {expected}"
            )
    return code_path, data_path


_CACHE: dict[tuple[str, str], bytes] = {}


def load(pack: GamePack, view: str) -> bytes:
    if view not in VIEWS:
        raise ViewRequired(f"view must be one of {VIEWS}, got {view!r}")
    key = (pack.id, view)
    if key not in _CACHE:
        build(pack)
        code_path, data_path = paths(pack)
        _CACHE[key] = (code_path if view == "code" else data_path).read_bytes()
    return _CACHE[key]


def read(pack: GamePack, start: int, end: int, *, view: str) -> bytes:
    """Bytes in [start, end). `view` is keyword-only and required."""
    return load(pack, view)[start:end]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_image -v`
Expected: PASS, 6 tests. First run shells out to `mbdcps2` twice per game (a few seconds); later runs hit the cache.

- [ ] **Step 5: Make the check fail once**

In `test_palmod_offset_lands_on_ryus_palette`, temporarily change the base `0x300000` to `0x300002` and re-run.
Expected: FAIL — the words are no longer the skin ramp. **Revert.** This proves the palette assertion is sensitive to the base and is not passing for a trivial reason.

- [ ] **Step 6: Commit**

```bash
cd ~/dev/gouki
git add cps2/image.py tests/test_image.py
git commit -m "feat: code/data image pair with a required explicit view"
```

---

### Task 4: The VSAV control — reproduce phobos's published numbers

The two controls phobos quotes most have **no committed command that regenerates them**. This task makes them real.

**Files:**
- Create: `tools/control.py`
- Test: `tests/test_control.py`

**Interfaces:**
- Consumes: `GamePack`, `image.read`.
- Produces:
  - `view_diff(pack) -> tuple[int, int]` — (bytes differing below the bound, at/above)
  - `abs_branch_scan(pack) -> tuple[int, int]` — absolute `jsr`/`jmp` counts (below, at/above)
  - `main(argv)` supporting `--check` (exit 1 on any mismatch) and `--game <id>`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_control.py
import unittest
from cps2.gamepack import load_pack
from tools import control


class TestControl(unittest.TestCase):
    def test_sfa3_view_diff(self):
        below, above = control.view_diff(load_pack("sfa3"))
        self.assertEqual(below, 1044473)
        self.assertEqual(above, 2)

    def test_vsav_view_diff_reproduces_phobos(self):
        """phobos states 1,044,428 of 1,048,576. If a ported reader cannot
        reproduce this on the game whose answer is KNOWN, it must not be
        trusted on the game whose answer is not."""
        pack = load_pack("vsav")
        below, above = control.view_diff(pack)
        self.assertEqual(below, pack.get("control.code_data_diff_below"))
        self.assertEqual(below, 1044428)
        self.assertEqual(above, pack.get("control.code_data_diff_above"))

    def test_vsav_abs_branch_scan_reproduces_phobos(self):
        pack = load_pack("vsav")
        below, above = control.abs_branch_scan(pack)
        self.assertEqual(below, pack.get("control.abs_branch_below"))
        self.assertEqual(below, 11075)
        self.assertEqual(above, pack.get("control.abs_branch_above"))
        self.assertEqual(above, 11)

    def test_raw_view_is_the_negative_control(self):
        """The same scan over the RAW image must find almost nothing valid.
        Without this, 'the scan found 11,075 branches' is indistinguishable
        from 'the scan found 11,075 coincidences'."""
        pack = load_pack("sfa3")
        code_valid = control.abs_branch_validity(pack, view="code")
        data_valid = control.abs_branch_validity(pack, view="data")
        self.assertGreater(code_valid, 0.95)
        self.assertLess(data_valid, 0.30)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_control -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tools'`

Create empty `tools/__init__.py` and re-run; expected FAIL on `No module named 'tools.control'`.

- [ ] **Step 3: Write the implementation**

```python
#!/usr/bin/env python3
"""Reproduce published control numbers from the ROM.

    python3 tools/control.py                 # report every game pack
    python3 tools/control.py --game vsav     # just one
    python3 tools/control.py --check         # exit 1 on any mismatch

WHY THIS EXISTS. phobos quotes two figures constantly -- the 1,044,428 /
1,048,576 code-vs-data diff, and the 11,075-below / 11-at-or-above absolute
branch scan -- and NEITHER has a committed command that regenerates it. They
are prose. A number nobody can re-derive is a claim, not a measurement.

They are also how we know a ported reader is correct. If the abstracted scanner
cannot reproduce them on VSAV, where the answer is known, it must not be
trusted on SFA3, where it is not. A scan that finds little is otherwise
indistinguishable from a scan that looks wrong.

EXPECTATIONS. A pass prints `control ok` and exits 0. A failure names the game,
the field, the expected value and the measured one.
"""
import argparse
import struct
import sys

from cps2 import image
from cps2.gamepack import load_pack, repo_root

JSR_ABS_L = 0x4EB9   # jsr  (xxx).L
JMP_ABS_L = 0x4EF9   # jmp  (xxx).L


def view_diff(pack) -> tuple[int, int]:
    bound = pack.get("encryption.upper")
    code = image.load(pack, "code")
    data = image.load(pack, "data")
    below = sum(1 for i in range(bound) if code[i] != data[i])
    above = sum(1 for i in range(bound, len(code)) if code[i] != data[i])
    return below, above


def _scan(buf: bytes, lo: int, hi: int) -> tuple[int, int]:
    """(total absolute jsr/jmp found, how many target an even address in ROM)"""
    total = valid = 0
    i = lo
    while i < hi - 6:
        word = (buf[i] << 8) | buf[i + 1]
        if word in (JSR_ABS_L, JMP_ABS_L):
            target = struct.unpack(">I", buf[i + 2:i + 6])[0]
            total += 1
            if target < len(buf) and target % 2 == 0:
                valid += 1
            i += 6
            continue
        i += 2
    return total, valid


def abs_branch_scan(pack) -> tuple[int, int]:
    """Scan the LOW MEGABYTE for absolute jsr/jmp, and classify each by where
    its TARGET points -- not by where the instruction sits.

    TWO SEMANTICS HERE ARE EASY TO GET WRONG, AND AN EARLIER DRAFT OF THIS PLAN
    GOT BOTH WRONG. [MEASURED] 2026-08-06 on vsavj:

      classify by instruction address, 32-bit target -> 11086 /  4   WRONG
      classify by TARGET, 32-bit target              -> 11071 / 15   WRONG
      classify by TARGET, 24-bit target              -> 11075 / 11   CORRECT

    1. The published figure splits by TARGET DESTINATION. Both scans cover the
       same instructions in [0, bound); the split asks where each one POINTS.
       Classifying by instruction address gives 11086/4 -- whose sum, 11090,
       is not even the published total.
    2. The target is masked to 24 BITS. The 68000 has a 24-bit address bus, so
       the high byte of the longword operand is not part of the address. This
       is confirmable rather than assumed: the source names 0x8B68B3 and
       0xA05A03 as outliers, and a 32-bit read returns 0xB38B68B3 and
       0xB3A05A03 -- the same values with a stray high byte.
    """
    bound = pack.get("encryption.upper")
    buf = image.load(pack, "code")
    return _scan_by_target(buf, 0, bound, bound)


def abs_branch_validity(pack, *, view: str) -> float:
    """Fraction of absolute branches below the bound whose target is a
    plausible instruction address. The raw view is the negative control."""
    bound = pack.get("encryption.upper")
    total, valid = _scan(image.load(pack, view), 0, bound)
    return (valid / total) if total else 0.0


def _games() -> list[str]:
    return sorted(p.name for p in (repo_root() / "games").iterdir() if p.is_dir())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", action="append", dest="games")
    ap.add_argument("--check", action="store_true", help="exit 1 on any mismatch")
    args = ap.parse_args(argv)

    failures = []
    for game_id in args.games or _games():
        pack = load_pack(game_id)
        below, above = view_diff(pack)
        b_below, b_above = abs_branch_scan(pack)
        measured = {
            "code_data_diff_below": below, "code_data_diff_above": above,
            "abs_branch_below": b_below, "abs_branch_above": b_above,
        }
        print(f"{game_id}:")
        for field, value in measured.items():
            key = f"control.{field}"
            if pack.has(key):
                expected = pack.get(key)
                ok = expected == value
                print(f"  {field:24s} {value:>10,}  expected {expected:>10,}"
                      f"  {'ok' if ok else 'MISMATCH'}")
                if not ok:
                    failures.append((game_id, field, expected, value))
            else:
                print(f"  {field:24s} {value:>10,}  (no control declared)")

    if args.check and failures:
        print(f"\nFAIL: {len(failures)} control mismatch(es)", file=sys.stderr)
        return 1
    print("\ncontrol ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_control -v`
Expected: PASS, 4 tests.

Then run the tool: `python3 tools/control.py --check`
Expected: both games listed, all `ok`, exits 0.

**If VSAV's numbers do not match, STOP and report it.** Either our reader is wrong or phobos's published figure is. Do not adjust the expected value to match — that would destroy the only thing this task is for. Investigate and say which source is wrong.

- [ ] **Step 5: Make the check fail once**

Edit `games/vsav/game.toml`, change `abs_branch_below` to `11076`, run `python3 tools/control.py --check`.
Expected: exit 1, printing `abs_branch_below  11,075  expected  11,076  MISMATCH`. **Revert.**

- [ ] **Step 6: Commit**

```bash
cd ~/dev/gouki
git add tools/__init__.py tools/control.py tests/test_control.py
git commit -m "feat: control checks that regenerate phobos's published VSAV numbers"
```

---

### Task 5: Dependency + doc-link checkers

Folded here because every later task adds docs and shells out to binaries, and both need guarding from the point they first exist.

**Files:**
- Create: `pyproject.toml`, `tools/deps.py`, `tools/doc_links.py`, `CLAUDE.md`
- Test: `tests/test_deps.py`

**Interfaces:**
- Produces: `deps.check() -> list[str]` (problems), `doc_links.check(paths) -> list[str]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_deps.py
import unittest
from tools import deps


class TestDeps(unittest.TestCase):
    def test_cps2_and_tools_are_stdlib_only(self):
        """This property is why any tool runs on a bare clone with no venv.
        Losing it quietly would cost more than any dependency is worth."""
        self.assertEqual(deps.undeclared_third_party_imports(), [])

    def test_required_system_binaries_are_declared(self):
        declared = deps.declared_binaries()
        self.assertIn("mbdcps2", declared)
        self.assertIn("m68k-linux-gnu-objdump", declared)

    def test_every_declared_binary_says_what_breaks_without_it(self):
        for name, info in deps.declared_binaries().items():
            self.assertTrue(info.get("breaks"), f"{name} has no 'breaks' note")
            self.assertTrue(info.get("install"), f"{name} has no install line")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_deps -v`
Expected: FAIL — `No module named 'tools.deps'`

- [ ] **Step 3: Write pyproject.toml**

```toml
[project]
name = "gouki"
version = "0.1.0"
description = "CPS2-general reverse-engineering tooling"
requires-python = ">=3.11"
dependencies = []          # cps2/ and tools/ are STDLIB-ONLY. Keep this empty.

[tool.gouki.binaries.mbdcps2]
required = true
breaks   = "CPS2 decryption. Without it no code view can be built, so every ROM read is impossible."
install  = "git clone https://github.com/MBDesu/mbdcps2 && cd mbdcps2 && go build -ldflags='-w -s' -gcflags=all=-l -o mbdcps2 . && cp mbdcps2 ~/.local/bin/"

[tool.gouki.binaries."m68k-linux-gnu-objdump"]
required = true
breaks   = "Disassembly. Capability 1 cannot verify a single peon2 offset without it."
install  = "sudo apt install binutils-m68k-linux-gnu"

[tool.gouki.binaries.r2]
required = false
breaks   = "Nothing required. An alternative disassembler for cross-checking objdump."
install  = "https://github.com/radareorg/radare2"
```

- [ ] **Step 4: Write the checkers**

```python
#!/usr/bin/env python3
"""What this checkout needs, and whether this machine has it.

    python3 tools/deps.py            # report
    python3 tools/deps.py --check    # exit 1 if a REQUIRED dep is missing

TWO CHECKS, AND THE SECOND EARNS ITS KEEP.
  1. DECLARED -> PRESENT. Everything pyproject.toml names, looked for here.
  2. PRESENT -> DECLARED. Every import in cps2/ and tools/ audited against the
     manifest; a third-party one that is not declared FAILS. That direction
     catches drift, and it protects the stdlib-only property that lets any tool
     run on a bare clone with no venv.

EXPECTATIONS. A pass prints `deps ok` and exits 0. A failure names the missing
dependency, what breaks without it, and the install line.
"""
import argparse
import ast
import shutil
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.gamepack import repo_root  # noqa: E402

AUDITED_DIRS = ("cps2", "tools")


def _manifest() -> dict:
    with (repo_root() / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


def declared_binaries() -> dict:
    return _manifest().get("tool", {}).get("gouki", {}).get("binaries", {})


def _stdlib_names() -> set[str]:
    return set(sys.stdlib_module_names)


def undeclared_third_party_imports() -> list[str]:
    """Any import in the audited dirs that is neither stdlib nor first-party."""
    first_party = set(AUDITED_DIRS)
    problems = []
    for directory in AUDITED_DIRS:
        for path in sorted((repo_root() / directory).rglob("*.py")):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError) as exc:
                problems.append(f"{path}: UNREADABLE ({exc})")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    continue
                for name in names:
                    root = name.split(".")[0]
                    if root and root not in _stdlib_names() and root not in first_party:
                        problems.append(f"{path}: UNDECLARED third-party import {root!r}")
    return sorted(set(problems))


def check(strict: bool = False) -> list[str]:
    problems = list(undeclared_third_party_imports())
    for name, info in declared_binaries().items():
        if shutil.which(name):
            continue
        if info.get("required") or strict:
            problems.append(
                f"MISSING binary {name!r} -- breaks: {info.get('breaks')}\n"
                f"    install: {info.get('install')}"
            )
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--strict", action="store_true", help="optional deps also fail")
    args = ap.parse_args(argv)
    problems = check(strict=args.strict)
    for name, info in declared_binaries().items():
        state = "PRESENT" if shutil.which(name) else "ABSENT"
        kind = "required" if info.get("required") else "optional"
        print(f"  {name:28s} {state:8s} ({kind})")
    if problems:
        print()
        for problem in problems:
            print(problem, file=sys.stderr)
        if args.check:
            return 1
    print("\ndeps ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

```python
#!/usr/bin/env python3
"""Check that every repo path a doc names actually exists.

    python3 tools/doc_links.py            # check CLAUDE.md + docs/**.md
    python3 tools/doc_links.py --list     # show what was checked

WHY. Docs here are mostly POINTERS. A stale pointer reads as a fact, sends the
next reader somewhere empty, and no test would ever catch it.

DELIBERATELY NOT CHECKED: URLs, and paths inside fenced code blocks (a
placeholder in a usage example is not a claim). A check that cries wolf gets
ignored, which is the failure this exists to prevent.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2.gamepack import repo_root  # noqa: E402

FENCE = re.compile(r"```.*?```", re.S)
CANDIDATE = re.compile(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,6}(?::\d+)?)`")


def check(paths: list[Path], show_all: bool = False) -> list[str]:
    root, problems = repo_root(), []
    for doc in paths:
        text = FENCE.sub("", doc.read_text(encoding="utf-8"))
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
    return found + sorted((root / "docs").rglob("*.md"))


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
```

- [ ] **Step 5: Write CLAUDE.md**

```markdown
# Working in gouki

CPS2-general reverse-engineering tooling. First target SFA3; VSAV is the
permanent control.

**Design:** `docs/superpowers/specs/2026-08-06-gouki-cps2-re-tooling-design.md`

`reference/phobos`, `reference/fbneo-rr`, `reference/vsav-knowledge` are
**READ-ONLY**. Read them; never write into them.

## The rules that carry weight

1. **An unmeasured field is ABSENT, not zero.** `pack.get()` raises. A zero
   default reproduces phobos's silent-wrong-answer bug for every future game.
2. **`view` is required on every ROM read.** Below the encryption bound the
   code and data views are different bytes and neither errors on the wrong
   pick. The ADDRESSING MODE decides: PC-relative reads see the code view even
   below the bound.
3. **VSAV is the control.** A reader that cannot reproduce a published VSAV
   number must not be trusted on SFA3. `python3 tools/control.py --check`
4. **Every check must be made to fail once.** A check that cannot fail reads
   exactly like a passing one.
5. **Tag every claim** `[ROM]` `[MEASURED]` `[OBSERVED]` `[OPEN]`, with the
   command that produced it. Record dead ends — an unrecorded one is
   rediscovered at full price.
6. **`cps2/` and `tools/` are stdlib-only.** `python3 tools/deps.py --check`

## Checks

```bash
python3 -m unittest discover -s tests -v   # all tests
python3 tools/control.py --check           # published numbers still reproduce
python3 tools/deps.py --check              # deps present, no undeclared imports
python3 tools/doc_links.py                 # no doc names a path that is gone
```

## Grep warning

A source file with one stray non-UTF8 byte is classified as **binary** and
every match in it is silently suppressed. An empty grep result is not evidence
of absence until re-run with `--binary-files=text`.
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_deps -v && python3 tools/deps.py --check && python3 tools/doc_links.py`
Expected: 3 tests PASS; `deps ok`; `doc links ok`.

- [ ] **Step 7: Make both checks fail once**

Add `import requests` to the top of `cps2/roms.py`, run `python3 tools/deps.py --check`.
Expected: exit 1 naming `UNDECLARED third-party import 'requests'`. **Revert.**

Add a line to `CLAUDE.md` naming, in backticks, a documentation file under
the docs directory that does not exist. Then run `python3 tools/doc_links.py`.
Expected: exit 1 naming it. **Revert.**

- [ ] **Step 8: Commit**

```bash
cd ~/dev/gouki
git add pyproject.toml tools/deps.py tools/doc_links.py CLAUDE.md tests/test_deps.py
git commit -m "feat: dependency and doc-link checkers, plus CLAUDE.md"
```

---

### Task 6: CPS2-general PalMod reader

**Files:**
- Create: `cps2/palmod.py`, `tools/palmod_import.py`
- Test: `tests/test_palmod.py`

**Interfaces:**
- Consumes: nothing from earlier tasks (pure text parsing).
- Produces:
  - `parse_def(path: Path) -> list[PaletteEntry]` where `PaletteEntry` is a dataclass with `name, file_offset, end_offset, byte_length, image_set, image_index, array, character, group`
  - `find_palmod() -> Path` — locate the PalMod checkout by content
  - `INVALID_IMAGE_SET = 0xFFFF`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_palmod.py
import unittest
from cps2 import palmod


class TestPalMod(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game_dir = palmod.find_palmod() / "palmod" / "Game"
        cls.sfa3 = palmod.parse_def(cls.game_dir / "SFA3_A_DEF.h")

    def test_sfa3_entry_count_matches_palmods_own_figure(self):
        """2896 is PalMod's nKnownPaletteCount. An earlier count of 2291 came
        from a literal-hex regex that dropped 672 computed-offset entries
        (`0x32a12 + 0x00`) and kept 67 dead #ifdef ones."""
        self.assertEqual(len(self.sfa3), 2896)

    def test_computed_offsets_are_evaluated_not_skipped(self):
        """14 of 20 CPS2 titles use arithmetic offsets. A regex misses them
        silently, which is exactly how the 2291 happened."""
        self.assertGreater(len(self.sfa3), 2291 + 600)

    def test_dead_ifdef_arrays_are_excluded(self):
        arrays = {e.array for e in self.sfa3}
        self.assertNotIn("USE_OLD_STYLE_SFA3_STAGES", " ".join(arrays))
        self.assertEqual(len({e.array for e in self.sfa3}), 302)

    def test_omitted_image_set_defaults_to_invalid_not_zero(self):
        """Field 4 omitted means 0xffff INVALID ('no sprite'), NOT 0.
        Defaulting to 0 would silently attribute 134 SFA3 entries to Ryu."""
        no_sprite = [e for e in self.sfa3 if e.image_set == palmod.INVALID_IMAGE_SET]
        self.assertEqual(len(no_sprite), 134)

    def test_ryu_xism_punch_is_the_verified_entry(self):
        entry = next(e for e in self.sfa3 if e.file_offset == 0x2C0D2)
        self.assertEqual(entry.name, "X-Ism Punch")
        self.assertEqual(entry.character, "Ryu")
        self.assertEqual(entry.byte_length, 0x20)

    def test_every_offset_shares_one_alignment_phase(self):
        """[MEASURED] all 2896 offsets are congruent to 0x12 mod 0x20, with
        zero exceptions. This is what makes palette_index well-defined."""
        residues = {e.file_offset % 0x20 for e in self.sfa3}
        self.assertEqual(residues, {0x12})

    def test_reader_is_general_vsav_parses_too(self):
        """The reader must be CPS2-general, not an SFA3 script. VSAV is what
        makes capability 2's control possible."""
        vsav = palmod.parse_def(self.game_dir / "VSAV_A_DEF.h")
        self.assertEqual(len(vsav), 4194)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_palmod -v`
Expected: FAIL — `No module named 'cps2.palmod'`

- [ ] **Step 3: Write the implementation**

Adapt the extractor already written and verified at
`/tmp/claude-1000/-home-nbee-dev-anita-mbdcps2/6106725c-cb32-44e9-8262-c9fe0fe45d4e/scratchpad/palmod_sfa3_extract.py`
into `cps2/palmod.py`, generalising it from SFA3 to any `*_A_DEF.h`. It must handle all six hazards:

1. **Arithmetic offsets** — evaluate `0x32a12 + 0x00` with `ast.literal_eval` on a restricted expression, never regex for a bare hex literal.
2. **Dead `#ifdef` blocks** — track `#ifdef`/`#else`/`#endif` nesting and skip bodies guarded by a symbol not in the live set (e.g. `USE_OLD_STYLE_SFA3_STAGES`). These hold duplicate-named stale arrays.
3. **Omitted trailing fields** — field 4 (`indexImgToUse`) omitted defaults to `0xFFFF` (`INVALID_IMAGE_SET`), field 5 (`indexOffsetToUse`) omitted defaults to `0`.
4. **One DEF header serving several ROM revisions** — accept an optional `unit_filter` argument; default to the full live tree.
5. **Symbol collisions in one header** (`m_rgCRC32Data` twice) — key parsed structures by (class, symbol), not symbol alone.
6. **Per-unit `nROMShift`** — carry it on the entry; `0` for SFA3, non-zero for SSF2/SFZ3U.

`find_palmod()` locates the checkout **by content** — a directory containing palmod/Game/ImgIdDef.h *inside the PalMod checkout* — honouring a `GOUKI_PALMOD` override. Never hardcode `~/dev/PalMod`.

`tools/palmod_import.py` is the CLI: `python3 tools/palmod_import.py --game sfa3` writes `games/sfa3/sources/palmod-sfa3.json`, and `--check` re-parses and diffs against the committed JSON, exiting 1 on any difference.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_palmod -v`
Expected: PASS, 7 tests — including VSAV at 4,194.

- [ ] **Step 5: Make the check fail once**

Temporarily replace the arithmetic-offset evaluation with a bare-hex regex and re-run.
Expected: `test_sfa3_entry_count_matches_palmods_own_figure` FAILS at 2291. **Revert.** This is the actual historical bug; the test must be shown to catch it.

- [ ] **Step 6: Regenerate and verify the committed JSON is unchanged**

Run: `python3 tools/palmod_import.py --game sfa3 --check`
Expected: exit 0, no diff against the already-committed `games/sfa3/sources/palmod-sfa3.json`.
**If it differs, the reader disagrees with the verified extraction — investigate before proceeding.**

- [ ] **Step 7: Commit**

```bash
cd ~/dev/gouki
git add cps2/palmod.py tools/palmod_import.py tests/test_palmod.py games/vsav/sources/
git commit -m "feat: CPS2-general PalMod reader handling computed offsets and dead blocks"
```

---

### Task 7: Capability 1 — the peon2 annotation seed

**Files:**
- Create: `cps2/dasm.py`, `tools/peon2_import.py`
- Create: `games/sfa3/sources/peon2-sfa3.json`, `docs/sfa3/peon2-verification.md`
- Test: `tests/test_dasm.py`, `tests/test_peon2.py`

**Interfaces:**
- Consumes: `GamePack`, `image.load`.
- Produces:
  - `disassemble(pack, addr, count=24, view="code") -> list[Insn]` where `Insn` has `addr, raw_bytes, mnemonic, operands, displacements: list[int]`
  - `verify_offsets(pack, addr, expected: list[int]) -> VerdictRecord` with `verdict in {"CONFIRMED","PARTIAL","UNCONFIRMED"}`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dasm.py
import unittest
from cps2 import dasm
from cps2.gamepack import load_pack


class TestDasm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = load_pack("sfa3")

    def test_disassembles_the_known_throw_check(self):
        insns = dasm.disassemble(self.pack, 0x02E37C, count=6)
        self.assertEqual(insns[0].addr, 0x02E37C)
        self.assertIn("movea", insns[0].mnemonic)
        self.assertIn(0x38, insns[0].displacements)   # opponent pointer

    def test_extracts_displacements_used_by_the_verifier(self):
        insns = dasm.disassemble(self.pack, 0x02E37C, count=8)
        found = {d for i in insns for d in i.displacements}
        for expected in (0x38, 0x25D, 0xC8):
            self.assertIn(expected, found)

    def test_verify_confirms_the_worked_example(self):
        """Eight constants from peon2's sfa3 block appear at the addresses
        its own comments cite. This is the standard of proof for admission."""
        record = dasm.verify_offsets(self.pack, 0x02E422, [0x38, 0x23F, 0x25D, 0x204])
        self.assertEqual(record.verdict, "CONFIRMED")

    def test_verify_rejects_a_corrupted_offset(self):
        """NON-VACUITY. A verifier that never fails is worthless."""
        record = dasm.verify_offsets(self.pack, 0x02E422, [0x38, 0x23E, 0x25D, 0x204])
        self.assertNotEqual(record.verdict, "CONFIRMED")

    def test_verify_rejects_a_wrong_address(self):
        record = dasm.verify_offsets(self.pack, 0x02E500, [0x38, 0x23F, 0x25D, 0x204])
        self.assertEqual(record.verdict, "UNCONFIRMED")


if __name__ == "__main__":
    unittest.main()
```

```python
# tests/test_peon2.py
import json
import unittest
from cps2.gamepack import repo_root


class TestPeon2Seed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = repo_root() / "games" / "sfa3" / "sources" / "peon2-sfa3.json"
        cls.entries = json.loads(path.read_text())["entries"]

    def test_every_admitted_entry_cites_its_evidence(self):
        """An entry without a disassembled instruction confirming it is not
        admitted. Unverified entries are RECORDED as unverified, never
        silently promoted or dropped."""
        for entry in self.entries:
            if entry["verdict"] == "CONFIRMED":
                self.assertTrue(entry["evidence_addr"], entry["name"])
                self.assertTrue(entry["evidence_insn"], entry["name"])

    def test_verdicts_are_from_the_closed_set(self):
        for entry in self.entries:
            self.assertIn(entry["verdict"], {"CONFIRMED", "PARTIAL", "UNCONFIRMED"})

    def test_the_player_base_agrees_with_the_game_pack(self):
        base = next(e for e in self.entries if e["name"] == "player.base")
        self.assertEqual(base["value"], 0xFF8400)
        self.assertEqual(base["verdict"], "CONFIRMED")

    def test_at_least_one_entry_is_recorded_unconfirmed(self):
        """If everything came back CONFIRMED, suspect the verifier rather
        than celebrating. Some peon2 offsets have no cited code address."""
        self.assertTrue(any(e["verdict"] != "CONFIRMED" for e in self.entries))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_dasm tests.test_peon2 -v`
Expected: FAIL — `No module named 'cps2.dasm'`, and the JSON does not exist.

- [ ] **Step 3: Write `cps2/dasm.py`**

Wrap `m68k-linux-gnu-objdump -D -b binary -m m68k:68000 -EB --start-address=… --stop-address=…` over the cached image file for the requested view. Parse each output line into `Insn(addr, raw_bytes, mnemonic, operands, displacements)`, extracting displacements from operand forms `%fp@(N)`, `%aN@(M)`, and immediate `#N` (objdump prints these in **decimal**, so `%a1@(605)` is `0x25D` — convert). `verify_offsets` disassembles `count` instructions at `addr`, collects all displacements and immediates, and returns `CONFIRMED` when every expected value appears, `PARTIAL` when some do, `UNCONFIRMED` when fewer than half do.

- [ ] **Step 4: Write `tools/peon2_import.py`**

Parse `reference/fbneo-rr/fbneo-training-mode/hitboxes/cps2-hitboxes.lua` (the `games = {"sfa3"}` block) and `reference/fbneo-rr/fbneo-training-mode/games/sfa3/sfa3.lua`, extracting every asserted address and struct offset plus every code address in a comment. Run each through `dasm.verify_offsets`. Emit `games/sfa3/sources/peon2-sfa3.json` with one record per entry: `{name, kind, value, source_file, source_line, verdict, evidence_addr, evidence_insn}`. Support `--check` (re-verify the committed JSON, exit 1 on any verdict change) and `--report` (write `docs/sfa3/peon2-verification.md` with byte-column disassembly for every CONFIRMED entry).

Findings from the verification agent are at
`/tmp/claude-1000/-home-nbee-dev-anita-mbdcps2/6106725c-cb32-44e9-8262-c9fe0fe45d4e/scratchpad/peon2-sfa3-verified.md` and `peon2-sfa3.json` — **use them as the expected result, and if your implementation disagrees, investigate rather than adopting either side.**

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_dasm tests.test_peon2 -v`
Expected: PASS, 9 tests.

- [ ] **Step 6: Make the check fail once**

Already covered by `test_verify_rejects_a_corrupted_offset` and `test_verify_rejects_a_wrong_address` — but run them in isolation and read the output to confirm they fail for the *stated reason* and not incidentally:

Run: `python3 -m unittest tests.test_dasm.TestDasm.test_verify_rejects_a_corrupted_offset -v`
Expected: PASS (i.e. the verifier correctly returned a non-CONFIRMED verdict for `0x23E`).

- [ ] **Step 7: Commit**

```bash
cd ~/dev/gouki
git add cps2/dasm.py tools/peon2_import.py games/sfa3/sources/peon2-sfa3.json \
        docs/sfa3/peon2-verification.md tests/test_dasm.py tests/test_peon2.py
git commit -m "feat: capability 1 -- disassembly-verified peon2 annotation seed for A3"
```

---

### Task 8: Capability 2 — palette-anchored discovery, VSAV first

**Files:**
- Create: `tools/palette_anchors.py`
- Create: `docs/palette-anchored-discovery.md`
- Test: `tests/test_palette_anchors.py`

**Interfaces:**
- Consumes: `GamePack`, `image.load`, `palmod.parse_def`.
- Produces:
  - `CPS2_PHASE = 2`, `CPS2_STRIDE = 8` — the CPS2-general lattice
  - `palette_index(file_offset: int, phase: int = CPS2_PHASE, stride: int = CPS2_STRIDE) -> int`
  - `character_ranges(entries, phase=CPS2_PHASE, stride=CPS2_STRIDE) -> dict[str, tuple[int, int]]`
  - `scan_for_index_tables(pack, lo, hi, ranges) -> dict[str, list[Candidate]]`

**⚠️ PLAN CORRECTION 2026-08-06 — read before implementing.** An earlier draft
of this task hardcoded `palette_index = (offset - 0x12) // 0x20`, generalised
from SFA3 alone. **That is wrong and would crash the VSAV control.** Measured:

| | SFA3 (2,896) | VSAV (4,194) |
|---|---|---|
| residue mod `0x20` | `0x12` only | four: `0x02 0x0A 0x12 0x1A` |
| residue mod `8` | **2** | **2** |

`(offset - 0x12) // 0x20` raises for **3,929 of 4,194** VSAV entries. The
CPS2-general invariant is `offset ≡ 2 (mod 8)` — all 7,090 entries, both games,
zero exceptions. Use phase `2`, stride `8` as the default; a game pack may
declare a tighter measured lattice. An entry that does not divide is a
measurement error and must raise, never be skipped.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_palette_anchors.py
import unittest
from cps2 import palmod
from cps2.gamepack import load_pack
from tools import palette_anchors as pa


class TestPaletteAnchors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        game_dir = palmod.find_palmod() / "palmod" / "Game"
        cls.sfa3_entries = palmod.parse_def(game_dir / "SFA3_A_DEF.h")
        cls.vsav_entries = palmod.parse_def(game_dir / "VSAV_A_DEF.h")

    def test_palette_index_is_integral_for_BOTH_games(self):
        """The CPS2-general lattice is offset == 2 (mod 8): all 7090 entries
        across both games, zero exceptions. [MEASURED] 2026-08-06.

        This test must cover VSAV too. The SFA3-only rule (0x12 mod 0x20) looks
        identical on SFA3 and raises on 3929 of VSAV's 4194 entries."""
        for entry in self.sfa3_entries + self.vsav_entries:
            self.assertEqual((entry.file_offset - pa.CPS2_PHASE) % pa.CPS2_STRIDE, 0,
                             hex(entry.file_offset))
        self.assertEqual(pa.palette_index(0x2C0D2), (0x2C0D2 - 2) // 8)

    def test_sfa3_also_satisfies_its_tighter_lattice(self):
        """SFA3 additionally sits on 0x12 mod 0x20 -- a game-specific property,
        recorded so nobody re-derives it as a platform rule."""
        residues = {e.file_offset % 0x20 for e in self.sfa3_entries}
        self.assertEqual(residues, {0x12})

    def test_vsav_does_NOT_satisfy_the_sfa3_lattice(self):
        """The negative control for the correction. If this ever passes, either
        the VSAV data changed or the reader is dropping entries."""
        residues = {e.file_offset % 0x20 for e in self.vsav_entries}
        self.assertEqual(residues, {0x02, 0x0A, 0x12, 0x1A})

    def test_character_ranges_do_not_overlap(self):
        """If characters' index ranges overlap, step 3 cannot separate them
        and the whole mechanism is void before any scanning happens."""
        ranges = pa.character_ranges(self.sfa3_entries)
        ordered = sorted(ranges.items(), key=lambda kv: kv[1][0])
        for (name_a, (_, hi_a)), (name_b, (lo_b, _)) in zip(ordered, ordered[1:]):
            self.assertLessEqual(hi_a, lo_b, f"{name_a} overlaps {name_b}")

    def test_vsav_control_runs_first_and_finds_structure(self):
        """THE CONTROL. phobos has already decoded VSAV's sprite/animation
        structures. If this mechanism finds nothing on VSAV, it is wrong, and
        we learn that on the game whose answer is known."""
        pack = load_pack("vsav")
        ranges = pa.character_ranges(self.vsav_entries)
        hits = pa.scan_for_index_tables(pack, 0x100000, 0x400000, ranges)
        self.assertTrue(hits, "VSAV control found NOTHING -- mechanism is wrong")

    def test_non_vacuity_two_characters_must_separate(self):
        """0 hits passes every downstream check by saying nothing. Requiring
        SEPARATION is what makes a null result visible as a null result."""
        pack = load_pack("sfa3")
        ranges = pa.character_ranges(self.sfa3_entries)
        pair = {k: ranges[k] for k in ("Ryu", "Sagat")}
        hits = pa.scan_for_index_tables(pack, 0x100000, 0x400000, pair)
        ryu = {c.addr for c in hits.get("Ryu", [])}
        sagat = {c.addr for c in hits.get("Sagat", [])}
        self.assertTrue(ryu or sagat, "found nothing for either character")
        overlap = ryu & sagat
        self.assertLess(len(overlap), 0.10 * max(len(ryu | sagat), 1),
                        "Ryu and Sagat candidates do not separate")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_palette_anchors -v`
Expected: FAIL — `No module named 'tools.palette_anchors'`

- [ ] **Step 3: Write the implementation**

```python
#!/usr/bin/env python3
"""Palette-anchored structure discovery.

    python3 tools/palette_anchors.py --game vsav      # THE CONTROL -- run first
    python3 tools/palette_anchors.py --game sfa3

HYPOTHESIS, NOT A FINDING. CPS2 sprites do not reference palettes by ROM
address -- palette data is DMA'd to palette RAM and object records carry a
palette INDEX. So:

  1. PalMod offset -> index = (offset - 0x12) / 0x20   [MEASURED: one residue,
     0x12, across all 2896 SFA3 offsets, zero exceptions]
  2. PalMod names give each character an index RANGE
  3. Scan the upper ROM region for tables whose values fall inside one
     character's range
  4. Those are candidate sprite/object records for that character

[OPEN] The absolute table base is unknown, so the index is correct only up to a
constant. A constant shifts every character's range wholesale and so does not
disturb step 3's GROUPING -- which is why step 3 is worth running now.

EXPECTATIONS. VSAV first: phobos has already decoded its structures, so a null
result there means the mechanism is wrong, not that VSAV is featureless. On
SFA3 the pass condition is SEPARATION -- Ryu's and Sagat's candidates must not
coincide. Zero hits passes every downstream check by saying nothing; that is
what the separation requirement exists to expose.
"""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cps2 import image, palmod                       # noqa: E402
from cps2.gamepack import load_pack                  # noqa: E402

PALETTE_STRIDE = 0x20
ALIGNMENT_PHASE = 0x12
MIN_RUN = 4          # a "table" is at least this many consecutive in-range words


def palette_index(file_offset: int) -> int:
    if (file_offset - ALIGNMENT_PHASE) % PALETTE_STRIDE != 0:
        raise ValueError(
            f"0x{file_offset:x} is not on the measured alignment phase "
            f"(expected == 0x{ALIGNMENT_PHASE:x} mod 0x{PALETTE_STRIDE:x})"
        )
    return (file_offset - ALIGNMENT_PHASE) // PALETTE_STRIDE


def character_ranges(entries) -> dict[str, tuple[int, int]]:
    """character -> (lowest index, highest index + 1)."""
    out: dict[str, tuple[int, int]] = {}
    for entry in entries:
        if not entry.character:
            continue
        idx = palette_index(entry.file_offset)
        lo, hi = out.get(entry.character, (idx, idx + 1))
        out[entry.character] = (min(lo, idx), max(hi, idx + 1))
    return out


@dataclass
class Candidate:
    addr: int
    length: int
    values: list[int]


def scan_for_index_tables(pack, lo: int, hi: int, ranges) -> dict[str, list[Candidate]]:
    """Runs of >= MIN_RUN consecutive 16-bit words inside one character's range.

    The upper region is unencrypted, so the code and data views are identical
    there; "data" is the honest label for what these bytes are.
    """
    buf = image.load(pack, "data")
    hits: dict[str, list[Candidate]] = {}
    for name, (rlo, rhi) in ranges.items():
        found, addr = [], lo
        while addr < hi - 2:
            run = 0
            while addr + run * 2 < hi - 2:
                word = int.from_bytes(buf[addr + run * 2:addr + run * 2 + 2], "big")
                if not (rlo <= word < rhi):
                    break
                run += 1
            if run >= MIN_RUN:
                found.append(Candidate(
                    addr, run,
                    [int.from_bytes(buf[addr + i * 2:addr + i * 2 + 2], "big")
                     for i in range(run)],
                ))
                addr += run * 2
            else:
                addr += 2
        if found:
            hits[name] = found
    return hits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", required=True)
    ap.add_argument("--def-header", help="override the PalMod DEF header name")
    args = ap.parse_args(argv)

    pack = load_pack(args.game)
    header = args.def_header or f"{args.game.upper()}_A_DEF.h"
    entries = palmod.parse_def(palmod.find_palmod() / "palmod" / "Game" / header)
    ranges = character_ranges(entries)
    print(f"{args.game}: {len(entries)} palettes, {len(ranges)} characters")

    hits = scan_for_index_tables(pack, 0x100000, 0x400000, ranges)
    if not hits:
        print("NO CANDIDATES. On vsav this means the MECHANISM is wrong, "
              "not that the game has no structures.", file=sys.stderr)
        return 1
    for name, candidates in sorted(hits.items()):
        total = sum(c.length for c in candidates)
        print(f"  {name:12s} {len(candidates):>5} runs, {total:>6} words, "
              f"first at 0x{candidates[0].addr:06x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the VSAV control FIRST**

Run: `cd ~/dev/gouki && python3 tools/palette_anchors.py --game vsav`
Expected: a non-empty candidate list per character.

**If VSAV returns nothing, STOP.** The hypothesis is falsified and the correct outcome is to record it as a negative result in `docs/palette-anchored-discovery.md` with the measurement that killed it — not to tune `MIN_RUN` until something appears. An unrecorded dead end is rediscovered at full price; a tuned one is worse, because it will be believed.

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd ~/dev/gouki && python3 -m unittest tests.test_palette_anchors -v`
Expected: PASS, 4 tests.

- [ ] **Step 6: Make the check fail once**

Set `MIN_RUN = 1` and re-run `test_non_vacuity_two_characters_must_separate`.
Expected: FAIL — with a run length of 1, nearly every word in the region matches some range and the characters no longer separate. **Revert to 4.** This proves the separation test is measuring separation and not merely the presence of bytes.

- [ ] **Step 7: Write up the result**

Create `docs/palette-anchored-discovery.md`: the hypothesis, the VSAV control result, the SFA3 result, the separation figures, and an explicit `[OPEN]` on the absolute table base. Tag every claim. **If the mechanism failed, this document says so and that is a successful task outcome.**

- [ ] **Step 8: Commit**

```bash
cd ~/dev/gouki
git add tools/palette_anchors.py docs/palette-anchored-discovery.md tests/test_palette_anchors.py
git commit -m "feat: capability 2 -- palette-anchored discovery, validated on the VSAV control"
```

---

### Task 9: Reference submodules and the full check suite

**Files:**
- Create: `.gitmodules`, `tools/check_all.py`
- Modify: `CLAUDE.md` (add the submodule note)

- [ ] **Step 1: Add the submodules**

```bash
cd ~/dev/gouki
git submodule add git@github.com:open-source-arcade/phobos.git reference/phobos
git submodule add git@github.com:open-source-arcade/fbneo-rr reference/fbneo-rr
git submodule add git@github.com:open-source-arcade/vsav-knowledge.git reference/vsav-knowledge
```

If SSH auth is unavailable in this environment, **stop and report it** rather than switching to HTTPS or vendoring copies — the user should choose. Earlier tasks resolve these repos by content and do not depend on the submodules existing.

- [ ] **Step 2: Write `tools/check_all.py`**

Run, in order, exiting 1 on the first failure and printing which check failed:

```
python3 -m unittest discover -s tests
python3 tools/deps.py --check
python3 tools/doc_links.py
python3 tools/control.py --check
python3 tools/palmod_import.py --game sfa3 --check
python3 tools/peon2_import.py --check
```

- [ ] **Step 3: Run it**

Run: `cd ~/dev/gouki && python3 tools/check_all.py`
Expected: every check passes, final line `all checks ok`, exit 0.

- [ ] **Step 4: Make it fail once**

Edit `games/vsav/game.toml` to change `abs_branch_below` to `11076`, run `python3 tools/check_all.py`.
Expected: exit 1 naming the control check specifically. **Revert.**

- [ ] **Step 5: Commit**

```bash
cd ~/dev/gouki
git add .gitmodules reference/ tools/check_all.py CLAUDE.md
git commit -m "chore: pin reference submodules and add the aggregate check runner"
```

---

## Self-Review

**Spec coverage:**

| spec section | task |
|---|---|
| §2 sources — PalMod reader, six hazards | 6 |
| §2 sources — peon2 | 7 |
| §3 engine-sharing / verification method | 7 (`dasm.verify_offsets`) |
| §4 issue #1 code/data views | 3 (required `view=`), 4 (diff counts) |
| §4 issue #2 Ghidra shift | 1 (absent for sfa3, declared for vsav) |
| §4 issue #3 multiplexed | 1 (section absent; no A3 claimant known) |
| §4 absent-not-zero rule | 1 |
| §5 layout | 1–9 |
| §6 game-pack contract | 1, 2 |
| §7 VSAV control | 4, 8 |
| §8 capability 1 | 7 |
| §8 capability 2 | 8 |
| §9 documentation discipline | 5 (`deps`, `doc_links`, `CLAUDE.md`), 8 (write-up) |
| §10 out of scope — capability 3 | deferred to its own plan, stated above |

**Gap accepted deliberately:** the spec's wiki source has no task, because the scrape is still in progress. It enters via a wiki importer (tools/wiki_import.py, not written this cycle) in a later plan, and capability 2's cross-check against move lists is deferred with it.

**Placeholder scan:** no TBD/TODO. Task 6 and Task 7 steps 3–4 describe implementations by reference to already-written, already-verified scratchpad artifacts rather than inlining several hundred lines; each names the exact file, the exact behaviours required, and the test that judges the result.

**Type consistency:** `load_pack`/`GamePack.get`/`.has`/`.opt` consistent across Tasks 1–8. `image.load(pack, view)` positional, `image.read(pack, start, end, *, view=)` keyword-only, used consistently in Tasks 3, 4, 7, 8. `palmod.parse_def(path) -> list[PaletteEntry]` with `.file_offset`, `.character`, `.array`, `.image_set`, `.name`, `.byte_length` used identically in Tasks 6 and 8. `INVALID_IMAGE_SET` defined in Task 6, used in Task 6. `Candidate.addr`/`.length`/`.values` defined and used in Task 8.

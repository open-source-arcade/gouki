#!/usr/bin/env python3
"""What this checkout needs, and whether this machine has it.

    python3 tools/deps.py            # report
    python3 tools/deps.py --check    # exit 1 if a REQUIRED dep is missing

TWO CHECKS, AND THE SECOND EARNS ITS KEEP.
  1. DECLARED -> PRESENT. Everything pyproject.toml names, looked for here.
  2. PRESENT -> DECLARED. Every import in cps2/, tools/ and hacks/ audited against the
     manifest; a third-party one that is not declared FAILS. That direction
     catches drift, and it protects the stdlib-only property that lets any tool
     run on a bare clone with no venv.
  3. LAYERING. cps2/ and tools/ must not reach into hacks/ (imports or paths),
     except the files pinned in HACK_IMPORT_EXCEPTIONS.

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

AUDITED_DIRS = ("cps2", "tools", "hacks")

# LAYERING (wiki: "How the Pieces Fit -- ... Where gouki Mixes Four Jobs", section 4). The ROM hacks
# (hacks/) may use gouki's archival layers (cps2/, tools/, games/); those layers must not reach back
# into hacks/ -- neither by import nor by a path into it. These files still do, because they serve both
# jobs today; each is PINNED here with its reason, and a pin that is no longer needed also fails, so
# the list can only shrink deliberately. Removing an entry is migration step 3 for that tool.
ARCHIVAL_DIRS = ("cps2", "tools")
HACK_IMPORT_EXCEPTIONS = {
    "tools/attempt-table.py": "--port mode reads a vsavjx config; --stock reads the vsavj engine map kept in hacks/",
    "tools/char-id-tables.py": "--port mode reads and writes a vsavjx config",
    "tools/command-normals.py": "--port mode reads a vsavjx config",
    "tools/id_table_audit.py": "audits vsavjx configs (the hack's build gate) as well as surveying vsavj",
    "tools/gen-annotations.py": "extracts vsavj labels from vsavjx configs -- the backwards flow, migration step 2",
    "tools/check_all.py": "runs the vsavjx merged build's static overwrites check (hacks/vsavjx/tools/overwrites-check.py), "
                           "Pyron's ROM-assumption check (verify_pyron.py) and the ported characters' animation export "
                           "check (port_anim_export.py) as gates",
    "tools/vsav_normal_variants.py": "reads the vsavj engine map's family-table bases (hacks/vsavjx/ports/_engine-vsavj.json) "
                                     "as data; no hack code imported",
    "tools/set_map.py": "the per-ROM-set address map has a column per deployed hack build (vsavjx, vsavjxae15); "
                        "it reads their expected-roms manifests and write ledgers as data (no hack code imported)",
    "cps2/db/typed/ports.py": "the fact database indexes EVERY tracked file; its port_* tables are typed views of the "
                              "hack's committed configs and data tables, read as data (no hack code imported)",
}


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
                    # A SIBLING module (tools/port_config.py imported from tools/build-port.py via the
                    # sys.path insert those tools do) is first-party too -- but only a file that actually
                    # sits beside the importer, so a real third-party name is still caught.
                    sibling = (path.parent / f"{root}.py").exists() or (path.parent / root / "__init__.py").exists()
                    own_tool = root in _module_names(repo_root() / "tools") | _hack_module_names()
                    if root and root not in _stdlib_names() and root not in first_party and not sibling and not own_tool:
                        problems.append(f"{path}: UNDECLARED third-party import {root!r}")
    return sorted(set(problems))


def _module_names(directory: Path) -> set[str]:
    return {p.stem for p in directory.glob("*.py")}


def _hack_module_names() -> set[str]:
    return {p.stem for p in (repo_root() / "hacks").glob("*/tools/*.py")}


def _reaches_into_hacks(path: Path) -> list[str]:
    """Imports of a hack module, and string literals naming a path into hacks/ (docstrings excluded:
    a usage line is not a dependency)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    hack_mods = _hack_module_names() - _module_names(path.parent)
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            hits += [f"imports {a.name}" for a in node.names if a.name.split(".")[0] in hack_mods]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in hack_mods:
            hits.append(f"imports {node.module}")
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
              and (node.value == "hacks" or node.value.startswith("hacks/"))):
            hits.append(f"names path {node.value!r}")
    return hits


def layer_violations() -> list[str]:
    """Archival code (cps2/, tools/) reaching into hacks/, minus the pinned exceptions -- and any pin
    that no longer reaches in (so the exception list cannot silently outlive its reason)."""
    problems, root = [], repo_root()
    for directory in ARCHIVAL_DIRS:
        for path in sorted((root / directory).rglob("*.py")):
            if path.resolve() == Path(__file__).resolve():
                continue   # this checker names hacks/ in order to police it
            rel = path.relative_to(root).as_posix()
            hits = _reaches_into_hacks(path)
            if hits and rel not in HACK_IMPORT_EXCEPTIONS:
                problems.append(f"{rel}: LAYER -- archival code reaches into hacks/ ({'; '.join(sorted(set(hits)))})")
            elif not hits and rel in HACK_IMPORT_EXCEPTIONS:
                problems.append(f"{rel}: pinned in HACK_IMPORT_EXCEPTIONS but no longer reaches into hacks/ -- remove the pin")
    for rel in HACK_IMPORT_EXCEPTIONS:
        if not (root / rel).exists():
            problems.append(f"{rel}: pinned in HACK_IMPORT_EXCEPTIONS but the file is gone -- remove the pin")
    return problems


def check(strict: bool = False) -> list[str]:
    problems = list(undeclared_third_party_imports()) + layer_violations()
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

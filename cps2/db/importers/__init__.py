"""Importer registry: one small module per SOURCE KIND, registered with @importer(name).

An importer declares which tracked files it CLAIMS (a predicate on the path) and what it does with them
(`run(ctx, paths)`, writing layer-1 rows). Adding a data source = adding one module here; nothing else changes.

THE CLAIM IS THE POINT. Every tracked file must be claimed by at least one importer, or the database check fails
(cps2/db/roundtrip.py): a new kind of data file that nobody parses is reported, not silently stored as bytes and
forgotten. Code and binary assets are claimed explicitly by the `raw-only` importer (they still land in layer 0,
byte for byte) -- by an explicit list of kinds, so an unexpected extension is still caught.
"""
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass
from typing import Callable

_REGISTRY: dict[str, "Importer"] = {}


@dataclass
class Importer:
    name: str
    claims: Callable[[str, str], bool]          # (path, git mode) -> claimed?
    run: Callable                                # (ctx, paths) -> None
    order: int


def importer(name: str, claims: Callable[[str, str], bool], order: int = 50):
    """register `fn(ctx, paths)` as the importer `name`, claiming the paths `claims(path, mode)` accepts."""
    def deco(fn):
        if name in _REGISTRY:
            raise ValueError("importer %r registered twice" % name)
        _REGISTRY[name] = Importer(name, claims, fn, order)
        return fn
    return deco


def _discover() -> None:
    for mod in pkgutil.iter_modules(__path__):
        importlib.import_module(__name__ + "." + mod.name)


def ordered() -> list[Importer]:
    _discover()
    return sorted(_REGISTRY.values(), key=lambda i: (i.order, i.name))


def assign(entries: list[tuple[str, str, str]]) -> dict[str, list[str]]:
    """path -> the names of every importer that claims it (possibly empty: the check reports those)."""
    imps = ordered()
    return {p: [i.name for i in imps if i.claims(p, mode)] for mode, _sha, p in entries}

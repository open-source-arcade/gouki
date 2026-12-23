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

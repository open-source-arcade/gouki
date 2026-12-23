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

# Canonical view names follow the hardware / annotation convention: a
# PC-relative (instruction) fetch sees the decrypted OPCODE image, an
# address-register fetch sees the raw DATA image. `code` is kept as a
# backward-compatible alias for `opcode` so the many existing call sites that
# pass view="code" keep working while the toolchain converges on one word.
VIEWS = ("opcode", "data")
_VIEW_ALIASES = {"code": "opcode"}


class ViewRequired(ValueError):
    """`view` was absent or not one of VIEWS (nor a recognised alias)."""


def normalize_view(view: str) -> str:
    """Return the canonical view name, accepting the `code`->`opcode` alias.

    Raises ViewRequired for anything that is neither a canonical view nor a
    known alias. This is the single place the view vocabulary is enforced."""
    v = _VIEW_ALIASES.get(view, view)
    if v not in VIEWS:
        raise ViewRequired(
            f"view must be one of {VIEWS} ('code' accepted as an alias for "
            f"'opcode'), got {view!r}")
    return v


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
    """Produce both views. `-d` decrypts, `-c` concatenates without decrypting.

    mbdcps2's `-d` mode ignores the directory component of `-o` and always
    writes `basename(-o)` into its own current working directory (verified
    against the installed binary; `-c` mode is unaffected). Work around this
    by running with cwd set to the destination directory and passing `-o` as
    a bare filename, which is correct for both flags.
    """
    code_path, data_path = paths(pack)
    if not force and code_path.exists() and data_path.exists():
        return code_path, data_path
    exe, zip_path, set_name = _mbdcps2(), str(rom_zip(pack)), pack.get("rom.set")
    for flag, out in (("-d", code_path), ("-c", data_path)):
        subprocess.run([exe, flag, "-z", zip_path, "-n", set_name, "-o", out.name],
                       check=True, capture_output=True, cwd=out.parent)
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
    view = normalize_view(view)
    key = (pack.id, view)
    if key not in _CACHE:
        build(pack)
        code_path, data_path = paths(pack)
        _CACHE[key] = (code_path if view == "opcode" else data_path).read_bytes()
    return _CACHE[key]


def read(pack: GamePack, start: int, end: int, *, view: str) -> bytes:
    """Bytes in [start, end). `view` is keyword-only and required."""
    return load(pack, view)[start:end]

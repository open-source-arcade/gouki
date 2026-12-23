"""CPS2 sprite-tile pixel decode: raw GFX ROM files -> palette-index nibbles.

Ported from mbdcps2 (Go, `utils/img-utils.go` `parsePixelNibbles` and
`cps2rom/rom.go` `InterleaveGraphics`), not shelled out to, because
mbdcps2's own BMP writer (`placePixels`/`packPixelData`) carries a known,
unresolved orientation bug (`// TODO: needs work; tiles are backwards` in
its own source) that this module does not want to inherit. The bit-level
permutation in `parsePixelNibbles` itself has no such caveat and is ported
verbatim; `interleave_graphics` below is the simple byte-interleave
`cps2rom.InterleaveGraphics` performs, expressed with slice assignment
instead of a per-byte Go loop.

VALIDATION. `pixel_nibbles_selfcheck()` decodes VSAV's GFX ROMs with this
exact code and compares the result, tile-for-tile, against
`reference/phobos/docs/vsav-sprites.html`'s embedded `ROM_ATLAS` -- pixel
data phobos's own (already-published, already-correct) sprite viewer
renders. This is this repo's VSAV-control rule (CLAUDE.md #3) applied to
graphics decode specifically:

    python3 -c "from cps2 import gfx; print(gfx.pixel_nibbles_selfcheck())"

Two facts this module depends on, both established empirically by that
selfcheck (see docs/sfa3/sprite-viewer.md):

  - a decoded pixel's on-screen colour INDEX is `raw_nibble ^ 0xF`, 0
    transparent (phobos's own documented convention, confirmed bit-exact
    here against 3 independent VSAV tiles from three different animations);
    CAUTION [OBSERVED 2026-10-04]: that index is NOT the ROM palette word
    drawn. On VSAV (as on SFA3, cps2/anim.py rom_palette_hex) a pixel of
    index v is drawn in ROM word (16 - v) % 16: word 0 is the line's header
    and never drawn, word 1 the outline. Shown by rendering every character's
    standing frame (games/vsav/representative-sprites.json). The atlas
    comparison above checks decoding, not colour;
  - tile N's 256 pixels sit at `pixel_nibbles[N*256 : N*256+256]`,
    already in row-major order -- no further rearranging needed.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from cps2.gamepack import GamePack, repo_root
from cps2.roms import find_rom_repo, find_roms_json


def _region(set_name: str) -> dict:
    with find_roms_json().open() as fh:
        data = json.load(fh)
    if set_name not in data:
        raise KeyError(f"roms.json has no ROM set named {set_name!r}")
    if "gfx" not in data[set_name]:
        raise KeyError(f"roms.json set {set_name!r} has no 'gfx' region")
    return data[set_name]["gfx"]


def gfx_region(pack: GamePack) -> dict:
    return _region(pack.get("rom.set"))


def interleave_graphics(zip_path: Path, region: dict) -> bytes:
    """Byte-interleave every 'load' operation's file into one buffer.

    Port of `cps2rom.InterleaveGraphics`: for each operation, walk its
    source file `groupSize` bytes at a time, writing them at increasing
    strides of `groupSize + skip` starting at `operation.offset`. Expressed
    here as `groupSize` disjoint slice assignments (one per byte-lane)
    instead of Go's per-byte loop -- same result, no Python-level loop over
    32M individual bytes.
    """
    out = bytearray(region["size"])
    with zipfile.ZipFile(zip_path) as zf:
        present = {i.filename for i in zf.infolist()}
        for op in region["operations"]:
            fn = op["filename"]
            if fn not in present:
                raise FileNotFoundError(f"{fn} not found in {zip_path}")
            data = zf.read(fn)
            gs, skip, length, offset = op["groupSize"], op["skip"], op["length"], op["offset"]
            period = gs + skip
            n = length // gs
            for g in range(gs):
                out[offset + g: offset + g + n * period: period] = data[g: g + n * gs: gs]
    return bytes(out)


def parse_pixel_nibbles(decoded: bytes) -> bytearray:
    """Direct byte-for-byte port of mbdcps2's `utils.parsePixelNibbles` (Go).

    `decoded[b]`'s 8 bits (bit `low3`, LSB=0) each land at
    `pixel_nibbles[X(b) + (low3^7)]`, bit position `B(b)` -- i.e. every
    source byte's bits unpack MSB-first into 8 CONSECUTIVE output bytes, all
    at the same bit position within their byte (one of 4 CPS2 bitplanes).
    `X`/`B` are reconstructed from Go's `j`/`k` address-permutation formula,
    kept in closed form (not derived by this comment -- see
    docs/sfa3/sprite-viewer.md for the derivation) only as a documented
    byte value skip (`if not byte_val: continue`), everything else is the
    original per-bit formula, unmodified, to stay a faithful port.
    """
    n = len(decoded)
    pixel_nibbles = bytearray(n * 2)
    for b in range(n):
        byte_val = decoded[b]
        if not byte_val:
            continue
        j_pre = (b & 0xffe00007) | ((b & 0x1ffff0) >> 1) | ((b & 8) << 17)
        j = j_pre << 3
        base = ((j & 0x18) >> 3) | ((j & ~0x1f) << 1)
        for low3 in range(8):
            if not (byte_val >> low3) & 1:
                continue
            k = (((low3 ^ 7) & 7) << 3) | base
            pixel_nibbles[k >> 3] |= 1 << (k & 7)
    return pixel_nibbles


def cache_path(game_id: str) -> Path:
    d = repo_root() / ".cache" / game_id
    d.mkdir(parents=True, exist_ok=True)
    return d / "gfx-pixel-nibbles.bin"


def build_pixel_nibbles(game_id: str, zip_path: Path, set_name: str, force: bool = False) -> bytes:
    """Decode (or load from cache) the full palette-index nibble array for
    one ROM's GFX region -- one byte per pixel, value 0-15, `raw ^ 0xF`
    already applied, 0 = transparent. ~262,144 tiles for a 32MB region."""
    path = cache_path(game_id)
    if not force and path.exists():
        return path.read_bytes()
    region = _region(set_name)
    decoded = interleave_graphics(zip_path, region)
    raw = parse_pixel_nibbles(decoded)
    out = bytes(v ^ 0xF for v in raw)
    path.write_bytes(out)
    return out


def pixel_nibbles_for(pack, force: bool = False) -> bytes:
    """the decoded GFX for a game, from the pack's [gfx] section (zip + set of the romset that carries the GFX ROMs,
    which need not be [rom].zip -- VSAV's is MAINCPU-only). A pack without [gfx] raises (pack.get), never guesses."""
    return build_pixel_nibbles(pack.id, find_rom_repo() / pack.get("gfx.zip"), pack.get("gfx.set"), force)


def tile_pixels(pixel_nibbles: bytes, abs_tile: int) -> bytes:
    """256 palette-index bytes (0-15, 0=transparent), row-major, for one
    16x16 tile. `abs_tile` is the full graphics-bank-plus-tile-field index
    (`page | tile`, see docs/sfa3/animation-records.md section 9)."""
    off = abs_tile * 256
    return pixel_nibbles[off: off + 256]


# ---------------------------------------------------------------------------
# VSAV control
# ---------------------------------------------------------------------------
# games/vsav/game.toml's rom.zip is vsavj.zip, which is MAINCPU-ONLY (no GFX
# ROMs) -- CLAUDE.md's "trusting a cached artifact" entry records this
# exact wall. The full romset lives under the plain "vsav" name in mbdcps2's
# own roms.json, and as a same-named zip alongside vsavj.zip in the ROM
# repo. Both are addressed directly here, not through games/vsav/game.toml,
# because that pack deliberately does NOT declare a GFX-capable zip.
_VSAV_GFX_ZIP = "vsav.zip"
_VSAV_GFX_SET = "vsav"


def pixel_nibbles_selfcheck() -> dict:
    """Decode VSAV's GFX ROMs with this module and compare, tile for tile,
    against the known-good pixel data already published in
    reference/phobos/docs/vsav-sprites.html's embedded ROM_ATLAS.

    Returns {"ok": bool, "checked": [...], "detail": str}. `checked` lists
    one entry per (piece tile, animation) sampled, each a dict with the abs
    tile number, the atlas slot it came from, and whether the 256 bytes
    matched byte-for-byte.
    """
    from cps2 import png  # local import: only this selfcheck needs a PNG decoder

    html_path = repo_root() / "reference" / "phobos" / "docs" / "vsav-sprites.html"
    atlas_b64, delta_csv, rom_page = png.extract_vsav_atlas(html_path)
    atlas_png = png.decode_base64_png(atlas_b64)
    w, h, _pal, idx = png.load_png_indexed4(atlas_png)
    per_row = 64

    cum, t = [], 0
    for d in delta_csv:
        t += d
        cum.append(t)
    slot_of = {abs_tile: i for i, abs_tile in enumerate(cum)}

    # Three real piece tiles from three different DE_idle-cluster frames in
    # ANIMS (reference/phobos/docs/vsav-sprites.html lines ~286-288),
    # picked because their atlas slots are non-blank (see
    # docs/sfa3/sprite-viewer.md for how these were chosen).
    sample_tile_fields = [14026, 14030, 14089]

    zip_path = find_rom_repo() / _VSAV_GFX_ZIP
    pixel_nibbles_raw = build_pixel_nibbles("vsav-gfx-control", zip_path, _VSAV_GFX_SET)

    checked = []
    ok = True
    for tf in sample_tile_fields:
        abs_tile = rom_page + tf
        slot = slot_of.get(abs_tile)
        entry = {"tile_field": tf, "abs_tile": abs_tile, "slot": slot}
        if slot is None:
            entry["match"] = False
            entry["reason"] = "tile not present in ROM_ATLAS/ROM_DELTA"
            ok = False
            checked.append(entry)
            continue
        sx, sy = slot % per_row, slot // per_row
        ground_truth = bytes(
            idx[(sy * 16 + yy) * w + sx * 16 + xx] for yy in range(16) for xx in range(16)
        )
        mine = tile_pixels(pixel_nibbles_raw, abs_tile)
        match = mine == ground_truth
        entry["match"] = match
        ok = ok and match
        checked.append(entry)

    return {"ok": ok, "checked": checked}


if __name__ == "__main__":
    import sys
    result = pixel_nibbles_selfcheck()
    for c in result["checked"]:
        print(f"  tile_field=0x{c['tile_field']:04X} abs=0x{c['abs_tile']:06X} "
              f"slot={c.get('slot')} match={c.get('match')} {c.get('reason', '')}")
    print("SELFCHECK", "PASS" if result["ok"] else "FAIL")
    sys.exit(0 if result["ok"] else 1)

"""Minimal indexed-4bpp PNG codec, stdlib only (`zlib` for DEFLATE).

The DECODER exists for one purpose: reading the pixel data already published
in `reference/phobos/docs/vsav-sprites.html`'s embedded `ROM_ATLAS`, so
`cps2.gfx`'s VSAV selfcheck can compare this repo's own GFX decode against it
byte-for-byte. Not a general PNG library -- only the one encoding
`vsav-sprites.html` actually uses (bit depth 4, colour type 3/indexed, no
interlace) is supported, and anything else raises.

The ENCODER writes that same one encoding, and exists because it is how the
tile atlas gets into a wiki. Measured on the real 12,539-tile SFA3 atlas:
base64-of-packed-nibbles (the previous format) is 2,139,992 bytes; this is
763,632 -- **2.80x smaller** -- because zlib compresses sprite data and
base64 does not.

WHY A PNG AND NOT A RAW DEFLATE BLOB. Raw deflate measures 5% smaller still,
but needs async `DecompressionStream` and cannot be looked at. A PNG is a
native TiddlyWiki image tiddler, is decodable by `&lt;img&gt;` + canvas with no
library, and -- decisively -- is the format the decoder above ALREADY reads,
so encoder and decoder check each other and `gfx.pixel_nibbles_selfcheck()`
already proves the round-trip against phobos.

WHY IT MUST BE A `data:` URI, NOT AN EXTERNAL FILE. A `file://` page that
draws an external image into a canvas TAINTS it, and `getImageData` then
throws -- so the indices could be displayed but never read back. `data:` URIs
are same-origin. (TiddlyWiki's `_canonical_uri` is likewise images-only on
`file://`: external text goes through XHR, which browsers block.)
"""
from __future__ import annotations

import base64
import re
import struct
import zlib
from pathlib import Path

_ATLAS_RE = re.compile(r"const ROM_ATLAS\s*=\s*\"data:image/png;base64,([A-Za-z0-9+/=]+)\"")
_DELTA_RE = re.compile(r'const ROM_DELTA\s*=\s*"([0-9,]+)"')
_PAGE_RE = re.compile(r"const ROM_PAGE\s*=\s*(0x[0-9A-Fa-f]+|\d+)")


def extract_vsav_atlas(html_path: Path) -> tuple[str, list[int], int]:
    """(base64 PNG string, ROM_DELTA as a list of ints, ROM_PAGE) from
    vsav-sprites.html, read directly out of the page's own `<script>` --
    the page IS the source of truth this repo cross-checks against."""
    text = html_path.read_text(encoding="utf-8")
    atlas_m = _ATLAS_RE.search(text)
    delta_m = _DELTA_RE.search(text)
    page_m = _PAGE_RE.search(text)
    if not (atlas_m and delta_m and page_m):
        raise ValueError(f"{html_path}: could not find ROM_ATLAS/ROM_DELTA/ROM_PAGE")
    delta = [int(x) for x in delta_m.group(1).split(",")]
    page = int(page_m.group(1), 0)
    return atlas_m.group(1), delta, page


def decode_base64_png(b64: str) -> bytes:
    return base64.b64decode(b64)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def load_png_indexed4(data: bytes):
    """(width, height, palette[(r,g,b), ...], indices) for a bit-depth-4,
    colour-type-3 (indexed), non-interlaced PNG. Raises on anything else."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG (bad signature)")
    off = 8
    idat = b""
    w = h = bitdepth = colortype = None
    palette = None
    while off < len(data):
        length = struct.unpack(">I", data[off:off + 4])[0]
        ctype = data[off + 4:off + 8].decode("ascii", "replace")
        chunk = data[off + 8:off + 8 + length]
        if ctype == "IHDR":
            w, h, bitdepth, colortype, comp, filt, interlace = struct.unpack(">IIBBBBB", chunk)
            if not (bitdepth == 4 and colortype == 3 and interlace == 0):
                raise ValueError(
                    f"unsupported PNG encoding: bitdepth={bitdepth} colortype={colortype} "
                    f"interlace={interlace} (only bitdepth=4 colortype=3 interlace=0 is implemented)"
                )
        elif ctype == "PLTE":
            palette = [tuple(chunk[i:i + 3]) for i in range(0, len(chunk), 3)]
        elif ctype == "IDAT":
            idat += chunk
        elif ctype == "IEND":
            break
        off += 8 + length + 4
    if w is None:
        raise ValueError("no IHDR chunk found")

    raw = zlib.decompress(idat)
    bpp = 1  # bytes-per-pixel unit for filtering: 1 channel, <8 bits -> 1
    stride = (w * 4 + 7) // 8
    out = bytearray(h * stride)
    pos = 0
    prev = bytearray(stride)
    for y in range(h):
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if ftype == 0:
            pass
        elif ftype == 1:  # Sub
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + a) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                line[i] = (line[i] + ((a + b) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(a, b, c)) & 0xFF
        else:
            raise ValueError(f"unsupported PNG filter type {ftype}")
        out[y * stride:(y + 1) * stride] = line
        prev = line

    idx = bytearray(w * h)
    for y in range(h):
        row_off = y * stride
        for x in range(w):
            byte = out[row_off + (x >> 1)]
            idx[y * w + x] = (byte >> 4) if (x & 1) == 0 else (byte & 0xF)
    return w, h, palette, idx


# ---------------------------------------------------------------------------
# encoder -- the exact mirror of load_png_indexed4 above
# ---------------------------------------------------------------------------

def gray17_palette() -> list[tuple[int, int, int]]:
    """The 16-entry palette every gouki atlas uses: index `i` -> `(17i,17i,17i)`.

    17 is not decoration. Canvas readback returns 8-bit RGBA, so recovering
    the index means dividing back down, and the levels must be far enough
    apart that no colour-management or rounding wobble can move a sample onto
    a neighbouring level. 17 spreads 16 levels across the full 0-255 range
    (0, 17, 34 ... 255), the widest possible spacing, and `round(v / 17)` is
    then exact. Writing `i << 4` instead would cap at 240 and leave 255
    unreachable, which is fine, but 17 also makes the atlas legible as a
    picture -- a debugging property worth keeping."""
    return [(i * 17, i * 17, i * 17) for i in range(16)]


def encode_png_rgb(width: int, height: int, rgb: bytes) -> bytes:
    """A bit-depth-8, colour-type-2 (truecolour), non-interlaced PNG.

    `rgb` is three bytes per pixel (R, G, B), row-major. Used when a single
    16-entry palette cannot describe the image -- e.g. a stage plane whose
    tiles each pick their own palette line. Every row is filter type 0 and no
    colour-management chunk is emitted, for the same reasons as the indexed
    encoder above: the samples must arrive exactly as written."""
    if width <= 0 or height <= 0:
        raise ValueError(f"bad dimensions {width}x{height}")
    if len(rgb) != width * height * 3:
        raise ValueError(f"rgb has {len(rgb)} bytes, expected {width * height * 3}")
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)                                   # filter type 0 (None)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def encode_png_indexed4(width: int, height: int, indices: bytes,
                        palette: list[tuple[int, int, int]] | None = None) -> bytes:
    """A bit-depth-4, colour-type-3, non-interlaced PNG of `indices`.

    `indices` is one byte per pixel, row-major, values 0-15; two pixels are
    packed per byte, high nibble first -- the same packing the decoder above
    unpacks, and the same one `cps2.gfx` uses for tile nibbles.

    Every row is written with filter type 0 (None). This is deliberate:
    filtering helps photographic gradients, but this image is 4bpp indexed
    sprite data where a "delta" between adjacent palette indices is
    meaningless, and on the real atlas the filtered variants compressed no
    better while making the output depend on filter heuristics that the
    decoder would then have to be trusted to invert. Filter 0 keeps the
    encoder trivially auditable.

    NO `gAMA`, `sRGB` or `iCCP` CHUNK IS EMITTED. A colour-management chunk
    invites the browser to transform the samples on the way to the canvas,
    which would corrupt the index recovered from the red channel. Absent
    chunks mean the samples arrive as written."""
    if width <= 0 or height <= 0:
        raise ValueError(f"bad dimensions {width}x{height}")
    if len(indices) != width * height:
        raise ValueError(f"indices has {len(indices)} bytes, expected {width * height}")
    palette = palette if palette is not None else gray17_palette()
    if not 1 <= len(palette) <= 16:
        raise ValueError(f"palette has {len(palette)} entries, expected 1-16 for bit depth 4")

    stride = (width * 4 + 7) // 8
    raw = bytearray()
    for y in range(height):
        raw.append(0)                                   # filter type 0 (None)
        row = indices[y * width:(y + 1) * width]
        packed = bytearray(stride)
        for x in range(width):
            value = row[x]
            if value > 15:
                raise ValueError(f"index {value} at ({x},{y}) exceeds 4 bits")
            if (x & 1) == 0:
                packed[x >> 1] |= value << 4
            else:
                packed[x >> 1] |= value
        raw += packed

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 4, 3, 0, 0, 0)
    plte = b"".join(bytes(entry) for entry in palette)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"PLTE", plte)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))

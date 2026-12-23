#!/usr/bin/env python3
"""Generate hardware-keyed vsavj annotation entries from gouki's port configs.

Sweeps hacks/vsavjx/ports/_engine-vsavj.json and hacks/vsavjx/ports/<char>.json,
pulling every leaf that is a vsavj (TARGET) 68K address together with the
nearest human label / note sibling, into a {addr: {label, comment}} fragment
ready to be merged into annotations/vsavj-hw.json by fbneo-rr's
dev-env/annotations_sync.py (a --gouki-labels source, layered like --wiki-ram).

  python3 tools/gen-annotations.py            # write games/vsav/vsavj-labels.json
  python3 tools/gen-annotations.py --check    # exit 1 if the committed copy is stale
  python3 tools/gen-annotations.py --dump     # print the entries to stdout, don't write

Why a sweep and not a hand list: the configs ARE the RE record -- every
char_table, hand_method, palette_copy, engine table and arm already carries an
address and a `why` / `note` / `what`. Extracting beats transcribing, and
--check keeps the fragment honest against the configs it came from -- the same
discipline as tools/attempt-table.py's consumers (gen-huitzil-moves.py).

RULES (deliberately conservative -- a wrong address pollutes the debugger, so
ambiguous constants are DROPPED, not guessed; eyeball the output, it is small):

  * DONOR side is skipped. Any leaf whose key contains `vsav2` or `donor`, or is
    exactly `vsav`, is a vsav2 address in the donor's space and is NOT annotated
    into the vsavj file. Only the TARGET (vsavj) side is emitted.
  * CONSTANT-valued keys are skipped by name (stride, page, colours, ... see
    CONST_KEYS). These live in the same 0x.. range as real addresses, so a range
    gate alone cannot tell them apart -- the key name does.
  * `_`-prefixed keys (build-port internals like `_arm`, `_comment`) are skipped.
  * A leaf is an address iff it parses as hex in [0x1000, 0x400000): the vsav2
    family's 68K program + data space. The 0xA00000 mirror base is above it and
    is dropped. Multi-token byte strings ("41F0 00FC") fail the parse and drop.
  * label: the nearest `method` / `what` sibling, slugged and capped, prefixed
    with the config's character name (engine entries keep an `eng_` prefix);
    else the key path. comment: the nearest `note` / `what` / `why` / `_comment`
    sibling in full; else the key path. Colliding addresses merge comments.
"""
import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTS = os.path.join(REPO, "hacks", "vsavjx", "ports")   # LAYER EXCEPTION: reads hack configs (tools/deps.py)
ENGINE = os.path.join(PORTS, "_engine-vsavj.json")
OUT = os.path.join(REPO, "games", "vsav", "vsavj-labels.json")
OVERLAY_OUT = os.path.join(REPO, "games", "vsav", "vsavj-overlay.gouki.json")

ADDR_LO, ADDR_HI = 0x1000, 0x400000

# numeric-valued keys that are constants, not addresses (same 0x.. range):
# gfx attribute/tile/coordinate words, strides, sizes, page/pool numbers.
CONST_KEYS = {
    "stride", "target_stride", "donor_stride", "page", "hud_page_base",
    "colours", "palettes", "min", "donor_min", "max", "size", "shift", "mask",
    "mirror", "target_slot", "donor_char_id", "tile_off", "delta", "pool",
    "level", "count", "index", "loop_target_stride",
    "attr", "tile", "x", "y", "coord_x", "coord_y",
    # target_patches {at, old, new}: `at` is the address; `old`/`new` are the operand WORDS written there
    # ("FFE3" -> "FFE6"). [MEASURED 2026-10-05] without these two, bbf9d4f's 69 per-opponent words came out as
    # 15 bogus labels at 0x00FFE3..0x00FFFF (and the committed fragment had been stale since that commit).
    "old", "new",
}
# whole sections that are porter / build bookkeeping, not RE annotations:
# relocation-block ranges, RAM object pools, ROM file lists, free-space markers.
SKIP_SUBTREE = {
    "pools", "allocators", "blocks", "mirror_data_free", "target_parts",
    "donor_files", "donor_encrypted_parts", "self_contained_parent_roms",
}
# sibling fields that carry the human label / comment. `_comment` is omitted on
# purpose: it is a file-level build note, and inheriting it buried real labels.
LABEL_FIELDS = ("method", "what")
NOTE_FIELDS = ("note", "what", "why")


def is_donor_key(k):
    """True for any leaf on the donor (vsav2) side -- never annotated into vsavj."""
    k = str(k)
    return ("vsav2" in k) or ("donor" in k) or (k == "vsav") \
        or k == "v2" or k.startswith("v2_") or k.endswith("_v2") or "_v2_" in k


def parse_addr(v):
    """Hex int in [ADDR_LO, ADDR_HI), accepting 0x-prefixed, bare hex, or int."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        n = v
    elif isinstance(v, str):
        s = v.strip()
        if not s or s.lower() == "none" or " " in s:
            return None
        try:
            n = int(s, 16) if (s.lower().startswith("0x") or re.fullmatch(r"[0-9A-Fa-f]+", s)) else None
        except ValueError:
            n = None
        if n is None:
            return None
    else:
        return None
    return n if ADDR_LO <= n < ADDR_HI else None


def slug(s, cap=48):
    s = re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")
    return s[:cap].rstrip("_")


def first_str(d, fields):
    for f in fields:
        v = d.get(f)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def make_label(key, path, local_label, note, prefix, cap=48):
    base = local_label or note or ".".join(str(p) for p in path[-2:] + [key])
    s = slug(base, cap=256)
    if prefix and not s.startswith(prefix):
        s = prefix + "_" + s
    if len(s) > cap:  # trim to the last whole word that fits, not mid-word
        s = s[:cap].rsplit("_", 1)[0]
    return s.rstrip("_") or slug(key)


def emit(out, addr, label, comment, src):
    key = "%06X" % addr
    if key in out:
        e = out[key]
        if comment and comment not in e["comment"]:
            e["comment"] += " / " + comment
        e.setdefault("_src", []).append(src)
        return
    out[key] = {"label": label, "comment": comment, "_src": [src]}


def walk(obj, path, out, prefix, inherited_note, src):
    if isinstance(obj, dict):
        note = first_str(obj, NOTE_FIELDS) or inherited_note
        local_label = first_str(obj, LABEL_FIELDS)
        for k, v in obj.items():
            if str(k).startswith("_") or is_donor_key(k) or str(k) in SKIP_SUBTREE:
                continue
            if isinstance(v, (dict, list)):
                walk(v, path + [k], out, prefix, note, src)
            elif str(k) not in CONST_KEYS:
                a = parse_addr(v)
                if a is not None:
                    emit(out, a,
                         make_label(k, path, local_label, note, prefix),
                         note or ".".join(str(p) for p in path + [k]),
                         src + ":" + ".".join(str(p) for p in path + [k]))
    elif isinstance(obj, list):
        parent = path[-1] if path else "item"
        for i, v in enumerate(obj):
            if isinstance(v, (dict, list)):
                walk(v, path + [str(i)], out, prefix, inherited_note, src)
            else:
                a = parse_addr(v)
                if a is not None and str(parent) not in CONST_KEYS:
                    emit(out, a,
                         make_label(parent, path, None, inherited_note, prefix),
                         inherited_note or ".".join(str(p) for p in path),
                         src + ":" + ".".join(str(p) for p in path + [str(i)]))


def build():
    out = {}
    # engine config first: character-independent, shared addresses
    if os.path.exists(ENGINE):
        eng = json.load(open(ENGINE))
        walk(eng, [], out, "eng", None, "_engine-vsavj.json")
    # port configs: per-character target addresses, prefixed by char name
    for fn in sorted(os.listdir(PORTS)):
        if not fn.endswith(".json") or fn.startswith("_") or ".expected-roms" in fn or fn.endswith((".writes.json", ".overwrites.json")):
            continue
        cfg = json.load(open(os.path.join(PORTS, fn)))
        name = cfg.get("name") or os.path.splitext(fn)[0]
        walk(cfg, [], out, slug(name, 12), None, fn)
    return out


def serialise(out):
    # drop the provenance helper from the committed fragment; keep it deterministic
    clean = {k: {"label": v["label"], "comment": v["comment"]}
             for k, v in sorted(out.items())}
    return json.dumps(clean, indent=2, sort_keys=False) + "\n"


def serialise_overlay(out):
    """phobos annotations-overlay.json shape: 0x-keyed, with a `source`.

    These are HARDWARE addresses, so they belong in the overlay (merged by
    rewrite_annotations_hw.py AFTER the Ghidra->hw shift), never in the
    Ghidra-keyed vsavj.json where the >0x15C000 shift would move them. No
    `verify` block yet -- `rewrite_annotations_hw.py --verify` will mark these
    NO CHECK until ROM-byte guards are added (a documented follow-up); they
    still apply and show in the debugger. No `override`: an address Ghidra
    already names is left to its upstream name (apply_overlay refuses it, by
    design), and the refusal list is the review surface.
    """
    ov = {}
    for k in sorted(out):
        e = out[k]
        srcs = e.get("_src", [])
        ov["0x" + k] = {
            "label": e["label"],
            "comment": e["comment"],
            "source": "gouki " + "; ".join(srcs[:4]),
        }
    return json.dumps(ov, indent=2, sort_keys=False) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if committed copy is stale")
    ap.add_argument("--dump", action="store_true", help="print entries (with _src) to stdout")
    ap.add_argument("--overlay", metavar="PATH", nargs="?", const=OVERLAY_OUT,
                    help="emit phobos-overlay-format entries (0x-keyed, +source) to PATH")
    a = ap.parse_args()

    out = build()
    if a.overlay:
        open(a.overlay, "w").write(serialise_overlay(out))
        print("gen-annotations: wrote %s (%d overlay entries)" % (a.overlay, len(out)))
        return 0
    if a.dump:
        for k in sorted(out):
            e = out[k]
            print("0x%s  %-40s  %s" % (k, e["label"], e["comment"][:90]))
            for s in e.get("_src", []):
                print("            <- %s" % s)
        print("\n%d entries" % len(out))
        return 0

    text = serialise(out)
    if a.check:
        if not os.path.exists(OUT):
            print("gen-annotations: STALE -- %s missing" % os.path.relpath(OUT, REPO), file=sys.stderr)
            return 1
        if open(OUT).read() != text:
            print("gen-annotations: STALE -- %s does not match the configs; re-run without --check"
                  % os.path.relpath(OUT, REPO), file=sys.stderr)
            return 1
        print("gen-annotations: OK -- %s matches the configs (%d entries)"
              % (os.path.relpath(OUT, REPO), len(out)))
        return 0

    open(OUT, "w").write(text)
    print("gen-annotations: wrote %s (%d entries)" % (os.path.relpath(OUT, REPO), len(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

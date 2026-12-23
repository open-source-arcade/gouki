#!/usr/bin/env python3
"""Which standing normals have a second version -- a CLOSE normal (by distance) or a COMMAND normal (forward held) --
decoded from each stock character's normal-attack handler in the vsavj ROM.

    python3 tools/vsav_normal_variants.py --write     # games/vsav/normal-variants.json
    python3 tools/vsav_normal_variants.py --check     # must equal a fresh decode
    python3 tools/vsav_normal_variants.py --check --sabotage   # one threshold changed: MUST exit 1

THE MECHANISM [ROM] (tools/command-normals.py found it for the vsavjx donor; the same code shape in vsavj). Each
character's normal-attack handler is family table 6 (engine map `family.vsavj`, stride 0x80), one code pointer per
char id. Its standing punch and kick paths compute an animation slot

    slot = base (punch 0 / kick 6) + strength (+0x102: 0 / 2 / 4) + variant (0 or 1)

and pick the variant with ONE discriminator:
  distance   `move.w (d8,pc,d0.w),d1 / cmp.w $130(a6),d1 / bcc +2 / addq.w #1,d0 / addi.w #base,d0`
             (e.g. Felicia 0x03EA70..0x03EA7C): d1 = a per-strength THRESHOLD read PC-relative -- so from the CODE
             view (gouki rule 2) -- and +0x130 the distance to the opponent. distance <= threshold keeps slot +0
             (the close version); farther adds 1 (the far version).
  forward    `cmpi.b #2,$103(a6)` (+0x103 = facing-normalised direction & 3; 2 = forward held) selects slot +1 = the
             command normal.
A button has a real second version only when the two slots' animations (the Attacks animation master, family table
1: a per-character list of u16 offsets, read from the DATA view) draw DIFFERENT sprite lists. Three outcomes per
button: `same_anim` (both slots are one animation: the discriminator is a no-op), `same_frames` (two animation
records with the same sprite lists and durations -- they may differ in boxes or properties, which this tool does
not decode), `timing` (same sprite lists, different durations: Sasquatch 5LK, Lilith 5LK) and `different` (different
sprite lists). `different` and `timing` count as a close / command normal.

CROSS-CHECK. games/vsav/frames/*.json (the community-wiki seed) lists each character's "Close Normals"; the decode's
distinct close slots are compared with that list per character, and the agreement is recorded beside the data.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cps2 import dasm  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402
sys.path.insert(0, str(ROOT / "tools"))
import vsav_anim_export as AE  # noqa: E402  (its frame walk: 24-byte player records, the 0x80 goto / 0x40 end flags)

OUT = ROOT / "games" / "vsav" / "normal-variants.json"
ENGINE = ROOT / "hacks" / "vsavjx" / "ports" / "_engine-vsavj.json"   # LAYER EXCEPTION (tools/deps.py): the vsavj engine map
FRAMES = ROOT / "games" / "vsav" / "frames"
CHARS = {0x00: "Bulleta", 0x01: "Demitri", 0x02: "Gallon", 0x03: "Victor", 0x04: "Zabel", 0x05: "Morrigan",
         0x06: "Anakaris", 0x07: "Felicia", 0x08: "Bishamon", 0x09: "Aulbath", 0x0A: "Sasquatch", 0x0C: "Q-Bee",
         0x0D: "Lei-Lei", 0x0E: "Lilith", 0x0F: "Jedah"}
WINDOW = 0x1400            # the standing/crouching paths sit at the front of the handler (tools/command-normals.py)
DIST = bytes.fromhex("b26e0130")          # cmp.w $130(a6),d1
FWD = bytes.fromhex("0c2e00020103")       # cmpi.b #2,$103(a6)
STRENGTH = {0: "L", 2: "M", 4: "H"}
VERSION = ("different", "timing")    # what counts as a second version of the button


def images():
    pack = load_pack("vsav")
    return dasm._image_path(pack, "code").read_bytes(), dasm._image_path(pack, "data").read_bytes()


def decode(cc, cd, sabotage=False):
    u16 = lambda im, a: struct.unpack_from(">H", im, a)[0]
    u32 = lambda im, a: struct.unpack_from(">I", im, a)[0]
    E = json.loads(ENGINE.read_text()); fam = E.get("family") or E["tables"]["family"]
    fam0, fs = int(fam["vsavj"][0], 16), int(fam["stride"], 16)
    img = AE.Img()

    def versions(a, b):
        """same_anim: one animation. same_frames: two animation records with the same sprite lists AND durations (they
        may still differ in boxes or properties -- not decoded here). timing: the same sprite lists, different
        durations. different: different sprite lists -- a different move."""
        if a == b:
            return "same_anim"
        fa, ea = AE.walk(img, a)
        fb, eb = AE.walk(img, b)
        if [sl for _, _, sl in fa] != [sl for _, _, sl in fb]:
            return "different"
        return "same_frames" if ([du for _, du, _ in fa], ea) == ([du for _, du, _ in fb], eb) else "timing"

    out = {}
    for cid, name in CHARS.items():
        handler = u32(cd, fam0 + 6 * fs + 4 * cid)          # family table 6: a table of pointers, read as data
        attacks = u32(cd, fam0 + 1 * fs + 4 * cid)          # family table 1: the Attacks animation master
        anim = lambda slot: attacks + u16(cd, attacks + 2 * slot)
        sites = []
        i = handler
        while True:                                          # distance discriminators
            j = cc.find(DIST, i, handler + WINDOW)
            if j < 0:
                break
            i = j + 2
            # move.w (d8,pc,d0.w),d1 right before: 323B + brief extension word; PC = the extension word's address
            # then bcc +2 / addq.w #1,d0, and `addi.w #base,d0` within a few instructions (Victor and Lei-Lei store
            # the slot first: move.b (d8,pc,d0.w),$26(a6) / move.b d0,$27(a6), 0x0338EC)
            # (word or byte forms: Lei-Lei uses addq.b #1,d0 / addi.b #base,d0, 0x04AE88)
            addi = next((k for k in range(j + 8, j + 24, 2) if u16(cc, k) in (0x0640, 0x0600)), None)
            if u16(cc, j - 4) != 0x323B or u16(cc, j + 4) != 0x6402 or u16(cc, j + 6) not in (0x5240, 0x5200) or addi is None:
                sites.append({"kind": "distance", "at": "0x%06X" % j, "shape": "unrecognised"})
                continue
            table = (j - 2) + (struct.unpack_from(">b", cc, j - 1)[0])
            base = u16(cc, addi + 2)
            rows = []
            for s in (0, 2, 4):
                thr = u16(cc, table + s)                     # PC-relative: the CODE view (rule 2)
                if sabotage and cid == 0x07 and s == 0 and base == 0:
                    thr += 1
                close, far = anim(base + s), anim(base + s + 1)
                rows.append({"button": STRENGTH[s] + ("P" if base == 0 else "K"), "threshold": thr,
                             "close_slot": base + s, "far_slot": base + s + 1,
                             "close_anim": "0x%06X" % close, "far_anim": "0x%06X" % far, "versions": versions(close, far)})
            sites.append({"kind": "distance", "at": "0x%06X" % j, "threshold_table": "0x%06X" % table,
                          "base": base, "buttons": rows})
        i = handler
        while True:                                          # forward discriminators
            j = cc.find(FWD, i, handler + WINDOW)
            if j < 0:
                break
            i = j + 2
            base = None
            for k in range(j + 6, j + 48, 2):
                if u16(cc, k) == 0x0640:
                    base = u16(cc, k + 2)
                    break
            rows = []
            if base in (0, 6):
                for s in (0, 2, 4):
                    neutral, cmd = anim(base + s), anim(base + s + 1)
                    rows.append({"button": STRENGTH[s] + ("P" if base == 0 else "K"), "slot": base + s + 1,
                                 "anim": "0x%06X" % cmd, "neutral_anim": "0x%06X" % neutral, "versions": versions(cmd, neutral)})
            sites.append({"kind": "forward", "at": "0x%06X" % j, "base": base, "buttons": rows})
        out[name] = {"char_id": cid, "handler": "0x%06X" % handler, "attacks_master": "0x%06X" % attacks,
                     "sites": sites}
    return out


def wiki_close():
    """{character: set of buttons the wiki seed lists as Close Normals}"""
    res = {}
    for f in sorted(FRAMES.glob("*.json")):
        d = json.loads(f.read_text())
        res[d["character"]] = sorted({r["key"]["button"] for r in d["rows"]
                                      if r["key"].get("variant") == "near" and r["key"]["stance"] == "standing"})
    return res


def build(sabotage=False):
    cc, cd = images()
    chars = decode(cc, cd, sabotage)
    wc = wiki_close()
    for name, c in chars.items():
        rom = sorted({b["button"] for s in c["sites"] if s["kind"] == "distance" for b in s.get("buttons", [])
                      if b["versions"] in VERSION})
        cmd = sorted({b["button"] for s in c["sites"] if s["kind"] == "forward" for b in s.get("buttons", [])
                      if b["versions"] in VERSION})
        wiki = wc.get(name)
        c["close_normals"] = rom
        c["command_normals"] = cmd
        c["wiki_close_normals"] = wiki
        c["agrees_with_wiki"] = None if wiki is None else (rom == wiki)
    return {"_generator": "tools/vsav_normal_variants.py",
            "_evidence": "ROM (vsavj: family tables 1 and 6 via the engine map; thresholds read PC-relative from the "
                         "code view, animation offsets from the data view). wiki_close_normals is the community-wiki "
                         "seed in games/vsav/frames, for comparison only.",
            "characters": chars}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true")
    a = ap.parse_args()
    doc = build(a.sabotage)
    text = json.dumps(doc, indent=1) + "\n"
    if a.write:
        OUT.write_text(text)
        for name, c in doc["characters"].items():
            print("%-9s close %-22s command %-12s wiki %-22s %s" % (
                name, ",".join(c["close_normals"]) or "-", ",".join(c["command_normals"]) or "-",
                ",".join(c["wiki_close_normals"] or []) or "-",
                {True: "agree", False: "DIFFER", None: "no wiki"}[c["agrees_with_wiki"]]))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    print("vsav_normal_variants %s" % ("ok" if ok else "FAIL: %s differs from a fresh decode (run --write)"
                                       % OUT.relative_to(ROOT)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

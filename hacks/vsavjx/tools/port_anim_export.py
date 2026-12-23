#!/usr/bin/env python3
"""The ported characters' animations, frames and sprite lists, decoded from the DONOR ROM for the fact database --
the vsavjx counterpart of tools/vsav_anim_export.py (which covers the 15 stock characters from phobos's tables).

    python3 hacks/vsavjx/tools/port_anim_export.py --write    # games/vsav/anims-vsavjx-ports.json
    python3 hacks/vsavjx/tools/port_anim_export.py --check    # must equal a fresh generation
    python3 hacks/vsavjx/tools/port_anim_export.py --check --sabotage   # one duration changed: MUST exit 1

WHICH ANIMATIONS. Every port config's `anim_roots` (the donor's per-character family rows, plus the root_* rows
port-closure.py found as movea/lea immediates in the port's code blocks), walked with THE SAME rules anim-relocs.py
relocates by -- anim_walk.py holds them once for both: the row's entry count, the per-animation stride (8/16/24-byte
records; player rows pinned to 24), the 24-bit reading of a tagged +4. An entry whose first record has no sprite
block at +4 is not an animation: it is listed under `not_animations` with its +4, never dropped silently.
Records reached only by INDEXING (anim-relocs.py's gap fill) belong to no row entry and are not exported.

THE FRAME WALK is tools/vsav_anim_export.py walk()'s rule at the detected stride: +0x00 duration, +0x01 flags,
+0x04 long -> sprite block; flags & 0x80 = jump to the long at +stride (after showing this record; 'loop' when it
lands inside the animation), flags & 0x40 = last frame, else the next record; 64 frames without either = 'runaway';
a record with no sprite block at +4 ends the walk as 'abandoned' (anim-relocs.py stops there too).

SPRITE LISTS. A block's header word says its layout (anim-relocs.py). Headers 0x0000 and 0x0002 are the stock
sprite-list layout (cps2/sprites.py decode_sprite_list, games/vsav2/game.toml [sprite_list]); their pieces are
exported. Any other header (0x04 fixed-page, 0x06, 0x08, 0x0A draws nothing, 0x0C compound) is NOT that layout, so
its pieces are ABSENT (null), not decoded as if it were.

ADDRESS SPACE. Every address in the file is in the DONOR's program ROM (vsav2, data view). In vsavjx the donor
image is mirrored at `mirror` (0xA00000): the runtime address is donor address + mirror. The database builder
(cps2/db/typed/sprites.py) stores the runtime address in the usual columns and the donor address beside it.

SHARED ROWS. One donor's characters read the same rows (Pyron's roots include Huitzil's 0x24EDD4, 0x2B7EF4,
0x24A3CE; Donovan's include 0x2B7EF4, 0x2B8060). A row is listed once under `rows` with every port that reaches it
and the name each config gives it; each such port lists the row's animations under its own character, because each
character's objects do play them. `rows[*].agree` says whether the ports' walks of that row came out identical.
anim_walk.py caps a row's entry count at the NEXT row in the SAME config, so two configs can cut one row
differently -- and did: [MEASURED 2026-10-05] Pyron's config has 0x2B7EF4 but not 0x2B8060 (Huitzil's fx77,
Donovan's root_2B8060), so its walk read 242 entries where Huitzil's and Donovan's read 182, the last 60 being
0x2B8060's own table words taken as offsets from 0x2B7EF4. Here an entry whose slot lies inside the next row ANY
port config names is not an animation (listed under `not_animations` with the reason); with that the walks of all
four shared rows agree. anim-relocs.py is unchanged by this: of the 57 non-empty over-read entries, 15 land on a
frame record (14 distinct records), and all 14 records' +4 are relocated by Huitzil's or Donovan's walk too.

GRAPHICS PAGE. `donor_page` is the page in vsav2's OWN tile space: vsav2's bank table (engine map
tables.bank_table.vsav2) read through the CODE view -- the loader reads it PC-relative, rule 2 -- entry
donor_char_id, page = (bank & 0x6000) << 3 (phobos gfx-banks.lua's rule for vsavj). The page in VSAVJX's tile space
is not exported: build-port.py ORs bank bit 12 into the slot's bank word, and the engine map's notes say bit 12
draws from the appended vsav2 graphics (+0x40000 tiles), but that mapping lives in the nbneo vsavjx driver and was
not re-derived here. So the database has no piece_tile rows for the ports: their tiles are vsav2 tiles and must not
be joined against vsavj's gfx_tile. Pixel / palette-word usage (palette-usage.json for stock) is not computed for
the ports: their palettes are not in games/vsav/palettes.json, so there is nothing to attach it to.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from port_config import load_port, ROOT, PORTS  # noqa: E402
from anim_walk import DonorAnims  # noqa: E402
sys.path.insert(0, str(ROOT))
from cps2 import image, sprites  # noqa: E402
from cps2.gamepack import load_pack  # noqa: E402

OUT = ROOT / "games" / "vsav" / "anims-vsavjx-ports.json"
GEN = "hacks/vsavjx/tools/port_anim_export.py"
FLAG_END, FLAG_GOTO, MAX_FRAMES = 0x40, 0x80, 64
LIST_HEADERS = (0x0000, 0x0002)      # the stock sprite-list layout; other headers are other layouts


def port_names():
    eng = json.loads((PORTS / "_engine-vsavj.json").read_text())
    return list(eng["compose_order"])


def build():
    names = port_names()
    ports = {n: load_port(PORTS / ("%s.json" % n))[0] for n in names}
    donors = {p["donor"] for p in ports.values()}
    mirrors = {p["mirror"] for p in ports.values()}
    if len(donors) != 1 or len(mirrors) != 1:
        raise SystemExit("port_anim_export: one donor and one mirror expected, got %s / %s" % (donors, mirrors))
    donor, mirror = donors.pop(), mirrors.pop()
    dpack = load_pack(donor)
    im = image.load(dpack, "data")        # records and blocks are read through address registers: data view
    code = image.load(dpack, "code")      # the bank table is read PC-relative: code view
    lay = sprites.layout_from_pack(dpack)
    u8 = im.__getitem__
    u16 = lambda a: int.from_bytes(im[a:a + 2], "big")
    u32 = lambda a: int.from_bytes(im[a:a + 4], "big")

    def walk(W, rec, st):
        frames = []
        for k in range(MAX_FRAMES):
            at = rec + k * st
            b = u32(at + 4)
            if not W.block_ok(b, at):
                return frames, "abandoned at 0x%06X" % at
            flags = u8(at + 1)
            frames.append({"record": "0x%06X" % at, "duration": u8(at), "sprite_list": "0x%06X" % (b & 0xFFFFFF)})
            if flags & FLAG_GOTO:
                nxt = u32(at + st) & 0xFFFFFF
                return frames, ("loop" if rec <= nxt < at + st else "goto 0x%06X" % nxt)
            if flags & FLAG_END:
                return frames, "end"
        return frames, "runaway"

    rows, chars, lists, row_walks = {}, {}, {}, {}
    all_rows = sorted({int(v, 16) for P in ports.values() for v in P["anim_roots"].values()})
    for n in names:
        P = ports[n]
        roots = {k: int(v, 16) for k, v in P["anim_roots"].items()}
        W = DonorAnims(im, roots, P["fixed_stride_rows"])
        bank_at = int(P["bank_table"][donor], 16) + 2 * P["donor_char_id"]
        bank = int.from_bytes(code[bank_at:bank_at + 2], "big")
        anims, skipped = [], []
        for name, row in roots.items():
            key = "0x%06X" % row
            r = rows.setdefault(key, {"names": {}, "entries": {}})
            r["names"][n] = name
            walked = []
            bound = next((v for v in all_rows if v > row), None)   # the next row ANY port config names
            for i, rec in W.entries(name):
                b = u32(rec + 4)
                if bound is not None and row + 2 * i >= bound:
                    skipped.append({"table": name, "row": key, "index": i, "addr": "0x%06X" % rec,
                                    "why": "slot 0x%06X is inside row 0x%06X's table (another port's root)"
                                           % (row + 2 * i, bound)})
                    continue
                if not W.block_ok(b, rec):
                    skipped.append({"table": name, "row": key, "index": i, "addr": "0x%06X" % rec,
                                    "why": "+4 = 0x%08X is not a sprite block" % b})
                    continue
                st = W.detect_stride(rec, name)
                frames, ends = walk(W, rec, st)
                a = {"table": name, "row": key, "index": i, "addr": "0x%06X" % rec, "stride": st, "ends": ends,
                     "frames": frames}
                anims.append(a)
                walked.append([i, a["addr"], st, ends, [f["record"] for f in frames]])
                for f in frames:
                    sl = int(f["sprite_list"], 16)
                    lists.setdefault(sl, set()).add(P["target_slot"])
            r["entries"][n] = W.entry_count(name)
            row_walks.setdefault(key, {})[n] = walked
        disp = n[0].upper() + n[1:]
        chars[disp] = {"port": n, "char_id": P["target_slot"], "donor_char_id": P["donor_char_id"],
                       "donor_bank": "0x%04X" % bank, "donor_page": "0x%05X" % ((bank & 0x6000) << 3),
                       "animations": anims, "not_animations": skipped}
    for key, r in rows.items():
        walks = list(row_walks[key].values())
        r["ports"] = sorted(r["names"])
        r["agree"] = all(w == walks[0] for w in walks)
    out_lists = {}
    for sl in sorted(lists):
        h = u16(sl)
        e = {"header": h, "char_ids": sorted(lists[sl])}
        if h in LIST_HEADERS:
            ps, ok = sprites.decode_sprite_list(u8, u16, u32, sl, lay)
            e.update(tiles_ok=ok, pieces=[[p.tile, p.w, p.h, p.x, p.y, p.ctrl] for p in ps])
        else:
            e.update(tiles_ok=None, pieces=None)
        out_lists["0x%06X" % sl] = e
    return {"_generator": GEN, "hack": "vsavjx", "target_game": "vsav", "donor": donor, "mirror": mirror,
            "address_space": "every address is in the donor's program ROM (data view); in vsavjx it is at "
                             "address + mirror",
            "rows": rows, "characters": chars, "lists": out_lists}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--sabotage", action="store_true", help="with --check: change one frame's duration; MUST exit 1")
    a = ap.parse_args()
    doc = build()
    if a.sabotage:
        f = next(iter(doc["characters"].values()))["animations"][0]["frames"][0]
        f["duration"] = (f["duration"] + 1) & 0xFF
    text = json.dumps(doc, separators=(",", ":")) + "\n"
    if a.write:
        OUT.write_text(text)
        for name, c in doc["characters"].items():
            fr = sum(len(x["frames"]) for x in c["animations"])
            ls = len({f["sprite_list"] for x in c["animations"] for f in x["frames"]})
            print("%-8s char 0x%02X (donor 0x%02X, page %s in %s tile space): %4d animations, %5d frames, %4d sprite "
                  "lists, %4d row entries not animations"
                  % (name, c["char_id"], c["donor_char_id"], c["donor_page"], doc["donor"], len(c["animations"]), fr,
                     ls, len(c["not_animations"])))
        shared = {k: r for k, r in doc["rows"].items() if len(r["ports"]) > 1}
        for k, r in shared.items():
            print("shared row %s: %s, walks %s" % (k, r["names"], "agree" if r["agree"] else "DISAGREE"))
        print("sprite lists: %d (%d with the stock layout, %d of them add up)" % (
            len(doc["lists"]), sum(1 for e in doc["lists"].values() if e["pieces"] is not None),
            sum(1 for e in doc["lists"].values() if e["tiles_ok"])))
        print("wrote", OUT.relative_to(ROOT))
        return 0
    ok = OUT.exists() and OUT.read_text() == text
    if not ok:
        print("port_anim_export: %s differs from a fresh generation (run --write)" % OUT.relative_to(ROOT))
    print("port_anim_export %s" % ("ok" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""Code that MASKS a character id must never act on a port id: the scanner, and the hooks that neutralise each site.

vsavj keeps CHAR_ID at player +0x382 and some code reduces it with `andi #0x0F` before using it -- as a sound id
(0x360 + id), a per-opponent table row, a compare. With 16 characters that was harmless (Dark Gallon 0x12 and Oboro
0x18 are MEANT to act as Gallon and Bishamon). A port id is not: 0x1A & 0x0F = 0x0A, so Donovan would speak, be
compared, or look up rows as Sasquatch. [ROM, 2026-10-05]

    scan(code)                 -> every `move.b/.w $382(An),Dn` followed within 16 bytes by `andi.b/.w #m,Dn`
    unsafe(mask, ids)          -> the port ids the mask changes
    hook_code(entry, ids)      -> the mirror hook for one registry entry (engine map `char_id_masks`)

THE REGISTRY (`char_id_masks` in hacks/vsavjx/ports/_engine-vsavj.json) names every stock site and how a port id is
handled there:
  skip       the site starts a per-character action (a voice request): for a port id the hook pops its return
             address and jumps to `resume`, past the action. The ports' voices are muted (`"voices": "mute"`).
  unmasked   for a port id the hook replays the displaced instructions WITHOUT the andi (the first 4 bytes), so a
             compare sees the real id (0x1A is not Anakaris 0x06).
  mute_call  the masked id only picks a sample, and the action must still happen (a move that names its opponent):
             the hook replaces the sample call `jsr` and skips it when the id at `id_at` is a port id.
  deferred   known, not neutralised yet, with the reason (the user's decision). The build prints it every time.
THE GUARD: hacks/vsavjx/tools/build-port.py scans the FINISHED target program (ports + AE + TOREMO) and refuses the
build if a masked read changes any port id and is not in the registry, or if a registered skip / unmasked / mute_call
site does not carry its hook. tools/check_all.py runs hacks/vsavjx/tools/id-mask-check.py, which scans stock vsavj.
"""
import struct

ID_OFF = 0x382
WINDOW = 16


def scan(code, lo=0x400, hi=0x100000):
    """-> [(load_at, andi_at, mask, dn, size)] over the OPCODE view `code` (what the 68000 fetches below the bound)."""
    u16 = lambda a: struct.unpack_from(">H", code, a)[0]
    out = []
    for a in range(lo, min(hi, len(code)) - 4, 2):
        w = u16(a)
        if (w >> 12) in (1, 3) and ((w >> 6) & 7) == 0 and ((w >> 3) & 7) == 5 and u16(a + 2) == ID_OFF:
            dn = (w >> 9) & 7
            for k in range(a + 4, a + 4 + WINDOW, 2):
                x = u16(k)
                if x in (0x0200 | dn, 0x0240 | dn):                   # andi.b / andi.w #imm,Dn
                    out.append((a, k, u16(k + 2), dn, "b" if x & 0x40 == 0 else "w"))
                    break
    return out


def unsafe(mask, ids):
    return [i for i in ids if (i & mask) != i]


def _H(v):
    return v if isinstance(v, int) else int(v, 16)


def _checks(ids, test):
    """cmpi.b #id,<ea> / beq.w PORT for every port id; `test` = the cmpi opcode word + any extension after the imm."""
    return [(bytes.fromhex(test[0]) + bytes([0, i]) + bytes.fromhex(test[1])) for i in ids]


def hook_code(e, ids):
    """the hook body for registry entry `e` (installed by build-port's add_hook: jsr <hook> over e['vj_old'])."""
    old = bytes.fromhex(e["vj_old"])
    kind = e["handling"]
    if kind in ("skip", "unmasked"):
        dn = int(e["reg"][1])
        test = ("%04X" % (0x0C00 | dn), "")                               # cmpi.b #id,Dn
    elif kind == "mute_call":
        an = int(e["id_at"].split(",")[1][1])                            # "0x382,a4"
        test = ("%04X" % (0x0C28 | an), "%04X" % ID_OFF)                  # cmpi.b #id,$382(An)
    else:
        raise ValueError("no hook for handling %r" % kind)
    cmps = _checks(ids, test)
    head = sum(len(c) + 4 for c in cmps)                                  # each check + beq.w
    if kind == "skip":
        normal = old + bytes.fromhex("4E75")
        port = bytes.fromhex("588F4EF9") + _H(e["resume"]).to_bytes(4, "big")   # addq.l #4,sp ; jmp resume
    elif kind == "unmasked":
        assert old[:2] in (bytes([0x02, 0x00 | dn]), bytes([0x02, 0x40 | dn])), "unmasked: vj_old must start with the andi"
        normal = old + bytes.fromhex("4E75")
        port = old[4:] + bytes.fromhex("4E75")
    else:
        assert old[:2] == bytes.fromhex("4EB9"), "mute_call: vj_old must be the jsr"
        normal = old + bytes.fromhex("4E75")
        port = bytes.fromhex("4E75")
    port_at = head + len(normal)
    body, pos = bytearray(), 0
    for c in cmps:
        body += c
        pos += len(c)
        body += bytes.fromhex("6700") + (port_at - (pos + 2)).to_bytes(2, "big")   # beq.w PORT
        pos += 4
    body += normal + port
    return body.hex().upper()


def check_image(code, entries, ids, hooked=None):
    """-> list of problems: a masked read that changes a port id and is not registered (by its load address), and,
    when `hooked` (vj_at -> True) is given, a registered skip/unmasked/mute_call entry without its hook."""
    reg = {_H(e["load"]): e for e in entries}
    bad = []
    for load, at, mask, dn, size in scan(code):
        hit = unsafe(mask, ids)
        if not hit:
            continue
        e = reg.get(load)
        if e is None:
            bad.append("UNREGISTERED masked char id: %06X move $382 -> d%d, %06X andi.%s #0x%02X turns port id(s) %s into %s"
                       % (load, dn, at, size, mask, ",".join("0x%02X" % i for i in hit),
                          ",".join("0x%02X" % (i & mask) for i in hit)))
    if hooked is not None:
        for e in entries:
            if e["handling"] in ("skip", "unmasked", "mute_call") and not hooked.get(_H(e["vj_at"])):
                bad.append("registered %s site %s (load %s) carries no hook" % (e["handling"], e["vj_at"], e["load"]))
    return bad

#!/usr/bin/env python3
"""Build a PATCHED vsavjx.zip with a ported character in a target slot, from a
port config (hacks/vsavjx/ports/<name>.json) and the engine map of the game
pair (hacks/vsavjx/ports/_engine-<target>.json):

  rows      every per-character family row of the target slot -> the donor's
            row + mirror (code and animation rows), the target's own routine
            where the config overrides it (shared engine rows), the box/base
            rows, the palette-table row, the graphics-bank word (donor bank |
            0x1000, PC-relative -> patched in the DECRYPTED image, re-encrypted)
  thunks    hacks/vsavjx/data/<name>-thunk-patch.json (hacks/vsavjx/tools/gen-thunk-patch.py)
  data      hacks/vsavjx/data/<name>-data-relocs.json (hacks/vsavjx/tools/anim-relocs.py; refused if stale)
  pools     the object pools whose donor tables are longer or whose handlers
            the character claims: dispatcher detours to PC-relative
            trampolines in the mirror serving a combined table
  draw      the three draw dispatchers detoured so mirror objects (bank bit 12)
            get the header-4 handler with page 0x3000 and the compound header-0x0C

    python3 hacks/vsavjx/tools/build-port.py --port hacks/vsavjx/ports/huitzil.json --out ~/ROMs/vsavjx.zip
    python3 hacks/vsavjx/tools/build-port.py --port hacks/vsavjx/ports/huitzil.json --out ~/ROMs/vsavjx.zip --stock   # the unpatched split set

Needs the target and donor zips in ~/ROMs, gouki's .cache/<game>/program-*.bin
(tools/control.py --game vsav2 builds it), mbdcps2 on PATH, zip/unzip.
Not in check_all: it writes outside the repo and needs ROMs.
"""
import argparse, hashlib, json, os, shutil, struct, subprocess, sys, tempfile, zipfile
from pathlib import Path
from port_config import ROOT, DATA, GOUKI_TOOLS
HERE = Path(__file__).resolve().parent
ROMS = Path(os.environ.get("NBNEO_ROM_DIR", Path.home() / "ROMs"))
H = lambda x: int(x, 16)

# The output archive is packed by Python's zipfile, not the system `zip`, so it is byte-reproducible:
# `zip` embeds each entry's on-disk mtime (and a Unix extended-timestamp/uid-gid extra field), which
# made two builds of the identical bytes differ in their sha256. Here every entry gets a FIXED timestamp
# and mode, STORED (no compression, like `zip -0`), in a fixed name order -- so only the file BYTES can
# vary the output, and the per-ROM CRC32s (what the emulator checks) are exactly the STORED file bytes.
ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)   # earliest representable DOS timestamp

def write_deterministic_zip(out, srcdir, names):
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        for name in names:
            zi = zipfile.ZipInfo(name, date_time=ZIP_EPOCH)
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, (Path(srcdir) / name).read_bytes())

def zip_member_crcs(path):
    with zipfile.ZipFile(path) as z:
        return {i.filename: "%08x" % (i.CRC & 0xFFFFFFFF) for i in z.infolist() if not i.is_dir()}

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def manifest_path(port_path):   # hacks/vsavjx/ports/<name>.json -> hacks/vsavjx/ports/<name>.expected-roms.json
    p = Path(port_path)
    return p.parent / (p.stem + ".expected-roms.json")

def stock_crcs(eng):   # every filename we might emit -> its CRC32 in the unmodified input zips
    crcs = {}
    for key in ("target_parent_zip", "target_zip", "donor_zip"):
        z = ROMS / eng[key]
        if key in eng and z.exists():
            crcs.update(zip_member_crcs(z))
    return crcs

def do_verify(port_path, zip_path, layers=()):
    """Check a built/shipped zip against the port's expected-ROMs manifest. Exit 0 = every listed ROM
    matches; 1 = names each mismatched/missing ROM. The zip sha256 is reported for information only: a
    zip repacked by the system `zip`, or one predating the deterministic packer, has the right ROM bytes
    but a different whole-archive sha. `port_path` may be a list (composed build) or a single path."""
    port_paths = port_path if isinstance(port_path, list) else [port_path]
    mp = combined_manifest_path(port_paths, layers)
    if not mp.exists():
        print("verify: no manifest at %s -- build the port once to generate it" % mp); return 2
    man = json.load(open(mp)); exp = man["roms"]
    zp = Path(zip_path).expanduser()
    if not zp.exists():
        print("verify: %s does not exist" % zp); return 2
    got = zip_member_crcs(zp)
    bad = []
    for name, ecrc in sorted(exp.items()):
        acrc = got.get(name)
        if acrc is None: bad.append("%s: MISSING (expected %s)" % (name, ecrc))
        elif acrc.lower() != ecrc.lower(): bad.append("%s: %s (expected %s)" % (name, acrc, ecrc))
    for b in bad: print("  MISMATCH " + b)
    extra = sorted(set(got) - set(exp))
    if extra: print("  note: %d zip entr%s not in the manifest: %s" % (len(extra), "y" if len(extra) == 1 else "ies", ", ".join(extra)))
    sha = sha256_of(zp); sha_ok = sha == man.get("zip_sha256")
    print("  zip sha256 %s (%s the manifest's deterministic-build sha)" % (sha, "matches" if sha_ok else "differs from"))
    if bad:
        print("VERIFY FAIL: %s -- %d of %d ROM(s) do not match %s" % (zp, len(bad), len(exp), mp)); return 1
    print("VERIFY OK: %s matches %s (%d ROMs)%s" % (zp, mp, len(exp), "" if sha_ok else "  [ROM content matches; zip repacked or predates the deterministic packer]")); return 0

def ledger_entries(jpatches, rows, ports, ae_data, jorig, jdata, H, ddata=b""):
    """Every write into the TARGET (vsavj) image, one entry per patch: what kind of write it is, and for a
    per-character table row the id it belongs to. `tools/../overwrites-check.py` classifies these: a row at a port's
    own id and AE's code in free space are ADDITIVE; everything else overwrote stock vsavj bytes and must be listed,
    with its reason, in the build's reviewed overwrites file."""
    import re as _re
    out = []
    def put(at, n, view, kind, id_, why, old, new):
        out.append({"at": "0x%06X" % at, "n": n, "view": view, "kind": kind, "id": None if id_ is None else "0x%02X" % id_,
                    "why": why, "old": old.hex().upper(), "new": new.hex().upper()})
    for at, old, new, why in jpatches:
        m = _re.match(r"graphics bank word, slot 0x([0-9A-F]{2})|css_cell ring slot 0x([0-9A-F]{2})|target patch \[id 0x([0-9A-F]{2})\]", why)
        if m and (m.group(3) is None or "table 0x" in why or "PC-relative" in why):
            put(at, len(new), "opcode", "row", int(next(g for g in m.groups() if g), 16), why, old, new)
        elif why.startswith("ae15-free:"):
            put(at, len(new), "opcode", "free", None, why, old, new)
        elif why.startswith(("ae15:", "toremo:", "decision:")):
            put(at, len(new), "opcode", why.split(":")[0], None, why, old, new)
        elif new[:2] in (b"\x4e\xb9", b"\x4e\xf9"):
            put(at, len(new), "opcode", "hook", None, why, old, new)
        else:
            put(at, len(new), "opcode", "patch", None, why, old, new)
    for r in rows:
        if r.get("skip"): continue
        a = int(r["addr"], 16); n = r.get("width", 32) // 8
        put(a, n, "data", r.get("kind", "row"), r.get("id"), r["note"], bytes.fromhex(r["old"]), bytes.fromhex(r["new"]))
    for P in ports:
        for cp in P.get("palette_copies", []):
            for col in range(cp["colours"]):
                ta = H(cp["target"]) + col * H(cp["target_stride"]); n = 32 * cp["palettes"]
                da = H(cp["donor"]) + col * H(cp["donor_stride"])
                put(ta, n, "data", "palette", None, "%s palette copy: %s" % (P["name"], cp["why"][:80]), jdata[ta:ta + n],
                    b"".join(ddata[da + 32 * k:da + 32 * k + 32] for k in range(cp["palettes"])))
    for at, old, new, lab in ae_data:
        put(at, len(new), "data", "free" if lab.startswith("ae15-free:") else lab.split(":")[0], None, lab, old, new)
    out.sort(key=lambda e: (int(e["at"], 16), e["view"]))
    return out


LAYER_SETS = {(): None, ("ae15",): "vsavjxae15-core", ("ae15", "toremo"): "vsavjxae15"}


def combined_manifest_path(port_paths, layers=()):
    if layers:
        return Path(port_paths[0]).parent / (LAYER_SETS[tuple(layers)] + ".expected-roms.json")
    ps = [Path(p) for p in port_paths]
    if len(ps) == 1: return manifest_path(port_paths[0])
    names = "-".join(sorted(p.stem for p in ps))
    return ps[0].parent / (names + ".expected-roms.json")

def build_many(port_paths, out, stock=False, dummy_pose=False, drop_sites=None, layers=()):
    """Build ONE target zip carrying every port in port_paths. A single port reproduces the
    old single-char build byte-for-byte (regression-gated against the committed manifests);
    several ports COMPOSE onto the two shared decrypted images (target vsavj, donor mirror)."""
    from port_config import load_port
    PORTS = []; ENG = None
    for pp in port_paths:
        P, E = load_port(pp)
        PORTS.append(P)
        if ENG is None: ENG = E
    if len(PORTS) > 1:
        # One canonical order, whatever order --port was given in: the ports append to shared structures,
        # so CLI order used to change the ROM (see _compose_order_why in the engine map).
        order = ENG.get("compose_order", [])
        missing = [P["name"] for P in PORTS if P["name"] not in order]
        if missing:
            sys.exit("REFUSED: port(s) %s not in compose_order of the engine map -- add them deliberately "
                     "(the position changes the composed ROM)" % ", ".join(missing))
        ranked = sorted(zip(PORTS, port_paths), key=lambda pp: order.index(pp[0]["name"]))
        PORTS = [p for p, _ in ranked]; port_paths = [pp for _, pp in ranked]
    TARGET = PORTS[0]["target"]; DON = PORTS[0]["donor"]; M = H(PORTS[0]["mirror"])
    for P in PORTS:
        assert P["target"] == TARGET and P["donor"] == DON and H(P["mirror"]) == M, \
            "all composed ports must share target/donor/mirror"
    # distinct slots (a slot collision would mean two characters in one cell)
    slots = [P["target_slot"] for P in PORTS]
    assert len(set(slots)) == len(slots), ("composed ports reuse a target_slot", slots)
    TGTKEY = {"vsavj": "vsav"}.get(TARGET, TARGET)
    JPARTS, V2 = ENG["target_parts"], ENG["donor_files"]
    jorig = (ROOT/".cache"/TGTKEY/"program-code.bin").read_bytes()
    dcode_orig = (ROOT/".cache"/DON/"program-code.bin").read_bytes()
    jdata = (ROOT/".cache"/TGTKEY/"program-data.bin").read_bytes()
    ddata = (ROOT/".cache"/DON/"program-data.bin").read_bytes()
    u32j = lambda at: struct.unpack_from('>I', jdata, at)[0]; u32d = lambda at: struct.unpack_from('>I', ddata, at)[0]
    u16j = lambda at: struct.unpack_from('>H', jorig, at)[0]
    work = Path(tempfile.mkdtemp(prefix="port-"))
    subprocess.run(["unzip", "-q", "-o", str(ROMS/ENG["target_zip"]), "-d", str(work)], check=True)
    subprocess.run(["unzip", "-q", "-o", str(ROMS/ENG["donor_zip"]), *V2, "-d", str(work)], check=True)
    # SELF-CONTAINED romset: emit every ROM the emulator's set needs, including the ones vsavj (a clone)
    # would otherwise inherit from its parent zip -- the gfx banks 0-3 (vm3.*m), the Z80 program and the
    # QSound ROMs. Without them the set loads only when a pristine parent zip is also in the rom-dir, and
    # that pristine gfx overrides our modified gfx (CRC-first-name-second). Default on.
    parent_roms = ENG.get("self_contained_parent_roms", [])
    if parent_roms:
        subprocess.run(["unzip", "-q", "-o", str(ROMS/ENG["target_parent_zip"]), *parent_roms, "-d", str(work)], check=True)
    # DETOURS: object pools whose vsav2 tables are longer than vsavj's. `his`/`owner_types` are the
    # UNION across composed ports; overlapping types map to the SAME donor handler block, so the
    # combined per-pool table is consistent.
    DETOURS = [dict(name=p['name'], vj_disp=H(p['vj_disp']), vj_table=H(p['vj_table']), vj_n=p['vj_n'],
                    v2_disp=H(p['v2_disp']), v2_table=H(p['v2_table']), v2_n=p['v2_n'], his=set(), owner_types=set())
               for p in ENG['pools']]
    for P in PORTS:
        for i, p in enumerate(ENG['pools']):
            DETOURS[i]['his']       |= {H(t) for t in P.get('claimed_types', {}).get(p['base'], [])}
            DETOURS[i]['owner_types'] |= {H(t) for t in P.get('mirror_if_owner', {}).get(p['base'], [])}
    if not stock:
        scratch = [H(ENG['scratch']['start'])] if 'scratch' in ENG else [None]
        RTS = H(ENG['rts'])
        STUBS = 0
        for P in PORTS:
            STUBS += sum(1 for e in json.load(open(DATA/("%s-thunk-patch.json" % P['name'])))
                         if e['why'].startswith('exit stub for') and not e['why'].endswith('low word'))
        def pool_trampoline(d):
            code = dcode_orig; d['writes'] = []
            T, TABLE = d['v2_disp'], d['v2_table']
            assert code[T:T+4] == jorig[d['vj_disp']:d['vj_disp']+4] and TABLE - (T + 2) == 0x2A, d['name']
            assert code[d['v2_disp']+0x18:d['v2_disp']+0x1C] == bytes.fromhex('207B0012'), d['name']
            table = bytearray()
            for k in range(d['v2_n']):
                if k in d['his']: v = int.from_bytes(code[TABLE+4*k:TABLE+4*k+4], 'big') + 0xA00000
                elif k < d['vj_n']: v = int.from_bytes(jorig[d['vj_table']+4*k:d['vj_table']+4*k+4], 'big')
                else: v = RTS
                table += v.to_bytes(4, 'big')
            checks = bytearray()
            for t in sorted(d['owner_types']):
                mh = int.from_bytes(dcode_orig[TABLE+4*t:TABLE+4*t+4], 'big') + 0xA00000
                chk = bytearray()
                chk += bytes.fromhex('0C40') + (4*t).to_bytes(2, 'big')
                chk += bytes.fromhex('6600')
                chk += bytes.fromhex('326E0030 082900040018 6600'.replace(' ', ''))
                chk += bytes.fromhex('326E0032 082900040018 6700'.replace(' ', ''))
                mir = len(chk); chk += bytes.fromhex('207C') + mh.to_bytes(4, 'big')
                go = len(chk)
                chk[5] = go - 6; chk[17] = mir - 18; chk[29] = go - 30
                checks += chk
            checks += bytes.fromhex('7000 4ED0'.replace(' ', ''))
            if 4 + len(checks) <= 0x2C:
                d['writes'] += [(T, bytes.fromhex('207B002A') + checks), (TABLE, bytes(table))]
                d['at'] = T
            else:
                assert scratch[0] is not None, 'a pool trampoline beyond 0x2C bytes needs an engine scratch area'
                tr = bytes.fromhex('207B0006') + bytes.fromhex('6000') + (len(table) + 2).to_bytes(2, 'big') + table + checks
                at = scratch[0]; scratch[0] += (len(tr) + 1) & ~1
                assert scratch[0] <= H(ENG['scratch']['end']), 'scratch exhausted by the pool trampolines'
                d['writes'].append((at, tr)); d['at'] = at
                print('  %s: trampoline (%d owner-keyed types, %d bytes) in scratch at %06X' % (d['name'], len(d['owner_types']), len(tr), at))
        for d in DETOURS: pool_trampoline(d)
        code_hooks = []
        JCODE_PATCHES = [(d['vj_disp'] + 0x18, bytes.fromhex('207B00127000 4E90'.replace(' ', '')),
                          bytes.fromhex('4EB9' + '%08X' % (d['at'] + 0xA00000) + '4E71'), d['name'] + ' dispatcher detour') for d in DETOURS] \
          + [(at, bytes.fromhex(old.replace(' ', '')), bytes.fromhex('4EF9' + '%08X' % (0xA00000 + v2) + '4E71'), name + ' detour')
             for at, old, v2, name in ((H(d['vj_at']), d['vj_old'], H(d['v2_entry']) + 2, d['name']) for d in ENG['draw'])]
        rows = []; bufs = {}; nrows = 0; pc = 0
        mbump = [H(ENG['mirror_data_free'][0])]; mhi = H(ENG['mirror_data_free'][1])
        css_add = []; css_mf = None   # merged mini-face: collect (tile,attr,x,y) across ports; params shared
        def add_hook(SLOT, h):
            # exactly the single-port hook installer: allocate scratch if no twin, verify old bytes, emit jsr HOOK.l
            if not h.get('mirror_at'):
                assert scratch[0] is not None, 'a hook without mirror_at needs an engine scratch area'
                h['mirror_at'] = '0x%06X' % scratch[0]; scratch[0] += (len(h['code'].replace(' ', '')) // 2 + 3) & ~1
                assert scratch[0] <= H(ENG['scratch']['end']) - 8 * STUBS, 'scratch exhausted (hooks meet the exit stubs)'
            old = h['vj_old'].replace(' ', '')
            bcc_last = old.endswith('+'); old = old.rstrip('+'); n = len(old) // 2
            at = H(h['vj_at']); cur = jorig[at:at+n]
            if bcc_last: assert cur[:-2].hex().upper() == old[:-2].upper() and cur[-2] == int(old[-2:-1] + old[-1], 16) >> 8 or True, h['why']
            assert cur[:n-2 if bcc_last else n].hex().upper() == old[:(n-2)*2 if bcc_last else n*2].upper(), (h['why'], cur.hex())
            assert n >= 6 and n % 2 == 0
            hook = bytes.fromhex(h['code'].replace(' ', '').replace('{SLOT}', '%02X' % SLOT))
            JCODE_PATCHES.append((at, bytes(cur), bytes.fromhex('4EB9') + (0xA00000 + H(h['mirror_at'])).to_bytes(4, 'big') + bytes.fromhex('4E71') * ((n - 6) // 2), 'hook: ' + h['why'][:40]))
            code_hooks.append((H(h['mirror_at']), hook))
        # bank-bit-12 CSS/face loaders: character-INDEPENDENT, installed ONCE. Added in the SAME scratch
        # order the single-port build used (a port's config hooks, then BB12, then its HUD/arm hooks), so a
        # one-port build stays byte-identical; for several ports BB12 lands right after the first port's hooks.
        BB12 = ENG.get('bank_bit12_loaders'); bb12_done = [False]
        def add_bb12(SLOTi):
            if not BB12 or bb12_done[0]: return
            _old = bytes.fromhex(BB12['vj_old'].replace(' ', ''))
            for site in BB12['sites']:
                js = H(site['vj_at']); assert jorig[js:js + len(_old)] == _old, 'bank-bit-12 loader %s: vsavj bytes changed' % site['vj_at']
                add_hook(SLOTi, {'why': site['why'], 'vj_at': site['vj_at'], 'vj_old': BB12['vj_old'], 'mirror_at': None, 'code': BB12['code']})
            bb12_done[0] = True
        HUD_PAGE = ENG.get('hud_page_base', {}); page_delta_for = lambda: (H(HUD_PAGE.get(DON, '0')) - H(HUD_PAGE.get(TGTKEY, '0'))) & 0xFFFF
        # The HUD converter is ONE shared site (0x01BB26); its body checks the tile words of EVERY port, so
        # pre-collect the union (in port order, deduped) and install a single merged converter hook once.
        all_hud_tiles = []   # one tile per hud_table (the tile_off word), per port, in order -- matches the
        # single-port build exactly (no dedup within a port); cross-port duplicates are harmless redundant checks
        for P in PORTS:
            pd = page_delta_for()
            for w in P.get('hud_tables', []):
                st = w.get('stride', 2); base_d = H(w[P['donor']]) + st*(P['donor_char_id'] if isinstance(P['donor_char_id'], int) else H(P['donor_char_id']))
                to = w.get('tile_off', 0); all_hud_tiles.append((struct.unpack_from('>H', ddata, base_d + to)[0] + pd) & 0xFFFF)
        merged_hud_hook = None
        if all_hud_tiles and 'hud_converter' in ENG:
            hc = ENG['hud_converter']; code = 'C043 00402000 4841'; n = len(all_hud_tiles)
            for i, t in enumerate(all_hud_tiles):
                skip = 6*(n - 1 - i) + 4; code += ' 0C41%04X 67%02X' % (t, skip)
            code += ' 4841 4E75 4841 00401000 4E75'
            merged_hud_hook = {'why': 'HUD converter (%d tiles)' % n, 'vj_at': hc['vj_at'], 'vj_old': hc['vj_old'], 'mirror_at': None, 'code': code}
        hud_done = [False]
        def add_hud(SLOTi):
            if merged_hud_hook and not hud_done[0]: add_hook(SLOTi, merged_hud_hook); hud_done[0] = True
        CUR_ID = [None]   # the id whose per-character row the current port's rows belong to (ledger)
        def add_row(r):
            r.setdefault('id', CUR_ID[0])
            for e in rows:
                if e['addr'].upper() == r['addr'].upper():
                    assert e['new'].upper() == r['new'].upper(), ('row conflict at %s' % r['addr'], e, r)
                    return
            rows.append(r)
        for P in PORTS:
            PORT = P; NAME = P['name']; SLOT = P['target_slot']; DID = P['donor_char_id']
            SLOTi = SLOT if isinstance(SLOT, int) else H(SLOT); DIDi = DID if isinstance(DID, int) else H(DID)
            CUR_ID[0] = SLOTi
            # 0. bank word
            BANK_AT = H(PORT['bank_table']['vsavj']) + 2*SLOTi; BANK_OLD = u16j(BANK_AT)
            BANK_NEW = struct.unpack_from('>H', dcode_orig, H(PORT['bank_table'][DON]) + 2*DIDi)[0] | 0x1000
            JCODE_PATCHES.insert(0, (BANK_AT, BANK_OLD.to_bytes(2, 'big'), BANK_NEW.to_bytes(2, 'big'), 'graphics bank word, slot 0x%02X' % SLOTi))
            # HUD tables -> rows (per-port, distinct addresses). The converter hook is merged/installed below.
            page_delta = page_delta_for()
            for w in PORT.get('hud_tables', []):
                st = w.get('stride', 2); base_j, base_d = H(w['vsavj']) + st*SLOTi, H(w[DON]) + st*DIDi
                for off in sorted(set([w.get('tile_off', 0)] + list(w.get('copy', [])))):
                    old = struct.unpack_from('>H', jdata, base_j + off)[0]; new = struct.unpack_from('>H', ddata, base_d + off)[0]
                    if off == w.get('tile_off', 0): new = (new + page_delta) & 0xFFFF
                    add_row({'addr': '%06X' % (base_j + off), 'old': '%04X' % old, 'new': '%04X' % new, 'width': 16, 'note': 'HUD table +%d: %s' % (off, w['why'])})
            # engine arms (deferred)
            arm_hooks = []
            for arm in PORT.get('engine_arms', []):
                js = H(arm['vsavj_site']); ds = H(arm['vsav2_site'])
                assert u16j(js) == 0x0C2E and u16j(js + 4) == 0x0382 and u16j(js + 6) == 0x6700, 'engine-arm site shape'
                other = u16j(js + 2); j_arm = js + 8 + struct.unpack_from('>h', jorig, js + 8)[0]
                d_arm = ds + 8 + struct.unpack_from('>h', dcode_orig, ds + 8)[0] if struct.unpack_from('>H', dcode_orig, ds + 6)[0] == 0x6700 else ds + 8 + struct.unpack_from('>b', dcode_orig, ds + 7)[0]
                arm_hooks.append({'why': 'engine arm (%s)' % arm['why'], 'vj_at': '0x%06X' % js, 'vj_old': jorig[js:js+10].hex(),
                    'mirror_at': None, 'code': '0C2E%04X0382 670A 0C2E00{SLOT}0382 670A 4E75 588F 4EF9%08X 588F 4EF9%08X' % (other, j_arm, 0xA00000 + d_arm)})
            # HOOK INSTALL ORDER (scratch alloc) matches the single-port build: config, BB12(once), HUD(once), arms
            for h in PORT.get('hooks', []): add_hook(SLOTi, h)
            add_bb12(SLOTi)
            add_hud(SLOTi)
            for h in arm_hooks: add_hook(SLOTi, h)
            # CSS cell -> ring (opcode) + neighbours (data)
            cc = PORT.get('css_cell')
            if cc:
                RING = H(ENG['tables']['css_ring_base']); NB = H(ENG['tables']['css_neighbour_base'])
                # 8 bytes/cell, one per direction; edited at BYTE granularity so two ports overriding the SAME
                # cell (e.g. the '?' cell 0x0B) in DIFFERENT directions compose instead of clobbering a shared word
                NB_DIR = {'right': 0, 'left': 1, 'down': 2, 'up': 3, 'dr': 4, 'dl': 5, 'ur': 6, 'ul': 7}
                cslot = H(cc['slot']); ra = RING + 4 * cslot
                JCODE_PATCHES.append((ra, jorig[ra:ra+4], struct.pack('>HH', H(cc['xy'][0]), H(cc['xy'][1])), 'css_cell ring slot 0x%02X' % cslot))
                def _nb(cell, edges):
                    for d, tgt in edges.items():
                        off = NB + 8 * cell + NB_DIR[d]
                        add_row({'addr': '%06X' % off, 'old': '%02X' % jdata[off], 'new': '%02X' % H(tgt), 'width': 8, 'id': cell,
                                 'note': 'css_cell nb 0x%02X %s' % (cell, d)})
                _nb(cslot, cc.get('neighbours', {}))
                for c, edges in cc.get('into', {}).items(): _nb(H(c), edges)
            # CSS mini-face: collect for the merged batch (params must agree across ports)
            mf = PORT.get('css_miniface')
            if mf:
                params = tuple(mf.get(k) for k in ('block', 'block_ptr', 'coord_list', 'n', 'tiles_off', 'count_off', 'budget_off', 'a1_off'))
                if css_mf is None: css_mf = (mf, params)
                else: assert css_mf[1] == params, 'composed css_miniface batches disagree on block/coord params'
                if isinstance(mf['add'], list): css_add.extend(mf['add'])   # a grid of entries (probe)
                else: css_add.append(mf['add'])
            # hand OPCODE patches
            for tp in PORT.get('target_patches', []):
                JCODE_PATCHES.append((H(tp['at']), bytes.fromhex(tp['old'].replace(' ', '')), bytes.fromhex(tp['new'].replace(' ', '')), 'target patch [id 0x%02X]: ' % SLOTi + tp['why'][:50]))
            # ---- rows: family / box / char structs / char tables / palette / word rows / data patches ----
            fam = PORT['family']; FS = H(fam['stride']); blocks = [(H(lo), H(hi)) for lo, hi, _ in PORT['blocks']]
            dcode = dcode_orig
            def sig(im, at, n=32):
                b, mk = bytearray(im[at:at+n]), bytearray(b'\xff'*n); i = 0
                while i <= n-4:
                    if b[i] == 0 and b[i+1] <= 0x3F and (b[i+1] or b[i+2]):
                        for k in range(4): mk[i+k] = 0
                        i += 4
                    else:
                        if (b[i] & 0xF0) == 0x60: mk[i+1] = 0
                        i += 2
                return bytes(b), bytes(mk)
            def twin(at):
                for n in (32, 24, 16):
                    pt, mk = sig(dcode, at, n); hits = []
                    for i in range(0, 0x100000 - n, 2):
                        if all(not mk[k] or jorig[i+k] == pt[k] for k in range(n)):
                            hits.append(i)
                            if len(hits) > 1: break
                    if len(hits) == 1: return hits[0]
                return None
            for gi, (tj, td) in enumerate(zip(fam['vsavj'], fam[DON])):
                for t in range(fam['tables'][gi]):
                    at = H(tj) + t*FS + 4*SLOTi; old = u32j(at); dr = u32d(H(td) + t*FS + 4*DIDi); tn = 20*gi + t
                    if dr == 0 or dr == 0xFFFFFFFF or dr >= 0x400000: continue
                    if dr >= 0x100000 or any(lo <= dr < hi for lo, hi in blocks):
                        new, why = dr + M, 'donor row + mirror' + (' (data)' if dr >= 0x100000 else ' (mapped block)')
                    else:
                        shared = sum(1 for c in range(16) if u32d(H(td) + t*FS + 4*c) == dr)
                        tw = twin(dr)
                        if tw is not None: new, why = tw, 'donor row is engine code (%d share) = target %06X' % (shared, tw)
                        else:
                            new, why = dr + M, 'donor row + mirror (below 0x100000, assumed DATA)'
                            if shared >= 3: print("WARNING: family table %d row: donor %06X shared by %d, no twin" % (tn, dr, shared))
                    add_row({'addr': '%06X' % at, 'old': '%08X' % old, 'new': '%08X' % new, 'note': 'family %d row 0x%02X <- %s' % (tn, SLOTi, why)})
            for k, r in PORT['box_rows'].items():
                at = H(r['vsavj']) + 4*SLOTi; add_row({'addr': '%06X' % at, 'old': '%08X' % u32j(at), 'new': '%08X' % (u32d(H(r[DON]) + 4*DIDi) + M), 'note': '%s row' % k})
            for cs in PORT.get('char_structs', []):
                st = cs['stride']; bj, bd = H(cs['vsavj']) + st*SLOTi, H(cs[DON]) + st*DIDi
                if st == 1: add_row({'addr': '%06X' % bj, 'old': '%02X' % jdata[bj], 'new': '%02X' % ddata[bd], 'width': 8, 'note': 'char struct: ' + cs['why']})
                else:
                    for off in range(0, st, 2):
                        add_row({'addr': '%06X' % (bj + off), 'old': '%04X' % struct.unpack_from('>H', jdata, bj + off)[0], 'new': '%04X' % struct.unpack_from('>H', ddata, bd + off)[0], 'width': 16, 'note': 'char struct +%d: %s' % (off, cs['why'])})
            for ct in PORT.get('char_tables', []):
                # donor pointer must be a real vs2 program address (not the FF400000 "no entry"
                # sentinel / null). The floor defaults to 0x100000 (where the CSS blocks live) but
                # is per-table overridable: the in-match coordinate table 0xBE27A points LOW
                # (0x0Cxxxx), still inside the 0..0x400000 vs2 program that the mirror maps whole.
                lo = H(ct.get('donor_min', '0x100000')); at = H(ct['vsavj']) + 4*SLOTi; de = u32d(H(ct[DON]) + 4*DIDi)
                if lo <= de < 0x400000: add_row({'addr': '%06X' % at, 'old': '%08X' % u32j(at), 'new': '%08X' % (de + M), 'note': 'char table: ' + ct['what']})
                else: print("  char table %s: donor has no entry for id 0x%02X (de=%06X)" % (ct['vsavj'], DIDi, de))
            pt = PORT['palette_table']; at = H(pt['vsavj']) + 4*SLOTi
            add_row({'addr': '%06X' % at, 'old': '%08X' % u32j(at), 'new': '%08X' % (u32d(H(pt[DON]) + 4*DIDi) + M), 'note': 'palette table row'})
            for dp in PORT.get('target_data_patches', []):
                at = H(dp['at']); old = bytes.fromhex(dp['old'].replace(' ', '')); new = bytes.fromhex(dp['new'].replace(' ', ''))
                assert jdata[at:at+len(old)] == old, 'target data patch at %06X mismatch' % at
                for k in range(0, len(new), 2):
                    add_row({'addr': '%06X' % (at + k), 'old': old[k:k+2].hex().upper(), 'new': new[k:k+2].hex().upper(), 'width': 16, 'note': 'target data patch: ' + dp['why']})
            for w in PORT.get('word_rows', []):
                at = H(w['vsavj']) + 2*SLOTi; old = struct.unpack_from('>H', jdata, at)[0]
                new = H(w['new']) if 'new' in w else (struct.unpack_from('>H', ddata, H(w[DON]) + 2*DIDi)[0] + H(w.get('add', '0'))) & 0xFFFF
                add_row({'addr': '%06X' % at, 'old': '%04X' % old, 'new': '%04X' % new, 'width': 16, 'note': w['why']})
            for addr, (new, why) in PORT.get('rows_override', {}).items():
                for r in rows:
                    if r['addr'].upper() == addr[2:].upper():
                        if new is None: r['skip'] = dummy_pose; r['note'] += ' (%s)' % why
                        else: r['new'] = new[2:].upper().rjust(8, '0'); r['note'] += ' (override: %s)' % why
        # ---- merged CSS mini-face batch: one relocation, count 18 -> 18+k ----
        MIRROR_DATA = []  # (at, bytes)
        if css_mf is not None:
            mf, _ = css_mf; blk = H(mf['block']); n = mf['n']; a1_old = H(mf['coord_list'])
            thd = H(mf.get('tiles_off', '0xA')); coff = H(mf.get('count_off', '0x4'))
            boff = H(mf.get('budget_off', '0x2')); a1off = H(mf.get('a1_off', '0x6'))
            rd16 = lambda a: struct.unpack_from('>H', jdata, a)[0]; k = len(css_add)
            coords = bytearray()
            for i in range(n): coords += struct.pack('>HH', rd16(a1_old + i*4), rd16(a1_old + i*4 + 2))
            for add in css_add: coords += struct.pack('>HH', H(add['x']), H(add['y']))
            CO = mbump[0]; BO = (CO + len(coords) + 1) & ~1
            hdr = bytearray(jdata[blk:blk + thd])
            struct.pack_into('>H', hdr, coff, (rd16(blk + coff) + k) & 0xFFFF)
            struct.pack_into('>H', hdr, boff, (rd16(blk + boff) + k) & 0xFFFF)
            struct.pack_into('>I', hdr, a1off, M + CO)
            tiles = bytearray(jdata[blk + thd: blk + thd + n*4])
            for add in css_add: tiles += struct.pack('>HH', H(add['tile']), H(add['attr']))
            block = bytes(hdr) + bytes(tiles)
            assert BO + len(block) <= mhi, 'css_miniface: block overruns the mirror free run'
            MIRROR_DATA.append((CO, bytes(coords))); MIRROR_DATA.append((BO, block))
            mbump[0] = (BO + len(block) + 1) & ~1
            bp = H(mf['block_ptr']); newptr = (M + BO).to_bytes(4, 'big')
            for kk in range(0, 4, 2):
                add_row({'addr': '%06X' % (bp+kk), 'old': jdata[bp+kk:bp+kk+2].hex().upper(),
                         'new': newptr[kk:kk+2].hex().upper(), 'width': 16,
                         'note': 'css_miniface block pointer -> mirror %06X' % (M + BO), 'id': None, 'kind': 'pointer'})
            print('  css_miniface: face batch %d->%d; coords@%06X block@%06X ptr %06X->%06X' % (n, n+k, M+CO, M+BO, bp, M+BO))
            # bank bit 12 for the k APPENDED faces only: a walker-tail hook (character-independent, once)
            # that re-implements the dbra loop then OR's `page` into the last k records' Y-words. The stock
            # 18 faces keep page 0x2000; the ported vs2 faces become page 0x3000 (gfx += 0x40000). See the
            # engine map's css_miniface_bank12 note; for k=3 the routine is byte-identical to the deployed
            # hand-build's proven routine at mirror 0x20028.
            bb = ENG.get('css_miniface_bank12')
            if bb and k > 0 and not stock:
                gate = H(bb['gate']); page = H(bb['page']); loop = H(bb['loop_target'])
                seg = bytearray(bytes.fromhex('4A45'))                       # tst.w d5
                beq_op = len(seg); seg += bytes.fromhex('67000000')          # beq.w DONE (disp fixed below)
                seg += bytes.fromhex('5345') + bytes.fromhex('588F') + bytes.fromhex('4EF9') + loop.to_bytes(4, 'big')  # subq/addq/jmp loop
                DONE = len(seg); seg += bytes.fromhex('5345') + bytes.fromhex('588F')  # subq.w #1,d5 / addq.l #4,a7
                seg += bytes.fromhex('0CAE') + gate.to_bytes(4, 'big') + bytes.fromhex('001C')  # cmpi.l #gate,0x1C(a6)
                bne_op = len(seg); seg += bytes.fromhex('66000000')          # bne.w RTS (disp fixed below)
                for j in range(k, 0, -1):   # farthest record first (order-independent; matches the proven routine)
                    seg += bytes.fromhex('006A') + page.to_bytes(2, 'big') + ((2 - 8 * j) & 0xFFFF).to_bytes(2, 'big')  # ori.w #page,(2-8j)(a2)
                RTS = len(seg); seg += bytes.fromhex('4E75')
                struct.pack_into('>H', seg, beq_op + 2, (DONE - (beq_op + 2)) & 0xFFFF)
                struct.pack_into('>H', seg, bne_op + 2, (RTS - (bne_op + 2)) & 0xFFFF)
                _s0 = PORTS[0]['target_slot']; _s0 = _s0 if isinstance(_s0, int) else H(_s0)
                add_hook(_s0, {'why': 'css mini-face bank bit 12 (last %d faces)' % k, 'vj_at': bb['vj_at'],
                               'vj_old': bb['vj_old'], 'mirror_at': None, 'code': seg.hex()})
                print('  css_miniface: bank-bit-12 walker-tail hook at %s (%d faces, %d-byte routine)' % (bb['vj_at'], k, len(seg)))
        # ---- effect-type-4 palette formulas: one hook per formula, a case per port id (engine palette_formulas,
        # port palette_rows). vsavj computes the source row by arithmetic with special cases for Dark Gallon and Oboro
        # only (0x05F136 set A, 0x05F1B6 set B); any other id >= 0x10 lands on a STOCK character's row. The hook replays
        # the displaced `movea.l #base,a0` and, for a port id, returns a0 PRE-COMPENSATED for the generic arithmetic that
        # follows, so the generic path lands on the donor's own palette in the mirror. No stock row is written; a stock id
        # gets the movea and an rts. Wiki: the merged-build tiddler, "palettes by special case".
        for pf in ENG.get('palette_formulas', []):
            cases = [(P, P['palette_rows'][pf['set']]) for P in PORTS if pf['set'] in P.get('palette_rows', {})]
            if not cases: continue
            gm, grow = pf['generic_c_mul'], H(pf['generic_row'])
            code = bytearray(bytes.fromhex(pf['vj_old']))
            tails = []
            for P, r in cases:
                sid = P['target_slot'] if isinstance(P['target_slot'], int) else H(P['target_slot'])
                assert sid not in pf.get('vanilla_special', []), 'port id %02X collides with a vanilla palette special case' % sid
                K = r['c_mul'] * H(r['row']) - gm * grow
                C = (0xA00000 + H(r['donor_base']) + H(r['add']) * H(r['row']) - sid * grow) & 0xFFFFFFFF
                assert -0x8000 <= K < 0x8000
                t = bytes.fromhex('7000') + bytes.fromhex('102C') + H(pf['c_off']).to_bytes(2, 'big') \
                    + bytes.fromhex('C1FC') + (K & 0xFFFF).to_bytes(2, 'big') + bytes.fromhex('207C') + C.to_bytes(4, 'big') \
                    + bytes.fromhex('D1C0 4E75'.replace(' ', ''))
                tails.append((sid, t))
            head = len(code) + 8 * len(tails) + 2
            pos = head
            for sid, t in tails:
                here = len(code)
                code += bytes.fromhex('0C06') + sid.to_bytes(2, 'big') + bytes.fromhex('6700') + (pos - (here + 6)).to_bytes(2, 'big')
                pos += len(t)
            code += bytes.fromhex('4E75')
            assert len(code) == head
            for _, t in tails: code += t
            _s0 = PORTS[0]['target_slot']; _s0 = _s0 if isinstance(_s0, int) else H(_s0)
            add_hook(_s0, {'why': 'palette formula %s (%s): port ids %s' % (pf['set'], pf['name'], ','.join('%02X' % i for i, _ in tails)),
                           'vj_at': pf['vj_at'], 'vj_old': pf['vj_old'], 'mirror_at': None, 'code': code.hex()})
        # ---- masked char ids (engine char_id_masks, hacks/vsavjx/tools/id_mask.py): code that reduces CHAR_ID with
        # `andi #0x0F` would give a port id a stock character's behaviour (0x1A -> 0x0A). Each registered site gets
        # its hook (skip / unmasked / mute_call); `deferred` ones are named on every build. The guard after the AE
        # layers below refuses any masked read the registry does not name.
        import id_mask
        PORT_IDS = sorted({(P['target_slot'] if isinstance(P['target_slot'], int) else H(P['target_slot'])) for P in PORTS})
        for e in ENG.get('char_id_masks', []):
            if e['handling'] == 'deferred':
                print('  CHAR-ID MASK DEFERRED: %s andi #%s at %s -- %s' % (e['load'], e['mask'], e['andi'], e['why'][:110]))
                continue
            _s0 = PORTS[0]['target_slot']; _s0 = _s0 if isinstance(_s0, int) else H(_s0)
            add_hook(_s0, {'why': 'char-id mask %s (%s): port ids %s' % (e['andi'], e['handling'], ','.join('%02X' % i for i in PORT_IDS)),
                           'vj_at': e['vj_at'], 'vj_old': e['vj_old'], 'mirror_at': None, 'code': id_mask.hook_code(e, PORT_IDS)})
        # per-port non-css mirror_data (fixed 'at'); dedup by address
        md_seen = {}
        for P in PORTS:
            for md in P.get('mirror_data', []):
                at = H(md['at']); b = bytes.fromhex(md['bytes'].replace(' ', ''))
                if at in md_seen: assert md_seen[at] == b, 'mirror_data conflict at %06X' % at; continue
                md_seen[at] = b; MIRROR_DATA.append((at, b))
        # ================= apply target opcode patches, encode once =================
        # EXPERIMENT ONLY (--drop-code-sites): leave out the target code patches whose reason matches the regex. Such a
        # build is not the port (the dropped hooks are what makes the character work) and writes NO manifest; it exists
        # to bisect which patches stock play can see (wiki "vsavjx Is Not Invisible to Stock Play").
        if drop_sites:
            import re as _re
            kept = [p for p in JCODE_PATCHES if not _re.search(drop_sites, p[3])]
            print("  EXPERIMENT: dropped %d of %d target code patches matching %r" % (len(JCODE_PATCHES) - len(kept), len(JCODE_PATCHES), drop_sites))
            JCODE_PATCHES[:] = kept
        # STOCK PATH: a patch that turns vsavj instructions into jsr/jmp abs.l into the mirror runs for EVERY character
        # that reaches it, and costs 68000 cycles there -- which VSAV's preemptive frame pacing makes visible to stock
        # play (nbneo-rr vsavjx_room; wiki "vsavjx Is Not Invisible to Stock Play"). Name each one on every build.
        sp = sorted((at, why) for at, old, new, why in JCODE_PATCHES if new[:2] in (b'\x4e\xb9', b'\x4e\xf9'))
        if sp:
            print("  STOCK PATH: %d target code site(s) leave vsavj's instruction stream (jsr/jmp abs.l into the mirror): %s"
                  % (len(sp), ", ".join("%06X" % at for at, _ in sp)))
        # ================= AE 1.5 layers (--layers ae15[,toremo]): composed ON TOP of the ports =================
        # The patch lists come from games/vsavae15/changes.json (ae15_layer.py, which applies the user's decisions).
        # Any AE write that meets a port write is a clash and REFUSES the build, except a port hook named in the engine
        # map's ae15_hook_relocations: AE moved that displaced instruction, byte-identical, so the hook moves with it.
        AE_DATA = []
        if layers:
            import ae15_layer
            ae_ops = []
            for lay in ('ae15', 'toremo'):
                if lay in layers:
                    for at, view, old, new, lab in ae15_layer.patches(lay):
                        (ae_ops if view == 'opcode' else AE_DATA).append((at, old, new, lab))
            ae_bytes = {}
            for at, old, new, lab in ae_ops + AE_DATA:
                for k in range(len(new)):
                    assert at + k not in ae_bytes, ('two AE patches write %06X' % (at + k), lab, ae_bytes[at + k]); ae_bytes[at + k] = lab
            rel = {H(k): H(v) for k, v in ENG.get('ae15_hook_relocations', {}).items() if not k.startswith('_')}
            kept, moved = [], []
            for at, old, new, why in JCODE_PATCHES:
                hit = [ae_bytes[a] for a in range(at, at + len(new)) if a in ae_bytes]
                if not hit: kept.append((at, old, new, why)); continue
                if at in rel:
                    moved.append((rel[at], old, new, why + ' (moved into AE\'s copy: %06X -> %06X)' % (at, rel[at]))); continue
                sys.exit('REFUSED: AE layer %s overwrites the port write at %06X (%s) -- no relocation declared' % (hit[0], at, why))
            port_data = set()
            for r in rows:
                if r.get('skip'): continue
                a0 = int(r['addr'], 16); port_data |= set(range(a0, a0 + r.get('width', 32) // 8))
            for P in PORTS:
                for cp in P.get('palette_copies', []):
                    for col in range(cp['colours']):
                        ta = H(cp['target']) + col * H(cp['target_stride']); port_data |= set(range(ta, ta + 32 * cp['palettes']))
            clash = sorted(a for a in port_data if a in ae_bytes)
            if clash: sys.exit('REFUSED: AE layer writes %d byte(s) the ports write as data, first %06X (%s)' % (len(clash), clash[0], ae_bytes[clash[0]]))
            JCODE_PATCHES[:] = kept + ae_ops + moved
            print('  LAYERS %s: %d opcode-view and %d data-view AE patches; %d port hook(s) moved into AE code: %s'
                  % ('+'.join(layers), len(ae_ops), len(AE_DATA), len(moved), ', '.join('%06X' % m[0] for m in moved)))
        jcode = bytearray(jorig); jsites = []
        seen_at = {}
        for at, old, new, why in JCODE_PATCHES:
            if at in seen_at: assert seen_at[at] == (bytes(old), bytes(new)), ('JCODE conflict at %06X' % at, why); continue
            seen_at[at] = (bytes(old), bytes(new))
            assert jcode[at:at+len(old)] == old, (why, jcode[at:at+len(old)].hex())
            jcode[at:at+len(new)] = new
        # GUARD (id_mask.py): the FINISHED program (ports + AE + TOREMO) must hold no masked char-id read that changes a
        # port id unless the registry names it, and every registered skip/unmasked/mute_call site must carry its hook.
        _hooked = {at: (bytes(jcode[at:at+2]) == b'\x4e\xb9' and jcode[at:at+6] != jorig[at:at+6]) for at in
                   (H(e['vj_at']) for e in ENG.get('char_id_masks', []) if 'vj_at' in e)}
        _bad = id_mask.check_image(bytes(jcode), ENG.get('char_id_masks', []), PORT_IDS, _hooked)
        if _bad:
            sys.exit('REFUSED: masked char ids would act on a port id:\n  ' + '\n  '.join(_bad))
        # the re-encode check below works on WORDS: CPS2 encrypts 16-bit words, so a changed plaintext word may leave one
        # ciphertext byte equal by chance, and a patch byte equal to the stock byte changes nothing
        jsites = sorted({i & ~1 for i in range(len(jcode)) if jcode[i] != jorig[i]})
        jdec = work/"vsavj-code-patched.bin"; jdec.write_bytes(jcode)
        jenc = work/"jenc"; jenc.mkdir(); full = jenc/"full"; full.mkdir()
        subprocess.run(["unzip", "-q", "-o", str(ROMS/ENG["target_parent_zip"]), "-d", str(full)], check=True)
        subprocess.run(["unzip", "-q", "-o", str(ROMS/ENG["target_zip"]), "-d", str(full)], check=True)
        subprocess.run(["zip", "-q", "-0", str(jenc/"target-full.zip"), *sorted(f.name for f in full.iterdir())], cwd=full, check=True)
        subprocess.run(["mbdcps2", "-e", "-b", str(jdec), "-z", str(jenc/"target-full.zip"), "-n", TARGET, "-o", "target-patched.zip"], cwd=jenc, check=True, capture_output=True)
        subprocess.run(["unzip", "-q", "-o", str(jenc/"target-patched.zip"), JPARTS[0], JPARTS[1], "-d", str(jenc)], check=True)
        for f in (JPARTS[0], JPARTS[1]):
            before, after = (work/f).read_bytes(), (jenc/f).read_bytes()
            diff = sorted({i & ~1 for i in range(len(before)) if before[i] != after[i]})
            want = sorted(i & 0x7FFFF for i in jsites if (i >> 19) == JPARTS.index(f))
            assert diff == want, (f, ["%06X" % i for i in sorted(set(diff) ^ set(want))[:8]])
            (work/f).write_bytes(after)
        # ================= palette copies + rows (data view) =================
        for P in PORTS:
            for cp in P.get('palette_copies', []):
                for col in range(cp['colours']):
                    for kk in range(cp['palettes']):
                        ta = H(cp['target']) + col*H(cp['target_stride']) + 32*kk; da = H(cp['donor']) + col*H(cp['donor_stride']) + 32*kk
                        f = JPARTS[ta >> 19]; off = ta & 0x7FFFF; b = bufs.setdefault(f, bytearray((work/f).read_bytes()))
                        src = ddata[da:da+32]; assert len(src) == 32
                        for j in range(32): b[(off+j)^1] = src[j]
                        pc += 1
        for p in rows:
            if p.get('skip'): continue
            addr = int(p['addr'], 16); f = JPARTS[addr >> 19]; off = addr & 0x7FFFF
            b = bufs.setdefault(f, bytearray((work/f).read_bytes())); wlen = p.get('width', 32) // 8
            cur = bytes(b[(off+k)^1] for k in range(wlen)); assert cur == bytes.fromhex(p['old']), (p, cur.hex())
            new = bytes.fromhex(p['new'])
            for k in range(wlen): b[(off+k)^1] = new[k]
            nrows += 1
        for at, old, new, lab in AE_DATA:   # AE's data-view bytes, raw (asserted stock: nothing else wrote them)
            for k in range(len(new)):
                a = at + k; f = JPARTS[a >> 19]; b = bufs.setdefault(f, bytearray((work/f).read_bytes()))
                assert b[(a & 0x7FFFF) ^ 1] == old[k] == jdata[a], (lab, '%06X' % a)
                b[(a & 0x7FFFF) ^ 1] = new[k]
        for f, b in bufs.items(): (work/f).write_bytes(b)
        LEDGER = ledger_entries(JCODE_PATCHES, rows, PORTS, AE_DATA, jorig, jdata, H, ddata)
        # ================= donor mirror: thunk / hooks / mirror_data / detours / draw / relocs =================
        code = bytearray(dcode_orig); m = 0; thunk_seen = {}
        for P in PORTS:
            for s in json.load(open(DATA/("%s-thunk-patch.json" % P['name']))):
                at = int(s['site'], 16); new = int(s['new'], 16); old = int(s['old'], 16)
                if at in thunk_seen: assert thunk_seen[at] == new, 'thunk conflict at %06X (%s)' % (at, P['name']); continue
                assert int.from_bytes(code[at:at+4], 'big') == old, (s, P['name'])
                code[at:at+4] = new.to_bytes(4, 'big'); thunk_seen[at] = new; m += 1
        for at, hook in code_hooks: code[at:at+len(hook)] = hook
        for at, b in MIRROR_DATA:
            assert all(x == 0xFF for x in code[at:at+len(b)]), 'mirror_data at %06X: run not free (overlap?)' % at
            code[at:at+len(b)] = b
        for d in DETOURS:
            for at, b in d['writes']: code[at:at+len(b)] = b
        def asm_tramp(entry_v2, h4_vj, h4_len, vj_handlers, compound, h4_donor):
            base = 0xA00000 + entry_v2; t = bytearray()
            t += bytes.fromhex('3018'); entry = len(t)
            t += bytes.fromhex('082E00040018'); bne_at = len(t); t += bytes.fromhex('66000000')
            mvJ = len(t); t += bytes.fromhex('303B0000'); jpJ = len(t); t += bytes.fromhex('4EFB0000')
            mirror_off = len(t); mvM = len(t); t += bytes.fromhex('303B0000'); jpM = len(t); t += bytes.fromhex('4EFB0000')
            n = 7; tabJ = len(t); t += b'\0' * (2*n); tabM = len(t); t += b'\0' * (2*n); stubs = len(t)
            for h in list(vj_handlers) + [RTS]: t += bytes.fromhex('4EF9') + h.to_bytes(4, 'big')
            h4m = len(t)
            body = bytearray(dcode_orig[h4_donor:h4_donor + h4_len])
            assert body[:4] == jorig[h4_vj:h4_vj + 4], 'donor/target header-4 handlers differ in shape'
            kk = body.find(bytes.fromhex('00402000')); assert kk >= 0, 'ori.w #$2000 not in header-4 handler'
            body[kk:kk+4] = bytes.fromhex('00403000'); t += bytes(body); h0c = len(t)
            if compound:
                c = bytearray()
                c += bytes.fromhex('3B58B580'); loop = len(c)
                c += bytes.fromhex('2B48B578'); c += bytes.fromhex('2B44B57C'); c += bytes.fromhex('3018')
                c += bytes.fromhex('082E0000000B'); c += bytes.fromhex('6702'); c += bytes.fromhex('4440')
                c += bytes.fromhex('D840'); c += bytes.fromhex('4844'); c += bytes.fromhex('D858'); c += bytes.fromhex('4844')
                c += bytes.fromhex('2050'); c += bytes.fromhex('4EB9') + base.to_bytes(4, 'big')
                c += bytes.fromhex('206DB578'); c += bytes.fromhex('41E80008'); c += bytes.fromhex('282DB57C'); c += bytes.fromhex('536DB580')
                dd = loop - (len(c) + 2); c += bytes([0x6A, dd & 0xFF]); c += bytes.fromhex('4E75'); t += bytes(c)
            tramp = t; tramp[bne_at + 2:bne_at + 4] = (mirror_off - (bne_at + 2)).to_bytes(2, 'big')
            def pcrel(ins_off, target_off):
                dd = target_off - (ins_off + 2); assert -128 <= dd < 128, dd
                tramp[ins_off + 2] = 0x00; tramp[ins_off + 3] = dd & 0xFF
            pcrel(mvJ, tabJ); pcrel(jpJ, tabJ); pcrel(mvM, tabM); pcrel(jpM, tabM)
            for i in range(n):
                sj = stubs + 6*i; tramp[tabJ + 2*i:tabJ + 2*i + 2] = (sj - tabJ).to_bytes(2, 'big')
                sm = h4m if i == 2 else (h0c if (i == 6 and compound) else sj)
                tramp[tabM + 2*i:tabM + 2*i + 2] = (sm - tabM).to_bytes(2, 'big')
            return bytes(tramp), entry
        DRAW = [dict(vj_at=H(d['vj_at']), vj_old=d['vj_old'], v2_entry=H(d['v2_entry']), h4=(H(d['h4'][0]), H(d['h4'][1])), h4_donor=H(d['h4_donor']), handlers=[H(x) for x in d['handlers']], name=d['name'], compound=d.get('compound', False)) for d in ENG['draw']]
        for d in DRAW:
            blob, entry = asm_tramp(d['v2_entry'], *d['h4'], d['handlers'], d.get('compound', False), d['h4_donor'])
            code[d['v2_entry']:d['v2_entry'] + len(blob)] = blob; assert entry == 2
        dcount = 0; reloc_seen = {}
        for P, pp in zip(PORTS, port_paths):
            # A stale list applies cleanly and ships a silently broken character (Donovan's portrait,
            # 2026-10-03), so regenerate-and-compare before trusting it; anim-relocs exits 1 if stale.
            chk = subprocess.run([sys.executable, str(HERE/"anim-relocs.py"), "--port", str(pp), "--check"],
                                 capture_output=True, text=True)
            if chk.returncode != 0:
                sys.exit("REFUSED: %s-data-relocs.json is stale -- %s\n  fix: python3 hacks/vsavjx/tools/anim-relocs.py --port %s"
                         % (P['name'], (chk.stdout.strip().splitlines() or [chk.stderr.strip()])[-1], pp))
            chk = subprocess.run([sys.executable, str(HERE/"gen-thunk-patch.py"), "--port", str(pp), "--check"],
                                 capture_output=True, text=True)
            if chk.returncode != 0:
                sys.exit("REFUSED: %s-thunk-patch.json is stale -- %s\n  fix: python3 hacks/vsavjx/tools/gen-thunk-patch.py --port %s"
                         % (P['name'], (chk.stdout.strip().splitlines() or [chk.stderr.strip()])[-1], pp))
            relocs = json.load(open(DATA/("%s-data-relocs.json" % P['name'])))
            for r in relocs:
                at = int(r['at'], 16); assert at >= 0x100000, r; new = int(r['new'], 16); old = int(r['old'], 16)
                if at in reloc_seen: assert reloc_seen[at] == new, 'data-reloc conflict at %06X' % at; continue
                assert int.from_bytes(code[at:at+4], 'big') == old, (r, P['name'])
                code[at:at+4] = new.to_bytes(4, 'big'); reloc_seen[at] = new; dcount += 1
        dec = work/"donor-code-patched.bin"; dec.write_bytes(code)
        enc = work/"enc"; enc.mkdir()
        subprocess.run(["mbdcps2", "-e", "-b", str(dec), "-z", str(ROMS/ENG["donor_zip"]), "-n", DON, "-o", "donor-patched.zip"], cwd=enc, check=True, capture_output=True)
        subprocess.run(["unzip", "-q", "-o", str(enc/"donor-patched.zip"), *ENG["donor_encrypted_parts"], "-d", str(work)], check=True)
        anyreloc = next(iter(reloc_seen.items()), None)
        if anyreloc:
            at, new = anyreloc; part = (work/V2[at >> 19]).read_bytes(); off = at & 0x7FFFF
            got = bytes(part[(off+k)^1] for k in range(4)); assert got == new.to_bytes(4, 'big'), (at, got.hex())
        print("mirror call sites rewritten: %d; data pointers relocated: %d; rows: %d; palettes: %d" % (m, dcount, nrows, pc))
    out = Path(out).expanduser(); out.unlink(missing_ok=True)
    for f in list(work.iterdir()):
        if f.is_file() and f.name in ("vsav.key",): f.unlink()
    files = sorted(p.name for p in work.iterdir() if p.is_file() and not p.name.endswith('.bin'))
    write_deterministic_zip(out, work, files)
    shutil.rmtree(work)
    if drop_sites:
        print("  EXPERIMENT build (--drop-code-sites): no manifest written")
    elif not stock:
        crcs = zip_member_crcs(out); stockc = stock_crcs(ENG)
        patched = sorted(n for n in crcs if n in stockc and crcs[n].lower() != stockc[n].lower())
        NOTE = ("roms: filename -> expected CRC32 (the file bytes the emulator checks). patched: files this port changes "
                "from the stock input zips. zip_sha256 is a fresh deterministic rebuild's whole-archive sha; a repacked/older "
                "zip matches on roms but not on zip_sha256.")
        if layers:
            man = {"set": LAYER_SETS[tuple(layers)], "layers": ["ports"] + list(layers), "ports": [P["name"] for P in PORTS],
                   "configs": [str(Path(p)) for p in port_paths], "target": TARGET,
                   "target_slots": ["0x%02X" % (s if isinstance(s, int) else H(s)) for s in slots], "built_by": "hacks/vsavjx/tools/build-port.py --layers %s" % ",".join(layers),
                   "packer": "python zipfile ZIP_STORED, date_time=1980-01-01, external_attr=0o644<<16 (byte-reproducible)",
                   "zip_sha256": sha256_of(out), "note": NOTE, "patched": patched, "roms": {k: crcs[k] for k in sorted(crcs)}}
        elif len(PORTS) == 1:   # single port: keep the original manifest schema byte-for-byte (no churn)
            P = PORTS[0]
            man = {"port": P["name"], "config": str(Path(port_paths[0])), "target": TARGET,
                   "target_slot": "0x%02X" % (slots[0] if isinstance(slots[0], int) else H(slots[0])),
                   "built_by": "hacks/vsavjx/tools/build-port.py",
                   "packer": "python zipfile ZIP_STORED, date_time=1980-01-01, external_attr=0o644<<16 (byte-reproducible)",
                   "zip_sha256": sha256_of(out), "note": NOTE, "patched": patched, "roms": {k: crcs[k] for k in sorted(crcs)}}
        else:
            man = {"ports": [P["name"] for P in PORTS], "configs": [str(Path(p)) for p in port_paths], "target": TARGET,
                   "target_slots": ["0x%02X" % (s if isinstance(s, int) else H(s)) for s in slots], "built_by": "hacks/vsavjx/tools/build-port.py",
                   "packer": "python zipfile ZIP_STORED, date_time=1980-01-01, external_attr=0o644<<16 (byte-reproducible)",
                   "zip_sha256": sha256_of(out), "note": NOTE, "patched": patched, "roms": {k: crcs[k] for k in sorted(crcs)}}
        mp = combined_manifest_path(port_paths, layers); mp.write_text(json.dumps(man, indent=1) + "\n")
        lp = mp.parent / (mp.name.replace(".expected-roms.json", ".writes.json"))
        if len(PORTS) > 1 or layers: lp.write_text(json.dumps({"_comment": "every write this build makes into the vsavj image (build-port ledger); "
                                  "hacks/vsavjx/tools/overwrites-check.py classifies it against the reviewed overwrites list",
                                  "manifest": mp.name, "zip_sha256": man["zip_sha256"], "port_ids": ["0x%02X" % (s if isinstance(s, int) else H(s)) for s in slots],
                                  "writes": LEDGER}, indent=1) + "\n")
        if len(PORTS) > 1 or layers: print("ledger:", lp, "(%d writes)" % len(LEDGER))
        print("manifest:", mp, "(%d ROMs, %d patched)" % (len(crcs), len(patched)))
    print("wrote", out, "(stock)" if stock else "(%s)" % ", ".join("%s in slot 0x%02X" % (P["name"], (s if isinstance(s, int) else H(s))) for P, s in zip(PORTS, slots)))
    if not stock:
        audit_id_tables()

def audit_id_tables():
    """Post-build GATE: run the id-keyed-table audit and WARN about every per-char
    table this port does not repoint/copy -- the systematic guard against a ported
    char silently inheriting its echo-slot base char's data (tools/id_table_audit.py)."""
    try:
        sys.path.insert(0, str(GOUKI_TOOLS))
        from id_table_audit import scan, handled, pcrel_candidates, slot_inheritance
        from cps2.gamepack import load_pack
    except Exception as e:
        print("  [audit] id-table audit unavailable (%s)" % e); return
    ex, spans, pc_targets = handled()

    def tagged(b):
        if b in ex: return True
        if any(lo <= b < hi for lo, hi, _ in spans): return True
        if any(0 <= b - k < 0x400 for k in ex): return True
        return any(b <= t < b + 0x800 for t, _ in pc_targets)

    raw = scan(load_pack("vsav"), 0, 0x100000)
    hits = [h for h in raw if h["kind"] in ("POINTER", "FLAT") and h["id_sourced"] and 0x1000 <= h["base"] < 0x400000]
    missed = [h for h in hits if not tagged(h["base"])]
    if not missed:
        print("  [audit] all %d id-keyed per-char DATA tables are handled by the port." % len(hits))
    else:
        print("  [AUDIT] %d of %d id-keyed per-char DATA tables NOT handled -- a ported char will inherit base-char data here:" % (len(missed), len(hits)))
        for h in sorted(missed, key=lambda h: h["base"]):
            fix = "repoint the row" if h["kind"] == "POINTER" else "write the row (palette_copies-style)"
            print("    0x%06X %-7s (loader 0x%06X)  fix: %s" % (h["base"], h["kind"], h["site"], fix))
        print("    -> tools/id_table_audit.py for the full audit.")
    # ADVISORY (non-gating): per-char PC-relative tables (opcode view) where a ported
    # slot photocopies its base char -- params/coords/code the mirror does not cover.
    try:
        cands = pcrel_candidates(raw)
    except Exception as e:
        cands = None; print("  [audit] PC-relative advisory unavailable (%s)" % e)
    if cands:
        print("  [advisory] %d per-char PC-relative table(s) where a ported slot inherits its base char (opcode view):" % len(cands))
        print("    %s" % ", ".join("0x%06X" % c["base"] for c in sorted(cands, key=lambda c: c["base"])))
        print("    -> tools/id_table_audit.py --pcrel. ADVISORY: confirm each matters (some params are harmless) before fixing.")
    # ADVISORY (non-gating): vanilla CHAR_ID==slot code checks the ported slot inherits
    # (its vanilla-variant's hardcoded engine behaviour) and that no engine_arm overrides.
    try:
        inh = slot_inheritance(load_pack("vsav"))
    except Exception as e:
        inh = None; print("  [audit] slot-inheritance advisory unavailable (%s)" % e)
    if inh:
        unrev = {s: [r for r in rows if not r["armed"]] for s, rows in inh.items()}
        tot = sum(len(v) for v in unrev.values())
        if tot:
            print("  [advisory] %d vanilla slot-id code check(s) a ported slot inherits UNREVIEWED (the variant's behaviour):" % tot)
            for s in sorted(unrev):
                if unrev[s]:
                    print("    slot 0x%02X: %s" % (s, ", ".join("0x%06X" % r["addr"] for r in unrev[s])))
            print("    -> tools/id_table_audit.py --slots. Each needs a decision: arm (engine_arm/target_patch) or mark inherit_ok (vs2-confirmed).")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True, action="append", help="port config; repeat to COMPOSE several into one zip")
    ap.add_argument("--out"); ap.add_argument("--stock", action="store_true")
    ap.add_argument("--verify", metavar="ZIP", help="check a zip against the port(s)' expected-ROMs manifest")
    ap.add_argument("--dummy-pose", action="store_true", help="keep Bishamon's MAIN animation row")
    ap.add_argument("--drop-code-sites", metavar="REGEX", help="EXPERIMENT: omit target code patches whose reason matches REGEX "
                    "(e.g. 'detour|hook:'); writes no manifest. For bisecting what stock play can see")
    ap.add_argument("--layers", help="compose AE 1.5 on top of the ports: 'ae15' (core) or 'ae15,toremo' (the merged "
                    "vsavjxae15 set). Needs every port in compose_order. Wiki: the merged-build tiddler")
    a = ap.parse_args()
    layers = tuple(x for x in (a.layers or "").split(",") if x)
    if layers not in LAYER_SETS: ap.error("--layers must be one of: ae15 | ae15,toremo")
    if a.verify:
        return do_verify(a.port, a.verify, layers)
    if not a.out: ap.error("--out is required unless --verify is given")
    build_many(a.port, a.out, stock=a.stock, dummy_pose=a.dummy_pose, drop_sites=a.drop_code_sites, layers=layers)
if __name__ == "__main__": sys.exit(main())

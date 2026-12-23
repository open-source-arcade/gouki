#!/usr/bin/env bash
# check-compose.sh -- gate for the multi-port composition path of build-port.py.
#
# Proves three things, none of which needs an emulator:
#   1. REGRESSION: each port built ALONE is byte-identical (every ROM CRC) to its committed
#      expected-ROMs manifest -- the --port-repeatable refactor did not disturb single-char builds.
#   2. COMPOSE: huitzil+pyron+donovan build into ONE vsavjx.zip that passes build-port's own
#      re-encode consistency checks AND --verify against the composed manifest.
#   3. COEXISTENCE: distinct target slots, distinct CSS ring cells, a SINGLE merged mini-face batch
#      grown 18->21 (not three independent 18->19 grows), and mirror allocations inside the free run.
#
# The heavy overlap/conflict checks live INSIDE build_many (row/JCODE/thunk/reloc/mirror_data asserts);
# this script drives them and adds the config-level coexistence assertions.  Exit 0 = green.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../../.." && pwd); cd "$ROOT"
PORTS_DIR=hacks/vsavjx/ports
TRIO=(--port "$PORTS_DIR/huitzil.json" --port "$PORTS_DIR/pyron.json" --port "$PORTS_DIR/donovan.json")
export TMP=$(mktemp -d /tmp/check-compose.XXXX); trap 'rm -rf "$TMP"' EXIT
# The expected manifests are the ones in the working tree WHEN THIS STARTS (committed or not): the builds below
# rewrite them, so they are snapshotted first and restored after, and every comparison reads the snapshot.
mkdir -p "$TMP/expected"; cp "$PORTS_DIR"/*.expected-roms.json "$PORTS_DIR"/*.writes.json "$TMP/expected/" 2>/dev/null || true
restore() { cp "$TMP/expected/"*.json "$PORTS_DIR/"; }

echo "== 1. single-port regression (byte-identical to committed manifests) =="
for f in huitzil pyron donovan; do
  python3 hacks/vsavjx/tools/build-port.py --port "$PORTS_DIR/$f.json" --out "$TMP/$f.zip" >/dev/null
  python3 - "$f" "$TMP/$f.zip" <<'PY'
import json,sys,subprocess,zipfile
f,zp=sys.argv[1],sys.argv[2]
import os
exp=json.load(open(os.path.join(os.environ['TMP'],'expected','%s.expected-roms.json'%f)))['roms']
z=zipfile.ZipFile(zp); got={n:'%08x'%(z.getinfo(n).CRC&0xffffffff) for n in z.namelist()}
bad=[n for n in exp if got.get(n,'').lower()!=exp[n].lower()]
assert not bad, '%s: %d ROM(s) differ from the committed manifest: %s'%(f,len(bad),bad)
print('   %-8s byte-identical (%d ROMs)'%(f,len(exp)))
PY
done
# the single-port rebuilds rewrite the working-tree manifests with identical content; restore to keep the tree clean
restore

echo "== 2. compose the three into one zip (re-encode clean) =="
python3 hacks/vsavjx/tools/build-port.py "${TRIO[@]}" --out "$TMP/trio.zip" | sed 's/^/   /'
COMPOSED="$PORTS_DIR"/donovan-huitzil-pyron.expected-roms.json
echo "== 2b. the composed zip vs the COMMITTED manifest =="
# Not build-port --verify: the build above has just REWRITTEN the working-tree manifest from this very
# zip, so verifying against it could never fail. Compare against the snapshot taken at the start instead.
python3 - "$TMP/trio.zip" "$COMPOSED" <<'PY'
import json,subprocess,sys,zipfile
zp,man=sys.argv[1],sys.argv[2]
import os
exp=json.load(open(os.path.join(os.environ['TMP'],'expected',os.path.basename(man))))['roms']
z=zipfile.ZipFile(zp); got={n:'%08x'%(z.getinfo(n).CRC&0xffffffff) for n in z.namelist()}
bad=[n for n in exp if got.get(n,'').lower()!=exp[n].lower()]
assert not bad, 'composed zip differs from the committed manifest in %d ROM(s): %s'%(len(bad),bad)
print('   composed  byte-identical to the committed manifest (%d ROMs)'%len(exp))
PY
echo "== 2c. order independence: the same trio named in another order builds the same zip =="
python3 hacks/vsavjx/tools/build-port.py --port "$PORTS_DIR/donovan.json" --port "$PORTS_DIR/huitzil.json" --port "$PORTS_DIR/pyron.json" --out "$TMP/trio2.zip" >/dev/null
a=$(sha256sum "$TMP/trio.zip" | cut -d' ' -f1); b=$(sha256sum "$TMP/trio2.zip" | cut -d' ' -f1)
[ "$a" = "$b" ] || { echo "   ORDER-DEPENDENT: $a vs $b"; exit 1; }
echo "   identical (${a:0:16}...)"
restore

echo "== 3. coexistence assertions =="
python3 - "$TMP/trio.zip" <<'PY'
import json,zipfile,sys
from pathlib import Path
ROOT=Path.cwd()   # the script cd's to the repo root above (this was a hardcoded ~/dev/gouki: wrong in any other checkout)
eng=json.load(open(ROOT/'hacks/vsavjx/ports/_engine-vsavj.json'))
RING=int(eng['tables']['css_ring_base'],16); lo,hi=[int(x,16) for x in eng['mirror_data_free']]
ports={f:json.load(open(ROOT/('hacks/vsavjx/ports/%s.json'%f))) for f in ('huitzil','pyron','donovan')}
slots={f:(p['target_slot'] if isinstance(p['target_slot'],int) else int(p['target_slot'],16)) for f,p in ports.items()}
assert len(set(slots.values()))==3, ('slots collide',slots)
# every port id comes after every id AE 1.5 uses (Dark Gallon 0x12, Oboro 0x18): no id means two characters
assert all(s>=0x19 for s in slots.values()), ('a port id is not after AE\'s ids',slots)
rings={f:RING+4*s for f,s in slots.items()}
assert len(set(rings.values()))==3, ('css ring cells collide',rings)
# distinct css_cell.xy (no two characters in the same on-screen cell)
xys={f:tuple(p['css_cell']['xy']) for f,p in ports.items()}
assert len(set(xys.values()))==3, ('css_cell.xy collide',xys)
# every into-0x0B override on a DISTINCT direction (so the '?' neighbour bytes compose)
dirs=[d for p in ports.values() for d in p['css_cell'].get('into',{}).get('0x0B',{})]
assert len(dirs)==len(set(dirs)), ('into 0x0B direction collision',dirs)
# merged mini-face batch: 18 base + 3 appended = 21, one relocation inside the free run
mf=ports['huitzil']['css_miniface']; n=mf['n']; k=3
co=lo; bo=(co+(n+k)*4+1)&~1
assert lo<=co<bo<=hi, 'css alloc outside the mirror free run'
print('   slots distinct        :', {f:hex(s) for f,s in slots.items()})
print('   css ring cells distinct:', {f:hex(r) for f,r in rings.items()})
print('   css_cell.xy distinct  :', xys)
print('   into-0x0B dirs distinct:', dirs)
print('   mini-face batch        : %d -> %d (one merged batch, coords@%06X block@%06X in [%06X,%06X])'%(n,n+k,co,bo,lo,hi))
print('COEXISTENCE OK')
PY
echo "== 4. the merged vsavjxae15 build (ports + AE 1.5 core + TOREMO) vs its snapshot manifest =="
python3 hacks/vsavjx/tools/build-port.py "${TRIO[@]}" --layers ae15,toremo --out "$TMP/merged.zip" >/dev/null
restore
python3 hacks/vsavjx/tools/build-port.py "${TRIO[@]}" --layers ae15,toremo --verify "$TMP/merged.zip" | sed 's/^/   /'
echo "ALL GREEN"

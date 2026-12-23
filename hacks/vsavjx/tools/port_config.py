"""Shared port-config loader.

A per-character port config inherits the engine-fixed tables — family,
bank_table, palette_table, box_rows, fixed_stride_rows — from the `tables`
section of `_engine-<target>.json`, so those character-independent facts live in
exactly one place. A per-character config may still override any of them.

`load_port` returns the MERGED view (engine tables + the per-char config) for
READING. Tools that write the config back must dump a freshly `json.load`'d raw
dict (not this merged view), or they would re-inline the engine tables into the
per-character file — see char-id-tables.py / port-closure.py for the pattern.
"""
import json
from pathlib import Path

# WHERE THE vsavjx HACK LIVES. This is the only module that knows; every hack tool asks it.
# Layering (wiki: "How the Pieces Fit ..."): hacks/ may read gouki's tools/, cps2/ and games/;
# tools/, cps2/ and games/ must not reach into hacks/ -- tools/deps.py enforces it, with the few
# remaining dual-mode exceptions pinned there by name.
ROOT = Path(__file__).resolve().parents[3]          # hacks/vsavjx/tools/port_config.py -> repo root
HACK = ROOT / "hacks" / "vsavjx"
PORTS = HACK / "ports"                              # per-character configs, _engine-<target>.json, manifests
DATA = HACK / "data"                                # generated build inputs: relocs, thunk patches, thunk maps
TOOLS = HACK / "tools"
GOUKI_TOOLS = ROOT / "tools"                        # the archival/RE tools a hack tool may import from


def load_port(port_path):
    """Return (PORT_merged, ENG) for the given per-character config path."""
    p = Path(port_path)
    port = json.load(open(p))
    eng_path = p.parent / ("_engine-%s.json" % port["target"])
    eng = json.load(open(eng_path)) if eng_path.exists() else {}
    return {**eng.get("tables", {}), **port}, eng

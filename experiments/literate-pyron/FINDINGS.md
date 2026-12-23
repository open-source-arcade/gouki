# Literate-pyron spike — FINDINGS

Status: **UNRUN (viability gate FAILED).** The core hypothesis was not tested
because the required toolchain is not installed. Nothing was tangled; no
`pyron.tangled.json` was produced; no diff was run. This document reports only
what was actually observed.

## Step 0 — viability gate (the blocker)

| Tool | Needed for | Present? |
|------|-----------|----------|
| **emacs** | org-babel-tangle-file / org-babel-execute-buffer (the entire "literate" mechanism) | **NO** |
| org-mode | ships inside emacs | N/A (no emacs) |
| python3 | the verification babel blocks (disassembly) | YES — 3.12.3 |

Evidence (run 2026-09-27 on this host):

```
$ emacs --version            -> command not found: emacs
$ apt-cache policy emacs
emacs:
  Installed: (none)
  Candidate: 1:29.3+1-1ubuntu2
$ python3 --version          -> Python 3.12.3
```

`emacs` is packaged (candidate 1:29.3) but not installed. Org-mode is bundled
with Emacs, so with no Emacs there is no `org-babel-tangle-file` and no way to
execute src blocks. **Acceptance criterion 1 (tangle → byte-identical JSON)
cannot be exercised at all on this machine**, and per the spike's own Step 0
rule ("Do not simulate tangling by hand and claim it ran") I stopped rather
than hand-fabricate a `.org` file and a plausible-looking tangled JSON.

## What DID run: the verification half is feasible in plain python3

The disassembly tooling the babel blocks would call works today outside of
emacs. Executed standalone (`cwd=/home/nbee/dev/gouki`, `sys.path` includes
repo root):

```python
from cps2 import dasm, gamepack
p = gamepack.load_pack('vsav')   # -> OK (vsavj runtime)
for i in dasm.iter_disassembly(p, 0x020A78, 0x020A84, view='code'):
    print(f'{i.addr:06x}: {i.mnemonic:10} {i.operands}')
```

Output (AT&T syntax; `fp` = a6, `fp@(898)` = +0x382):

```
020a78: moveb      %a0@(0,%d1:w),%d0     # read neighbour table  (oracle 0x020A78)
020a7c: moveb      %d0,%fp@(3)
020a80: moveb      %d0,%fp@(898)         # write CHAR_ID -> +0x382 (oracle 0x020A80)
```

Both Step-3 oracle addresses for the player-cursor selection path reproduced
exactly. `.cache/vsav/program-data.bin` and `.cache/vsav2/program-data.bin` are
both present, so the raw-ROM / palette-table blocks would also have data to read.

This means the "verified" half of the hypothesis is sound and would work — it
is only the "literate/tangle" transport (emacs+org-babel) that is missing.

## What would be needed to actually run this spike

1. Install Emacs (≥ 27; candidate here is 29.3): `sudo apt-get install -y emacs-nox`
   — non-graphical is sufficient for `--batch` tangling.
2. Emacs 29 bundles Org 9.6, which has org-babel-tangle and the python backend
   (`ob-python`) built in — no extra install expected once emacs is present.
3. Re-run Step 0's throwaway `.org` smoke test (one `:results value` python block
   returning `1+1`, one `:tangle /tmp/t.txt` block) to confirm ob-python evaluates
   before investing in the full pyron.org.

I did not install emacs myself: it needs root/apt, it is a system-wide change
outside the experiment dir, and the spike's Step 0 says to STOP and report when
the toolchain is absent rather than improvise around it.

## Verdict (partial, honestly scoped)

- **Cannot judge byte-identical tangling** — untested (no emacs). UNRUN.
- **Verification half: PLAUSIBLE / positive signal** — cps2 disassembly runs in
  plain python3 and the two selection-path oracle addresses reproduced. The
  value of "a document that re-derives its own addresses" does NOT actually
  depend on emacs; a plain `verify_pyron.py` (or a pytest) could assert the same
  oracle today, with none of org-babel's cwd/path/tangle-ergonomics friction.

## Recommendation

- **Keep as spike; do not promote to the porting recipe yet.** The literate
  transport is untested here and can't be until emacs is installed.
- **Before spending more on the emacs route, reconsider the cheaper alternative
  the gate exposed:** the verification win (numbers that check themselves against
  the ROM) is available right now as a standalone python verifier next to the
  JSON, without adding Emacs + Org as a hard build/CI dependency to a repo whose
  toolchain is otherwise python. If the *authoring* ergonomics of one weaving
  `.org` file are the real prize, install emacs and complete Step 4/5. If the
  goal is mainly "configs verify their own addresses," a `verify_*.py` beside
  each `ports/*.json` likely delivers most of the value at far lower friction.

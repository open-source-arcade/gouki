# Working in gouki

CPS2-general reverse-engineering tooling. First target SFA3; VSAV is the
permanent control.

**Entry point:** the wiki tiddler *Gouki* — `wiki/tiddlers/master/gouki.tid`,
or open a built wiki in a browser and start there -- `wiki/sfa3-wiki.html`,
`wiki/vsav-wiki.html` or `wiki/mvsc-wiki.html`, one per game pack, all from
the same tiddler tree (`python3 tools/wiki_build.py --game <id>`). It
navigates, by tag, into every finding this project has established. The
former single entry-point document (docs/MASTER.md) and the rest of the
docs/**/*.md corpus were converted into `wiki/tiddlers/*.tid` (one tiddler
per file, never a single-file store hand-edited in place — see
`wiki/tiddlers/process/tiddler-conventions.tid` for why) and removed;
`wiki/tiddlers/` is now the documentation, not a mirror of it.

**Design:** the wiki tiddler *Gouki — CPS2-General Reverse-Engineering
Tooling* under `wiki/tiddlers/specs/`.

`reference/phobos`, `reference/fbneo-rr`, `reference/vsav-knowledge` are
**READ-ONLY**. Read them; never write into them.

## The rules that carry weight

1. **An unmeasured field is ABSENT, not zero.** `pack.get()` raises. A zero
   default reproduces phobos's silent-wrong-answer bug for every future game.
2. **`view` is required on every ROM read.** Below the encryption bound the
   code and data views are different bytes and neither errors on the wrong
   pick. The ADDRESSING MODE decides: PC-relative reads see the code view even
   below the bound.
3. **VSAV is the control.** A reader that cannot reproduce a published VSAV
   number must not be trusted on SFA3. `python3 tools/control.py --check`
4. **Every check must be made to fail once.** A check that cannot fail reads
   exactly like a passing one.
5. **Tag every claim** `[ROM]` `[MEASURED]` `[OBSERVED]` `[OPEN]`, with the
   command that produced it. Record dead ends — an unrecorded one is
   rediscovered at full price.
6. **`cps2/` and `tools/` are stdlib-only.** `python3 tools/deps.py --check`

The full explanation behind each of these, and the nine specific times this
repo's own process broke one of them, are carried in the wiki, not here —
see below. This list stays because it is short enough not to drift; nothing
longer than a paragraph is duplicated in both places.

## Checks

```bash
python3 tools/check_all.py                 # everything, in order, stops at the first failure
python3 -m unittest discover -s tests -v   # all tests
python3 tools/control.py --check           # published numbers still reproduce
python3 tools/deps.py --check              # deps present, no undeclared imports
python3 tools/doc_links.py                 # no doc names a path that is gone
python3 tools/docs_check.py                # docs-check directives still reproduce
python3 tools/wiki_build.py --check        # the wiki still assembles from wiki/tiddlers/
```

---

## How we build RE/DASM/decomp docs

The documentation is `wiki/tiddlers/*.tid` (one tiddler per file); the
`wiki/<game>-wiki.html` files are BUILT artifacts, never hand-edited. Docs are
**component-based and evidence-tagged**: every claim wears an `<<ev LEVEL>>`
badge for its provenance (`ROM`/`MEASURED`/`OBSERVED`/`VERIFIED`/`ANNOTATION`/
`SOURCE`/`WIKI`/`OPEN` — there is no GUESS; use `OPEN` or prose), backticks are
for literals only, one `''bold''` claim per paragraph, and corrections are
recorded with `<<callout correction …>>` rather than silently overwritten.
Confirm live where you can, cite the ROM address + source file/routine, then
gate on `python3 tools/wiki_build.py --check` before committing (commit the
`.tid` files with pathspecs).

The full end-to-end workflow (Steps A–G) is the wiki tiddler *Building RE /
DASM / Decomp Documentation — The Process* under `wiki/tiddlers/process/`; the
worked exemplar is *CPS2 Sprite-Engine Pattern Library* under
`wiki/tiddlers/cps2/`. The vocabulary those depend on lives in *Wiki Style
Vocabulary — One Meaning Per Style*, *Gouki Wiki — Tiddler Conventions*, and
*How to Read a Claim in This Wiki*. Detail lives in the wiki; this section only
points at it.

---

## How this repo has actually been got wrong

The full catalogue — nine specific times this repo's own process failed,
each stated as the shape to recognise so the class doesn't recur even when
the instance doesn't repeat — is the wiki tiddler *Failure Catalogue — How
This Repo Has Actually Been Got Wrong* under `wiki/tiddlers/process/`. It is
not reproduced here: this file and the wiki tiddler would drift the same way
docs/MASTER.md §7.2 once duplicated `CLAUDE.md`'s own catalogue until this
conversion replaced the duplicate with a transclusion. Read the tiddler; it
is short enough to `Read` directly as a text file without building the wiki.

**The one-line version:** measurements here are reliable; the sentences
summarising them are not, by default. Recompute before you restate, name the
second instance before you generalise, and report zero as a number rather
than as silence.

See also the wiki tiddler *Grep Warning* (`wiki/tiddlers/process/`) before
trusting an empty `grep` result while running any of the checks above by
hand.

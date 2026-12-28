# Gouki

Reverse-engineering tools and notes for Capcom CPS2 fighting games.

Gouki reads the original game ROMs and works out how the games are put together: animations, sprites, palettes,
stages, hitboxes, frame data and the code behind them. **Vampire Savior** is the most complete, and
**Street Fighter Alpha 3** is second. There is also work on Vampire Savior 2 and Marvel vs. Capcom, and on
Vampire Savior's Euro version and Aesthetic Edition hacks.

**No ROMs are included. You must supply your own.**

## See it online

Nothing to install:

- **[Sprite and stage viewer](https://fractal.mom/gouki/)**: every decoded animation, frame by frame, with its boxes
  and palettes, plus the stages (Vampire Savior and Street Fighter Alpha 3)
- **[Wikis](https://fractal.mom/gouki/wiki/)**: the written findings, one wiki per game
- **[Fact database](https://fractal.mom/resavior/)**: query everything with SQL, in your browser

The viewer's font is [BigBlue Terminal](https://int10h.org/blog/2015/12/bigblue-terminal-oldschool-fixed-width-font/) by VileR,
under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) (`docs/viewer/BigBlueTerm437.woff2`, cut down to basic Latin).

New here? Open the Vampire Savior wiki and read *How to Read a Claim in This Wiki* first. Every claim says how it was
established: read from the ROM, measured in a running game, observed, or still open.

## Run it yourself

You need Python 3.11 or newer. There are no Python packages to install.

This works from a plain clone, with no ROMs:

```bash
git clone https://github.com/open-source-arcade/gouki.git
cd gouki
python3 tools/wiki_build.py --game vsav    # writes wiki/vsav-wiki.html; open it in a browser
```

Anything that reads a game also needs:

- your own ROM zips in one folder, with `GOUKI_ROMS` set to its path (`vsavj.zip` for Vampire Savior, `sfa3.zip` for
  Street Fighter Alpha 3, `xmvsf.zip` for X-Men vs. Street Fighter)
- [mbdcps2](https://github.com/MBDesu/mbdcps2), which decrypts CPS2 ROMs
- `m68k-linux-gnu-objdump`, for disassembly (`sudo apt install binutils-m68k-linux-gnu`)

`python3 tools/deps.py --check` says what is missing and how to install it. Then, for example:

```bash
export GOUKI_ROMS=/path/to/your/roms
python3 tools/viewer_build.py              # builds the viewer; open docs/viewer/index.html
```

The folders under `reference/` are links to private repositories, so they stay empty in a public clone. The checks
that compare against them, including the full `tools/check_all.py`, will not pass without them.

## What is where

| Folder | What it holds |
|---|---|
| `cps2/` | the library: ROM reading, graphics, palettes, animations, the fact database |
| `games/` | one folder per game: its addresses, tables and sources |
| `tools/` | the commands; each file starts with how to run it |
| `wiki/tiddlers/` | the documentation, one file per page (the `wiki/*-wiki.html` files are built from these) |
| `docs/viewer/` | the sprite and stage viewer's page |
| `probes/` | scripts that measure a running game in an emulator |
| `hacks/vsavjx/` | a Vampire Savior hack that adds characters from Vampire Savior 2 |
| `tests/` | the tests |

## Contributing

The working rules are in `CLAUDE.md`. The main ones: a value nobody has measured is left out, never set to zero; every
claim says where it came from; and every check has to be shown failing once.

[phobos](https://github.com/NBeing/phobos) is the sister project: the Vampire Savior training mode and memory map
that much of this grew from.

The games, their names and their artwork belong to Capcom. This is an unofficial fan project.

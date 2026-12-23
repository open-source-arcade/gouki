# Vendored TiddlyWiki plugins

Committed and **pinned by filename**, the same discipline `reference/` submodules
get. A plugin that can move under us is a plugin that can break a wiki nobody
rebuilt that day. `tools/wiki_build.py` loads every `*.tid` here into every
game's wiki.

## shiraz-2.9.7.tid

| | |
|---|---|
| title | `$:/plugins/kookma/shiraz` |
| version | 2.9.7 |
| licence | MIT, Copyright (c) 2018-2022 Mohammad Rahmani |
| upstream | https://github.com/kookma/TW-Shiraz |
| fetched | 2026-08-07 from `packaged/shiraz.tid` on `master` |
| sha256 | `329b3971c10604a413423d02ac9f545766a3957dc99a154a920f8228fe8fbfa5` |
| core-version | `>=5.2.7` (we build against 5.4.1) |
| contents | 117 tiddlers — 72 wikitext, 45 CSS |

**Maintenance status, stated rather than assumed.** 2.9.7 is dated July 2024
and is tagged upstream as "the last update in the Shiraz 2 series"; a Shiraz 3
has not appeared since. It was adopted anyway, as an explicit decision, after
that was flagged.

Two things make dormancy a smaller risk here than it looks:

- **It contains no JavaScript.** All 117 inner tiddlers are wikitext or CSS, so
  there is no code to rot against a changing core API — the usual way an
  unmaintained plugin breaks. It uses documented wikitext and stylesheet
  mechanisms that TiddlyWiki keeps stable across minor versions.
- **It is pinned and vendored.** Nothing fetches it at build time. If a future
  TiddlyWiki release does break it, the break happens when *we* upgrade the
  core template, on a commit we control, not silently.

If it ever does break, the exit is cheap: it provides styling and table macros,
not load-bearing behaviour. Nothing in `wiki/tiddlers/framework/` depends on it
— the sprite widget, the atlas library and the data tiddlers are all ours.

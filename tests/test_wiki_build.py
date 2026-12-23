"""The built wiki must contain what the .tid files said, and nothing less.

THE FAILURE THIS GUARDS. A single-file TiddlyWiki keeps every tiddler in one
JSON blob inside a `<script class="tiddlywiki-tiddler-store">` tag. A build
that drops tiddlers still produces a file that OPENS FINE in a browser -- the
content is simply gone. That is not hypothetical: the sibling repo
`~/dev/anita/vsav-rewiki` exists because a session reported findings as
published when they were not actually in the wiki.

So the artifact is re-parsed here and compared against its own inputs, rather
than trusted because the build printed "ok".

There is no browser in this test suite, so the JS module tiddlers are checked
structurally (right fields, parseable by `node --check` when node exists) and
the pixel-level proof stays in tests/test_atlas.py, which does not need one.
"""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools import wiki_build as WB  # noqa: E402

FRAMEWORK = REPO_ROOT / "wiki" / "tiddlers" / "framework"


def _build(game: str) -> tuple[list[dict], list[dict]]:
    """(input tiddlers, tiddlers re-extracted from the built HTML)."""
    # The SAME collection the CLI uses -- not a restatement of it. An earlier
    # version of this helper restated the steps and fell a step behind when
    # vendored plugins were added, so it tested a build the tool never makes.
    tiddlers = WB.collect_tiddlers(REPO_ROOT, game)
    html = WB.build_html(WB._load_template(REPO_ROOT), tiddlers)
    stored = json.loads(WB._STORE_RE.search(html).group(2))
    return tiddlers, stored


class TestRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs, cls.stored = _build("sfa3")
        cls.by_title = {t["title"]: t for t in cls.stored}

    def test_no_tiddler_is_lost(self):
        missing = {t["title"] for t in self.inputs} - set(self.by_title)
        self.assertEqual(missing, set(), "the build silently dropped tiddlers")

    def test_bodies_survive_verbatim(self):
        for t in self.inputs:
            self.assertEqual(self.by_title[t["title"]].get("text"), t["text"],
                             f"{t['title']}: body changed during the build")

    def test_arbitrary_fields_survive(self):
        # module-type is the field the whole widget architecture rests on;
        # if the builder ever starts filtering fields, this fails first.
        widget = self.by_title["$:/gouki/modules/sprite-widget.js"]
        self.assertEqual(widget["type"], "application/javascript")
        self.assertEqual(widget["module-type"], "widget")

    def test_script_close_is_escaped(self):
        # A tiddler body containing </script would end the store tag early
        # and truncate the wiki. The escape must survive into the payload.
        html = WB.build_html(WB._load_template(REPO_ROOT),
                             [{"title": "t", "text": "</script>"}])
        self.assertNotIn("</script>\"", html.split("tiddlywiki-tiddler-store")[1][:2000])


class TestNoAddresses(unittest.TestCase):
    """Run: python3 -m unittest tests.test_wiki_build.TestNoAddresses
    Pass: an email address in a source tiddler never reaches a built wiki."""

    def test_an_address_is_removed(self):
        t = WB.remove_addresses({"title": "A", "text": '{"answered_by": "some.one@example.com"}'})
        self.assertEqual(t["text"], '{"answered_by": "(address removed)"}')

    def test_no_wiki_contains_one(self):
        for game in ("vsav", "sfa3", "vsav2", "mvsc"):
            for t in WB.collect_tiddlers(REPO_ROOT, game):
                self.assertIsNone(WB._EMAIL_RE.search(t.get("text", "")), (game, t["title"]))


class TestSiteTitle(unittest.TestCase):
    """Run: python3 -m unittest tests.test_wiki_build.TestSiteTitle
    Pass: every wiki is named after its game, in the <title> and the store."""

    def test_each_wiki_is_named_after_its_game(self):
        template = WB._load_template(REPO_ROOT)
        for game, name in (("vsav", "Vampire Savior"), ("vsav2", "Vampire Savior 2"),
                           ("sfa3", "Street Fighter Alpha 3"), ("mvsc", "Marvel vs. Capcom")):
            built = WB.build_html(template, [{"title": "A", "text": "b"}])
            self.assertIn("<title>My TiddlyWiki", built)  # what it replaces
            html = WB.set_site_title(built, WB.site_title(game))
            self.assertIn(f"<title>{name} \u2014 {WB.SITE_SUBTITLE}</title>", html)
            self.assertNotIn("<title>My TiddlyWiki", html)
            store = {t["title"]: t.get("text") for t in json.loads(WB._STORE_RE.search(html).group(2))}
            self.assertEqual(store["$:/SiteTitle"], name)
            self.assertEqual(store["$:/SiteSubtitle"], WB.SITE_SUBTITLE)
            self.assertEqual(store["A"], "b")


class TestGameSelection(unittest.TestCase):
    def test_vsav_wiki_excludes_sfa3_tiddlers(self):
        _inputs, stored = _build("vsav")
        titles = {t["title"] for t in stored}
        sfa3_only = [t["title"] for t in WB.load_tiddlers(REPO_ROOT / WB.TIDDLERS_DIR)
                     if "SFA3" in str(t.get("tags", "")).split()
                     and "VSAV" not in str(t.get("tags", "")).split()]
        self.assertTrue(sfa3_only, "no SFA3-only tiddlers to test with")
        leaked = titles & set(sfa3_only)
        self.assertEqual(leaked, set(), "SFA3 tiddlers leaked into the VSAV wiki")

    def test_untagged_tiddlers_reach_every_game(self):
        # The shared half must not default itself out of existence.
        untagged = [t for t in WB.load_tiddlers(REPO_ROOT / WB.TIDDLERS_DIR)
                    if not ((set(str(t.get("tags", "")).split()) | set(str(t.get("gouki-game", "")).split()))
                            & WB.GAME_TAGS)]
        self.assertTrue(untagged)
        for game in ("sfa3", "vsav"):
            _i, stored = _build(game)
            titles = {t["title"] for t in stored}
            for t in untagged:
                self.assertIn(t["title"], titles, f"{t['title']} missing from {game}")

    def test_game_field_partitions_like_a_game_tag(self):
        # A system tiddler for one game carries `gouki-game`, not the tag (the tag would put it
        # in <<toc 'VSAV'>>). It must stay out of every other game's wiki all the same.
        t = {"title": "$:/x/data", "gouki-game": "VSAV", "text": "{}"}
        u = {"title": "shared", "text": ""}
        self.assertEqual([d["title"] for d in WB.select_for_game([t, u], "SFA3")], ["shared"])
        self.assertEqual([d["title"] for d in WB.select_for_game([t, u], "VSAV")], ["$:/x/data", "shared"])

    def test_framework_reaches_every_game(self):
        for game in ("sfa3", "vsav"):
            _i, stored = _build(game)
            titles = {t["title"] for t in stored}
            self.assertIn("$:/gouki/modules/sprite-widget.js", titles, game)
            self.assertIn("$:/gouki/lib/cps2.js", titles, game)


class TestVendoredPlugins(unittest.TestCase):
    PLUGIN = REPO_ROOT / "wiki" / "vendor" / "plugins" / "shiraz-2.9.7.tid"

    def test_plugin_parses_as_a_plugin_tiddler(self):
        t = WB.parse_tid(self.PLUGIN)
        self.assertEqual(t["type"], "application/json")
        self.assertEqual(t["plugin-type"], "plugin")
        self.assertEqual(t["version"], "2.9.7")

    def test_plugin_payload_is_valid_json(self):
        payload = json.loads(WB.parse_tid(self.PLUGIN)["text"])
        self.assertIn("tiddlers", payload)
        self.assertGreater(len(payload["tiddlers"]), 100)

    def test_plugin_carries_no_javascript(self):
        # The reason a dormant plugin is an acceptable dependency here. If a
        # future version adds JS modules, that judgement needs revisiting --
        # so this fails rather than letting it in quietly.
        payload = json.loads(WB.parse_tid(self.PLUGIN)["text"])
        with_js = [k for k, v in payload["tiddlers"].items() if v.get("module-type")]
        self.assertEqual(with_js, [], "vendored plugin gained JavaScript modules")

    def test_plugin_reaches_every_game(self):
        for game in ("sfa3", "vsav"):
            _i, stored = _build(game)
            self.assertIn("$:/plugins/kookma/shiraz", {t["title"] for t in stored}, game)


class TestJsModules(unittest.TestCase):
    JS = ["lib-cps2.tid", "lib-atlas.tid", "startup-atlas.tid", "sprite-widget.tid"]

    def test_each_declares_type_and_module_type(self):
        for name in self.JS:
            t = WB.parse_tid(FRAMEWORK / name)
            self.assertEqual(t["type"], "application/javascript", name)
            self.assertIn("module-type", t, name)

    def test_body_does_not_start_field_shaped(self):
        # parse_tid reads `key: value` until the first blank line. A JS body
        # whose first line looks field-shaped would be swallowed into the
        # header and vanish from the module.
        for name in self.JS:
            body = WB.parse_tid(FRAMEWORK / name)["text"].lstrip("\n")
            first = body.split("\n", 1)[0]
            self.assertIsNone(WB._FIELD_RE.match(first),
                              f"{name}: body starts with a field-shaped line: {first!r}")

    @unittest.skipIf(shutil.which("node") is None, "node not installed")
    def test_syntax_is_valid(self):
        for name in self.JS:
            body = WB.parse_tid(FRAMEWORK / name)["text"]
            proc = subprocess.run(["node", "--check", "-"], input=body,
                                  text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, f"{name}: {proc.stderr}")


class TestFenceCheckScope(unittest.TestCase):
    def test_wikitext_fences_still_checked(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.tid"
            p.write_text("title: T\ntype: text/vnd.tiddlywiki\n\n  ```\n  x\n  ```\n")
            with self.assertRaises(WB.BuildError):
                WB.parse_tid(p)

    def test_javascript_fences_are_not_checked(self):
        # The scope fix: a JS comment may contain ``` and must not be rejected.
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.tid"
            p.write_text("title: T\ntype: application/javascript\nmodule-type: library\n"
                         "\n/* usage:\n  ```\n  foo()\n  ```\n*/\nexports.f = 1;\n")
            self.assertEqual(WB.parse_tid(p)["module-type"], "library")


if __name__ == "__main__":
    unittest.main()

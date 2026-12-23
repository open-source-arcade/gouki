import tempfile
import unittest
from pathlib import Path

from tools import docs_check


def _write(tmpdir: str, name: str, text: str) -> Path:
    path = Path(tmpdir) / name
    path.write_text(text, encoding="utf-8")
    return path


class TestFindDirectives(unittest.TestCase):
    """Directive PARSING -- inline comments and fenced blocks, independent
    of whether any given directive resolves true, false, or errors."""

    def test_inline_directive_is_found_with_its_line_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "line one\n"
                'line two <!-- docs-check: cps2.claims.foo(game="x") == 1 -->\n'
                "line three\n"
            ))
            directives = docs_check.find_directives(path)
            self.assertEqual(len(directives), 1)
            self.assertEqual(directives[0].line, 2)
            self.assertEqual(directives[0].text, 'cps2.claims.foo(game="x") == 1')

    def test_fenced_block_yields_one_directive_per_nonblank_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "prose\n"
                "```docs-check\n"
                'cps2.claims.foo(game="x") == 1\n'
                "\n"
                'cps2.claims.bar(game="y") == 2   # a trailing comment\n'
                "```\n"
                "more prose\n"
            ))
            directives = docs_check.find_directives(path)
            self.assertEqual([d.line for d in directives], [3, 5])
            self.assertEqual(directives[0].text, 'cps2.claims.foo(game="x") == 1')
            self.assertEqual(directives[1].text, 'cps2.claims.bar(game="y") == 2')

    def test_ordinary_fenced_block_is_not_mistaken_for_a_directive_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "```python\n"
                "x = 1\n"
                "```\n"
            ))
            self.assertEqual(docs_check.find_directives(path), [])

    def test_a_doc_with_no_directives_yields_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", "just some prose, no directives here\n")
            self.assertEqual(docs_check.find_directives(path), [])


class TestResolveAgainstRealRegistry(unittest.TestCase):
    """End-to-end against the real `cps2.claims.REGISTRY` and the committed
    SFA3 data -- same pattern `tests/test_control.py` uses against the ROM."""

    def test_a_passing_directive_reports_no_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                '<!-- docs-check: cps2.claims.char_id_table_length(game="sfa3") == 32 -->\n'
            ))
            problems = docs_check.check([path])
            self.assertEqual(problems, [])

    def test_a_failing_directive_reports_the_file_line_expected_and_actual(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                'prose\n'
                '<!-- docs-check: cps2.claims.char_id_table_length(game="sfa3") == 999 -->\n'
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)
            problem = problems[0]
            self.assertEqual(problem.path, path)
            self.assertEqual(problem.line, 2)
            self.assertIn("expected", problem.message)
            self.assertIn("999", problem.message)
            self.assertIn("32", problem.message)   # the actual value, in the message
            rendered = str(problem)
            self.assertTrue(rendered.startswith(f"{path}:2:"))

    def test_check_all_directives_used_in_the_docs_tree_actually_pass(self):
        """The real wiki/tiddlers/**/*.tid directives this task added -- a
        live non-vacuity check that at least one directive exists and
        resolves."""
        problems = docs_check.check(docs_check._docs())
        self.assertEqual(problems, [])


class TestUnregisteredCallable(unittest.TestCase):
    """Per the spec: an unregistered callable is a HARD ERROR, not a skip."""

    def test_unregistered_callable_is_reported_as_a_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                '<!-- docs-check: cps2.claims.this_callable_does_not_exist(game="x") == 1 -->\n'
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)
            self.assertIn("unregistered callable", problems[0].message)
            self.assertIn("this_callable_does_not_exist", problems[0].message)

    def test_a_callable_outside_the_cps2_claims_namespace_is_also_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "<!-- docs-check: os.system(cmd='rm -rf /') == 0 -->\n"
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)
            self.assertIn("cps2.claims", problems[0].message)

    def test_resolve_raises_directiveerror_directly_for_an_unregistered_name(self):
        directive = docs_check.Directive(Path("x.md"), 1, 'cps2.claims.nope(game="x") == 1')
        with self.assertRaises(docs_check.DirectiveError):
            docs_check.resolve(directive)


class TestMalformedDirectiveIsAnErrorNotASilentSkip(unittest.TestCase):
    def test_not_valid_python_is_reported_not_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "<!-- docs-check: this is not python at all !! -->\n"
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)

    def test_valid_python_that_is_not_a_comparison_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                '<!-- docs-check: cps2.claims.char_id_table_length(game="sfa3") -->\n'
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)
            self.assertIn("comparison", problems[0].message)

    def test_a_bare_name_on_the_left_is_reported_not_evaluated(self):
        """Guards against the mechanism silently falling back to `eval`:
        a bare name is not a registered call and must not resolve to
        anything, ever."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "<!-- docs-check: some_name == 1 -->\n"
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)

    def test_positional_arguments_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                '<!-- docs-check: cps2.claims.char_id_table_length("sfa3") == 32 -->\n'
            ))
            problems = docs_check.check([path])
            self.assertEqual(len(problems), 1)
            self.assertIn("positional", problems[0].message)

    def test_check_never_returns_empty_for_a_malformed_directive(self):
        """The absent-not-zero rule applied to this tool's own output: a
        directive that could not be resolved must never look identical to
        'nothing to check here'."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "a.md", (
                "<!-- docs-check: ((( -->\n"
            ))
            problems = docs_check.check([path])
            self.assertNotEqual(problems, [])


if __name__ == "__main__":
    unittest.main()

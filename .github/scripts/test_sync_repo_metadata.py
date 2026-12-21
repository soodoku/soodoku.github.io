import unittest

from sync_repo_metadata import code_repository, drift, readme_title

ENTRY = {
    "id": "tool",
    "title": "tool: do one thing well",
    "tagline": "Do one thing well, in Python",
    "primary_resource": "primary",
    "resources": [
        {"id": "primary", "role": "code", "url": "https://github.com/o/tool/"}
    ],
}


class ReadmeTitleTest(unittest.TestCase):
    def test_skips_comments_inside_code_blocks(self):
        text = "```sh\n# install\n```\n\n# tool: do one thing well\n"
        self.assertEqual(readme_title(text), "tool: do one thing well")

    def test_reads_title_between_py_canon_markers(self):
        text = (
            "<!-- py-canon:title:start -->\n# tool: a title\n"
            "<!-- py-canon:title:end -->\n"
        )
        self.assertEqual(readme_title(text), "tool: a title")

    def test_markdown_h2_and_dash_underline_are_not_titles(self):
        self.assertIsNone(readme_title("## tool\n\nIntro\n---\n"))

    def test_markdown_equals_underline_is_a_title(self):
        self.assertEqual(
            readme_title("tool: a title\n=============\n"), "tool: a title"
        )

    def test_rst_title_with_any_underline(self):
        text = "tool: a title\n-------------\n\n.. image:: badge.svg\n"
        self.assertEqual(readme_title(text, rst=True), "tool: a title")

    def test_rst_ignores_hash_lines(self):
        self.assertIsNone(readme_title("# not a heading in rst\n", rst=True))


class CodeRepositoryTest(unittest.TestCase):
    def test_primary_repository_with_trailing_slash(self):
        self.assertEqual(code_repository(ENTRY), "o/tool")

    def test_falls_back_to_code_resource(self):
        entry = {
            "primary_resource": "primary",
            "resources": [
                {"id": "primary", "url": "https://o.github.io/tool/"},
                {"id": "src", "role": "code", "url": "https://github.com/o/tool"},
            ],
        }
        self.assertEqual(code_repository(entry), "o/tool")

    def test_no_repository(self):
        entry = {
            "primary_resource": "primary",
            "resources": [{"id": "primary", "url": "https://o.github.io/tool/"}],
        }
        self.assertIsNone(code_repository(entry))


class DriftTest(unittest.TestCase):
    readme = ("README.md", "# tool: do one thing well\n")
    pyproject = (
        '[project]\nname = "tool"\ndescription = "Do one thing well, in Python"\n'
    )

    def test_matching_copies(self):
        self.assertEqual(
            drift(ENTRY, self.readme, ENTRY["tagline"], self.pyproject), []
        )

    def test_reports_each_stale_copy(self):
        stale = drift(
            ENTRY,
            ("README.md", "# tool\n"),
            "old description",
            '[project]\ndescription = "old summary"\n',
        )
        self.assertEqual(
            [field for field, _, _ in stale],
            ["README title", "GitHub description", "pyproject description"],
        )

    def test_missing_readme_is_stale(self):
        stale = drift(ENTRY, None, ENTRY["tagline"], None)
        self.assertEqual(stale, [("README title", None, ENTRY["title"])])

    def test_r_package_without_pyproject(self):
        self.assertEqual(drift(ENTRY, self.readme, ENTRY["tagline"], None), [])


if __name__ == "__main__":
    unittest.main()

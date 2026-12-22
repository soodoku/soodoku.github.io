"""Behavioral checks for catalog validation and page generation."""

import copy
import html
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import research_catalog
from jsonschema import Draft202012Validator, ValidationError
from research_catalog import (
    ROOT,
    load_catalog,
    paper_sources,
    placements,
    render,
    render_entry_pages,
    render_llms_txt,
    render_schema,
    render_sitemap,
    render_swipe,
    validate_catalog,
)

LIST = "{{catalog}}"
SWIPE = "{{chips}}|{{cards}}|{{total}}"


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.entry = self.catalog["entries"][0]

    def test_checked_in_page_matches_generator(self):
        generated = render(
            self.catalog, (ROOT / "research/page.template.html").read_text()
        )
        self.assertEqual(generated, (ROOT / "research/index.html").read_text())

    def test_checked_in_swipe_page_matches_generator(self):
        generated = render_swipe(
            self.catalog, (ROOT / "research/swipe.template.html").read_text()
        )
        self.assertEqual(generated, (ROOT / "research/swipe.html").read_text())

    def test_swipe_has_one_card_per_entry_even_when_listed_twice(self):
        catalog = copy.deepcopy(self.catalog)
        catalog["sections"][-1]["children"][0]["children"].append(
            {"entry": self.entry["id"]}
        )
        generated = render_swipe(catalog, SWIPE)
        self.assertEqual(
            generated.count('<article class="card"'), len(catalog["entries"])
        )
        self.assertTrue(generated.endswith(f"|{len(catalog['entries'])}"))

    def test_both_views_expose_catalog_kinds_on_entries(self):
        catalog_kinds = {
            entry["id"]: entry["kind"] for entry in self.catalog["entries"]
        }
        page = render(self.catalog, LIST)
        cards = render_swipe(self.catalog, SWIPE)
        self.assertEqual(
            dict(re.findall(r'<details id="([^"]+)"[^>]* data-kind="([^"]+)"', page)),
            catalog_kinds,
        )
        self.assertCountEqual(
            re.findall(r'data-kind="([^"]+)"', cards), catalog_kinds.values()
        )

    def test_swipe_keeps_first_position_and_section_order(self):
        order = [entry_id for _, _, entry_id in placements(self.catalog)]
        self.assertEqual(
            order[0], self.catalog["sections"][0]["children"][0]["children"][0]["entry"]
        )
        sections = [top["id"] for top, _, _ in placements(self.catalog)]
        self.assertEqual(
            list(dict.fromkeys(sections)),
            [value["id"] for value in self.catalog["sections"]],
        )
        chips = re.findall(
            r'href="#card-(\d+)" data-section="([^"]+)"',
            render_swipe(self.catalog, SWIPE).split("|")[0],
        )
        for number, section_id in chips:
            self.assertEqual(sections[int(number) - 1], section_id)
            if int(number) > 1:
                self.assertNotEqual(sections[int(number) - 2], section_id)

    def test_swipe_labels_subsections_and_escapes(self):
        self.entry["title"] = "A < B"
        generated = render_swipe(self.catalog, SWIPE)
        self.assertIn("A &lt; B</a>", generated)
        self.assertIn(
            '<span class="sub">\u203a <span class="catalog-heading">Prediction '
            "Stability</span></span>",
            generated,
        )

    def test_catalog_heading_marks_connectors_and_preserves_names(self):
        heading = research_catalog.catalog_heading("the IPL And iOS <ratings>")
        self.assertEqual(
            heading,
            '<span class="catalog-heading">the IPL <span class="minor-word">And</span> '
            '<span class="keep-case">iOS</span> &lt;ratings&gt;</span>',
        )

    def test_templates_require_each_placeholder_once(self):
        for template in ("{{chips}}|{{cards}}", SWIPE + "{{cards}}"):
            with self.subTest(template=template):
                with self.assertRaisesRegex(ValueError, "placeholder"):
                    render_swipe(self.catalog, template)
        with self.assertRaisesRegex(ValueError, "catalog placeholder"):
            render(self.catalog, "no placeholder")

    def test_check_fails_when_swipe_page_is_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "research").mkdir()
            for name in (
                "page.template.html",
                "index.html",
                "swipe.template.html",
                "swipe.html",
                "entry.template.html",
                "study-nav.html",
                "program.template.html",
            ):
                (root / "research" / name).write_text(
                    (ROOT / "research" / name).read_text()
                )
            for section in self.catalog["sections"]:
                if section.get("program_page"):
                    folder = Path("research") / section["id"]
                    (root / folder).mkdir()
                    (root / folder / "index.html").write_bytes(
                        (ROOT / folder / "index.html").read_bytes()
                    )
            for name in (
                "sitemap.xml",
                "llms.txt",
            ):
                (root / name).write_text((ROOT / name).read_text())
            for entry in self.catalog["entries"]:
                sub = root / "research" / entry["id"]
                sub.mkdir(parents=True, exist_ok=True)
                (sub / "index.html").write_text(
                    (ROOT / "research" / entry["id"] / "index.html").read_text()
                )
            with (
                mock.patch.object(research_catalog, "ROOT", root),
                mock.patch.object(
                    research_catalog, "load_catalog", lambda: self.catalog
                ),
                mock.patch.object(sys, "argv", ["research_catalog.py", "--check"]),
            ):
                research_catalog.main()
                (root / "research/swipe.html").write_text("stale")
                with self.assertRaises(SystemExit) as raised:
                    research_catalog.main()
            self.assertEqual(raised.exception.code, 1)

    def test_schema_sitemap_and_llms_txt_match_catalog(self):
        schema_data = json.loads(render_schema(self.catalog))
        self.assertEqual(schema_data["@type"], "CollectionPage")
        items = schema_data["mainEntity"]["itemListElement"]
        self.assertEqual(len(items), len(self.catalog["entries"]))
        self.assertEqual(
            items[0]["item"]["@id"],
            f"https://gsood.com/research/{self.entry['id']}/",
        )
        sitemap = render_sitemap(self.catalog)
        self.assertIn("<loc>https://gsood.com/</loc>", sitemap)
        self.assertIn("<loc>https://gsood.com/research/</loc>", sitemap)
        self.assertIn(
            f"<loc>https://gsood.com/research/{self.entry['id']}/</loc>", sitemap
        )
        self.assertIn(
            "<loc>https://gsood.com/research/papers/queue_shift.pdf</loc>", sitemap
        )
        llms = render_llms_txt(self.catalog)
        self.assertTrue(llms.startswith("# Gaurav Sood\n"))
        self.assertIn(
            f"https://gsood.com/research/{self.entry['id']}/",
            llms,
        )

    def test_dedicated_paper_pages_render_for_all_papers(self):
        template = (ROOT / "research/entry.template.html").read_text()
        pages = render_entry_pages(self.catalog, template)
        self.assertEqual(len(pages), len(self.catalog["entries"]))
        for rel_path, content in pages.items():
            self.assertEqual(content, (ROOT / rel_path).read_text())
            self.assertIn('<section class="citation-section">', content)
            self.assertIn('name="citation_title"', content)
        sample = copy.deepcopy(self.catalog)
        sample["entries"][0]["details"] = [
            {"heading": "Experimental Design", "body": ["Two field experiments."]}
        ]
        rendered = render_entry_pages(sample, template)
        first_page = rendered[f"research/{self.entry['id']}/index.html"]
        self.assertIn(
            '<h2><span class="catalog-heading">Experimental Design</span></h2>',
            first_page,
        )
        self.assertIn("Two field experiments.", first_page)

    def test_program_study_titles_and_return_links(self):
        catalog_titles = {e["id"]: e["title"] for e in self.catalog["entries"]}
        for section in self.catalog["sections"]:
            program = section.get("program_page")
            if not program:
                continue
            with self.subTest(section=section["id"]):
                slug = section["id"]
                content = (ROOT / "research" / slug / "index.html").read_text()
                title = html.escape(section["title"])
                self.assertIn(
                    f'<span aria-current="page">{title}</span></nav>', content
                )
                self.assertIn(f'<p>{html.escape(program["description"])}</p>', content)
                study_list = content.split('<section aria-labelledby="studies">', 1)[1]
                links = re.findall(r'<a href="\.\./([^/]+)/">([^<]+)</a>', study_list)
                expected = {
                    child["entry"]: catalog_titles[child["entry"]]
                    for child in section["children"]
                }
                self.assertCountEqual(
                    [(key, html.unescape(label)) for key, label in links],
                    expected.items(),
                )
                for key in expected:
                    entry = (ROOT / "research" / key / "index.html").read_text()
                    self.assertIn(
                        f'<a href="/research/{slug}/">{title}</a></nav>', entry
                    )

    def test_anchor_ids_are_unique_when_entry_appears_twice(self):
        generated = render(self.catalog, LIST)
        for entry in self.catalog["entries"]:
            self.assertEqual(
                generated.count(f'<details id="{entry["id"]}"'),
                1,
            )

    def test_rejects_duplicate_entry_and_resource_ids(self):
        self.catalog["entries"].append(copy.deepcopy(self.entry))
        with self.assertRaisesRegex(ValueError, "Duplicate entry"):
            validate_catalog(self.catalog)
        self.catalog["entries"].pop()
        self.entry["resources"].append(copy.deepcopy(self.entry["resources"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate resource"):
            validate_catalog(self.catalog)

    def test_rejects_broken_references(self):
        for field in ("primary_resource", "summary", "related_entries"):
            with self.subTest(field=field):
                catalog = copy.deepcopy(self.catalog)
                catalog["entries"][0][field] = {
                    "primary_resource": "missing",
                    "summary": [{"resource": "missing"}],
                    "related_entries": ["missing"],
                }[field]
                with self.assertRaisesRegex(ValueError, "Unknown"):
                    validate_catalog(catalog)
        self.catalog["sections"][0]["children"].append({"entry": "missing"})
        with self.assertRaisesRegex(ValueError, "Unknown section entry"):
            validate_catalog(self.catalog)

    def test_rejects_unsafe_urls_and_source_paths(self):
        resource = self.entry["resources"][0]
        resource["url"] = "javascript:alert(1)"
        with self.assertRaisesRegex(ValueError, "Unsupported resource URL"):
            validate_catalog(self.catalog)
        resource["url"] = "papers/partisan_vision.pdf"
        resource["source"] = {"repo": "owner/repo", "ref": "main", "path": "../x.pdf"}
        with self.assertRaisesRegex(ValueError, "Invalid source path"):
            validate_catalog(self.catalog)
        resource["url"] = "papers/../../x.pdf"
        with self.assertRaisesRegex(ValueError, "local papers"):
            validate_catalog(self.catalog)

    def test_rejects_duplicate_sync_destination(self):
        mapped = next(
            r for e in self.catalog["entries"] for r in e["resources"] if "source" in r
        )
        duplicate = copy.deepcopy(mapped)
        duplicate.update(id="duplicate", label="Duplicate")
        self.entry["resources"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "Duplicate sync destination"):
            validate_catalog(self.catalog)

    def test_title_and_url_edits_drive_output(self):
        self.entry["title"] = 'A < B & "quoted"'
        self.entry["resources"][0]["url"] = "https://example.org/?a=1&b=2"
        generated = render(self.catalog, LIST)
        self.assertIn("A &lt; B &amp; &quot;quoted&quot;", generated)
        self.assertIn("https://example.org/?a=1&amp;b=2", generated)
        self.assertNotIn("< B", generated)

    def test_coauthors_publication_and_relationships_render(self):
        self.entry["coauthors"] = ["First Author", "Second Author"]
        self.entry["publication"] = {"venue": "A & B", "year": 2026}
        related = self.catalog["entries"][1]
        self.entry["related_entries"] = [related["id"]]
        generated = render(self.catalog, LIST)
        self.assertIn("With First Author and Second Author.", generated)
        self.assertIn("<i>A &amp; B</i>, 2026.", generated)
        self.assertIn('<span class="supporting-label">Related:</span>', generated)
        self.assertEqual(generated.count(related["title"]), 2)

    def test_coauthor_punctuation_order_and_escaping(self):
        cases = [
            (["Zoe"], "With Zoe."),
            (["Zoe", "Alice"], "With Zoe and Alice."),
            (["Zoe", "Alice", "Bob"], "With Zoe, Alice, and Bob."),
            (["A < B", "C & D"], "With A &lt; B and C &amp; D."),
        ]
        for names, expected in cases:
            with self.subTest(names=names):
                self.entry["coauthors"] = names
                generated = render(self.catalog, LIST)
                self.assertIn(f"</a><br>{expected}", generated)

    def test_metadata_precedes_resources_and_is_not_repeated_in_related_links(self):
        self.entry["coauthors"] = ["Test Collaborator"]
        self.entry["publication"] = {"venue": "Test Journal", "year": 2026}
        self.entry["summary"] = [
            {"resource": self.entry["primary_resource"]},
            {"tag": "br"},
            "Supporting resources",
        ]
        self.catalog["entries"][1]["related_entries"] = [self.entry["id"]]
        generated = render(self.catalog, LIST)
        self.assertIn(
            "</a><br>With Test Collaborator.<br><i>Test Journal</i>, 2026."
            "<br>Supporting resources",
            generated,
        )
        self.assertEqual(generated.count("With Test Collaborator."), 1)

    def test_solo_entry_has_no_credit_line(self):
        self.entry.pop("coauthors", None)
        self.entry["summary"] = [{"resource": self.entry["primary_resource"]}]
        self.entry["publication"] = {"venue": "Test Journal", "year": 2026}
        generated = render(self.catalog, LIST)
        self.assertIn(
            f'{self.entry["title"]}</a><br><i>Test Journal</i>, 2026.</summary>',
            generated,
        )
        self.entry.pop("publication")
        generated = render(self.catalog, LIST)
        self.assertIn(f'{self.entry["title"]}</a></summary>', generated)

    def test_software_types_and_publication_dates(self):
        schema = json.loads((ROOT / "research/catalog.schema.json").read_text())
        validator = Draft202012Validator(
            schema["$defs"]["entry"] | {"$defs": schema["$defs"]},
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        entry = next(e for e in self.catalog["entries"] if e["kind"] == "software")
        validator.validate(entry | {"first_published": "2024-02-29"})
        for field in ({"first_published": "2025-02-29"}, {"software_type": "misc"}):
            self.assertFalse(validator.is_valid(entry | field))
        self.assertFalse(
            validator.is_valid({k: v for k, v in entry.items() if k != "software_type"})
        )
        self.assertFalse(validator.is_valid(self.entry | {"software_type": "package"}))
        for kind, (symbol, _) in research_catalog.SOFTWARE_ICONS.items():
            marked = entry | {"software_type": kind, "first_published": "2024-02-29"}
            line = research_catalog.entry_summary(marked, {})
            self.assertIn(symbol, line)
            self.assertRegex(line, r'🌱 </span><a [^>]*class="entry-title"')
            self.assertIn('hidden data-first-published="2024-02-29"', line)
        self.assertNotIn("🌱", research_catalog.entry_summary(entry, {}))

    def test_dataset_titles_have_one_catalog_icon(self):
        for entry in self.catalog["entries"]:
            if entry["kind"] == "dataset":
                line = research_catalog.entry_summary(entry, {})
                self.assertEqual(line.count('aria-label="Dataset"'), 1)
                self.assertEqual(line.count("💾"), 1)
                self.assertNotIn("📊", line)
                self.assertLess(line.index("💾"), line.index('class="entry-title"'))

    def test_rejects_invalid_coauthor_names(self):
        for name in ("Gaurav Sood", " ", " Alice", "Alice "):
            with self.subTest(name=name):
                self.entry["coauthors"] = [name]
                with self.assertRaisesRegex(ValueError, "collaborator names"):
                    validate_catalog(self.catalog)

    def test_schema_requires_structured_publications(self):
        schema = json.loads((ROOT / "research/catalog.schema.json").read_text())
        validator = Draft202012Validator(schema)
        cases = [
            ["Journal, 2026."],
            {"venue": "Journal"},
            {"venue": "Journal", "status": "accepted", "year": 2023},
            {"venue": "Journal", "year": 2026, "pages": "1-20"},
            {"type": "preprint", "venue": "arXiv", "year": 2026},
            {"venue": "Journal", "year": 2026, "arxiv": "2304.10660"},
        ]
        for publication in cases:
            with self.subTest(publication=publication):
                self.entry["publication"] = publication
                with self.assertRaises(ValidationError):
                    validator.validate(self.catalog)

    def test_publication_lines_follow_type(self):
        cases = [
            (
                {
                    "venue": "J",
                    "volume": "13",
                    "issue": "1",
                    "pages": "1–20",
                    "year": 2025,
                },
                "<i>J</i>, 13(1), 1–20, 2025.",
            ),
            ({"venue": "J", "volume": "4", "year": 2024}, "<i>J</i>, 4, 2024."),
            (
                {
                    "type": "chapter",
                    "venue": "Book",
                    "pages": "71–90",
                    "year": 2018,
                    "publisher": "Press",
                },
                "In <i>Book</i>, 71–90, 2018. Press.",
            ),
            (
                {
                    "type": "preprint",
                    "venue": "arXiv",
                    "arxiv": "2304.10660",
                    "year": 2023,
                },
                "arXiv:2304.10660, 2023.",
            ),
        ]
        for publication, expected in cases:
            with self.subTest(expected=expected):
                self.entry["publication"] = publication
                self.assertIn(expected, render(self.catalog, LIST))

    def test_accepted_article_has_no_publication_year(self):
        self.entry["publication"] = {"venue": "Test Journal", "status": "accepted"}
        validate_catalog(self.catalog)
        self.assertIn("Accepted at <i>Test Journal</i>.", render(self.catalog, LIST))
        bib = research_catalog.format_bibtex(self.entry)
        self.assertIn("note = {Accepted}", bib)
        self.assertNotIn("year =", bib)
        meta = research_catalog.render_scholar_meta(self.entry)
        self.assertIn("citation_journal_title", meta)
        self.assertNotIn("citation_publication_date", meta)
        cff = research_catalog.format_cff(self.entry, "owner/repo")
        self.assertIn("notes: Accepted", cff)
        self.assertNotIn("year:", cff)

    def test_citations_use_structured_fields_and_author_order(self):
        self.entry["coauthors"] = ["Ann Lee", "Floor van Maaren"]
        self.entry["site_author_position"] = 2
        self.entry["publication"] = {
            "type": "conference",
            "venue": "Proc & Co",
            "pages": "289–292",
            "year": 2019,
        }
        self.entry["publication_url"] = "https://doi.org/10.1/x"
        bibtex = research_catalog.format_bibtex(self.entry)
        self.assertTrue(bibtex.startswith("@inproceedings{"))
        self.assertIn("author = {Ann Lee and Gaurav Sood and Floor van Maaren}", bibtex)
        self.assertIn("booktitle = {Proc & Co}", bibtex)
        self.assertIn("pages = {289--292}", bibtex)
        meta = research_catalog.render_scholar_meta(self.entry)
        self.assertIn('name="citation_conference_title" content="Proc &amp; Co"', meta)
        self.assertIn('name="citation_firstpage" content="289"', meta)
        self.assertIn('name="citation_lastpage" content="292"', meta)
        self.assertLess(meta.index("Ann Lee"), meta.index("Gaurav Sood"))

    def test_citation_files_cover_published_replication_repositories(self):
        self.entry["kind"] = "paper"
        self.entry["coauthors"] = ["Ann Lee", "Floor van Maaren"]
        self.entry["site_author_position"] = 2
        self.entry["publication"] = {
            "venue": "Journal",
            "volume": "61",
            "issue": "1",
            "pages": "5–20",
            "year": 2017,
        }
        self.entry["publication_url"] = "https://doi.org/10.1111/ajps.12237"
        self.entry["resources"] += [
            {
                "id": "rep",
                "kind": "repository",
                "role": "replication",
                "url": "https://github.com/owner/rep/",
                "label": "Replication Materials",
            },
            {
                "id": "rel",
                "kind": "repository",
                "role": "related",
                "url": "https://github.com/owner/rel",
                "label": "Related",
            },
        ]
        files = research_catalog.citation_files(self.catalog)
        self.assertNotIn("owner/rel", files)
        cff = files["owner/rep"]
        self.assertIn("# Edit the catalog, not this file.", cff)
        names = re.findall(r'family-names: "([^"]+)"', cff)
        self.assertEqual(names, ["Lee", "Sood", "Maaren"] * 2)
        self.assertIn('name-particle: "van"', cff)
        for line in [
            "  type: article",
            '  journal: "Journal"',
            '  volume: "61"',
            '  issue: "1"',
            '  start: "5"',
            '  end: "20"',
            "  year: 2017",
            '  doi: "10.1111/ajps.12237"',
        ]:
            self.assertIn(line + "\n", cff)
        self.entry["publication"] = {
            "type": "preprint",
            "venue": "arXiv",
            "arxiv": "2304.10660",
            "year": 2023,
        }
        self.entry.pop("publication_url")
        cff = research_catalog.citation_files(self.catalog)["owner/rep"]
        self.assertIn('  doi: "10.48550/arXiv.2304.10660"\n', cff)
        self.entry.pop("publication")
        self.assertNotIn("owner/rep", research_catalog.citation_files(self.catalog))

    def test_repository_cannot_replicate_two_publications(self):
        repo = {
            "id": "rep",
            "kind": "repository",
            "role": "replication",
            "url": "https://github.com/owner/rep",
            "label": "Replication Materials",
        }
        for entry in self.catalog["entries"][:2]:
            entry["kind"] = "paper"
            entry["publication"] = {"venue": "Journal", "year": 2026}
            entry["resources"].append(dict(repo))
        with self.assertRaisesRegex(ValueError, "more than one publication"):
            research_catalog.citation_files(self.catalog)

    def test_catalog_credits_use_only_structured_coauthors(self):
        def text(nodes):
            return " ".join(
                node if isinstance(node, str) else text(node.get("children", []))
                for node in nodes
            )

        for entry in self.catalog["entries"]:
            with self.subTest(entry=entry["id"]):
                self.assertNotIn("authors", entry)
                self.assertNotRegex(text(entry["summary"]), r"\bWith\s")

    def test_deliberation_credits_preserve_collaborators_and_omit_site_owner(self):
        entries = {entry["id"]: entry for entry in self.catalog["entries"]}
        for entry_id in (
            "how-can-you-think-that-deliberation-and-the-learning-"
            "of-opposing-arguments",
            "deliberation-and-learning-evidence-from-deliberative-polls",
        ):
            self.assertEqual(
                entries[entry_id]["coauthors"],
                ["Robert C. Luskin", "James S. Fishkin"],
            )
        self.assertNotIn(
            "coauthors",
            entries[
                "steadier-not-closer-separating-convergence-from-"
                "crystallization-in-deliberative-polls"
            ],
        )

    def test_supporting_groups_preserve_items_and_order(self):
        self.entry["supporting"] = {
            "press": [["Coverage <one>"]],
            "related": [[{"resource": self.entry["primary_resource"]}, " A note"]],
        }
        generated = render(self.catalog, LIST)
        self.assertLess(
            generated.index('class="supporting-label">Related:'),
            generated.index('class="supporting-label">Press:'),
        )
        self.assertIn(" A note</span>", generated)
        self.assertIn('role="listitem">Coverage &lt;one&gt;</span>', generated)

    def test_rejects_unknown_supporting_resource(self):
        self.entry["supporting"] = {"related": [[{"resource": "missing"}]]}
        with self.assertRaisesRegex(ValueError, "Unknown inline resource"):
            validate_catalog(self.catalog)

    def test_source_mapping_is_read_from_resources(self):
        sources = paper_sources(self.catalog)
        self.assertEqual(
            sources["quota_elite_quality.pdf"],
            {
                "repo": "in-rolls/quota_elite_quality",
                "ref": "main",
                "path": "manuscript/main.pdf",
            },
        )
        self.assertEqual(sources["downloads_are_cheap.pdf"]["repo"], "recite/softverse")
        self.assertEqual(
            sources["partisan_vision.pdf"]["path"], "ms/partisan_vision.pdf"
        )

    def test_copied_pdf_needs_a_source_or_manual_reason(self):
        resource = next(
            r
            for e in self.catalog["entries"]
            for r in e["resources"]
            if r.get("url") == "papers/extreme_recall.pdf"
        )
        source = resource.pop("source")
        with self.assertRaisesRegex(ValueError, "source or sync note"):
            validate_catalog(self.catalog)
        resource["sync_note"] = "No author PDF is available."
        validate_catalog(self.catalog)
        resource["source"] = source
        with self.assertRaisesRegex(ValueError, "Conflicting source"):
            validate_catalog(self.catalog)

    def test_schema_rejects_unsupported_markup(self):
        import json

        from jsonschema import Draft202012Validator

        schema = json.loads((ROOT / "research/catalog.schema.json").read_text())
        self.entry["summary"].append({"tag": "script", "children": ["alert(1)"]})
        with self.assertRaises(ValidationError):
            Draft202012Validator(schema).validate(self.catalog)


if __name__ == "__main__":
    unittest.main()

from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from pathlib import Path

import build


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.paper = {"id": "test", "title": "A study", "authors": ["Rodrigo Carril"],
                      "state": "in-progress"}

    def validate(self, **fields):
        build.validate({"people": {}, "papers": [{**self.paper, **fields}]})

    def test_title_case_review(self):
        output = StringIO()
        with redirect_stdout(output):
            build.check_title_case([{**self.paper, "title": "Public services for the Long-term Unemployed"}])
            build.check_title_case([{**self.paper, "title": "Public Services for the Long-Term Unemployed"}])
        self.assertEqual(output.getvalue(), "Warning: check title case for test (services, term)\n")

    def test_real_catalog(self):
        catalog = json.loads(Path("papers.json").read_text(encoding="utf-8"))
        build.validate(catalog)
        ijio = next(p for p in catalog["papers"] if p["id"] == "drivers")
        self.assertEqual(ijio["authors"], ["Claudia Allende", "Juan Pablo Atal",
                         "Rodrigo Carril", "José Ignacio Cuesta", "Andrés González-Lira"])

    def test_migrated_entries_in_both_formats(self):
        data = build.parse_catalog(Path("papers.json").read_bytes())
        by_id = {p["id"]: p for p in data["papers"]}
        for key in ("drivers", "centralized"):
            html, tex = build.render({"papers": [by_id[key]], "people": data["people"]})
            for output in (html, tex):
                self.assertEqual(output.count("Juan Pablo Atal"), 1)
                self.assertLess(output.index("Juan Pablo Atal"), output.index("José Ignacio Cuesta"))
        for output in build.render(data):
            self.assertEqual(output.count("VoxDevLit"), 1)
            self.assertEqual(output.count("Kiel Report"), 1)

    def test_journal_doi_matches_citation(self):
        citation = {"doi": "10.1234/abc", "state": "published", "journal": "Example",
                    "published": "2026-02"}
        self.validate(**citation, resources={"Journal": "https://doi.org/10.1234/ABC"})
        with self.assertRaisesRegex(ValueError, "DOI"):
            self.validate(**citation, resources={"Journal": "https://doi.org/10.1234/xyz"})

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            build.validate({"people": {}, "papers": [self.paper, self.paper]})

    def test_invalid_facts(self):
        for fields in ({"editor": "Private"}, {"title": "<b>raw</b>"},
                       {"note": "/var/folders/ab/private-sample"},
                       {"note": r"\Volumes\private-sample\paper.pdf"},
                       {"authors": []}, {"state": "conditional"}, {"state": "submitted"},
                       {"state": "working", "draft": "2026-13", "link": "ok.pdf"},
                       {"state": "published", "journal": "J", "published": "2026-01",
                        "pages": "12–15", "article": "123"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.validate(**fields)

    def test_homepage_path_inside_https_url(self):
        self.validate(link="https://example.org/home/rodrigo/")
        self.validate(resources={"Link": "https://example.org/home/"})

    def test_unsafe_targets(self):
        for target in ("../secret.pdf", "/abs.pdf", "https://", "javascript:1",
                       "%2e%2e/file", "//external.org", "file:///x", "private.tex"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.validate(resources={"Link": target})

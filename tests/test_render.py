import unittest

import build


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.p = {"id": "sample", "authors": [build.OWNER], "title": "Sample",
                  "state": "conditional", "journal": "Journal X", "draft": "2025-01",
                  "decision": "2026-02", "link": "sample.pdf",
                  "resources": {"Appendix": "extra.pdf"}}
        self.data = {"people": {}, "papers": [self.p]}

    def render(self):
        build.validate(self.data)
        return build.render(self.data)

    def test_promote_and_publish(self):
        html, tex = self.render()
        self.assertIn("January 2025 draft", html)
        self.assertIn("February 2026", tex)
        self.assertNotIn("(with", tex)
        self.assertNotIn('class="authors"', html)
        self.p.update(state="accepted")
        html, tex = self.render()
        self.assertIn('id="working-papers"', html)
        self.assertNotIn('href="#working-papers"', html)
        self.assertNotIn("Working Papers", tex)
        self.assertNotIn("hidden", html)
        self.assertLess(html.index('id="working-papers"'), html.index("</section>"))
        self.assertEqual(tex.count("begin{itemize}"), 1)
        for out in (html, tex):
            self.assertEqual(out.count("Sample"), 1)
            self.assertIn("Forthcoming", out)
        self.p.update(state="published", published="2027-01", volume="45", pages="3–5")
        html, tex = self.render()
        for out in (html, tex):
            self.assertIn("3–5", out)
            self.assertNotIn("Forthcoming", out)
        self.assertIn('href="extra.pdf"', html)

    def test_new_working_paper(self):
        new = {"id": "new", "state": "in-progress", "title": "Old",
               "authors": ["José", build.OWNER]}
        self.data["papers"].append(new)
        self.data["people"]["José"] = {"url": "https://example.org/"}
        new.update(state="working", title="New & 5% #1_a", draft="2025-09", link="new.pdf")
        html, tex = self.render()
        self.assertLess(html.index("New &amp;"), html.index("Sample"))
        self.assertIn('href="https://example.org/">José', html)
        self.assertIn(r"New \& 5\% \#1\_a", tex)
        self.assertNotIn("Old", tex)
        self.assertIn('href="new.pdf"', html)

    def test_work_sib_links(self):
        project = {"id": "work-sib", "title": "Sample", "state": "in-progress",
                   "authors": [build.OWNER, "Matti Sarvimäki"],
                   "resources": {"AEA Registry": "https://example.org/trial"}}
        self.data["papers"] = [project]
        self.data["people"]["Matti Sarvimäki"] = {"url": "https://example.org/matti"}
        html, tex = self.render()
        self.assertIn("<h3>Sample</h3>", html)
        self.assertIn(r"\item Sample \\ (with Matti Sarvimäki)", tex)
        self.assertNotIn(r"\href", tex)
        self.assertNotIn("AEA Registry", tex)
        for label, url in [("AEA Registry", "https://example.org/trial"),
                           ("Matti Sarvimäki", "https://example.org/matti")]:
            self.assertIn(f'<a href="{url}">{label}</a>', html)
            self.assertEqual(html.count(url), 1)
            self.assertNotIn(url, tex)

    def test_markers(self):
        for source in ("", build.START, build.END + build.START,
                       build.START * 2 + build.END):
            with self.assertRaises(ValueError):
                build.replace_region(source, "new")
        source = "intro" + build.START + "old" + build.END + "footer"
        out = build.replace_region(source, "new")
        self.assertTrue(out.startswith("intro") and out.endswith("footer"))
        self.assertNotIn("old", out)

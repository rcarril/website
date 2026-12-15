import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import build

MASTER = r"""\documentclass{article}
\pdfinfoomitdate=1
\pdftrailerid{}
\newcommand{\CVBeforeOtherWriting}{}
\begin{document}
Research
\input{research.tex}
\end{document}
"""


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "site"
        self.cv = self.root.parent / "private"
        self.root.mkdir()
        self.cv.mkdir()
        self.master = self.cv / "carrilCV.tex"
        self.master.write_text(MASTER)
        (self.cv / "resume.cls").write_text("% fixture\n")
        self.page = self.root / "index.html"
        self.page.write_text('<a href="carrilCV.pdf">CV</a>' + build.START + build.END +
                             '</main><a href="#research">Research</a>')
        self.paper = {"id": "test", "title": "Sample", "authors": [build.OWNER],
                      "state": "in-progress", "resources": {"Text": "ref.txt"}}
        self.save_data()
        (self.root / "ref.txt").write_text("Sample citation")
        self.pdf = self.root / "carrilCV.pdf"
        self.local = self.cv / self.pdf.name
        self.receipt = self.root / ".git/cv-review.json"
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/gh-pages")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "user.name", "Local Test")
        self.git("config", "commit.gpgsign", "false")
        self.git("add", "index.html", "papers.json", "ref.txt")
        self.git("commit", "-qm", "Fixture")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def save_data(self):
        (self.root / "papers.json").write_text(json.dumps({"people": {}, "papers": [self.paper]}))

    def build(self):
        return build.build(self.root, self.cv)

    def outputs(self):
        return {p: p.read_bytes() for p in (self.local, self.pdf, self.page, self.cv / "research.tex")}


class BuildTests(Workspace):
    def test_cv_only_and_web_only(self):
        self.build()
        first = self.outputs()
        self.assertNotIn("Utrecht", build.pdf_text(self.pdf))
        self.master.write_text(MASTER.replace(r"\end{document}", "Utrecht\n" + r"\end{document}"))
        token = self.build()
        second = self.outputs()
        self.assertNotEqual(first[self.local], second[self.local])
        self.assertEqual(second[self.pdf], second[self.local])
        self.assertEqual(first[self.page], second[self.page])
        self.assertEqual(build.pdf_text(self.pdf).count("Utrecht"), 1)
        modified = self.pdf.stat().st_mtime_ns
        self.assertEqual(self.build(), token)
        self.assertEqual(self.outputs(), second)
        self.assertEqual(self.pdf.stat().st_mtime_ns, modified)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.git("diff", "--name-only", "--", "papers.json"), "")
        self.paper["resources"]["Web"] = "https://example.org"
        self.save_data()
        self.build()
        self.assertIn("example.org", self.page.read_text())
        self.assertEqual(self.pdf.read_bytes(), second[self.pdf])

    def test_invalid_inputs(self):
        self.build()
        before = self.outputs()
        for target in ("miss.pdf", "REF.txt", "bad.pdf"):
            (self.root / "bad.pdf").write_bytes(b"not a pdf")
            self.paper["link"] = target
            self.save_data()
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.build()
            self.assertFalse(self.receipt.exists())
        self.assertEqual(self.outputs(), before)
        del self.paper["link"]
        self.save_data()
        self.page.write_text(self.page.read_text() + '<a href="#missing">Broken</a>')
        with self.assertRaises(ValueError):
            self.build()
        self.page.write_bytes(before[self.page])
        conflict = self.cv / "carrilCV (Copia en conflicto).tex"
        conflict.write_text(MASTER)
        with self.assertRaises(ValueError):
            self.build()
        conflict.unlink()
        self.master.write_text(MASTER.replace("Research", r"\MissingCommand"))
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.outputs(), before)

    def test_corrupt_pdf_with_valid_header(self):
        self.build()
        before = self.outputs()
        self.paper["link"] = "broken.pdf"
        (self.root / "broken.pdf").write_bytes(b"%PDF-1.6\ninvalid\n%%EOF")
        self.save_data()
        with self.assertRaisesRegex(ValueError, "broken.pdf"):
            self.build()
        self.assertEqual(self.outputs(), before)
        self.assertFalse(self.receipt.exists())

    def test_bibliography_does_not_expose_local_files(self):
        for citation in (r'@article{key, file={/Users/test/private.pdf}}',
                         r'@article{key, file={C:\papers\draft.pdf}}',
                         r'@article{key, note={file:///Volumes/work/paper.pdf}}'):
            (self.root / "ref.txt").write_text(citation)
            with self.subTest(citation=citation), self.assertRaisesRegex(ValueError, "ref.txt"):
                self.build()
        (self.root / "ref.txt").write_text(r"@article{key, url={https://example.org/home/}}")
        self.build()

    def test_failed_install_restores_outputs(self):
        self.build()
        before = self.outputs()
        self.paper["title"] = "Different"
        self.save_data()
        replace = os.replace
        calls = []

        def interrupt(source, dest):
            calls.append(dest)
            if len(calls) == 3:
                raise OSError("disk full")
            replace(source, dest)

        with patch("os.replace", side_effect=interrupt), self.assertRaisesRegex(OSError, "disk full"):
            self.build()
        self.assertGreaterEqual(len(calls), 3)
        self.assertEqual(self.outputs(), before)
        self.assertFalse(self.receipt.exists())

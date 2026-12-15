import subprocess
import tempfile
import unittest
from pathlib import Path


class MetadataTests(unittest.TestCase):
    def check_pdf(self, path, safe):
        scan = subprocess.run(["texlua", "pdf_metadata.lua", str(path)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertNotIn(b"private-sample", scan.stdout)
        self.assertEqual(scan.returncode == 0, safe, scan.stdout)
        if not safe and path.read_bytes().startswith(b"%PDF-"):
            self.assertIn(b"Local path in PDF metadata", scan.stdout)

    def test_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "sample.pdf"
            pdf.write_bytes(b"Malformed")
            self.check_pdf(pdf, False)
            for field, safe in (
                (r"\pdfinfo{/Title (Public paper)}", True),
                (r"\pdfinfo{/Title <FEFF" + r"C:\Users\private-sample".encode(
                    "utf-16-be").hex() + ">}", False),
                (r"\pdfinfo{/Subject (file:///Volumes/work/private-sample/memo)}", False),
                (r"\pdfinfo{/Title (/var/folders/ab/private-sample)}", False),
                (r"\pdfinfo{/Title (https://example.org/home/research)}", True),
                (r"\pdfcatalog{/FileSpec << /Type /Filespec /F (/Users/private-sample/a.pdf) >>}", False),
                (r"\pdfcatalog{/FileSpec << /Type /Filespec /UF (/home/private-sample/a.pdf) >>}", False),
                (r"\pdfcatalog{/OpenAction << /S /URI /URI (file:///tmp/private-sample) >>}", False),
                (r"\pdfcatalog{/OpenAction << /S /URI /URI (https://example.org/home/) >>}", True),
                (r"\immediate\pdfobj{(file:///tmp/private-sample)}"
                 r"\pdfcatalog{/OpenAction << /S /URI /URI \the\pdflastobj\space 0 R >>}", False),
                (r"\pdfcatalog{/FileSpec << /Type /Filespec /F (paper.pdf) >>}", True),
                (r"\immediate\pdfobj stream attr {/Type /Metadata /Subtype /XML}"
                 r"{<file>/home/private-sample</file>}"
                 r"\pdfcatalog{/Metadata \the\pdflastobj\space 0 R}", False),
                (r"\setbox0=\hbox{Figure}\pdfxform attr "
                 r"{/PTEX.FileName (/Users/private-sample/plot.pdf)}0"
                 r"\pdfrefxform\pdflastxform", False),
            ):
                with self.subTest(field=field):
                    (Path(folder) / "sample.tex").write_text(field + r" Paper\bye")
                    subprocess.run(["pdftex", "-no-shell-escape", "-halt-on-error",
                                    "sample.tex"], cwd=folder, stdout=subprocess.PIPE,
                                   check=True)
                    self.check_pdf(pdf, safe)

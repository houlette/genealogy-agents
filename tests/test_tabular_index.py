"""Tests for tools/tabular_index.py running-year inheritance and FAN co-occurrence queries."""
import os
import tempfile
import unittest

import support

TREE = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Solomon /Eagle/
1 SEX M
0 TRLR
"""

CONFIG = {
    "root": "@I1@",
    "surname_variants": [
        ["Eagle", "Agle", "Eckel"],
        ["File", "Pfeil", "Feil"],
    ],
    "communities": [
        {
            "id": "rowan-cabarrus-nc",
            "name": "Rowan and Cabarrus Counties, NC",
            "places": ["Rowan"],
            "surnames": ["Eagle", "File", "Trexler", "Boger"],
        }
    ],
}


class TabularIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp_obj = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_obj.cleanup)
        self.tmp = self.tmp_obj.name
        support.make_project(self.tmp, tree=TREE, config=CONFIG, images=())

    def test_build_tracks_running_year_and_queries_co_occurrences(self):
        p1 = os.path.join(self.tmp, "sources", "Organ-typescript-DGS007894547-img111.ocr.txt")
        p2 = os.path.join(self.tmp, "sources", "Organ-typescript-DGS007894547-img112.ocr.txt")
        with open(p1, "w", encoding="utf-8") as fh:
            fh.write(
                "Born | Child | Bapt. | Parents | Sponsors\n"
                "Oct. 16, 1807 | Catharine | Nov. 22, 1807 | Joh. Schmidt | Geo. Eckel\n"
                "Dec. 2 | Polly | Feb. 28 | Ge. Eckel | Phil. Feil\n"
            )
        with open(p2, "w", encoding="utf-8") as fh:
            fh.write(
                "June 13, 1811 | Solomon | Sept. 8 | Ge. Eckel | Peter Drexler\n"
            )

        out_tsv = os.path.join(self.tmp, "sources", "organ-index.tsv")
        rb = support.run(
            self.tmp, "tools/tabular_index.py", "build",
            "--glob", "sources/Organ-typescript-*.ocr.txt",
            "--out", out_tsv,
            "--community", "rowan-cabarrus-nc",
            "--key", "DGS007894547",
        )
        self.assertEqual(rb.returncode, 0, rb.stderr)
        self.assertIn("2 source(s) -> 4 rows", rb.stdout)

        # Polly row ('Dec. 2') should inherit running year 1807 from the row above
        rq = support.run(
            self.tmp, "tools/tabular_index.py", "query", out_tsv,
            "--surname", "File", "--year", "1807-1808",
        )
        self.assertEqual(rq.returncode, 0, rq.stderr)
        self.assertIn("[1807]", rq.stdout)
        self.assertIn("Polly", rq.stdout)

        # Co-occurrences should return the Polly row (Eagle + File) and Solomon row (Eagle + Trexler via Drexler)
        rco = support.run(
            self.tmp, "tools/tabular_index.py", "query", out_tsv,
            "--community", "rowan-cabarrus-nc", "--co-occurrences",
        )
        self.assertEqual(rco.returncode, 0, rco.stderr)
        self.assertIn("2 row(s)", rco.stdout)
        self.assertIn("Eagle, File", rco.stdout)
        self.assertIn("Eagle, Trexler", rco.stdout)

    def test_pdf_tracks_page_numbers_and_warns_on_sparse_pages(self):
        # Build a minimal valid 2-page PDF: page 1 has >40 chars of text, page 2 is blank/image-only
        pdf_path = os.path.join(self.tmp, "sources", "mccubbins-boger.pdf")
        _write_two_page_pdf(
            pdf_path,
            "1855 Dec 21 Division of Daniel Boger Panther Creek land lot 1 to Solomon Eagle commissioner",
            "",
        )
        out_tsv = os.path.join(self.tmp, "sources", "mccubbins.tsv")
        rb = support.run(
            self.tmp, "tools/tabular_index.py", "build",
            "--glob", "sources/mccubbins-boger.pdf",
            "--out", out_tsv,
            "--community", "rowan-cabarrus-nc",
            "--no-film-ocr",
        )
        self.assertEqual(rb.returncode, 0, rb.stderr)
        self.assertIn("WARNING tabular_index: 1 sparse/image-only PDF page(s)", rb.stderr)
        self.assertIn("sources/mccubbins-boger.pdf: pp. 2", rb.stderr)
        with open(out_tsv, encoding="utf-8") as fh:
            tsv_txt = fh.read()
        self.assertIn("sources/mccubbins-boger.pdf\t1\t1855\t1\tBoger,Eagle", tsv_txt)


def _write_two_page_pdf(path, page1_text, page2_text):
    """Write a minimal valid 2-page PDF without requiring external libraries."""
    def _esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    s1 = f"BT /F1 12 Tf 50 700 Td ({_esc(page1_text)}) Tj ET".encode("latin-1") if page1_text else b""
    s2 = f"BT /F1 12 Tf 50 700 Td ({_esc(page2_text)}) Tj ET".encode("latin-1") if page2_text else b""
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >> endobj\n",
        b"4 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >> endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"6 0 obj << /Length {len(s1)} >> stream\n".encode("latin-1") + s1 + b"\nendstream endobj\n",
        f"7 0 obj << /Length {len(s2)} >> stream\n".encode("latin-1") + s2 + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    with open(path, "wb") as fh:
        fh.write(out)


if __name__ == "__main__":
    unittest.main()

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


if __name__ == "__main__":
    unittest.main()

"""Tests for tools/film_ocr.py shared archive frame OCR index and community multi-surname search."""
import json
import os
import tempfile
import unittest

import support

TREE = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME John /Trexler/
1 SEX M
0 TRLR
"""

CONFIG = {
    "root": "@I1@",
    "surname_variants": [
        ["Trexler", "Traxler", "Drexler"],
        ["Ribelin", "Riblin", "Robling"],
        ["File", "Pfeil", "Foil"],
    ],
    "crosswalk": [["DGS008100624", "DGS007894547"]],
    "communities": [
        {
            "id": "rowan-cabarrus-nc",
            "name": "Rowan and Cabarrus Counties, NC",
            "places": ["Rowan", "Cabarrus"],
            "surnames": ["Trexler", "Ribelin", "Benson", "File"],
            "shared_sources": ["DGS007640160", "DGS007894547"],
        }
    ],
}


class FilmOcrTest(unittest.TestCase):
    def setUp(self):
        self.tmp_obj = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_obj.cleanup)
        self.tmp = self.tmp_obj.name
        support.make_project(self.tmp, tree=TREE, config=CONFIG)

    def test_backfill_infers_keys_and_searches_community_surnames_at_once(self):
        # Worker 1: older scan1.jsonl style ({"n": ..., "t": ...}) linked by dossier
        wdir = os.path.join(self.tmp, "scratch", "claude-on-220")
        os.makedirs(wdir, exist_ok=True)
        with open(os.path.join(wdir, "scan1.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"n": 946, "t": "||\nOrdered that Henderson Benson be bound; account of estate filed.\nFeedback"}) + "\n")
            f.write(json.dumps({"n": 948, "t": "||\nExecutor Lewis Roblin qualified; Philip Foil surety.\nFeedback"}) + "\n")
            f.write(json.dumps({"n": 957, "t": "||\nJohn Ketcheys heirs vs John Trexler & others Petition for Partition.\nFeedback"}) + "\n")
        with open(os.path.join(self.tmp, "sources", "2026-12-02-minutes-on-220.md"), "w", encoding="utf-8") as f:
            f.write("Read Rowan minutes DGS 007640160 into scratch/claude-on-220/scan1.jsonl.\n")

        # Worker 2: .ocr.txt under crosswalked Organ film
        with open(os.path.join(self.tmp, "sources", "1808-Organ-DGS008100624-img111.ocr.txt"), "w", encoding="utf-8") as f:
            f.write("Dec. 2, 1807 Polly Ge. Eckel Joh. Schmidt Draxler Traxler\n")

        r_bf = support.run(self.tmp, "tools/film_ocr.py", "backfill")
        self.assertEqual(r_bf.returncode, 0, r_bf.stderr)
        self.assertIn("indexed 4 frames from 2 files", r_bf.stdout)

        r_cov = support.run(self.tmp, "tools/film_ocr.py", "coverage")
        self.assertEqual(r_cov.returncode, 0, r_cov.stderr)
        self.assertIn("DGS007640160", r_cov.stdout)
        self.assertIn("946, 948, 957", r_cov.stdout)

        # Community-wide search catches Benson, Ribelin (via Robling), File (via Foil), and Trexler,
        # while ignoring lowercase 'file'/'filed'
        r_sr = support.run(self.tmp, "tools/film_ocr.py", "search", "--community", "rowan-cabarrus-nc", "--key", "DGS007640160")
        self.assertEqual(r_sr.returncode, 0, r_sr.stderr)
        self.assertIn("3 matching frame(s)", r_sr.stdout)
        self.assertIn("img 946 [Benson]", r_sr.stdout)
        self.assertNotIn("[File]", r_sr.stdout.splitlines()[1])  # 'filed' on 946 is lowercase verb, not surname File
        self.assertIn("Ribelin", r_sr.stdout)
        self.assertIn("File", r_sr.stdout)  # Philip Foil on 948
        self.assertIn("img 957 [Trexler]", r_sr.stdout)

        # Crosswalk-aware search: querying DGS007894547 finds frame stored under DGS008100624
        r_xw = support.run(self.tmp, "tools/film_ocr.py", "search", "--surname", "Trexler", "--key", "DGS007894547")
        self.assertEqual(r_xw.returncode, 0, r_xw.stderr)
        self.assertIn("DGS008100624 img 111", r_xw.stdout)


if __name__ == "__main__":
    unittest.main()

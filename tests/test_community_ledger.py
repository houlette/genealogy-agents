"""Tests for tools/community_ledger.py across American tract ledgers and European village ledgers."""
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
0 @I2@ INDI
1 NAME Peter /Trexler/
1 SEX M
0 @I3@ INDI
1 NAME Elizabeth /Morgan/
1 SEX F
0 TRLR
"""

CONFIG = {
    "root": "@I1@",
    "surname_variants": [
        ["Trexler", "Traxler", "Drexler"],
        ["Pool", "Poole", "Vanpool"],
    ],
    "communities": [
        {
            "id": "rowan-cabarrus-nc",
            "name": "Rowan and Cabarrus Counties, NC",
            "places": ["Rowan", "Cabarrus"],
            "surnames": ["Trexler", "Morgan", "Pool", "Eller", "Ketchey"],
            "ledger": "sources/community-ledger-rowan-nc.json",
        }
    ],
}


class CommunityLedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp_obj = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_obj.cleanup)
        self.tmp = self.tmp_obj.name
        support.make_project(
            self.tmp,
            tree=TREE,
            config=CONFIG,
            images=("sources/1813-deed-Peter-Trexler.jpg",),
            image_size=(20, 20),
        )

    def _write_ledger(self, obj, filename="sources/community-ledger-rowan-nc.json"):
        path = os.path.join(self.tmp, filename)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2)
        return path

    def test_summary_homonyms_overlap_and_check_clean(self):
        # Also test S3 manifest-only file resolution
        with open(os.path.join(self.tmp, "sources-manifest.tsv"), "w", encoding="utf-8") as mf:
            mf.write("sources/1816-ketchey-partition.jpg\t1024\tabc123\n")

        ledger = {
            "community": "rowan-cabarrus-nc",
            "name": "Rowan and Cabarrus Counties, NC",
            "measure_unit": "acres",
            "candidates": [
                {
                    "id": "@I2@",
                    "name": "Peter Trexler (Elder)",
                    "surname": "Trexler",
                    "status": "ancestor",
                    "birth": "BEF 1765",
                    "death": "BET 1813 AND 1814",
                    "residence": "Panther Creek",
                    "literacy": "mark:PT",
                    "signature_crops": ["sources/1813-deed-Peter-Trexler.jpg"],
                },
                {
                    "id": "rival:peter-trexler-1837",
                    "name": "Peter Trexler of Second Creek",
                    "surname": "Trexler",
                    "status": "rival_eliminated",
                    "birth": "ABT 1770",
                    "death": "JUN 1837",
                    "residence": "Second Creek",
                    "literacy": "signs_english",
                },
                {
                    "id": "rival:george-eagle-sr",
                    "name": "George Eagle Sr.",
                    "surname": "Eagle",
                    "status": "rival_open",
                    "residence": "Dutch Buffalo Creek",
                    "literacy": "mark:X",
                    "deciding_records": ["Rowan heirs deed 1826-1835"],
                },
            ],
            "parcels": [
                {
                    "id": "panther-546",
                    "label": "Elder Peter Trexler Panther Creek tract",
                    "owner": "@I2@",
                    "measure": 546,
                    "unit": "acres",
                    "neighbors": ["Mathias Frick", "George Bame", "John Eller"],
                    "transfers": [
                        {
                            "date": "1813-05-10",
                            "type": "gift_deed",
                            "from": "@I2@",
                            "to": "@I1@",
                            "measure": 346,
                            "literacy": "mark:PT",
                            "cite": "sources/1813-deed-Peter-Trexler.jpg",
                        }
                    ],
                },
                {
                    "id": "ketchey-118",
                    "label": "John Ketchey Sr. 118-acre tract",
                    "measure": 118,
                    "unit": "acres",
                    "neighbors": ["Mathias Frick", "Jacob Vanpool"],
                    "transfers": [],
                },
            ],
            "fiscal_series": [
                {
                    "year": 1804,
                    "district": "Capt. Creson's Co.",
                    "person_raw": "Trexler Peter",
                    "candidate_id": "@I2@",
                    "measure": 546,
                    "neighbors": ["Jacob Vanpool", "John Eller"],
                }
            ],
            "associates": [
                {
                    "date": "1816-08-24",
                    "event_type": "partition_suit",
                    "principal": "@I1@",
                    "associate": "John Ketchey Sr. heirs",
                    "role": "co-defendant",
                    "cite": "sources/1816-ketchey-partition.jpg",
                }
            ],
        }
        self._write_ledger(ledger)

        r_chk = support.run(self.tmp, "tools/community_ledger.py", "check")
        self.assertEqual(r_chk.returncode, 0, r_chk.stdout + r_chk.stderr)
        self.assertIn("0 error(s)", r_chk.stdout)
        self.assertIn("untraced remainder of 200 acres", r_chk.stdout)

        r_sum = support.run(self.tmp, "tools/community_ledger.py", "summary")
        self.assertEqual(r_sum.returncode, 0)
        self.assertIn("546 acres - 346 conveyed = 200 acres still untraced", r_sum.stdout)
        self.assertIn("rival:george-eagle-sr", r_sum.stdout)

        r_hom = support.run(self.tmp, "tools/community_ledger.py", "homonyms", "--surname", "Drexler")
        self.assertEqual(r_hom.returncode, 0)
        self.assertIn("Peter Trexler (Elder)", r_hom.stdout)
        self.assertIn("Peter Trexler of Second Creek", r_hom.stdout)

        r_ov = support.run(self.tmp, "tools/community_ledger.py", "overlap")
        self.assertEqual(r_ov.returncode, 0)
        self.assertIn("'frick': panther-546 (Mathias Frick), ketchey-118 (Mathias Frick)", r_ov.stdout)
        self.assertIn("1804 Capt. Creson's Co.: Eller, Pool, Trexler", r_ov.stdout)
        self.assertIn("Ketchey", r_ov.stdout)

    def test_check_flags_missing_id_missing_file_and_literacy_mismatch(self):
        ledger = {
            "community": "rowan-cabarrus-nc",
            "candidates": [
                {"id": "@I999@", "name": "Ghost Person", "literacy": "signs_english"},
                {"id": "@I2@", "name": "Peter Trexler", "literacy": "signs_english"},
            ],
            "parcels": [
                {
                    "id": "p1",
                    "owner": "@I2@",
                    "transfers": [
                        {
                            "date": "1813-05-10",
                            "type": "deed",
                            "from": "@I2@",
                            "to": "@I1@",
                            "literacy": "mark:X",
                            "cite": "sources/does-not-exist.jpg",
                        }
                    ],
                }
            ],
        }
        self._write_ledger(ledger)
        r_chk = support.run(self.tmp, "tools/community_ledger.py", "check")
        self.assertEqual(r_chk.returncode, 1)
        self.assertIn("GEDCOM ID @I999@ does not exist", r_chk.stdout)
        self.assertIn("cited file sources/does-not-exist.jpg not found", r_chk.stdout)
        self.assertIn("literacy mismatch for @I2@", r_chk.stdout)


if __name__ == "__main__":
    unittest.main()

"""Tests for zero-LLM browser bridge recipes (preflight, fs_film_scan, ancestry_film_strip)."""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BRIDGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "browser_bridge")
RECIPES_DIR = os.path.join(BRIDGE_DIR, "recipes")
for _d in (BRIDGE_DIR, RECIPES_DIR):
    if _d not in sys.path:
        sys.path.insert(0, _d)

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

import ancestry_film_strip  # noqa: E402
import client  # noqa: E402
import fs_film_scan  # noqa: E402
import preflight  # noqa: E402


class FakeHTTPResp:
    def __init__(self, body, status=200):
        self._raw = json.dumps(body).encode("utf-8") if isinstance(body, dict) else body
        self.status = status

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class PreflightTests(unittest.TestCase):
    def test_preflight_passes_when_bridge_ready_and_site_free(self):
        with mock.patch.object(preflight.urllib.request, "urlopen", return_value=FakeHTTPResp({"status": "ok", "version": 2})), \
                mock.patch.object(client, "claims", return_value={"sites": {}}), \
                mock.patch.object(client, "get_pages", return_value=[{"id": 1, "url": "https://www.familysearch.org/en/"}]), \
                mock.patch.object(preflight, "probe_external_url", return_value=(True, "HTTP 200")):
            rep = preflight.run_preflight(sites=["familysearch"], urls=["https://archives.orne.fr/"])
        self.assertTrue(rep["ok"], rep)

    def test_preflight_flags_signed_out_and_competing_claim(self):
        with mock.patch.object(preflight.urllib.request, "urlopen", return_value=FakeHTTPResp({"status": "ok", "version": 2})), \
                mock.patch.object(client, "claims", return_value={"sites": {"ancestry": {"agent": "other-worker"}}}), \
                mock.patch.object(client, "get_pages", return_value=[
                    {"id": 2, "url": "https://ident.familysearch.org/cis-web/oauth2/v3/authorization"}
                ]):
            rep = preflight.run_preflight(sites=["familysearch", "ancestry"], agent="me")
        self.assertFalse(rep["ok"])
        failed = {c["check"]: c["detail"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("site:familysearch", failed)
        self.assertIn("signed out", failed["site:familysearch"])
        self.assertIn("site:ancestry", failed)
        self.assertIn("other-worker", failed["site:ancestry"])


class FsFilmScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_enforces_20s_interval_writes_jsonl_and_halts_on_rate_limit(self):
        sleeps = []
        states = [
            {"ok": True},
            {"url": "https://www.familysearch.org/ark:/61903/3:1:AAA", "shown_image": "10", "text": "Index: Peter Trexler 1795"},
            {"ok": True},
            {"url": "https://www.familysearch.org/ark:/61903/3:1:BBB", "shown_image": "11", "text": "Pardon Our Interruption"},
        ]
        with mock.patch.object(client, "claim", return_value=7), \
                mock.patch.object(client, "evaluate", side_effect=states), \
                mock.patch.object(client, "release") as rel:
            summary = fs_film_scan.scan_range(
                "https://www.familysearch.org/ark:/61903/3:1:AAA?grid=on",
                10, 12, self.tmp.name,
                match_re=fs_film_scan.re.compile("Trexler"),
                interval=5.0,  # should be clamped up to >=20.0s
                sleep_fn=sleeps.append,
            )
        rel.assert_called_once_with("familysearch")
        self.assertIn(20.0, sleeps)
        self.assertEqual(summary["scanned"], 1)
        self.assertEqual(summary["hits"], [10])
        self.assertIn("pardon our interruption", summary["halted"])
        with open(summary["jsonl"], encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["matched"])

    def test_detects_duplicate_sha256_stale_viewer_download(self):
        img1 = os.path.join(self.tmp.name, "dl1.jpg")
        img2 = os.path.join(self.tmp.name, "dl2.jpg")
        for p in (img1, img2):
            with open(p, "wb") as f:
                f.write(b"identical-stale-image-bytes")
        states = [
            {"ok": True},
            {"url": "https://www.familysearch.org/ark:/61903/3:1:A", "shown_image": "1", "text": "Trexler"},
            {"ok": True},
            {"url": "https://www.familysearch.org/ark:/61903/3:1:B", "shown_image": "2", "text": "Trexler"},
        ]
        with mock.patch.object(client, "claim", return_value=7), \
                mock.patch.object(client, "evaluate", side_effect=states), \
                mock.patch.object(client, "download_fs", side_effect=[{"path": img1}, {"path": img2}]), \
                mock.patch.object(client, "release"):
            summary = fs_film_scan.scan_range(
                "https://www.familysearch.org/ark:/61903/3:1:A",
                1, 2, os.path.join(self.tmp.name, "out"),
                match_re=fs_film_scan.re.compile("Trexler"),
                download_prefix="test",
                sleep_fn=lambda _: None,
            )
        self.assertIn("duplicate SHA-256", summary["halted"])
        self.assertFalse(os.path.exists(img2))

    def test_persists_frames_to_film_ocr_db_and_tracks_hits_by_term(self):
        import film_ocr
        db_path = os.path.join(self.tmp.name, "film_ocr.sqlite")
        term_map, rx = film_ocr.build_term_matcher(
            community={"surnames": ["Trexler", "Benson"]}, expand_variants=False
        )
        states = [
            {"ok": True},
            {"url": "https://www.familysearch.org/ark:/61903/3:1:A", "shown_image": "5", "text": "Henderson Benson bound"},
            {"ok": True},
            {"url": "https://www.familysearch.org/ark:/61903/3:1:B", "shown_image": "6", "text": "Peter Trexler and Levin Benson"},
        ]
        with mock.patch.object(client, "claim", return_value=7), \
                mock.patch.object(client, "evaluate", side_effect=states), \
                mock.patch.object(client, "release"):
            summary = fs_film_scan.scan_range(
                "https://www.familysearch.org/ark:/61903/3:1:A",
                5, 6, os.path.join(self.tmp.name, "scan_out"),
                match_re=rx, sleep_fn=lambda _: None,
                source_key="DGS007640160", index_db=db_path, term_map=term_map,
            )
        self.assertEqual(summary["hits"], [5, 6])
        self.assertEqual(summary["hits_by_term"], {"Benson": [5, 6], "Trexler": [6]})
        cov = film_ocr.coverage_summary(db_path, key="DGS007640160")
        self.assertEqual(cov[0]["frames"], 2)
        self.assertEqual(cov[0]["spans"], "5-6")


@unittest.skipIf(Image is None, "Pillow missing")
class AncestryFilmStripTests(unittest.TestCase):
    def test_builds_contact_strips_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            inputs = []
            for idx in range(5):
                p = os.path.join(tmp, f"005544758_{440 + idx:05d}.jpg")
                Image.new("RGB", (1000, 1200), (240, 235, 220)).save(p)
                inputs.append(p)
            out_dir = os.path.join(tmp, "strips")
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = ancestry_film_strip.main(["--out-dir", out_dir, "--per-strip", "3", "--inputs", *inputs])
            self.assertEqual(rc, 0)
            manifest = json.load(open(os.path.join(out_dir, "manifest.json"), encoding="utf-8"))
            self.assertEqual(len(manifest["strips"]), 2)
            self.assertEqual(len(manifest["strips"][0]["panels"]), 3)
            self.assertTrue(os.path.exists(manifest["strips"][0]["strip"]))


if __name__ == "__main__":
    unittest.main()

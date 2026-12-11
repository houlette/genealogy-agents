"""Tests of tools/build_site.py, the family website builder.

The pure functions are tested directly. The build is run as a subprocess
against a throwaway project made from the fictional fixture tree, with extra
events, images, stories and settings added per test, and its two outputs are
read back: site/data/public.json (what every approved reader may load) and
private/private.json (read only by the sign-in app). Most of these tests are
about privacy: living people must never reach the public data.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support

import build_site as bs

try:
    import markdown  # noqa: F401
    from PIL import Image  # noqa: F401
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False

# Ludwig Brandt (I11) is the only person in the fixture who is neither living
# nor "recent" (he has no living child or grandchild), so his details are public.
LUDWIG_EXTRA = """1 DEAT
2 DATE 1990
1 OCCU brickmaker
1 RESI
2 DATE 1900
2 PLAC Springfield, Ohio, USA
2 SOUR 1900 US census, NARA T623, Springfield, sheet 4, line 12, with image (sources/1900-06-census-Springfield-Ludwig-Brandt.jpg)
2 NOTE Evidence: direct, original. Census enumeration.
1 RESI
2 DATE 1940
2 PLAC Springfield, Ohio, USA
2 SOUR 1940 US census, NARA T627, Springfield, sheet 2, with image (sources/1940-04-census-Springfield-Ludwig-Brandt.jpg)
2 NOTE Evidence: direct, original. Census enumeration.
1 BURI
2 DATE 1990
2 PLAC Springfield, Ohio, USA
2 SOUR Find a Grave memorial 2, online tree, lead only, with image (sources/1990-headstone-Springfield-Ludwig-Brandt.jpg)
2 NOTE Evidence: lead only. Memorial text.
1 NOTE A research note about Ludwig.
1 FAMS @F5@"""

LUDWIG_IMAGES = ("sources/1900-06-census-Springfield-Ludwig-Brandt.jpg",
                 "sources/1940-04-census-Springfield-Ludwig-Brandt.jpg",
                 "sources/1990-headstone-Springfield-Ludwig-Brandt.jpg")

RIGHTS = {"show": ["\\bUS census\\b", "\\bNARA\\b", "Find a Grave"], "never": ["Find a Grave"]}


def tree_with_ludwig():
    text = support.fixture_text()
    old = "1 DEAT\n2 DATE 1990\n1 FAMS @F5@"
    assert old in text
    return text.replace(old, LUDWIG_EXTRA)


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text))


def site_project(tmp, tree=None, site=None, rights=RIGHTS, extra_images=(), files=None):
    """A project with the front end copied in, ready for build_site.py."""
    support.make_project(tmp, tree=tree if tree is not None else tree_with_ludwig(),
                         config={"owner": "Alex", "root": "@I1@", "living_cutoff": 1926},
                         images=(support.ERNST_IMAGE, *LUDWIG_IMAGES, *extra_images))
    os.makedirs(os.path.join(tmp, "site-src"), exist_ok=True)
    for name in ("index.html", "app.js", "style.css"):
        shutil.copy(os.path.join(support.FRAMEWORK, "site-src", name), os.path.join(tmp, "site-src", name))
    v_src = os.path.join(support.FRAMEWORK, "site-src", "vendor")
    if os.path.isdir(v_src):
        shutil.copytree(v_src, os.path.join(tmp, "site-src", "vendor"), dirs_exist_ok=True)
    if rights is not None:
        write(os.path.join(tmp, "site-src", "rights.json"), rights)
    if site is not None:
        write(os.path.join(tmp, "site-src", "site.json"), site)
    for rel, text in (files or {}).items():
        write(os.path.join(tmp, rel), text)
    return tmp


def build(project, *args):
    return support.run(project, "tools/build_site.py", *args)


def outputs(project):
    with open(os.path.join(project, "site", "data", "public.json"), encoding="utf-8") as f:
        pub = json.load(f)
    with open(os.path.join(project, "private", "private.json"), encoding="utf-8") as f:
        priv = json.load(f)
    return pub, priv


# ---------- pure functions ----------

class DateTests(unittest.TestCase):
    def test_sort_year(self):
        self.assertEqual(bs.sort_year("1900"), 1900)
        self.assertAlmostEqual(bs.sort_year("1 JUL 1900"), 1900.5, places=2)
        self.assertAlmostEqual(bs.sort_year("ABT 1850"), 1850)
        self.assertIsNone(bs.sort_year(""))
        self.assertIsNone(bs.sort_year(None))
        self.assertIsNone(bs.sort_year("Y"))

    def test_pretty_date(self):
        self.assertEqual(bs.pretty_date("ABT 1850"), "about 1850")
        self.assertEqual(bs.pretty_date("BEF 12 MAR 1700"), "before 12 Mar 1700")
        self.assertEqual(bs.pretty_date("AFT 1800"), "after 1800")
        self.assertEqual(bs.pretty_date("BET 1850 AND 1860"), "1850 to 1860")
        self.assertEqual(bs.pretty_date("FROM 1850 TO 1860"), "1850 to 1860")
        self.assertEqual(bs.pretty_date(None), "")

    def test_date_phrase_keeps_certainty(self):
        self.assertEqual(bs.date_phrase("12 MAY 1765"), "on 12 May 1765")
        self.assertEqual(bs.date_phrase("JUL 1839"), "in July 1839")
        self.assertEqual(bs.date_phrase("1839"), "in 1839")
        self.assertEqual(bs.date_phrase("ABT 1580"), "about 1580")
        self.assertEqual(bs.date_phrase("EST 1580"), "about 1580")
        self.assertEqual(bs.date_phrase("BEF 1700"), "before 1700")
        self.assertEqual(bs.date_phrase("AFT 3 JAN 1700"), "after 3 January 1700")
        self.assertEqual(bs.date_phrase("BET 1850 AND 1860"), "between 1850 and 1860")
        self.assertEqual(bs.date_phrase(""), "")
        self.assertEqual(bs.date_phrase("Y"), "")
        self.assertEqual(bs.date_phrase("about the war"), "")


class PlaceTests(unittest.TestCase):
    def test_short_place_drops_the_country_for_three_countries(self):
        self.assertEqual(bs.short_place("Springfield, Ohio, USA"), "Springfield, Ohio")
        self.assertEqual(bs.short_place("Musterdorf, Hessen, Germany"), "Musterdorf, Hessen")
        self.assertEqual(bs.short_place("Rammersweier, Vorderösterreich, Germany"), "Rammersweier, Vorderösterreich, Germany")
        self.assertEqual(bs.short_place("Dublin, Ireland"), "Dublin, Ireland")
        self.assertEqual(bs.short_place(None), "")

    def test_place_phrase_keeps_city_for_buildings_and_streets(self):
        self.assertEqual(bs.place_phrase("Main Street, Springfield, Clark, Ohio, USA"), "Main Street, Springfield, Ohio")
        self.assertEqual(bs.place_phrase("Rolling Hills Home, New Albany, Floyd, Indiana, USA"), "Rolling Hills Home, New Albany, Indiana")
        self.assertEqual(bs.place_phrase("Żegocin, Kreis Pleschen, Posen, Prussia"), "Żegocin, Prussia")
        self.assertEqual(bs.place_phrase("Springfield, Ohio, USA"), "Springfield, Ohio")

    def test_regions_use_the_configured_patterns(self):
        defaults = [(pat, code) for pat, code in bs.SITE_DEFAULTS["regions"]]
        with unittest.mock.patch.object(bs, "REGION_WORDS", defaults):
            self.check_default_regions()

    def check_default_regions(self):
        self.assertEqual(bs.regions("Musterdorf, Prussia"), ["de"])
        self.assertEqual(bs.regions("Springfield, Ohio, USA"), ["us"])
        self.assertEqual(bs.regions("Nowhere"), [])
        self.assertEqual(bs.regions(None), [])


class HedgeTests(unittest.TestCase):
    def hedge(self, note):
        return bs.hedge({"notes": [note]})

    def test_hedge_words_follow_the_evidence_grade(self):
        self.assertEqual(self.hedge("Evidence: direct, original. Seen."), "")
        self.assertEqual(self.hedge("Evidence: index. Index only."), "")
        self.assertEqual(self.hedge("Evidence: secondary. A county history."), "reportedly ")
        self.assertEqual(self.hedge("Evidence: inferred, probable. Argued."), "probably ")
        self.assertEqual(self.hedge("Evidence: conflict. Two dates."), "probably ")
        self.assertEqual(self.hedge("Evidence: inferred, possible. Weak."), "possibly ")
        self.assertEqual(self.hedge("Evidence: lead only. A tree."), "possibly ")
        self.assertEqual(self.hedge("Evidence: source not recorded."), "possibly ")
        self.assertEqual(bs.hedge({"notes": []}), "")


class SiteConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "site.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_without_a_file(self):
        conf = bs.load_site_config(self.path)
        self.assertEqual(conf["name"], "Our Family History")
        self.assertEqual(conf["owner_name"], bs.cfg.OWNER)
        self.assertEqual(conf["root_name"], conf["owner_name"])
        self.assertTrue(conf["regions"])
        self.assertTrue(all(1 <= c["color"] <= 6 for c in conf["countries"]))

    def test_file_overrides_and_ignores_notes(self):
        write(self.path, {"_note": "x", "name": "The Adler Family", "owner_name": "Alex", "regions": [["Ohio", "oh"]]})
        conf = bs.load_site_config(self.path)
        self.assertEqual(conf["name"], "The Adler Family")
        self.assertEqual(conf["owner_name"], "Alex")
        self.assertEqual(conf["root_name"], "Alex")
        self.assertEqual(conf["regions"], [["Ohio", "oh"]])
        self.assertNotIn("_note", conf)

    def test_null_names_fall_back(self):
        write(self.path, {"owner_name": None, "root_name": None})
        conf = bs.load_site_config(self.path)
        self.assertEqual(conf["owner_name"], bs.cfg.OWNER)

    def test_default_patterns_compile_and_shared_syntax(self):
        import re
        for pat, _ in bs.SITE_DEFAULTS["regions"]:
            re.compile(pat)
        for c in bs.SITE_DEFAULTS["countries"]:
            re.compile(c["match"])
            self.assertNotIn("(?P<", c["match"])  # Python-only syntax would break the page


class ImageHelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        os.makedirs("sources")

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def touch(self, rel, text=""):
        write(rel, text)

    def test_files_in_finds_cited_images_and_images_beside_a_cited_note(self):
        self.touch("sources/1900-census-A.jpg")
        self.touch("sources/1901-birth-B.md")
        self.touch("sources/1901-birth-B.png")
        self.touch("sources/1901-birth-B-crop.jpg")
        self.touch("sources/1901-birth-B-p01.jpg")  # a page of a multi-page item: left out
        c = "Census, with image (sources/1900-census-A.jpg); register (sources/1901-birth-B.md); missing (sources/none.jpg)."
        self.assertEqual(bs.files_in(c), ["sources/1900-census-A.jpg", "sources/1901-birth-B-crop.jpg", "sources/1901-birth-B.png"])

    def test_files_in_caps_at_six_and_removes_duplicates(self):
        names = [f"sources/1900-x-{i}.jpg" for i in range(8)]
        for n in names:
            self.touch(n)
        c = " ".join(names + names[:2])
        self.assertEqual(bs.files_in(c), names[:6])

    def test_allowed_needs_show_and_not_never(self):
        bs.RIGHTS = {"show": ["census"], "never": ["Find a Grave"]}
        try:
            self.assertTrue(bs.allowed("1900 US Census, NARA"))
            self.assertFalse(bs.allowed("Find a Grave census photo"))
            self.assertFalse(bs.allowed("Parish register"))
        finally:
            bs.RIGHTS = {"show": [], "never": []}

    def test_sidecar_of_strips_trailing_parts(self):
        self.touch("sources/1850-baptism-X.md")
        self.assertEqual(bs.sidecar_of("sources/1850-baptism-X-crop-2.jpg"), "sources/1850-baptism-X.md")
        self.assertIsNone(bs.sidecar_of("sources/other.jpg"))

    def test_caption_uses_the_note_heading_and_translation_only_for_old_records(self):
        self.touch("sources/1850-03-04-baptism-Musterdorf-X.md", "# Baptism of X, 1850\n\n- Translation: On 4 March was baptized X.\n")
        cap = bs.caption_of("sources/1850-03-04-baptism-Musterdorf-X.jpg", "Church book")
        self.assertEqual(cap["title"], "Baptism of X, 1850")
        self.assertEqual(cap["group"], "Births and baptisms")
        self.assertEqual(cap["yr"], 1850)
        self.assertEqual(cap["tr"], "On 4 March was baptized X.")
        self.touch("sources/1950-04-census-Y.md", "# Census\n\nTranslation: names a living person\n")
        cap = bs.caption_of("sources/1950-04-census-Y.jpg", "1950 census")
        self.assertEqual(cap["tr"], "")
        self.assertEqual(cap["group"], "Censuses")

    def test_caption_extracts_multiline_translations_readings_and_crop_tags(self):
        self.touch(
            "sources/1781-02-11-baptism-Damme-X.md",
            "# Baptism of X, 1781\n\n## Translation\n> On 11 February was baptized X, son of Y.\n",
        )
        self.touch("sources/1781-02-11-baptism-Damme-X.jpg")
        self.touch("sources/1781-02-11-baptism-Damme-X-crop.jpg")
        full_cap = bs.caption_of("sources/1781-02-11-baptism-Damme-X.jpg", "Parish book")
        crop_cap = bs.caption_of("sources/1781-02-11-baptism-Damme-X-crop.jpg", "Parish book")
        self.assertEqual(full_cap["title"], "Baptism of X, 1781 (full page)")
        self.assertEqual(crop_cap["title"], "Baptism of X, 1781 (close-up)")
        self.assertEqual(crop_cap["tr"], "On 11 February was baptized X, son of Y.")
        self.touch("sources/1840-baptism-Z.md", "# Baptism of Z\n\nReading: baptized 2 May 1840, Z, daughter of W.\n")
        self.assertEqual(bs.caption_of("sources/1840-baptism-Z.jpg", "Book")["tr"], "baptized 2 May 1840, Z, daughter of W.")

    def test_caption_without_a_note_is_built_from_the_file_name(self):
        cap = bs.caption_of("sources/1917-06-05-draft-card-Z.jpg", "WWI draft registration")
        self.assertEqual(cap["title"], "Draft card, 5 June 1917")
        self.assertEqual(cap["group"], "Military")
        cap = bs.caption_of("sources/scan.jpg", "1880 US census, Springfield, sheet 3")
        self.assertEqual(cap["title"], "1880 US census, Springfield")
        cap = bs.caption_of("sources/scan.jpg", "Something")
        self.assertEqual((cap["title"], cap["group"]), ("Record", "Other records"))


# ---------- the build ----------

@unittest.skipUnless(HAVE_DEPS, "needs the markdown and Pillow packages")
class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.p = site_project(os.path.join(cls.tmp.name, "p"), site={"name": "The Adler & Brandt Family", "owner_name": "Alex"})
        cls.result = build(cls.p, "--report")
        if cls.result.returncode == 0:
            cls.pub, cls.priv = outputs(cls.p)
            with open(os.path.join(cls.p, "site", "data", "public.json"), encoding="utf-8") as f:
                cls.pub_text = f.read()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.assertEqual(self.result.returncode, 0, self.result.stdout + self.result.stderr)

    def test_report(self):
        self.assertIn("site/: 11 people (3 living as stubs, 7 recent)", self.result.stdout)
        self.assertIn("Places not on the map:", self.result.stdout)

    def test_living_people_are_stubs_only(self):
        for k in ("I1", "I2", "I4"):
            self.assertEqual(set(self.pub["people"][k]), {"lv", "sx", "famc", "fams"}, k)
        for name in ("Alex", "Bernd", "Dana", "Springfield cemetery"):
            if name == "Alex":
                # the owner's name is in the site settings by design, but nowhere else
                self.assertNotIn("Alex", json.dumps(self.pub["people"]) + json.dumps(self.pub["fams"]))
            else:
                self.assertNotIn(name, json.dumps(self.pub["people"]), name)
        self.assertNotIn("4 May 1990", self.pub_text)

    def test_living_details_are_in_the_private_file(self):
        self.assertEqual(sorted(self.priv["living"]), ["I1", "I2", "I4"])
        self.assertEqual(self.priv["names"]["I1"], "Alex Adler")
        self.assertEqual(self.priv["people"]["I1"]["n"], "Alex Adler")
        born = [e for e in self.priv["people"]["I1"]["ev"] if e["t"] == "Born"][0]
        self.assertEqual(born["d"], "4 May 1990")

    def test_family_of_living_parents_has_no_public_events(self):
        self.assertEqual(self.pub["fams"]["F1"]["ev"], [])
        self.assertIn("F1", self.priv["fams"])
        self.assertEqual(self.pub["fams"]["F1"]["c"], ["I1", "I4"])

    def test_recent_people_keep_names_but_not_notes_or_citations(self):
        clara = self.pub["people"]["I3"]
        self.assertEqual(clara["n"], "Clara Brandt")
        self.assertEqual(clara["rc"], 1)
        self.assertEqual(clara["notes"], [])
        for e in clara["ev"]:
            self.assertNotIn("src", e)
            self.assertNotIn("ev", e)
        self.assertIn("I3", self.priv["people"])
        died = [e for e in self.priv["people"]["I3"]["ev"] if e["t"] == "Died"][0]
        self.assertIn("obituary", died["src"][0])
        self.assertEqual(self.priv["audience"]["I3"], ["I1", "I2", "I4"])

    def test_public_people_keep_notes_citations_and_evidence(self):
        lud = self.pub["people"]["I11"]
        self.assertEqual(lud["rc"], 0)
        self.assertEqual(lud["notes"], ["A research note about Ludwig."])
        res = [e for e in lud["ev"] if e["t"] == "Lived"][0]
        self.assertTrue(res["ev"].startswith("Evidence: direct, original"))
        self.assertIn("NARA T623", res["src"][0])
        self.assertEqual(res["age"], 20)

    def test_images_follow_rights_and_privacy(self):
        files = {im["file"]: im for im in self.pub["images"].values()}
        self.assertIn("1900-06-census-Springfield-Ludwig-Brandt.jpg", files)
        self.assertNotIn("1940-04-census-Springfield-Ludwig-Brandt.jpg", files)  # 1940 census: private
        self.assertNotIn("1990-headstone-Springfield-Ludwig-Brandt.jpg", files)  # "never" wins over "show"
        pfiles = {im["file"] for im in self.priv["images"].values()}
        self.assertIn("1940-04-census-Springfield-Ludwig-Brandt.jpg", pfiles)
        self.assertNotIn("1990-headstone-Springfield-Ludwig-Brandt.jpg", pfiles)
        im = files["1900-06-census-Springfield-Ludwig-Brandt.jpg"]
        self.assertTrue(im["src"].startswith("img/"))
        self.assertEqual(im["people"], ["I11"])
        self.assertEqual(im["group"], "Censuses")
        self.assertTrue(os.path.exists(os.path.join(self.p, "site", im["src"])))
        self.assertTrue(os.path.exists(os.path.join(self.p, "site", im["th"])))
        self.assertLessEqual(max(im["w"], im["h"]), 2000)
        priv_im = [i for i in self.priv["images"].values() if i["file"].startswith("1940")][0]
        self.assertTrue(priv_im["src"].startswith("pimg/"))
        self.assertTrue(os.path.exists(os.path.join(self.p, "private", "img", os.path.basename(priv_im["src"]))))
        self.assertFalse(os.path.exists(os.path.join(self.p, "site", "img", os.path.basename(priv_im["src"]))))
        # Non-recent deceased person's 1940 census image stays wired into priv_people and audience for living descendants.
        self.assertIn("I11", self.priv["people"])
        self.assertEqual(self.priv["audience"]["I11"], ["I1", "I4"])

    def test_recent_persons_images_are_private(self):
        # Ernst (I5) is recent; his register image is not in 'show' anyway, so no image anywhere.
        self.assertEqual(self.pub["people"]["I5"]["img"], [])

    def test_site_settings_root_and_name(self):
        self.assertEqual(self.pub["root"], "I1")
        self.assertEqual(self.pub["site"]["name"], "The Adler & Brandt Family")
        self.assertEqual(self.pub["site"]["owner_name"], "Alex")
        self.assertEqual(self.pub["site"]["root_name"], "Alex")
        self.assertEqual(set(self.pub["site"]), {"name", "owner_name", "root_name", "story_footer", "history_footer",
                                                  "origins_note", "request_example", "regions", "countries"})

    def test_page_gets_the_name_and_version_stamps(self):
        with open(os.path.join(self.p, "site", "index.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("<title>The Adler &amp; Brandt Family</title>", page)
        self.assertNotIn("{{SITE_NAME}}", page)
        self.assertRegex(page, r'"app\.js\?v=[0-9a-f]{10}"')
        self.assertRegex(page, r'"style\.css\?v=[0-9a-f]{10}"')
        for f in ("app.js", "style.css"):
            self.assertTrue(os.path.exists(os.path.join(self.p, "site", f)))

    def test_lines_start_from_the_root(self):
        lines = {l["sn"]: l for l in self.pub["lines"]}
        self.assertEqual(lines["Adler"]["founder"], "I9")
        self.assertEqual(lines["Adler"]["chain"], ["I9", "I5"])  # living people left out of the chain
        self.assertEqual(lines["Brandt"]["founder"], "I11")

    def test_regions_and_intro(self):
        self.assertIn("de", self.pub["people"]["I5"]["regions"])
        intro = self.pub["people"]["I11"]["intro"]
        self.assertTrue(intro.startswith("Brickmaker. Born in 1880"), intro)
        self.assertIn("father of one child in the tree", intro)
        self.assertIn("died in 1990, aged about 110", intro)

    def test_intro_hedges_weak_evidence(self):
        frieda = self.pub["people"]["I6"]["intro"]
        self.assertTrue(frieda.startswith("Reportedly born in 1932"), frieda)

    def test_missing_optional_inputs(self):
        self.assertEqual(self.pub["history"], [])
        self.assertEqual(self.pub["service"], [])
        self.assertEqual(self.pub["neighborhoods"], [])
        self.assertEqual(self.pub["voyages"], [])
        self.assertEqual(self.pub["villages"], [])
        self.assertEqual(self.pub["plats"], [])
        self.assertEqual(self.pub["curiosities"], [])
        self.assertEqual(self.pub["signatures"], [])
        self.assertEqual(self.pub["stories"], [])
        self.assertEqual(self.pub["places"], {})


@unittest.skipUnless(HAVE_DEPS, "needs the markdown and Pillow packages")
class BuildInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.join(self.tmp.name, "p")

    def tearDown(self):
        self.tmp.cleanup()

    PLACES = {"Springfield, Ohio, USA": {"lat": 39.92, "lon": -83.81, "precision": "place"},
              "Musterdorf, Hessen, Germany": {"lat": 50.5, "lon": 9.0, "precision": "region"}}

    def test_places_and_overrides(self):
        site_project(self.p, files={
            "site-src/places.json": self.PLACES,
            "site-src/places-overrides.json": {"_note": "x", "Musterdorf, Hessen, Germany": {"precision": "place", "approx": True,
                                                                                          "label": "Musterdorf"}}})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        pub, _ = outputs(self.p)
        self.assertEqual(pub["places"]["Springfield, Ohio, USA"], {"lat": 39.92, "lon": -83.81, "name": "Springfield, Ohio", "approx": False})
        self.assertEqual(pub["places"]["Musterdorf, Hessen, Germany"]["name"], "Musterdorf")
        self.assertTrue(pub["places"]["Musterdorf, Hessen, Germany"]["approx"])
        self.assertNotIn("_note", pub["places"])

    def test_history_events_are_copied(self):
        ev = [{"y": 1914, "regions": ["world"], "title": "War", "text": "x", "sources": []}]
        site_project(self.p, files={"site-src/history-events.json": {"_note": "x", "events": ev}})
        self.assertEqual(build(self.p).returncode, 0)
        self.assertEqual(outputs(self.p)[0]["history"], ev)

    def test_story_chapters(self):
        story = """---
title: The Brickmaker
subtitle: Ludwig Brandt in Springfield
line: Brandt
people: I11
---

<!-- Draft history: kept as a note. TODO: find the 1910 census. Source: the 1900 census. -->

{{step place="Springfield, Ohio, USA" year=1900 person=I11 zoom=10}}

Ludwig made **bricks**.

<!-- The 1900 census, sheet 4. TODO: check the street. -->

{{step place="Musterdorf, Hessen, Germany" year=1880}}

Not on the map.

{{note}}

A closing note.
"""
        site_project(self.p, files={"stories/01-the-brickmaker.md": story, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("place not on the map: Musterdorf, Hessen, Germany", r.stdout)
        st = outputs(self.p)[0]["stories"][0]
        self.assertEqual((st["slug"], st["title"], st["line"], st["people"]), ("the-brickmaker", "The Brickmaker", "Brandt", ["I11"]))
        self.assertEqual([s["kind"] for s in st["steps"]], ["step", "step", "note"])
        first = st["steps"][0]
        self.assertIn("<strong>bricks</strong>", first["html"])
        self.assertEqual((first["lat"], first["lon"], first["person"], first["year"], first["zoom"]), (39.92, -83.81, "I11", 1900.0, 10))
        self.assertIn("The 1900 census, sheet 4.", first["src"])
        self.assertNotIn("TODO", first["src"])
        self.assertNotIn("<!--", first["html"])
        self.assertNotIn("lat", st["steps"][1])

    def test_story_naming_a_living_person_stops_the_build(self):
        story = "---\ntitle: T\n---\n\n{{step place=\"Springfield, Ohio, USA\" year=1990 person=I1}}\n\nText.\n"
        site_project(self.p, files={"stories/01-t.md": story, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I1 is living", r.stderr)

    def test_story_with_unknown_person_is_reported(self):
        story = "---\ntitle: T\n---\n\n{{step place=\"Springfield, Ohio, USA\" year=1990 person=I99}}\n\nText.\n"
        site_project(self.p, files={"stories/01-t.md": story, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no such person I99", r.stdout)

    def test_service_records(self):
        svc = {"service": [{"person": "I11", "war": "x", "stops": []}, {"person": "I99", "war": "y", "stops": []}]}
        site_project(self.p, files={"site-src/service.json": svc})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("service.json: no such person I99", r.stdout)
        self.assertEqual([s["person"] for s in outputs(self.p)[0]["service"]], ["I11"])

    def test_service_record_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/service.json": {"service": [{"person": "I2", "stops": []}]}})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)

    def test_neighborhood_tours(self):
        nb = {"neighborhoods": [{
            "slug": "springfield", "title": "Springfield Walk",
            "stops": [
                {"title": "Brickyard", "place": "Springfield, Ohio, USA", "kind": "work", "people": ["I11", "I99"]},
                {"title": "Unmapped", "place": "Musterdorf, Hessen, Germany", "kind": "home", "people": ["I11"]},
            ]
        }]}
        site_project(self.p, files={"site-src/neighborhoods.json": nb, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("neighborhoods.json: no such person I99", r.stdout)
        self.assertIn("neighborhoods.json: place not on the map: Musterdorf, Hessen, Germany", r.stdout)
        out = outputs(self.p)[0]["neighborhoods"][0]
        self.assertEqual(out["stops"][0]["people"], ["I11"])
        self.assertEqual((out["stops"][0]["lat"], out["stops"][0]["lon"]), (39.92, -83.81))

    def test_neighborhood_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/neighborhoods.json": {
            "neighborhoods": [{"slug": "s", "title": "T", "stops": [{"title": "H", "lat": 1, "lon": 2, "people": ["I2"]}]}]
        }})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)
        site_project(self.p, files={"site-src/neighborhoods.json": {
            "neighborhoods": [{"slug": "s", "title": "T", "stops": [{"title": "H", "lat": 1, "lon": 2, "text": "Lived with Bernd Adler"}]}]
        }})
        r2 = build(self.p)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("Bernd Adler is living", r2.stderr)

    def test_villages_records(self):
        vl = {"villages": [{
            "slug": "werra-valley",
            "short": "Werra Valley",
            "title": "Werra Valley Parishes",
            "surnames": ["Brandt", "Schmidt"],
            "places": [
                {"name": "Springfield", "place": "Springfield, Ohio, USA", "kind": "parish", "people": ["I11", "I99"]},
                {"name": "Musterdorf", "place": "Musterdorf, Hessen, Germany", "kind": "village", "people": ["I11"]},
            ],
            "ties": [
                {"kind": "godparent", "families": ["Brandt", "Schmidt"], "people": ["I11", "I99"], "title": "1780 sponsorship"}
            ],
            "disambiguations": [
                {"title": "Two Ludwig Brandts", "people": ["I11", "I99"], "text": "Sorted by baptismal sponsors."}
            ],
        }]}
        site_project(self.p, files={"site-src/villages.json": vl, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("villages.json: no such person I99", r.stdout)
        self.assertIn("villages.json: place not on the map: Musterdorf, Hessen, Germany", r.stdout)
        out = outputs(self.p)[0]["villages"][0]
        self.assertEqual(out["places"][0]["people"], ["I11"])
        self.assertEqual((out["places"][0]["lat"], out["places"][0]["lon"]), (39.92, -83.81))
        self.assertEqual(out["ties"][0]["people"], ["I11"])
        self.assertEqual(out["disambiguations"][0]["people"], ["I11"])

    def test_village_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/villages.json": {
            "villages": [{"slug": "v", "title": "T", "places": [], "ties": [{"kind": "godparent", "people": ["I2"]}]}]
        }})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)
        site_project(self.p, files={"site-src/villages.json": {
            "villages": [{"slug": "v", "title": "T", "places": [], "ties": [{"kind": "godparent", "people": ["I11"], "text": "Sponsored by Bernd Adler."}]}]
        }})
        r2 = build(self.p)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("Bernd Adler is living", r2.stderr)

    def test_voyages_records(self):
        vy = {"voyages": [{
            "slug": "goethe-1843",
            "title": "Ship Goethe",
            "ship": "Goethe",
            "y": 1843.5,
            "sure": "manifest",
            "from_place": "Musterdorf, Hessen, Germany",
            "to_place": "Springfield, Ohio, USA",
            "people": ["I11", "I99"],
            "passengers": {"I11": "age 22", "I99": "unknown"},
            "text": "Crossed from Europe.",
        }]}
        site_project(self.p, files={"site-src/voyages.json": vy, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("voyages.json: no such person I99", r.stdout)
        self.assertIn("voyages.json: place not on the map: Musterdorf, Hessen, Germany", r.stdout)
        out = outputs(self.p)[0]["voyages"][0]
        self.assertEqual(out["people"], ["I11"])
        self.assertEqual(out["passengers"], {"I11": "age 22"})
        self.assertEqual(out["to_ll"], [39.92, -83.81])

    def test_voyage_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/voyages.json": {
            "voyages": [{"slug": "v", "title": "T", "people": ["I2"]}]
        }})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)
        site_project(self.p, files={"site-src/voyages.json": {
            "voyages": [{"slug": "v", "title": "T", "people": ["I11"], "text": "Sailed with Bernd Adler."}]
        }})
        r2 = build(self.p)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("Bernd Adler is living", r2.stderr)

    def test_plats_records(self):
        plats = {"plats": [
            {
                "slug": "littleton-390",
                "short": "Littleton",
                "title": "Nicholas Little: Littleton (390 acres)",
                "tract_name": "Littleton",
                "y": 1786,
                "acres": 390,
                "unit": "perches",
                "place": "Springfield, Ohio, USA",
                "people": ["I11", "I99"],
                "courses": [
                    {"dir": "N", "len": 100, "corner": "White Oak"},
                    {"dir": "E", "len": 100, "corner": "Hickory"},
                    {"dir": "S", "len": 100, "corner": "Post"},
                    {"dir": "W", "len": 100, "corner": "Spanish Oak", "close": True},
                ],
                "transfers": [
                    {"date": "1786", "kind": "Survey", "people": ["I11", "I99"], "summary": "Surveyed 390 acres."}
                ],
            },
            {
                "slug": "unmapped-plat",
                "title": "Musterdorf Meadow",
                "place": "Musterdorf, Hessen, Germany",
                "people": ["I11"],
                "courses": [],
            },
        ]}
        site_project(self.p, files={"site-src/plats.json": plats, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("plats.json: no such person I99", r.stdout)
        self.assertIn("plats.json: place not on the map: Musterdorf, Hessen, Germany", r.stdout)
        out = outputs(self.p)[0]["plats"][0]
        self.assertEqual(out["people"], ["I11"])
        self.assertEqual((out["lat"], out["lon"]), (39.92, -83.81))
        self.assertEqual(out["transfers"][0]["people"], ["I11"])

    def test_plat_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/plats.json": {
            "plats": [{"slug": "p", "title": "T", "people": ["I2"], "courses": []}]
        }})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)
        site_project(self.p, files={"site-src/plats.json": {
            "plats": [{"slug": "p", "title": "T", "people": ["I11"], "courses": [], "transfers": [{"date": "1800", "kind": "Deed", "people": ["I2"], "summary": "Deed"}]}]
        }})
        r2 = build(self.p)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("I2 is living", r2.stderr)
        site_project(self.p, files={"site-src/plats.json": {
            "plats": [{"slug": "p", "title": "T", "people": ["I11"], "courses": [], "summary": "Patented by Bernd Adler."}]
        }})
        r3 = build(self.p)
        self.assertNotEqual(r3.returncode, 0)
        self.assertIn("Bernd Adler is living", r3.stderr)

    def test_curiosities_records(self):
        cu = {"curiosities": [
            {
                "slug": "brick-quarrel-1895",
                "short": "Brick quarrel",
                "title": "A Quarrel Over Brick Kilns",
                "kind": "lawsuits",
                "y": 1895,
                "place": "Springfield, Ohio, USA",
                "people": ["I11", "I99"],
                "quote": "thirty thousand bricks",
                "text": "Ludwig sued over a kiln contract.",
            },
            {
                "slug": "unmapped-scene",
                "title": "Musterdorf Fog",
                "kind": "weather",
                "y": 1850,
                "place": "Musterdorf, Hessen, Germany",
                "people": ["I11"],
                "text": "A thick morning fog.",
            },
        ]}
        site_project(self.p, files={"site-src/curiosities.json": cu, "site-src/places.json": self.PLACES})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("curiosities.json: no such person I99", r.stdout)
        self.assertIn("curiosities.json: place not on the map: Musterdorf, Hessen, Germany", r.stdout)
        out = outputs(self.p)[0]["curiosities"][0]
        self.assertEqual(out["people"], ["I11"])
        self.assertEqual((out["lat"], out["lon"]), (39.92, -83.81))

    def test_curiosity_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/curiosities.json": {
            "curiosities": [{"slug": "c", "title": "T", "kind": "wills", "people": ["I2"], "text": "x"}]
        }})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)
        site_project(self.p, files={"site-src/curiosities.json": {
            "curiosities": [{"slug": "c", "title": "T", "kind": "wills", "people": ["I11"], "text": "Witnessed by Bernd Adler."}]
        }})
        r2 = build(self.p)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("Bernd Adler is living", r2.stderr)

    def test_signatures_records(self):
        sg = {"signatures": [{
            "slug": "brandt-1900",
            "short": "1900 signature",
            "title": "Ludwig Brandt: 1900 signature",
            "kind": "english",
            "y": 1900,
            "diplomatic": "Ludwig Brandt",
            "people": ["I11", "I99"],
            "text": "Signed the brickyard receipt.",
        }]}
        site_project(self.p, files={"site-src/signatures.json": sg})
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("signatures.json: no such person I99", r.stdout)
        out = outputs(self.p)[0]["signatures"][0]
        self.assertEqual(out["people"], ["I11"])
        self.assertEqual(out["diplomatic"], "Ludwig Brandt")

    def test_signature_of_a_living_person_stops_the_build(self):
        site_project(self.p, files={"site-src/signatures.json": {
            "signatures": [{"slug": "s", "title": "T", "kind": "english", "people": ["I2"], "text": "x"}]
        }})
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("I2 is living", r.stderr)
        site_project(self.p, files={"site-src/signatures.json": {
            "signatures": [{"slug": "s", "title": "T", "kind": "english", "people": ["I11"], "text": "Signed alongside Bernd Adler."}]
        }})
        r2 = build(self.p)
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("Bernd Adler is living", r2.stderr)

    def test_magic_lens_readings_pairing_and_privacy(self):
        crop_img = "sources/1900-06-census-Springfield-Ludwig-Brandt-crop.jpg"
        post_img = "sources/1910-04-census-Springfield-Ludwig-Brandt.jpg"
        tree = tree_with_ludwig().replace(
            "(sources/1900-06-census-Springfield-Ludwig-Brandt.jpg)",
            "(sources/1900-06-census-Springfield-Ludwig-Brandt.jpg, sources/1900-06-census-Springfield-Ludwig-Brandt-crop.jpg, sources/1910-04-census-Springfield-Ludwig-Brandt.jpg)",
        )
        rd_1900 = {
            "crop": crop_img,
            "page": "sources/1900-06-census-Springfield-Ludwig-Brandt.jpg",
            "context": {"language": "Latin and German"},
            "readings": [
                {
                    "model": "a",
                    "blind": {
                        "dates": [{"what": "baptism", "as_written": "8. 7bris", "normalized": "1900-09-08"}],
                        "persons": [{"role": "father (parens)", "name_as_written": "Ludovicus Brandt", "name_normalized": "Ludwig Brandt"}],
                        "relationships": ["Ludwig Brandt was recorded with his household"],
                        "transcription": "8. 7bris\nLudovicus Brandt et coniugi eius",
                        "uncertain": [{"field_or_word": "Ludovicus", "alternatives": ["Ludwicus"], "note": "Read on image1.jpg by opus."}],
                    },
                },
                {
                    "model": "b",
                    "blind": {"transcription": "8. 7bris\nLudwicus Brand et coniugi eius"},
                },
            ],
        }
        rd_1910 = {
            "page": post_img,
            "context": {"language": "English"},
            "readings": [{"model": "a", "blind": {"transcription": "Post-1900 text with living neighbor"}}],
        }
        site_project(
            self.p,
            tree=tree,
            extra_images=(crop_img, post_img),
            files={
                "sources/1900-06-census-Springfield-Ludwig-Brandt-readings.json": rd_1900,
                "sources/1910-04-census-Springfield-Ludwig-Brandt-readings.json": rd_1910,
            },
        )
        r = build(self.p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 deciphered manuscripts", r.stdout)
        imgs = outputs(self.p)[0]["images"]
        by_fn = {im["file"]: (k, im) for k, im in imgs.items()}
        k_page, im_page = by_fn["1900-06-census-Springfield-Ludwig-Brandt.jpg"]
        k_crop, im_crop = by_fn["1900-06-census-Springfield-Ludwig-Brandt-crop.jpg"]
        _, im_1910 = by_fn["1910-04-census-Springfield-Ludwig-Brandt.jpg"]
        self.assertEqual(im_page["crop_key"], k_crop)
        self.assertEqual(im_crop["page_key"], k_page)
        self.assertNotIn("lens", im_1910)
        lens = im_crop["lens"]
        self.assertEqual(lens["lang"], "Latin & German Kurrent")
        self.assertIn("Ludwicus Brand", lens["alt"])
        self.assertTrue(any(s["w"] == "8. 7bris" and "8 September 1900" in s["m"] for s in lens["spots"]))
        self.assertTrue(any(s["w"] == "Ludovicus Brandt" and s["m"] == "Ludwig Brandt (father)" for s in lens["spots"]))
        self.assertNotIn("opus", json.dumps(lens).lower())
        self.assertNotIn("image1.jpg", json.dumps(lens).lower())

        # If a sidecar reading names a living-only relative, lens is withheld from public.json.
        rd_living = dict(rd_1900, readings=[{"model": "a", "blind": {"transcription": "Witnessed by Bernd Adler in the margin"}}])
        site_project(
            self.p,
            tree=tree,
            extra_images=(crop_img, post_img),
            files={"sources/1900-06-census-Springfield-Ludwig-Brandt-readings.json": rd_living},
        )
        r2 = build(self.p)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        pub2, _ = outputs(self.p)
        self.assertNotIn("Bernd Adler", json.dumps(pub2))

    def test_biography_sections_become_stories_for_public_people_only(self):
        bio = """# Biographies

## The Brandt line

### Ludwig Brandt (1880 to 1990)

Ludwig made bricks [C1900-Brandt, FS]. See [the census](sources/1900-06-census-Springfield-Ludwig-Brandt.md). TODO: check 1910 directory.
<!-- Historical context TODO: brickyards in Springfield. -->
- TODO, context: clay pits along the river.

### Ernst and Frieda in Musterdorf {#I5 #I6 #I11 #I999}

Caution (1 November 2026 review): earlier generations unverified.

Ernst and Frieda married in Musterdorf, where directories listed Mrs. Karl [Louise] Brandt [M1955].

### Clara Brandt (1962 to 2020)

Clara's story names living relatives.

### Nobody Known (1700)

Unmatched.
"""
        site_project(self.p, files={"biographies.md": bio})
        r = build(self.p, "--report")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 headings unmatched", r.stdout)
        self.assertIn("Nobody Known (1700)", r.stdout)
        self.assertIn("biographies.md: no such person I999 in Ernst and Frieda in Musterdorf", r.stdout)
        pub, priv = outputs(self.p)
        story = pub["people"]["I11"]["story"][0]
        self.assertEqual(story["head"], "Ludwig Brandt (1880 to 1990)")
        self.assertIn("the census", story["html"])
        self.assertNotIn("sources/", story["html"])  # local links become plain text
        self.assertNotIn("C1900-Brandt", story["html"])  # raw source keys stripped
        self.assertNotIn("TODO", story["html"])  # inline and comment TODOs stripped
        tagged_pub = pub["people"]["I11"]["story"][1]
        self.assertEqual(tagged_pub["head"], "Ernst and Frieda in Musterdorf")
        self.assertNotIn("#I5", tagged_pub["head"])
        self.assertNotIn("Caution", tagged_pub["html"])
        self.assertNotIn("M1955", tagged_pub["html"])
        self.assertIn("[Louise] Brandt", tagged_pub["html"])  # editorial name brackets kept
        self.assertEqual(pub["people"]["I5"]["story"], [])  # I5 and I6 are recent in fixture
        self.assertEqual(pub["people"]["I6"]["story"], [])
        self.assertEqual(priv["people"]["I5"]["story"][0]["head"], "Ernst and Frieda in Musterdorf")
        self.assertEqual(priv["people"]["I6"]["story"][0]["head"], "Ernst and Frieda in Musterdorf")
        self.assertEqual(pub["people"]["I3"]["story"], [])  # recent: private
        self.assertIn("living relatives", priv["people"]["I3"]["story"][0]["html"])

    def test_root_missing_is_an_error(self):
        site_project(self.p)
        with open(os.path.join(self.p, "project.json"), "w", encoding="utf-8") as f:
            json.dump({"root": "@I999@"}, f)
        r = build(self.p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("root person @I999@ is missing", r.stderr)

    def test_other_root_changes_the_lines(self):
        site_project(self.p)
        with open(os.path.join(self.p, "project.json"), "w", encoding="utf-8") as f:
            json.dump({"root": "@I3@", "living_cutoff": 1926}, f)
        self.assertEqual(build(self.p).returncode, 0)
        pub, _ = outputs(self.p)
        self.assertEqual(pub["root"], "I3")
        self.assertEqual([l["sn"] for l in pub["lines"]], ["Brandt"])

    def test_living_cutoff_from_the_project(self):
        site_project(self.p)
        with open(os.path.join(self.p, "project.json"), "w", encoding="utf-8") as f:
            json.dump({"root": "@I1@", "living_cutoff": 1950}, f)
        self.assertEqual(build(self.p).returncode, 0)
        pub, priv = outputs(self.p)
        self.assertEqual(sorted(priv["living"]), ["I1", "I2", "I4"])  # born 1960 and later
        self.assertNotIn("lv", pub["people"]["I8"])

    def test_rebuild_reuses_images(self):
        site_project(self.p)
        self.assertEqual(build(self.p).returncode, 0)
        imgs = os.path.join(self.p, "site", "img")
        before = {f: os.path.getmtime(os.path.join(imgs, f)) for f in os.listdir(imgs)}
        self.assertEqual(build(self.p).returncode, 0)
        after = {f: os.path.getmtime(os.path.join(imgs, f)) for f in os.listdir(imgs)}
        self.assertEqual(before, after)

    def test_without_rights_file_no_images_are_shown(self):
        site_project(self.p, rights=None)
        self.assertEqual(build(self.p).returncode, 0)
        pub, priv = outputs(self.p)
        self.assertEqual(pub["images"], {})
        self.assertEqual(priv["images"], {})


class FrontEndTests(unittest.TestCase):
    """The front end has no build step, so check what the builder relies on."""

    def read(self, name):
        with open(os.path.join(support.FRAMEWORK, "site-src", name), encoding="utf-8") as f:
            return f.read()

    def test_page_has_the_name_placeholder_and_the_assets(self):
        page = self.read("index.html")
        self.assertEqual(page.count("{{SITE_NAME}}"), 3)
        self.assertIn('"app.js"', page)
        self.assertIn('"style.css"', page)

    def test_palette_has_six_slots_in_light_and_dark(self):
        css = self.read("style.css")
        for n in range(1, 7):
            self.assertEqual(css.count(f"--c-{n}:"), 3, n)
        self.assertEqual(css.count("--c-un:"), 3)
        self.assertEqual(css.count("--map-europe:"), 3)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_app_js_parses(self):
        import subprocess
        r = subprocess.run(["node", "--check", os.path.join(support.FRAMEWORK, "site-src", "app.js")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def run_app(self, script):
        """Run site-src/app.js in Node with small stand-ins for the browser, then script; return its JSON result."""
        import subprocess
        runner = (
            "const vm = require('vm'), fs = require('fs');"
            "const ctx = {console, document: {addEventListener() {}}, addEventListener() {},"
            " getComputedStyle: () => ({getPropertyValue: () => ''})};"
            "vm.createContext(ctx);"
            "vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);"
            "process.stdout.write(vm.runInContext(process.argv[2], ctx));")
        r = subprocess.run(["node", "-e", runner, os.path.join(support.FRAMEWORK, "site-src", "app.js"), script],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_timeline_bands_estimates_and_living(self):
        # c's father f and grandfather ff form one band (ff has no birth year, so it is worked out from f's);
        # c's mother m sits in her own father's band; a living stub (no name) is left out.
        out = self.run_app("""
          P = {c: {n: "Carl Berg", sn: "Berg", sx: "M", by: 1900, famc: ["F1"], fams: []},
               f: {n: "Fritz Berg", sn: "Berg", sx: "M", by: 1870, dy: 1940, famc: ["F2"], fams: ["F1"]},
               m: {n: "Mia Lang", sn: "Lang", sx: "F", famc: ["F3"], fams: ["F1"]},
               ff: {n: "Franz Berg", sn: "Berg", sx: "M", dy: 1880, famc: [], fams: ["F2"]},
               mf: {n: "Max Lang", sn: "Lang", sx: "M", by: 1835, famc: [], fams: ["F3"]},
               mm: {lv: 1, sx: "F", famc: [], fams: ["F3"]}};
          F = {F1: {h: "f", w: "m", c: ["c"]}, F2: {h: "ff", w: null, c: ["f"]}, F3: {h: "mf", w: "mm", c: ["m"]}};
          H = [];
          const d = livesData("c");
          JSON.stringify({bands: d.bands.map(b => [b.sn, b.ks, b.first]), ff: d.yr.ff, m: d.yr.m, mm: "mm" in d.yr, y0: d.y0})""")
        self.assertEqual(out["bands"], [["Berg", ["ff", "f", "c"], "ff"], ["Lang", ["mf", "m"], "mf"]])
        self.assertEqual(out["ff"]["b"], 1840)
        self.assertEqual(out["ff"]["d"], 1880)
        self.assertTrue(out["ff"]["est"])
        self.assertEqual(out["m"]["b"], 1870)
        self.assertFalse(out["mm"])
        self.assertEqual(out["y0"], 1830)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_fan_labels_shorten_to_fit(self):
        out = self.run_app("""JSON.stringify([
          fanLabel("Anna Berg", "Anna", "Berg", 200, 60, 22, true),
          fanLabel("Anna Maria Berg", "Anna", "Berg", 60, 20, 9.5, false),
          fanLabel("Anna Berg", "Anna", "Berg", 3, 3, 9.5, false),
          fanLabel("Anna Berg", "Anna", "Berg", 0.3, 0.2, 9.5, false)])""")
        self.assertEqual(out[0]["lines"], ["Anna", "Berg"])
        self.assertEqual(out[1]["lines"], ["A. Berg"])
        self.assertEqual(out[2]["lines"], ["AB"])
        self.assertIsNone(out[3])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_single_name_fan_label_and_joined_family_scope(self):
        out = self.run_app("""
          D = {root: "I730", joined: [{offset: 1000000, label: "Laura's family", same: ["I729"]}]};
          ROOTNAME = "Adrian";
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: ["F2"]},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I11: {n: "Sib Houlette", sn: "Houlette", sx: "F", by: 1982, famc: ["F1"], fams: []},
            I50: {n: "Old Houlette", sn: "Houlette", sx: "M", by: 1610, bq: "about ", dy: 1670, dq: "before ", famc: [], fams: ["F3"]},
            I60: {n: "Old Trexler", sn: "Trexler", sx: "M", by: 1700, famc: [], fams: ["F4"]},
            I729: {n: "Laura Smith", sn: "Smith", sx: "F", by: 1981, famc: ["F100"], fams: ["F2"]},
            I730: {n: "Adrian Houlette", sn: "Houlette", sx: "M", by: 2015, famc: ["F2"], fams: []},
            I1000002: {n: "John Smith", sn: "Smith", sx: "M", by: 1920, dy: 1995, famc: [], fams: ["F100"]},
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1", "I11"]},
            F2: {h: "I1", w: "I729", c: ["I730"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
            F100: {h: "I1000002", w: null, c: ["I729"]},
          };
          ME = {anchor: "I11", self: true};
          FAMSCOPE = null;
          const sibScope = [...familyScope()].sort();
          const sibRel = relLabel("I1000002");
          const br = marriageBridge("I11", "I1000002");
          ME = {anchor: "I3", self: true};
          FAMSCOPE = null;
          const momSide = sideInfo();
          const momScopeHasJoined = familyScope().has("I1000002");
          JSON.stringify({
            singleTiny: fanLabel("Elisabeth", "Elisabeth", "Elisabeth", 3, 3, 9.5, false),
            singleAbbr: fanLabel("Elisabeth", "Elisabeth", "Elisabeth", 30, 20, 9.5, false),
            yrs: yearsOf("I50"),
            sibScope,
            sibRel,
            bridgePair: br ? [br.x, br.y] : null,
            momSpouse: momSide ? momSide.sp : null,
            momBoth: momSide ? momSide.both : null,
            momScopeHasJoined,
          })""")
        self.assertIsNone(out["singleTiny"])
        self.assertEqual(out["singleAbbr"]["lines"], ["Elis."])
        self.assertEqual(out["yrs"], "about 1610 – before 1670")
        self.assertNotIn("I1000002", out["sibScope"])
        self.assertIn("I729", out["sibScope"])
        self.assertEqual(out["sibRel"], "Laura's father")
        self.assertEqual(out["bridgePair"], ["I1", "I729"])
        self.assertEqual(out["momSpouse"], "I2")
        self.assertEqual(out["momBoth"], "I1")
        self.assertFalse(out["momScopeHasJoined"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_neighborhood_side_filtering_and_person_links(self):
        out = self.run_app("""
          D = {
            root: "I1",
            neighborhoods: [
              {slug: "lou", short: "Louisville", title: "Louisville", stops: [{title: "Ash St", people: ["I50"]}]},
              {slug: "sal", short: "Salisbury", title: "Salisbury", stops: [{title: "Fisher St", people: ["I60"]}]},
            ]
          };
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: []},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I50: {n: "Old Houlette", sn: "Houlette", sx: "M", by: 1900, dy: 1970, famc: [], fams: ["F3"]},
            I60: {n: "Old Trexler", sn: "Trexler", sx: "M", by: 1900, dy: 1970, famc: [], fams: ["F4"]},
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
          };
          ME = {anchor: "I3", self: true};
          JSON.stringify({
            momOwn: neighborhoodsForSide("own").list.map(x => x.slug),
            momSpouse: neighborhoodsForSide("spouse").list.map(x => x.slug),
            momBoth: neighborhoodsForSide("both").list.map(x => x.slug),
            pLinks: personNeighborhoods("I50"),
          })""")
        self.assertEqual(out["momOwn"], ["sal"])
        self.assertEqual(out["momSpouse"], ["lou"])
        self.assertEqual(sorted(out["momBoth"]), ["lou", "sal"])
        self.assertEqual(out["pLinks"], [{"slug": "lou", "short": "Louisville", "title": "Louisville", "stopIdx": 0}])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_voyage_side_filtering_and_auto_detection(self):
        out = self.run_app("""
          D = {
            root: "I1",
            neighborhoods: [{slug: "lou", title: "Louisville", stops: []}],
            voyages: [
              {slug: "goethe-1843", title: "Ship Goethe", ship: "Goethe", y: 1843, people: ["I50"], to: "Baltimore, Maryland"}
            ]
          };
          PL = {
            "Canton Bern, Switzerland": {lat: 46.95, lon: 7.45, name: "Canton Bern"},
            "Philadelphia, Pennsylvania, USA": {lat: 39.95, lon: -75.16, name: "Philadelphia"},
            "New Amsterdam, Manhattan, New Netherlands": {lat: 40.71, lon: -74.01, name: "New Amsterdam"}
          };
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: []},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I50: {n: "Christian Wiedemann", sn: "Wiedemann", sx: "M", by: 1821, dy: 1904, famc: [], fams: ["F3"], ev: []},
            I60: {
              n: "Christian Burcki", sn: "Burcki", sx: "M", by: 1715, dy: 1788, famc: [], fams: ["F4"],
              ev: [
                {t: "Born", y: 1715, pk: "Canton Bern, Switzerland"},
                {t: "Immigrated", y: 1737.7, d: "8 Oct 1737", pk: "Philadelphia, Pennsylvania, USA",
                 src: ["Arrived on the ship Charming Nancy, Capt. Charles Stedman, from Rotterdam, qualified 8 Oct 1737."]}
              ]
            },
            I70: {
              n: "Caspar Mabie", sn: "Mabie", sx: "M", by: 1660, dy: 1720, famc: [], fams: [],
              ev: [
                {t: "Born", y: 1660, pk: "New Amsterdam, Manhattan, New Netherlands"},
                {t: "Died", y: 1720, pk: "Philadelphia, Pennsylvania, USA"}
              ]
            }
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
          };
          ME = {anchor: "I3", self: true};
          JSON.stringify({
            allSlugs: buildAllVoyages().map(v => v.slug),
            autoShip: buildAllVoyages().find(v => v.slug === "auto-i60")?.ship,
            autoDep: buildAllVoyages().find(v => v.slug === "auto-i60")?.from,
            momOwn: voyagesForSide("own").list.map(v => v.slug),
            momSpouse: voyagesForSide("spouse").list.map(v => v.slug),
            momBoth: voyagesForSide("both").list.map(v => v.slug),
            pVy: personVoyages("I50").map(v => v.slug),
            switchHtml: mapSwitchHtml("voyages"),
          })""")
        self.assertEqual(sorted(out["allSlugs"]), ["auto-i60", "goethe-1843"])
        self.assertEqual(out["autoShip"], "Charming Nancy")
        self.assertIn("Rotterdam", out["autoDep"])
        self.assertEqual(out["momOwn"], ["auto-i60"])
        self.assertEqual(out["momSpouse"], ["goethe-1843"])
        self.assertEqual(sorted(out["momBoth"]), ["auto-i60", "goethe-1843"])
        self.assertEqual(out["pVy"], ["goethe-1843"])
        self.assertIn("Atlantic voyages", out["switchHtml"])
        self.assertNotIn("Old neighborhoods", out["switchHtml"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_village_side_filtering_and_family_circle(self):
        out = self.run_app("""
          D = {
            root: "I1",
            neighborhoods: [{slug: "lou", title: "Louisville", stops: []}],
            voyages: [{slug: "goethe-1843", title: "Ship Goethe", people: ["I50"]}],
            villages: [
              {
                slug: "werra", short: "Werra Valley", title: "Werra Valley",
                surnames: ["Houlette", "Wiedemann", "Rauber"],
                places: [{name: "Herda", lat: 50.916, lon: 10.088, people: ["I50"]}],
                ties: [
                  {kind: "godparent", families: ["Houlette", "Wiedemann"], people: ["I50"]},
                  {kind: "witness", families: ["Wiedemann", "Rauber"], people: ["I50"]}
                ]
              },
              {
                slug: "rowan", short: "Rowan Creeks", title: "Rowan Creeks",
                surnames: ["Trexler", "Morgan"],
                places: [{name: "Dutch Second Creek", lat: 35.61, lon: -80.38, people: ["I60"]}],
                ties: [{kind: "neighbor", families: ["Trexler", "Morgan"], people: ["I60"]}]
              },
              {
                slug: "baden", short: "Baden & Palatinate", title: "Baden & Palatinate",
                surnames: ["Kinberger", "Weiler"],
                places: [{name: "Moersch", lat: 48.96, lon: 8.31, people: ["I50", "I60"]}],
                ties: [{kind: "marriage", families: ["Kinberger", "Weiler"], people: ["I50", "I60"]}]
              }
            ]
          };
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: []},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I50: {n: "Old Houlette", sn: "Houlette", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F3"]},
            I60: {n: "Old Trexler", sn: "Trexler", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F4"]},
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
          };
          ME = {anchor: "I3", self: true};
          JSON.stringify({
            momOwn: villagesForSide("own").list.map(v => v.slug),
            momSpouse: villagesForSide("spouse").list.map(v => v.slug),
            momBoth: villagesForSide("both").list.map(v => v.slug),
            pVl: personVillages("I50").map(v => v.slug),
            svgActive: familyCircleSvg(D.villages[0], "Wiedemann"),
            distMi: fmtMiles(haversineMiles([50.916, 10.088], [50.941, 10.068])),
            switchHtml: mapSwitchHtml("villages"),
          })""")
        self.assertEqual(sorted(out["momOwn"]), ["baden", "rowan"])
        self.assertEqual(sorted(out["momSpouse"]), ["baden", "werra"])
        self.assertEqual(sorted(out["momBoth"]), ["baden", "rowan", "werra"])
        self.assertEqual(sorted(out["pVl"]), ["baden", "werra"])
        self.assertIn('data-vlsn="Wiedemann"', out["svgActive"])
        self.assertIn("mi (", out["distMi"])
        self.assertIn("Ancestral villages", out["switchHtml"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_plat_geometry_and_side_filtering(self):
        out = self.run_app("""
          D = {
            root: "I1",
            neighborhoods: [{slug: "lou", title: "Louisville", stops: []}],
            voyages: [{slug: "goethe-1843", title: "Ship Goethe", people: ["I50"]}],
            villages: [{slug: "werra", title: "Werra Valley", places: []}],
            plats: [
              {
                slug: "littleton", short: "Littleton", tract_name: "Littleton", title: "Littleton (390a)",
                y: 1786, acres: 390, unit: "perches", lat: 40.23, lon: -80.18,
                people: ["I50"],
                courses: [
                  {dir: "N 30 E", len: 120, corner: "White Oak"},
                  {dir: "S 60 E", len: 160, corner: "Hickory", water: true, by: "Chartiers Creek"},
                  {dir: "S 30 W", len: 120, corner: "Black Oak"},
                  {dir: "N 60 W", len: 160, corner: "Spanish Oak", close: true}
                ],
                transfers: [{date: "1788", kind: "Patent", people: ["I50"], summary: "Patented."}]
              },
              {
                slug: "panther-creek", short: "Panther Creek", tract_name: "Panther Creek", title: "Panther Creek (346a)",
                y: 1791, acres: 346, unit: "chains", lat: 35.61, lon: -80.38,
                people: ["I60"],
                courses: [
                  {dir: "N", len: 58.8, corner: "Hickory"},
                  {dir: "E", len: 58.8, corner: "White Oak"},
                  {dir: "S", len: 58.8, corner: "Post"},
                  {dir: "W", len: 58.8, corner: "Pine", close: true}
                ],
                transfers: [{date: "1806", kind: "Gift deed", people: ["I60"], summary: "PT gift deed."}]
              }
            ]
          };
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: []},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I50: {n: "Old Houlette", sn: "Houlette", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F3"]},
            I60: {n: "Old Trexler", sn: "Trexler", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F4"]},
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
          };
          ME = {anchor: "I3", self: true};
          const g = platGeometry(D.plats[0]);
          const lls = platGeoLatLngs(D.plats[0]);
          JSON.stringify({
            momOwn: platsForSide("own").list.map(p => p.slug),
            momSpouse: platsForSide("spouse").list.map(p => p.slug),
            momBoth: platsForSide("both").list.map(p => p.slug),
            pPl: personPlats("I50").map(p => p.slug),
            vertCount: g.verts.length,
            edgeCount: g.edges.length,
            llCount: lls.length,
            svgFull: surveyPlatSvg(D.plats[0], false),
            svgMini: surveyPlatSvg(D.plats[0], true),
            switchHtml: mapSwitchHtml("plats"),
          })""")
        self.assertEqual(out["momOwn"], ["panther-creek"])
        self.assertEqual(out["momSpouse"], ["littleton"])
        self.assertEqual(sorted(out["momBoth"]), ["littleton", "panther-creek"])
        self.assertEqual(out["pPl"], ["littleton"])
        self.assertEqual(out["vertCount"], 4)
        self.assertEqual(out["edgeCount"], 4)
        self.assertEqual(out["llCount"], 4)
        self.assertIn("Littleton", out["svgFull"])
        self.assertIn("Creek / river line", out["svgFull"])
        self.assertIn('class="plmini"', out["svgMini"])
        self.assertIn("Land &amp; plats", out["switchHtml"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_curiosities_side_filtering_and_story_switcher(self):
        out = self.run_app("""
          D = {
            root: "I1",
            stories: [{slug: "01-houlette", title: "Across the Atlantic"}],
            curiosities: [
              {slug: "cauldron-1696", short: "1696 cauldron", title: "Iron Cauldron Arms", kind: "weather", y: 1696, emblem: "cauldron", people: ["I50"]},
              {slug: "fish-dams-1832", short: "Yadkin fish dams", title: "Yadkin Fish Dams", kind: "lawsuits", y: 1832, people: ["I60"]}
            ]
          };
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: []},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I50: {n: "Old Houlette", sn: "Houlette", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F3"]},
            I60: {n: "Old Trexler", sn: "Trexler", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F4"]},
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
          };
          ME = {anchor: "I3", self: true};
          SIDE = "own";
          JSON.stringify({
            momOwn: curiositiesForSide("own").list.map(c => c.slug),
            momSpouse: curiositiesForSide("spouse").list.map(c => c.slug),
            momBoth: curiositiesForSide("both").list.map(c => c.slug),
            pCu: personCuriosities("I50").map(c => c.slug),
            swHtml: storySwitchHtml("curiosities"),
            embSvg: cuEmblemSvg("cauldron"),
          })""")
        self.assertEqual(out["momOwn"], ["fish-dams-1832"])
        self.assertEqual(out["momSpouse"], ["cauldron-1696"])
        self.assertEqual(sorted(out["momBoth"]), ["cauldron-1696", "fish-dams-1832"])
        self.assertEqual(out["pCu"], ["cauldron-1696"])
        self.assertIn("Cabinet of curiosities (1)", out["swHtml"])
        self.assertIn("Branch chapters (1)", out["swHtml"])
        self.assertIn('class="cuemblem"', out["embSvg"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_signatures_side_filtering_and_specimens(self):
        out = self.run_app("""
          D = {
            root: "I1",
            signatures: [
              {slug: "houlette-1764", short: "1764 signature", title: "Louis Houlette", kind: "french", specimen_kind: "paraphe", y: 1764, diplomatic: "louis houlette", people: ["I50"]},
              {slug: "trexler-1806", short: "1806 PT mark", title: "Peter Trexler", kind: "monogram", specimen_kind: "mark", mark_left: "Peter", mark_symbol: "PT", mark_right: "Trexler", y: 1806, diplomatic: "Peter [PT] Trexler", people: ["I60"]},
              {slug: "morgan-1832", short: "1832 signature", title: "Nathan Morgan", kind: "english", y: 1832, diplomatic: "Nathan Morgan", file: "sources/1832-oath.jpg", crop: [50, 64, 41, 7.5], people: ["I60"]},
              {slug: "wiedemann-1843", short: "1843 signature", title: "Christian Wiedemann", kind: "kurrent", y: 1843, diplomatic: "Christian Wiedemann", people: ["I50"]}
            ]
          };
          IMG = {k1: {src: "img/oath.webp", w: 1000, h: 1400, file: "sources/1832-oath.jpg", people: ["I60"]}};
          Object.assign(FILEKEY, {"sources/1832-oath.jpg": "k1"});
          P = {
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F1"], fams: []},
            I2: {n: "Dad Houlette", sn: "Houlette", sx: "M", by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Trexler", sn: "Trexler", sx: "F", by: 1950, famc: ["F4"], fams: ["F1"]},
            I50: {n: "Old Houlette", sn: "Houlette", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F3"]},
            I60: {n: "Old Trexler", sn: "Trexler", sx: "M", by: 1800, dy: 1870, famc: [], fams: ["F4"]},
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1"]},
            F3: {h: "I50", w: null, c: ["I2"]},
            F4: {h: "I60", w: null, c: ["I3"]},
          };
          ME = {anchor: "I3", self: true};
          FAMSCOPE = null;
          SIDE = "own";
          JSON.stringify({
            momOwn: signaturesForSide("own").list.map(s => s.slug),
            momSpouse: signaturesForSide("spouse").list.map(s => s.slug),
            momBoth: signaturesForSide("both").list.map(s => s.slug),
            pSg: personSignatures("I60").map(s => s.slug),
            recSw: recordSwitchHtml("signatures", 10),
            cropHtml: sigSpecimenHtml(D.signatures[2]),
            markHtml: sigSpecimenHtml(D.signatures[1]),
            eraHtml: sigEraChartHtml(D.signatures),
          })""")
        self.assertEqual(out["momOwn"], ["trexler-1806", "morgan-1832"])
        self.assertEqual(out["momSpouse"], ["houlette-1764", "wiedemann-1843"])
        self.assertEqual(sorted(out["momBoth"]), ["houlette-1764", "morgan-1832", "trexler-1806", "wiedemann-1843"])
        self.assertEqual(out["pSg"], ["trexler-1806", "morgan-1832"])
        self.assertIn("Original documents (10)", out["recSw"])
        self.assertIn("In their own hand (2)", out["recSw"])
        self.assertIn('viewBox="500.0 896.0 410.0 105.0"', out["cropHtml"])
        self.assertIn("PT", out["markHtml"])
        self.assertIn("1700–1775", out["eraHtml"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_grouped_navbar_adapts_to_available_features(self):
        out = self.run_app("""
          P = {}; F = {}; PL = {};
          D = {stories: [{slug: "s1"}]};
          const minimalHtml = navHtml();
          const minimalTabs = navGroups().map(g => [g.tab, g.label, g.items.length]);
          D = {
            stories: [{slug: "s1"}],
            neighborhoods: [{slug: "lou", stops: []}],
            voyages: [{slug: "v1", people: []}],
            villages: [{slug: "vl1", places: []}],
            plats: [{slug: "pl1", courses: []}],
            curiosities: [{slug: "c1"}],
            service: [{person: "I1", stops: []}],
            signatures: [{slug: "sg1"}],
          };
          const richHtml = navHtml();
          const richTabs = navGroups().map(g => [g.tab, g.label, g.items.length]);
          JSON.stringify({
            minimalTabs,
            richTabs,
            minimalHasSingleMapLink: minimalHtml.includes('data-tab="map"') && !minimalHtml.includes('data-navbtn="map"'),
            richHasAllDropdowns: ["tree", "map", "stories", "work", "records"].every(t => richHtml.includes(`data-navbtn="${t}"`)),
            tabOfCuriosities: TAB_OF.curiosities,
            tabOfService: TAB_OF.service,
            tabOfNumbers: TAB_OF.numbers,
            tabOfYears: TAB_OF.years,
            tabOfTimeMachine: TAB_OF.timemachine,
            tabOfAlmanac: TAB_OF.almanac,
            tabOfSignatures: TAB_OF.signatures,
          })""")
        self.assertEqual(out["minimalTabs"], [
            ["home", "Home", 0],
            ["tree", "Family tree", 4],
            ["map", "Map", 1],
            ["stories", "Stories", 1],
            ["work", "Life & work", 4],
            ["records", "Records", 1],
        ])
        self.assertEqual(out["richTabs"], [
            ["home", "Home", 0],
            ["tree", "Family tree", 4],
            ["map", "Places & maps", 5],
            ["stories", "Stories", 3],
            ["work", "Life & work", 4],
            ["records", "Records", 2],
        ])
        self.assertTrue(out["minimalHasSingleMapLink"])
        self.assertTrue(out["richHasAllDropdowns"])
        self.assertEqual(out["tabOfCuriosities"], "stories")
        self.assertEqual(out["tabOfService"], "stories")
        self.assertEqual(out["tabOfNumbers"], "work")
        self.assertEqual(out["tabOfYears"], "work")
        self.assertEqual(out["tabOfTimeMachine"], "work")
        self.assertEqual(out["tabOfAlmanac"], "work")
        self.assertEqual(out["tabOfSignatures"], "records")

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_magic_lens_highlighting_and_word_spotter(self):
        out = self.run_app("""
          const spots = [
            {w: "8. 7bris", m: "8 September 1671 (baptism)", k: "date"},
            {w: "Diederich Morhauß", m: "Diederich Morhauss (father)", k: "person"},
            {w: "Patrini", m: "godparents / sponsors (Latin)", k: "term"},
          ];
          const im = {
            yr: 1671,
            lens: {
              lang: "Latin",
              orig: "8. 7bris\\nDiederich Morhauß & Patrini",
              plain: "Baptized on 8 September 1671.",
              spots,
              notes: ['"Morhauß": also readable as Morhaus.'],
            },
          };
          LB.tab = "both"; LB.hi = "8. 7bris";
          const bothHtml = lensPanelHtml(im);
          LB.tab = "quiz"; LB.quizIdx = 0; LB.quizSolved = false; LB.quizPick = "";
          const quizHtml = lensPanelHtml(im);
          const choices = lensQuizChoices(spots, 0);
          JSON.stringify({bothHtml, quizHtml, choices})""")
        self.assertIn('<mark class="lbmark on" data-spotw="8. 7bris"', out["bothHtml"])
        self.assertIn("Diederich Morhauß</mark> &amp; <mark", out["bothHtml"])
        self.assertIn("In plain English", out["bothHtml"])
        self.assertEqual(len(out["choices"]), 3)
        self.assertIn("8. 7bris", out["choices"])
        self.assertIn("8 September 1671 (baptism)", out["quizHtml"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_progressive_merge_privacy_prompts_dual_year_and_safe_links(self):
        out = self.run_app("""
          D = {
            root: "I1",
            partial: true,
            people: {
              I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, lv: 1, famc: ["F1"], fams: []},
              I2: {n: "Living Dad", sn: "Houlette", sx: "M", by: 1950, lv: 1, famc: ["F2"], fams: ["F1"]},
              I3: {n: "Late Grandma", sn: "Kuethe", sx: "F", by: 1922, dy: 2005, rc: 1, famc: [], fams: ["F2"], img: ["pub1", "pub2"]},
              I4: {n: "Jan Michalak", sn: "Michalak", sx: "M", by: 1875, dy: 1948, famc: [], fams: [], img: ["scan1", "scan2"]},
            },
            fams: {
              F1: {h: "I2", w: null, c: ["I1"]},
              F2: {h: null, w: "I3", c: ["I2"]},
            },
            places: {"Louisville, Jefferson, Kentucky, USA": {lat: 38.25, lon: -85.75, name: "Louisville"}},
            images: {
              pub1: {src: "img/p1.webp", people: ["I3"]},
              pub2: {src: "img/p2.webp", people: ["I3"]},
              scan1: {src: "img/s1.webp", people: ["I4"]},
              scan2: {src: "img/s2.webp", people: ["I4"]},
            },
            stories: [],
            curiosities: [{slug: "pub-cu", title: "Old scene", people: ["I4"]}],
            service: [],
            signatures: [],
            neighborhoods: [{slug: "lou", title: "Louisville", stops: [{title: "1900 Bakery", people: ["I4"]}]}],
          };
          P = D.people; F = D.fams; PL = D.places; IMG = D.images;
          ME = {email: "ryan@example.com", anchor: "I1", self: true};
          // Archive shard arrives first or second; private merge must preserve public img keys!
          mergeArchiveData({
            people: {
              I4: {notes: ["Cited with @I3@ in Louisville."], story: ["<p>Jan worked in Louisville.</p>"], ev: [{t: "Lived", y: 1910, d: "1910", pk: "Louisville, Jefferson, Kentucky, USA"}]},
            },
            fams: {},
            images: {scan1: {cite: "1910 Census, naming @I4@"}},
            curiosities: [{slug: "pub-cu", title: "Old scene", people: ["I4"]}, {slug: "arch-cu", title: "Second scene", people: ["I4"]}],
          });
          applyPrivate({
            people: {
              I3: {img: ["priv1"], ev: [{t: "Lived", y: 1950, d: "1950", pk: "1234 Bardstown Rd, Louisville, Jefferson, Kentucky, USA"}]},
              I4: {img: ["priv2"]},
            },
            fams: {F99: {h: "I4", w: null, c: []}},
            images: {priv1: {src: "img/pv1.webp", people: ["I3"]}, priv2: {src: "img/pv2.webp", people: ["I4"]}},
            curiosities: [{slug: "priv-cu", title: "Private scene", people: ["I3"]}],
            neighborhoods: [{slug: "lou", title: "Louisville", stops: [{title: "1955 House", people: ["I3"]}]}],
          });
          const prompts = buildMemoryPrompts();
          JSON.stringify({
            i3Imgs: P.I3.img,
            i4Imgs: P.I4.img,
            hasF99: !!F.F99,
            cuSlugs: D.curiosities.map(c => c.slug),
            louStops: D.neighborhoods[0].stops.map(s => s.title),
            promptIds: prompts.map(p => p.k),
            shortAddr: memShortPlace("1234 Bardstown Rd, Ward 3, Not Stated, Louisville, Jefferson, Kentucky, USA"),
            dualDate: parseAlmDate("28 FEB 1729/30"),
            foldPolishGerman: fold("Żegocin Mörsch Morhauß Ærø"),
            safeBad: safeHref("javascript:alert(1)"),
            safeGood: safeHref("https://familysearch.org/ark:/61903/1:1:XYZ"),
            citeLinked: citeHtml("Named with @I4@ and @I9999@ in deed"),
          })""")
        self.assertEqual(out["i3Imgs"], ["pub1", "pub2", "priv1"])
        self.assertEqual(out["i4Imgs"], ["scan1", "scan2", "priv2"])
        self.assertTrue(out["hasF99"])
        self.assertEqual(out["cuSlugs"], ["pub-cu", "arch-cu", "priv-cu"])
        self.assertEqual(out["louStops"], ["1900 Bakery", "1955 House"])
        # Other living relatives (I2) never appear in memory prompts; only reader's present-tense self prompt (I1) and deceased Grandma (I3) do.
        self.assertEqual(out["promptIds"], ["I1", "I3"])
        self.assertNotIn("I2", out["promptIds"])
        # memShortPlace strips street numbers, Ward, and "Not Stated".
        self.assertEqual(out["shortAddr"], "Louisville, Kentucky")
        # Dual-year Old Style / New Style date parses to 1730, month 1 (Feb), day 28.
        self.assertEqual(out["dualDate"], {"y": 1730, "mon": 1, "day": 28, "exact": True})
        # fold() handles Polish/German/Nordic letters.
        self.assertEqual(out["foldPolishGerman"], "zegocin morsch morhauss aero")
        # safeHref rejects javascript: and allows https:.
        self.assertEqual(out["safeBad"], "#/")
        self.assertEqual(out["safeGood"], "https://familysearch.org/ark:/61903/1:1:XYZ")
        # citeHtml linkifies known @I4@ to person link and leaves unknown @I9999@ harmlessly escaped.
        self.assertIn('href="#/p/I4"', out["citeLinked"])
        self.assertIn("Jan Michalak", out["citeLinked"])

    def test_span_end_year_extracts_multi_year_spans_without_point_uncertainty(self):
        self.assertAlmostEqual(bs.span_end_year("FROM 5 MAR 1943 TO 5 APR 1946", "EVEN", "Military service"), 1946.261, places=3)
        self.assertEqual(bs.span_end_year("BET 1753 AND 1759", "OCCU", "Occupation"), 1759.0)
        self.assertEqual(bs.span_end_year("1949-1958", "RESI", "Lived"), 1958.0)
        self.assertIsNone(bs.span_end_year("BET APR 1950 AND MAY 1963", "MARR", "Married"))
        self.assertIsNone(bs.span_end_year("BET 1630 AND 1632", "BIRT", "Born"))
        self.assertIsNone(bs.span_end_year("BEF 1880", "DEAT", "Died"))

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_time_machine_bounds_snapshots_and_living_exclusion(self):
        out = self.run_app("""
          D = {root: "I1", history: [{y: 1943, y2: 1945, regions: ["world"], title: "Second World War", text: "Global conflict."}]};
          P = {
            I1: {lv: 1, by: 1980, sx: "M", famc: ["F1"], fams: []},
            I2: {
              n: "Robert Houlette", sn: "Houlette", sx: "M", by: 1922, dy: 2001, famc: [], fams: ["F1"],
              ev: [
                {t: "Born", d: "20 Jun 1922", y: 1922.47, pl: "Ohio", pk: "Ohio, USA", tx: ""},
                {t: "Military service", d: "5 Mar 1943 to 5 Apr 1946", y: 1943.18, y2: 1946.26, pl: "Normandy", pk: "Normandy, France", tx: "Army"},
                {t: "Occupation", d: "1949 to 1958", y: 1949.0, y2: 1958.0, pl: "Louisville, Kentucky", pk: "Louisville, Kentucky, USA", tx: "Department head"},
                {t: "Died", d: "26 Oct 2001", y: 2001.82, pl: "Louisville, Kentucky", pk: "Louisville, Kentucky, USA", tx: ""},
              ],
              img: [],
            },
            I3: {
              n: "Christophe Lemonier", sn: "Lemonier", sx: "M", by: 1620, dy: 1682, dq: "before ", famc: [], fams: [],
              ev: [
                {t: "Born", d: "1620", y: 1620, pl: "Rugles", pk: "Rugles, France", tx: ""},
                {t: "Buried", d: "18 Apr 1682", y: 1682.3, pl: "Rugles", pk: "Rugles, France", tx: ""},
                {t: "Died", d: "before 19 Apr 1682", y: 1682.3, pl: "Rugles", pk: "Rugles, France", tx: ""},
              ],
            },
            I4: {
              n: "Anne Guerin", sn: "Guerin", sx: "F", by: 1565, bq: "about ", dy: 1657, dq: "before ", famc: [], fams: [],
              ev: [
                {t: "Born", d: "about 1565", y: 1565, pl: "Rugles", pk: "Rugles, France", tx: ""},
                {t: "Lived", d: "1600", y: 1600, pl: "Rugles", pk: "Rugles, France", tx: ""},
                {t: "Died", d: "before 1657", y: 1657, pl: "Rugles", pk: "Rugles, France", tx: ""},
              ],
            },
            I5: {
              n: "Johann Brenneisen", sn: "Brenneisen", sx: "M", by: 1747, dy: 1824, dq: "after ", famc: [], fams: [],
              ev: [
                {t: "Born", d: "1747", y: 1747, pl: "Lancaster", pk: "Lancaster, Pennsylvania, USA", tx: ""},
                {t: "Died", d: "after 1824", y: 1824, pl: "Westmoreland, Pennsylvania", pk: "Westmoreland, Pennsylvania, USA", tx: ""},
              ],
            },
          };
          F = {F1: {h: "I2", w: null, c: ["I1"], ev: []}};
          PL = {}; IMG = {}; H = D.history;
          ME = {anchor: "I1", self: false};
          const ageAnon = tmReaderAge();
          ME = {anchor: "I1", self: true};
          const ageSigned = tmReaderAge();
          const bLiving = tmLifeBounds("I1");
          const bRobert = tmLifeBounds("I2");
          const bChris = tmLifeBounds("I3");
          const bAnne = tmLifeBounds("I4");
          const bJohann = tmLifeBounds("I5");
          const pool = tmBuildPool();
          const snap1944 = tmSnapshotAtYear("I2", 1944, bRobert, pool.boundsMap, 0);
          const snap1953 = tmSnapshotAtYear("I2", 1953, bRobert, pool.boundsMap, 0);
          const snap1824 = tmSnapshotAtYear("I5", 1824, bJohann, pool.boundsMap, 0);
          const hist1944 = tmHistoryForYear(1944, [snap1944]);
          JSON.stringify({
            ageAnon,
            ageSigned,
            bLiving,
            bRobert,
            bChris,
            bAnne,
            bJohann,
            poolIds: pool.items.map(x => x.k),
            snap1944,
            snap1953,
            snap1824,
            histTitles: hist1944.map(h => h.title),
          })""")
        self.assertIsNone(out["ageAnon"])
        self.assertGreaterEqual(out["ageSigned"], 45)
        self.assertIsNone(out["bLiving"])
        self.assertNotIn("I1", out["poolIds"])
        self.assertEqual(out["bChris"]["endY"], 1682)
        self.assertEqual(out["bChris"]["diedIn"], 1682)
        self.assertEqual(out["bAnne"]["endY"], 1600)
        self.assertIsNone(out["bAnne"]["diedIn"])
        self.assertTrue(out["bAnne"]["approxAge"])
        self.assertEqual(out["bJohann"]["endY"], 1824)
        self.assertIsNone(out["bJohann"]["diedIn"])
        self.assertEqual(out["snap1944"]["age"], 22)
        self.assertTrue(any("Military service" in e["text"] for e in out["snap1944"]["events"]))
        self.assertTrue(any("Department head" in e["text"] for e in out["snap1953"]["events"]))
        self.assertTrue(any("Recorded alive (1824)" in e["text"] for e in out["snap1824"]["events"]))
        self.assertFalse(any("Passed away" in e["text"] for e in out["snap1824"]["events"]))
        self.assertEqual(out["histTitles"], ["Second World War"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_spouse_side_toggle_across_all_features(self):
        out = self.run_app("""
          P = {
            I1: {n: "Alex", lv: 1, by: 1985, sx: "M", famc: ["F1"], fams: ["F10"]},
            I2: {n: "Pat", lv: 1, by: 1986, sx: "F", famc: ["F2"], fams: ["F10"]},
            I3: {n: "Child", lv: 1, by: 2015, sx: "M", famc: ["F10"], fams: []},
            I10: {
              n: "Own Ancestor", sn: "Adler", sx: "M", by: 1850, dy: 1920, famc: [], fams: ["F1"],
              ev: [
                {t: "Born", d: "1850", y: 1850, pl: "Bremen", pk: "Bremen, Germany", tx: ""},
                {t: "Immigrated", d: "1872", y: 1872, pl: "Baltimore, Maryland", pk: "Baltimore, Maryland, USA", tx: ""},
                {t: "Died", d: "1920", y: 1920, pl: "Ohio", pk: "Ohio, USA", tx: ""},
              ],
            },
            I20: {
              n: "Spouse Ancestor", sn: "Berg", sx: "F", by: 1855, dy: 1930, famc: [], fams: ["F2"],
              ev: [
                {t: "Born", d: "1855", y: 1855, pl: "Devon, England", pk: "Devon, England", tx: ""},
                {t: "Lived", d: "1880", y: 1880, pl: "Spokane, Washington", pk: "Spokane, Washington", tx: ""},
                {t: "Died", d: "1930", y: 1930, pl: "Oregon", pk: "Oregon", tx: ""},
              ],
            },
            I99: {n: "Solo Reader", lv: 1, sx: "F", famc: [], fams: []},
          };
          F = {
            F1: {h: "I10", w: null, c: ["I1"], ev: []},
            F2: {h: null, w: "I20", c: ["I2"], ev: []},
            F10: {h: "I1", w: "I2", c: ["I3"], ev: []},
          };
          IMG = {
            k1: {yr: 1880, people: ["I10"], file: "a.jpg", title: "Own doc", cite: "c"},
            k2: {yr: 1890, people: ["I20"], file: "b.jpg", title: "Spouse doc", cite: "c"},
          };
          PL = {}; H = []; LINES = [];
          D = {
            root: "I3",
            people: P, fams: F, images: IMG, places: PL, history: H, lines: LINES,
            neighborhoods: [{slug: "own-city", stops: [{people: ["I10"]}]}],
            voyages: [{slug: "own-ship", y: 1872, ship: "Hansa", people: ["I10"]}],
            villages: [{slug: "own-vl", places: [{people: ["I10"]}], ties: []}],
            plats: [{slug: "own-pl", y: 1875, people: ["I10"], courses: []}],
            curiosities: [{slug: "own-cu", y: 1880, people: ["I10"]}],
            signatures: [{slug: "own-sg", y: 1885, people: ["I10"]}],
            stories: [{slug: "own-st", line: "Adler", steps: [{person: "I10"}]}],
            service: [{person: "I10", war: "Civil War", stops: []}],
          };
          VY.cache = null; FAMSCOPE = null;
          for (const k of Object.keys(UPC)) delete UPC[k];
          for (const k of Object.keys(MYLINES_CACHE)) delete MYLINES_CACHE[k];
          ME = {anchor: "I1", self: true};
          const ownCounts = {
            nb: neighborhoodsForSide("own").list.length,
            vy: voyagesForSide("own").list.length,
            vl: villagesForSide("own").list.length,
            pl: platsForSide("own").list.length,
            cu: curiositiesForSide("own").list.length,
            sg: signaturesForSide("own").list.length,
            st: storiesForSide("own").list.length,
            sv: serviceForSide("own").list.length,
            rc: recordsForSide("own").list,
          };
          const spCounts = {
            nb: neighborhoodsForSide("spouse"),
            vy: voyagesForSide("spouse").list.map(v => v.slug),
            vl: villagesForSide("spouse"),
            pl: platsForSide("spouse"),
            cu: curiositiesForSide("spouse"),
            sg: signaturesForSide("spouse"),
            st: storiesForSide("spouse"),
            sv: serviceForSide("spouse"),
            rc: recordsForSide("spouse").list,
          };
          SIDE = "spouse"; CU.allSides = false;
          expandToBothSides(CU, "allSides", curiositiesForSide);
          const afterExpandSide = SIDE;
          const afterExpandCu = curiositiesForSide(SIDE, CU.allSides).list.length;
          // Unlinked single reader without spouse toggle still sees curated fallback
          ME = {anchor: "I99", self: false}; FAMSCOPE = null;
          const unlinkedCu = curiositiesForSide("own").list.length;
          JSON.stringify({ownCounts, spCounts, afterExpandSide, afterExpandCu, unlinkedCu})""")
        self.assertEqual(out["ownCounts"]["nb"], 1)
        self.assertEqual(out["ownCounts"]["vy"], 1)
        self.assertEqual(out["ownCounts"]["vl"], 1)
        self.assertEqual(out["ownCounts"]["pl"], 1)
        self.assertEqual(out["ownCounts"]["cu"], 1)
        self.assertEqual(out["ownCounts"]["sg"], 1)
        self.assertEqual(out["ownCounts"]["st"], 1)
        self.assertEqual(out["ownCounts"]["sv"], 1)
        self.assertEqual(out["ownCounts"]["rc"], ["k1"])
        # Spouse side has 0 curated entries in nb/vl/pl/cu/sg/st/sv and must NOT leak own-side entries
        for k in ("nb", "vl", "pl", "cu", "sg", "st", "sv"):
            self.assertEqual(out["spCounts"][k]["list"], [], f"expected empty {k} on spouse side")
            self.assertTrue(out["spCounts"][k]["filtered"], f"expected filtered=True for {k}")
        # Spouse side auto-detects Washington/Oregon immigrant crossing and filters records to k2
        self.assertEqual(out["spCounts"]["vy"], ["auto-i20"])
        self.assertEqual(out["spCounts"]["rc"], ["k2"])
        # Expanding from empty spouse side switches SIDE to 'both'
        self.assertEqual(out["afterExpandSide"], "both")
        self.assertEqual(out["afterExpandCu"], 1)
        self.assertEqual(out["unlinkedCu"], 1)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_pedigree_collapse_diamond_double_cousins_and_side_toggle(self):
        out = self.run_app("""
          ROOTNAME = "Adrian";
          D = {root: "I900"};
          P = {
            // Viewer I1 descends from gateway couple I50 + I51 along 2 unequal-length lines (depths 4 and 5)
            // reuniting at I10 (child of cousin marriage I20 + I21), with upstream ancestor I60 above I50.
            I900: {sx: "M", lv: 1, famc: ["F_ROOT"], fams: []},
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", by: 1980, famc: ["F_PAR"], fams: ["F_ROOT"]},
            I2: {n: "Spouse Clean", sn: "Clean", sx: "F", by: 1981, famc: ["F_SP"], fams: ["F_ROOT"]},
            I200: {n: "Spouse Parent", sn: "Clean", sx: "M", by: 1948, dy: 2018, famc: [], fams: ["F_SP"]},
            I10: {n: "Luther Rejoin", sn: "Trexler", sx: "M", by: 1880, dy: 1950, famc: ["F_REJOIN"], fams: ["F_PAR"]},
            I20: {n: "Agnes Short", sn: "Eagle", sx: "F", by: 1852, dy: 1920, famc: ["F_B1"], fams: ["F_REJOIN"]},
            I21: {n: "Levi Long", sn: "Trexler", sx: "M", by: 1850, dy: 1918, famc: ["F_B2B"], fams: ["F_REJOIN"]},
            I30: {n: "Solomon Branch", sn: "Eagle", sx: "M", by: 1810, dy: 1880, famc: ["F_GATE"], fams: ["F_B1"]},
            I31: {n: "Polly Branch", sn: "Eagle", sx: "F", by: 1812, dy: 1885, famc: ["F_GATE"], fams: ["F_B2A"]},
            I41: {n: "Caleb Mid", sn: "Trexler", sx: "M", by: 1832, dy: 1899, famc: ["F_B2A"], fams: ["F_B2B"]},
            I50: {n: "George Gateway", sn: "Eagle", sx: "M", by: 1768, dy: 1847, famc: ["F_UP"], fams: ["F_GATE"]},
            I51: {n: "Mary Haldeman", sn: "Haldeman", sx: "F", by: 1770, dy: 1837, famc: [], fams: ["F_GATE"]},
            I60: {n: "John Upstream", sn: "Eagle", sx: "M", by: 1740, dy: 1805, famc: [], fams: ["F_UP"]},
            // Double-cousin married pair I70 + I71 sharing two independent couples (I80+I81 at [2,2], I82+I83 at [2,3])
            I70: {n: "John Macy Jr.", sn: "Macy", sx: "M", by: 1675, dy: 1751, famc: ["F_DC_J"], fams: ["F_DC_MAR"]},
            I71: {n: "Judith Worth", sn: "Worth", sx: "F", by: 1689, dy: 1767, famc: ["F_DC_W"], fams: ["F_DC_MAR"]},
            I72: {n: "John Macy Sr.", sn: "Macy", sx: "M", by: 1655, dy: 1691, famc: ["F_MACY"], fams: ["F_DC_J"]},
            I73: {n: "Deborah Gardner", sn: "Gardner", sx: "F", by: 1658, dy: 1712, famc: ["F_GARD"], fams: ["F_DC_J"]},
            I74: {n: "John Worth", sn: "Worth", sx: "M", by: 1666, dy: 1732, famc: ["F_WORTH"], fams: ["F_DC_W"]},
            I75: {n: "Miriam Gardner", sn: "Gardner", sx: "F", by: 1665, dy: 1702, famc: ["F_GARD"], fams: ["F_DC_W"]},
            I76: {n: "Sarah Macy", sn: "Macy", sx: "F", by: 1646, dy: 1701, famc: ["F_MACY"], fams: ["F_WORTH"]},
            I80: {n: "Richard Gardner", sn: "Gardner", sx: "M", by: 1626, dy: 1688, famc: [], fams: ["F_GARD"]},
            I81: {n: "Sarah Shattuck", sn: "Shattuck", sx: "F", by: 1632, dy: 1724, famc: [], fams: ["F_GARD"]},
            I82: {n: "Thomas Macy", sn: "Macy", sx: "M", by: 1608, dy: 1682, famc: [], fams: ["F_MACY"]},
            I83: {n: "Sarah Hopcott", sn: "Hopcott", sx: "F", by: 1612, dy: 1706, famc: [], fams: ["F_MACY"]},
          };
          F = {
            F_ROOT: {h: "I1", w: "I2", c: ["I900"]},
            F_PAR: {h: "I10", w: null, c: ["I1"]},
            F_SP: {h: "I200", w: null, c: ["I2"]},
            F_REJOIN: {h: "I21", w: "I20", c: ["I10"]},
            F_B1: {h: "I30", w: null, c: ["I20"]},
            F_B2A: {h: null, w: "I31", c: ["I41"]},
            F_B2B: {h: "I41", w: null, c: ["I21"]},
            F_GATE: {h: "I50", w: "I51", c: ["I30", "I31"]},
            F_UP: {h: "I60", w: null, c: ["I50"]},
            F_DC_MAR: {h: "I70", w: "I71", c: []},
            F_DC_J: {h: "I72", w: "I73", c: ["I70"]},
            F_DC_W: {h: "I74", w: "I75", c: ["I71"]},
            F_WORTH: {h: null, w: "I76", c: ["I74"]},
            F_GARD: {h: "I80", w: "I81", c: ["I73", "I75"]},
            F_MACY: {h: "I82", w: "I83", c: ["I72", "I76"]},
          };
          ME = {anchor: "I1", self: true}; FAMSCOPE = null;
          const dmGate = collapseDiamond("I1", "I50", 6);
          const dmUp = collapseDiamond("I1", "I60", 6);
          const ownT = tangledForSide("own");
          const spT = tangledForSide("spouse");
          const bothT = tangledForSide("both");
          const pInfoGate = personTangledInfo("I50");
          const pHtmlGate = personTangledHtml("I50", pInfoGate);
          const dcGroups = collateralLcaGroups("I70", "I71");
          const pInfoDc = personTangledInfo("I70");
          const pHtmlDc = personTangledHtml("I70", pInfoDc);
          // Flip viewer to I2 (whose own branch has 0 collapses)
          ME = {anchor: "I2", self: true}; FAMSCOPE = null;
          const cleanOwn = tangledForSide("own");
          const cleanSp = tangledForSide("spouse");
          // Unlinked public reader where I900 and I1 are living stubs without names
          delete P.I1.n; P.I1.lv = 1;
          delete P.I2.n; P.I2.lv = 1;
          ME = {anchor: "I900", self: false}; FAMSCOPE = null;
          const pubT = tangledForSide("own");
          const pubDm = collapseDiamond("I900", "I50", 6);
          JSON.stringify({
            dmGate,
            dmUpTrunk: dmUp.upperTrunk,
            dmUpSplit: [dmUp.splitAt, dmUp.splitMate],
            ownGateways: ownT.gateways.map(g => [g.top, g.mate, g.total, g.depths]),
            ownUp: ownT.upstream.map(u => u.top),
            ownMulti: ownT.multiCount,
            spGateways: spT.gateways,
            spMulti: spT.multiCount,
            bothGateways: bothT.gateways.map(g => [g.top, g.sideTag]),
            pHtmlGate,
            dcGroups: dcGroups.map(g => [g.top, g.mate, g.term, pluralKinTerm(g.term)]),
            pHtmlDc,
            cleanOwnCount: cleanOwn.gateways.length,
            cleanSpCount: cleanSp.gateways.length,
            pubGateways: pubT.gateways.map(g => g.top),
            pubRootName: relPersonName("I900"),
            pubLivingName: relPersonName("I1"),
            pubRejoinAt: pubDm.rejoinAt,
          })""")
        self.assertEqual(out["dmGate"]["total"], 2)
        self.assertEqual(out["dmGate"]["depths"], [4, 5])
        self.assertEqual(out["dmGate"]["upperTrunk"], ["I50"])
        self.assertEqual(out["dmGate"]["splitMate"], "I51")
        self.assertEqual(out["dmGate"]["rejoinAt"], "I10")
        self.assertEqual(out["dmGate"]["lowerStem"], ["I10", "I1"])
        self.assertEqual(out["dmUpTrunk"], ["I60", "I50"])
        self.assertEqual(out["dmUpSplit"], ["I50", "I51"])
        self.assertEqual(out["ownGateways"], [["I50", "I51", 2, [4, 5]]])
        self.assertEqual(out["ownUp"], ["I60"])
        self.assertEqual(out["ownMulti"], 3)
        self.assertEqual(out["spGateways"], [])
        self.assertEqual(out["spMulti"], 0)
        self.assertEqual(out["bothGateways"], [["I50", "Your side"]])
        self.assertIn("both your 2nd great-grandfather and 3rd great-grandfather", out["pHtmlGate"])
        self.assertEqual(out["dcGroups"], [
            ["I80", "I81", "1st cousin", "1st cousins"],
            ["I82", "I83", "1st cousin once removed", "1st cousins once removed"],
        ])
        self.assertIn("Double-cousin marriage", out["pHtmlDc"])
        self.assertIn("1st cousins once removed", out["pHtmlDc"])
        self.assertEqual(out["cleanOwnCount"], 0)
        self.assertEqual(out["cleanSpCount"], 1)
        self.assertEqual(out["pubGateways"], ["I50"])
        self.assertEqual(out["pubRootName"], "Adrian")
        self.assertEqual(out["pubLivingName"], "Living relative")
        self.assertEqual(out["pubRejoinAt"], "I10")

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_family_almanac_and_seasonal_rhythms_across_sides(self):
        out = self.run_app("""
          ROOTNAME = "Adrian";
          D = {root: "I900"};
          IMG = {};
          P = {
            I900: {sx: "M", lv: 1, famc: ["F_ROOT"], fams: []},
            // Living viewer & spouse: their dates populate personal quick-jump presets when viewYou() is true,
            // while NEVER appearing in buildAlmanacData's historical event list or seasonal charts.
            I1: {
              n: "Ryan Houlette", sn: "Houlette", sx: "M", lv: 1, by: 1980,
              famc: ["F_OWN"], fams: ["F_ROOT"],
              ev: [{t: "Born", d: "15 May 1980", ev: "Evidence: direct, original."}],
            },
            I2: {
              n: "Laura Rose", sn: "Rose", sx: "F", lv: 1, by: 1981,
              famc: ["F_SP"], fams: ["F_ROOT"],
              ev: [{t: "Born", d: "22 Sep 1981", ev: "Evidence: direct, original."}],
            },
            // Own-side ancestors: pre-1850 November wedding, Leap Day birth, baptism-only infant, census Lived ignored, weak lead skipped by default
            I10: {
              n: "Johann Schmidt", sn: "Schmidt", sx: "M", by: 1730, dy: 1802,
              famc: [], fams: ["F_OWN"],
              ev: [
                {t: "Born", d: "before 12 Mar 1730", ev: "Evidence: derived."},
                {t: "Christened", d: "12 Mar 1730", ev: "Evidence: direct, original."},
                {t: "Lived", d: "1 Jun 1790", ev: "Evidence: direct, original."},
                {t: "Died", d: "4 Nov 1802", ev: "Evidence: direct, original."},
                {t: "Will", d: "19 Oct 1802", ev: "Evidence: direct, original."},
              ],
            },
            I11: {
              n: "Anna Mueller", sn: "Mueller", sx: "F", by: 1732, dy: 1808,
              famc: [], fams: ["F_OWN"],
              ev: [
                {t: "Born", d: "29 Feb 1732", ev: "Evidence: direct, original."},
                {t: "Christened", d: "2 Mar 1732", ev: "Evidence: direct, original."},
                {t: "Died", d: "10 Jan 1808", ev: "Evidence: lead only. Online tree."},
              ],
            },
            // Spouse-side ancestors: 1850+ June wedding & month-only baptism
            I20: {
              n: "Ralph Copper", sn: "Copper", sx: "M", by: 1860, dy: 1930,
              famc: [], fams: ["F_SP"],
              ev: [
                {t: "Born", d: "8 Dec 1860", ev: "Evidence: direct, original."},
                {t: "Immigrated", d: "14 Nov 1882", ev: "Evidence: direct, original."},
              ],
            },
            I21: {
              n: "Martha Foxen", sn: "Foxen", sx: "F", by: 1862, dy: 1935,
              famc: [], fams: ["F_SP"],
              ev: [
                {t: "Christened", d: "Jun 1862", ev: "Evidence: direct, original."},
              ],
            },
          };
          F = {
            F_ROOT: {h: "I1", w: "I2", c: ["I900"], ev: [{t: "Married", d: "12 Oct 2010", ev: "Evidence: direct, original."}]},
            F_OWN: {h: "I10", w: "I11", c: ["I1"], ev: [{t: "Married", d: "14 Nov 1754", ev: "Evidence: direct, original."}]},
            F_SP: {h: "I20", w: "I21", c: ["I2"], ev: [{t: "Married", d: "18 Jun 1885", ev: "Evidence: direct, original."}]},
          };
          ME = {anchor: "I1", self: true}; FAMSCOPE = null;
          const pExact = parseAlmDate("29 Feb 1732");
          const pBadLeap = parseAlmDate("31 Feb 1732");
          const pBefore = parseAlmDate("before 12 Mar 1730");
          const pMonth = parseAlmDate("Jun 1862");
          const presetsSignedIn = almPersonalPresets();
          const ownChecked = buildAlmanacData("own", false);
          const ownWithLeads = buildAlmanacData("own", true);
          const spChecked = buildAlmanacData("spouse", false);
          const bothChecked = buildAlmanacData("both", false);
          // Unlinked reader sees 0 personal living presets and 0 living events in almanac
          ME = {anchor: "I900", self: false}; FAMSCOPE = null;
          const presetsPublic = almPersonalPresets();
          const pubBothCount = buildAlmanacData("both", false).exact.length;
          JSON.stringify({
            pExact, pBadLeap, pBefore, pMonth,
            presetsSignedIn: presetsSignedIn.map(x => [x.id, x.mon, x.day]),
            presetsPublic, pubBothCount,
            ownExactBadges: ownChecked.exact.map(x => [x.mon, x.day, x.badge, x.people]),
            ownWeakSkipped: ownChecked.weakExactSkipped,
            ownWithLeadsCount: ownWithLeads.exact.length,
            ownBirthsByMon: ownChecked.seasonal.births,
            ownBapFallback: ownChecked.seasonal.birthBapFallback,
            ownWedPreNov: ownChecked.seasonal.wedPre[10],
            spExactBadges: spChecked.exact.map(x => [x.mon, x.day, x.badge]),
            spMonthOnly: spChecked.monthOnly.map(x => [x.mon, x.badge]),
            spWedPostJun: spChecked.seasonal.wedPost[5],
            bothCount: bothChecked.exact.length,
            lwSw: lifeWorkSwitchHtml("almanac"),
            monParse: [almParseMonthToken("11"), almParseMonthToken("nov"), almParseMonthToken("December")],
          })""")
        self.assertEqual(out["pExact"], {"mon": 1, "day": 29, "y": 1732, "exact": True})
        self.assertIsNone(out["pBadLeap"])
        self.assertIsNone(out["pBefore"])
        self.assertEqual(out["pMonth"], {"mon": 5, "day": None, "y": 1862, "exact": False})
        self.assertEqual(out["presetsSignedIn"], [["me-bday", 4, 15], ["sp-bday", 8, 22], ["anniv", 9, 12]])
        self.assertEqual(out["presetsPublic"], [])
        self.assertEqual(out["pubBothCount"], 9)
        # Own side has 6 checked historical events + I1's own close-family birthday (strictly isolated from spouse I2)
        self.assertEqual(len(out["ownExactBadges"]), 7)
        self.assertTrue(any(b == "Family birthday" and p == ["I1"] for _, _, b, p in out["ownExactBadges"]))
        self.assertTrue(all("I2" not in p for _, _, _, p in out["ownExactBadges"]))
        self.assertEqual(out["ownWeakSkipped"], 1)
        self.assertEqual(out["ownWithLeadsCount"], 8)
        # Seasonal births remain strictly historical (deduplicating I11 and using Mar christening fallback for I10)
        self.assertEqual(out["ownBirthsByMon"][1], 1)  # Feb
        self.assertEqual(out["ownBirthsByMon"][2], 1)  # Mar (I10 fallback only, not I11 double-count)
        self.assertEqual(sum(out["ownBirthsByMon"]), 2)
        self.assertEqual(out["ownBapFallback"], 1)
        self.assertEqual(out["ownWedPreNov"], 1)
        # Spouse side isolates strictly to spouse ancestors + spouse I2's birthday
        self.assertEqual(sorted(out["spExactBadges"]), [[5, 18, "Wedding"], [8, 22, "Family birthday"], [10, 14, "Voyage"], [11, 8, "Birth"]])
        self.assertEqual(out["spMonthOnly"], [[5, "Baptism"]])
        self.assertEqual(out["spWedPostJun"], 1)
        self.assertEqual(out["bothCount"], 12)
        self.assertIn("Family almanac", out["lwSw"])
        self.assertEqual(out["monParse"], [10, 10, 11])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_mortality_medicine_and_survival_across_sides(self):
        out = self.run_app("""
          ROOTNAME = "Adrian";
          D = {
            root: "I900",
            curiosities: [
              {slug: "rugles-plague-brothers-of-charity-1632", short: "Rugles plague", title: "Rugles plague", people: ["I10"]},
              {slug: "glory-eller-ninety-four-years-1911", short: "Glory Eller 94", title: "Glory Eller 94", people: ["I12"]},
            ],
          };
          IMG = {};
          P = {
            I900: {sx: "M", lv: 1, famc: ["F_ROOT"], fams: []},
            I1: {n: "Ryan Houlette", sn: "Houlette", sx: "M", lv: 1, by: 1980, famc: ["F_OWN"], fams: ["F_ROOT"]},
            I2: {n: "Laura Rose", sn: "Rose", sx: "F", lv: 1, by: 1981, famc: ["F_SP"], fams: ["F_ROOT"]},
            // Own side: Seitenstechen, childbirth confinement peritonitis + census parity, exact-date 94-yr nonagenarian,
            // disambiguation "Identity: another man drowned" that must NOT be extracted, respectful self-harm normalization,
            // and open "died before 1800" terminus that must NOT count as nonagenarian.
            I10: {
              n: "Caspar Wiedemann", sn: "Wiedemann", sx: "M", by: 1781, dy: 1830,
              famc: ["F_OWN_UP"], fams: ["F_OWN"],
              ev: [{t: "Died", d: "14 Mar 1830", y: 1830, nt: ["Cause: Seitenstechen (pleurisy)"], ev: "Evidence: direct, original."}],
            },
            I11: {
              n: "Frances Kuethe", sn: "Kuethe", sx: "F", by: 1876, dy: 1914,
              famc: [], fams: ["F_OWN"],
              notes: ["1910 census: mother of 7 children, 5 living."],
              ev: [{t: "Died", d: "20 Apr 1914", y: 1914, nt: ["Cause: Peritonitis following confinement (13 days)"], ev: "Evidence: direct, original."}],
            },
            I12: {
              n: "Glory Eller", sn: "Eller", sx: "F", by: 1816, dy: 1911,
              famc: [], fams: ["F_OWN_UP"],
              ev: [
                {t: "Born", d: "5 Oct 1816", y: 1816},
                {t: "Died", d: "18 Jun 1911", y: 1911},
              ],
            },
            I13: {
              n: "Joseph Reiss", sn: "Reiss", sx: "M", by: 1765, dy: 1819,
              famc: [], fams: ["F_OWN_UP"],
              ev: [{t: "Buried", d: "19 Oct 1819", y: 1819, nt: [], ev: "Evidence: direct, original. Died 17 Oct 1819. Identity: another Joseph drowned in the Rhine in 1812."}],
            },
            I14: {
              n: "Charles Rehm", sn: "Rehm", sx: "M", by: 1857, dy: 1915,
              famc: ["F_OWN_UP"], fams: [],
              ev: [{t: "Died", d: "4 May 1915", y: 1915, nt: ["Cause: Suicide by shotgun"]}],
            },
            I15: {
              n: "Jeanne Hurel", sn: "Hurel", sx: "F", by: 1702, bq: "about ", dy: 1800, dq: "before ",
              famc: ["F_OWN_UP"], fams: [],
              ev: [{t: "Died", d: "before 1800", y: 1800}],
            },
            I16: {
              n: "Infant Sibling", sn: "Houlette", sx: "F", by: 1914, dy: 1914,
              famc: ["F_OWN"], fams: [],
              ev: [{t: "Died", d: "26 May 1914", y: 1914, nt: [], ev: "Evidence: direct, original. variolis tacta [smallpox]"}],
            },
            // Spouse side: cited paralytic stroke & 99-yr nonagenarian
            I20: {
              n: "Harrison Berkey", sn: "Berkey", sx: "M", by: 1888, dy: 1987,
              famc: [], fams: ["F_SP"],
              ev: [
                {t: "Born", d: "10 Jan 1888", y: 1888},
                {t: "Died", d: "20 Nov 1987", y: 1987},
              ],
            },
            I21: {
              n: "Dora Behrens", sn: "Behrens", sx: "F", by: 1825, dy: 1903,
              famc: [], fams: ["F_SP"],
              ev: [{t: "Died", d: "19 Oct 1903", y: 1903, nt: [], ev: "Evidence: direct, original. Died at the family home in Mt. Jackson at six o'clock on Monday morning, aged 78, of a paralytic stroke suffered two weeks before."}],
            },
          };
          F = {
            F_ROOT: {h: "I1", w: "I2", c: ["I900"]},
            F_OWN: {h: "I10", w: "I11", c: ["I1", "I16"]},
            F_OWN_UP: {h: "I13", w: "I12", c: ["I10", "I14", "I15"]},
            F_SP: {h: "I20", w: "I21", c: ["I2"]},
          };
          ME = {anchor: "I1", self: true}; FAMSCOPE = null;
          SIDE = "own";
          const ownTree = new Set(["I1", "I10", "I11", "I12", "I13", "I14", "I15", "I16"]);
          const ownMed = buildMedicineData(ownTree, ["F_OWN", "F_OWN_UP"]);
          SIDE = "spouse";
          const spTree = new Set(["I2", "I20", "I21"]);
          const spMed = buildMedicineData(spTree, ["F_SP"]);
          JSON.stringify({
            tabMed: TAB_OF.medicine,
            gloryLs: medTrueLifespan("I12"),
            jeanneLs: medTrueLifespan("I15"),
            reissCause: medExtractCause("I13"),
            ownCauses: ownMed.causes.map(c => [c.k, c.cat, c.cause]),
            ownNona: ownMed.nonagenarians.map(n => [n.k, n.age, n.exact]),
            ownMaternal: ownMed.maternal.map(m => [m.k, m.child]),
            ownParity: ownMed.parity,
            ownScenes: ownMed.medCuriosities.map(c => c.slug),
            spCauses: spMed.causes.map(c => [c.k, c.cat, c.cause]),
            spNona: spMed.nonagenarians.map(n => [n.k, n.age, n.exact]),
            spScenes: spMed.medCuriosities,
          })""")
        self.assertEqual(out["tabMed"], "work")
        self.assertEqual(out["gloryLs"], {"by": 1816, "dy": 1911, "age": 94, "exact": True})
        self.assertIsNone(out["jeanneLs"])
        self.assertIsNone(out["reissCause"])
        self.assertEqual(out["ownCauses"], [
            ["I10", "lung", "Seitenstechen (pleurisy)"],
            ["I11", "maternal", "Peritonitis following confinement (13 days)"],
            ["I16", "infectious", "Variolis tacta (smallpox)"],
            ["I14", "external", "Self-inflicted wound"],
        ])
        self.assertEqual(out["ownNona"], [["I12", 94, True]])
        self.assertEqual(out["ownMaternal"], [["I11", "I16"]])
        self.assertEqual(out["ownParity"], [{"k": "I11", "born": 7, "living": 5}])
        self.assertEqual(out["ownScenes"], ["rugles-plague-brothers-of-charity-1632", "glory-eller-ninety-four-years-1911"])
        self.assertEqual(out["spCauses"], [["I21", "vascular", "Paralytic stroke"]])
        self.assertEqual(out["spNona"], [["I20", 99, True]])
        self.assertEqual(out["spScenes"], [])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_sibling_perspectives_main_joined_and_inlaw_spouses(self):
        out = self.run_app("""
          ROOTNAME = "Adrian";
          OWNER = "Ryan";
          P = {
            I1: {n: "Ryan Main", sn: "Main", sx: "M", lv: 1, by: 1980, famc: ["F1"], fams: ["F2"]},
            I2: {n: "Dad Main", sn: "Main", sx: "M", lv: 1, by: 1950, famc: ["F3"], fams: ["F1"]},
            I3: {n: "Mom Main", sn: "Trex", sx: "F", lv: 1, by: 1952, famc: [], fams: ["F1"]},
            I11: {n: "Bro Main", sn: "Main", sx: "M", lv: 1, by: 1982, famc: ["F1"], fams: ["F11"]},
            I766: {n: "Dana Inlaw", sn: "Inlaw", sx: "F", lv: 1, by: 1983, famc: [], fams: ["F11"]},
            I50: {
              n: "George MainAnc", sn: "Main", sx: "M", by: 1840, dy: 1910, famc: [], fams: ["F3"],
              ev: [
                {t: "Born", d: "1840", y: 1840, pl: "Bremen", pk: "Bremen, Germany", tx: ""},
                {t: "Immigrated", d: "1865", y: 1865, pl: "Baltimore, Maryland", pk: "Baltimore, Maryland, USA", tx: ""},
                {t: "Died", d: "1910", y: 1910, pl: "Ohio", pk: "Ohio, USA", tx: ""},
              ],
            },
            I729: {n: "Laura Joined", sn: "Joined", sx: "F", lv: 1, by: 1981, famc: ["F100"], fams: ["F2"]},
            I730: {n: "Adrian Main", sn: "Main", sx: "M", lv: 1, by: 2015, famc: ["F2"], fams: []},
            I1000002: {n: "Joined Dad", sn: "Joined", sx: "M", lv: 1, by: 1951, famc: ["F101"], fams: ["F100"]},
            I1000003: {n: "Joined Mom", sn: "Rose", sx: "F", lv: 1, by: 1953, famc: [], fams: ["F100"]},
            I1000004: {n: "Joined Sib", sn: "Joined", sx: "M", lv: 1, by: 1985, famc: ["F100"], fams: []},
            I1000050: {
              n: "Joseph JoinedAnc", sn: "Joined", sx: "M", by: 1835, dy: 1905, famc: [], fams: ["F101"],
              ev: [
                {t: "Born", d: "1835", y: 1835, pl: "Devon, England", pk: "Devon, England", tx: ""},
                {t: "Lived", d: "1875", y: 1875, pl: "Oregon", pk: "Oregon, USA", tx: ""},
                {t: "Died", d: "1905", y: 1905, pl: "Oregon", pk: "Oregon, USA", tx: ""},
              ],
            },
          };
          F = {
            F1: {h: "I2", w: "I3", c: ["I1", "I11"], ev: []},
            F2: {h: "I1", w: "I729", c: ["I730"], ev: []},
            F3: {h: "I50", w: null, c: ["I2"], ev: []},
            F11: {h: "I11", w: "I766", c: [], ev: []},
            F100: {h: "I1000002", w: "I1000003", c: ["I729", "I1000004"], ev: []},
            F101: {h: "I1000050", w: null, c: ["I1000002"], ev: []},
          };
          IMG = {k1: {yr: 1870, people: ["I50"], file: "a.jpg", title: "Main doc", cite: "c"}};
          PL = {}; H = []; LINES = [];
          D = {
            root: "I730",
            joined: [{offset: 1000000, label: "Laura's family", same: ["I729", "I1", "I730"]}],
            people: P, fams: F, images: IMG, places: PL, history: H, lines: LINES,
            stories: [{slug: "main-st", line: "Main", title: "Main Story", subtitle: "Sub", steps: [{person: "I50"}]}],
            curiosities: [{slug: "main-cu", y: 1870, people: ["I50"]}],
            plats: [{slug: "main-pl", y: 1870, people: ["I50"], courses: []}],
            signatures: [{slug: "main-sg", y: 1870, people: ["I50"]}],
            service: [{person: "I50", war: "Civil War", stops: []}],
            neighborhoods: [{slug: "main-nb", stops: [{people: ["I50"]}]}],
            villages: [{slug: "main-vl", places: [{people: ["I50"]}], ties: []}],
            voyages: [{slug: "main-vy", y: 1865, ship: "Hansa", people: ["I50"]}],
          };
          const dummyEl = () => ({innerHTML: "", value: "", hidden: false, style: {}, classList: {add() {}, remove() {}, toggle() {}}, setAttribute() {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}});
          const viewEl = Object.assign(dummyEl(), {clientWidth: 900});
          document.querySelector = sel => sel === "#view" ? viewEl : dummyEl();
          document.querySelectorAll = () => [];
          globalThis.window = {scrollTo() {}};

          const reset = (anchor, name) => {
            ME = {anchor, self: true, name, email: "sib@example.org"};
            SIDE = "own"; FAMSCOPE = null; VY.cache = null;
            ST.allSides = false; CU.allSides = false; REC.all = false; VY.allSides = false;
            for (const k of Object.keys(UPC)) delete UPC[k];
            for (const k of Object.keys(MYLINES_CACHE)) delete MYLINES_CACHE[k];
          };

          // 1. Main-tree married sibling (I11, spouse I766 has 0 parents in tree)
          reset("I11", "Bro Main");
          showPerson("I50");
          const p50Html = viewEl.innerHTML;
          const mainSib = {
            hasSide: !!sideInfo(),
            ownFilter: hasOwnBranchFilter(),
            roots: activeRoots(),
            relLaura: relLabel("I729"),
            relJoinedAnc: relLabel("I1000050"),
            vyOwn: voyagesForSide("own").list.map(v => v.slug),
            vyFiltered: voyagesForSide("own").filtered,
            vySwitch: branchSwitchHtml(false, voyagesForSide),
            stOwn: storiesForSide("own").list.length,
            personStoryLink: p50Html.includes('href="#/story/main-st"') && p50Html.includes("Main Story"),
          };

          // 2. Joined-tree sibling (I1000004, Laura's brother)
          reset("I1000004", "Joined Sib");
          const jSt0 = storiesForSide("own");
          const jCu0 = curiositiesForSide("own");
          const jRc0 = recordsForSide("own");
          const jVy0 = voyagesForSide("own");
          showHome();
          const jHomeHtml = viewEl.innerHTML;
          showRelated("I1000004", "I50");
          const jRelHtml = viewEl.innerHTML;
          // Deep link on single-branch sibling auto-expands allSides
          syncSideForSlug(false, false, CU, "allSides");
          const jCuAfterDeepLink = curiositiesForSide("own", CU.allSides).list.length;
          const jCuSwitch = branchSwitchHtml(CU.allSides, curiositiesForSide);
          const joinedSib = {
            hasSide: !!sideInfo(),
            ownFilter: hasOwnBranchFilter(),
            roots: activeRoots(),
            relRyan: relLabel("I1"),
            relMainAnc: relLabel("I50"),
            st0: jSt0,
            cu0: jCu0,
            rc0: jRc0,
            vyOwn: jVy0.list.map(v => v.slug),
            vyFiltered: jVy0.filtered,
            cuAfterDeepLink: jCuAfterDeepLink,
            hasSwitchBackBtn: jCuSwitch.includes('data-allbranch="0"'),
            homeNoZeroRecords: !jHomeHtml.includes("0 original records") && !jHomeHtml.includes("Read a story"),
            relGrammar: jRelHtml.includes("You and George MainAnc are connected by marriage: your sister Laura Joined married Ryan Main, and George MainAnc is Ryan's grandfather."),
          };

          // 3. Sibling's parentless spouse (I766, married to I11)
          reset("I766", "Dana Inlaw");
          const inlawSpouse = {
            treeRoot: sideTreeRoot(),
            roots: activeRoots(),
            whose: sideWhosePlain(),
            ownFilter: hasOwnBranchFilter(),
            stOwn: storiesForSide("own").list.length,
          };

          JSON.stringify({mainSib, joinedSib, inlawSpouse})""")
        self.assertFalse(out["mainSib"]["hasSide"])
        self.assertTrue(out["mainSib"]["ownFilter"])
        self.assertEqual(out["mainSib"]["roots"], ["I11"])
        self.assertEqual(out["mainSib"]["relLaura"], "Wife of your brother")
        self.assertEqual(out["mainSib"]["relJoinedAnc"], "Laura's grandfather")
        self.assertEqual(out["mainSib"]["vyOwn"], ["main-vy"])
        self.assertTrue(out["mainSib"]["vyFiltered"])
        self.assertIn('data-allbranch="1"', out["mainSib"]["vySwitch"])
        self.assertEqual(out["mainSib"]["stOwn"], 1)
        self.assertTrue(out["mainSib"]["personStoryLink"])

        self.assertFalse(out["joinedSib"]["hasSide"])
        self.assertTrue(out["joinedSib"]["ownFilter"])
        self.assertEqual(out["joinedSib"]["roots"], ["I1000004"])
        self.assertEqual(out["joinedSib"]["relRyan"], "Husband of your sister")
        self.assertEqual(out["joinedSib"]["relMainAnc"], "Ryan's grandfather")
        self.assertEqual(out["joinedSib"]["st0"], {"list": [], "total": 1, "filtered": True})
        self.assertEqual(out["joinedSib"]["cu0"], {"list": [], "total": 1, "filtered": True})
        self.assertEqual(out["joinedSib"]["rc0"], {"list": [], "total": 1, "filtered": True})
        self.assertEqual(out["joinedSib"]["vyOwn"], ["auto-i1000050"])
        self.assertTrue(out["joinedSib"]["vyFiltered"])
        self.assertEqual(out["joinedSib"]["cuAfterDeepLink"], 1)
        self.assertTrue(out["joinedSib"]["hasSwitchBackBtn"])
        self.assertTrue(out["joinedSib"]["homeNoZeroRecords"])
        self.assertTrue(out["joinedSib"]["relGrammar"])

        self.assertEqual(out["inlawSpouse"]["treeRoot"], "I11")
        self.assertEqual(out["inlawSpouse"]["roots"], ["I11"])
        self.assertEqual(out["inlawSpouse"]["whose"], "Bro's")
        self.assertTrue(out["inlawSpouse"]["ownFilter"])
        self.assertEqual(out["inlawSpouse"]["stOwn"], 1)


@unittest.skipUnless(HAVE_DEPS, "needs the markdown and Pillow packages")
class DeepPedigreeTests(unittest.TestCase):
    """tests/fixtures/deep-pedigree.ged, the invented 27-generation tree for the fan chart and the timeline."""

    FIXTURES = os.path.join(support.FRAMEWORK, "tests", "fixtures")

    def test_fixture_matches_its_generator(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_deep", os.path.join(self.FIXTURES, "make_deep_pedigree.py"))
        gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen)
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch("builtins.print"):
            gen.OUT = os.path.join(tmp, "deep.ged")
            gen.main()
            with open(gen.OUT, encoding="utf-8") as f:
                fresh = f.read()
        with open(os.path.join(self.FIXTURES, "deep-pedigree.ged"), encoding="utf-8") as f:
            self.assertEqual(f.read(), fresh, "run python3 tests/fixtures/make_deep_pedigree.py")

    def test_build_keeps_every_generation_and_hides_the_living(self):
        with open(os.path.join(self.FIXTURES, "deep-pedigree.ged"), encoding="utf-8") as f:
            tree = f.read()
        with tempfile.TemporaryDirectory() as tmp:
            site_project(tmp, tree=tree, rights=None)
            r = build(tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            pub, _ = outputs(tmp)
        people, fams = pub["people"], pub["fams"]
        parents = lambda k: [x for f in people[k]["famc"] for x in (fams[f]["h"], fams[f]["w"]) if x]
        depth, paths, queue = {pub["root"]: 0}, {pub["root"]: 1}, [pub["root"]]
        while queue:   # breadth first: each person's generation, and the number of lines that reach them
            k = queue.pop(0)
            for p in parents(k):
                if p not in depth:
                    depth[p] = depth[k] + 1
                    queue.append(p)
        order = sorted(depth, key=depth.get)
        for k in order:
            for p in parents(k):
                paths[p] = paths.get(p, 0) + paths[k]
        self.assertEqual(max(depth.values()), 27)
        self.assertTrue(any(n > 1 for n in paths.values()), "the pedigree collapse is missing")
        living = [k for k, p in people.items() if p.get("lv")]
        self.assertEqual(len(living), 3)
        for k in living:
            self.assertNotIn("n", people[k])


@unittest.skipUnless(HAVE_DEPS, "needs the markdown and Pillow packages")
class JoinedContentAndPortraitsTests(unittest.TestCase):
    def test_joined_biographies_stories_images_and_portraits_respect_privacy(self):
        partner_ged = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Maria /Roe/
1 SEX F
1 BIRT
2 DATE 1972
1 FAMC @F1@
0 @I2@ INDI
1 NAME Arthur /Roe/
1 SEX M
1 BIRT
2 DATE 1850
2 PLAC Boston, Massachusetts, USA
2 SOUR 1900 US census, NARA T623, Boston, sheet 8, with image (sources/1900-census-Boston-Arthur-Roe.jpg)
2 NOTE Evidence: direct, original.
1 DEAT
2 DATE 1918
2 PLAC Boston, Massachusetts, USA
1 FAMS @F2@
0 @I3@ INDI
1 NAME Clara /Roe/
1 SEX F
1 BIRT
2 DATE 1945
1 FAMC @F4@
1 FAMS @F1@
0 @I4@ INDI
1 NAME Helen /Roe/
1 SEX F
1 BIRT
2 DATE 1885
1 DEAT
2 DATE 1955
1 FAMC @F2@
1 FAMS @F3@
0 @I5@ INDI
1 NAME George /Roe/
1 SEX M
1 BIRT
2 DATE 1915
1 DEAT
2 DATE 1988
1 FAMC @F3@
1 FAMS @F4@
0 @F1@ FAM
1 WIFE @I3@
1 CHIL @I1@
0 @F2@ FAM
1 HUSB @I2@
1 CHIL @I4@
0 @F3@ FAM
1 WIFE @I4@
1 CHIL @I5@
0 @F4@ FAM
1 HUSB @I5@
1 CHIL @I3@
0 TRLR
"""
        partner_bio = (
            "### Arthur Roe (1850-1918) {#I2}\n\n"
            "Arthur (`@I2@`) was Maria's 2nd great-grandfather on her mother's side [CENSUS-1900].\n\n"
            "### Clara Roe (born 1945) {#I3}\n\n"
            "Clara is living in Boston.\n\n"
            "## Source keys\n\n"
            "### Batch 99 raw research notes (`@I2@`)\n\n"
            "Internal batch dump that must not appear.\n"
        )
        partner_story = (
            "---\n"
            "title: Boston Harbor\n"
            "subtitle: Arthur Roe in Massachusetts\n"
            "line: Roe\n"
            "people: I2\n"
            "---\n\n"
            "{{step place=\"Boston, Massachusetts, USA\" year=1900 person=I2 zoom=9}}\n\n"
            "Arthur settled in Boston.\n"
        )
        site_cfg = {
            "joined_trees": [
                {
                    "file": "site-src/trees/partner.ged",
                    "biographies": "site-src/trees/partner-biographies.md",
                    "stories_dir": "site-src/trees/partner-stories",
                    "sources_dir": "site-src/trees/partner-sources",
                    "same_people": {"@I1@": "@I2@"},
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            site_project(
                tmp,
                site=site_cfg,
                files={
                    "site-src/trees/partner.ged": partner_ged,
                    "site-src/trees/partner-biographies.md": partner_bio,
                    "site-src/trees/partner-stories/01-boston.md": partner_story,
                    "site-src/places.json": {"Boston, Massachusetts, USA": {"lat": 42.36, "lon": -71.06, "precision": "place"}},
                    "site-src/portraits.json": {
                        "portraits": {
                            "I11": {"file": "sources/1900-06-census-Springfield-Ludwig-Brandt.jpg", "title": "Ludwig Brandt portrait", "yr": 1905},
                            "I1": {"file": "sources/1900-06-census-Springfield-Ludwig-Brandt.jpg", "title": "Living root photo"},
                        },
                        "photos": [
                            {"file": "sources/1902-family-group-Brandt-Roe.jpg", "title": "Brandt and Roe family group", "yr": 1902, "people": ["I11", "I1000002"]},
                            {"file": "sources/1990-family-visit.jpg", "title": "Multi-generation visit", "yr": 1990, "people": ["I11", "I1"]},
                        ],
                    },
                },
            )
            p_src = os.path.join(tmp, "site-src", "trees", "partner-sources")
            os.makedirs(p_src, exist_ok=True)
            Image.new("RGB", (120, 90), (200, 180, 150)).save(os.path.join(p_src, "1900-census-Boston-Arthur-Roe.jpg"))
            Image.new("RGB", (120, 90), (190, 170, 140)).save(os.path.join(p_src, "1902-family-group-Brandt-Roe.jpg"))
            Image.new("RGB", (120, 90), (180, 160, 130)).save(os.path.join(p_src, "1990-family-visit.jpg"))
            r = build(tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            pub, priv = outputs(tmp)

        arthur = pub["people"]["I1000002"]
        self.assertEqual(len(arthur["story"]), 1)
        self.assertNotIn("@I", arthur["story"][0]["html"])
        self.assertNotIn("CENSUS-1900", arthur["story"][0]["html"])
        self.assertNotIn("Batch 99", json.dumps(pub))
        self.assertEqual(len(arthur["img"]), 2)
        self.assertTrue(any(st["slug"] == "boston" and st["people"] == ["I1000002"] for st in pub["stories"]))
        # Living Clara (I1000003) has no public name or story; her story is in private.json only.
        self.assertNotIn("n", pub["people"]["I1000003"])
        self.assertNotIn("Clara Roe", json.dumps(pub))
        self.assertTrue(priv["people"]["I1000003"]["story"])
        # Portrait on public non-recent Ludwig (I11) is public; portrait on living I1 is private only.
        self.assertIn("portrait", pub["people"]["I11"])
        pkey = pub["people"]["I11"]["portrait"]["key"]
        self.assertEqual(pub["images"][pkey]["group"], "Family photographs")
        self.assertEqual(pub["images"][pkey]["title"], "Ludwig Brandt portrait")
        self.assertNotIn("portrait", pub["people"]["I1"])
        self.assertIn("portrait", priv["people"]["I1"])
        # Shared public photo attaches to both non-recent ancestors without overwriting Ludwig's individual portrait.
        group_imgs = [k for k, v in pub["images"].items() if v.get("title") == "Brandt and Roe family group"]
        self.assertEqual(len(group_imgs), 1)
        gkey = group_imgs[0]
        self.assertEqual(pub["images"][gkey]["group"], "Family photographs")
        self.assertEqual(pub["images"][gkey]["people"], ["I11", "I1000002"])
        self.assertIn(gkey, pub["people"]["I11"]["img"])
        self.assertIn(gkey, arthur["img"])
        # Shared photo including a living person routes to private.json only and preserves Ludwig's public images on merge.
        self.assertFalse(any(v.get("title") == "Multi-generation visit" for v in pub["images"].values()))
        priv_visit = [k for k, v in priv["images"].items() if v.get("title") == "Multi-generation visit"]
        self.assertEqual(len(priv_visit), 1)
        self.assertIn(gkey, priv["people"]["I11"]["img"])
        self.assertIn(priv_visit[0], priv["people"]["I11"]["img"])

    def test_signatures_and_curiosities_register_allowed_images_and_respect_rights(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            site_project(
                tmp,
                files={
                    "site-src/signatures.json": {
                        "signatures": [
                            {
                                "slug": "ludwig-sig-1890",
                                "short": "L. Brandt (1890)",
                                "title": "Ludwig Brandt signature",
                                "kind": "kurrent",
                                "literate": True,
                                "y": 1890,
                                "people": ["I11"],
                                "diplomatic": "Ludwig Brandt",
                                "file": "1890-will-Ludwig-Brandt-sig.jpg",
                                "crop": [10, 20, 40, 15],
                                "src": "NARA probate file, 1890.",
                            },
                            {
                                "slug": "blocked-news-sig",
                                "short": "Blocked",
                                "title": "Find a Grave clipping signature",
                                "kind": "english",
                                "literate": True,
                                "y": 1895,
                                "people": ["I11"],
                                "diplomatic": "L. Brandt",
                                "file": "1895-newspaper-sig.jpg",
                                "crop": [10, 20, 40, 15],
                                "src": "Find a Grave clipping, 1895.",
                            },
                        ]
                    }
                },
            )
            Image.new("RGB", (200, 100), (240, 235, 220)).save(os.path.join(tmp, "sources", "1890-will-Ludwig-Brandt-sig.jpg"))
            Image.new("RGB", (200, 100), (240, 235, 220)).save(os.path.join(tmp, "sources", "1895-newspaper-sig.jpg"))
            r = build(tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            pub, _ = outputs(tmp)
        pub_files = {im["file"]: im for im in pub["images"].values()}
        self.assertIn("1890-will-Ludwig-Brandt-sig.jpg", pub_files)
        self.assertEqual(pub_files["1890-will-Ludwig-Brandt-sig.jpg"]["group"], "Wills and estates")
        self.assertNotIn("1895-newspaper-sig.jpg", pub_files)
        cleaned = bs.clean_biography_body("Born 1820. TODO (historical context): check parish.\n- **TODO (historical context):** check regiment.\n")
        self.assertEqual(cleaned, "Born 1820.")
        with unittest.mock.patch.object(bs, "archive", return_value={"s": {"bucket": "test-bkt"}, "listed": {"sources/x.jpg"}, "sa": None}):
            with unittest.mock.patch("shutil.which", return_value=None):
                self.assertIsNone(bs.fetch_image("sources/x.jpg"))

    def test_joined_tree_feature_jsons_remap_ids_and_deduplicate_slugs(self):
        partner_ged = (
            "0 HEAD\n"
            "0 @I1@ INDI\n1 NAME Pat /Partner/\n1 SEX F\n1 BIRT\n2 DATE 1975\n1 FAMC @F1@\n"
            "0 @I2@ INDI\n1 NAME Arthur /Roe/\n1 SEX M\n1 BIRT\n2 DATE 1850\n1 DEAT\n2 DATE 1920\n1 FAMS @F1@\n"
            "0 @I3@ INDI\n1 NAME Clara /Roe/\n1 SEX F\n1 BIRT\n2 DATE 1950\n"
            "0 @F1@ FAM\n1 HUSB @I2@\n1 CHIL @I1@\n"
            "0 TRLR\n"
        )
        site_cfg = {
            "joined_trees": [
                {
                    "file": "site-src/trees/partner.ged",
                    "places_overrides": "site-src/trees/partner-places-overrides.json",
                    "villages": "site-src/trees/partner-villages.json",
                    "neighborhoods": "site-src/trees/partner-neighborhoods.json",
                    "plats": "site-src/trees/partner-plats.json",
                    "curiosities": "site-src/trees/partner-curiosities.json",
                    "signatures": "site-src/trees/partner-signatures.json",
                    "voyages": "site-src/trees/partner-voyages.json",
                    "service": "site-src/trees/partner-service.json",
                    "same_people": {"@I1@": "@I2@"},
                }
            ]
        }
        base_files = {
            "site-src/trees/partner.ged": partner_ged,
            "site-src/trees/partner-places-overrides.json": {
                "Roe Corner, Massachusetts, USA": {"lat": 42.36, "lon": -71.06, "precision": "place"}
            },
            "site-src/villages.json": {
                "villages": [{"slug": "shared-slug", "title": "Main village", "places": [], "ties": []}]
            },
            "site-src/trees/partner-villages.json": {
                "villages": [
                    {
                        "slug": "shared-slug",
                        "title": "Partner parish cluster",
                        "places": [{"name": "Roe Parish", "place": "Roe Corner, Massachusetts, USA", "people": ["I2"]}],
                        "ties": [{"y": 1880, "title": "Witness tie", "people": ["@I2@"]}],
                        "disambiguations": [{"name": "Other Arthur", "people": ["I2"]}],
                    }
                ]
            },
            "site-src/trees/partner-neighborhoods.json": {
                "neighborhoods": [
                    {
                        "slug": "boston-walk",
                        "title": "Boston Walk",
                        "stops": [{"title": "10 Beacon St", "place": "Roe Corner, Massachusetts, USA", "people": ["I2"]}],
                    }
                ]
            },
            "site-src/trees/partner-plats.json": {
                "plats": [
                    {
                        "slug": "roe-tract",
                        "title": "Roe 100 Acres",
                        "place": "Roe Corner, Massachusetts, USA",
                        "people": ["I2"],
                        "transfers": [{"date": "1885", "summary": "Patent to Arthur Roe", "people": ["@I2@"]}],
                    }
                ]
            },
            "site-src/trees/partner-curiosities.json": {
                "curiosities": [
                    {"slug": "roe-scene", "title": "Arthur Roe scene", "place": "Roe Corner, Massachusetts, USA", "people": ["I2"]}
                ]
            },
            "site-src/trees/partner-signatures.json": {
                "signatures": [{"slug": "roe-sig", "title": "Arthur Roe mark", "people": ["I2"], "diplomatic": "A. Roe"}]
            },
            "site-src/trees/partner-voyages.json": {
                "voyages": [
                    {
                        "slug": "roe-ship",
                        "title": "Roe crossing",
                        "from_place": "Roe Corner, Massachusetts, USA",
                        "to_place": "Roe Corner, Massachusetts, USA",
                        "people": ["I2"],
                        "passengers": {"@I2@": "Arthur Roe, age 20"},
                    }
                ]
            },
            "site-src/trees/partner-service.json": {
                "service": [{"person": "@I2@", "war": "Civil War", "unit": "1st Mass."}]
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            site_project(tmp, site=site_cfg, files=base_files)
            r = build(tmp, "--report")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("place not on the map", r.stdout)
            self.assertNotIn("no such person", r.stdout)
            pub, _ = outputs(tmp)

        self.assertEqual([v["slug"] for v in pub["villages"]], ["shared-slug", "joined-shared-slug"])
        p_vl = pub["villages"][1]
        self.assertEqual(p_vl["places"][0]["people"], ["I1000002"])
        self.assertEqual(p_vl["places"][0]["lat"], 42.36)
        self.assertEqual(p_vl["ties"][0]["people"], ["I1000002"])
        self.assertEqual(p_vl["disambiguations"][0]["people"], ["I1000002"])
        self.assertEqual(pub["neighborhoods"][0]["stops"][0]["people"], ["I1000002"])
        self.assertEqual(pub["plats"][0]["people"], ["I1000002"])
        self.assertEqual(pub["plats"][0]["transfers"][0]["people"], ["I1000002"])
        self.assertEqual(pub["curiosities"][0]["people"], ["I1000002"])
        self.assertEqual(pub["signatures"][0]["people"], ["I1000002"])
        self.assertEqual(pub["voyages"][0]["people"], ["I1000002"])
        self.assertEqual(pub["voyages"][0]["passengers"], {"I1000002": "Arthur Roe, age 20"})
        self.assertEqual(pub["service"][0]["person"], "I1000002")

        # Living person (Clara Roe, @I3@ -> I1000003) in joined villages must abort the build.
        living_files = dict(base_files)
        living_files["site-src/trees/partner-villages.json"] = {
            "villages": [{"slug": "bad", "title": "Bad", "places": [{"name": "X", "people": ["I3"]}], "ties": []}]
        }
        with tempfile.TemporaryDirectory() as tmp:
            site_project(tmp, site=site_cfg, files=living_files)
            r = build(tmp)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("I1000003 is living", r.stderr)


@unittest.skipUnless(HAVE_DEPS, "needs the markdown and Pillow packages")
class PrivacyAndSplitBundleTests(unittest.TestCase):
    def test_dual_year_vital_bounds_markdown_sanitizer_and_bold_id_cleanup(self):
        self.assertAlmostEqual(bs.sort_year("28 FEB 1729/30"), bs.sort_year("28 FEB 1730"), places=2)
        self.assertAlmostEqual(bs.sort_year("15 JAN 1699/00"), bs.sort_year("15 JAN 1700"), places=2)
        self.assertEqual(bs.date_phrase("28 FEB 1729/30"), "on 28 February 1729/30")
        self.assertEqual(
            bs.vital_upper_year([{"label": "Died", "date": "BET 1740 AND 1761"}], ("Died", "Buried")),
            1761,
        )
        cleaned = bs.clean_biography_body(
            "**Arthur Roe `@I12@`** lived here. See `open-questions.md` for details.\n"
        )
        self.assertEqual(cleaned, "**Arthur Roe** lived here.")
        safe = bs._sanitize_rendered_html('<p onclick="evil()">Hello <strong>world</strong><script>alert(1)</script><a href="javascript:evil()">x</a></p>')
        self.assertIn("<strong>world</strong>", safe)
        self.assertNotIn("script", safe.lower())
        self.assertNotIn("onclick", safe.lower())
        self.assertNotIn("javascript:", safe.lower())

    def test_living_places_recent_curated_partition_modern_censuses_and_split_bundles(self):
        tree = (
            tree_with_ludwig()
            .replace(
                "0 @I1@ INDI\n1 NAME Alex /Adler/",
                "0 @I1@ INDI\n1 NAME Alex /Adler/\n1 RESI\n2 DATE 2024\n2 ADDR 42 Maple Ave\n2 PLAC Livington, Ohio, USA",
            )
            .replace(
                "0 @I3@ INDI\n1 NAME Clara /Brandt/",
                "0 @I3@ INDI\n1 NAME Clara /Brandt/\n1 RESI\n2 DATE 2015\n2 ADDR 99 Elm Street\n2 PLAC Springfield, Ohio, USA",
            )
            .replace(
                "0 @I11@ INDI\n1 NAME Ludwig /Brandt/",
                "0 @I11@ INDI\n1 NAME Ludwig Gabriel /Brandt/\n1 RESI\n2 DATE 1930\n2 PLAC Springfield, Ohio, USA\n"
                "2 SOUR 1930 United States Federal Census, Springfield, sheet 9, with image (sources/1930-04-census-Springfield-Ludwig.jpg)\n"
                "2 NOTE Evidence: direct, original.\n"
                "1 NOTE Mentioned living descendant Bernd Adler in later family correspondence.",
            )
            .replace(
                "0 TRLR",
                "0 @I12@ INDI\n1 NAME Young /Sibling/\n1 SEX M\n1 BIRT\n2 DATE 1995\n1 DEAT\n2 DATE 2021\n"
                "1 NOTE Private obituary note for Young Sibling.\n1 FAMC @F1@\n"
                "0 @I13@ INDI\n1 NAME Ludwig /Brandt/\n1 SEX M\n1 BIRT\n2 DATE 1998\n0 TRLR",
            )
            .replace("1 CHIL @I4@", "1 CHIL @I4@\n1 CHIL @I12@")
        )
        rights = dict(RIGHTS, show=[*RIGHTS["show"], r"\bUnited States Federal Census\b"])
        places_map = {
            "42 Maple Ave, Livington, Ohio, USA": {"lat": 40.1, "lon": -83.1, "precision": "place"},
            "Livington, Ohio, USA": {"lat": 40.1, "lon": -83.1, "precision": "place"},
            "99 Elm Street, Springfield, Ohio, USA": {"lat": 39.92, "lon": -83.81, "precision": "place"},
            "Springfield, Ohio, USA": {"lat": 39.92, "lon": -83.81, "precision": "place"},
        }
        bio = (
            "### Ludwig Gabriel Brandt {#I11}\n\n"
            "Ludwig Brandt settled in Springfield in 1900 and worked the brick kilns.\n"
        )
        recent_story = (
            "---\ntitle: Clara's Modern Chapter\nsubtitle: Springfield\nline: Brandt\npeople: I3\n---\n\n"
            "{{step place=\"Springfield, Ohio, USA\" year=1985 person=I3 zoom=10}}\n\nClara worked in Ohio.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "site", "img"), exist_ok=True)
            with open(os.path.join(tmp, "site", "img", "deadbeef0000.webp"), "wb") as fh:
                fh.write(b"stale")
            site_project(
                tmp,
                tree=tree,
                rights=rights,
                extra_images=("sources/1930-04-census-Springfield-Ludwig.jpg",),
                files={
                    "site-src/places.json": places_map,
                    "biographies.md": bio,
                    "stories/02-clara.md": recent_story,
                    "site-src/curiosities.json": {
                        "curiosities": [
                            {"slug": "pub-cu", "title": "Old kiln", "kind": "work", "y": 1905, "people": ["I11"], "text": "Public kiln."},
                            {"slug": "rc-cu", "title": "Clara note", "kind": "modern", "y": 1985, "people": ["I3"], "text": "Recent scene."},
                        ]
                    },
                    "site-src/service.json": {
                        "service": [
                            {"person": "I11", "war": "WWI", "stops": []},
                            {"person": "I7", "war": "Korea", "stops": []},
                        ]
                    },
                    "site-src/neighborhoods.json": {
                        "neighborhoods": [
                            {
                                "slug": "spf",
                                "title": "Springfield",
                                "stops": [
                                    {"title": "1900 Kiln", "place": "Springfield, Ohio, USA", "people": ["I11"]},
                                    {"title": "1985 Home", "place": "Springfield, Ohio, USA", "people": ["I3"]},
                                ],
                            }
                        ]
                    },
                },
            )
            r = build(tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            pub, priv = outputs(tmp)
            # Stale orphaned WebP in site/img/ is purged.
            self.assertFalse(os.path.exists(os.path.join(tmp, "site", "img", "deadbeef0000.webp")))
            # Split boot/archive bundles + .gz sidecars + HTML attributes + vendored Leaflet exist.
            data_files = os.listdir(os.path.join(tmp, "site", "data"))
            boot_fns = [f for f in data_files if re.match(r"^boot\.v[0-9a-f]+\.json$", f)]
            arch_fns = [f for f in data_files if re.match(r"^archive\.v[0-9a-f]+\.json$", f)]
            self.assertEqual(len(boot_fns), 1)
            self.assertEqual(len(arch_fns), 1)
            self.assertTrue(os.path.exists(os.path.join(tmp, "site", "data", boot_fns[0] + ".gz")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "site", "data", arch_fns[0] + ".gz")))
            with open(os.path.join(tmp, "site", "index.html"), encoding="utf-8") as fh:
                html_out = fh.read()
            self.assertIn(f'data-boot="data/{boot_fns[0]}"', html_out)
            self.assertIn(f'data-archive="data/{arch_fns[0]}"', html_out)
            self.assertRegex(html_out, r'"vendor/leaflet\.js\?v=[0-9a-f]{10}"')

        # Living-only place and recent street numbers never leak into public.json["places"].
        self.assertNotIn("42 Maple Ave, Livington, Ohio, USA", pub["places"])
        self.assertNotIn("Livington, Ohio, USA", pub["places"])
        self.assertNotIn("99 Elm Street, Springfield, Ohio, USA", pub["places"])
        self.assertNotIn("99 Elm Street", json.dumps(pub))
        # Post-1926 deceased childless sibling I12 is marked recent (rc=1) with notes kept out of public.json.
        self.assertEqual(pub["people"]["I12"]["rc"], 1)
        self.assertEqual(pub["people"]["I12"]["notes"], [])
        self.assertIn("I12", priv["people"])
        # 1930 United States Federal Census routes to private.json only.
        self.assertFalse(any("1930-04-census" in im["file"] for im in pub["images"].values()))
        self.assertTrue(any("1930-04-census" in im["file"] for im in priv["images"].values()))
        # Non-living 2-word subsequence ("Ludwig Brandt" vs "Ludwig Gabriel Adler-Brandt") keeps I11's biography public,
        # while unique living name ("Bernd Adler") in I11's note is withheld from public.json.
        self.assertEqual(len(pub["people"]["I11"]["story"]), 1)
        self.assertNotIn("Bernd Adler", json.dumps(pub["people"]["I11"]["notes"]))
        # Recent relatives' curated stories, service, curiosities, and neighborhood stops move to private.json.
        self.assertEqual([s["slug"] for s in pub["stories"]], [])
        self.assertEqual([s["slug"] for s in priv["stories"]], ["clara"])
        self.assertEqual([c["slug"] for c in pub["curiosities"]], ["pub-cu"])
        self.assertEqual([c["slug"] for c in priv["curiosities"]], ["rc-cu"])
        self.assertEqual([s["person"] for s in pub["service"]], ["I11"])
        self.assertEqual([s["person"] for s in priv["service"]], ["I7"])
        self.assertEqual([st["title"] for st in pub["neighborhoods"][0]["stops"]], ["1900 Kiln"])
        self.assertEqual([st["title"] for st in priv["neighborhoods"][0]["stops"]], ["1985 Home"])


if __name__ == "__main__":
    unittest.main()

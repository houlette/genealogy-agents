"""Tests for the Work & wealth view (#/work) in site-src/."""
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node") or (
    "/Applications/ChatGPT.app/Contents/Resources/node"
    if os.path.exists("/Applications/ChatGPT.app/Contents/Resources/node")
    else None
)


def extract_work_helpers():
    """Extract the pure Work & wealth JS helpers from site-src/app.js for Node evaluation."""
    with open(os.path.join(ROOT, "site-src", "app.js"), encoding="utf-8") as f:
        text = f.read()
    fold_m = re.search(r"^const fold = .*?;", text, re.M)
    assert fold_m, "fold helper missing in site-src/app.js"
    start = text.index("// ---------- work & wealth ----------")
    end = text.index("// ---------- work & wealth view ----------")
    return fold_m.group(0) + "\n" + text[start:end]


def run_node_js(script):
    assert NODE, "node binary not found"
    res = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


class WorkPageStaticTests(unittest.TestCase):
    def _read(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
            return f.read()

    def test_index_has_work_tab(self):
        html = self._read("site-src", "index.html")
        self.assertIn('href="#/work" data-tab="work"', html)

    def test_css_has_work_tokens_and_layout(self):
        css = self._read("site-src", "style.css")
        for tok in ("--w-farming", "--w-crafts", "--w-industry", "--w-commerce", "--w-civic", "--w-labor", "--w-gentry", "--w-other"):
            self.assertGreaterEqual(css.count(tok), 3, f"expected light + 2 dark theme definitions for {tok}")
        self.assertIn(".work {", css)
        self.assertIn(".wledger", css)
        self.assertIn(".wgloss", css)

    def test_make_tree_view_has_title_will_probate_labels(self):
        mtv = self._read("make-tree-view.py")
        for tag, label in (('"TITL": "Title"', "Title"), ('"WILL": "Will"', "Will"), ('"PROB": "Probate"', "Probate")):
            self.assertIn(tag, mtv, f"missing {label} tag mapping in make-tree-view.py")

    @unittest.skipUnless(NODE, "node binary not available")
    def test_app_js_syntax(self):
        r = subprocess.run([NODE, "--check", os.path.join(ROOT, "site-src", "app.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


@unittest.skipUnless(NODE, "node binary not available")
class WorkHelpersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helpers = extract_work_helpers()

    def eval_helpers(self, body):
        script = self.helpers + "\n" + body
        return run_node_js(script)

    def test_classify_multilingual_occupations(self):
        cases = {
            "Farmer (colonus)": "farming",
            "Ackermann (farmer)": "farming",
            "Laboureur / Farmer": "farming",
            "Citizen and master linen weaver (Bürger und Leinweber Meister)": "crafts",
            "Master joiner and window-maker (Schreiner und Fenstermacher), Inwohner, at Herda": "crafts",
            "Tanner": "crafts",
            "Brass cutter, Standard Sanitary Mfg. Co.; 26 weeks and $650 in 1939": "industry",
            "Chief clerk, Youngstown Joint Car Record Agency": "industry",
            "Craneman, Republic Steel Corp.": "industry",
            "Clerk, then department head, Stratton & Terstegge (wholesale hardware)": "commerce",
            "Bartender at J. P. McIntyre's Saloon": "commerce",
            "Tabellion (notary) and procureur (proctor) of the Confraternity of the Rosary": "civic",
            "Citizen, farmer and Vicepraetor (deputy mayor) of Bellenborn": "civic",
            "Lutheran minister": "civic",
            "Heuerling (tenant labourer), Hekese": "labor",
            "Day labourer (Tagelöhner) at Dippach": "labor",
            "Resident and citizen (Mitnachbar und Inwohner)": "gentry",
            "Bourgeois de Rugles": "gentry",
            "Bachelor (juvenis) of Łęg at his marriage": None,
        }
        res = self.eval_helpers(
            f"const cases = {json.dumps(cases)};\n"
            "const out = {};\n"
            "for (const [k, _] of Object.entries(cases)) out[k] = classifyOccu(k);\n"
            "console.log(JSON.stringify(out));"
        )
        for raw, expected in cases.items():
            self.assertEqual(res[raw], expected, f"misclassified {raw!r}")

    def test_valuations_ignore_negated_and_parse_valid(self):
        people = {
            "I1": {
                "n": "Test Ancestor",
                "ev": [
                    {"t": "Lived", "y": 1850, "pk": "Ohio, USA", "tx": "", "nt": ["Real estate $1,200 (1850), $1,750 (1860)."]},
                    {"t": "Lived", "y": 1870, "pk": "Ohio, USA", "tx": "", "nt": ["Real estate $600 (indexed in error as $6,000), personal estate $200. (the older sidecar's personal estate $150 is not what the image shows)."]},
                    {"t": "Lived", "y": 1880, "pk": "Ohio, USA", "tx": "", "nt": ["No real estate, no personal estate."]},
                ],
            },
            "I3": {
                "n": "Evidence Note Ancestor",
                "ev": [
                    {"t": "Lived", "y": 1860, "pk": "North Carolina, USA", "tx": "", "nt": [], "ev": "Evidence: direct, informant. 'Green Morgan', 27, farmer, real estate $400, personal $320. Identity: matches."},
                ],
            },
            "I2": {
                "n": "Living Relative",
                "lv": 1,
                "ev": [{"t": "Lived", "y": 1980, "tx": "", "nt": ["Real estate $95,000."]}],
            },
        }
        res = self.eval_helpers(
            f"const people = {json.dumps(people)};\n"
            "const out = {I1: extractValuations('I1', people.I1), I2: extractValuations('I2', people.I2), I3: extractValuations('I3', people.I3)};\n"
            "console.log(JSON.stringify(out));"
        )
        self.assertEqual(res["I2"], [])
        by_y = {v["yr"]: v for v in res["I1"]}
        self.assertEqual(by_y[1850]["real"], 1200)
        self.assertEqual(by_y[1860]["real"], 1750)
        self.assertEqual(by_y[1870]["real"], 600)
        self.assertEqual(by_y[1870]["personal"], 200)
        self.assertEqual(by_y[1870]["total"], 800)
        self.assertNotIn(1880, by_y)
        self.assertEqual(len(res["I3"]), 1)
        self.assertEqual((res["I3"][0]["real"], res["I3"][0]["personal"]), (400, 320))

    def test_evidence_note_fallback_strips_evidence_prefix_in_ledger(self):
        person = {
            "n": "Taxed Settler",
            "ev": [{"t": "Lived", "y": 1812, "pl": "Rowan, NC", "tx": "", "nt": [], "ev": "Evidence: direct, original. 'Trexlar Larance', 200 acres, no white poll (claude-sub-519)."}],
        }
        res = self.eval_helpers(
            f"const p = {json.dumps(person)};\n"
            "console.log(JSON.stringify(extractPropertyLedger('I9', p)));"
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["acres"], "200")
        self.assertFalse(res[0]["summary"].startswith("Evidence:"))
        self.assertIn("200 acres", res[0]["summary"])

    def test_wages_rents_and_ledger_collapsing(self):
        people = {
            "I3": {
                "n": "Worker Ancestor",
                "ev": [
                    {"t": "Occupation", "y": 1940, "tx": "Brass cutter, Standard Sanitary Mfg. Co.; 26 weeks and $650 in 1939", "nt": []},
                    {"t": "Lived", "y": 1930, "tx": "", "nt": ["Rented, $20 a month. Evidence: direct, original."]},
                ],
            },
            "I4": {
                "n": "Taxed Farmer",
                "ev": [
                    {"t": "Lived", "y": 1809, "pl": "Rowan, NC", "tx": "", "nt": ["Tax list: 200 acres."]},
                    {"t": "Lived", "y": 1810, "pl": "Rowan, NC", "tx": "", "nt": ["Tax list: 200 acres."]},
                    {"t": "Lived", "y": 1811, "pl": "Rowan, NC", "tx": "", "nt": ["Tax list: 200 acres."]},
                    {"t": "Will", "y": 1815, "pl": "Rowan, NC", "tx": "Will proved", "nt": []},
                    {"t": "Titl", "y": 1805, "pl": "Rowan, NC", "tx": "Captain", "nt": []},
                ],
            },
            "I5": {
                "n": "Living Person",
                "lv": 1,
                "ev": [
                    {"t": "Occupation", "y": 1990, "tx": "Engineer, Acme Corp.", "nt": []},
                    {"t": "Property", "y": 1995, "tx": "House, 2 acres", "nt": []},
                ],
            },
        }
        res = self.eval_helpers(
            f"const people = {json.dumps(people)};\n"
            "const out = {\n"
            "  wr3: extractWagesRents('I3', people.I3),\n"
            "  wr5: extractWagesRents('I5', people.I5),\n"
            "  led4: extractPropertyLedger('I4', people.I4),\n"
            "  led5: extractPropertyLedger('I5', people.I5),\n"
            "  emp: extractEmployers([\n"
            "    {k:'I3', yr:1940, raw:'Brass cutter, Standard Sanitary Mfg. Co.; 26 weeks and $650 in 1939'},\n"
            "    {k:'I6', yr:1930, raw:'Brass polisher, American Radiator & Standard Sanitary Corp.'}\n"
            "  ]),\n"
            "  gloss: workGlossaryHits([{k:'I4', raw:'Heuerling (tenant labourer)'}], [])\n"
            "};\n"
            "console.log(JSON.stringify(out));"
        )
        self.assertEqual(res["wr5"], [])
        self.assertEqual(res["led5"], [])
        self.assertEqual(len(res["wr3"]), 2)
        self.assertEqual({x["kind"]: x["amt"] for x in res["wr3"]}, {"wage": 650, "rent": 20})
        # Consecutive 200-acre tax rows 1809..1811 collapse into one 1809-1811 entry.
        land_rows = [x for x in res["led4"] if x["kind"] == "land"]
        self.assertEqual(len(land_rows), 1)
        self.assertEqual((land_rows[0]["yr"], land_rows[0]["yrEnd"]), (1809, 1811))
        self.assertTrue(any(x["kind"] == "will" for x in res["led4"]))
        self.assertTrue(any(x["kind"] == "title" for x in res["led4"]))
        # Employer variant merge
        self.assertEqual(len(res["emp"]), 1)
        self.assertEqual(len(res["emp"][0]["people"]), 2)
        # Glossary hit
        self.assertTrue(any("Heuerling" in g["term"] for g in res["gloss"]))
        rent_row = [x for x in res["wr3"] if x["kind"] == "rent"][0]
        self.assertEqual(rent_row["extra"], "")

    def test_clean_note_strips_ids_agent_tags_and_extracts_comma_city_employers(self):
        res = self.eval_helpers(
            "const note = cleanNoteText(\"Farm sold after @I571@ Johannes Fey's death (checked against saved image, Claude, 28 Nov 2026). Upgraded from index.\");\n"
            "const emp = extractEmployers([{k:'I9', yr:1920, raw:'Solderer, A. J. Lindemann & Hoverson Co., Milwaukee'}]);\n"
            "console.log(JSON.stringify({note, emp}));"
        )
        self.assertEqual(res["note"], "Farm sold after Johannes Fey's death")
        self.assertEqual(len(res["emp"]), 1)
        self.assertEqual(res["emp"][0]["name"], "A. J. Lindemann & Hoverson Co.")


if __name__ == "__main__":
    unittest.main()

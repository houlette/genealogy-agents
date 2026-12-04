"""Tests for tools/prior_work.py and the hook .claude/hooks/prior_work_guard.py.

Each test builds a small project with the kinds of earlier work that were
missed in practice: a find logged under another spelling, a register logged
by its viewer number, an image saved under a variant spelling, and an open
list naming an image already saved.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta

import support

TREE = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Georg /Seyler/
1 SEX M
1 DEAT
2 DATE 1820
2 SOUR Deed, with image (sources/1825-deed-Musterkreis-heirs-of-Georg-Seyler-DGS001112223-img028.jpg)
0 @I2@ INDI
1 NAME Kaspar /Weidel/
1 SEX M
0 @I3@ INDI
1 NAME Anna /Fahl/
1 SEX F
0 TRLR
"""

LOG = """# Research log

- 2026-11-18 (Claude) Archion worker claude-sub-298: Musterdorf baptisms 1748-1756 (123456 Bild 159-183) read page by page; no Kaspar Weidel.
- 2026-11-19 (Claude) Pfahl family of Musterkreis: the 1792 bond names Anna Pfahl.
- 2026-11-20 (Claude) Files: the file was saved; file names checked; File line notes.
- 2026-11-20 (Claude) Anna Fahl's 1795 bond is in the file of bonds.
"""

DOSSIER = """Compiled by: claude-sub-49, 19 Nov 2026

Index rows read: "Seiler Johann p. 129" on the L heading.
Coverage: DGS007654321 img 671-683 | Musterkreis court minutes Nov 1794-May 1795 | Seiler will probate | none found | claude-sub-58, 2026-11-22
"""

OPEN_Q = """# Open questions

## Failed retrievals to retry

- 2026-11-20: DGS 001234567 img 240 not opened (timeout).

## Other

- DGS 001234567 img 240 is mentioned here too, outside the retry list.
"""

IMAGES = (
    "sources/1825-deed-Musterkreis-heirs-of-Georg-Seyler-DGS001112223-img028.jpg",
    "sources/1830-10-28-deed-Musterkreis-Brandt-heirs-DGS1234567-img240.jpg",
    "sources/1830-10-28-deed-Musterkreis-Brandt-heirs-DGS1234567-img241.jpg",
    "sources/1753-baptisms-Musterdorf-Archion-123456-Bild175.jpg",
    "sources/1696-12-baptism-Beispielheim-234567-Bild139-twins-Kornweiser.jpg",
)

CONFIG = {"root": "@I1@", "surname_variants": [["Fahl", "Pfahl", "Vahl"]]}


def make(tmp):
    support.make_project(tmp, tree=TREE, config=CONFIG, images=IMAGES, image_size=(20, 20))
    files = {
        "research-log.md": LOG,
        "sources/2026-11-19-Ancestry-tree-source-links-2.md": DOSSIER,
        "open-questions.md": OPEN_Q,
        "tasks.md": "# Tasks\n",
        "sources-index.md": "| Place | Records | Identifiers |\n|---|---|---|\n| Musterdorf | baptisms | Archion 123456 |\n",
    }
    for rel, text in files.items():
        with open(os.path.join(tmp, rel), "w", encoding="utf-8") as f:
            f.write(text)
    return tmp


def run(tmp, *args):
    return support.run(tmp, "tools/prior_work.py", *args)


class PhoneticTest(unittest.TestCase):
    def test_koelner_codes(self):
        import prior_work
        self.assertEqual(prior_work.koelner("Seyler"), prior_work.koelner("Seiler"))
        self.assertEqual(prior_work.koelner("Kornwieser"), prior_work.koelner("Kornweiser"))
        self.assertNotEqual(prior_work.koelner("Seyler"), prior_work.koelner("Miller"))

    def test_fold_writes_umlauts_out(self):
        import prior_work
        self.assertEqual(prior_work.fold("Mühlhördt"), "muehlhoerdt")


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make(self.tmp)

    def test_sound_alike_finds_other_spelling(self):
        r = run(self.tmp, "--person", "@I1@")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Seiler", r.stdout)
        self.assertIn("2026-11-19-Ancestry-tree-source-links-2.md", r.stdout)
        self.assertIn('"Seiler Johann p. 129"', r.stdout)

    def test_variant_group_from_project_json(self):
        r = run(self.tmp, "--person", "@I3@")
        self.assertIn("names searched: Fahl, Pfahl, Vahl", r.stdout)
        self.assertIn("the 1792 bond names Anna Pfahl", r.stdout)

    def test_surname_that_is_a_word_needs_a_given_name(self):
        with open(os.path.join(self.tmp, "research-log.md"), "a", encoding="utf-8") as f:
            f.write("- Fahl notes; fahl fahl fahl fahl fahl fahl.\n")
        r = run(self.tmp, "--surname", "Fahl", "--no-sound")
        self.assertIn("also ordinary words", r.stdout)
        self.assertIn("Anna Fahl's 1795 bond", r.stdout)
        self.assertNotIn("Fahl notes", r.stdout)

    def test_place_widens_to_register_and_range(self):
        r = run(self.tmp, "--person", "@I2@", "--place", "Musterdorf")
        self.assertIn("identifiers tied to Musterdorf: Archion 123456", r.stdout)
        self.assertIn("Archion 123456", r.stdout.split("Registers")[1])
        self.assertIn("range 159-183 (research-log.md:3", r.stdout)

    def test_saved_images_by_key_and_image(self):
        r = run(self.tmp, "--key", "DGS001234567:240")
        saved = r.stdout.split("Registers")[0]
        self.assertIn("DGS 001234567: images 240", saved)
        self.assertNotIn("img241", saved)

    def test_saved_image_under_sound_alike(self):
        r = run(self.tmp, "--surname", "Kornwieser")
        self.assertIn("Saved images under a sound-alike spelling", r.stdout)
        self.assertIn("Bild139-twins-Kornweiser.jpg", r.stdout)

    def test_coverage_lines_reported(self):
        r = run(self.tmp, "--key", "DGS007654321")
        self.assertIn("Coverage: DGS007654321 img 671-683", r.stdout)

    def test_tree_citations_listed(self):
        r = run(self.tmp, "--person", "@I1@")
        tree = r.stdout.split("Tree: files already cited")[1]
        self.assertIn("DGS001112223-img028.jpg", tree)

    def test_unknown_person_is_an_error(self):
        r = run(self.tmp, "--person", "@I99@")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("@I99@ is not in", r.stdout + r.stderr)

    def test_stale_open_item(self):
        r = run(self.tmp, "--stale")
        self.assertIn("open-questions.md:5 lists DGS 001234567 image 240 as open, but 1 of 1 are saved", r.stdout)
        self.assertNotIn("open-questions.md:9", r.stdout)
        # Once acknowledged with housekeeping or saved note, --stale stops nagging on it.
        with open(os.path.join(self.tmp, "open-questions.md"), "w", encoding="utf-8") as f:
            f.write(OPEN_Q.replace("(timeout).", "(timeout). (housekeeping: image 240 is saved; 242 stays open.)"))
        r2 = run(self.tmp, "--stale")
        self.assertIn("no open item names an image already saved", r2.stdout)

    def test_brief_block_header(self):
        r = run(self.tmp, "--person", "@I1@", "--brief-block")
        self.assertTrue(r.stdout.startswith(f"Prior work (tools/prior_work.py, {date.today().isoformat()}"), r.stdout[:200])
        self.assertIn("--person @I1@", r.stdout.splitlines()[0])
        self.assertTrue(r.stdout.rstrip().endswith("End of prior work."))


class CheckBriefTest(unittest.TestCase):
    def check(self, text, today=date(2026, 11, 22)):
        import prior_work
        return prior_work.check_brief(text, today)

    def test_no_block(self):
        p = self.check("Brief for worker 1. Georg Seyler (@I1@).")
        self.assertTrue(p and "no 'Prior work" in p[0])

    def test_old_block(self):
        p = self.check("Brief, @I1@.\nPrior work (tools/prior_work.py, 2026-11-19, 4 hits): --person @I1@\nEnd of prior work.")
        self.assertTrue(any("dated 2026-11-19" in x for x in p), p)

    def test_id_missing_from_query(self):
        p = self.check("Brief, @I1@ and @I2@.\nPrior work (tools/prior_work.py, 2026-11-22, 4 hits): --person @I1@\nEnd of prior work.")
        self.assertTrue(any("@I2@" in x for x in p), p)

    def test_no_person_and_no_key(self):
        p = self.check("Brief.\nPrior work (tools/prior_work.py, 2026-11-22, 4 hits): --surname Seyler\nEnd of prior work.")
        self.assertTrue(any("names no person" in x for x in p), p)

    def test_ids_inside_block_do_not_count(self):
        text = ("Brief, @I1@.\nPrior work (tools/prior_work.py, 2026-11-22, 4 hits): --person @I1@\n"
                "  @I7@ Someone: 2 files\nEnd of prior work.\n")
        self.assertEqual(self.check(text), [])

    def test_good_brief(self):
        self.assertEqual(self.check("Brief, @I1@.\nPrior work (tools/prior_work.py, 2026-11-21, 4 hits): --person @I1@"), [])

    def test_key_only_brief(self):
        self.assertEqual(self.check("Calibrate the film.\nPrior work (tools/prior_work.py, 2026-11-22, 0 hits): --key DGS007654321"), [])


HOOK = os.path.join(support.FRAMEWORK, ".claude", "hooks", "prior_work_guard.py")


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make(self.tmp)
        support.install_framework(self.tmp)
        os.makedirs(os.path.join(self.tmp, "scratch", "main"))

    def hook(self, prompt, subagent="retriever"):
        data = {"tool_name": "Agent", "tool_input": {"subagent_type": subagent, "prompt": prompt, "description": "x"},
                "cwd": self.tmp}
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True,
                           env=dict(os.environ, CLAUDE_PROJECT_DIR=self.tmp), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None

    def brief(self, text):
        with open(os.path.join(self.tmp, "scratch", "main", "2026-11-22-brief-1-x.md"), "w", encoding="utf-8") as f:
            f.write(text)
        return "Your brief is the file scratch/main/2026-11-22-brief-1-x.md. Read it in full."

    def test_refuses_brief_without_block(self):
        out = self.hook(self.brief("Brief for worker 1. Georg Seyler (@I1@)."))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("no 'Prior work", out["permissionDecisionReason"])

    def test_allows_brief_with_block(self):
        today = date.today().isoformat()
        out = self.hook(self.brief(f"Brief, @I1@.\nPrior work (tools/prior_work.py, {today}, 3 hits): --person @I1@\nEnd of prior work.\n"))
        self.assertIsNone(out)

    def test_refuses_unreadable_brief(self):
        out = self.hook("Your brief is the file scratch/main/2026-11-22-brief-9-missing.md.")
        self.assertEqual(out["permissionDecision"], "deny")

    def test_checks_inline_prompt(self):
        out = self.hook("BRIDGE_AGENT=claude-sub-1. Fetch the deed of @I1@.", subagent="general-purpose")
        self.assertEqual(out["permissionDecision"], "deny")

    def test_ignores_other_agents(self):
        self.assertIsNone(self.hook("Read the crop and argue the link.", subagent="reader"))

    def test_old_block_refused(self):
        old = (date.today() - timedelta(days=3)).isoformat()
        out = self.hook(self.brief(f"Brief, @I1@.\nPrior work (tools/prior_work.py, {old}, 3 hits): --person @I1@\n"))
        self.assertEqual(out["permissionDecision"], "deny")


REPORT = """Compiled by: claude-sub-61, 21 Nov 2026. People: @I1@.

Seyler heirs, Musterkreis.
Coverage: DGS007654321 img 700-720 | Musterkreis court minutes 1796 | Seyler guardians | none found | claude-sub-61, 2026-11-21
- Coverage: Ancestry9061 search | name Georg Seyler, no date | estate file | found: 1820 bond only | claude-sub-61, 2026-11-21
Coverage: Beispiel newspaper archive | name search 1815-1825 | the heirs' sale notice | none found | claude-sub-61, 2026-11-21
"""

BRIEF = """Brief for worker 2, Georg Seyler (@I1@).
Prior work (tools/prior_work.py, 2026-11-21, 9 hits): --person @I1@
    Coverage: DGS007654321 img 700-720 | Musterkreis court minutes 1796 | Seyler guardians | none found | claude-sub-61, 2026-11-21
  sources/1825-deed-Musterkreis-heirs-of-Georg-Seyler-DGS001112223-img028.jpg
End of prior work.
Fetch the deed of Georg Seyler's heirs.
"""

PLAN = """Search plan for Georg Seyler (@I1@), written from memory.

1. The Musterkreis court minutes of 1796 (DGS 007654321, images 700-720) have not been read for a guardian.
2. The heirs' deed of 1825 in Book 12 p. 44 is unopened (DGS 001112223, image 28).
3. The estate file in Ancestry collection 9061 was never searched.
4. The town chronicle of 1640 is said to name the family.
"""


def make_more(tmp):
    os.makedirs(os.path.join(tmp, "scratch", "main"), exist_ok=True)
    for rel, text in {"sources/2026-11-21-Musterkreis-heirs-61.md": REPORT,
                      "scratch/main/2026-11-21-brief-2-heirs.md": BRIEF,
                      "sources/1825-deed-Musterkreis-heirs-of-Georg-Seyler-Bk12-p44.md": "Deed of the heirs of Georg Seyler, Book 12 p. 44.\n",
                      "sources/2026-11-30-seyler-search-plan.md": PLAN}.items():
        with open(os.path.join(tmp, rel), "w", encoding="utf-8") as f:
            f.write(text)
    for rel in ("sources/1825-deed-Musterkreis-heirs-of-Georg-Seyler-Bk12-p44.jpg",):
        with open(os.path.join(tmp, rel), "wb") as f:
            f.write(b"x")


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make(self.tmp)
        make_more(self.tmp)

    def test_person_query_lists_coverage_lines(self):
        r = run(self.tmp, "--person", "@I1@")
        self.assertEqual(r.returncode, 0, r.stderr)
        cov = r.stdout.split("Coverage (")[1].split("Registers (")[0]
        self.assertIn("Musterkreis court minutes 1796", cov)
        self.assertIn("DGS 007654321 (", cov)

    def test_bulleted_and_unnumbered_coverage_lines(self):
        r = run(self.tmp, "--person", "@I1@", "--coverage")
        self.assertIn("found: 1820 bond only", r.stdout)                # '- Coverage:' with a bullet
        self.assertIn("Ancestry collection 9061 (1)", r.stdout)
        self.assertIn("Beispiel newspaper archive (1)", r.stdout)        # a search with no register behind it
        self.assertNotIn("Tree: files already cited", r.stdout)

    def test_lines_in_a_dossier_about_the_person_count_without_the_name(self):
        with open(os.path.join(self.tmp, "sources/2026-11-21-Musterkreis-heirs-61.md"), "a", encoding="utf-8") as f:
            f.write("Coverage: film 1234567 img 1-40 | tax list 1799 | same names | none found | claude-sub-61, 2026-11-21\n")
        r = run(self.tmp, "--person", "@I1@", "--coverage")
        self.assertIn("Other Coverage: lines in dossiers about these people", r.stdout)
        self.assertIn("tax list 1799", r.stdout)

    def test_quoted_prior_work_blocks_are_not_counted_again(self):
        r = run(self.tmp, "--person", "@I1@", "--full")
        # once in the Coverage part and once as a text line of the report; the brief's quoted copy adds none
        self.assertEqual(r.stdout.count("Seyler guardians | none found"), 2, r.stdout)
        self.assertNotIn("2026-11-21-brief-2-heirs.md:3", r.stdout)
        self.assertIn("Fetch the deed of Georg Seyler's heirs", r.stdout)   # the brief's own lines still count

    def test_same_coverage_line_in_two_files_listed_once(self):
        with open(os.path.join(self.tmp, "research-log.md"), "a", encoding="utf-8") as f:
            f.write("Coverage: Beispiel newspaper archive | name search 1815-1825 | the heirs' sale notice | none found | claude-sub-61, 2026-11-21\n")
        r = run(self.tmp, "--person", "@I1@", "--coverage")
        self.assertEqual(r.stdout.count("the heirs' sale notice"), 1)


class CheckPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make(self.tmp)
        make_more(self.tmp)
        self.plan = "sources/2026-11-30-seyler-search-plan.md"

    def test_reports_what_the_plan_would_repeat(self):
        r = run(self.tmp, "--check-plan", self.plan)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        out = r.stdout
        ids = out.split("1. Identifiers")[1].split("2. Books")[0]
        self.assertIn("DGS 007654321 (plan line 3; the plan asks for images 700-720)", ids)
        self.assertIn("Seyler guardians | none found", ids)
        self.assertIn("ALREADY SAVED in the range the plan asks for: images 28", ids)
        books = out.split("2. Books")[1].split("3. Years")[0]
        self.assertIn("Book 12 p. 44", books)
        self.assertIn("Bk12-p44.jpg", books)
        years = out.split("3. Years")[1].split("4. Lines")[0]
        self.assertIn("1825 (", years)
        self.assertNotIn("1640 (", years)
        claims = out.split("4. Lines")[1].split("5. Coverage")[0]
        for n in ("3:", "4:", "5:"):
            self.assertIn("  " + n, claims)
        self.assertIn("found: 1820 bond only", out.split("5. Coverage")[1])
        self.assertIn(f"Prior work checked (tools/prior_work.py --check-plan, {date.today().isoformat()}): @I1@", out)
        self.assertNotIn("seyler-search-plan.md:", out.split("5. Coverage")[0])    # the plan is not evidence against itself

    def test_passes_once_stamped(self):
        with open(os.path.join(self.tmp, self.plan), "a", encoding="utf-8") as f:
            f.write("\nPrior work checked (tools/prior_work.py --check-plan, 2026-11-30): @I1@\n")
        r = run(self.tmp, "--check-plan", self.plan)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("carries a 'Prior work checked' line", r.stdout)

    def test_person_added_after_the_stamp(self):
        import prior_work
        text = PLAN + "\nPrior work checked (tools/prior_work.py --check-plan, 2026-11-30): @I1@\nAlso Kaspar Weidel (@I2@).\n"
        self.assertTrue(any("@I2@" in p for p in prior_work.check_plan_stamp(text)))

    def test_plan_without_ids_or_identifiers(self):
        with open(os.path.join(self.tmp, "sources/2026-11-30-vague-plan.md"), "w", encoding="utf-8") as f:
            f.write("Look in the archives.\n")
        r = run(self.tmp, "--check-plan", "sources/2026-11-30-vague-plan.md")
        self.assertEqual(r.returncode, 1)
        self.assertIn("names no person by ID", r.stdout)

    def test_plan_names(self):
        import prior_work
        self.assertTrue(prior_work.is_plan_name("sources/2026-11-30-seyler-search-plan.md"))
        self.assertTrue(prior_work.is_plan_name("sources/2026-11-26-plan-nearest-generations.md"))
        self.assertFalse(prior_work.is_plan_name("sources/1837-deed-father-Peter-Riblin-plantation-img450-full.md"))
        self.assertFalse(prior_work.is_plan_name("sources/2026-11-30-seyler-search-plan.jpg"))

    def test_check_plans_notes_recent_unstamped_plans(self):
        today = date.today().isoformat()
        old = (date.today() - timedelta(days=40)).isoformat()
        for name in (f"sources/{today}-seyler-second-plan.md", f"sources/{old}-old-plan.md"):
            with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as f:
                f.write(PLAN)
        r = run(self.tmp, "--check-plans")
        self.assertIn(f"NOTE plan: sources/{today}-seyler-second-plan.md", r.stdout)
        self.assertNotIn("old-plan.md", r.stdout)

    def test_check_plans_leaves_plans_older_than_the_project_cutoff(self):
        today = date.today()
        with open(os.path.join(self.tmp, f"sources/{today.isoformat()}-seyler-second-plan.md"), "w", encoding="utf-8") as f:
            f.write(PLAN)
        cfg_path = os.path.join(self.tmp, "project.json")
        conf = json.load(open(cfg_path, encoding="utf-8"))
        conf["plans_checked_since"] = (today + timedelta(days=1)).isoformat()
        json.dump(conf, open(cfg_path, "w", encoding="utf-8"))
        r = run(self.tmp, "--check-plans")
        self.assertNotIn("NOTE plan", r.stdout)


PLAN_HOOK = os.path.join(support.FRAMEWORK, ".claude", "hooks", "plan_guard.py")


class PlanHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make(self.tmp)
        make_more(self.tmp)
        support.install_framework(self.tmp)

    def hook(self, path, tool="Write"):
        data = {"tool_name": tool, "tool_input": {"file_path": os.path.join(self.tmp, path)}, "cwd": self.tmp}
        return subprocess.run([sys.executable, PLAN_HOOK], input=json.dumps(data), capture_output=True, text=True,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=self.tmp), timeout=60)

    def test_unstamped_plan_is_pointed_out(self):
        r = self.hook("sources/2026-11-30-seyler-search-plan.md")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--check-plan sources/2026-11-30-seyler-search-plan.md", r.stderr)

    def test_stamped_plan_is_silent(self):
        with open(os.path.join(self.tmp, "sources/2026-11-30-seyler-search-plan.md"), "a", encoding="utf-8") as f:
            f.write("\nPrior work checked (tools/prior_work.py --check-plan, 2026-11-30): @I1@\n")
        r = self.hook("sources/2026-11-30-seyler-search-plan.md", tool="Edit")
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_other_files_are_ignored(self):
        self.assertEqual(self.hook("sources/2026-11-21-Musterkreis-heirs-61.md").returncode, 0)
        self.assertEqual(self.hook("research-log.md").returncode, 0)


class CacheCrosswalkAndStampTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make(self.tmp)
        make_more(self.tmp)

    def test_sqlite_cache_updates_on_file_edit(self):
        r1 = support.run(self.tmp, "tools/prior_work.py", "--person", "@I1@", PRIOR_WORK_CACHE="1")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "scratch", "prior_work.sqlite")))
        with open(os.path.join(self.tmp, "research-log.md"), "a", encoding="utf-8") as f:
            f.write("- 2026-12-03 (Gemini) Georg Seyler (@I1@) tax list 1811 checked.\n")
        r2 = support.run(self.tmp, "tools/prior_work.py", "--person", "@I1@", PRIOR_WORK_CACHE="1")
        self.assertIn("tax list 1811 checked", r2.stdout)

    def test_expanded_keys_and_crosswalk_and_snippets(self):
        cfg_path = os.path.join(self.tmp, "project.json")
        conf = json.load(open(cfg_path, encoding="utf-8"))
        conf["crosswalk"] = [["Ancestry8802", "DGS005544758"]]
        json.dump(conf, open(cfg_path, "w", encoding="utf-8"))
        with open(os.path.join(self.tmp, "sources/1850-Ancestry8802-img005544758-00451.jpg"), "wb") as f:
            f.write(b"x")
        with open(os.path.join(self.tmp, "sources/2026-12-01-gallica-note.md"), "w", encoding="utf-8") as f:
            f.write("Read Gallica bpt6k5408259x p. 31 and NLI vtls000634789 img 12; also DGS 008249017 has no index.\n")
        r = run(self.tmp, "--key", "DGS005544758:451")
        self.assertIn("crosswalk equivalents also searched", r.stdout)
        self.assertIn("img005544758-00451.jpg", r.stdout)
        r_gal = run(self.tmp, "--key", "bpt6k5408259x")
        self.assertIn("Gallica bpt6k5408259x", r_gal.stdout)
        r_snip = run(self.tmp, "--key", "DGS008249017")
        self.assertIn("DGS 008249017 has no index", r_snip.stdout)

    def test_stamp_brief_writes_person_card_and_passes_guard_on_abs_path(self):
        # Add a contemporary namesake and a Withdrawn note to tree.ged
        with open(os.path.join(self.tmp, "tree.ged"), "w", encoding="utf-8") as f:
            f.write(TREE.replace(
                "0 TRLR",
                "0 @I4@ INDI\n1 NAME Peter /Seyler/\n1 SEX M\n1 BIRT\n2 DATE 1815\n0 TRLR",
            ).replace(
                "0 @I2@ INDI",
                "1 NOTE Withdrawn: earlier link to Hans Seyler was disproved.\n0 @I2@ INDI",
            ))
        brief_path = os.path.join(self.tmp, "scratch", "main", "2026-12-03-brief-test.md")
        with open(brief_path, "w", encoding="utf-8") as f:
            f.write("Target: Georg Seyler (@I1@).\nCheck DGS 007654321 images 721-730.\n")
        r = run(self.tmp, "--stamp-brief", brief_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        stamped = open(brief_path, encoding="utf-8").read()
        self.assertIn("Person & disambiguation card", stamped)
        self.assertIn("CAUTION: Withdrawn:", stamped)
        self.assertIn("@I4@ Peter /Seyler/", stamped)
        rc = run(self.tmp, "--check-brief", brief_path)
        self.assertEqual(rc.returncode, 0, rc.stdout)
        # Also verify prior_work_guard.py resolves an absolute brief path
        support.install_framework(self.tmp)
        data = {
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "retriever", "prompt": f"Read {brief_path} and execute.", "description": "x"},
            "cwd": self.tmp,
        }
        hr = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True,
                            env=dict(os.environ, CLAUDE_PROJECT_DIR=self.tmp), timeout=60)
        self.assertEqual(hr.returncode, 0)
        self.assertEqual(hr.stdout.strip(), "")

    def test_cross_linguistic_skeletons_catch_anglicized_shifts(self):
        import prior_work
        for a, b in (
            ("Drechsler", "Trexler"),
            ("Drexler", "Traxler"),
            ("Biehler", "Peeler"),
            ("Eckel", "Agle"),
            ("Eagle", "Egle"),
            ("Eddleman", "Adleman"),
            ("Ribelin", "Robling"),
            ("Riblin", "Reiblen"),
            ("Kearney", "Cairnie"),
            ("Ketchey", "Kitchey"),
            ("Hodge", "Hodges"),
            ("Pool", "Vanpool"),
        ):
            self.assertTrue(
                prior_work.cross_skeletons(a) & prior_work.cross_skeletons(b),
                f"expected overlap between {a} and {b}: {prior_work.cross_skeletons(a)} vs {prior_work.cross_skeletons(b)}",
            )
        self.assertFalse(prior_work.cross_skeletons("Weidel") & prior_work.cross_skeletons("Cattle"))
        self.assertFalse(prior_work.cross_skeletons("Trexler") & prior_work.cross_skeletons("Miller"))

    def test_check_plan_scopes_books_by_jurisdiction_and_reports_community_and_film_ocr(self):
        import sqlite3
        cfg_path = os.path.join(self.tmp, "project.json")
        with open(cfg_path, encoding="utf-8") as fh:
            conf = json.load(fh)
        conf["communities"] = [{
            "id": "rowan-cabarrus-nc",
            "name": "Rowan and Cabarrus Counties, NC",
            "places": ["Rowan", "Cabarrus"],
            "surnames": ["Seyler"],
            "people": ["@I1@"],
            "shared_sources": ["DGS007654321"],
            "ledger": "sources/community-ledger-rowan.json",
        }]
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump(conf, fh)
        with open(os.path.join(self.tmp, "sources/1814-deed-Rowan-Georg-Seyler-Bk20-p448.jpg"), "wb") as f:
            f.write(b"x")
        db_path = os.path.join(self.tmp, "scratch", "film_ocr.sqlite")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE pages (source_key TEXT, image_num INTEGER, text TEXT)")
        conn.executemany("INSERT INTO pages VALUES (?, ?, ?)", [
            ("DGS007654321", 675, "Georg Seyler petition"),
            ("DGS007654321", 676, "Commissioners appointed"),
        ])
        conn.commit()
        conn.close()

        plan_path = os.path.join(self.tmp, "sources/2026-12-03-seyler-search-plan.md")
        with open(plan_path, "w", encoding="utf-8") as f:
            f.write(
                "People: @I1@ Georg Seyler.\n"
                "Step 1: Cabarrus Book 20 p. 247 (not opened) and Rowan Book 20 p. 448.\n"
                "Step 2: DGS 007654321 images 670-680.\n"
            )
        r = run(self.tmp, "--check-plan", plan_path)
        self.assertEqual(r.returncode, 1)  # lacks stamp line
        self.assertIn("Community: Rowan and Cabarrus Counties, NC", r.stdout)
        self.assertIn("OCR ALREADY CACHED in film_ocr.sqlite for requested range: 2 frames (675-676)", r.stdout)
        self.assertIn("Rowan Book 20 p. 448 (plan line 2): 1 saved files", r.stdout)
        self.assertNotIn("Cabarrus Book 20 p. 247 (plan line 2): 1 saved files", r.stdout)

    def test_stamp_brief_flags_death_jurisdiction_mismatch_and_surfaces_community_ledger(self):
        # Add death in Bollinger County, Missouri to @I1@ Georg Seyler, plus a community ledger with an open rival and untraced parcel
        with open(os.path.join(self.tmp, "tree.ged"), "w", encoding="utf-8") as f:
            f.write(TREE.replace(
                "1 DEAT\n2 DATE 1820",
                "1 DEAT\n2 DATE 23 JAN 1864\n2 PLAC Bollinger County, Missouri, USA",
            ))
        cfg_path = os.path.join(self.tmp, "project.json")
        conf = json.load(open(cfg_path, encoding="utf-8"))
        conf["communities"] = [{
            "id": "rowan-cabarrus-nc",
            "name": "Rowan and Cabarrus Counties, NC",
            "places": ["Rowan", "Cabarrus"],
            "surnames": ["Seyler"],
            "ledger": "sources/community-ledger-rowan.json",
        }]
        json.dump(conf, open(cfg_path, "w", encoding="utf-8"))
        ledger = {
            "community": "rowan-cabarrus-nc",
            "measure_unit": "acres",
            "candidates": [
                {
                    "id": "@I1@",
                    "name": "Georg Seyler (Missouri migrant)",
                    "surname": "Seyler",
                    "status": "ancestor",
                    "literacy": "mark:GS",
                    "residence": "Dutch Buffalo Creek",
                    "deciding_records": ["1838 Cabarrus gift deeds"],
                },
                {
                    "id": "rival:georg-seyler-d1826",
                    "name": "Georg Seyler Sr. (d. Feb 1826 Rowan)",
                    "surname": "Seyler",
                    "status": "rival_open",
                    "death": "BEF FEB 1826",
                    "literacy": "signs_kurrent",
                    "residence": "Rowan County",
                },
            ],
            "parcels": [
                {
                    "id": "seyler-546",
                    "label": "546-acre Panther Creek tract",
                    "owner": "@I1@",
                    "measure": 546,
                    "unit": "acres",
                    "transfers": [{"date": "1813-05-10", "type": "gift_deed", "from": "@I1@", "to": "@I2@", "measure": 346}],
                }
            ],
        }
        with open(os.path.join(self.tmp, "sources", "community-ledger-rowan.json"), "w", encoding="utf-8") as f:
            json.dump(ledger, f)

        brief_path = os.path.join(self.tmp, "scratch", "main", "2026-12-04-brief-wrong-state.md")
        with open(brief_path, "w", encoding="utf-8") as f:
            f.write(
                "Target: @I1@ Georg Seyler.\n"
                "1. Search Cabarrus County for Georg Seyler's 1864 estate in DGS 007654321.\n"
                "2. Check the 1870 census for Georg Seyler.\n"
            )
        r = run(self.tmp, "--stamp-brief", brief_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING prior_work --stamp-brief", r.stderr)
        self.assertIn("Bollinger County, Missouri", r.stderr)
        self.assertIn("'Cabarrus'", r.stderr)
        stamped = open(brief_path, encoding="utf-8").read()
        self.assertIn("WARNING (mismatch): @I1@ Georg Seyler died 23 JAN 1864 in Bollinger County, Missouri, USA", stamped)
        self.assertIn("asks for a 1870 census/tax/directory record", stamped)
        self.assertIn("Ledger (rowan-cabarrus-nc): literacy=mark:GS", stamped)
        self.assertIn("Untraced land remainder: 200 acres of 546 acres", stamped)
        self.assertIn("rival:georg-seyler-d1826 Georg Seyler Sr. (d. Feb 1826 Rowan) [OPEN RIVAL, signs_kurrent", stamped)

        # Also verify tools/person.py displays the community ledger notes
        rp = support.run(self.tmp, "tools/person.py", "@I1@", "--brief")
        self.assertEqual(rp.returncode, 0, rp.stderr)
        self.assertIn("community ledger (rowan-cabarrus-nc): literacy=mark:GS", rp.stdout)
        self.assertIn("untraced parcel remainder: 200 acres of 546 acres", rp.stdout)
        self.assertIn("rival:georg-seyler-d1826", rp.stdout)


if __name__ == "__main__":
    unittest.main()

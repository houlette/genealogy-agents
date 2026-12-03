---
name: gedcom-and-provenance
description: Safe editing procedures for tree.ged, tasks.md, open-questions.md, research-log.md, and place-jurisdictions.tsv. Prevents duplicate vital blocks, wrong prose @I@ IDs, recycled retired IDs, stale open-queue items, and prose-lint violations.
---

# GEDCOM and provenance workflow

Use this skill whenever editing `tree.ged`, recording a session handoff, retiring/merging duplicate individuals, or syncing `tasks.md` and `open-questions.md`.

## 1. Pre-edit checks before touching `tree.ged`

1. Re-read the target records immediately before editing with `python3 tools/person.py @I...@` (and `python3 tools/person.py <surname>` to see all same-surname individuals in the tree). Never guess or type an `@I...@` or `@F...@` ID from memory in a `FAMC`, `FAMS`, or prose `NOTE`!
2. For new records, take IDs **only** from the `"next free IDs"` line printed by `python3 tools/check_tree.py`. Never reuse a gap or a removed ID; when a duplicate person or family is removed with the owner's approval, add its ID to `"retired_ids"` in `project.json` and update `"high_water_ids"` if needed.
3. Check `place-jurisdictions.tsv` (where present) when standardizing `2 PLAC` names so historical parish, county/Amt, state/territory, and country match the date of the event.

## 2. Fact structure, citations, and certainty

- **One block per singleton vital (`BIRT`, `CHR`, `DEAT`, `BURI`):** before adding a `BIRT`, `CHR`, `DEAT`, or `BURI` block, check `person.py` for an existing one. Merge additional citations onto the existing block, or if two sources genuinely give conflicting dates/places, mark `2 NOTE Evidence: conflict.` explaining both values and which is preferred (`check_tree.py` warns on duplicate vital blocks without `conflict`).
- **Baptism != birth, burial != death:** enter `1 CHR` or `1 BURI` with the exact date recorded, and enter `1 BIRT` / `1 DEAT` as `BEF <date>` unless the record explicitly states the birth or death date.
- **Self-contained citations and matching `Evidence:` grades:** every dated fact needs its own `2 SOUR` line carrying one of the standard kind-of-source labels (`with image`, `image not saved`, `index only`, `compiled secondary source`, `online tree, lead only`, `family knowledge`) and one `2 NOTE Evidence: <grade>. <reason>`. `direct, original` requires a saved image path in `sources/...` on that fact's own `2 SOUR` line.
- **Correct, do not erase (`Withdrawn:`):** when an earlier parent link, date, or identity turns out wrong, keep a brief `1 NOTE Withdrawn: ...` stating what was withdrawn, why, and which source corrected it, so future agents (`prior_work.py --stamp-brief`) see the warning and never re-propose the disproved claim.
- **Superseded parent grades:** a child may carry only one current `1 NOTE Parents: <grade>.` line; rename any older grade line to begin `1 NOTE Earlier grade, superseded: ...`.

## 3. Atomic commit hygiene across repository state files

Every session that finishes a search or edits `tree.ged` updates the state files together before committing:

1. **Images archive (when configured):** run `python3 tools/sources_archive.py manifest` (and `push` when network access allows) so `sources-manifest.tsv` lists every newly saved image.
2. **`tasks.md` and `open-questions.md`:** update the matching `tasks.md` row (`done <hash>` or `for review`) in the **same commit** as `research-log.md`, and remove or annotate any retry item in `open-questions.md` whose image is now saved (`python3 tools/prior_work.py --stale` catches stale open items). Never mark your own negative search `"done"`; set it to `"for review"`.
3. **`research-log.md`:** keep only the current month's entries in `research-log.md` (archiving completed prior months to `research-log-YYYY-MM.md`), sign with `- YYYY-MM-DD (<Agent>) ...`, and end with a clear handoff (finished, next, unverified).
4. **Verification gate:** run `python3 tools/verify.py` (`check_tree.py`, `make-tree-view.py`, `lint_prose.py`, `check_tasks.py`, `prior_work.py --stale`, `prior_work.py --check-plans`) and fix every error, new `EVIDENCE` warning, or `lint_prose.py` hit (no em dashes, no forbidden certainty words). Stage only your own files by name (`git add <file> ...`), never `git commit -a`.

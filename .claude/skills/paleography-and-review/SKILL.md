---
name: paleography-and-review
description: Paleography, crop hygiene, multi-vendor blind reading with transcribe.py, tabular arithmetic cross-checks, and cross-vendor review procedures. Use whenever cropping manuscript entries, reading German Kurrent/Latin/French/Polish hands, interpreting pre-1850 US census tick columns, or reviewing For review claims.
---

# Paleography, crop verification, and cross-vendor review

Use this skill before calling `tools/transcribe.py`, dispatching an `argue` review worker, or clearing a `For review:` note in `tree.ged`.

## 1. Crop verification before any vision call

Bad crops (blank margins, neighboring entries, or low-resolution thumbnails) waste dual-model vision tokens and produce confident misreadings.

1. Always save the full page first, then cut a tight crop around the complete entry (including marginalia, running year header if nearby, and signatures) using `python3 tools/crop_image.py <src> <dst> --box L T R B --verify` (add `--preview scratch/<agent>/preview.jpg` when coordinates are uncertain).
2. On tabular registers, pre-1850 census sheets, tax rolls, and multi-row church typescripts where the column headings or four-digit year sit at the top of the page and rows below use ditto marks or month-and-day only, pass `--header-rel L T R B` (or `--header-box L T R B`) to `crop_image.py`. It stitches the top-of-page header strip directly above the entry crop (separated by a thin rule) so blind readers never lose the column alignment or active year.
3. `--verify` enforces `>= 700 px` on the longest side and non-blank ink variance. Visually inspect the crop once to confirm the target name is inside it and quote the entry's opening words in the sidecar `.md`.
4. When working across multi-page tabular typescripts or registers saved locally, run `python3 tools/tabular_index.py build` so running four-digit year headers propagate automatically across ditto-marked lines before querying entries or sponsor co-occurrences.

## 2. Dual-vendor blind reading (`tools/transcribe.py`)

- Run `python3 tools/transcribe.py <crop> --page <full-page> --models <a>,<b> --register ... --place ... --year ... --language ...` with two strong models from **different vendors** (for example `opus,argon` or project equivalents in `PROJECT.md`).
- Keep Pass 1 strictly **blind**: never put the name you hope to see into `--focus` or `--place`! Put the candidate reading into `--expect` only if needed; `transcribe.py` automatically skips Pass 2 (`informed`) when Pass 1 already read all expected terms without `[?]` or uncertainty, saving ~50% of transcription cost.
- Run a third tie-breaker model only on specific fields where the two blind readers disagree. If disagreement remains, record both readings in the dossier and `tree.ged` note rather than picking one silently.

## 3. Classic paleography traps to check explicitly

- **German Kurrentschrift:**
  - `e` vs `n` vs `u` (check the `u`-Bogen hook above `u`), `r` vs `v` vs `w`, `B` vs `L` vs `C`, `K` vs `R` vs `St`, `H` vs `G` vs `S`, and terminal `-en` / `-er` suspension loops.
  - Surnames often carry feminine suffix `-in` (`Seylerin`, `Bauerin`, `Haagin`) for wives and daughters; strip `-in` only when normalizing, while quoting `as_written`.
  - Distinguish `uxor` / `Ehefrau`, `vidua` / `Wittib` (widow), `relicta` (surviving widow or surviving unmarried daughter of a deceased father: check `filia relicta` vs `vidua relicta`!), and `weyland` / `sel.` (`selig`, deceased).
- **Latin church-book dates and abbreviations:**
  - `7bris` = September (7th from March), `8bris` = October, `9bris` = November, `Xbris` / `10bris` = December! Never read `7bris` as July or `9bris` as September.
  - `eodem` / `ejusdem` = same day or same month as the entry immediately above (`ito` / `ibidem` = same place); always include the preceding entry in the crop or `--page` so `eodem` can be anchored!
  - `natus` / `renatus` (`baptizatus`), `copulati` (married), `sepultus` (buried), `aetatis suae` (of his/her age), `p.m.` (`piae memoriae`, deceased).
- **Pre-1850 US census tick-mark columns (1790-1840) and tax tables:**
  - Columns are narrow and ticks drift across faint vertical rules (such as reading a tick in `15-20` vs `20-30`, or `26-44` vs `45+`).
  - **Mandatory column-sum check:** read the printed column headers at the top of the sheet (or standard form layout for that census year), read every tick across the ancestor's row, and sum them against the row's `"Total"` column on the far right (and/or sum down the column to the enumerator's page-bottom footing!). If your column assignment does not add up to the written total, re-align the columns before drawing any age conclusion.

## 4. Packaging `argue` and cross-vendor review tasks cheaply

- When sending a link argument or `For review:` batch to a second-vendor reviewer (`reader` subagent or `dispatch.py --role argue`), pass **only** the concise dossier, the checked crops, and the exact `person.py` output for the candidate individuals. Do not dump raw browser logs or 50-page search transcripts into an Opus/Pro reasoning call.
- A reviewer checks both **the link** (does the cited primary image actually state or support the relationship?) and **the identity** (ages, places, spouses, contemporaries, absence of strong conflicts).

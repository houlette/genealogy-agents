# FamilySearch playbook

## Sign-in and session checks

- FamilySearch signs the profile out roughly once a day. A fresh tab may briefly visit `ident.familysearch.org` and bounce back; wait 10 seconds and re-read `location.href` once before declaring a sign-out. If it stays on `ident.familysearch.org`, stop, record a failed retrieval, and ask the owner to sign in.
- Restricted films show a greyed camera icon or "not currently digitally accessible due to access restrictions". Do not retry restricted films from home; add a draft entry in `familysearch-lookup-requests.md` or note Affiliate Library access.

## Viewer navigation and pacing

- Catalog film links often open in grid mode (`view=explore&grid=on`). Replace `grid=on` with `grid=off` on the ARK URL so the single-image viewer renders with its image-number input (`input[aria-label="Enter Image number"]`).
- Jump to an image by setting the React input via the native `HTMLInputElement.prototype.value` setter and dispatching `input`, `change`, `keydown` (`Enter`), and `keyup` (`Enter`), never by guessing `?i=` alone.
- Keep at least 20 seconds between image steps on sustained scans (`tools/browser_bridge/recipes/fs_film_scan.py` enforces `>= 20s` automatically). Rapid stepping triggers `"Pardon Our Interruption"` / HTTP 429 blocks. If a block banner appears, stop immediately and report the last clean image number.
- Call `performance.clearResourceTimings()` periodically during long viewer sessions so the browser's resource-timing buffer does not fill up and break `download_fs`.

## Saving images and avoiding stale buffers

- Save images with `client.download_fs(img_num, dest_filename, page=page_id)` (never `allow_button=True` unless the owner has explicitly permitted Chrome window focus).
- When downloading two or more images in one run, compare their SHA-256 digests (`fs_film_scan.py` does this automatically). If two different image numbers produce identical bytes, the viewer served a stale buffer; delete the duplicate and wait longer after navigation.
- Distinguish item-level page numbers ("p. 117") from whole-film image numbers ("image 593 of 694") in every citation and `Coverage:` line.

## Full-text search, image indexes, and shared-film OCR cache

- Before opening or stepping a FamilySearch film, check `python3 tools/film_ocr.py coverage --key DGS<9digits>` (which also checks `crosswalk` equivalents in `project.json`) and `python3 tools/film_ocr.py search --key DGS<9digits> --community <slug>` (or `--surname <Name>`) so pages visited in earlier runs are searched locally without spending new viewer requests.
- When running `tools/browser_bridge/recipes/fs_film_scan.py`, always pass `--key DGS<9digits>` and, whenever the film serves an ancestral cluster configured in `project.json`, pass `--community <slug>` so every visited image's text is persisted in `scratch/film_ocr.sqlite` and matched against all surnames in that cluster on one pass.
- Full-text search URL pattern: `https://www.familysearch.org/search/full-text/results?q.fullName=%2B"Peter Trexler"&q.text=%2BRowan`. Treat hits as high-value leads for deeds, court minutes, and loose estates, and treat misses as inconclusive because machine handwriting OCR misses faded Kurrent, Latin, and clerk hands.
- The viewer's "Image Index" side panel screens indexed films fast (`fs_film_scan.py` captures `innerText` to `ocr.jsonl` and `scratch/film_ocr.sqlite`), but unindexed pages and omitted entries are common, and father/child roles are sometimes swapped.

# Ancestry, Fold3, and Newspapers.com playbook

## Ancestry searches and pacing

- Space Ancestry search requests at least 5 to 10 seconds apart, and space film-image fetches at least 15 seconds apart (`ancestry_film_strip.py` enforces `>= 15s`). Never treat zero results during throttling or a sign-in redirect as a negative result.
- Census and collection URLs follow `https://www.ancestry.com/search/collections/<dbid>?name=First_Last&birth=YYYY_Place&count=50`. Place parameters rank results or redirect if a guessed numeric place ID is wrong, so prefer plain place strings after an underscore and wait 6 to 8 seconds for the DOM to update.

## Saving Ancestry images without the Download button

- Never rely on the viewer's Tool -> Download menu, which stalls silently or raises Chrome. Instead use `tools/browser_bridge/ancestry_fetch.py --page <tab> --db <dbid> --out scratch/<agent>/ <imageId>`, which requests a per-image short-lived token from `/imageviewer/api/media/token?dbId=<db>&imageId=<id>` and saves full resolution via `client.download_file`. Never log or commit security tokens.
- Before browsing an unindexed Ancestry film turn by turn with an LLM, check `crosswalk` in `project.json` and `sources-index.md` to see whether the same film is already on FamilySearch (for example `Ancestry 9061` vs FamilySearch Rowan wills, or `005544758` film numbers). When browsing on Ancestry is needed, run `tools/browser_bridge/recipes/ancestry_film_strip.py` to stack 10 page headers per contact strip and screen 10 pages in one `flash` call.

## Newspapers.com full-page export

- Navigate to `https://www.newspapers.com/image/<pageid>/`, wait 6 seconds, and read `performance.getEntriesByType('resource')` for the first `img.newspapers.com/img/img?id=<pageid>&...&iat=<token>` tile URL.
- Replace `width=...&height=...&crop=...` with `width=5340&height=6500&crop=0,0,5340,6500` while keeping the `iat` token, then call `client.download_file(page, url, dest)`. Crop the target column locally with `tools/crop_image.py --verify` and summarize modern obituaries rather than transcribing full copyrighted text.

## Fold3 military and pension files

- Fold3 widow and pension files often run 20 to 80 pages: page 1 is the jacket, followed by declarations, marriage/birth affidavits, family Bible leaves, neighbor depositions, and drop/death certificates. Fetch the index/jacket and affidavit pages rather than stopping at the jacket card.

---
name: archive-playbooks
description: Operational playbooks for fetching genealogy records through the browser bridge without rate limits, stale viewer images, or focus-stealing downloads. Read the matching playbook file before running browser work on FamilySearch, Ancestry, Fold3, Newspapers.com, Archion, Matricula, Landesarchiv, French departmental archives, Geneanet, Filae, Gallica, Polish archives, or Irish archives.
---

# Archive playbooks

Use this skill before driving the Chrome DevTools bridge (`tools/browser_bridge/`) or writing a retrieval brief for a worker. Instead of reading all of `site-notes.md`, read only the regional or platform playbook that matches your target site:

- `familysearch.md`: FamilySearch film viewer, `download_fs`, `fs_film_scan.py`, full-text search, catalog restrictions, and SHA-256 stale-image checks.
- `ancestry-fold3-newspapers.md`: Ancestry collections, `ancestry_fetch.py`, `ancestry_film_strip.py`, Fold3 widow/pension files, and Newspapers.com single-request full-page tile URLs.
- `german-archives.md`: Archion (`archion_export.py`), Matricula, Landesarchiv Baden-Wuerttemberg (`bild.php`), Arcinsys Hessen, and German parish register conventions (Familienbuch cross-references, Bild vs page numbers).
- `french-archives.md`: French departmental archives (Orne, Eure, Calvados, Bas-Rhin, Haut-Rhin, Moselle), Geneanet Zoomify registers, Filae, Gallica (`bpt6k`), notarial `controle des actes` (`serie C`) and `enregistrement` (`3Q`).
- `polish-irish.md`: Poznan Project POST API, Geneteka JSON API, BaSIA, Szukajwarchiwach (`53/...`), National Library of Ireland (`vtls`), IrishGenealogy.ie, and Tithe Applotment Books.

## Universal preflight and anti-waste rules

1. Run `python3 tools/browser_bridge/recipes/preflight.py --site <site>` (and `--url <external-url>` for non-subscription archives) before launching browser workers. If a host times out or returns HTTP 5xx, log a failed retrieval in `open-questions.md` and stop without spending worker turns.
2. Claim one site per worker (`client.claim('<site>')`), work in a single tab on that site, close any extra tab, and call `client.release()` at the end.
3. Never click a viewer Download button that triggers a native Chrome download prompt or brings Chrome to the front; use `download_fs` (`allow_button=False`), `ancestry_fetch.py`, `download_file`, or `archion_export.py`.
4. Before fetching any image, run `python3 tools/prior_work.py --key <identifier>:<image>` so saved files (including cross-archive equivalents in `crosswalk`) are never downloaded twice.
5. Record every register range read or name search run as a `Coverage:` line in the dossier, naming the target people or surnames so `prior_work.py` indexes it.

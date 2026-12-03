# German archives playbook

## Archion (`archion.de`)

- Viewer URL: `https://www.archion.de/de/viewer/churchRegister/<6-digit-id>`.
- Do not use Archion's paid "txt" OCR panel, and do not rely on raw browser screenshots (which are often under 700 px wide). Export native-resolution tile assemblies with `tools/browser_bridge/archion_export.py`, which waits for `inAction` to clear, checks the selected `Bild`, and stitches complete authorized tiles in DOM order.
- Never assume `Bild` equals stamped page (`Seite` or `folio`). Many registers show two pages or four `Familienbuch` columns per `Bild`, skip bound court papers, or restart numbering by section (baptisms, confirmations, marriages, burials). Record both `Bild` and original page/entry number in every citation and `site-notes.md` map.
- In `Familienbuecher` and `Ortsfamilienbuecher`, follow marginal cross-references (`Desp. pag. ...`, `v. pr. vet. p. ...`, marriage/death crosses) before scanning blindly. Check section headers carefully (`Hauck` vs `Haag`, `Hartung` vs `Hartmann`).

## Matricula (`data.matricula-online.eu`)

- Direct page URL: `?pg=N` (no sign-in required; a `pg` past the end of a book silently wraps to `pg=1`, so verify the heading on screen).
- Do not trigger `a.click()` blob downloads (which steal Chrome window focus) and never post page blobs to `127.0.0.1` local servers (which triggers Chrome local-network permission prompts and drops the bridge). Reuse a single tab in fullscreen so the sidebar does not clip the right-hand page, and check whether a FamilySearch DGS copy of the same diocese register is available at higher resolution.

## Landesarchiv Baden-Wuerttemberg and Arcinsys Hessen

- Landesarchiv Baden-Wuerttemberg (`landesarchiv-bw.de`): zoom pages expose `originalBilddatei` for `bild.php`; requesting `zoom=100` and JPEG `quality=100` with the page's `scopeid_besta` returns full ~2640 px scans over plain HTTPS without needing a browser tab. Note that `titlaufn` numbers are non-consecutive across neighboring volumes (`Nr. 253`, `254`, `255`), so read each volume's catalog page rather than incrementing IDs.
- Always check `place-jurisdictions.tsv` for historical parish, filial village, Amt, Herrschaft, and Standesamt changes (from 1876 across Prussia/Reich, earlier 1798-1814 on the left bank of the Rhine and Napoleonic territories).

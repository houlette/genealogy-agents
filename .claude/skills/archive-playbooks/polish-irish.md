# Polish and Irish archives playbook

## Polish archives (Wielkopolska / Prussian, Russian, and Austrian partitions)

- **Free index APIs first (no browser needed):**
  - Poznan Project (`https://poznan-project.psnc.pl/getresults.php`): POST with `action=extended` and `extended_window_lastname_mode=both` (groom + bride) or `one` (`lastname` + `parish_id`). Never pass mode `1` (`NG_ERROR_SURNAME1`).
  - Geneteka (`https://geneteka.genealodzy.pl/api/getAct.php`): JSON endpoint by voivodeship (`w=15wp` for Wielkopolska) and parish `rid`; check which years are actually indexed for the target parish before treating zero hits as absence.
  - BaSIA (`basia.famula.pl`) and Szukajwarchiwach (`szukajwarchiwach.gov.pl`, unit codes `53/...`): run `preflight.py --url` first because Szukajwarchiwach frequently returns HTTP 502/timeouts from US IPs; check FamilySearch DGS microfilms of the same parish (`ksiegi metrykalne` and post-1874 Prussian `Standesamt` civil registers) when Szukajwarchiwach is down.
- **Record conventions:** Napoleonic format (1808-1815 in Duchy of Warsaw, continuing in Congress Poland) writes narrative Polish acts naming ages, occupations (`komornik`, `polrolnik`, `zagrodnik`, `owczarz`), and witnesses. Earlier Latin registers (pre-1780 in some parishes such as Zegocin) may omit peasant surnames on baptisms; trace households by village, house number (where given), parental forename pair, and godparent (`patrini`) clusters. Check feminine surname endings (`-ska`/`-ski`, `-ówna`, `-owa`) and Germanized Standesamt spellings.

## Irish archives

- **Civil registration (`irishgenealogy.ie`):** Free images of civil births, marriages, and deaths from 1864 (and non-Catholic marriages from 1845). Civil death ages in 19th-century Ireland often round by 5 to 10 years, and informants may be neighbors or workhouse masters.
- **Catholic parish registers (`registers.nli.ie`, `vtls...`):** National Library of Ireland microfilms are free and unindexed on NLI's viewer (indexed on FamilySearch/Ancestry/Findmypast, with gaps). Pre-1880 baptisms give mother's maiden surname (`sponsor` names are crucial for separating five families of the same surname in one parish) and townland name.
- **Land and valuation substitutes for lost censuses:**
  - `Griffith's Valuation` (1847-1864) and the Valuation Office `Revision Books` (`Cancelled Books`, tracking every occupier change on the exact tenement plot from the 1850s into the 20th century) are the strongest bridge for 19th-century Irish rural families.
  - `Tithe Applotment Books` (`titheapplotmentbooks.nationalarchives.ie`, c. 1823-1837): always probe via `preflight.py --url` before opening a browser tab, as the server (`137.191.247.197`) periodically goes offline.

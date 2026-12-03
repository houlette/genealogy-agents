---
name: pre-1800-cluster-and-land
description: Research methodology for pre-1850 and pre-1800 brick walls when vital and church registers run thin or homonyms collide. Covers FAN-club (friends, associates, neighbors) cluster tables, deed chain-of-title and metes-and-bounds reconstruction, tax-list neighbor persistence, estate divisions, and European secular record substitutes.
---

# Pre-1800 cluster and land methodology

Use this skill when direct vital or church records do not name a person's parents, when two or more contemporaries share the same name (such as two Peter Trexlers, two Johann Haags, or Norman/Alsatian homonyms), or before proposing an `Archival Extinction` review.

## 1. Stop repeating name searches; switch to land, tax, and court records

When church baptisms/marriages and online name indexes do not establish parentage, another round of surname-only searching rarely helps. Pivot systematically to property, fiscal, and court records tied to the exact tract or village:

- **Chain of title backward and forward (US & colonial deeds):**
  - Do not read a single deed in isolation. Extract the **watercourse** (for example Crane Creek, Dutch Second Creek), **acreage**, **metes-and-bounds calls** (corner trees, rock piles, adjoining landowners' names), and **recital clause** ("being part of a tract granted to X on DATE...").
  - Trace the **same parcel forward** after an ancestor's death! Unrecorded father-to-son transfers and intestate divisions regularly appear 10 to 40 years later when grandchildren or heirs join in a release deed, partition petition, dower assignment, or sheriff's deed.
  - Search **both Grantor and Grantee** indexes under every surname spelling, plus the **adjoining neighbors' deeds**, because a neighbor's metes-and-bounds call ("along the line of Peter Trexler, deceased, now his son John Trexler") can state a relationship that the family's own unrecorded deed never entered.
- **Annual tax-list persistence (tithables, polls, land tax):**
  - Build a year-by-year table for the specific captain's company or township (`Year | Person | White/Black Polls | Acres | Adjoining / Next lines`).
  - Watch the exact year a young man turns 21 (appearing as `1 white poll, 0 acres` next to an older man whose poll count drops or who is marked `exempt`) and the exact year a decedent's acreage shifts to `"Widow X"` or splits across named sons.
- **Loose estate papers, guardianships, and court minutes:**
  - Bound will books omit intestate estates (`70%+` of 18th-century deaths). Check loose estate folders, administration bonds (who stood surety?), inventory buyers' lists (widows and children buy first), guardian bonds/accounts for minor orphans, road-jury orders (men ordered to work the same road stretch lived within a mile or two), and equity/orphans' court partition dockets.

## 2. Build a structured FAN-club and godparent matrix

In German, Polish, French, and Irish parishes, godparents (`Paten` / `Gevattern` / `patrini` / `parrain et marraine`) and marriage witnesses were almost always siblings, brothers/sisters-in-law, uncles/aunts, or next-door neighbors:

1. Tabulate **every** baptism of the target couple's children (`Child | Date | Sponsors | Sponsor's village, status, and relationship if stated`).
2. Search the register for the **reverse**: whose children did your ancestor or spouse sponsor?
3. When two homonymous couples operate in the same district, separate their children by **residence/filial village**, **occupation**, **signature vs mark**, and **non-overlapping sponsor networks** before assigning any child or parent link.

## 3. European secular substitutes when church books have gaps or homonyms

- **German states:** `Kontraktenprotokolle` / `Kaufbuecher` / `Währschaftsbuecher` (property transfers and `Uebergabevertraege` retirement contracts between aging parents and a child), `Inventuren und Teilungen` (Wuerttemberg/Baden marriage and death inventories listing every heir worldwide), `Eheprotokolle` / `Ehepacten`, `Vormundschaftsakten` (guardianships), `Schatzungsregister` / `Steuerlisten`, `Huldigungslisten` (oaths of allegiance), `Leibfreiheitsbriefe` (manumission from serfdom upon marriage/emigration), and guild books (`Zunftbuecher`).
- **France:** Notarial `contrats de mariage`, `inventaires apres deces`, `partages`, `tutelles`, pre-1791 `controle des actes` (`serie C`), and post-1791 `enregistrement` / `Tables des successions et absences` (`serie 3Q`).
- **Poland:** `Akta hipoteczne` / `ksiegi gruntowe` (land/mortgage registers), `akta notarialne`, Prussian `Grundakten` and `Seelenlisten`, and military conscription lists (`spisy poborowych`).
- **Ireland:** Registry of Deeds memorials (Dublin, from 1708, indexed on FamilySearch DGS films by grantor and county/lands; essential for 18th/early-19th-century leases naming three lives), `Revision Books` (`Cancelled Books`), estate rent rolls, and diocesan marriage licence bonds.

## 4. Prioritizing ancestor weight

Check `python3 tools/frontier.py --weights` before choosing between a deep 16th-century sweep and a shaky 18th/19th-century bridge link. Upgrading a `hypothesis` or `probable` link at generation 5 or 6 protects dozens of upstream ancestor slots at once, whereas adding generation 13 above an uncorroborated generation-6 `hypothesis` multiplies downstream risk.

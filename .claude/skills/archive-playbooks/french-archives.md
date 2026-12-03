# French archives playbook

## Preflight and availability

- Departmental archive portals (`archives.orne.fr`, `archives.eure.fr`, `archives.calvados.fr`, `archives.bas-rhin.fr`, `archives68.alsace.eu`) intermittently drop connections or return empty responses. Always run `python3 tools/browser_bridge/recipes/preflight.py --url <portal-url>` before opening a Chrome tab on one; an unresponsive tab in Chrome can stall bridge calls.

## Civil registration (`Etat civil`) and parish registers (`BMS`)

- From 1792 onward, check the `Tables decennales` (10-year alphabetical indexes by commune for births, marriages, deaths) first to get exact dates before opening annual registers (`4E` / `5Mi`). Note Republican Calendar dates between September 1792 and December 1805 (`Vendemiaire` to `Fructidor`, plus `jours complementaires`) and convert them carefully rather than guessing months.
- Pre-1792 `Baptêmes, Mariages, Sepultures` (`BMS`) often lack surname indexes; check both the parish copy (`collection communale`) and the court clerk's copy (`collection du greffe`), because missing years or faded ink in one copy are often legible in the other.

## Notarial, fiscal, and estate records (`Serie C`, `Serie E`, `3Q`)

- When two homonymous families live in neighboring Norman or Alsatian parishes, parish `BMS` entries rarely suffice alone. Use:
  - `Enregistrement` / `Tables des successions et absences` (`serie 3Q`, post-1791): indexes every death with spouse, residence, date of declaration, and whether real/personal estate (`succession`) was filed.
  - `Controle des actes des notaires` and `Insinuations` (`serie C`, pre-1791): chronological/alphabetical abstracts of marriage contracts (`contrats de mariage`), `partages` (estate divisions among siblings), `tutelles/curatelles` (guardianships naming maternal and paternal kin), and land sales.
  - `Tabellionage` and notarial minutes (`serie 2E` / `4E`): marriage contracts regularly name both sets of parents, deceased parents, dowries, and witnesses by kinship degree (`oncle paternel`, `cousin germain`).

## Geneanet, Filae, and Gallica

- Geneanet Zoomify registers (`/registres/api/images/<id>`): read `ImageProperties.xml` in the owned tab and assemble native-level tiles in exact coordinate order without filling missing tiles.
- Gallica (`gallica.bnf.fr`, `bpt6k...`): use IIIF image/text endpoints or direct page views for regional historical society bulletins (such as `BSHO` in Orne), armorials, and local monographs, treating compiled genealogies as `compiled secondary source` leads requiring primary register checks.

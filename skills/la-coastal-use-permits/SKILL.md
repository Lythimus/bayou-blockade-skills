---
name: la-coastal-use-permits
description: Find Louisiana coastal use permits (CUPs) by parish, applicant or period — OCM semi-monthly status reports, and current OCM public notices, with pointers to parish Local Coastal Programs (St. Charles through the scp-civics plugin) — then resolve a CUP number to its site location through SONRIS
argument-hint: <parish | applicant | CUP number> [date range]
allowed-tools: Bash, WebFetch, Read, AskUserQuestion, Skill
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "OCM status-report index page (denr.louisiana.gov/page/status-report) and its filenames; report headings (which statuses are listed by name); public-notice page; agency name changes (DENR/DCE)"
---

# Louisiana Coastal Use Permits

Most work in Louisiana's coastal zone needs a coastal use permit (CUP), including fill, pipelines,
roads, timber-mat access, dredging and bulkheads. CUPs are issued by the Office of Coastal
Management (OCM), or by a parish that runs its own Local Coastal Program (LCP). This skill finds
which CUPs exist. The location of a CUP comes from its permit document in SONRIS, through
`bayou:sonris-doc-search`.

Use it when a Corps search comes up empty. The Corps publishes notices only for individual
permits, but nearly every coastal-zone job still needs a CUP.

## Sources

| Source | What it has | Access |
|---|---|---|
| OCM status reports (semi-monthly PDFs) | Every decided state-concern CUP (issued, not required, withdrawn) and every local-concern application: applicant, parish, CUP number, often the Corps number. **Pending state-concern applications are not listed. No site location.** | `ocm_status.py`, no session |
| OCM current public notices | Notices open for comment now, with a project description and location | WebFetch |
| Parish Local Coastal Programs | Parish-level CUPs that never reach OCM's reports | Step 4 |
| SONRIS document index | The CUP application and authorization, whose `LOCATION:` line gives the lat/long | `bayou:sonris-doc-search` (CAPTCHA session) |

## Step 1: Status reports — which CUPs were decided

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/la-coastal-use-permits/ocm_status.py"
python3 "$S" search --from 2025-01-01 --applicant "SPACE ?X" --applicant "SPACE EXPLORATION" --cup P20260831
python3 "$S" search --from 2026-01-01 --parish Vermilion [--section issued] [--json]
python3 "$S" index                      # every report on the index page, with its period
```

The script reads the index page `https://www.denr.louisiana.gov/page/status-report`, downloads the
reports in the window one second apart, and caches them in `~/.cache/bayou/ocm-status/`. Filenames
follow no rule (`SR_10_16_2026.pdf` covers 1-15 October, `SR_01_22_2024.pdf` covers 1-15 January,
2021 uses two-digit years), so it never guesses a URL. A report's period comes from its own header.
2025 and earlier have a text layer. 2026 reports are scans, so the script OCRs them with tesseract
(170 dpi, `--psm 6`). It folds wrapped names, wrapped parishes and split Corps numbers back into
their rows. It accepts a CUP number that OCR broke (`P2026081 1`) or read without its P. Every
`--applicant` is a case-insensitive regex. Parish names match with or without "Parish", and
Vermilion matches either spelling.

**What the reports leave out.** Rows appear under four headings only:

- CUP not required (exempt, or covered by a Corps general permit)
- permit issued with conditions
- application withdrawn
- local-concern application acknowledged

A state-concern application that is under review, waiting for information or a fee, or changed to
enforcement appears only as a count in the summary table. It is listed by name only once it is
decided. Checked 2026-12-04: none of the 21 CUP numbers then open for comment on the OCM notices
page appeared in any report from September through November 2026. So:

- A pending CUP is in no report. Don't read its absence as an OCR miss.
- A search that finds nothing supports only this: no CUP was decided for those names, and none
  was acknowledged as local concern, in the periods read. It doesn't show that no application
  exists. Say so in any negative, and give the period range the script reports.
- An after-the-fact permit appears once it is issued, and the report doesn't mark it as
  after-the-fact. Enforcement cases never appear.
- Search the application's agent and the listed landowners too, not just the applicant's own
  name. A site's earlier permits may be under any of them.

**Checking a negative.** `--verify-ocr` adds a second OCR pass (300 dpi, `--psm 4`) on scanned
reports. It lists any CUP number that only one pass read, and a search also returns rows that only
the second pass read. On 2026-12-04 both passes read the same numbers in all 24 scanned 2026
reports. The comparison covers CUP numbers, not names. For a negative on a name, also grep a short
fragment (`XPLOR`, `DUPLAN`) in both `.txt` and `.pass2.txt` under the cache, since OCR can garble
a name that a regex then misses. Every result also reports:

- half-months that have no report
- index links that return an error page
- any line holding a CUP number that didn't parse

Quote that coverage with a negative. On 2026-12-04 the index's labels covered every half-month from
January 2021 to November 2026 except 16-28 February 2022 and 16 March to 31 December 2024. A
five-year search has those holes; ask OCM for the missing reports with
`bayou:la-public-records-request`. A fetch of more than 60 new files stops (exit 3) until
`--yes`; the whole archive is under 100 MB.

The script needs `pdftotext`, `pdftoppm` (poppler) and `tesseract` for scanned years.
`ocm_status.py parse FILE.txt` shows how one text file parses. `bayou:campaign-watch` reads these
reports as its `ocm-status` source.

## Step 2: CUP number → site location

The status report does not say where the work is. For each candidate `P{yyyy}{nnnn}`, run the
**"Coastal use permits (CUP number → site)"** recipe in `bayou:sonris-doc-search`. It searches
SONRIS by `xRefNum`, downloads the newest AUTHORIZATIONS document (else APPLICATION), and greps
its `LOCATION:` and `DESCRIPTION:` lines, which include lat/long.

Batch the searches into one `sonris_get.js` run. Download one document alone and check it with
`file`, then the rest in a second run. SONRIS blocks machine-like traffic by IP address and
describes the ban as 7 days. `sonris_get.js` also enforces a request cap shared across runs and
sessions (exit 6). Don't loop over CUPs one call at a time, and never lower the throttle or raise
`--max`. Before downloading, cut the candidates by parish and applicant type.

## Step 3: Current OCM public notices

```
https://www.dce.louisiana.gov/page/coastal-management-public-notices
```

The old `dnr.louisiana.gov` address redirects here. Every section is an accordion on one page.
Read it with the script, which needs no browser:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-coastal-use-permits/ocm_notices.py" --parish "St. Bernard" [--grep Hilcorp] [--json]
```

Each row gives the section (Coastal Use Permit, Consistency, Compliance, Public Hearings), the CUP or
consistency number, applicant, project, parish, notice date, comment deadline, and links to the SONRIS
permit record, the notice document and the comment form. Links are told apart by URL, because the page
sometimes swaps them. `bayou:campaign-watch` reads this page weekly as its `ocm-notices` source. Only notices currently open for comment appear;
past notices are not archived on this page.

## Step 4: Parish Local Coastal Programs

Parishes that run their own LCP issue some CUPs that never pass through OCM's reports.

**St. Charles Parish** is covered by `scp-civics:scp-coastal-zone` in the companion plugin: the
Coastal Zone Advisory Committee's permit list (`SCP-yyyy-nn` with the state `P{yyyy}{nnnn}`), local
or state concern, the "wholly" exemption test against the state's maps, the LCP text and the
comment clocks. Its "Notice of Pending Application" notices are searched through
`scp-civics:scp-watch` or `hg_legals.py` in `scp-civics:scp-land-use-process`. Without scp-civics,
the notices are in the Herald Guide's Thursday legals,
`https://www.heraldguide.com/wp-content/uploads/{yyyy}/{mm}/HGLegals_{yyyymmdd}.pdf`; download with
`curl` and read with `pdftotext -layout`.

Other coastal parishes also run LCPs. Only St. Charles's is documented, in scp-civics.
For another parish, find its legal-notice newspaper before assuming OCM's reports are complete.
Parish bodies that act on coastal projects also post agendas, read with `bayou:parish-council-agendas`:
the St. James Coastal Zone committee, and the Plaquemines and St. Bernard councils, which issue parish
construction permits for terminals, LNG and pipelines.

To find out whether public comments changed a decided CUP, use `bayou:comment-uptake`, which has a
by-hand guide for coastal permits.

## How to present results

1. A table of candidate CUPs: CUP # | Applicant | Parish | Corps # | Report period | Status.
2. For any CUP resolved through SONRIS, add its `LOCATION:` lat/long and its `DESCRIPTION:`.
   When the user gave a target point, add the distance to it (`bayou:geo-distance`).
3. Say which sources were checked and which periods were missing.
4. Status reports carry no location. A CUP that hasn't been resolved through SONRIS is a
   candidate, not a match. With a status-report negative, give the period range read and say
   that pending state-concern applications are not listed (Step 1).
5. For a resolved CUP that fills, dredges or builds near open water, run the surveyed
   waterbird-colony screen at its `LOCATION:` (`bayou:la-species-cultural-review` Step 2c).
   Run Step 2d (`wetlands_efh.py`) at the same point for the NWI wetland types and the Essential
   Fish Habitat the work would touch. Coastal NWI is often mapped from 1980s imagery, so give
   the imagery year. Run `bayou:la-fisheries` there too, for oyster leases, seed grounds, the shellfish harvest
   area and advisories (LAC 43:I.701.F.17, 701.G, 707.D–E).
6. When the applicant is an LNG terminal or an interstate gas pipeline, the federal record
   (EIS, certificate order, intervenors) is in its FERC docket: `bayou:ferc-elibrary search
   "<applicant>"`. CP2 LNG holds both a CUP (P20211131) and FERC docket CP22-21.
7. For work in open water, check whether the bottom is state-claimed and whether it lies inside
   a state mineral lease or CCS operating agreement: `bayou:la-state-lands at <lat> <lon>
   --radius 100`. Work on state water bottoms needs a State Land Office right-of-way, and the
   State Land Office is one of the reviewers in the CUP comment log.
8. Quote the rule from its primary text rather than from OPC's checklist or the applicant's
   narrative: `bayou:lac33-search section 43:I.723.C.6` (hearings), `43:I.723.H` (beneficial
   use of dredged material), `43:I.701.G` (guidelines). For an adjoining-landowner notice
   question, list the owners around the site with `bayou:parish-assessor-gis adjoining`. Where
   the application gives only section, township and range, build the footprint with its `plss`
   command.

$ARGUMENTS

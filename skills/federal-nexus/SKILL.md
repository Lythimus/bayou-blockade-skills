---
name: federal-nexus
description: "Use to find federal levees, channels, coastal projects and federal money near a Louisiana site or parish, to ask whether a project has a federal decision that triggers NEPA, or whether an application names the federal works it should."
argument-hint: near <lat> <lon> [--radius-mi 3] [--all] | screen --point <lat> <lon> | --footprint site.geojson [--handles handles.csv] | in-parish "<parish>" | refresh <source|all> | stale
allowed-tools: Bash, Read
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "NLD api-local systems/query (in=@STATE:, @COUNTY STATE:) and system/<id>/route, an undocumented web-app API; CIMS prot_rest/CPRA_Projects MapServer/0 field names (Project_Status_List.*) and the ProjectView page URL; CIMS prot_rest/CWPPRA_Projects MapServer/0 (cross-check only); restorethegulf.gov and nfwf.org GEBF (hand-run); the Deepwater Horizon Project Tracker FeatureServer (Gulf of Mexico Alliance, hand-run candidate); the funding-source note's legal sources: 42 U.S.C. 4336e(10)(B) (major Federal action exclusions), 15 CFR 990.23(a) (NRDA trustees and NEPA), the GOMESA disbursement rule's role statement (73 FR 78625) and later GOMESA rules, the RESTORE Council NEPA procedures (2026-05-06), and Treasury's Direct Component NEPA position (80 FR 77240); whether NRCS or NCED publishes easement boundaries; the dead OpenFEMA HazardMitigationAssistanceProjects v4; National Channel Framework FeatureServer/1 on ArcGIS Online (eHydro); OpenFEMA HmaSubapplications v2 field names; USAspending spending_by_award program_numbers and place_of_performance filters, and its subawards=true mode and Sub-Award field names; TIGERweb State_County MapServer/1; the USAspending assistance-listing titles in federal_projects.py; the screen's legal text (33 CFR Part 333, especially 333.11(f) and 333.18(c); 33 CFR 330.4(e)(2), 327.4 and 325.2; the 2026 nationwide permits and their regional conditions; EC 1165-2-220 para 6.b-c and its extension pending a 408 rule; 33 USC 403 and 408), kept in step with public-comment's federal-hooks.md"
  freshness-review-by: "2027-06-08"
  freshness-verified: "2026-12-08"
---

# Federal nexus: the statewide federal-projects directory

The script draws on six published sources. `sources.csv` lists each one with its endpoint,
query pattern, refresh cadence, last verification date and status (`live`, `live-query`,
`covered`, `hand-run`, `dead`). Nothing goes into the directory from memory. Recalled names
(WSLP, Bonnet Carré, the river deepening) are only search leads until a source returns them.

| Source | What it gives | Answers |
|---|---|---|
| `nld` | USACE National Levee Database: 243 Louisiana levee systems, with authorization, sponsors and parishes. The alignment is fetched per system when needed. | `near`, `in-parish` |
| `cims_cpra` | CPRA's CIMS project polygons: 537 projects, with program (CWPPRA, HSDRRS, WRDA, NRDA, RESTORE, GOMESA, CIAP, NFWF, FEMA, CDBG, STATE…), federal sponsor and phase. | `near`, `in-parish` |
| `ncf` | USACE National Channel Framework: 740 federal channel areas inside a Louisiana envelope, including border reaches in Texas and Mississippi. | `near`, `in-parish` |
| `openfema_hma` | FEMA HMA subapplications (HMGP, FMA, BRIC, PDM), by benefiting parish. | `in-parish` only |
| `usaspending` | The largest grants under each of 18 assistance listings whose place of performance is the parish. Queried live. | `in-parish` only |
| `usaspending_sub` | The largest subawards under the same listings whose place of performance is the parish: the state's pass-through of HMGP, FMA and CDBG-DR/MIT money. Queried live. | `in-parish` only |
| `parishes` | TIGERweb parish polygons. They assign parishes to the geometry rows and give the FIPS code for USAspending. | internal |

RESTORE Council, NFWF and NRCS easements are `hand-run`. CIMS carries 18 RESTORE and 15 NFWF
rows. For RESTORE, NRDA and NFWF projects CIMS lacks, query the Deepwater Horizon Project
Tracker layer in `sources.csv` (`dwh_project_tracker`) by hand; skip its `Point - Institution`
rows, which mark the grantee's office. No public NRCS easement-boundary service was found, so check recorded easements with
`bayou:eclerks-land-index`. CWPPRA is `covered`: the program appears in `cims_cpra` rows, and
CIMS's separate CWPPRA layer is not cached, so its projects are not counted twice.

## Script

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/federal-nexus/scripts/federal_projects.py"
python3 -I "$S" refresh all                       # ~1 min, ~8 MB down, ~11 MB in the cache
python3 -I "$S" near 29.934444 -90.356111 --radius-mi 3
python3 -I "$S" near 29.8446 -90.2805 --radius-mi 1 --all --format csv > near.csv
python3 -I "$S" in-parish "St. Charles"            # add --no-awards to skip USAspending
python3 -I "$S" stale                              # what is due, per source and per cache
```

- **Cache.** The cache lives in `~/.cache/bayou/federal-nexus/` (or `$FEDERAL_NEXUS_CACHE`),
  not in the plugin folder, because the installed plugin is a versioned copy.
- **First run.** A query fetches any missing cache first.
- **Levee routes.** `near` fetches a levee system's route only when the system's length bound
  puts it within reach of the radius. Each route is cached and is up to 1 MB. A 3-mile
  search in the river parishes fetches about 5.
- **Exit codes:**
  - 0: rows printed. For `near` this includes a negative, where every row has
    `within_radius = no`, so read that column rather than the exit code.
  - 2: bad arguments, or a download over the 25 MB size guard.
  - 3: no rows at all.
  - 5: a source could not be read.

## Reading the output

- **Federal rows only by default.** A row is federal when the source's own text says so:
  - **NLD:** the authorization starts "USACE Federally Authorized". 48 of the 243 systems
    do; 195 are locally constructed.
  - **CIMS:** `Federal_Sponsor` names a federal agency (USACE, USFWS, NRCS, NMFS, EPA, HUD,
    FEMA, USGS, BOEM, FHA, NOAA). No program is mapped to an agency, so RESTORE, NRDA,
    GOMESA and NFWF rows whose sponsor is `N/A` appear only with `--all`. Whether their
    money makes them federal is a question for the screen, not for the directory.
  - **BOEM on a GOMESA row is the disbursing agency, not a federal handle.** 36 GOMESA rows
    name BOEM and so come out `federal_flag = yes`. Interior describes its GOMESA role as
    calculating and transferring shares, with no compliance or enforcement responsibility
    over use (73 FR 78625, 2008, the Phase I rule). That description fits NEPA's
    general-revenue-sharing exclusion, 42 U.S.C. 4336e(10)(B)(ii). USAspending listed no award
    of any type under 15.435 on 2026-12-08, which is consistent with formula disbursement. The
    Phase II rules were not reread. Treat such a row as federal only if another agency acts
    on it, such as a Corps permit or a USACE co-sponsor.
  - **NCF, FEMA and USAspending:** every row is federal.
- **Which money carries NEPA (checked 2026-12-08).** Funding is a federal handle only when
  the funding decision is discretionary:
  - **NRDA:** federal trustees' restoration actions are subject to NEPA (15 CFR 990.23(a)).
  - **RESTORE Council-Selected (bucket 2):** the Council treats its funding approvals as
    generally "major" and runs NEPA on them (Council NEPA procedures, 2026-05-06, §1.2 and
    §2.1(a)(6)(i)).
  - **RESTORE Spill Impact (bucket 3):** not subject to NEPA, because the Council has no
    discretion over state-selected activities (same procedures, §2.1(a)(7)).
  - **RESTORE Direct Component (bucket 1):** Treasury does not expect grant issuance to need
    NEPA review (80 FR 77240, 2015).
  - **GOMESA:** revenue sharing (above).
  - **NFWF GEBF:** private plea-agreement money; no federal funding decision was found.

  Where the funding carries no handle, look for a Corps 404/10 or 408 permit on the work.
- **Coastwide programs are left out.** CIMS polygons with Basin `Coastwide` (CRMS,
  research grants, the Parish Matching Program, about 13 of them) cover the whole coastal
  zone, so they say nothing about a site. Add `--coastwide` to include them.
- **Read `area_acres` before calling a site "inside" a project.** Some CIMS polygons are
  basin-scale federal boundaries, not the works. For example, Davis Pond (BA-0001) is a
  903,000-acre polygon "Copied From Fedbound Coverage", and the High West lease falls inside
  it. Being inside a polygon of that size is a weak fact: it places the site in the
  project's mapped area, not on its structures. A study area (AT-0012 *Alexandria to the
  Gulf*) reads the same way.
- **Negatives.** When a source has nothing inside the radius, its nearest row is still
  printed, with `within_radius = no`. Cite that row and its distance for "no federal levee
  within 1 mile".
- **Parish-only sources** have no coordinates, so `near` never gives them a distance.
- **Prime awards by place miss state-administered programs; subawards don't.** Louisiana's
  HMGP and CDBG-DR/MIT prime awards go to GOHSEP and the Division of Administration with a
  Baton Rouge (70806, 70802) or statewide place of performance, so the parish filter never
  matches them (checked 2026-12-08). The state's subaward to the parish carries the parish:
  `usaspending_sub` for St. Charles lists the HMGP Magnolia and Sunset pump stations and
  the $15M CDBG-MIT Fairfield, Oakland and Turtle Pond pump-station subaward. Subawards are
  reported by the state, late and only above a dollar threshold, so their absence is not a
  negative; `openfema_hma` is the fuller list for mitigation. Don't sum `amount`: the state
  files repeat reports and negative corrections (deobligations). Exact repeats are dropped.
- **Age.** `age_days` counts from the row's `fetched_at`. A query warns when a cache is
  older than its source's cadence.

### Known gaps (checked 2026-12-08)

A negative from `near` covers only what the three geometry sources carry. Checked against the
St. Charles leads:

| Lead | Where it shows up | Gap |
|---|---|---|
| West Shore Lake Pontchartrain (WSLP) | CIMS: PO-0062 (feasibility-study polygon, USACE) and PO-0208 West Shore Connector Levee (GOMESA) | The levee under construction is not an NLD system yet, so no alignment. Near Montz, Norco or LaPlace, check MVN's project page by hand. |
| Bonnet Carré Spillway | NCF channel sheets named "BONNET CARRE" (river reaches) | The spillway structure and its guide levees are not a named NLD system or CIMS project. Check by hand. |
| Mississippi River deepening | NCF river reaches (program `MD`) | No row names the deepening project or its disposal sites. |
| Davis Pond, Upper Barataria, LaBranche | CIMS (BA-0001, BA-0211, PO-0017, PO-0075 and others) | none |

`near` takes a point. For a large site, use `screen --footprint`, which measures from the
outline's edges, or run `near` from several corners: distances from a centroid can be off by up
to half the site's width.

### `near` and `in-parish` columns (the contract the federal-review screen reads)

`--format csv` and `--format json` print these columns in this order.
`federal_projects.py --print-header` prints them too, and the tests hold this table and the
script to the same list.

<!-- near-contract -->
| Column | Meaning |
|---|---|
| `source` | `nld`, `cims_cpra`, `ncf`, `openfema_hma`, `usaspending` or `usaspending_sub` |
| `id` | The source's own ID: NLD system ID, CPRA project ID, channel area ID, FEMA subapplication ID, award ID (for `usaspending_sub`, the prime award's ID) |
| `name` | Name as published (USAspending: the award or subaward description) |
| `agency_or_sponsor` | NLD sponsors; CIMS federal sponsor; NCF USACE district; FEMA; the USAspending awarding sub-agency |
| `program` | NLD primary purpose; CPRA program; NCF project code from the channel ID (e.g. MR, GI, FB); HMA program; assistance listing |
| `authorization` | NLD authorization text; for NCF "federal navigation channel"; the USAspending recipient; for subawards "<subrecipient> via <prime recipient>" |
| `status` | NLD RIP status; CPRA phase; HMA status; award period, or the subaward date |
| `parish` | Parishes, as the source names them or as assigned from polygons |
| `federal_flag` | `yes` or `no`, by the rule above |
| `area_acres` | Polygon area computed from the cached geometry (CIMS, NCF). Checked against the sources' own area fields on 2026-12-08: the median matched within 1%; the 5th percentile was 95% for CIMS (simplified to about 10 m) and 99% for NCF (about 5 m) |
| `length_mi` | NLD system length |
| `amount` | HMA obligated (or federal share) amount; award or subaward amount |
| `distance_m` | Metres from the point to the polygon edge or levee alignment; 0 inside a polygon; blank for `in-parish`. Accurate to the simplification: about 10 m for CIMS, 5 m for NCF, 25 m for levee routes |
| `distance_mi` | The same in miles |
| `within_radius` | `yes`, or `no` for the nearest-of-source negative row |
| `geometry_basis` | `polygon-edge`, `line` (levee route), `point` (NLD representative point, when the route was unavailable) or `parish-only` |
| `fetched_at` | When the row was read from its source (UTC) |
| `age_days` | Days since `fetched_at` |
| `source_url` | Link to the row at its source |
<!-- /near-contract -->

## Screen: tiers and FEDERAL-NEXUS.md

```bash
SC="${CLAUDE_PLUGIN_ROOT}/skills/federal-nexus/scripts/screen.py"
python3 -I "$SC" --footprint site.geojson --handles handles.csv --project "Name" --applicant "LLC" \
    --out FEDERAL-NEXUS.md                         # edges sampled every 100 m
python3 -I "$SC" --point 29.934444 -90.356111 --point 29.93 -90.35 --trigger "a Corps permit for the dock"
```

The screen runs `near` (radius 3 mi by default) and sorts each row into a tier:

| Tier | Meaning | From the directory | From `--handles` |
|---|---|---|---|
| **(a) handle** | A federal decision the project needs, which brings NEPA review | A federal levee (408) or channel (Section 10, 408) within `--contact-mi` (0.25 mi), marked "likely, unverified" | Each row with kind `cwa404`, `rha10`, `408`, `funding`, `licence` or `other` |
| **(b) scope and weight** | A federal work nearby. It widens what a handle's review covers ("all Federal interests", 33 CFR 333.18(c)(3)(i)) and weighs in state forums; it never creates review | Every other federal row; NRDA and RESTORE rows with `--all` | — |
| **(c) leverage only** | Federal money or a federal role with no federal decision | BOEM-sponsored GOMESA rows (revenue sharing, 42 USC 4336e(10)(B)(ii)); non-federal GOMESA and NFWF rows with `--all` | kind `tax-credit` (45Q, 45V) |

- **Handles come from the application, not the directory.** No directory lists Corps permits,
  federal grants or licences by site. Write them into a CSV with the columns `connection, agency,
  authority, kind, status, evidence, source_date, notes`:
  - `status` is `confirmed` (a public notice, a permit, an award), `likely` (a PJD, a site plan,
    an announced application) or `none` (searched, nothing found; it prints under "Checked,
    nothing found").
  - `kind` may be blank; it is then read from the authority text (45Q → `tax-credit`, 404 →
    `cwa404`, "loan" → `funding`).
- **Handle status** heads the file: `confirmed` when any tier (a) row is confirmed, `likely,
  unverified` when all are likely, `none found` when there is no tier (a) row. With none found,
  the `federal-review` posture doesn't apply; the file names the likely future trigger
  (`--trigger`). With likely only, write a pre-application letter.
- **Contact distance is a screening distance, not a right-of-way.** A levee 0.09 mi away is
  "likely" a 408 handle only if the work touches the levee or its right-of-way; check the site
  plan before calling it a handle.
- **Basin-scale polygons.** A CIMS polygon of 10,000 acres or more gets a "weak" note: the
  distance is to a mapped area, not to the works.
- **RESTORE bucket.** A RESTORE row's bucket decides whether its money carries NEPA, and the
  directory doesn't hold it. The row says so; look it up in `dwh_project_tracker` by hand.
- **FEDERAL-NEXUS.md** holds the handle status, a table per tier (connection, agency,
  authority, status, forum and what it can ask, evidence with source id, distance, acreage,
  fetch date and link, age), the negatives, the 333.18(c)(2) scope-case questions to answer from
  the record, the consultations a handle carries, and what the screen does not cover.
- **Exit codes:** 0 written; 2 bad input (a footprint with no polygon, a handles row with an
  unknown kind or status); 5 a source could not be read.

## Traps

- **NLD search.** The web app's own search is the only Louisiana-wide route:
  `systems/query?in=@STATE:Louisiana`. Two other parameters do not do what they seem to:
  - `nr=<lon,lat>` is not a radius search; it returned statewide rows.
  - `geometries/query` needs a `segmentId` and a `type`.

  Routes are TopoJSON in Web Mercator with z and m values.
- **Channel envelope.** North Louisiana channels belong to the Vicksburg District (CEMVK).
  Select channels by envelope, never by `usacedistrictcode = 'CEMVN'`.
- **FEMA HMA.** FEMA's `HazardMitigationAssistanceProjects` v4 is gone. `HmaSubapplications`
  v2 replaced it; filter it on `subapplicantStateAbbreviation`, not `stateAbbreviation`.
  `benefitingCounties` is free text ("ST. CHARLES PARISH", "Statewide").
- **Parish assignment** for CIMS and NCF tests polygon vertices against parish polygons
  simplified to about 200 m. A sliver along a parish line can be missed, so check with
  `near` when it matters.

## Verification

```bash
python3 -B -m unittest discover -s skills/federal-nexus/tests
```

Live checks, run 2026-12-08:
- **IMTT GNOTS, Luling** (29.934444, -90.356111):
  - Mississippi River West Bank – Lafourche Basin levee (USACE federally authorized):
    0.09 mi.
  - Luling channel sheets: on the site.
  - Davis Pond Freshwater Diversion (BA-0001, USACE, WRDA): 1.96 mi.
  - New Orleans West Bank levee system: 2.14 mi.
- **Freshwater Bayou Lock, Starbase** (29.5455, -92.3104): Freshwater Bayou channel
  areas from 0.24 mi.
- **High West lease centroid** (29.84455, -90.28050):
  - Inside Davis Pond's 903,000-acre CIMS polygon. This was confirmed by a live CIMS
    point query: 911,124 acres in CIMS's own field.
  - No 2023 Master Plan project at the point.
  - Nearest federal levee: New Orleans West Bank, 3.37 mi.
- **Point test at 29.9229, -90.4167** (inside the Esperanza M-2): Mississippi River West
  Bank levee 2.14 mi; BA-0211 (USACE sponsor in CIMS) 2.79 mi. `near` measures from a point,
  so a site's own distances must come from its outline edges. Measured from the M-2 outline's
  edges, the figures were 1.39 mi and 2.16 mi.
- **Spot checks:** NLD 4405000526, CIMS BA-0001 and NCF CEMVN_FB_15_LWR match their sources.
- **Screen, 2026-12-08:**
  - IMTT point: handle status likely; Luling channel sheet 2 (on the site) and the West Bank
    levee (0.09 mi) in tier (a); BA-0244 (BOEM, GOMESA) in tier (c).
  - High West point with a 45Q handle row: none found; BA-0001 tier (b) with the basin-scale
    note; 45Q tier (c).
  - Starbase point: Freshwater Bayou (FB) lower and bar channel areas at 0.24 mi in tier (a).
  - A 398-acre footprint with one `likely` 404 row: tier (a) the 404 only; nearest federal levee
    1.39 mi and BA-0211 2.16 mi from the edges, matching the hand measurement.

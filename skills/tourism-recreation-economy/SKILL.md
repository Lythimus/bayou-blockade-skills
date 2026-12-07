---
name: tourism-recreation-economy
description: Tourism and recreation evidence for a Louisiana site or parish, built for the benefit-cost side of a permit record. Covers parks, refuges, WMAs and state lands near a point (USGS PAD-US), the National Heritage Area it sits in or near, Louisiana Natural and Scenic Rivers nearby and the permit those rivers carry, and parish visitor spending, travel jobs and payroll from the Office of Tourism's tables. Adds BLS QCEW leisure and hospitality jobs and wages, hotel-occupancy tax receipts from tourist-commission audits, National Park Service visits and national scenic byway designations. Use to answer an applicant who says nothing recreational is nearby, to put tourism and recreation rows in the IT cost-benefit ledger, to answer the tourism-economy question group in permit-analysis, or to raise the Scenic Rivers Act or the Corps public-interest factors for recreation and economics.
argument-hint: places <lat> <lon> | jobs <parish> | spending <saved PDF> | visits | ledger <parish>
allowed-tools: Bash, Read, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "PAD-US service name (Manager_Name_PADUS, now 4.1) and its coded domains; the NPS heritage-area layer, which is renamed with each update (WASO_NHA_CRGIS_10292026); DOTD's copy of the LDWF scenic-rivers layer (OpenData/NHD layer 17); QCEW open-data CSV path; IRMA visitation endpoint and its JSON form; the Census geocoder; explorelouisiana.com research page, its PDF names and Cloudflare challenge; the parish-table PDF layout; FHWA byway list for Louisiana"
  freshness-sources: "Office of Tourism parish economic impact tables | annual | 2025 (published 2026-08) | 2027-08; BLS QCEW annual averages | annual | 2025 | 2027-09; USGS PAD-US | irregular | 4.1 (2025) | -; NPS National Heritage Areas layer | irregular | 2026-10-29 | -; LDWF Natural and Scenic Rivers layer | irregular | May 2012 | -; NPS IRMA visitation | 1m | 2025 annual | 2027-02; R.S. 56:1847 scenic rivers list | session | 2026 | 2027-07"
  freshness-verified: "2026-12-06"
---

# Tourism and recreation economy

An Environmental Assessment Statement prices the project's jobs and taxes and usually leaves the
tourism and recreation it puts at risk at zero. This skill fills that side of the record with dated,
cited figures: what recreational and protected land is near the site, which designations cover it,
and what the parish's visitor economy is worth. Every figure is a **value at risk**, never a loss.
The parish totals here are parish-wide; none of them is attributable to one site without a further
step the record has to supply.

```bash
T=${CLAUDE_PLUGIN_ROOT}/skills/tourism-recreation-economy/tourism.py
python3 -I "$T" places --lat 30.03 --lon -90.68 --radius-mi 5
python3 -I "$T" jobs --parish "St. John the Baptist"            # latest QCEW year; --year 2024
python3 -I "$T" spending --pdf <saved PDF> --parish "St. Charles"
python3 -I "$T" visits --years 2021-2025                        # NPS units in Louisiana
python3 -I "$T" ledger --parish "St. Charles" --pdf <saved PDF> --out rows.csv
```

Every command takes `--json` except `ledger`. Exit codes: `0` found; `1` the source answered and
nothing matched; `2` a source failed or the PDF could not be read; `4` the point is outside Louisiana.
Write `2` as "not checked", never as "none". No key is needed. `spending` needs poppler's `pdftotext`.

## Getting the Office of Tourism tables

The Louisiana Office of Tourism publishes parish figures once a year on
https://www.explorelouisiana.com/industry/research, under "Research Impact Reports": the "Louisiana
Parishes Spending Report" (a two-page PDF). The page sits behind a Cloudflare challenge that refuses
scripts. Do not try to get around it (archive copies, a borrowed browser cookie, a faked user agent).
Ask the user to open the page in their browser and save the PDF, or, with their approval, download
it from a browser tab that has passed the challenge. Then run `spending --pdf` on the saved file.

- **Page 1, "Louisiana Economic Impacts":** employment, personal income (payroll), and state and local
  taxes, each direct and total; share of state employment; spending direct and total.
- **Page 2, "Louisiana Visitor Spending":** lodging (including second homes), food and beverage,
  recreation, retail, transport, total, growth on the prior year, share of state.

The separate "Parishes Spending by Industry Report" PDF repeats page 2 (2025 edition, compared
2026-12-06). The tables name no method and give no counts or receipts, so treat them as the Office's
estimates: the ledger basis is `agency-estimate`, and the comment says "estimated by the Office of Tourism". `spending` checks that all 64 parishes were read and that they
add up to the printed state total, and warns if not. A warning means the layout changed: read the row
by hand.

## What each command gives, and its limit

| Command | Gives | Limit to state beside it |
|---|---|---|
| `places`: protected areas | Each PAD-US unit within the radius: designation, manager, public access, the largest single record's GIS acres, edge-to-edge miles | PAD-US records overlap (fee, easement, designation), so acres are never summed. It labels parish parks "City Land". It holds no private attractions: plantation museums, churches and cemeteries are not in it (see below). For authoritative WMA and refuge boundaries and state water bottoms use `bayou:la-state-lands` |
| `places`: heritage areas | Any National Heritage Area the point is in or within 25 miles of | The Atchafalaya boundary is drawn from parish outlines, so "inside" means "in a member parish", not near the basin |
| `places`: scenic rivers | Natural and Scenic Rivers within the radius, with the statutory segment | The layer is LDWF's of May 2012. The legal list is R.S. 56:1847: items (1) to (64), last amended by Acts 2010, No. 406 (read 2026-12-06). Of the layer's 57 names, 56 match an entry in 56:1847 or 56:1856, word order aside. Bayou D'Loutre is not in 56:1847 as read. Quote the statute's segment, not the layer's line |
| `places`: parish | Census geocoder county lookup | Used because geo.fcc.gov refused scripts when tested on 2026-12-06 |
| `jobs` | QCEW private establishments, jobs, wages, average pay and location quotient for leisure and hospitality and its parts, beside all private jobs | Workplace counts of every customer's trade: a restaurant serving residents counts. BLS suppresses small cells, shown as "suppressed", never 0. It is a reported actual, unlike the Office of Tourism's estimates |
| `spending` | One parish's row from both tables, with the state total | The Office's estimates, parish-wide. Taxes are state and local combined |
| `visits` | NPS recreation visits by unit and year (Jean Lafitte, Cane River Creole, New Orleans Jazz) | Only NPS units. Poverty Point National Monument returns nothing from IRMA; its state historic site counts are in the auditor's table below |
| `ledger` | IT-ledger rows: visitor spending and direct travel employment (agency-estimate); QCEW leisure and hospitality jobs and wages (reported-actual) | No tax row: taxes come out of visitor spending, and the renderer would add them to it |

## Sources without a script

**Hotel-occupancy tax receipts.** Parish tourist commissions and convention and visitors bureaus live
on occupancy taxes and file audits with the Legislative Auditor:

```bash
python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/la-legislative-auditor/lla_reports.py agencies "tourist"
python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/la-legislative-auditor/lla_reports.py agencies "convention"
python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/la-legislative-auditor/lla_reports.py agency "<exact name>" --limit 5
```

Read the note that describes the commission (who created it, which parishes, which tax) and the
revenue line. Worked example, read 2026-12-06: the River Parishes Convention, Tourist, & Visitors
Commission audit for the year ended June 30, 2025 (LLA no. 72251942). Note 1 (printed p. 14) says the
commission promotes tourism in St. Charles, St. James and St. John the Baptist and is funded by a 4.0%
tax on hotel and motel rooms and overnight camping there. The statement of revenues (printed p. 7)
shows "Parish taxes" of $967,151, against $951,084 the year before. Two limits go with that figure:
- It is the commission's receipts for three parishes together, not one parish's. Its `party` is
  `regional-public:River Parishes (St. Charles, St. James, St. John the Baptist)`.
- Whether it is the whole 4% tax or the commission's share after collection isn't established from
  the audit. Ask the commission or the parish sales-tax collector before calling it the tax yield.
- It doesn't reconcile with the Office of Tourism's table, and that is a reason to treat the table as
  an estimate. The Office's 2025 lodging figures for the three parishes add to $14.8M (8.2 + 5.0 + 1.6),
  and 4% of that is about $0.59M. The commission booked $0.97M for July 2024 to June 2025. The periods
  differ, and the Office's lodging includes second homes. Why they differ is not established; don't
  explain the gap in a comment.

**Scenic byways.** FHWA lists four national designations in Louisiana (checked 2026-12-06): Creole
Nature Trail (All-American Road), Great River Road (All-American Road and National Scenic Byway,
multistate), Bayou Teche Scenic Byway and Boom or Bust Byway (National Scenic Byways). The state
designates more, shown on the Office of Tourism's byways map. Neither publishes route geometry that
was found. So never say a byway passes a site unless a route description or map in the record shows
it. Cite the FHWA page (https://fhwaapps.fhwa.dot.gov/bywaysp/States/Show/LA) for the designation.

**Private attractions.** Plantation museums, churches, cemeteries and festivals are not in PAD-US.
Find listed places with `bayou:la-species-cultural-review` (its `section106.py` gives National
Register points and polygons near a point), and unlisted ones from the community. A museum's own
visitor counts come from the museum. Ask it; don't estimate them.

**State park and historic site visitation.** The Legislative Auditor's performance audit of the Office
of State Parks (LLA no. 40210035, released 2023-07-12) prints total visitation by park (Appendix G, PDF
p. 45) and by historic site (Appendix H, PDF p. 47) for fiscal years 2016 to 2022. Examples: Fontainebleau
213,599 and Bayou Segnette 87,072 in FY2022; Poverty Point State Historic Site 12,170. Find it with
`lla_reports.py search "State Parks"`. Four sites aren't listed (Plaquemine Lock, Locust Grove, Los
Adaes, Winter Quarters), per the appendix's note. For years after 2022, ask the Office of State Parks
(Culture, Recreation and Tourism) through `bayou:la-public-records-request` for visitation by park and
month. No newer public table was found (searched 2026-12-06: the Legislative Auditor's reports and a
web search for LaPAS indicators and Office of State Parks reports).

**Refuge visitation.** No per-refuge count was found (searched 2026-12-06). FWS's National Visitor
Survey 2018–2023 sampled only refuges with 50,000 or more visits a year, and the USGS individual-refuge
survey reports date from 2010–2012. Ask the refuge manager, then FWS by FOIA, for annual visits.

## Where the facts go

| Forum | Hook | Notes |
|---|---|---|
| LDEQ permit (IT review) | The second *Save Ourselves* question, whether benefits outweigh costs (`references/it-ledger.md`) | Ledger rows are values at risk set beside the EAS's claimed benefits. Ask for the missing analysis; don't claim damages |
| Natural and Scenic Rivers | R.S. 56:1849(A): no activity governed by the Act without a permit from the administrator (LDWF). 56:1849(C) evaluation criteria include (4) "Recreation" and (12) "Economics". 56:1849(B)(1): for activities with "the potential for significant ecological degradation" the administrator may prepare a written evaluation in consultation with, among others, the Department of Culture, Recreation and Tourism. 56:1853 prohibits channelization, clearing and snagging, channel realignment and reservoir construction. 56:1854 limits timber cutting within 100 feet of the low-water mark. 56:1856 adds two historic and scenic rivers (Bayou St. John in Orleans; Bayou Manchac) | All read 2026-12-06 on legis.la.gov. Crossings by pipelines, roads and utilities are among what rules may regulate (56:1850(A)(1)). A permit in the record, or its absence, is a question for the applicant |
| Corps 404/10 | 33 CFR 320.4(a)(1) public-interest factors, which include "economics, aesthetics, ... recreation" (eCFR, read 2026-12-06) | Recreation is a factor the Corps must weigh, not a veto |
| Coastal use permit | LAC 43:I.701.F.11 (existing and traditional uses); see `bayou:la-fisheries` for the 701.G significance items | Show the number, the pathway and why it is significant, as for fisheries |
| Rezoning or plat | `bayou:public-comment` land-use posture; the parish's comprehensive plan on recreation and tourism | In St. Charles, the parish's own Economic Development and Tourism report: `scp-civics:scp-economic-development` |

Show three things for each claimed effect, as `bayou:la-fisheries` does. First, what is there (this
skill). Second, how the project reaches it: noise, light (`bayou:night-lights`), truck traffic on the
byway, a viewshed, odour, closure of water or a launch, all from the application. Third, why it is
significant: share of the parish's visitor economy, the season, no substitute. A parish total with no
pathway is context, not an impact.

## Ledger rows

`ledger` writes rows with the `references/it-ledger.md` header. Add them with the helper:

```bash
python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/health-damages/it_ledger.py add <ledger.csv> --rows rows.csv
python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/health-damages/it_ledger.py check <ledger.csv>
```

Rows are `side` cost, `category` `tourism-recreation`, `party` `regional-public:<parish name without
"Parish">` (`regional-public:St. Charles`, as `la-fisheries` writes it), and every
`item` begins "Value at risk". Add the occupancy-tax row by hand from the audit. Name the commission's
parishes in `party`, and cite the audit number and printed page in `source` and `pin`. Never divide a
parish or multi-parish figure down to the site, and never subtract it from the applicant's benefits.

## Worked example: Wallace, St. John the Baptist Parish, run 2026-12-06

At about 30.03, -90.68 with a 5-mile radius:
- **Nearest:** Wallace Bridge Park, 0.98 mi.
- **Larger units:** Maurepas Swamp WMA at 3.51 mi (State Fish and Wildlife, restricted access); the
  Garyville Timbermill Museum (state) at 4.15 mi.
- **Heritage and rivers:** the Atchafalaya NHA's parish-outline boundary at 8.65 mi. No scenic river
  within 5 mi (Blind River is designated in St. John, but further off).
- **Parish economy:** 1,096 private leisure and hospitality jobs and $24.4M wages in 2025, 9.5% of
  private employment (QCEW). The Office of Tourism estimates $42.0M visitor spending and 288 direct
  travel jobs (2025).
- **Not found by PAD-US:** Whitney Plantation and the other River Road museums. They need the NRHP
  step and the museums' own figures.

### Citation format

> Louisiana Office of Tourism, *Louisiana Parishes Spending Report 2025* (explorelouisiana.com, saved
> 2026-12-06), p. 2: visitor spending in St. Charles Parish estimated at $88.6 million in 2025.

> U.S. Bureau of Labor Statistics, QCEW 2025 annual averages, St. Charles Parish (22089), private
> leisure and hospitality (1026): 1,264 jobs.

## Cross-links

- `bayou:la-state-lands` (WMAs, refuges, state water bottoms), `bayou:la-species-cultural-review` (NRHP,
  refuges and bird areas), `bayou:la-fisheries` (commercial fishing), `bayou:night-lights` (light toward
  a refuge or a town).
- `bayou:la-legislative-auditor` (commission audits), `bayou:itep-lookup` (the benefits side).
- Federal Wild and Scenic Rivers are a separate federal system and are not in the state
  layer. If the gov-data MCP server is installed, its `wild-scenic-river-proximity-screener` checks them
  (paid per result; not tested here).
- `scp-civics:scp-economic-development` for St. Charles's own tourism report. Point to it; don't
  re-scrape it here.
- Question group `tourism-economy` in `bayou:permit-analysis`.

$ARGUMENTS
